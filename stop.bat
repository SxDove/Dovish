@echo off
title Dovish Stopper
setlocal

echo ========================================
echo   Stopping Dovish Services...
echo ========================================

echo.
echo Closing Backend...
taskkill /f /fi "WINDOWTITLE eq Dovish-Backend" >nul 2>&1
if %errorlevel% equ 0 (echo   [OK] Backend stopped) else (echo   [-] Backend not running)

echo.
echo Closing Frontend...
taskkill /f /fi "WINDOWTITLE eq Dovish-Frontend" >nul 2>&1
if %errorlevel% equ 0 (echo   [OK] Frontend stopped) else (echo   [-] Frontend not running)

echo.
echo Cleaning up...
taskkill /f /im uvicorn.exe >nul 2>&1
taskkill /f /im node.exe /fi "WINDOWTITLE eq Dovish*" >nul 2>&1

echo.
echo ========================================
echo   All services stopped
echo ========================================
echo.
pause
endlocal
