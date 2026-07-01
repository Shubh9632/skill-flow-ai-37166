from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, status
from typing import List, Dict, Any
import logging
import io
import re
import json
from pydantic import BaseModel

from app.services.gemini_service import gemini_generate
from app.api.v1.endpoints.auth import get_current_user
from app.services.rate_limiter import check_rate_limit
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

# Try importing pypdf, handle if missing (though we installed it)
try:
    import pypdf
    logger.info(f"pypdf imported successfully: version {pypdf.__version__ if hasattr(pypdf, '__version__') else 'unknown'}")
except ImportError as e:
    pypdf = None
    logger.error(f"Failed to import pypdf: {e}")

# In-memory rate limiting
# Structure: {user_id: [timestamp1, timestamp2, ...]}
extraction_timestamps = {}

class ExtractedSkillsResponse(BaseModel):
    extracted: List[str]

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
MAX_TEXT_CHARS = 8000
MAX_SKILLS_COUNT = 100
MAX_SKILL_LENGTH = 32

# Canonical Skill Map
from app.core.skills_data import ALLOWED_SKILLS, CANONICAL_MAP

def normalize_skills(all_skills: List[str]) -> List[str]:
    normalized = []
    seen = set()
    
    # 1. First pass: Canonical mapping and Whitelist
    for skill in all_skills:
        if not skill: continue
        s = skill.lower().strip()
        
        # Canonical normalization
        s = CANONICAL_MAP.get(s, s)
        
        if s in seen:
            continue
            
        # Strict Filter against allowed list
        if s in ALLOWED_SKILLS:
            seen.add(s)
            normalized.append(s)
            
    # 2. Second pass: If we didn't find many skills, allow high-quality unknown skills
    # This prevents the "Found 0 skills" issue for niche/new tech
    if len(normalized) < 5:
        for skill in all_skills:
            s = skill.lower().strip()
            s = CANONICAL_MAP.get(s, s)
            
            # Skip if already added or if it's too long/spammy
            if s in seen or len(s) > 30 or len(s) < 2:
                continue
            
            # Basic quality check: should not contain too many spaces (avoid sentences)
            if s.count(" ") > 2:
                continue
                
            seen.add(s)
            normalized.append(s)

    return normalized[:50] # Hard cap at 50 skills

import uuid
from fastapi import BackgroundTasks
from typing import Optional

class ExtractionJobResponse(BaseModel):
    job_id: str

class ExtractionStatusResponse(BaseModel):
    status: str
    result: Optional[List[str]] = None
    error: Optional[str] = None

extraction_jobs: Dict[str, Dict[str, Any]] = {}

async def process_resume_task(job_id: str, content: bytes):
    extraction_jobs[job_id] = {"status": "processing"}
    try:
        # Extract Text
        text = ""
        pdf_file = io.BytesIO(content)
        reader = pypdf.PdfReader(pdf_file)
        
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            text += page_text
            
        text = re.sub(r'\s+', ' ', text).strip()
        
        if not text:
            # Fallback to OCR
            try:
                import pytesseract
                from pdf2image import convert_from_bytes
                
                images = convert_from_bytes(content)
                ocr_text = ""
                for img in images:
                    ocr_text += pytesseract.image_to_string(img)
                
                text = re.sub(r'\s+', ' ', ocr_text).strip()
                if not text:
                     raise ValueError("OCR also failed to extract text.")
            except Exception as e:
                 raise Exception(f"Scanned PDF detected. OCR failed or missing deps: {e}")
                 
        if len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS]

        # AI Generation
        system_prompt = "You are a resume parser. Only extract skills explicitly mentioned in the resume text."
        user_content = f"""
Extract skills from this resume text.

Return strictly in JSON format. The JSON should be an object with keys representing skill categories.
Example:
{{
  "programming_languages": ["Python", "Java", "JavaScript"],
  "frameworks_libraries": ["React", "Spring Boot", "Pandas"],
  "tools_platforms": ["Docker", "Kubernetes", "Jira"],
  "skills": ["Agile", "Scrum"]
}}

Resume text:
{text}

----------------
IMPORTANT: Return ONLY the JSON object. Do not include any conversational text.
"""
        raw_response = await gemini_generate(system_prompt, user_content, json_mode=True)
        
        all_skills = []
        if isinstance(raw_response, dict):
            categories = [
                "programming_languages", "frameworks_libraries", "tools_platforms", 
                "databases", "cloud_devops", "core_cs_concepts", "soft_skills", "skills"
            ]
            for cat in categories:
                skills_in_cat = raw_response.get(cat, [])
                if isinstance(skills_in_cat, list):
                    all_skills.extend(skills_in_cat)
                elif isinstance(skills_in_cat, str):
                    all_skills.append(skills_in_cat)
            if not all_skills:
                 for val in raw_response.values():
                     if isinstance(val, list):
                         all_skills.extend(val)
        elif isinstance(raw_response, list):
            all_skills = raw_response
        else:
            list_match = re.search(r'\[(.*?)\]', str(raw_response), re.DOTALL)
            if list_match:
                items = list_match.group(1).split(",")
                all_skills = [i.strip().strip('"').strip("'") for i in items if i.strip()]
        
        if not all_skills and isinstance(raw_response, str):
             all_skills = [s.strip() for s in raw_response.split(",") if 2 < len(s.strip()) < 30]

        extracted_skills = normalize_skills(all_skills)
        extraction_jobs[job_id] = {"status": "completed", "result": extracted_skills}

    except Exception as e:
        logger.error(f"Async PDF extraction error for job {job_id}: {e}")
        extraction_jobs[job_id] = {"status": "failed", "error": str(e)}

@router.post("/skills/extract-from-resume", response_model=ExtractionJobResponse)
async def extract_skills_from_resume_async(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    token_user: dict = Depends(get_current_user)
):
    if not pypdf:
        raise HTTPException(status_code=500, detail="Server misconfiguration: pypdf not installed")

    user_id = token_user["user_id"]
    await check_rate_limit("skills", user_id)
    
    if file.content_type != "application/pdf" and not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Unsupported media type. Only PDF allowed.")
    
    content = await file.read()
    file_size = len(content)
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 5MB)")
    if file_size == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    job_id = str(uuid.uuid4())
    background_tasks.add_task(process_resume_task, job_id, content)
    
    return {"job_id": job_id}

@router.get("/skills/extract-status/{job_id}", response_model=ExtractionStatusResponse)
async def get_extraction_status(job_id: str):
    job = extraction_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
