#!/bin/bash
# Zeabur start script for Dovish backend (FastAPI)
# Zeabur provides the PORT environment variable
cd "$(dirname "$0")"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
