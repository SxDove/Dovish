"""Market calendar annotations and weekday-effect statistics from PostgreSQL."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from sqlalchemy.orm import Session

from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository

try:
    from chinese_calendar import get_holiday_detail
except Exception:
    get_holiday_detail = None

HOLIDAY_CN = {"New Year's Day": "元旦", "Spring Festival": "春节", "Qingming Festival": "清明节", "Tomb-sweeping Day": "清明节", "Labor Day": "劳动节", "Labour Day": "劳动节", "Dragon Boat Festival": "端午节", "Mid-Autumn Festival": "中秋节", "Mid-autumn Festival": "中秋节", "National Day": "国庆节", "Teachers' Day": "教师节", "Army Day": "建军节", "International Women's Day": "妇女节", "International Children's Day": "儿童节"}


def _holiday_name(day: date):
    if get_holiday_detail is None:
        return None, None
    try:
        is_holiday, name = get_holiday_detail(day)
        return is_holiday, HOLIDAY_CN.get(name, name)
    except Exception:
        return None, None


def _nth_weekday(year, month, weekday, nth):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + (nth - 1) * 7)


def _next_trade_day(day, trade_days):
    while day not in trade_days:
        day += timedelta(days=1)
    return day


class MarketCalendarService:
    def __init__(self, session: Session):
        self.metadata = SqlMetadataRepository(session)
        self.market = SqlMarketRepository(session)

    def get_month(self, month: str = "", force: bool = False) -> dict:
        if month and len(month) == 6 and month.isdigit():
            year, mon = int(month[:4]), int(month[4:])
        else:
            today = date.today(); year, mon = today.year, today.month
        rows = self.metadata.get_trade_days(date(year, 1, 1), date(year, 12, 31), "SSE", True)
        if not rows:
            return {"error": f"数据库没有 {year} 年交易日历"}
        trade_days = {item.cal_date for item in rows}
        markers = {}
        for m in range(1, 13):
            marks = {(_next_trade_day(_nth_weekday(year, m, 4, 3), trade_days), "futures"), (_next_trade_day(_nth_weekday(year, m, 2, 4), trade_days), "etf_option")}
            month_days = sorted(day for day in trade_days if day.month == m)
            if len(month_days) >= 2:
                marks.add((month_days[-2], "a50"))
            if m in (4, 8, 10):
                marks.add((_next_trade_day(date(year, m, 30), trade_days), "report"))
            markers[m] = marks
        days = []
        current = date(year, 1, 1)
        while current.year == year:
            is_open = current in trade_days
            is_holiday, holiday_name = _holiday_name(current)
            month_end = (current + timedelta(days=1)).month != current.month
            marks = {kind for day, kind in markers[current.month] if day == current}
            days.append({"date": current.isoformat(), "is_trade": is_open, "holiday": holiday_name if is_holiday else None, "adjust": is_open and current.weekday() >= 5, "futures": "futures" in marks, "etf_option": "etf_option" in marks, "a50": "a50" in marks, "month_end": month_end, "quarter_end": month_end and current.month in (3, 6, 9, 12), "report": "report" in marks})
            current += timedelta(days=1)
        return {"year": year, "month": mon, "today": date.today().isoformat(), "days": [d for d in days if d["date"].startswith(f"{year:04d}-{mon:02d}")], "source": "postgresql"}

    def weekly_effect(self, years: int = 5, months: int = 0, index: str = "000001.SH", force: bool = False) -> dict:
        code = index.upper()
        end = self.market.get_latest_trade_date("daily_price")
        if end is None:
            return {"error": "没有可用行情日期"}
        if months > 0:
            months = max(1, min(12, months)); years = 0; start = end - timedelta(days=months * 30 + 15)
        else:
            years = max(1, min(10, years)); months = 0; start = end - timedelta(days=365 * years + 30)
        rows = self.market.get_index_daily(code, start, end)
        if not rows:
            return {"error": f"数据库没有 {code} 指数日线，请先同步 index_daily"}
        names = ["周一", "周二", "周三", "周四", "周五"]
        stats = []
        for weekday in range(5):
            values = [float(item.price_change_pct) for item in rows if item.trade_date.weekday() == weekday and item.price_change_pct is not None]
            stats.append({"weekday": weekday, "name": names[weekday], "avg_pct": round(sum(values) / len(values), 2) if values else 0.0, "win_rate": round(sum(v > 0 for v in values) / len(values) * 100, 1) if values else 0.0, "count": len(values)})
        return {"index": code, "index_name": "上证指数" if code == "000001.SH" else code, "years": years, "months": months, "end_date": rows[-1].trade_date.strftime("%Y%m%d"), "stats": stats, "source": "postgresql"}
