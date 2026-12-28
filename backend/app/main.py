from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.api.canslim import router as canslim_router
from app.api.market_calendar import router as market_cal_router
from app.api.money_flow import router as money_flow_router
from app.api.mx import router as mx_router
from app.api.news import router as news_router
from app.api.sectors import router as sectors_router
from app.api.trend_analysis import router as trend_router
from app.api.industry_chain import router as industry_chain_router
from app.api.global_news import router as global_news_router
from app.api.smallcap import router as smallcap_router
from app.api.monitor import router as monitor_router
from app.monitoring import install_request_monitor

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

app.include_router(canslim_router)
app.include_router(market_cal_router)
app.include_router(money_flow_router)
app.include_router(mx_router)
app.include_router(news_router)
app.include_router(sectors_router)
app.include_router(trend_router)
app.include_router(industry_chain_router)
app.include_router(global_news_router)
app.include_router(smallcap_router)
app.include_router(monitor_router)


@app.get("/")
def root():
    return {"message": "Dovish API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}
