@echo off
title Dovish Launcher
setlocal

set "ROOT=%~dp0"

echo ========================================
echo   Dovish Quant System - One Click Launch
echo ========================================
echo.

echo [1/2] Starting Backend ...
start "Dovish-Backend" "%ROOT%run_backend.bat"
echo     Backend window opened

echo     Waiting for backend...
timeout /t 4 /nobreak >nul

echo.
echo [2/2] Starting Frontend ...
start "Dovish-Frontend" "%ROOT%run_frontend.bat"
echo     Frontend window opened

echo.
echo ========================================
echo   All services started!
echo.
echo   Backend:  http://localhost:8000
echo   Frontend: http://localhost:3000
echo   API Docs: http://localhost:8000/docs
echo.
echo   Close a window to stop that service
echo ========================================

timeout /t 2 /nobreak >nul
start http://localhost:3000

echo.
echo Press any key to close this window...
pause >nul
endlocal
