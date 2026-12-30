@echo off
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\binance-testnet-bot.cmd"
if exist "%LINK%" del "%LINK%"
echo OFF: the bot will no longer start with Windows. A bot that is running now keeps running.
pause
