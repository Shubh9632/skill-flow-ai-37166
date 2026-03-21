"""
user_service.py — Single source of truth for all user DB operations.

Why this exists:
  `get_current_user` in auth.py now returns only {user_id, email} from the
  JWT. Any route that needs the full user record (skills, profile, etc.) must
  call this service. Controllers stay thin; DB logic stays here.

All functions are async and tolerant of temporary DB unavailability — they
return a provisional dict instead of crashing so the rest of the request can
still proceed.
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional

from app.database import get_db

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Provisional / minimal user skeleton returned when DB is unavailable
# ---------------------------------------------------------------------------

def _provisional(clerk_id: str, email: Optional[str] = None) -> dict:
    return {
        "_id":        clerk_id,
        "clerk_id":   clerk_id,
        "email":      email or "",
        "skills":     [],
        "profile":    {},
        "is_fallback": True,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def get_or_create_user(clerk_id: str, email: Optional[str] = None) -> dict:
    """
    Fetch the user record for `clerk_id`, creating one if it doesn't exist.
    Also handles migration of legacy email-keyed records.

    Returns a MongoDB document dict. Never raises — returns a provisional
    dict if the DB is unavailable.
    """
    try:
        database = await get_db()
        if database is None:
            logger.warning("get_or_create_user: DB unavailable, returning provisional user")
            return _provisional(clerk_id, email)

        col = database.users

        # Primary lookup by Clerk ID
        user = await col.find_one({"clerk_id": clerk_id})

        # Migrate legacy email-keyed record
        if user is None and email:
            user = await col.find_one({"email": email})
            if user:
                await col.update_one(
                    {"_id": user["_id"]},
                    {"$set": {"clerk_id": clerk_id}},
                )
                logger.info("Migrated legacy user %s → clerk_id=%s", email, clerk_id)

        # First-time login — create a new record
        if user is None:
            now = datetime.now(timezone.utc)
            new_user = {
                "clerk_id":   clerk_id,
                "email":      email or "",
                "skills":     [],
                "profile":    {
                    "full_name":        "",
                    "headline":         "",
                    "about":            "",
                    "current_role":     "",
                    "experience_years": 0,
                    "education":        [],
                    "experience":       [],
                    "location":         "",
                    "country":          "IN",
                    "preferred_locations": [],
                    "work_type":        "onsite",
                    "salary_expectation": {"currency": "INR", "min": 0, "max": 0},
                    "target_roles":     [],
                    "links":            {"github": "", "linkedin": "", "portfolio": "", "website": ""},
                    "preferences":      {"prefer_internships": True, "country": "IN"},
                    "avatar_url":       "",
                    "resume_url":       "",
                },
                "created_at": now,
                "updated_at": now,
                "is_new":     True,
            }
            result = await col.insert_one(new_user)
            new_user["_id"] = result.inserted_id
            logger.info("Created new user record for clerk_id=%s", clerk_id)
            return new_user

        return user

    except Exception as exc:
        logger.error("get_or_create_user error for clerk_id=%s: %s", clerk_id, exc, exc_info=True)
        return _provisional(clerk_id, email)


async def get_user_profile(clerk_id: str) -> Optional[dict]:
    """
    Return the full user document or None if not found / DB down.
    Does NOT create the user — use get_or_create_user for that.
    """
    try:
        database = await get_db()
        if database is None:
            return None
        return await database.users.find_one({"clerk_id": clerk_id})
    except Exception as exc:
        logger.error("get_user_profile error: %s", exc, exc_info=True)
        return None


async def update_user_skills(clerk_id: str, skills: List[str]) -> dict:
    """Persist a normalised skill list and return it."""
    database = await get_db()
    if database is None:
        raise RuntimeError("Database unavailable")

    now = datetime.now(timezone.utc)
    await database.users.update_one(
        {"clerk_id": clerk_id},
        {"$set": {"skills": skills, "updated_at": now}},
        upsert=True,
    )
    return {"skills": skills}


async def update_user_profile(clerk_id: str, profile: dict) -> dict:
    """Persist the profile sub-document and return it."""
    database = await get_db()
    if database is None:
        raise RuntimeError("Database unavailable")

    now = datetime.now(timezone.utc)
    await database.users.update_one(
        {"clerk_id": clerk_id},
        {"$set": {"profile": profile, "updated_at": now}},
        upsert=True,
    )
    return profile


async def update_user_avatar(clerk_id: str, url: str) -> None:
    database = await get_db()
    if database is None:
        raise RuntimeError("Database unavailable")
    await database.users.update_one(
        {"clerk_id": clerk_id},
        {"$set": {"profile.avatar_url": url, "updated_at": datetime.now(timezone.utc)}},
        upsert=True,
    )


async def update_user_resume(clerk_id: str, url: str) -> None:
    database = await get_db()
    if database is None:
        raise RuntimeError("Database unavailable")
    await database.users.update_one(
        {"clerk_id": clerk_id},
        {"$set": {"profile.resume_url": url, "updated_at": datetime.now(timezone.utc)}},
        upsert=True,
    )
