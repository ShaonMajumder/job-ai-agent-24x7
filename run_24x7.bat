@echo off
setlocal

set "PROJECT_DIR=E:\localAI\agents\gov-job-circular-agent"

echo [1/4] Switching to project directory: %PROJECT_DIR%
cd /d "%PROJECT_DIR%" || (
    echo [ERROR] Failed to switch to %PROJECT_DIR%
    pause
    exit /b 1
)

echo [2/4] Starting llamafile server via start_llamafile.bat...
start "LlamafileServer" /min cmd /c "call .\start_llamafile.bat"

echo [3/4] Starting local web dashboard via dashboard.bat...
start "CircularDashboard" /min cmd /c "call .\dashboard.bat"

timeout /t 8 /nobreak >nul

echo [4/4] Continuing daemon via continue_daemon.bat...
call .\continue_daemon.bat
endlocal
