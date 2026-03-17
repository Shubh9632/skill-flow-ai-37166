from fastapi import APIRouter, HTTPException, Query, Depends
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timezone, timedelta
from bson import ObjectId
import logging
import httpx
import urllib.parse
import re

from app.database import db, get_db
from app.services.scrape_service import upsert_internshala_jobs
from app.api.v1.endpoints.auth import get_current_user
from app.config import settings
from app.services.gemini_service import gemini_chat

router = APIRouter()
logger = logging.getLogger(__name__)

class RefreshJobsRequest(BaseModel):
    skills: List[str]
    pages: int = 1

class JobResponse(BaseModel):
    id: str
    title: str = "Untitled"
    company: str = "Unknown"
    location: str = "Remote"
    posted_age: str = "Recently"
    salary: Optional[str] = None
    tags: List[str] = []
    url: str = "#"
    source: str = "unknown"
    posted_at: str = ""
    working_type: Optional[str] = None

    class Config:
        from_attributes = True

@router.post("/refresh-jobs", response_model=dict)
async def refresh_jobs(request: RefreshJobsRequest):
    """
    Scrape Internshala for jobs matching the given skills and store them in the database.
    """
    if not settings.SCRAPER_ENABLED:
        raise HTTPException(
            status_code=503,
            detail={"message": "scraper disabled"}
        )

    # Validate input
    if not request.skills or len(request.skills) == 0 or len(request.skills) > 10:
        raise HTTPException(
            status_code=422,
            detail="Skills list must contain between 1 and 10 items"
        )
    
    if request.pages < 1 or request.pages > 5:
        raise HTTPException(
            status_code=422,
            detail="Pages must be between 1 and 5"
        )
    
    # Normalize skills (lowercase, strip whitespace)
    skills = [skill.lower().strip() for skill in request.skills if skill.strip()]
    
    try:
        # Scrape and insert jobs
        added_count = await upsert_internshala_jobs(skills, request.pages)
        
        return {
            "added": added_count,
            "tags": skills,
            "pages": request.pages
        }
        
    except Exception as e:
        logger.error(f"Error refreshing jobs: {e}")
        raise HTTPException(
            status_code=503,
            detail="Service temporarily unavailable. Please try again later."
        )

# Logic functions
async def search_jobs(
    tags: Optional[str] = None,
    q: Optional[str] = None,
    type: Optional[str] = "both",
    employment: Optional[str] = None,
    salary_min: Optional[int] = None,
    salary_max: Optional[int] = None,
    recency: Optional[str] = "all",
    location: Optional[str] = None,
    country: Optional[str] = None,
    remote_only: Optional[bool] = False,
    sort: Optional[str] = "newest",
    page: int = 1,
    limit: int = 10
):
    try:
        # Combined logic for filters
        filter_conditions = []
        query = {}
        
        # Tags filter
        if tags:
            tag_list = [tag.strip().lower() for tag in tags.split(",") if tag.strip()]
            if tag_list:
                filter_conditions.append({"tags": {"$in": tag_list}})
        
        # Text search (q)
        if q:
            regex = {"$regex": q, "$options": "i"}
            filter_conditions.append({
                "$or": [
                    {"title": regex},
                    {"company": regex},
                    {"tags": regex}
                ]
            })

        # Type filter (Internship vs Job)
        if type == "internship":
            filter_conditions.append({
                "$or": [
                    {"title": {"$regex": "intern", "$options": "i"}},
                    {"tags": "internship"}
                ]
            })
        elif type == "job":
            filter_conditions.append({
                "$and": [
                    {"title": {"$not": {"$regex": "intern", "$options": "i"}}},
                    {"tags": {"$ne": "internship"}}
                ]
            })
            
        # Location / Remote
        if remote_only:
            filter_conditions.append({
                "$or": [
                    {"location": {"$regex": "remote", "$options": "i"}},
                    {"location": {"$regex": "work from home", "$options": "i"}}
                ]
            })
        elif location:
            filter_conditions.append({"location": {"$regex": location, "$options": "i"}})
        elif country:
            # Check for city, country or just country in location field
            filter_conditions.append({"location": {"$regex": country, "$options": "i"}})
            
        # Assemble final query
        if filter_conditions:
            if len(filter_conditions) == 1:
                query = filter_conditions[0]
            else:
                query = {"$and": filter_conditions}
            
        # Recency
        if recency and recency != "all":
            now = datetime.now(timezone.utc)
            delta = None
            if recency == "24h":
                delta = timedelta(hours=24)
            elif recency == "3days":
                delta = timedelta(days=3)
            elif recency == "week":
                delta = timedelta(weeks=1)
            elif recency == "month":
                delta = timedelta(days=30)
            
            if delta:
                cutoff = (now - delta).isoformat()
                query["posted_at"] = {"$gte": cutoff}

        # Get total count
        database = await get_db()
        if database is None:
            raise HTTPException(status_code=503, detail="Database unavailable")
            
        total = await database.jobs.count_documents(query)
        
        # Sorting
        sort_criteria = [("posted_at", -1)] # Default newest
        if sort == "salary_desc":
            sort_criteria = [("salary", -1)]
        elif sort == "salary_asc":
            sort_criteria = [("salary", 1)]
            
        # Get paginated results
        skip = (page - 1) * limit
        cursor = database.jobs.find(query)\
            .sort(sort_criteria)\
            .skip(skip)\
            .limit(limit)
        
        # Convert to list of dicts and format response
        items = []
        async for doc in cursor:
            # Ensure all required fields exist before validation
            doc_id = str(doc.pop("_id"))
            
            # Map doc to JobResponse with safe defaults
            job_data = {
                "id": doc_id,
                "title": doc.get("title", "Untitled"),
                "company": doc.get("company", "Unknown"),
                "location": doc.get("location", "Remote"),
                "posted_age": doc.get("posted_age", "Recently"),
                "salary": doc.get("salary"),
                "tags": doc.get("tags", []),
                "url": doc.get("url", "#"),
                "source": doc.get("source", "internshala"),
                "posted_at": doc.get("posted_at", ""),
                "working_type": doc.get("working_type")
            }
            
            try:
                items.append(JobResponse(**job_data))
            except Exception as e:
                logger.warning(f"Skipping malformed job doc {doc_id}: {e}")
                continue
        
        return {
            "items": items,
            "page": page,
            "limit": limit,
            "total": total
        }
        
    except Exception as e:
        logger.error(f"Error fetching jobs: {e}")
        raise HTTPException(
            status_code=500,
            detail="An error occurred while fetching jobs"
        )

async def generate_ai_jobs(role: str, skills: List[str] = []) -> List[dict]:
    """
    Generate realistic job listings using AI as a fallback for the Job Search API.
    """
    logger.info(f"Generating AI fallback jobs for role: {role}")
    skills_str = ", ".join(skills) if skills else "relevant skills"
    prompt = f"""Generate 5 realistic job listings for a {role} with required skills: {skills_str}. 
    Return ONLY a JSON list of objects with these exact fields:
    - job_title
    - employer_name
    - job_city
    - job_description
    
    Ensure the JSON is valid and contains exactly 5 items."""
    
    try:
        # We use a simple system message for job generation
        system_msg = "You are a job market expert assistant."
        messages = [{"role": "user", "content": prompt}]
        
        reply = await gemini_chat(system_msg, messages)
        
        # Clean the reply if there's markdown formatting
        if "```json" in reply:
            reply = reply.split("```json")[1].split("```")[0].strip()
        elif "```" in reply:
            reply = reply.split("```")[1].split("```")[0].strip()
            
        import json
        ai_jobs = json.loads(reply)
        
        # Ensure it's a list
        if not isinstance(ai_jobs, list):
            return []
            
        return ai_jobs
    except Exception as e:
        logger.error(f"Failed to generate AI jobs: {e}")
        return []

async def search_jobs_by_role(
    role: str,
    q: Optional[str] = None,
    type: Optional[str] = "both",
    employment: Optional[str] = None,
    salary_min: Optional[int] = None,
    salary_max: Optional[int] = None,
    recency: Optional[str] = "all",
    location: Optional[str] = None,
    country: Optional[str] = None,
    remote_only: Optional[bool] = False,
    prefer_internships: Optional[bool] = False,
    sort: Optional[str] = "newest",
    page: int = 1,
    limit: int = 30
):
    try:
        if not settings.RAPIDAPI_KEY:
            logger.warning("RAPIDAPI_KEY is missing. Falling back to AI jobs.")
            # Trigger AI fallback directly
            raise Exception("RapidAPI key missing")
        # Construct JSearch Query
        query_parts = [role.lower()]
        
        # Internship Priority - Relaxed query to find more results
        if prefer_internships:
            query_parts.append("internship")

        if q:
            query_parts.append(q)
        
        # Location / Country
        if location:
            query_parts.append(f"in {location}")
        elif country:
             query_parts.append(f"in {country}")
        
        query_str = " ".join(query_parts)
            
        params = {
            "query": query_str,
            "page": str(page),
            "num_pages": "1",
        }
        
        # Map Recency
        date_posted_map = {
            "24h": "today",
            "3days": "3days",
            "week": "week",
            "month": "month",
            "all": "all"
        }
        params["date_posted"] = date_posted_map.get(recency, "all")
        
        # Map Remote
        if remote_only:
            params["remote_jobs_only"] = "true"
            
        # Map Employment Types - Relaxed
        if employment:
            params["employment_types"] = employment.upper()
        # Removed strict INTERN forcing to increase result yield

        headers = {
            "X-RapidAPI-Key": settings.RAPIDAPI_KEY,
            "X-RapidAPI-Host": settings.RAPIDAPI_HOST
        }

        # Deep Logging for Debugging (Masking Key)
        safe_headers = {k: ("*" * 8 if k.lower() == "x-rapidapi-key" else v) for k, v in headers.items()}
        logger.info(f"JSearch Request: query='{query_str}', params={params}, headers={safe_headers}")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://jsearch.p.rapidapi.com/search",
                params=params,
                headers=headers,
                timeout=15.0
            )
            
            if response.status_code == 429:
                logger.error(f"JSearch API rate limit exceeded: {response.text}")
                raise HTTPException(status_code=429, detail="Job Search API quota exceeded. Please try again later.")
            elif response.status_code in [401, 403]:
                logger.error(f"JSearch API unauthorized: {response.status_code} - {response.text}")
                raise HTTPException(status_code=403, detail="Job Search API key is invalid or unauthorized.")
            elif response.status_code != 200:
                logger.error(f"JSearch API error: {response.status_code} {response.text}")
                raise HTTPException(status_code=502, detail="Upstream API failure")
                
            data = response.json()
            jsearch_items = data.get("data", [])
            logger.info(f"JSearch returned {len(jsearch_items)} results")
            
            items = []
            for item in jsearch_items:
                # Filter by Salary (if provided)
                if salary_min is not None or salary_max is not None:
                    job_min = item.get("job_min_salary")
                    job_max = item.get("job_max_salary")
                    
                    if job_min and job_max:
                        filt_min = salary_min if salary_min is not None else 0
                        filt_max = salary_max if salary_max is not None else float('inf')
                        
                        start = max(filt_min, job_min)
                        end = min(filt_max, job_max)
                        
                        if start > end:
                            continue

                # Map fields
                job_location = item.get("job_location")
                if not job_location:
                    city = item.get("job_city")
                    country = item.get("job_country")
                    if city and country:
                        job_location = f"{city}, {country}"
                    else:
                        job_location = city or country or "Unknown"

                working_type = "Remote" if item.get("job_is_remote") else item.get("job_employment_type", "Full-time")
                
                salary = ""
                min_sal = item.get("job_min_salary")
                max_sal = item.get("job_max_salary")
                if min_sal and max_sal:
                    period = item.get("job_salary_period", "").upper()
                    salary = f"{min_sal}-{max_sal} {period}"
                else:
                    salary = item.get("job_salary") or ""

                posted_at = item.get("job_posted_at_datetime_utc")
                posted_age = "Recently"
                if posted_at:
                    try:
                        dt = datetime.fromisoformat(posted_at.replace("Z", "+00:00"))
                        diff = datetime.now(timezone.utc) - dt
                        if diff.days > 0:
                            posted_age = f"{diff.days} days ago"
                        else:
                            hours = diff.seconds // 3600
                            posted_age = f"{hours} hours ago"
                    except:
                        pass

                url = item.get("job_apply_link")
                if not url and item.get("apply_options"):
                    url = item["apply_options"][0].get("apply_link")

                tags = []
                if item.get("job_required_skills"):
                    tags = list(set([s.lower() for s in item["job_required_skills"]]))

                items.append({
                    "id": item.get("job_id", str(ObjectId())),
                    "title": item.get("job_title", "Untitled"),
                    "company": item.get("employer_name", "Unknown"),
                    "location": job_location,
                    "working_type": working_type,
                    "salary": str(salary) if salary else None,
                    "posted_at": posted_at,
                    "posted_age": posted_age,
                    "url": url or "#",
                    "source": "jsearch",
                    "tags": tags,
                    "_sort_date": posted_at,
                    "_sort_salary": (min_sal + max_sal) / 2 if (min_sal and max_sal) else 0
                })

            # Sorting
            if sort == "newest":
                items.sort(key=lambda x: x.get("_sort_date") or "", reverse=True)
            elif sort == "salary_desc":
                items.sort(key=lambda x: x.get("_sort_salary") or 0, reverse=True)
            elif sort == "salary_asc":
                items.sort(key=lambda x: x.get("_sort_salary") or float('inf'))
            
            # Cleanup helper fields
            for item in items:
                item.pop("_sort_date", None)
                item.pop("_sort_salary", None)

            return {
                "items": items,
                "page": page,
                "limit": limit,
                "total": len(items)
            }

    except Exception as e:
        logger.warning(f"Live job search failed ({e}), attempting AI fallback...")
        
        # AI Fallback Logic
        ai_raw_jobs = await generate_ai_jobs(role)
        
        if not ai_raw_jobs:
            raise HTTPException(status_code=502, detail="Both Job Search API and AI Fallback failed.")
            
        items = []
        for i, item in enumerate(ai_raw_jobs):
            # Mock the JSearch mapping logic
            items.append({
                "id": f"ai_{i}_{role.lower().replace(' ', '_')}",
                "title": item.get("job_title", role),
                "company": item.get("employer_name", "AI Talent Corp"),
                "location": item.get("job_city", "Remote"),
                "working_type": "Remote / Hybrid",
                "salary": None,
                "posted_at": datetime.now(timezone.utc).isoformat(),
                "posted_age": "Just now (AI)",
                "url": "#",
                "source": "ai_fallback",
                "tags": [],
            })
            
        return {
            "items": items,
            "page": 1,
            "limit": len(items),
            "total": len(items)
        }

@router.get("/jobs", response_model=dict)
async def get_jobs(
    tags: Optional[str] = Query(None, description="Comma-separated list of tags to filter by"),
    q: Optional[str] = Query(None, description="Search keywords"),
    type: Optional[str] = Query("both", description="job|internship|both"),
    employment: Optional[str] = Query(None, description="CSV of employment types"),
    salary_min: Optional[int] = Query(None),
    salary_max: Optional[int] = Query(None),
    recency: Optional[str] = Query("all", description="24h|3days|week|month|all"),
    location: Optional[str] = Query(None),
    country: Optional[str] = Query(None),
    remote_only: Optional[bool] = Query(False),
    sort: Optional[str] = Query("newest", description="newest|salary_desc|salary_asc"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(10, ge=1, le=100, description="Items per page")
):
    return await search_jobs(
        tags=tags, q=q, type=type, employment=employment,
        salary_min=salary_min, salary_max=salary_max, recency=recency,
        location=location, country=country, remote_only=remote_only,
        sort=sort, page=page, limit=limit
    )

@router.get("/jobs/live/by-role", response_model=dict)
async def get_jobs_by_role(
    role: str = Query(..., description="Role to search for"),
    user: dict = Depends(get_current_user),
    q: Optional[str] = Query(None),
    type: Optional[str] = Query("both"),
    employment: Optional[str] = Query(None),
    salary_min: Optional[int] = Query(None),
    salary_max: Optional[int] = Query(None),
    recency: Optional[str] = Query("all"),
    location: Optional[str] = Query(None),
    country: Optional[str] = Query(None),
    remote_only: Optional[bool] = Query(False),
    prefer_internships: Optional[bool] = Query(False),
    sort: Optional[str] = Query("newest"),
    page: int = Query(1, ge=1),
    limit: int = Query(30, ge=1, le=100)
):
    return await search_jobs_by_role(
        role=role, q=q, type=type, employment=employment,
        salary_min=salary_min, salary_max=salary_max, recency=recency,
        location=location, country=country, remote_only=remote_only,
        prefer_internships=prefer_internships,
        sort=sort, page=page, limit=limit
    )
