@echo off
cd /d "%~dp0web"
title Trade dashboard - http://localhost:3000
if not exist node_modules call npm install
if not exist .next\BUILD_ID call npm run build
start "" cmd /c "timeout /t 3 >nul & start http://localhost:3000"
call npm start
pause
