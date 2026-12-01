@echo off
setlocal

set "PROJECT_DIR=E:\localAI\agents\gov-job-circular-agent"
cd /d "%PROJECT_DIR%" || (
    echo [ERROR] Failed to switch to %PROJECT_DIR%
    pause
    exit /b 1
)

echo Stopping any running job_circular_daemon.py python processes...
taskkill /F /FI "WINDOWTITLE eq *job_circular_daemon.py*" >nul 2>&1
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name = 'python.exe' OR Name = 'pythonw.exe'\" | Where-Object { $_.CommandLine -like '*gov-job-circular-agent*job_circular_daemon.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Removing old circulars.db files, digests, and agent.log...
if exist "data\circulars.db" del /F /Q "data\circulars.db"
if exist "data\circulars.db-wal" del /F /Q "data\circulars.db-wal"
if exist "data\circulars.db-shm" del /F /Q "data\circulars.db-shm"
if exist "data\circulars.db-journal" del /F /Q "data\circulars.db-journal"
if exist "data\digests\*.md" del /F /Q "data\digests\*.md"
if exist "logs\agent.log" del /F /Q "logs\agent.log"

if not exist "data\digests" mkdir "data\digests"
if not exist "logs" mkdir "logs"

echo Checking local llamafile endpoint at http://127.0.0.1:8080/v1/models ...
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/v1/models' -TimeoutSec 5; Write-Host '[OK] llamafile server is reachable.' } catch { Write-Host '[WARN] llamafile server not reachable on 127.0.0.1:8080. Start start_llamafile.bat first if needed.' }"

set "PYTHON_EXE=%PROJECT_DIR%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

echo Starting fresh daemon run...
"%PYTHON_EXE%" job_circular_daemon.py

endlocal