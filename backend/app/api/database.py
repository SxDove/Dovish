"""HTTP endpoints for live database details and incremental ingestion control."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.database import DatabaseService, SyncAlreadyRunning, database_sync_manager

router = APIRouter(prefix="/api/v1/database", tags=["database-console"])


@router.get("/overview")
def database_overview(db: Session = Depends(get_db)):
    """Return live PostgreSQL catalog, coverage, storage and ingestion status."""
    return DatabaseService(db).overview()


@router.get("/sync")
def database_sync_status():
    """Return the current background incremental sync job state."""
    return database_sync_manager.snapshot()


@router.post("/sync", status_code=202)
def database_sync_start():
    """Start incremental Tushare -> PostgreSQL collection in the background."""
    try:
        return database_sync_manager.start()
    except SyncAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
