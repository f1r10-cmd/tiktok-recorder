"""FastAPI application entry point for the TikTok Recorder management platform."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import accounts, auth, events, queue, recordings, resources, system
from app.api import settings as settings_api
from app.api.deps import AuthManager
from app.config import Settings, get_settings
from app.context import AppContext
from app.logging_config import setup_logging
from app.services.errors import DomainError

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    setup_logging(settings.logs_dir)
    context = await AppContext.create(settings)
    app.state.context = context
    app.state.auth = AuthManager(settings)
    await context.startup()
    logger.info("management backend ready on http://%s:%s", settings.host, settings.port)
    try:
        yield
    finally:
        await context.shutdown()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(
        title="TikTok Live Recorder Management",
        description=(
            "Management, queueing, resource-aware admission and monitoring for an "
            "existing TikTok Live recorder engine. The recorder itself is an external "
            "dependency invoked through its verified CLI."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = settings

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(DomainError)
    async def _domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(exc.errors())})

    @app.exception_handler(Exception)
    async def _unhandled_error(_request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
        logger.exception("unhandled error: %s", exc)
        return JSONResponse(status_code=500, content={"detail": "internal server error"})

    for router in (
        system.router,
        auth.router,
        accounts.router,
        recordings.router,
        queue.router,
        resources.router,
        settings_api.router,
        events.router,
    ):
        app.include_router(router)

    if settings.frontend_dist.is_dir() and (settings.frontend_dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(settings.frontend_dist), html=True), name="frontend")
        logger.info("serving frontend from %s", settings.frontend_dist)
    else:  # pragma: no cover - during development
        logger.warning("frontend build not found at %s (run npm run build)", settings.frontend_dist)

    return app


app = create_app()


def main() -> None:  # pragma: no cover - manual entry point
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":  # pragma: no cover
    main()
