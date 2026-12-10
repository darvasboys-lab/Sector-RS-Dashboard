@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\My_RS_Watchlist\.venv\Scripts\python.exe"
"%PY%" -c "import yfinance, requests" || "%PY%" -m pip install yfinance requests
if errorlevel 1 (pause & exit /b 1)
"%PY%" -m unittest test_trinity_free_quotes || (pause & exit /b 1)
"%PY%" trinity_free_quotes.py
pause
