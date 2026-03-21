from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from dotenv import load_dotenv
import os
import time
import uuid
import base64
import json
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
    """Honour X-Forwarded-For set by Render/Vercel reverse proxies."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _extract_jwt_user_id(request: Request) -> str:
    """
    Decode the JWT payload section WITHOUT signature verification.
    Works for any RS256 JWT — just base64url-decodes the middle section.
    Returns the `sub` claim or 'anonymous'.
    """
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return "anonymous"
    try:
        token  = auth.removeprefix("Bearer ").strip()
        parts  = token.split(".")
        if len(parts) < 2:
            return "anonymous"
        # JWT uses base64url without padding — add padding back
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        payload     = json.loads(base64.urlsafe_b64decode(payload_b64))
        return payload.get("sub", "anonymous")
    except Exception:
        return "anonymous"


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]
    request.state.request_id = request_id
    user_id    = _extract_jwt_user_id(request)
    path       = request.url.path

    # Record request arrival
    from app.services import metrics
    await metrics.record_request(path)

    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        raise
    finally:
        latency_ms = (time.perf_counter() - start) * 1000

    response.headers["X-Request-ID"] = request_id

    # Record response + latency
    await metrics.record_response(path, response.status_code, latency_ms, user_id)

    logger.info(
        "[%s] %s %s → %d  %.1fms  user=%s  ip=%s",
        request_id,
        request.method,
        path,
        response.status_code,
        latency_ms,
        user_id,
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
# Health + Metrics + Root
# ---------------------------------------------------------------------------

@app.get("/health")
async def health_check():
    from app.services import circuit_breaker as cb_module
    return {
        "status": "ok",
        "circuit_breakers": {
            "groq":    cb_module.groq_breaker.state.value,
            "jsearch": cb_module.jsearch_breaker.state.value,
        },
    }


@app.get("/metrics")
async def get_metrics():
    """
    In-memory observability snapshot.
    Returns total counters, per-endpoint breakdown, external API failure counts,
    circuit-breaker states, and a rolling 120-second error rate.
    """
    from app.services import metrics
    return await metrics.get_snapshot()


@app.get("/")
async def root():
    return {"message": "Skill2Job API", "docs": "/docs"}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True, log_level="info")
