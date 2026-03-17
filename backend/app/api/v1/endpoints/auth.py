from jose import jwt, JWTError, ExpiredSignatureError
from fastapi import APIRouter, HTTPException, Depends, Header, UploadFile, File, Form, status, Request
from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional, Dict
from datetime import datetime, timezone, timedelta
from bson import ObjectId
import shutil
import os
import uuid
import base64
import httpx
import logging
from passlib.context import CryptContext
import time

from app.database import db, get_db
from app.config import settings

logger = logging.getLogger(__name__)

# Base URL used to build file URLs returned to the client.
# Set BACKEND_URL in production, e.g. https://api.yourapp.com
BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")

router = APIRouter()

# --- Security Config ---
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 # 1 day

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

# --- Models ---

class Education(BaseModel):
    school: str
    degree: str
    start_year: int
    end_year: int

class Experience(BaseModel):
    company: str
    title: str
    start: str # YYYY-MM
    end: Optional[str] = None # YYYY-MM or null
    summary: str

class SalaryExpectation(BaseModel):
    currency: str = "INR"
    min: int = 0
    max: int = 0

class SocialLinks(BaseModel):
    github: Optional[str] = ""
    linkedin: Optional[str] = ""
    portfolio: Optional[str] = ""
    website: Optional[str] = ""

class UserPreferences(BaseModel):
    prefer_internships: bool = True
    country: str = "IN"

class UserProfile(BaseModel):
    full_name: str = Field("", max_length=80)
    headline: str = Field("", max_length=120)
    about: str = Field("", max_length=1200)
    current_role: str = ""
    experience_years: int = 0
    education: List[Education] = []
    experience: List[Experience] = []
    location: str = ""
    country: str = "IN" # ISO-2
    preferred_locations: List[str] = []
    work_type: str = "onsite" # remote|hybrid|onsite
    salary_expectation: SalaryExpectation = SalaryExpectation()
    target_roles: List[str] = []
    links: SocialLinks = SocialLinks()
    preferences: UserPreferences = UserPreferences()
    avatar_url: str = ""
    resume_url: str = ""

class User(BaseModel):
    email: EmailStr
    skills: List[str] = []
    profile: UserProfile = UserProfile()

class LoginRequest(BaseModel):
    email: str
    password: str

class SignupRequest(BaseModel):
    email: str
    password: str
    full_name: str = Field(..., max_length=80)
    country: str = "IN"

class UpdateSkillsRequest(BaseModel):
    skills: List[str]

class UpdateProfileRequest(UserProfile):
    pass

class Token(BaseModel):
    access_token: str
    token_type: str

# --- Helpers ---

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

JWKS_CACHE = None
JWKS_LAST_FETCH = 0

async def get_clerk_jwks():
    global JWKS_CACHE, JWKS_LAST_FETCH
    
    now = time.time()
    # Cache hit: Only fetch if None OR older than 10 mins (600s)
    if JWKS_CACHE is not None and (now - JWKS_LAST_FETCH) < 600:
        logger.info("Using cached JWKS")
        return JWKS_CACHE
    
    # Cache miss or expired: Attempt fetch
    if settings.CLERK_JWKS_URL:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                logger.info(f"Fetching JWKS from {settings.CLERK_JWKS_URL}")
                resp = await client.get(settings.CLERK_JWKS_URL)
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, dict) and "keys" in data:
                        JWKS_CACHE = data
                        JWKS_LAST_FETCH = now
                        logger.info(f"JWKS loaded successfully. Found {len(JWKS_CACHE['keys'])} keys.")
                        return JWKS_CACHE
                    else:
                        logger.error(f"Invalid JWKS format: Missing 'keys' key in response")
                        if JWKS_CACHE:
                             logger.info("Returning stale JWKS cache due to invalid fresh format")
                             return JWKS_CACHE
                        raise HTTPException(500, "Invalid JWKS format from provider")
                else:
                    logger.error(f"Failed to fetch Clerk JWKS: {resp.status_code}")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error fetching Clerk JWKS: {e}")
    else:
        logger.warning("CLERK_JWKS_URL not configured.")
    
    # Fallback: If fetch failed but we have a cache, use it
    if JWKS_CACHE:
        logger.info("Returning stale JWKS cache as fallback")
        return JWKS_CACHE
        
    # Final Fail: No cache and fetch failed
    raise HTTPException(500, "JWKS unavailable")


async def get_current_user(request: Request):
    """
    FastAPI dependency that verifies the JWT (Clerk RS256 or Local HS256) and returns a user record.
    Returns 401 if token is missing or invalid.
    """
    try:
        # 1. Extract Token
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            logger.warning("Auth failed: Missing/Invalid Authorization header")
            raise HTTPException(status_code=401, detail="Missing or invalid token")
        
        token = auth_header.split(" ")[1]
        logger.info("Token received")
        
        # 2. Extract Token Type
        unverified_header = jwt.get_unverified_header(token)
        alg = unverified_header.get("alg", "HS256")
        
        payload = None
        user_id = None
        email = None
        
        # --- Case A: Clerk RS256 Token ---
        if alg == "RS256":
            kid = unverified_header.get("kid")
            if not kid:
                raise HTTPException(401, "Missing kid in token header")

            jwks = await get_clerk_jwks()
            # Note: get_clerk_jwks raises 500 if unavailable
            
            # 3. Key Matching
            rsa_key = next((k for k in jwks["keys"] if k.get("kid") == kid), None)
            if not rsa_key:
                logger.error(f"Verification failed: Key ID {kid} not found in Clerk JWKS")
                raise HTTPException(status_code=401, detail="Public key not found")
            
            logger.info("Key matched")
                
            # 4. Decode JWT
            payload = jwt.decode(
                token, 
                rsa_key, 
                algorithms=["RS256"], 
                issuer=settings.CLERK_ISSUER,
                options={
                    "verify_aud": False, 
                    "verify_at_hash": False, 
                    "verify_nbf": False,
                    "verify_iss": bool(settings.CLERK_ISSUER)
                },
                leeway=10
            )
            logger.info("JWT decoded")
            user_id = payload.get("sub")
            email = payload.get("email") or payload.get("primary_email_address")

        # --- Case B: Local HS256 Token ---
        else:
            payload = jwt.decode(
                token, 
                SECRET_KEY, 
                algorithms=[ALGORITHM],
                options={"verify_aud": False}
            )
            logger.info("JWT (Local) decoded")
            email = payload.get("sub")
            user_id = None # Local tokens use email as key
            
        if not email and not user_id:
            raise HTTPException(status_code=401, detail="Malformed token: missing identifier")

        # Resolve user record in MongoDB
        database = await get_db()
        if database is None:
            logger.warning("DB unavailable during auth, returning in-memory fallback user")
            return {
                "_id": str(user_id or email),
                "clerk_id": user_id,
                "email": email or "user@local",
                "skills": [],
                "profile": {},
                "is_fallback": True
            }
        
        users_col = database.users
        user = None
        
        if user_id: # Clerk Login
            user = await users_col.find_one({"clerk_id": user_id})
            if not user and email: # Migrate old email-based users
                user = await users_col.find_one({"email": email})
                if user:
                    await users_col.update_one({"_id": user["_id"]}, {"$set": {"clerk_id": user_id}})
        else: # Local Login
            user = await users_col.find_one({"email": email})
            
        if not user:
            # Graceful handle for non-existent users (e.g. first login)
            if user_id:
                return {
                    "_id": str(user_id),
                    "clerk_id": user_id,
                    "email": email,
                    "skills": [],
                    "profile": {},
                    "is_new": True
                }
            raise HTTPException(status_code=404, detail="User record not found")
            
        return user
        
    except ExpiredSignatureError:
        logger.warning("Token expired")
        raise HTTPException(status_code=401, detail="Token expired")
    except JWTError:
        logger.warning("Invalid token structure or signature")
        raise HTTPException(status_code=401, detail="Invalid token")
    except HTTPException:
        # Pass through expected 401s and 500s from inside
        raise
    except Exception as e:
        logger.error(f"Auth internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Auth internal error: {str(e)}")

# --- Routes ---

@router.post("/register", response_model=Token)
async def register(request: SignupRequest):
    # Validate password length
    if len(request.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
        
    # Check existing
    existing = await database.users.find_one({"email": request.email.lower()})
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")
    
    # Create profile with defaults
    profile = UserProfile(
        full_name=request.full_name.strip(),
        country=request.country.upper(),
        preferences=UserPreferences(country=request.country.upper())
    )

    # Create user
    new_user = {
        "email": request.email.lower(),
        "password_hash": get_password_hash(request.password),
        "skills": [],
        "profile": profile.dict(),
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc)
    }
    await database.users.insert_one(new_user)
    
    # Generate token
    access_token = create_access_token(
        data={"sub": new_user["email"]},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/login", response_model=Token)
async def login(request: LoginRequest):
    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
        
    user = await database.users.find_one({"email": request.email.lower()})
    if not user or not verify_password(request.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    
    access_token = create_access_token(
        data={"sub": user["email"]},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    # Return full profile sans password
    profile = user.get("profile", {})
    default_profile = UserProfile().dict()
    merged_profile = {**default_profile, **profile}
    
    return {
        "email": user["email"],
        "skills": user.get("skills", []),
        "profile": merged_profile
    }

@router.put("/me/skills")
async def update_skills(request: UpdateSkillsRequest, user: dict = Depends(get_current_user)):
    # Normalize skills: trim, lowercase, dedupe
    raw_skills = request.skills
    normalized = list(set([s.strip().lower() for s in raw_skills if s.strip()]))
    
    # Limits
    if len(normalized) > 50:
        raise HTTPException(status_code=400, detail="Max 50 skills allowed")
    for s in normalized:
        if len(s) > 30:
             raise HTTPException(status_code=400, detail=f"Skill '{s}' is too long (max 30 chars)")

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
        
    # Update both user.skills and profile.skills (mirroring)
    await database.users.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "skills": normalized,
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )
    return {"skills": normalized}

@router.put("/me/profile")
async def update_profile(request: UpdateProfileRequest, user: dict = Depends(get_current_user)):
    # Validate work_type
    if request.work_type not in ["remote", "hybrid", "onsite"]:
        request.work_type = "onsite"
        
    profile_data = request.dict()
    
    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
        
    # Update profile
    await database.users.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "profile": profile_data, 
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )
    return profile_data

@router.post("/me/upload")
async def upload_file(
    file: UploadFile = File(...), 
    type: str = Form(...), # avatar or resume
    user: dict = Depends(get_current_user)
):
    if type not in ["avatar", "resume"]:
        raise HTTPException(status_code=400, detail="Invalid upload type")
        
    # Validate file extension/size
    ext = os.path.splitext(file.filename)[1].lower()
    if type == "avatar":
        if ext not in [".png", ".jpg", ".jpeg", ".webp"]:
            raise HTTPException(status_code=400, detail="Invalid image format")
        
    if type == "resume":
        if ext not in [".pdf"]:
            raise HTTPException(status_code=400, detail="Resume must be PDF")

    # Generate filename
    filename = f"{user['_id']}_{type}_{uuid.uuid4().hex[:8]}{ext}"
    file_path = os.path.join("uploads", filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    # Construct URL from BACKEND_URL env var (set in production)
    url = f"{BACKEND_URL}/uploads/{filename}"
    
    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
        
    # Update user profile
    field = "avatar_url" if type == "avatar" else "resume_url"
    await database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {f"profile.{field}": url}}
    )
    
    return {"url": url}
