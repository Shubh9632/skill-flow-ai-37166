"""
auth.py — Clerk JWKS-based authentication for Skill-Flow-AI.

Protected routes use `get_current_user` (RS256 / Clerk only).
The legacy /register and /login routes use a local HS256 token for
email-password users. They are completely isolated from the Clerk flow.
"""

import os
import time
import uuid
import shutil
import logging

import httpx
from jose import jwt, JWTError, ExpiredSignatureError
from passlib.context import CryptContext
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form, status, Request
from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional, Dict
from datetime import datetime, timezone, timedelta
from bson import ObjectId

from app.database import db, get_db
from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# JWKS Cache — fetches Clerk public keys, caches for 1 hour
# ---------------------------------------------------------------------------

JWKS_URL: str = settings.CLERK_JWKS_URL or "https://api.clerk.dev/v1/jwks"
_CACHE_TTL_SECS: int = 3600  # 1 hour

_jwks_cache: Optional[dict] = None
_jwks_last_fetched: float = 0.0


async def _fetch_jwks() -> dict:
    """Retrieve JWKS from Clerk and update the in-process cache."""
    global _jwks_cache, _jwks_last_fetched

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(JWKS_URL)
            resp.raise_for_status()
            data = resp.json()

        if not isinstance(data, dict) or "keys" not in data:
            raise ValueError(f"Malformed JWKS response (missing 'keys'): {data!r}")

        _jwks_cache = data
        _jwks_last_fetched = time.time()
        logger.info("JWKS refreshed — %d key(s) loaded", len(data["keys"]))
        return _jwks_cache

    except Exception as exc:
        logger.error("Failed to fetch JWKS from %s: %s", JWKS_URL, exc)
        # Return stale cache if available rather than crashing
        if _jwks_cache:
            logger.warning("Returning stale JWKS cache as fallback")
            return _jwks_cache
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable (JWKS fetch failed)",
        )


async def get_jwks() -> dict:
    """Return JWKS, using cache when still fresh."""
    now = time.time()
    if _jwks_cache and (now - _jwks_last_fetched) < _CACHE_TTL_SECS:
        return _jwks_cache
    return await _fetch_jwks()


# ---------------------------------------------------------------------------
# Core dependency: get_current_user (Clerk RS256 only)
# ---------------------------------------------------------------------------

async def get_current_user(request: Request) -> dict:
    """
    FastAPI dependency — verifies a Clerk-issued RS256 JWT.

    Returns a dict with at minimum:
        { "user_id": "<clerk sub>", "email": "<email or None>", ... }

    Raises:
        401 — missing / expired / invalid token
        503 — JWKS unavailable (network issue)
    """
    # 1. Extract Bearer token
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        logger.warning("Auth failed: missing or malformed Authorization header")
        raise HTTPException(status_code=401, detail="Missing or invalid token")

    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty bearer token")

    try:
        # 2. Decode header (no signature check) to get kid + alg
        try:
            unverified_header = jwt.get_unverified_header(token)
        except JWTError as exc:
            logger.warning("Could not decode token header: %s", exc)
            raise HTTPException(status_code=401, detail="Invalid token format")

        alg = unverified_header.get("alg", "")
        kid = unverified_header.get("kid", "")

        if alg != "RS256":
            logger.warning("Rejected token with unsupported algorithm: %s", alg)
            raise HTTPException(status_code=401, detail="Unsupported token algorithm")

        if not kid:
            raise HTTPException(status_code=401, detail="Token missing key ID (kid)")

        # 3. Fetch JWKS and find matching key
        jwks = await get_jwks()
        matching_key = next(
            (k for k in jwks.get("keys", []) if k.get("kid") == kid),
            None,
        )
        if matching_key is None:
            logger.error("No JWKS key matched kid=%s (available: %s)",
                         kid, [k.get("kid") for k in jwks.get("keys", [])])
            raise HTTPException(status_code=401, detail="Public key not found for token")

        # 4. Build minimal RSA key dict for python-jose
        rsa_key = {
            "kty": matching_key["kty"],
            "kid": matching_key["kid"],
            "use": matching_key.get("use", "sig"),
            "n":   matching_key["n"],
            "e":   matching_key["e"],
        }

        # 5. Verify signature and decode claims
        payload = jwt.decode(
            token,
            rsa_key,
            algorithms=["RS256"],
            options={
                "verify_aud":     False,   # Clerk tokens have no aud by default
                "verify_at_hash": False,
                "verify_nbf":     False,
                "verify_iss":     bool(settings.CLERK_ISSUER),
            },
            issuer=settings.CLERK_ISSUER or None,
        )
        logger.info("Clerk JWT verified OK")

        # 6. Extract identity
        user_id: Optional[str] = payload.get("sub")
        email: Optional[str] = (
            payload.get("email")
            or payload.get("primary_email_address")
        )

        if not user_id:
            raise HTTPException(status_code=401, detail="Token payload missing subject (sub)")

        # 7. Resolve / create user record in MongoDB
        database = await get_db()
        if database is None:
            logger.warning("DB unavailable — returning minimal fallback user object")
            return {
                "_id": user_id,
                "clerk_id": user_id,
                "email": email or "",
                "skills": [],
                "profile": {},
                "is_fallback": True,
            }

        users_col = database.users
        user = await users_col.find_one({"clerk_id": user_id})

        # Migrate legacy email-keyed records
        if user is None and email:
            user = await users_col.find_one({"email": email})
            if user:
                await users_col.update_one(
                    {"_id": user["_id"]},
                    {"$set": {"clerk_id": user_id}},
                )
                logger.info("Migrated legacy user %s → clerk_id=%s", email, user_id)

        if user is None:
            # First-time Clerk login — return a provisional user object
            logger.info("New Clerk user (no DB record yet): %s", user_id)
            return {
                "_id": user_id,
                "clerk_id": user_id,
                "email": email or "",
                "skills": [],
                "profile": {},
                "is_new": True,
            }

        return user

    # ---- Error hierarchy (order matters) ----------------------------------
    except HTTPException:
        raise  # pass-through already-classified errors

    except ExpiredSignatureError:
        logger.warning("Rejected expired Clerk token")
        raise HTTPException(status_code=401, detail="Token expired")

    except JWTError as exc:
        logger.warning("Clerk JWT verification failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid token")

    except Exception as exc:
        logger.error("Unexpected auth error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error during authentication")


# ---------------------------------------------------------------------------
# Optional auth dependency (for endpoints accessible without login)
# ---------------------------------------------------------------------------

async def get_optional_user(request: Request) -> Optional[dict]:
    """
    Like get_current_user but returns None instead of raising when unauthenticated.
    Use on endpoints that are usable both with and without a Clerk session.
    """
    try:
        return await get_current_user(request)
    except HTTPException:
        return None


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class Education(BaseModel):
    school: str
    degree: str
    start_year: int
    end_year: int


class Experience(BaseModel):
    company: str
    title: str
    start: str          # YYYY-MM
    end: Optional[str] = None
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
    country: str = "IN"
    preferred_locations: List[str] = []
    work_type: str = "onsite"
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


class UpdateSkillsRequest(BaseModel):
    skills: List[str]


class UpdateProfileRequest(UserProfile):
    pass


# ---------------------------------------------------------------------------
# Legacy local-auth models (kept for /register and /login only)
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    email: str
    password: str
    full_name: str = Field(..., max_length=80)
    country: str = "IN"


class Token(BaseModel):
    access_token: str
    token_type: str


# ---------------------------------------------------------------------------
# Legacy local-auth helpers (HS256 — ONLY for /register and /login)
# These must NEVER be used in the Clerk verification path.
# ---------------------------------------------------------------------------

_SECRET_KEY: str = settings.SECRET_KEY
_ALGORITHM: str = "HS256"
_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

_pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def _verify_password(plain: str, hashed: str) -> bool:
    return _pwd_context.verify(plain, hashed)


def _hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def _create_local_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=15)
    )
    to_encode["exp"] = expire
    return jwt.encode(to_encode, _SECRET_KEY, algorithm=_ALGORITHM)


# ---------------------------------------------------------------------------
# Legacy /register and /login routes (email + password, local HS256 tokens)
# ---------------------------------------------------------------------------

BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")


@router.post("/register", response_model=Token)
async def register(request: SignupRequest):
    if len(request.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    existing = await database.users.find_one({"email": request.email.lower()})
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")

    profile = UserProfile(
        full_name=request.full_name.strip(),
        country=request.country.upper(),
        preferences=UserPreferences(country=request.country.upper()),
    )

    new_user = {
        "email": request.email.lower(),
        "password_hash": _hash_password(request.password),
        "skills": [],
        "profile": profile.dict(),
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    await database.users.insert_one(new_user)

    token = _create_local_token(
        data={"sub": new_user["email"]},
        expires_delta=timedelta(minutes=_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login", response_model=Token)
async def login(request: LoginRequest):
    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    user = await database.users.find_one({"email": request.email.lower()})
    if not user or not _verify_password(request.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    token = _create_local_token(
        data={"sub": user["email"]},
        expires_delta=timedelta(minutes=_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": token, "token_type": "bearer"}


# ---------------------------------------------------------------------------
# Protected profile routes (all use Clerk auth via get_current_user)
# ---------------------------------------------------------------------------

@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    profile = user.get("profile", {})
    merged = {**UserProfile().dict(), **profile}
    return {
        "email": user.get("email", ""),
        "skills": user.get("skills", []),
        "profile": merged,
    }


@router.put("/me/skills")
async def update_skills(
    request: UpdateSkillsRequest,
    user: dict = Depends(get_current_user),
):
    normalized = list(set(s.strip().lower() for s in request.skills if s.strip()))

    if len(normalized) > 50:
        raise HTTPException(status_code=400, detail="Max 50 skills allowed")
    for s in normalized:
        if len(s) > 30:
            raise HTTPException(status_code=400, detail=f"Skill '{s}' exceeds 30-character limit")

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    await database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"skills": normalized, "updated_at": datetime.now(timezone.utc)}},
    )
    return {"skills": normalized}


@router.put("/me/profile")
async def update_profile(
    request: UpdateProfileRequest,
    user: dict = Depends(get_current_user),
):
    if request.work_type not in ("remote", "hybrid", "onsite"):
        request.work_type = "onsite"

    profile_data = request.dict()

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    await database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"profile": profile_data, "updated_at": datetime.now(timezone.utc)}},
    )
    return profile_data


@router.post("/me/upload")
async def upload_file(
    file: UploadFile = File(...),
    type: str = Form(...),
    user: dict = Depends(get_current_user),
):
    if type not in ("avatar", "resume"):
        raise HTTPException(status_code=400, detail="Invalid upload type")

    ext = os.path.splitext(file.filename or "")[1].lower()

    if type == "avatar" and ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="Invalid image format")
    if type == "resume" and ext != ".pdf":
        raise HTTPException(status_code=400, detail="Resume must be a PDF")

    filename = f"{user['_id']}_{type}_{uuid.uuid4().hex[:8]}{ext}"
    file_path = os.path.join("uploads", filename)
    with open(file_path, "wb") as buf:
        shutil.copyfileobj(file.file, buf)

    url = f"{BACKEND_URL}/uploads/{filename}"

    database = await get_db()
    if database is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    field = "avatar_url" if type == "avatar" else "resume_url"
    await database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {f"profile.{field}": url}},
    )
    return {"url": url}
