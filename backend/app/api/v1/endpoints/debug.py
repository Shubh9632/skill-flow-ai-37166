from fastapi import APIRouter, Depends, HTTPException
from typing import Dict, Any
import httpx
import logging
from app.api.v1.endpoints.auth import get_current_user
from app.config import settings
from app.services.gemini_service import gemini_generate

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/status")
async def get_debug_status(user: dict = Depends(get_current_user)):
    """
    Diagnostic endpoint to check API keys and connectivity for Groq and JSearch.
    """
    results = {
        "groq": {"status": "unknown", "message": ""},
        "jsearch": {"status": "unknown", "message": ""},
        "config": {
            "groq_key_set": bool(settings.GROQ_API_KEY),
            "jsearch_key_set": bool(settings.RAPIDAPI_KEY),
            "clerk_jwks_set": bool(settings.CLERK_JWKS_URL)
        }
    }

    # 1. Test Groq
    if not settings.GROQ_API_KEY:
        results["groq"] = {"status": "error", "message": "GROQ_API_KEY is missing"}
    else:
        try:
            # Minimal prompt to test connectivity/quota
            await gemini_generate("You are a health check.", "Ping", json_mode=False)
            results["groq"] = {"status": "ok", "message": "Connectivity and quota verified"}
        except Exception as e:
            err_msg = str(e).lower()
            if "429" in err_msg or "quota" in err_msg or "limit" in err_msg:
                results["groq"] = {"status": "exhausted", "message": "Groq API quota exceeded"}
            elif "401" in err_msg or "invalid" in err_msg:
                results["groq"] = {"status": "unauthorized", "message": "Groq API key is invalid"}
            else:
                results["groq"] = {"status": "error", "message": str(e)}

    # 2. Test JSearch (RapidAPI)
    if not settings.RAPIDAPI_KEY:
        results["jsearch"] = {"status": "error", "message": "RAPIDAPI_KEY is missing"}
    else:
        try:
            headers = {
                "X-RapidAPI-Key": settings.RAPIDAPI_KEY,
                "X-RapidAPI-Host": settings.RAPIDAPI_HOST
            }
            async with httpx.AsyncClient() as client:
                # Minimal search to test connectivity/quota
                resp = await client.get(
                    "https://jsearch.p.rapidapi.com/search",
                    params={"query": "test", "page": "1", "num_pages": "1"},
                    headers=headers,
                    timeout=10.0
                )
                
                if resp.status_code == 200:
                    results["jsearch"] = {"status": "ok", "message": "Connectivity and quota verified"}
                elif resp.status_code == 429:
                    results["jsearch"] = {"status": "exhausted", "message": "JSearch API quota exceeded"}
                elif resp.status_code in [401, 403]:
                    results["jsearch"] = {"status": "unauthorized", "message": "RapidAPI key is invalid or unauthorized"}
                else:
                    results["jsearch"] = {"status": "error", "message": f"API returned {resp.status_code}: {resp.text[:100]}"}
        except Exception as e:
            results["jsearch"] = {"status": "error", "message": str(e)}

    return results
