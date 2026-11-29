@echo off
rem Start the election map site: local server on port 8765 + open browser
cd /d "%~dp0site"
set PY=%~dp0.venv\Scripts\python.exe
if not exist "%PY%" set PY=python
netstat -ano | findstr /R /C:":8765 .*LISTENING" >nul
if errorlevel 1 start "election-site (close this window to stop)" /min "%PY%" -m http.server 8765 --bind 127.0.0.1
ping -n 3 127.0.0.1 >nul
start "" http://127.0.0.1:8765/
