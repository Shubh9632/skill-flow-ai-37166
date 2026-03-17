from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
import os

load_dotenv()

from app.config import settings
from app.database import db

# --- Framework & Library Imports ---
import logging
import uvicorn
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Skill2Job API",
    description="API for scraping and managing job listings from Internshala",
    openapi_url="/openapi.json"
)

# --- Standardized CORS Configuration ---
raw_origins = settings.FRONTEND_URL.split(",")
origins = [origin.strip() for origin in raw_origins if origin.strip()]

if "https://skill-flow-ai-37166.vercel.app" not in origins:
    origins.append("https://skill-flow-ai-37166.vercel.app")

# Standard middleware for normal flow
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

# Custom middleware to GUARANTEE CORS headers even on 500 errors
@app.middleware("http")
async def add_cors_header(request: Request, call_next):
    response = None
    try:
        response = await call_next(request)
    except Exception as e:
        logger.error(f"Middleware caught unhandled exception: {e}", exc_info=True)
        response = JSONResponse(
            status_code=500,
            content={"detail": "Internal server error (Middleware catch)"}
        )
    
    # Force CORS headers on all responses if origin matches or for simplicity in debug
    origin = request.headers.get("origin")
    if origin in origins or "*" in origins:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "*"
    
    return response

# --- Router Imports ---
from app.api.v1.endpoints import jobs as jobs_endpoints
from app.api.v1.endpoints import auth as auth_endpoints
from app.api.v1.endpoints import analyze as analyze_endpoints
from app.api.v1.endpoints import insights as insights_endpoints
from app.api.v1.endpoints import chat as chat_endpoints
from app.api.v1.endpoints import skills as skills_endpoints
from app.api.v1.endpoints import debug as debug_endpoints

# Ensure uploads directory exists
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

logger.info(f"CORS allowed origins: {origins}")

# Include API routers
app.include_router(jobs_endpoints.router, prefix="/api/v1", tags=["jobs"])
app.include_router(auth_endpoints.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(analyze_endpoints.router, prefix="/api/v1", tags=["analyze"])
app.include_router(insights_endpoints.router, prefix="/api/v1", tags=["insights"])
app.include_router(chat_endpoints.router, prefix="/api/v1", tags=["chat"])
app.include_router(skills_endpoints.router, prefix="/api/v1", tags=["skills"])
app.include_router(debug_endpoints.router, prefix="/api/v1/debug", tags=["debug"])

# Exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"Validation error on {request.url.path}: {exc.errors()}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": exc.errors(), "body": exc.body},
    )

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Global exception on {request.method} {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )

# Startup and shutdown events
@app.on_event("startup")
async def startup_db_client():
    await db.connect_to_mongo()

@app.on_event("shutdown")
async def shutdown_db_client():
    await db.close_mongo_connection()
    logger.info("Application shutdown: Disconnected from MongoDB")

# Health check endpoint
@app.get("/health")
async def health_check():
    return {"status": "ok"}

# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "Welcome to Skill2Job API",
        "docs": "/docs"
    }

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
