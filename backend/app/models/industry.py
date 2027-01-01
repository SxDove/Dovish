"""Shenwan industry taxonomy and dated constituent membership."""
from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SourceProvenanceMixin


class IndustryClassification(SourceProvenanceMixin, Base):
    """Shenwan 2021 industry catalog, currently focused on level-one industries."""

    __tablename__ = "industry_classification"
    __table_args__ = (Index("ix_industry_classification_level", "level"),)

    index_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    industry_name: Mapped[str] = mapped_column(String(128), nullable=False)
    level: Mapped[str] = mapped_column(String(8), nullable=False)
    industry_code: Mapped[str] = mapped_column(String(32), nullable=False)
    is_pub: Mapped[str | None] = mapped_column(String(8))
    parent_code: Mapped[str | None] = mapped_column(String(32))
    src_version: Mapped[str] = mapped_column(String(16), nullable=False)


class IndustryMemberHistory(SourceProvenanceMixin, Base):
    """Provider membership intervals; as-of date filters by in_date/out_date."""

    __tablename__ = "industry_member_history"
    __table_args__ = (
        Index("ix_industry_member_stock", "ts_code"),
        Index("ix_industry_member_l1", "l1_code"),
        Index("ix_industry_member_dates", "in_date", "out_date"),
    )

    l1_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    l3_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    in_date: Mapped[date] = mapped_column(Date, primary_key=True)
    out_date: Mapped[date | None] = mapped_column(Date)
    l1_name: Mapped[str] = mapped_column(String(128), nullable=False)
    l2_code: Mapped[str] = mapped_column(String(24), nullable=False)
    l2_name: Mapped[str] = mapped_column(String(128), nullable=False)
    l3_name: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_new: Mapped[str] = mapped_column(String(1), nullable=False)
    src_version: Mapped[str] = mapped_column(String(16), nullable=False)
