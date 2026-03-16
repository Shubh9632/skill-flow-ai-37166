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

from app.database import db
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

CLERK_JWKS = None

async def get_clerk_jwks():
    global CLERK_JWKS
    if CLERK_JWKS:
        return CLERK_JWKS
    
    # Priority 1: Explicitly configured JWKS URL
    if settings.CLERK_JWKS_URL:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(settings.CLERK_JWKS_URL)
                if resp.status_code == 200:
                    CLERK_JWKS = resp.json()
                    return CLERK_JWKS
        except Exception as e:
            logger.error(f"Error fetching Clerk JWKS from {settings.CLERK_JWKS_URL}: {e}")

    # Priority 2: Derive from Publishable Key (Legacy/Auto)
    pk = settings.VITE_CLERK_PUBLISHABLE_KEY or os.getenv("CLERK_PUBLISHABLE_KEY") or ""
    if pk.startswith("pk_test_") or pk.startswith("pk_live_"):
        try:
            parts = pk.split("_")
            if len(parts) >= 3:
                b64_str = parts[2]
                b64_str += "=" * ((4 - len(b64_str) % 4) % 4)
                domain = base64.b64decode(b64_str).decode("utf-8")
                if domain.endswith("$"):
                    domain = domain[:-1]
                url = f"https://{domain}/.well-known/jwks.json"
                logger.info(f"Derived Clerk JWKS URL: {url} from PK: {pk[:10]}...")
                async with httpx.AsyncClient() as client:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        CLERK_JWKS = resp.json()
                        logger.info(f"Successfully fetched Clerk JWKS. Found {len(CLERK_JWKS.get('keys', []))} keys.")
                        return CLERK_JWKS
                    else:
                        logger.error(f"Failed to fetch Clerk JWKS from {url}: {resp.status_code}")
        except Exception as e:
            logger.error(f"Error fetching Clerk JWKS from derived URL: {e}")
    else:
        logger.warning(f"No valid Clerk Publishable Key found in settings. Key starts with: {pk[:5] if pk else 'None'}")
    return None


async def get_current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        logger.warning(f"Invalid Authorization header: {authorization[:20] if authorization else 'None'}...")
        raise HTTPException(status_code= status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    
    # Check if it's a Clerk token
    try:
        unverified_header = jwt.get_unverified_header(token)
        logger.info(f"Token Header: {unverified_header} | Token Start: {token[:15]}...")
        
        # Clerk tokens use RS256. Legacy uses HS256.
        alg = unverified_header.get("alg")
        kid = unverified_header.get("kid")
        
        if alg == "RS256" or kid:
            logger.info(f"Attempting Clerk verification (alg={alg}, kid={kid})")
            jwks = await get_clerk_jwks()
            if not jwks:
                logger.error("Clerk JWKS not available. Check VITE_CLERK_PUBLISHABLE_KEY or CLERK_JWKS_URL.")
                # We don't raise 500 here to allow fallback if somehow relevant, 
                # but usually this is a fatal config error for Clerk apps.
            else:
                keys = jwks.get("keys", [])
                rsa_key = None
                
                if kid:
                    rsa_key = next((k for k in keys if k.get("kid") == kid), None)
                elif keys:
                    # Fallback: try the first key if kid is missing but it's RS256
                    rsa_key = keys[0]
                    logger.info("No kid in header, trying first key in JWKS")

                if rsa_key:
                    try:
                        issuer = settings.CLERK_ISSUER
                        payload = jwt.decode(
                            token, 
                            rsa_key, 
                            algorithms=["RS256"], 
                            issuer=issuer,
                            options={
                                "verify_aud": False, 
                                "verify_at_hash": False, 
                                "verify_nbf": False,
                                "verify_iss": bool(issuer)
                            }
                        )
                        logger.info("Clerk token verified successfully")
                        
                        email = payload.get("email") or payload.get("primary_email_address")
                        clerk_id = payload.get("sub")
                        
                        user = await db.db.users.find_one({"clerk_id": clerk_id})
                        if not user and email:
                            user = await db.db.users.find_one({"email": email})
                            if user:
                                await db.db.users.update_one({"_id": user["_id"]}, {"$set": {"clerk_id": clerk_id}})
                        
                        if not user:
                            logger.info(f"Auto-creating user object for: {email or clerk_id}")
                            return {
                                "_id": clerk_id,
                                "clerk_id": clerk_id,
                                "email": email or f"{clerk_id}@clerk.user",
                                "skills": [],
                                "profile": {},
                                "created_at": datetime.now(timezone.utc)
                            }
                        return user
                    except jwt.ExpiredSignatureError:
                        logger.warning("Clerk token expired")
                        raise HTTPException(status_code=401, detail="Session expired")
                    except JWTError as je:
                        logger.error(f"Clerk JWT validation error: {je}")
                        # If Clerk verification fails, we should NOT fallback to legacy if it was clearly a Clerk token
                        raise HTTPException(status_code=401, detail=f"Invalid Clerk token: {str(je)}")
                else:
                    logger.warning(f"No matching RSA key found for kid={kid}")
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.debug(f"Pre-verification check failed: {e}")
  
    # Fallback to custom JWT (Legacy)
    logger.info("Falling back to legacy JWT verification")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Legacy token missing sub")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired")
    except JWTError as je:
        logger.warning(f"Legacy JWT verification failed: {je}")
        raise HTTPException(status_code=401, detail="Invalid token")
 
    user = await db.db.users.find_one({"email": email})
    if not user:
        logger.warning(f"Legacy user not found for email: {email}")
        raise HTTPException(status_code=401, detail="User not found")
        
    return user

# --- Routes ---

@router.post("/register", response_model=Token)
async def register(request: SignupRequest):
    # Validate password length
    if len(request.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    # Check existing
    existing = await db.db.users.find_one({"email": request.email.lower()})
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
    await db.db.users.insert_one(new_user)
    
    # Generate token
    access_token = create_access_token(
        data={"sub": new_user["email"]},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/login", response_model=Token)
async def login(request: LoginRequest):
    user = await db.db.users.find_one({"email": request.email.lower()})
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

    # Update both user.skills and profile.skills (mirroring)
    await db.db.users.update_one(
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
    
    # Update profile
    await db.db.users.update_one(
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
    
    # Update user profile
    field = "avatar_url" if type == "avatar" else "resume_url"
    await db.db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {f"profile.{field}": url}}
    )
    
    return {"url": url}
