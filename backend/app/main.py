from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import ROUTERS
from app.core.config import get_settings
from app.core.monitoring import install_request_monitor

app = FastAPI(title="Dovish API", version="0.1.0")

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
