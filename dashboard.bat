@echo off
setlocal

set "PROJECT_DIR=E:\localAI\agents\gov-job-circular-agent"
cd /d "%PROJECT_DIR%" || (
    echo [ERROR] Failed to switch to %PROJECT_DIR%
    pause
    exit /b 1
)

if not exist "dashboard.py" (
    echo [ERROR] dashboard.py not found in %PROJECT_DIR%
    pause
    exit /b 1
)

set "PYTHON_EXE=%PROJECT_DIR%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

echo Starting live dashboard from %PROJECT_DIR% ...
echo Open http://127.0.0.1:8050 in your browser (press Ctrl+C to stop).
"%PYTHON_EXE%" dashboard.py

endlocal