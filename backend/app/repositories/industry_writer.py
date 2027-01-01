"""PostgreSQL upserts for Shenwan classifications and membership history."""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.models.industry import IndustryClassification, IndustryMemberHistory
from app.repositories._upsert import UpsertResult, upsert_rows


class SqlIndustryWriter:
    def __init__(self, session: Session, chunk_size: int = 1000):
        self.session = session
        self.chunk_size = chunk_size

    def upsert_classifications(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("industry_name", "level", "industry_code", "is_pub", "parent_code", "src_version", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, IndustryClassification, rows, [IndustryClassification.index_code], columns, self.chunk_size)

    def upsert_members(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("out_date", "l1_name", "l2_code", "l2_name", "l3_name", "name", "is_new", "src_version", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(
            self.session,
            IndustryMemberHistory,
            rows,
            [IndustryMemberHistory.l1_code, IndustryMemberHistory.l3_code, IndustryMemberHistory.ts_code, IndustryMemberHistory.in_date],
            columns,
            self.chunk_size,
        )
