import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import meta, race
from app.config import Settings, get_settings
from app.deps import RateLimiter, build_context
from app.study import api as study_api


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Loads the ONNX model, builds/loads per-domain vector indexes and pre-populates the query caches
        # (build_domains warms every preset query/paraphrase) before serving traffic; /api/health reports `ready`.
        app.state.ready = False
        app.state.ctx = await asyncio.to_thread(build_context, settings)
        app.state.limiter = RateLimiter(settings.rate_limit_per_min)
        app.state.meta_limiter = RateLimiter(settings.rate_limit_meta_per_min)
        # Private study library: only when STUDY_PASSWORD is set (a separate deployment from the public demo).
        app.state.study = await asyncio.to_thread(study_api.build_study, settings, app.state.ctx.embedder)
        app.state.ready = True
        yield
        study = app.state.study
        if study is not None:
            for t in list(study.tasks):
                t.cancel()
            if study.sync:
                await asyncio.to_thread(study.sync.stop, study.store)

    app = FastAPI(title="DualSight: Naive AI vs. Nathan's Engineered AI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
        expose_headers=["Retry-After"],  # read by the frontend 429 countdown; hidden cross-origin otherwise
        max_age=600,
    )
    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        return response

    app.include_router(meta.router, prefix="/api")
    app.include_router(race.router, prefix="/api")
    app.include_router(study_api.router, prefix="/api")
    return app


app = create_app()
