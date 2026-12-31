"""Central HTTP route registry.

New endpoints belong in ``app.api`` and call services. Existing mixed modules
are imported from ``app.legacy.http`` until each capability is migrated; their
public paths remain unchanged during the transition.
"""
from fastapi import APIRouter

from app.api.monitor import router as monitor_router
from app.api.news import router as news_router
from app.api.v1 import router as database_query_router
from app.legacy.http.canslim import router as canslim_router
from app.legacy.http.global_news import router as global_news_router
from app.legacy.http.industry_chain import router as industry_chain_router
from app.legacy.http.market_calendar import router as market_calendar_router
from app.legacy.http.money_flow import router as money_flow_router
from app.legacy.http.mx import router as mx_router
from app.legacy.http.sectors import router as sectors_router
from app.legacy.http.smallcap import router as smallcap_router
from app.legacy.http.trend_analysis import router as trend_analysis_router

# Order is kept from the original main.py so OpenAPI operation order stays stable.
ROUTERS: tuple[APIRouter, ...] = (
    canslim_router,
    market_calendar_router,
    money_flow_router,
    mx_router,
    news_router,
    sectors_router,
    trend_analysis_router,
    industry_chain_router,
    global_news_router,
    smallcap_router,
    database_query_router,
    monitor_router,
)
