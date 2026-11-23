"""FastAPI app factory. Bind: 127.0.0.1:8000 (see Makefile `api`). CORS: the two portal origins only.

TRACE: REQ FR-06..FR-14 (TDS §8, §10)
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import close_draft, config, consulta, inbox, loads, panel, tracking, users, views
from app.api.state import AppState, NoLoadError

ALLOWED_ORIGINS = ["http://localhost:3000", "http://localhost:3001"]


def create_app(state: AppState | None = None, *, autoload: bool = True) -> FastAPI:
    st = state or AppState()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if autoload:
            st.ensure_loaded()
        yield

    app = FastAPI(title="SPP Monitor API", version="0.1.0", lifespan=lifespan)
    app.state.spp = st
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[*ALLOWED_ORIGINS, *(o for o in os.environ.get("SPP_CORS_EXTRA_ORIGINS", "").split(",") if o)],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(NoLoadError)
    async def _no_load(_: Request, exc: NoLoadError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    for r in (
        loads.router,
        views.router,
        tracking.router,
        consulta.router,
        config.router,
        inbox.router,
        close_draft.router,
        users.router,
        panel.router,
    ):
        app.include_router(r)
    return app


app = create_app()
