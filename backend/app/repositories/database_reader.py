"""Read-only PostgreSQL catalog and ingestion-audit queries for the database console."""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.metadata import IngestionRun


class SqlDatabaseRepository:
    def __init__(self, session: Session):
        self.session = session

    def server_info(self) -> dict:
        row = self.session.execute(text("""
            SELECT version() AS version,
                   current_database() AS database_name,
                   current_user AS user_name,
                   current_schema() AS schema_name,
                   pg_database_size(current_database()) AS database_size_bytes,
                   pg_size_pretty(pg_database_size(current_database())) AS database_size_pretty,
                   pg_postmaster_start_time() AS started_at,
                   (SELECT setting::int FROM pg_settings WHERE name = 'max_connections') AS max_connections
            FROM pg_stat_activity
            WHERE pid = pg_backend_pid()
        """)).mappings().one()
        connections = self.session.execute(text("""
            SELECT count(*) FILTER (WHERE state = 'active') AS active_connections,
                   count(*) AS total_connections
            FROM pg_stat_activity WHERE datname = current_database()
        """)).mappings().one()
        revision = self.session.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
        return {**dict(row), **dict(connections), "alembic_revision": revision}

    def table_stats(self) -> list[dict]:
        rows = self.session.execute(text("""
            SELECT c.relname AS name,
                   obj_description(c.oid, 'pg_class') AS comment,
                   pg_total_relation_size(c.oid) AS size_bytes,
                   pg_relation_size(c.oid) AS heap_size_bytes,
                   (SELECT count(*) FROM pg_attribute a
                    WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped) AS column_count
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            ORDER BY c.relname
        """)).mappings().all()
        preparer = self.session.get_bind().dialect.identifier_preparer
        result = []
        for row in rows:
            name = row["name"]
            quoted = preparer.quote(name)
            exact_rows = int(self.session.execute(text(f"SELECT count(*) FROM public.{quoted}")).scalar_one())
            result.append({
                "name": name,
                "comment": row["comment"] or "",
                "row_count": exact_rows,
                "size_bytes": int(row["size_bytes"]),
                "heap_size_bytes": int(row["heap_size_bytes"]),
                "column_count": int(row["column_count"]),
                "internal": name == "alembic_version",
            })
        return result

    def asset_counts(self) -> list[dict]:
        rows = self.session.execute(text("SELECT asset_type, count(*) AS count FROM instrument GROUP BY asset_type ORDER BY count DESC")).mappings().all()
        return [dict(row) for row in rows]

    def dataset_coverage(self) -> dict[str, dict]:
        queries = {
            "trade_calendar": "SELECT count(*) FILTER (WHERE is_open) AS sessions, min(cal_date) AS start_date, max(cal_date) AS end_date FROM trade_calendar",
            "daily_price": "SELECT count(DISTINCT ts_code) AS codes, count(DISTINCT trade_date) AS sessions, min(trade_date) AS start_date, max(trade_date) AS end_date FROM daily_price",
            "adj_factor": "SELECT min(trade_date) AS start_date, max(trade_date) AS end_date FROM adj_factor",
            "daily_basic": "SELECT min(trade_date) AS start_date, max(trade_date) AS end_date FROM daily_basic",
            "index_daily": "SELECT count(DISTINCT ts_code) AS codes, count(DISTINCT trade_date) AS sessions, min(trade_date) AS start_date, max(trade_date) AS end_date FROM index_daily",
            "etf_daily": "SELECT count(DISTINCT ts_code) AS codes, count(DISTINCT trade_date) AS sessions, min(trade_date) AS start_date, max(trade_date) AS end_date FROM etf_daily",
            "income_statement": "SELECT count(DISTINCT ts_code) AS codes, min(end_date) AS start_date, max(end_date) AS end_date FROM income_statement",
            "balance_sheet": "SELECT count(DISTINCT ts_code) AS codes, min(end_date) AS start_date, max(end_date) AS end_date FROM balance_sheet",
            "cash_flow": "SELECT count(DISTINCT ts_code) AS codes, min(end_date) AS start_date, max(end_date) AS end_date FROM cash_flow",
            "financial_indicator": "SELECT count(DISTINCT ts_code) AS codes, min(end_date) AS start_date, max(end_date) AS end_date FROM financial_indicator",
        }
        return {key: dict(self.session.execute(text(sql)).mappings().one()) for key, sql in queries.items()}

    def recent_runs(self, limit: int = 20) -> list[IngestionRun]:
        stmt = select(IngestionRun).order_by(IngestionRun.id.desc()).limit(limit)
        return list(self.session.scalars(stmt))
