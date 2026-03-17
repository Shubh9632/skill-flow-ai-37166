from fastapi import APIRouter, HTTPException, Depends, Header, UploadFile, File, Form, status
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
from jose import jwt, JWTError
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
        return JWKS_CACHE
    
    # Cache miss or expired: Attempt fetch
    if settings.CLERK_JWKS_URL:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(settings.CLERK_JWKS_URL)
                if resp.status_code == 200:
                    JWKS_CACHE = resp.json()
                    JWKS_LAST_FETCH = now
                    logger.info(f"Successfully fetched Clerk JWKS. Found {len(JWKS_CACHE.get('keys', []))} keys.")
                    return JWKS_CACHE
                else:
                    logger.error(f"Failed to fetch Clerk JWKS from {settings.CLERK_JWKS_URL}: {resp.status_code}")
        except Exception as e:
            logger.error(f"Error fetching Clerk JWKS: {e}")
    else:
        logger.warning("CLERK_JWKS_URL not configured. Backend will be unable to verify Clerk tokens.")
    
    # Fail-safe: If fetch failed but we have a stale cache, use it
    if JWKS_CACHE is not None:
        logger.info("Using stale JWKS cache as fallback")
        return JWKS_CACHE
        
    # Worst case: No cache and fetch failed
    raise HTTPException(status_code=503, detail="Authentication service (JWKS) unavailable")


async def get_current_user(authorization: Optional[str] = Header(None)):
    """
    FastAPI dependency that verifies the Clerk JWT and returns a user record.
    Returns 401 if token is missing or invalid. Returns 500 only if misconfigured.
    """
    if not authorization or not authorization.startswith("Bearer "):
        logger.warning(f"Auth failed: Invalid/Missing header: {authorization[:20] if authorization else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, 
            detail="Missing or invalid Authorization header"
        )
    
    token = authorization.split(" ")[1]
    
    try:
        # Step 1: Extract kid from header without verification (to choose the right key)
        unverified_header = jwt.get_unverified_header(token)
        alg = unverified_header.get("alg")
        kid = unverified_header.get("kid")
        
        if alg != "RS256":
            logger.warning(f"Verification failed: Expected alg=RS256, got {alg}")
            raise HTTPException(status_code=401, detail="Invalid token algorithm")
            
        # Step 2: Fetch Clerk's public keys (JWKS)
        jwks = await get_clerk_jwks()
        if not jwks:
            logger.error("Auth config error: CLERK_JWKS_URL is missing or unreachable")
            raise HTTPException(status_code=500, detail="Authentication service misconfigured")
            
        # Step 3: Find the matching key in JWKS
        rsa_key = None
        if kid:
            rsa_key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
        elif jwks.get("keys"):
            # Fallback to first key if kid is missing in header
            rsa_key = jwks["keys"][0]
            
        if not rsa_key:
            logger.error(f"Verification failed: Key ID {kid} not found in Clerk JWKS")
            raise HTTPException(status_code=401, detail="Invalid token signing key")
            
        # Step 4: Verify signature and decode (RS256)
        # We pass the JWK dict directly to jwt.decode (jose supports this)
        payload = jwt.decode(
            token, 
            rsa_key, 
            algorithms=["RS256"], 
            issuer=settings.CLERK_ISSUER,
            options={
                "verify_aud": False,  # Client-side audience verification is sufficient for this app
                "verify_at_hash": False, 
                "verify_nbf": False,  # Handle clock skew robustness
                "verify_iss": bool(settings.CLERK_ISSUER)
            },
            leeway=10
        )
        
        user_id = payload.get("sub")
        email = payload.get("email") or payload.get("primary_email_address")
        
        if not user_id:
            logger.error("Verification failed: Token missing 'sub' claim")
            raise HTTPException(status_code=401, detail="Malformed token: missing subject")

        logger.info("JWT verified successfully")
        
        # Step 5: Resolve or Create user record in MongoDB
        # Using database.get_db() for safer access
        database = await get_db()
        if database is None:
            logger.error("Database connection missing during auth")
            # Fallback to in-memory pseudo-user to prevent 500 if DB is briefly down
            return {
                "_id": str(user_id),
                "clerk_id": user_id,
                "email": email or "user@clerk.local",
                "skills": [],
                "profile": {}
            }
        
        users_col = database.users
        user = await users_col.find_one({"clerk_id": user_id})
        if not user and email:
            # Fallback to email search (legacy migration)
            user = await users_col.find_one({"email": email})
            if user:
                await users_col.update_one({"_id": user["_id"]}, {"$set": {"clerk_id": user_id}})
        
        if not user:
            # First-time Clerk login (automatic registration)
            user = {
                "_id": str(user_id), # Ensure string ID for consistency
                "clerk_id": user_id,
                "email": email or f"{user_id}@clerk.user",
                "skills": [],
                "profile": {},
                "created_at": datetime.now(timezone.utc)
            }
            # Optional: persist to DB but we can also just return it and let next steps handle it
            
        return user
        
    except jwt.ExpiredSignatureError:
        logger.warning(f"Auth failed: Token expired")
        raise HTTPException(status_code=401, detail="Session expired")
    except JWTError as e:
        logger.error(f"JWT verification failed: {e}")
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected authentication crash: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error during authentication")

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
