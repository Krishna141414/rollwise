@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"
set "MISSING="
if not exist "db.sqlite3" set "MISSING=the database"
if not exist ".env" set "MISSING=the .env file"
if not exist "%PYTHON%" set "MISSING=the .venv folder"
if defined MISSING (
    echo The app is not set up on this computer: %MISSING% is missing.
    echo Run setup.bat first.
    goto failed
)

rem Windows lets two servers share a port without an error, so check first.
netstat -ano -p TCP | findstr /r /c:":8000 .*LISTENING" >nul
if not errorlevel 1 (
    echo Port 8000 is already in use. If the app is already running, open http://localhost:8000
    echo Otherwise close the other program and try again.
    goto failed
)

echo Updating the database...
"%PYTHON%" manage.py migrate --noinput
if errorlevel 1 goto failed

echo Starting the server. Keep this window open while you use the app, and close it to stop.
start "" /b powershell -NoProfile -Command "for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 http://localhost:8000/login/ | Out-Null; Start-Process http://localhost:8000; break } catch { Start-Sleep -Milliseconds 500 } }"
"%PYTHON%" manage.py runserver localhost:8000
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo The app could not start. The reason is shown above.
pause
exit /b 1
