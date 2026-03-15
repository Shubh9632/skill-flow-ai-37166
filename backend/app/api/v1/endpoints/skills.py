from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, status
from typing import List, Dict, Any
import logging
import io
import re
import json
import time
from pydantic import BaseModel

from app.services.gemini_service import gemini_generate
from app.api.v1.endpoints.auth import get_current_user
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
MAX_TEXT_CHARS = 15000
MAX_SKILLS_COUNT = 100
MAX_SKILL_LENGTH = 32
RATE_LIMIT_RPM = 3

def check_rate_limit(user_id: str):
    now = time.time()
    if user_id not in extraction_timestamps:
        extraction_timestamps[user_id] = []
    
    # Remove timestamps older than 1 minute
    extraction_timestamps[user_id] = [t for t in extraction_timestamps[user_id] if now - t < 60]
    
    if len(extraction_timestamps[user_id]) >= RATE_LIMIT_RPM:
        raise HTTPException(status_code=429, detail="Rate limit exceeded (max 3 per minute)")
    
    extraction_timestamps[user_id].append(now)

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

@router.post("/skills", response_model=ExtractedSkillsResponse)
@router.post("/skills/extract-from-resume", response_model=ExtractedSkillsResponse)
async def extract_skills_from_resume(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user)
):
    if not pypdf:
        raise HTTPException(status_code=500, detail="Server misconfiguration: pypdf not installed")

    user_id = str(user.get("_id", "unknown"))
    
    # Rate limit
    check_rate_limit(user_id)
    
    # Validate Content-Type OR Extension
    if file.content_type != "application/pdf" and not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Unsupported media type. Only PDF allowed.")
    
    # Validate Size (read into memory to check size)
    try:
        content = await file.read()
        file_size = len(content)
        logger.info(f"Received resume: {file.filename}, Size: {file_size} bytes, Type: {file.content_type}")
        
        if file_size > MAX_FILE_SIZE:
            logger.error(f"File too large: {file_size} > {MAX_FILE_SIZE}")
            raise HTTPException(status_code=413, detail="File too large (max 5MB)")
        
        if file_size == 0:
            raise HTTPException(status_code=400, detail="Empty file")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"File upload error: {e}")
        raise HTTPException(status_code=400, detail="Invalid file upload")

    # Extract Text
    text = ""
    try:
        pdf_file = io.BytesIO(content)
        reader = pypdf.PdfReader(pdf_file)
        
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            text += page_text
            logger.info(f"Page {i+1}: extracted {len(page_text)} chars")
            
        # Collapse whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        logger.info(f"Total extracted text length: {len(text)}")
        
        # Cap text length
        if len(text) > MAX_TEXT_CHARS:
            logger.warning(f"Truncating text from {len(text)} to {MAX_TEXT_CHARS} chars")
            text = text[:MAX_TEXT_CHARS]
        
        if not text:
            # Fallback to OCR if pypdf extracts nothing
            # Note: This requires 'pytesseract', 'pdf2image' and system 'tesseract' installed.
            logger.info("Text extraction yielded empty string. Attempting OCR...")
            try:
                import pytesseract
                from pdf2image import convert_from_bytes
                
                # Check for Poppler (required by pdf2image)
                # If poppler is not in PATH, this will fail.
                images = convert_from_bytes(content)
                ocr_text = ""
                for img in images:
                    ocr_text += pytesseract.image_to_string(img)
                
                text = re.sub(r'\s+', ' ', ocr_text).strip()
                logger.info(f"OCR extracted {len(text)} chars")
                
                if not text:
                     raise ValueError("OCR also failed to extract text.")
                     
            except ImportError:
                 logger.error("OCR dependencies missing (pytesseract/pdf2image)")
                 raise HTTPException(status_code=422, detail="Scanned PDF detected. OCR is required but server lacks dependencies (pdf2image/pytesseract).")
            except Exception as e:
                 logger.error(f"OCR error: {e}")
                 # Specific error if tesseract not found
                 if "tesseract is not installed" in str(e).lower():
                      raise HTTPException(status_code=422, detail="Server Error: Tesseract OCR binary not found.")
                 raise HTTPException(status_code=422, detail=f"Scanned PDF detected. OCR failed: {str(e)}")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"PDF extraction error: {e}")
        raise HTTPException(status_code=422, detail=f"PDF extraction failed: {str(e)}")

    try:
        # Improved Prompt Strategy for Llama 3 (Robust JSON)
        # Note: gemini_generate will append strict JSON instructions when json_mode=True
        system_prompt = "You are a resume parser. Only extract skills explicitly mentioned in the resume text."
        
        user_content = f"""
Extract skills from this resume text.

Return strictly in JSON format. The JSON should be an object with keys representing skill categories (e.g., "programming_languages", "frameworks_libraries", "tools_platforms", "databases", "cloud_devops", "core_cs_concepts", "soft_skills") and values as arrays of strings. If a skill doesn't fit a specific category, you can put it under a general "skills" category.

Example of expected JSON format:
{{
  "programming_languages": ["Python", "Java", "JavaScript"],
  "frameworks_libraries": ["React", "Spring Boot", "Pandas"],
  "tools_platforms": ["Docker", "Kubernetes", "Jira"],
  "databases": ["PostgreSQL", "MongoDB"],
  "cloud_devops": ["AWS", "Azure", "CI/CD"],
  "core_cs_concepts": ["Data Structures", "Algorithms"],
  "soft_skills": ["Teamwork", "Communication"],
  "skills": ["Agile", "Scrum"]
}}

Resume text:
{text}

----------------
IMPORTANT: Return ONLY the JSON object. Do not include any conversational text, markdown formatting, or explanations.
"""
        
        # Use json_mode=True to enable strict system prompt and robust parsing in service layer
        raw_response = await gemini_generate(system_prompt, user_content, json_mode=True)
        
        # Log the raw output for debugging
        logger.info(f"RAW AI OUTPUT:\\n{str(raw_response)[:500]}...") 

        # Try to parse response
        all_skills = []
        if isinstance(raw_response, dict):
            # 1. Try categorized format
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
            
            # 2. If still empty, check if it's a flat dict with a single 'skills' key or similar
            if not all_skills:
                 for val in raw_response.values():
                     if isinstance(val, list):
                         all_skills.extend(val)
        elif isinstance(raw_response, list):
            all_skills = raw_response
        else:
            # If service returned a string despite json_mode=True, 
            # try to find anything that looks like a list or comma-separated values
            logger.warning("AI returned string instead of dict. Attempting regex extraction.")
            # Find words that are likely skills (this is a fallback)
            import re
            # Extract anything inside brackets if present
            list_match = re.search(r'\[(.*?)\]', str(raw_response), re.DOTALL)
            if list_match:
                items = list_match.group(1).split(",")
                all_skills = [i.strip().strip('"').strip("'") for i in items if i.strip()]
        
        # Final fallback: if AI extracted nothing, maybe it's just a text list
        if not all_skills and isinstance(raw_response, str):
             all_skills = [s.strip() for s in raw_response.split(",") if 2 < len(s.strip()) < 30]

        extracted_skills = normalize_skills(all_skills)
        
        return {"extracted": extracted_skills}

    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e).lower()
        if "timeout" in error_msg:
            raise HTTPException(status_code=504, detail="Provider timeout")
        elif "rate_limit" in error_msg or "413" in error_msg:
             raise HTTPException(status_code=429, detail="Groq Rate Limit Exceeded (Free Tier). Resume too long (max ~4 pages).")
        elif "json_validate_failed" in error_msg or "bad request" in error_msg:
             raise HTTPException(status_code=400, detail="AI Validation Error: Failed to generate valid JSON.")
        elif "quota exceeded" in error_msg:
             raise HTTPException(status_code=429, detail="AI Usage Limit Exceeded. Please try again later or update API Key.")
        elif "provider" in error_msg or "gemini" in error_msg:
             raise HTTPException(status_code=502, detail="Upstream provider error")
        else:
            logger.error(f"Extraction error: {e}")
            raise HTTPException(status_code=500, detail=f"Internal Server Error: {str(e)}")
