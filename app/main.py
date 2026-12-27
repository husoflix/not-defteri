from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.archive import archive_worker_loop, sweep_expired_shopping_items
from app.db import Database, DatabaseConfigError, DatabaseError, create_database
from app.routers import auth, dashboard, members, notes, payments, purchases, shopping
from app.schema import init_schema, seed_default_group

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_app(db_override: Database | None = None, start_worker: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db = None
        app.state.db_error = None
        db: Database | None = None
        worker_task: asyncio.Task | None = None

        if db_override is not None:
            db = db_override
        else:
            try:
                db = create_database()
            except DatabaseConfigError as exc:
                logger.error("Veritabanı yapılandırma hatası: %s", exc)
                app.state.db_error = str(exc)

        if db is not None:
            app.state.db = db
            try:
                await init_schema(db)
                await seed_default_group(db)
                if not config.IS_SERVERLESS:
                    await sweep_expired_shopping_items(db)
                    if start_worker:
                        worker_task = asyncio.create_task(archive_worker_loop(db))
                logger.info(
                    "Ortak Not Defteri uygulaması hazır. db_mode=%s serverless=%s CORS origins=%s",
                    db.db_mode,
                    config.IS_SERVERLESS,
                    config.CORS_ORIGINS,
                )
            except DatabaseError as exc:
                logger.error("Veritabanı başlangıç hatası: %s", exc)
                app.state.db = None
                app.state.db_error = "Veritabanı bağlantısı kurulamadı. Lütfen ortam değişkenlerini kontrol et."
                if db_override is None:
                    await db.close()
                db = None

        try:
            yield
        finally:
            if worker_task:
                worker_task.cancel()
                try:
                    await worker_task
                except asyncio.CancelledError:
                    pass
            if db is not None and db_override is None:
                await db.close()

    app = FastAPI(
        title="Ortak Not Defterimiz API",
        version="1.2.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def require_configured_db(request: Request, call_next):
        if (
            request.method != "OPTIONS"
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/health"
            and getattr(request.app.state, "db", None) is None
        ):
            detail = (
                getattr(request.app.state, "db_error", None)
                or "Veritabanı yapılandırılmamış."
            )
            return JSONResponse(status_code=503, content={"detail": detail})
        return await call_next(request)

    @app.exception_handler(DatabaseError)
    async def handle_database_error(request: Request, exc: DatabaseError):
        logger.error("DatabaseError on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=503,
            content={"detail": "Veritabanı bağlantı hatası. Lütfen tekrar dene."},
        )

    # Add CORSMiddleware LAST so Starlette wraps everything (including 503/500 responses)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_origin_regex=config.CORS_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Type"],
    )

    app.include_router(auth.router)
    app.include_router(dashboard.router)
    app.include_router(shopping.router)
    app.include_router(purchases.router)
    app.include_router(payments.router)
    app.include_router(members.router)
    app.include_router(notes.router)

    @app.get("/api/health")
    async def health(request: Request):
        db: Database | None = getattr(request.app.state, "db", None)
        realtime_mode = "poll" if config.IS_SERVERLESS else "sse"
        if db is None:
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "service": "ortak-not-defteri-api",
                    "db_mode": "unconfigured",
                    "serverless": config.IS_SERVERLESS,
                    "realtime_mode": realtime_mode,
                    "error": getattr(request.app.state, "db_error", None),
                },
            )
        return {
            "ok": True,
            "service": "ortak-not-defteri-api",
            "db_mode": db.db_mode,
            "serverless": config.IS_SERVERLESS,
            "realtime_mode": realtime_mode,
        }

    frontend_dir = config.FRONTEND_DIR
    if frontend_dir.exists():
        for subdir in ("css", "js", "vendor", "assets"):
            sub_path = frontend_dir / subdir
            if sub_path.exists():
                app.mount(f"/{subdir}", StaticFiles(directory=str(sub_path)), name=f"frontend_{subdir}")

        @app.get("/config.js")
        async def serve_frontend_config():
            return FileResponse(
                str(frontend_dir / "config.js"),
                media_type="application/javascript",
                headers={"Cache-Control": "no-cache"},
            )

        @app.get("/")
        async def serve_index():
            return FileResponse(
                str(frontend_dir / "index.html"),
                headers={"Cache-Control": "no-cache"},
            )

    return app


app = create_app()
