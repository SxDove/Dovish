from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import ROUTERS
from app.core.config import get_settings
from app.core.monitoring import install_request_monitor
from app.db.session import SessionLocal
from app.services.backtest_library import BacktestLibraryService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Backtests run in-process. A row left as running after a hard restart has no
    # worker anymore and must not remain a zombie in the UI forever.
    try:
        with SessionLocal() as session:
            recovered = BacktestLibraryService(session).recover_interrupted_runs()
        if recovered:
            logger.warning("Marked interrupted backtest runs as failed after restart: %s", recovered)
    except Exception:
        logger.exception("Unable to reconcile interrupted backtest runs during startup")
    yield


app = FastAPI(title="Dovish API", version="0.1.0", lifespan=lifespan)

_settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(_settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
install_request_monitor(app)

for router in ROUTERS:
    app.include_router(router)


@app.get("/")
def root():
    return {"message": "Dovish API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}
