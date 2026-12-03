"""FastAPI application entry point.

  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import logging
import warnings
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import get_settings
from app.core.container import get_services
from app.core.logging import setup_logging

warnings.filterwarnings("ignore", category=FutureWarning)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    setup_logging(s.log_level)
    svc = get_services()  # load models + indexes at startup, not on first request
    st = svc.db.stats()
    log.info("Knowledge base: %d documents, %d chunks, %d vectors | LLM: %s | embeddings: %s",
             st["documents"], st["chunks"], svc.store.count(), svc.llm.describe(), svc.embedder.model_id)
    if svc.llm_warning:
        log.warning(svc.llm_warning)
    if st["chunks"] == 0:
        log.warning("Knowledge base is empty. Run: python scripts/fetch_sources.py && python scripts/ingest.py")
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.app_name, version="1.0.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errs = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": "Invalid request", "errors": errs})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("Unhandled error: %s", exc)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    app.include_router(router)
    return app


app = create_app()
