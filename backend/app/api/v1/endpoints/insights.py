from fastapi import APIRouter, HTTPException, Depends, Header
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import logging
import os
import json
import time
from app.services.gemini_service import gemini_generate
from app.api.v1.endpoints.auth import get_current_user
from app.api.v1.endpoints.analyze import analyze_skills_logic
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

INSIGHT_REQS_PER_MIN = settings.INSIGHT_REQS_PER_MIN

# In-memory rate limiting (simple implementation for demo)
# In production, use Redis or similar
request_counts = {}
insight_timestamps: Dict[str, list] = {}


def check_insight_rate_limit(user_id: str):
    now = time.time()
    if user_id not in insight_timestamps:
        insight_timestamps[user_id] = []

    # Remove timestamps older than 1 minute
    insight_timestamps[user_id] = [t for t in insight_timestamps[user_id] if now - t < 60]

    if len(insight_timestamps[user_id]) >= INSIGHT_REQS_PER_MIN:
        raise HTTPException(status_code=429, detail="Rate limit exceeded (max {} per minute)".format(INSIGHT_REQS_PER_MIN))

    insight_timestamps[user_id].append(now)

class InsightResponse(BaseModel):
    one_line: str
    data: Dict[str, Any]

class InsightRequest(BaseModel):
    skills: List[str]


async def get_optional_user(authorization: Optional[str] = Header(None)) -> Optional[dict]:
    """
    Optional auth dependency:
    - If a valid Bearer token is provided, returns the current user.
    - If missing/invalid, returns None instead of raising, so the endpoint can be used without backend auth.
    This keeps compatibility with the legacy JWT auth while allowing Clerk-only frontends to call insights.
    """
    if not authorization:
        return None
    try:
        # Reuse existing auth logic; FastAPI will inject the header value here
        return await get_current_user(authorization=authorization)
    except HTTPException:
        # Treat invalid token the same as anonymous for this endpoint
        return None


@router.post("/insights", response_model=InsightResponse)
async def get_insights(request: InsightRequest, user: Optional[dict] = Depends(get_optional_user)):
    try:
        # Use real user id when available, otherwise fall back to an anonymous bucket
        user_id = str(user.get("_id", "anonymous")) if user else "anonymous"
        check_insight_rate_limit(user_id)
        
        user_skills = request.skills
        if not user_skills:
            raise HTTPException(status_code=422, detail="No skills provided.")
        
        # Analyze skills to get top match
        analysis = analyze_skills_logic(user_skills)
        
        matches = analysis.get("matches", [])
        if not matches:
            # Fallback if no matches found
            top_match = {"role": "Generalist", "score": 0, "missing": []}
        else:
            top_match = matches[0]
            
        # Prepare prompts
        system_prompt = """You are an AI career coach. Be concise, factual, and actionable.
    Use ONLY the provided user skills and analyzer output. Do not invent jobs.
    Return BOTH: (1) a one-line insight sentence and (2) a structured JSON payload."""

        user_prompt = f"""User skills: {json.dumps(user_skills)}
    Top analyzed role: {top_match.get('role')}
    Score: {top_match.get('score')}
    Missing skills: {json.dumps(top_match.get('missing'))}

    Produce:
    1) one_line: short sentence like:
    "Based on your current skills, you're best suited for <ROLE> roles. Add <MISSING_COMMA_LIST> to reach <TARGET>% compatibility."
    - TARGET_% = min(90, round((score*100)+ (min(len(missing),3)*3)))

    2) json:
    {{
      "role": "<ROLE>",
      "current_score": <0-100>,
      "target_score": <TARGET_%>,
      "missing": ["..."],
      "next_steps": [
        {{"skill":"", "why":"", "resource":{{"title":"", "type":"doc|video|course", "url":""}}}}
      ]
    }}

    Output EXACTLY:
    {{
      "one_line":"...",
      "data":{{...}}
    }}"""
        
        # Call Gemini
        response = await gemini_generate(system_prompt, user_prompt, json_mode=True)
        
        # Validate response structure
        if isinstance(response, str):
            logger.warning("Gemini returned string, attempting fallback construction")
            
            # Try to parse string as JSON one last time (in case gemini_service failed but it is valid JSON)
            try:

                import re
                match = re.search(r'\{.*\}', response, re.DOTALL)
                if match:
                    parsed = json.loads(match.group(0))
                    return InsightResponse(
                        one_line=parsed.get("one_line", "Insights generated."),
                        data=parsed.get("data", {})
                    )
            except:
                pass

            return InsightResponse(
                one_line=response[:100] + "...",
                data={
                    "role": top_match.get("role", "Unknown"),
                    "current_score": int(top_match.get("score", 0)),
                    "target_score": 0,
                    "missing": top_match.get("missing", []),
                    "next_steps": []
                }
            )
            
        return InsightResponse(
            one_line=response.get("one_line", "Insights generated."),
            data=response.get("data", {})
        )
        
    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e)
        if "Quota Exceeded" in error_msg:
             raise HTTPException(status_code=429, detail="AI Usage Limit Exceeded. Please try again later or update API Key.")
        logger.error(f"Error generating insights: {e}")
        with open("error_debug.txt", "w") as f:
            import traceback
            f.write(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to generate insights: {str(e)}")
