@echo off
cd /d "%~dp0"
title Binance TESTNET bot (fake money)
rem Wi-Fi often connects a little after sign-in: wait up to about 5 minutes for it.
set TRIES=0
:net
curl -s -f -o nul -m 5 https://testnet.binance.vision/api/v3/ping && goto go
set /a TRIES+=1
if %TRIES% geq 30 goto go
echo Waiting for the internet...
ping -n 6 127.0.0.1 >nul
goto net
:go
python -m bot.bot auto
echo.
echo The bot has stopped. The reason is above and in engine\data\bot.log.
echo To start it again, open start-24h-test.cmd
pause