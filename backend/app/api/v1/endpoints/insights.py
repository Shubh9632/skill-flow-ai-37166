from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import logging
import os
import json
from app.services.gemini_service import gemini_generate
from app.api.v1.endpoints.auth import get_current_user, get_optional_user
from app.api.v1.endpoints.analyze import analyze_skills_logic
from app.services.rate_limiter import check_rate_limit
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

class InsightResponse(BaseModel):
    one_line: str
    data: Dict[str, Any]

class InsightRequest(BaseModel):
    skills: List[str]


async def get_optional_user(request: Request) -> Optional[dict]:
    """
    Optional auth dependency — returns the Clerk user if a valid Bearer token
    is present, or None if the request is unauthenticated / token is invalid.
    Use on endpoints that should work both with and without a Clerk session.
    """
    try:
        return await get_current_user(request)
    except HTTPException:
        return None


@router.post("/insights", response_model=InsightResponse)
async def get_insights(request: InsightRequest, token_user: Optional[dict] = Depends(get_optional_user)):
    try:
        # Determine user identity for rate limiting
        if token_user:
            user_id = token_user["user_id"]
            await check_rate_limit("insights", user_id)
        else:
            # Anonymous — IP-based limit handled by middleware; use a global bucket
            user_id = "anonymous"
        check_insight_rate_limit = None  # unused now
        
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
