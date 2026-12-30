"""UrbanPulse AI FastAPI server entry point (M1.5 hardened)."""

from __future__ import annotations

import logging
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from app.api.accidents import router as accidents_router  # noqa: E402
from app.api.aq_forecast import router as aq_forecast_router  # noqa: E402
from app.api.config import router as config_router  # noqa: E402
from app.api.eda import router as eda_router  # noqa: E402
from app.api.flood import router as flood_router  # noqa: E402
from app.api.geospatial import router as geospatial_router  # noqa: E402
from app.api.ingestion import router as ingestion_router  # noqa: E402
from app.api.pipeline import router as pipeline_router  # noqa: E402
from app.api.scenarios import router as scenarios_router  # noqa: E402
from app.api.traffic import router as traffic_router  # noqa: E402
from app.api.transit import router as transit_router  # noqa: E402
from app.api.warehouse import router as warehouse_router  # noqa: E402
from app.core.settings import get_settings  # noqa: E402
from urbanpulse.common.logging_utils import get_logger, log_event, set_run_id  # noqa: E402


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize required directories and emit structured startup/shutdown logs."""
    settings = get_settings()
    logger = get_logger("urbanpulse.api", level=settings.log_level)
    settings.ensure_directories()
    log_event(
        logger,
        logging.INFO,
        "api_startup",
        environment=settings.environment,
        default_city=settings.default_city,
        version=settings.app_version,
    )
    yield
    log_event(logger, logging.INFO, "api_shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    logger = get_logger("urbanpulse.api", level=settings.log_level)
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "UrbanPulse AI — Modular Urban Intelligence & Data Engineering API. "
            "Preserves epistemic provenance and honest NULL missing-data semantics."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = f"req_{uuid.uuid4().hex[:12]}"
        set_run_id(req_id)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            response.headers["X-Request-ID"] = req_id
            log_event(
                logger,
                logging.INFO,
                "http_request",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=duration_ms,
            )
            return response
        finally:
            set_run_id(None)

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        log_event(
            logger,
            logging.ERROR,
            "unhandled_api_error",
            path=request.url.path,
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "message": "An unexpected internal error occurred.",
                "error_type": type(exc).__name__,
            },
        )

    application.include_router(config_router)
    application.include_router(pipeline_router)
    application.include_router(ingestion_router)
    application.include_router(geospatial_router)
    application.include_router(warehouse_router)
    application.include_router(eda_router)
    application.include_router(traffic_router)
    application.include_router(aq_forecast_router)
    application.include_router(flood_router)
    application.include_router(accidents_router)
    application.include_router(transit_router)
    application.include_router(scenarios_router)
    return application


app = create_app()
