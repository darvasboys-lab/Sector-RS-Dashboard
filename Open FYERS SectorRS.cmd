@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\My_RS_Watchlist\.venv\Scripts\python.exe"
"%PY%" -m pip install keyring requests || (pause & exit /b 1)
"%PY%" -m unittest test_fyers_live_server || (pause & exit /b 1)
"%PY%" fyers_live_server.py
pause
