import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.akshare_proxy import router as data_router
from app.api.canslim import router as canslim_router
from app.api.mx import router as mx_router
from app.api.news import router as news_router
from app.api.signals import router as signals_router
from app.api.stock_pool import router as pool_router

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

app = FastAPI(title="Dovish API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(data_router)
app.include_router(canslim_router)
app.include_router(mx_router)
app.include_router(news_router)
app.include_router(signals_router)
app.include_router(pool_router)


@app.get("/")
def root():
    return {"message": "Dovish API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}
