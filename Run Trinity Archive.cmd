@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\My_RS_Watchlist\.venv\Scripts\python.exe"
if not exist "%PY%" exit /b 2
if not exist "trinity_data_vault\logs" mkdir "trinity_data_vault\logs"
>>"trinity_data_vault\logs\refresh.log" echo ==== %DATE% %TIME% ====
"%PY%" -u open_dashboard.py --headless >>"trinity_data_vault\logs\refresh.log" 2>&1
exit /b %ERRORLEVEL%
