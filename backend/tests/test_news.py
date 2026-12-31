from __future__ import annotations

from app.data_sources.eastmoney.global_news import EastmoneyGlobalNewsSource
from app.services.news import NewsService


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _Session:
    def __init__(self, payload):
        self.headers = {}
        self.calls = []
        self._payload = payload

    def get(self, url, *, params, headers, timeout):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return _Response(self._payload)


def test_eastmoney_global_news_normalizes_contract_and_category():
    session = _Session({"data": {"fastNewsList": [
        {"title": "第一条快讯", "summary": "【第一条快讯】第一段正文。", "showTime": "2026-12-31 10:00:00", "code": "202612310001"},
        {"title": "市场标题", "digest": "正文摘要", "showtime": "2026-12-31 10:01:00", "url_w": "https://example.test/news", "column_name": "全球"},
    ]}})
    source = EastmoneyGlobalNewsSource(session=session, min_interval=0)
    result = source.fetch_global_news(limit=2, category="基金")
    assert session.calls[0]["params"]["fastColumn"] == "103"
    assert session.calls[0]["params"]["pageSize"] == 2
    assert result[0] == {
        "title": "第一条快讯", "time": "2026-12-31 10:00:00", "source": "东财7×24",
        "url": "https://finance.eastmoney.com/a/202612310001.html", "content": "第一段正文。", "category": "基金",
    }
    assert result[1]["title"] == "市场标题" and result[1]["content"] == "正文摘要"
    assert result[1]["url"] == "https://example.test/news"


def test_news_service_shapes_global_success_and_failure_contracts():
    class _Source:
        def __init__(self, items=None, error=None):
            self.items = items or []
            self.error = error

        def fetch_global_news(self, limit=50, category=""):
            if self.error:
                raise RuntimeError(self.error)
            return self.items

    assert NewsService(global_source=_Source(items=[{"title": "ok"}])).get_global_news(limit=1) == {"news": [{"title": "ok"}], "total": 1}
    failed = NewsService(global_source=_Source(error="provider unavailable")).get_global_news(limit=1)
    assert failed == {"error": "provider unavailable", "news": [], "total": 0}
