
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.api.dependencies import get_db_path
from app.api.routes.health import router as health_router
from app.database.connection import DB_PATH, initialize_database

from app.api.routes.documents import router as documents_router
from app.api.routes.ingestions import router as ingestions_router
from app.api.routes.records import router as records_router

from app.api.routes.reconciliation import (
    router as reconciliation_router,
)

import logging

from app.api.exceptions import (
    register_exception_handlers,
)

from app.api.routes.investigations import (
    router as investigations_router,
)

def create_app(
    db_path: str | Path = DB_PATH,
) -> FastAPI:

    database_path = Path(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize_database(database_path)
        yield

    app = FastAPI(
        title="ReconFlow API",
        description=(
            "Intelligent invoice reconciliation system "
            "for automated three-way matching."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    register_exception_handlers(app)

    app.dependency_overrides[get_db_path] = (
        lambda: database_path
    )

    app.include_router(health_router)

    app.include_router(
        documents_router,
        prefix="/api/v1",
    )

    app.include_router(
        ingestions_router,
        prefix="/api/v1",
    )

    app.include_router(
        records_router,
        prefix="/api/v1",
    )

    app.include_router(
        reconciliation_router,
        prefix="/api/v1",
    )

    app.include_router(
        investigations_router,
        prefix="/api/v1",
    )

    return app

logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(name)s | "
        "%(message)s"
    ),
)

app = create_app()
