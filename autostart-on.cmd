@echo off
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\binance-testnet-bot.cmd"
> "%LINK%" echo @start "Binance TESTNET bot" /min "%~dp0engine\autostart.cmd"
if exist "%LINK%" (echo ON: the bot will start each time you sign in to Windows.) else (echo Could not turn it on.)
echo To turn it off, open autostart-off.cmd
pause
