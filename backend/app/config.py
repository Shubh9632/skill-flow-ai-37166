from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional

class Settings(BaseSettings):
    MONGODB_URI: str = "mongodb://localhost:27017/"
    DATABASE_NAME: str = "skill2job"
    SECRET_KEY: str = "supersecretkey"  # Override in .env — used only for legacy local auth
    PROXY_LIST: List[str] = []
    
    # Feature Flags
    SCRAPER_ENABLED: bool = False
    
    # JSearch API
    RAPIDAPI_KEY: Optional[str] = None
    RAPIDAPI_HOST: str = "jsearch.p.rapidapi.com"

    # Groq AI
    GROQ_API_KEY: str = ""
    GROQ_BASE: str = "https://api.groq.com/openai/v1"
    GROQ_MODEL: str = "llama-3.1-8b-instant"
    PROVIDER_TIMEOUT_SECS: int = 12
    INSIGHT_REQS_PER_MIN: int = 20
    CHAT_RPM: int = 20
    
    # Clerk Auth
    CLERK_SECRET_KEY: Optional[str] = None
    CLERK_JWKS_URL: Optional[str] = None # Set in production
    CLERK_ISSUER: Optional[str] = None   # Set in production

    # Redis (optional — enables distributed rate limiting across instances)
    # Leave unset to use in-process sliding-window limiter (single-instance deploys)
    REDIS_URL: Optional[str] = None
    
    # Frontend Info
    FRONTEND_URL: str = "http://localhost:5173,http://localhost:3000,https://skill-flow-ai-37166.vercel.app"
    
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
