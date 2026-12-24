
import sqlite3

from pathlib import Path
from typing import Annotated, Generator

from fastapi import Depends

from app.database.connection import DB_PATH, get_connection
from app.services.ingestion_service import IngestionService
from app.services.reconciliation_service import ReconciliationService

from app.services.investigation_service import (
    InvestigationService,
)

def get_db_path() -> Path:
    return Path(DB_PATH)


DatabasePath = Annotated[Path, Depends(get_db_path)]


def get_db(
    db_path: DatabasePath,
) -> Generator[sqlite3.Connection, None, None]:

    conn = get_connection(
        db_path,
        check_same_thread=False,
    )

    try:
        yield conn

    finally:
        conn.close()

def get_ingestion_service(
    db_path: DatabasePath,
) -> IngestionService:
    return IngestionService(db_path=db_path)


def get_reconciliation_service(
    db_path: DatabasePath,
) -> ReconciliationService:
    return ReconciliationService(db_path=db_path)


DatabaseDependency = Annotated[
    sqlite3.Connection,
    Depends(get_db),
]

IngestionServiceDependency = Annotated[
    IngestionService,
    Depends(get_ingestion_service),
]

ReconciliationServiceDependency = Annotated[
    ReconciliationService,
    Depends(get_reconciliation_service),
]

def get_investigation_service(
    db_path: DatabasePath,
) -> InvestigationService:

    return InvestigationService(
        db_path=db_path
    )


InvestigationServiceDependency = Annotated[
    InvestigationService,
    Depends(get_investigation_service),
]