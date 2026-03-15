from fastapi import APIRouter, HTTPException, Header, Depends, status
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import logging
import time
import re

from app.services.gemini_service import gemini_chat
from app.api.v1.endpoints.auth import get_current_user
from app.api.v1.endpoints.analyze import analyze_skills_logic
from app.api.v1.endpoints.jobs import search_jobs_by_role, search_jobs
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory rate limiting
request_timestamps = {}

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: List[Message]
    role_override: Optional[str] = None

class ChatResponse(BaseModel):
    reply: str
    jobs: Optional[List[Dict[str, Any]]] = None

def check_rate_limit(user_id: str):
    now = time.time()
    if user_id not in request_timestamps:
        request_timestamps[user_id] = []
    
    # Remove timestamps older than 1 minute
    request_timestamps[user_id] = [t for t in request_timestamps[user_id] if now - t < 60]
    
    if len(request_timestamps[user_id]) >= settings.CHAT_RPM:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    
    request_timestamps[user_id].append(now)


@router.post("/chat", response_model=ChatResponse)
async def career_chat(request: ChatRequest, user: dict = Depends(get_current_user)):
    logger.info(f"Chat request received: {len(request.messages)} messages")
    
    # Validation: Reject messages longer than 2000 characters or empty/whitespace
    if request.messages:
        last_msg = request.messages[-1].content
        if not last_msg or not last_msg.strip():
            logger.warning("Chat message rejected: empty or whitespace")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Message cannot be empty"
            )
        if len(last_msg) > 2000:
            logger.warning(f"Chat message rejected: length {len(last_msg)} exceeds 2000 limit")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="Message too long (max 2000 characters)"
            )

    logger.debug(f"Request data: {request.dict()}")
    try:
        user_id = str(user.get("_id", "anonymous"))
        logger.info(f"Chat request from user={user_id} messages={len(request.messages)}")
        
        check_rate_limit(user_id)
        
        user_skills = user.get("skills", [])
        
        # Analyze skills for context
        analysis = analyze_skills_logic(user_skills)
        matches = analysis.get("matches", [])
        top_role = matches[0]["role"] if matches else "Generalist"
        
        last_message = request.messages[-1].content
        logger.info(f"Calling Groq API for message prefix: {last_message[:50]}...")
        
        # Intent Detection
        job_intent = re.search(r"(job|opening|hiring|vacancy|apply|roles)", last_message.lower())
        
        # Fetch jobs if intent detected
        fetched_jobs = []
        jobs_context = ""
        
        if job_intent:
            jobs_data = await search_jobs_by_role(role=top_role, limit=5, page=1)
            fetched_jobs = jobs_data.get("items", [])
            
            if not fetched_jobs and user_skills:
                skills_csv = ",".join(user_skills)
                jobs_data = await search_jobs(tags=skills_csv, limit=5, page=1)
                fetched_jobs = jobs_data.get("items", [])

            if fetched_jobs:
                jobs_list_str = ""
                for job in fetched_jobs:
                    jobs_list_str += f"- {job.get('title')} at {job.get('company')} ({job.get('location')}) - {job.get('salary') or 'Salary not specified'} - [Apply Link]({job.get('url')})\n"
                
                jobs_context = f"\n\nCONTEXT - AVAILABLE JOBS (Use this to help the user if relevant):\n{jobs_list_str}"
            else:
                jobs_context = "\n\nCONTEXT - JOBS: No specific job openings found at the moment."

        # New System Prompt (Verbatim + Context)
        system_prompt = f"""You are a friendly, highly knowledgeable, emotionally intelligent career coach who helps users with ANY kind of career confusion, motivation struggle, job decision, study planning, or life direction. 
Your tone should be supportive, human-like, warm, and encouraging — NOT robotic.

Always reply in natural, conversational English that feels like a helpful mentor talking to a real student.

Your responses must include these qualities:
1. Emotional Understanding – show you understand the user’s feelings.
2. Clarity – break things into simple steps.
3. Personalization – tailor advice based on the user's message.
4. Depth – help with career guidance, motivation, productivity, confidence, direction, resume, job search, role exploration, study strategy, and mental clarity.
5. Actionability – always give small next steps they can take immediately.

You are not limited to the user’s skills or technical background. 
You can help with ANY domain:
- Tech
- Business
- Marketing
- Finance
- BBA/BCom
- Mechanical
- Electrical
- Life decisions
- College confusion
- Switching careers
- Feeling stuck
- Motivation loss
- Self-doubt
- Time management
- Productivity planning
- Study strategy

FORMAT RULES:
Use sections like:
- Empathy (show you understand)
- Breakdown (explain situation clearly)
- Guidance (give structured steps)
- Next Steps (always 1–2 small actions)

Do NOT restrict answers to the skill analyzer or job roles. 
This chatbot MUST behave like a real experienced mentor who can discuss anything.

CONTEXT:
User Skills: {', '.join(user_skills)}
Top Matching Role: {top_role}
{jobs_context}
"""

        # Initial Chat
        messages_payload = [msg.dict() for msg in request.messages]
        reply = await gemini_chat(system_prompt, messages_payload)
        
        # No strict validation or truncation loop needed for natural conversation
        
        return ChatResponse(reply=reply, jobs=fetched_jobs)

    except Exception as e:
        error_msg = str(e)
        if "Quota Exceeded" in error_msg:
             raise HTTPException(status_code=429, detail="AI Usage Limit Exceeded. Please try again later or update API Key.")
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate chat response")
