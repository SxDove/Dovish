@echo off
setlocal
title Dovish
cd /d "%~dp0"

echo ========================================
echo   Dovish Quant System
echo ========================================
echo.
echo [0/3] Ensuring cloud PostgreSQL tunnel ...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\ensure_cloud_db_tunnel.ps1"
if errorlevel 1 echo     [WARN] Cloud database tunnel failed to start.
echo.
echo [1/3] Starting Backend (uvicorn) ...
start "Dovish-Backend" cmd /c "cd /d "%~dp0backend" && ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
echo     Backend starting on port 8000
call :wait_url "http://127.0.0.1:8000/health" 40
if errorlevel 1 echo     [WARN] Backend is taking longer than expected.

echo.
echo [2/3] Starting Frontend (Next.js) ...
start "Dovish-Frontend" cmd /c "cd /d "%~dp0frontend" && set "NODE_ENV=" && npx next dev -p 3000"
echo     Frontend starting on port 3000
call :wait_url "http://127.0.0.1:3000/monitor" 80
if errorlevel 1 echo     [WARN] Frontend is taking longer than expected.

echo.
echo [3/3] Opening Dovish Monitor and main page ...
echo.
echo ========================================
echo   All services started!
echo.
echo   Monitor:   http://localhost:3000/monitor
echo   Local:     http://localhost:3000
echo   Backend:   http://localhost:8000
echo.
echo   If cpolar tunnel is on, API auto-routes to
echo   the public backend URL (configured in
echo   frontend\src\lib\get-api-url.ts)
echo ========================================
start "" "http://localhost:3000/monitor"
timeout /t 1 /nobreak >nul
start "" "http://localhost:3000"
pause >nul
endlocal
exit /b 0

:wait_url
powershell -NoProfile -Command "$u='%~1'; $limit=%~2; for($i=0; $i -lt $limit; $i++){ try { $r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -lt 500){ exit 0 } } catch {}; Start-Sleep -Milliseconds 500 }; exit 1"
exit /b %errorlevel%
