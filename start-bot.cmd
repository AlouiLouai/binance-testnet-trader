@echo off
cd /d "%~dp0engine"
title Binance TESTNET bot (fake money)
python -m bot.bot auto
echo.
echo The bot has stopped. The reason is above and in engine\data\bot.log.
pause
