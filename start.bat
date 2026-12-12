@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "DEBUG=false"
set "API_URL=http://127.0.0.1:8000"
set "WEB_URL=http://127.0.0.1:3000"
set "START_API="
set "START_WEB="

if not exist "%PROJECT_DIR%backend\venv\Scripts\python.exe" (
    echo Backend Python environment is missing. Follow the setup in README.md.
    exit /b 1
)
if not exist "%PROJECT_DIR%backend\.env" (
    echo backend\.env is missing. Copy backend\.env.example and configure it as described in README.md.
    exit /b 1
)
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo npm is unavailable. Install Node.js and reopen your terminal.
    exit /b 1
)
if not exist "%PROJECT_DIR%node_modules\.bin\next.cmd" (
    echo Frontend dependencies are missing. Run npm ci in the project folder.
    exit /b 1
)
where curl.exe >nul 2>&1
if errorlevel 1 (
    echo curl.exe is required to check the local servers. Install curl and reopen your terminal.
    exit /b 1
)

call :checkPort "%API_URL%/" 8000 "RAG Study Assistant API" "API"
if errorlevel 2 exit /b 1
if errorlevel 1 set "START_API=1"

call :checkPort "%WEB_URL%/login" 3000 "<title>AI Study Assistant</title>" "Web app"
if errorlevel 2 exit /b 1
if errorlevel 1 set "START_WEB=1"

if defined START_API (
    echo Starting FastAPI...
    start "Adaptive AI Tutor API" /D "%PROJECT_DIR%backend" "%ComSpec%" /d /k "venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
    call :waitReady "%API_URL%/" "RAG Study Assistant API" "Adaptive AI Tutor API"
    if errorlevel 1 exit /b 1
)
if defined START_WEB (
    echo Starting Next.js...
    start "Adaptive AI Tutor Web" /D "%PROJECT_DIR%." "%ComSpec%" /d /k "npm.cmd run dev -- --hostname 127.0.0.1 --port 3000"
    call :waitReady "%WEB_URL%/login" "<title>AI Study Assistant</title>" "Adaptive AI Tutor Web"
    if errorlevel 1 exit /b 1
)

echo Ready: http://localhost:3000
echo API health: %API_URL%/api/health
exit /b 0

:checkPort
call :responds "%~1" "%~3"
if not errorlevel 1 (
    echo %~4 already running on port %~2.
    exit /b 0
)
netstat -ano -p tcp | findstr /R /C:":%~2 .*LISTENING" >nul
if not errorlevel 1 (
    echo Port %~2 is in use, but the tutor %~4 did not respond. Check the existing server window or free the port, then rerun start.bat.
    exit /b 2
)
exit /b 1

:waitReady
for /L %%I in (1,1,20) do (
    call :responds "%~1" "%~2"
    if not errorlevel 1 exit /b 0
    ping -n 2 127.0.0.1 >nul
)
echo %~3 did not become ready. Check its console for the startup error.
exit /b 1

:responds
curl.exe --noproxy "*" --fail --silent --max-time 2 "%~1" 2>nul | findstr /L /C:"%~2" >nul
exit /b %errorlevel%
