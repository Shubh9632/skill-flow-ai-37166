from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import List, Optional

router = APIRouter()

class AnalyzeRequest(BaseModel):
    skills: List[str]

from app.core.skills_data import ROLE_DEFINITIONS

def analyze_skills_logic(user_skills: List[str]) -> dict:
    user_skills = [s.lower() for s in user_skills]
    matches = []

    for role in ROLE_DEFINITIONS:
        required = [s.lower() for s in role["requiredSkills"]]
        matched = [s for s in required if s in user_skills]
        missing = [s for s in role["requiredSkills"] if s.lower() not in user_skills]
        
        # Avoid division by zero
        if not required:
            score = 0
        else:
            score = int((len(matched) / len(required)) * 100)
        
        matches.append({
            "role": role["name"],
            "score": score,
            "missing": missing,
            "description": role["description"],
            "categories": role["categories"]
        })
    
    # Sort by score desc
    matches.sort(key=lambda x: x["score"], reverse=True)
    
    # Calculate skill categories for the best match
    best_match = matches[0] if matches else None
    skill_categories = []
    
    if best_match:
        for cat in best_match["categories"]:
            cat_skills = [s.lower() for s in cat["skills"]]
            matched_in_cat = [s for s in cat_skills if s in user_skills]
            
            skill_categories.append({
                "name": cat["name"],
                "current": len(matched_in_cat),
                "required": len(cat["skills"])
            })

    return {
        "matches": matches[:5],  # Top 5 matches as requested
        "skillCategories": skill_categories,
        "readinessPercentage": best_match["score"] if best_match else 0
    }

@router.post("/analyze")
async def analyze_skills(request: AnalyzeRequest, authorization: Optional[str] = Header(None)):
    # Authorization is optional for this endpoint since it's stateless
    # if not authorization or not authorization.startswith("Bearer "):
    #     raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    return analyze_skills_logic(request.skills)
