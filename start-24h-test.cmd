@echo off
cd /d "%~dp0engine"
title 24-hour bot test, TESTNET (fake money)
python -m bot.bot test24 --hours 24
echo.
echo Finished or stopped. The report is in engine\data. If it stopped early, open this file again to resume.
pause
