from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.archive import archive_worker_loop, sweep_expired_shopping_items
from app.db import Database, create_database
from app.routers import auth, dashboard, members, notes, payments, purchases, shopping
from app.schema import init_schema, seed_default_group

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_app(db_override: Database | None = None, start_worker: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = db_override if db_override is not None else create_database()
        app.state.db = db
        await init_schema(db)
        await seed_default_group(db)
        await sweep_expired_shopping_items(db)

        worker_task: asyncio.Task | None = None
        if start_worker:
            worker_task = asyncio.create_task(archive_worker_loop(db))

        logger.info("Ortak Not Defteri uygulaması hazır.")
        try:
            yield
        finally:
            if worker_task:
                worker_task.cancel()
                try:
                    await worker_task
                except asyncio.CancelledError:
                    pass
            if db_override is None:
                await db.close()

    app = FastAPI(
        title="Ortak Not Defterimiz API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.include_router(auth.router)
    app.include_router(dashboard.router)
    app.include_router(shopping.router)
    app.include_router(purchases.router)
    app.include_router(payments.router)
    app.include_router(members.router)
    app.include_router(notes.router)

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    if config.STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

    @app.get("/")
    async def serve_index():
        return FileResponse(str(config.STATIC_DIR / "index.html"))

    return app


app = create_app()
