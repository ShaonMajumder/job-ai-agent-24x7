@echo off
setlocal

set "PROJECT_DIR=E:\localAI\agents\gov-job-circular-agent"
set "LLM_DIR=E:\localAI\llm"
set "LLAMAFILE=llamafile-0.10.5.exe"
set "MODEL_FILE=Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
set "HOST=127.0.0.1"
set "PORT=8080"

if not exist "%LLM_DIR%\%LLAMAFILE%" (
    echo [ERROR] Missing %LLM_DIR%\%LLAMAFILE%
    pause
    exit /b 1
)

if not exist "%LLM_DIR%\%MODEL_FILE%" (
    echo [ERROR] Missing %LLM_DIR%\%MODEL_FILE%
    pause
    exit /b 1
)

cd /d "%LLM_DIR%" || exit /b 1
echo Starting %MODEL_FILE% on http://%HOST%:%PORT% ...
start "Qwen3-4B-Instruct" /min .\%LLAMAFILE% -m %MODEL_FILE% --server --host %HOST% --port %PORT% -t 4 -c 4096

cd /d "%PROJECT_DIR%"
echo Switched back to project directory: %PROJECT_DIR%
pause
endlocal