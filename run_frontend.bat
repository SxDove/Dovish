@echo off
title Dovish Frontend
cd /d "%~dp0frontend"

:: Clear NODE_ENV to avoid Next.js production-mode conflicts
set "NODE_ENV="
npx next dev -p 3000
pause
