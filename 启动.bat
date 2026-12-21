@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==============================================
echo   YuYin ChaShu GongJu  (Ctrl+C to stop)
echo ==============================================
echo.

rem ------ python ------
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.10+ first.
    pause & exit /b 1
)
for /f "delims=" %%v in ('python --version 2^>^&1') do echo [OK] %%v

rem ------ deps ------
python -c "import flask,pymysql,openpyxl" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies, please wait...
    python -m pip install flask pymysql openpyxl
    if errorlevel 1 (
        echo [ERROR] pip install failed. Check network.
        pause & exit /b 1
    )
)
echo [OK] dependencies
echo.

rem ------ free port ------
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr :5000 ^| findstr LISTENING') do (
    echo Port 5000 used by PID %%p, releasing...
    taskkill /F /PID %%p >nul 2>nul
)

rem ------ launch flask ------
echo Starting service... URL: http://127.0.0.1:5000
start "Flask-Backend" /D "%~dp0" python app.py

rem ------ wait & open browser ------
set "READY="
for /L %%i in (1,1,15) do (
    if not defined READY (
        timeout /t 1 /nobreak >nul
        python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/api/metrics',timeout=2)" >nul 2>nul
        if !errorlevel! equ 0 (
            set "READY=1"
            echo [OK] ready after %%i s
            goto :open
        )
    )
)
echo [WARN] not ready yet, but trying browser anyway...
:open
start "" "http://127.0.0.1:5000"
echo.
echo Browser opened. Close "Flask-Backend" window to stop server.
echo.
pause
endlocal
