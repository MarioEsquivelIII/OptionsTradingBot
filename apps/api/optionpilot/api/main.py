"""OptionPilot FastAPI application.

Wires logging, CORS (allowlist), security headers, a lightweight rate limiter and
all routers. On startup it ensures the baseline rows exist. Generated OpenAPI is
served at ``/docs``. No live-execution code path is reachable in this build.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..db.session import get_sessionmaker
from ..seed.bootstrap import ensure_baseline
from .routers import ALL_ROUTERS


def _configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
    ]
    processors.append(
        structlog.processors.JSONRenderer()
        if settings.log_json
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(processors=processors)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    log = structlog.get_logger()
    log.info(
        "startup",
        app=settings.app_name,
        env=settings.optionpilot_env,
        live_trading_enabled=settings.live_trading_enabled,
        live_execution_possible=settings.live_execution_possible,
    )
    # Ensure baseline rows (best-effort; requires migrations to have run).
    try:
        sm = get_sessionmaker()
        async with sm() as session:
            await ensure_baseline(session, settings)
            await session.commit()
    except Exception as exc:  # pragma: no cover - startup resilience
        log.warning("bootstrap_skipped", error=str(exc))
    yield
    log.info("shutdown")


def create_app() -> FastAPI:
    _configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="OptionPilot API",
        version="0.1.0",
        description=(
            "AI-assisted options research & paper-trading. Starts and stays in PAPER mode; "
            "live trading is disabled by default and can never be enabled silently."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # --- lightweight in-memory rate limiter (per client IP) ---
    _hits: dict[str, deque[float]] = defaultdict(deque)
    window, max_requests = 60.0, 300

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):  # type: ignore[no-untyped-def]
        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = _hits[client]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return JSONResponse(status_code=429, content={"detail": "rate limit exceeded"})
        bucket.append(now)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    for router in ALL_ROUTERS:
        app.include_router(router)

    return app


app = create_app()
