"""
auth.py — Thin Clerk JWT verification layer for Skill-Flow-AI.

Design principle: get_current_user ONLY verifies the token and returns
{user_id, email}. All MongoDB user operations live in services/user_service.py.

JWKS enhancements:
  • 3-attempt retry with 0.5 s back-off on fetch failure
  • kid-miss auto-refresh: if the signing key isn't in cache, rotate once
    before failing with 401 (handles Clerk key rotation transparently)
"""

import asyncio
import os
import shutil
import time
import uuid
import logging

import httpx
from jose import jwt, JWTError, ExpiredSignatureError
from passlib.context import CryptContext
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form
from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional
from datetime import datetime, timezone, timedelta

from app.config import settings
from app.database import get_db

logger = logging.getLogger(__name__)
router = APIRouter()

# ---------------------------------------------------------------------------
# JWKS — 1-hour cache, 3-attempt retry, kid-miss auto-refresh
# ---------------------------------------------------------------------------

JWKS_URL: str = settings.CLERK_JWKS_URL or "https://api.clerk.dev/v1/jwks"
_CACHE_TTL   = 3600    # seconds
_FETCH_RETRIES = 3
_RETRY_SLEEP   = 0.5   # seconds between attempts

_jwks_cache: Optional[dict]  = None
_jwks_last_fetched: float    = 0.0


async def _fetch_jwks() -> dict:
    """Fetch JWKS with up to 3 retries.  Updates in-process cache on success."""
    global _jwks_cache, _jwks_last_fetched

    last_exc: Exception = RuntimeError("JWKS fetch not attempted")
    for attempt in range(_FETCH_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(JWKS_URL)
                resp.raise_for_status()
                data = resp.json()

            if not isinstance(data, dict) or "keys" not in data:
                raise ValueError(f"Malformed JWKS (missing 'keys'): {data!r}")

            _jwks_cache       = data
            _jwks_last_fetched = time.time()
            logger.info("JWKS refreshed — %d key(s) loaded", len(data["keys"]))
            return _jwks_cache

        except Exception as exc:
            last_exc = exc
            logger.warning("JWKS fetch attempt %d/%d failed: %s", attempt + 1, _FETCH_RETRIES, exc)
            if attempt < _FETCH_RETRIES - 1:
                await asyncio.sleep(_RETRY_SLEEP)

    # All retries exhausted — use stale cache if we have one
    if _jwks_cache:
        logger.warning("JWKS fetch failed after %d attempts; using stale cache", _FETCH_RETRIES)
        return _jwks_cache

    raise HTTPException(
        status_code=503,
        detail="Authentication service temporarily unavailable (JWKS fetch failed)",
    )


async def get_jwks(force_refresh: bool = False) -> dict:
    """Return JWKS from cache (refreshing when stale or forced)."""
    now = time.time()
    if not force_refresh and _jwks_cache and (now - _jwks_last_fetched) < _CACHE_TTL:
        return _jwks_cache
    return await _fetch_jwks()


def _find_key(jwks: dict, kid: str) -> Optional[dict]:
    return next(
        (k for k in jwks.get("keys", []) if k.get("kid") == kid),
        None,
    )


# ---------------------------------------------------------------------------
# Core dependency — JWT verification ONLY, zero DB calls
# ---------------------------------------------------------------------------

async def get_current_user(request: Request) -> dict:
    """
    Verifies a Clerk-issued RS256 JWT from the Authorization header.

    Returns:
        {"user_id": str, "email": Optional[str]}

    Raises:
        401 — missing / invalid / expired token, unsupported algorithm
        503 — JWKS unavailable
    """
    # 1. Extract Bearer token
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid token")

    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty bearer token")

    try:
        # 2. Decode header without verification for kid + alg
        try:
            unverified_header = jwt.get_unverified_header(token)
        except JWTError as exc:
            logger.warning("Bad token header: %s", exc)
            raise HTTPException(status_code=401, detail="Invalid token format")

        alg = unverified_header.get("alg", "")
        kid = unverified_header.get("kid", "")

        if alg != "RS256":
            logger.warning("Rejected non-RS256 token (alg=%s)", alg)
            raise HTTPException(status_code=401, detail="Unsupported token algorithm")

        if not kid:
            raise HTTPException(status_code=401, detail="Token missing key ID (kid)")

        # 3. Find matching JWKS key
        jwks = await get_jwks()
        matching_key = _find_key(jwks, kid)

        # 3a. kid not in cache → try one forced refresh (handles Clerk key rotation)
        if matching_key is None:
            logger.info("kid=%s not in JWKS cache — attempting forced refresh", kid)
            jwks = await get_jwks(force_refresh=True)
            matching_key = _find_key(jwks, kid)

        if matching_key is None:
            logger.error(
                "kid=%s not found after refresh. Available kids: %s",
                kid, [k.get("kid") for k in jwks.get("keys", [])],
            )
            raise HTTPException(status_code=401, detail="Public key not found for token")

        # 4. Build RSA key dict
        rsa_key = {
            "kty": matching_key["kty"],
            "kid": matching_key["kid"],
            "use": matching_key.get("use", "sig"),
            "n":   matching_key["n"],
            "e":   matching_key["e"],
        }

        # 5. Verify signature and decode claims — NO leeway argument
        payload = jwt.decode(
            token,
            rsa_key,
            algorithms=["RS256"],
            issuer=settings.CLERK_ISSUER or None,
            options={
                "verify_aud":     False,
                "verify_at_hash": False,
                "verify_nbf":     False,
                "verify_iss":     bool(settings.CLERK_ISSUER),
            },
        )

        # 6. Extract claims
        user_id: Optional[str] = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Token payload missing subject (sub)")

        email: Optional[str] = (
            payload.get("email") or payload.get("primary_email_address")
        )

        logger.info("Auth OK — user_id=%s", user_id)
        return {"user_id": user_id, "email": email}

    # ---- Error hierarchy -----------------------------------------------
    except HTTPException:
        raise
    except ExpiredSignatureError:
        logger.warning("Rejected expired token")
        raise HTTPException(status_code=401, detail="Token expired")
    except JWTError as exc:
        logger.warning("JWT verification failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid token")
    except Exception as exc:
        logger.error("Unexpected auth error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error during authentication")


# ---------------------------------------------------------------------------
# Optional auth — returns None instead of raising for unauthenticated callers
# ---------------------------------------------------------------------------

async def get_optional_user(request: Request) -> Optional[dict]:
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
    start: str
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

class UpdateSkillsRequest(BaseModel):
    skills: List[str]

class UpdateProfileRequest(UserProfile):
    pass

# Legacy local-auth models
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
# ---------------------------------------------------------------------------

_SECRET_KEY = settings.SECRET_KEY
_ALGORITHM  = "HS256"
_ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24

_pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def _verify_password(plain: str, hashed: str) -> bool:
    return _pwd_context.verify(plain, hashed)

def _hash_password(password: str) -> str:
    return _pwd_context.hash(password)

def _create_local_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=15))
    to_encode["exp"] = expire
    return jwt.encode(to_encode, _SECRET_KEY, algorithm=_ALGORITHM)


# ---------------------------------------------------------------------------
# Legacy /register and /login routes
# ---------------------------------------------------------------------------

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")


@router.post("/register", response_model=Token)
async def register(request: SignupRequest):
    if len(request.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")

    database = await get_db()
    if database is None:
        raise HTTPException(503, "Database unavailable")

    if await database.users.find_one({"email": request.email.lower()}):
        raise HTTPException(409, "Email already registered")

    profile = UserProfile(
        full_name=request.full_name.strip(),
        country=request.country.upper(),
        preferences=UserPreferences(country=request.country.upper()),
    )
    now = datetime.now(timezone.utc)
    new_user = {
        "email":         request.email.lower(),
        "password_hash": _hash_password(request.password),
        "skills":        [],
        "profile":       profile.dict(),
        "created_at":    now,
        "updated_at":    now,
    }
    await database.users.insert_one(new_user)

    token = _create_local_token(
        {"sub": new_user["email"]},
        timedelta(minutes=_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login", response_model=Token)
async def login(request: LoginRequest):
    database = await get_db()
    if database is None:
        raise HTTPException(503, "Database unavailable")

    user = await database.users.find_one({"email": request.email.lower()})
    if not user or not _verify_password(request.password, user.get("password_hash", "")):
        raise HTTPException(401, "Incorrect email or password")

    token = _create_local_token(
        {"sub": user["email"]},
        timedelta(minutes=_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": token, "token_type": "bearer"}


# ---------------------------------------------------------------------------
# Protected profile routes — delegate DB work to user_service
# ---------------------------------------------------------------------------

from app.services import user_service


@router.get("/me")
async def get_me(token_user: dict = Depends(get_current_user)):
    user = await user_service.get_or_create_user(
        token_user["user_id"], token_user.get("email")
    )
    profile = user.get("profile", {})
    merged  = {**UserProfile().dict(), **profile}
    return {"email": user.get("email", ""), "skills": user.get("skills", []), "profile": merged}


@router.put("/me/skills")
async def update_skills(
    request: UpdateSkillsRequest,
    token_user: dict = Depends(get_current_user),
):
    normalized = list(set(s.strip().lower() for s in request.skills if s.strip()))
    if len(normalized) > 50:
        raise HTTPException(400, "Max 50 skills allowed")
    for s in normalized:
        if len(s) > 30:
            raise HTTPException(400, f"Skill '{s}' exceeds 30-character limit")

    try:
        return await user_service.update_user_skills(token_user["user_id"], normalized)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))


@router.put("/me/profile")
async def update_profile(
    request: UpdateProfileRequest,
    token_user: dict = Depends(get_current_user),
):
    if request.work_type not in ("remote", "hybrid", "onsite"):
        request.work_type = "onsite"
    try:
        return await user_service.update_user_profile(token_user["user_id"], request.dict())
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))


@router.post("/me/upload")
async def upload_file(
    file: UploadFile = File(...),
    type: str = Form(...),
    token_user: dict = Depends(get_current_user),
):
    if type not in ("avatar", "resume"):
        raise HTTPException(400, "Invalid upload type")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if type == "avatar" and ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Invalid image format")
    if type == "resume" and ext != ".pdf":
        raise HTTPException(400, "Resume must be a PDF")

    filename  = f"{token_user['user_id']}_{type}_{uuid.uuid4().hex[:8]}{ext}"
    file_path = os.path.join("uploads", filename)
    with open(file_path, "wb") as buf:
        shutil.copyfileobj(file.file, buf)

    url = f"{BACKEND_URL}/uploads/{filename}"
    try:
        if type == "avatar":
            await user_service.update_user_avatar(token_user["user_id"], url)
        else:
            await user_service.update_user_resume(token_user["user_id"], url)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))

    return {"url": url}
