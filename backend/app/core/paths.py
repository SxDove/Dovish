"""Canonical filesystem locations used by the backend.

Modules should derive data paths from here instead of counting ``..`` levels
from their own file. Keeping this in ``core`` makes moving a module safe.
"""
from __future__ import annotations

from pathlib import Path

# .../backend/app/core/paths.py -> backend
BACKEND_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = BACKEND_ROOT / "app"
DATA_DIR = BACKEND_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
PRIVATE_DIR = DATA_DIR / "private"

# Transitional resources used only by the quarantined legacy adapters.
MIAOXIANG_DIR = APP_ROOT / "data_sources" / "legacy" / "miaoxiang"
MX_SCREENER_DATA_DIR = DATA_DIR / "mx_screener"
