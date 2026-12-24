@echo off
title Dovish
cd /d "%~dp0"

echo ========================================
echo   Dovish Quant System
echo ========================================
echo.
echo [1/2] Starting Backend (uvicorn) ...
start "Dovish-Backend" cmd /c "cd /d "%~dp0backend" && ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
echo     Backend started on port 8000
timeout /t 4 /nobreak >nul

echo.
echo [2/2] Starting Frontend (Next.js) ...
start "Dovish-Frontend" cmd /c "cd /d "%~dp0frontend" && set "NODE_ENV=" && npx next dev -p 3000"
echo     Frontend started on port 3000

echo.
echo ========================================
echo   All services started!
echo.
echo   Local:     http://localhost:3000
echo   Backend:   http://localhost:8000
echo.
echo   If cpolar tunnel is on, API auto-routes to
echo   the public backend URL (configured in
echo   frontend\src\lib\get-api-url.ts)
echo ========================================
timeout /t 2 /nobreak >nul
start http://localhost:3000
pause >nul
