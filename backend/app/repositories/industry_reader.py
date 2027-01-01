"""Read-side Shenwan classifications and point-in-time constituent membership."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.industry import IndustryClassification, IndustryMemberHistory


class SqlIndustryRepository:
    def __init__(self, session: Session):
        self.session = session

    def list_classifications(self, level: str = "L1", src_version: str = "SW2021") -> list[IndustryClassification]:
        stmt = select(IndustryClassification).where(IndustryClassification.level == level, IndustryClassification.src_version == src_version).order_by(IndustryClassification.index_code)
        return list(self.session.scalars(stmt))

    def list_memberships(self, *, src_version: str = "SW2021") -> list[IndustryMemberHistory]:
        """Load all membership intervals once for in-memory point-in-time lookup.

        Backtests call industry lookup on every trade and signal date. Querying
        the full table for each date makes a one-year script backtest spend most
        of its time scanning the same rows repeatedly.
        """
        stmt = (
            select(IndustryMemberHistory)
            .where(IndustryMemberHistory.src_version == src_version)
            .order_by(IndustryMemberHistory.ts_code, IndustryMemberHistory.in_date)
        )
        return list(self.session.scalars(stmt))

    def members_as_of(self, trade_date: date, *, src_version: str = "SW2021") -> list[IndustryMemberHistory]:
        stmt = select(IndustryMemberHistory).where(
            IndustryMemberHistory.src_version == src_version,
            IndustryMemberHistory.in_date <= trade_date,
            or_(IndustryMemberHistory.out_date.is_(None), IndustryMemberHistory.out_date > trade_date),
        ).order_by(IndustryMemberHistory.ts_code, IndustryMemberHistory.in_date)
        return list(self.session.scalars(stmt))

    def industry_map_as_of(self, trade_date: date, *, src_version: str = "SW2021") -> dict[str, str]:
        rows = self.members_as_of(trade_date, src_version=src_version)
        mapping: dict[str, str] = {}
        for row in rows:
            mapping[row.ts_code.upper()] = row.l1_name
        return mapping

    def count_classifications(self, src_version: str = "SW2021") -> int:
        return int(self.session.execute(select(func.count()).select_from(IndustryClassification).where(IndustryClassification.src_version == src_version)).scalar_one())

    def count_members(self, src_version: str = "SW2021") -> int:
        return int(self.session.execute(select(func.count()).select_from(IndustryMemberHistory).where(IndustryMemberHistory.src_version == src_version)).scalar_one())
