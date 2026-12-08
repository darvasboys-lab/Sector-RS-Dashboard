@echo off
setlocal
set "ROOT=%~dp0"
if not exist "%ROOT%open_dashboard.py" set "ROOT=%USERPROFILE%\Desktop\SectorRS"
cd /d "%ROOT%" || (echo SectorRS folder not found. & pause & exit /b 1)
set "PY=%LOCALAPPDATA%\My_RS_Watchlist\.venv\Scripts\python.exe"
if not exist "%PY%" (echo SectorRS Python environment not found. & pause & exit /b 1)
"%PY%" open_dashboard.py %*
if errorlevel 1 pause
