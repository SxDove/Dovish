"""Central HTTP route registry for the formal application layers."""
from fastapi import APIRouter

from app.api.agent import router as agent_router
from app.api.backtest import router as backtest_router
from app.api.database import router as database_console_router
from app.api.monitor import router as monitor_router
from app.api.news import router as news_router
from app.api.strategies import router as strategies_router
from app.api.v1 import router as database_query_router

ROUTERS: tuple[APIRouter, ...] = (
    news_router,
    database_query_router,
    database_console_router,
    backtest_router,
    strategies_router,
    agent_router,
    monitor_router,
)
