"""Canonical filesystem locations used by the backend.

Modules should derive data paths from here instead of counting ``..`` levels
from their own file. Keeping this in ``core`` makes moving a module safe.
"""
from __future__ import annotations

from pathlib import Path

# .../backend/app/core/paths.py -> backend
BACKEND_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
