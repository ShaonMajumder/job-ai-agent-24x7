@echo off
setlocal EnableExtensions EnableDelayedExpansion

cd /d "%~dp0"

if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        set "KEY=%%A"
        set "VAL=%%B"
        if defined KEY (
            if not "!KEY:~0,1!"=="#" (
                set "!KEY!=!VAL!"
            )
        )
    )
)

set "PYTHONUNBUFFERED=1"

set "LOCAL_VENV=%~dp0.venv\Scripts\python.exe"
set "SHARED_VENV=E:\localAI\agents\gov-job-circular-agent\.venv\Scripts\python.exe"

if exist "%LOCAL_VENV%" (
    set "PYTHON_EXE=%LOCAL_VENV%"
) else if exist "%SHARED_VENV%" (
    set "PYTHON_EXE=%SHARED_VENV%"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Python executable not found. Create .venv or install Python.
        exit /b 1
    )
    set "PYTHON_EXE=python"
)

if not exist "logs" mkdir "logs"

echo Using Python: %PYTHON_EXE%
echo Starting Inbox Watcher and Job Offer Alarm Daemon...
"%PYTHON_EXE%" -u "%~dp0inbox_daemon.py" --ui %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo [WARN] inbox_daemon.py exited with code %EXIT_CODE%.
)

exit /b %EXIT_CODE%