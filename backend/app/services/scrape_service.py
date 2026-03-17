import asyncio
import random
import re
import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional, Any
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from app.config import settings
from app.database import db, get_db

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Scraper:
    def __init__(self):
        self.current_proxy_index = 0
        self.current_ua_index = 0
        self.session = None
        
    def get_random_ua(self) -> str:
        """Get a random user agent from the list."""
        if not settings.USER_AGENTS:
            return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
        return random.choice(settings.USER_AGENTS)
    
    def get_next_proxy(self) -> Optional[Dict[str, str]]:
        """Get the next proxy in round-robin fashion."""
        if not settings.PROXY_LIST:
            return None
            
        proxy = settings.PROXY_LIST[self.current_proxy_index]
        self.current_proxy_index = (self.current_proxy_index + 1) % len(settings.PROXY_LIST)
        return {"http://": proxy, "https://": proxy}
    
    async def polite_sleep(self):
        """Sleep for a random duration between min and max delay."""
        delay = random.uniform(settings.REQUEST_DELAY_MIN, settings.REQUEST_DELAY_MAX)
        await asyncio.sleep(delay)
    
    async def make_request(self, url: str, retries: int = None) -> Optional[httpx.Response]:
        """Make an HTTP request with retries and proxy rotation."""
        retries = retries or settings.MAX_RETRIES
        last_error = None
        
        for attempt in range(retries):
            proxy = self.get_next_proxy()
            headers = {
                "User-Agent": self.get_random_ua(),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
                "Referer": "https://internshala.com/",
                "DNT": "1",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
            }
            
            try:
                async with httpx.AsyncClient(
                    headers=headers,
                    proxies=proxy,
                    timeout=settings.REQUEST_TIMEOUT,
                    follow_redirects=True
                ) as client:
                    response = await client.get(url)
                    response.raise_for_status()
                    await self.polite_sleep()
                    return response
                    
            except Exception as e:
                last_error = e
                logger.warning(f"Attempt {attempt + 1} failed for {url}: {e}")
                if attempt < retries - 1:
                    await asyncio.sleep(1)  # Small delay before retry
        
        logger.error(f"All {retries} attempts failed for {url}: {last_error}")
        return None
    
    def parse_job_card(self, card, tag: str) -> Optional[Dict[str, Any]]:
        """Parse a single job card from Internshala search results."""
        try:
            # Extract job title and URL
            title_elem = card.find('a', class_='view_detail_button')
            if not title_elem:
                title_elem = card.find('h3', class_='company')
                if not title_elem:
                    return None
            
            title = title_elem.get_text(strip=True)
            if not title:
                return None
                
            url = title_elem.get('href')
            if not url:
                return None
            url = urljoin('https://internshala.com', url)
            
            # Extract company name
            company_elem = card.find('a', class_='link_display_like_text')
            company = company_elem.get_text(strip=True) if company_elem else ""
            
            # Extract location
            location_elem = card.find('a', class_='location_link')
            if not location_elem:
                location_elem = card.find('div', class_='individual_internship_details')
                if location_elem:
                    location_elem = location_elem.find('span', class_='location')
            location = location_elem.get_text(strip=True) if location_elem else ""
            
            # Extract posted age
            posted_elem = card.find('div', class_='status')
            posted_age = posted_elem.get_text(strip=True) if posted_elem else ""
            
            # Extract stipend/salary
            stipend_elem = card.find('span', class_='stipend')
            salary = stipend_elem.get_text(strip=True) if stipend_elem else ""
            
            # Extract tags from title and description
            description_elem = card.find('div', class_='internship-details')
            description = description_elem.get_text() if description_elem else ""
            
            # Normalize and clean tags
            tags = set()
            if tag:
                tags.add(tag.lower())
                
            # Add common tech keywords from title and description
            tech_keywords = {
                'javascript', 'js', 'typescript', 'ts', 'python', 'java', 'c#', 'c++', 'php', 'ruby',
                'react', 'angular', 'vue', 'svelte', 'node', 'nodejs', 'express', 'django', 'flask',
                'mongodb', 'mysql', 'postgresql', 'sql', 'aws', 'azure', 'gcp', 'docker', 'kubernetes',
                'html', 'css', 'sass', 'less', 'bootstrap', 'tailwind', 'git', 'rest', 'graphql', 'api'
            }
            
            text = f"{title} {description}".lower()
            for keyword in tech_keywords:
                if re.search(rf'\b{re.escape(keyword)}\b', text):
                    # Normalize some common variations
                    if keyword in ['js', 'ts']:
                        tags.add('javascript' if keyword == 'js' else 'typescript')
                    else:
                        tags.add(keyword)
            
            # Create job object
            job = {
                'title': title.strip(),
                'company': company.strip(),
                'location': location.strip(),
                'posted_age': posted_age.strip(),
                'salary': salary.strip(),
                'tags': list(tags),
                'url': url,
                'source': 'internshala',
                'posted_at': datetime.now(timezone.utc).isoformat()
            }
            
            return job
            
        except Exception as e:
            logger.error(f"Error parsing job card: {e}")
            return None
    
    async def scrape_internshala(self, tag: str, pages: int = 1) -> List[Dict[str, Any]]:
        """Scrape Internshala for jobs matching the given tag."""
        base_url = f"https://internshala.com/internships/keywords-{tag}/"
        jobs = []
        
        for page in range(1, pages + 1):
            url = base_url if page == 1 else f"{base_url}page-{page}/"
            logger.info(f"Scraping {url}")
            
            response = await self.make_request(url)
            if not response:
                logger.warning(f"Failed to fetch page {page} for tag '{tag}'")
                continue
                
            soup = BeautifulSoup(response.text, 'html.parser')
            job_cards = soup.select('div.individual_internship, div.internship_meta')
            
            if not job_cards:
                logger.warning(f"No job cards found on page {page} for tag '{tag}'")
                break
                
            for card in job_cards:
                job = self.parse_job_card(card, tag)
                if job:
                    jobs.append(job)
            
            # If this is the last page, break the loop
            next_button = soup.select_one('a.next_pagination')
            if not next_button or 'disabled' in next_button.get('class', []):
                break
        
        return jobs

scraper = Scraper()

async def upsert_internshala_jobs(tags: List[str], pages: int = 1) -> int:
    """Scrape and upsert jobs from Internshala."""
    if not tags or pages < 1:
        return 0
        
    inserted_count = 0
    
    database = await get_db()
    if database is None:
        logger.error("Database unavailable during Internshala upsert")
        return 0
        
    for tag in tags:
        try:
            
            jobs = await scraper.scrape_internshala(tag, pages)
            if not jobs:
                continue
                
            # Insert jobs into database
            for job in jobs:
                try:
                    result = await database.jobs.update_one(
                        {"url": job["url"]},
                        {"$setOnInsert": job},
                        upsert=True
                    )
                    if result.upserted_id:
                        inserted_count += 1
                except Exception as e:
                    logger.error(f"Error inserting job {job.get('url')}: {e}")
                    
        except Exception as e:
            logger.error(f"Error processing tag '{tag}': {e}")
            continue
    
    return inserted_count
