from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from dotenv import load_dotenv
import os
import time
import uuid
import logging

load_dotenv()

from app.config import settings
from app.database import db

import uvicorn

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Skill2Job API",
    description="API for Skill-Flow-AI — career insights, resume analysis, chat",
    openapi_url="/openapi.json",
)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:3000",
    "https://skill-flow-ai-37166.vercel.app",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",   # covers all preview deploys
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Request-ID + Latency Logging Middleware
# ---------------------------------------------------------------------------

def _extract_ip(request: Request) -> str:
    """Honur X-Forwarded-For set by Render/Vercel reverse proxies."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]          # short 8-char ID for logs
    request.state.request_id = request_id

    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # Let the global exception handler deal with it; add CORS headers here
        # so the browser still receives Access-Control-Allow-Origin
        raise
    finally:
        latency_ms = (time.perf_counter() - start) * 1000

    # Attach request-id to response headers for client-side tracing
    response.headers["X-Request-ID"] = request_id

    # Log structured request info
    logger.info(
        "[%s] %s %s → %d  %.1fms  ip=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        latency_ms,
        _extract_ip(request),
    )
    return response


# ---------------------------------------------------------------------------
# Router Imports
# ---------------------------------------------------------------------------
from app.api.v1.endpoints import jobs as jobs_endpoints
from app.api.v1.endpoints import auth as auth_endpoints
from app.api.v1.endpoints import analyze as analyze_endpoints
from app.api.v1.endpoints import insights as insights_endpoints
from app.api.v1.endpoints import chat as chat_endpoints
from app.api.v1.endpoints import skills as skills_endpoints
from app.api.v1.endpoints import debug as debug_endpoints

# ---------------------------------------------------------------------------
# Uploads
# ---------------------------------------------------------------------------
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

logger.info("CORS origins: %s + *.vercel.app (regex)", _CORS_ORIGINS)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(jobs_endpoints.router,     prefix="/api/v1",       tags=["jobs"])
app.include_router(auth_endpoints.router,     prefix="/api/v1/auth",  tags=["auth"])
app.include_router(analyze_endpoints.router,  prefix="/api/v1",       tags=["analyze"])
app.include_router(insights_endpoints.router, prefix="/api/v1",       tags=["insights"])
app.include_router(chat_endpoints.router,     prefix="/api/v1",       tags=["chat"])
app.include_router(skills_endpoints.router,   prefix="/api/v1",       tags=["skills"])
app.include_router(debug_endpoints.router,    prefix="/api/v1/debug", tags=["debug"])

# ---------------------------------------------------------------------------
# Exception Handlers
# ---------------------------------------------------------------------------

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(
        "[%s] Validation error on %s: %s",
        getattr(request.state, "request_id", "-"),
        request.url.path,
        exc.errors(),
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": exc.errors(), "body": str(exc.body)},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "-")
    logger.error(
        "[%s] Unhandled exception on %s %s: %s",
        request_id,
        request.method,
        request.url.path,
        exc,
        exc_info=True,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "error": {
                "code":       "internal_server_error",
                "message":    "An unexpected error occurred. Please try again.",
                "request_id": request_id,
            },
        },
        headers={
            # Ensure CORS headers are present even on 500s
            "Access-Control-Allow-Origin":  "*",
            "Access-Control-Allow-Headers": "*",
        },
    )


# ---------------------------------------------------------------------------
# Startup / Shutdown
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def startup_db_client():
    await db.connect_to_mongo()
    # Initialise rate limiter (with optional Redis)
    from app.services import rate_limiter
    await rate_limiter.init(redis_url=settings.REDIS_URL)


@app.on_event("shutdown")
async def shutdown_db_client():
    await db.close_mongo_connection()
    logger.info("Application shutdown complete")


# ---------------------------------------------------------------------------
# Health + Root
# ---------------------------------------------------------------------------

@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"message": "Skill2Job API", "docs": "/docs"}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True, log_level="info")
