"""Central HTTP route registry for the formal application layers."""
from fastapi import APIRouter

from app.api.monitor import router as monitor_router
from app.api.news import router as news_router
from app.api.v1 import router as database_query_router

ROUTERS: tuple[APIRouter, ...] = (
    news_router,
    database_query_router,
    monitor_router,
)
