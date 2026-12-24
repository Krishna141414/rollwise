@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=.venv\Scripts\python.exe"
set "FAILED=Finding Python 3.12"

echo [1/7] Looking for Python 3.12
set "CHECK=import sys; sys.exit(sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32)"
set "FOUND="
python -c "%CHECK%" >nul 2>nul && set "FOUND=python"
py -3.12 -c "%CHECK%" >nul 2>nul && set "FOUND=py -3.12"
if not defined FOUND (
    echo Python 3.12, 64-bit, was not found on this computer.
    echo Install it from https://www.python.org/downloads/release/python-31210/ and run setup.bat again.
    goto failed
)

set "FAILED=Creating the .venv folder"
echo [2/7] Creating the .venv folder
if not exist "%PYTHON%" (
    %FOUND% -m venv .venv
    if errorlevel 1 goto failed
)
"%PYTHON%" -c "%CHECK%" >nul 2>nul
if errorlevel 1 (
    echo The .venv folder doesn't work on this computer. Delete it, then run setup.bat again.
    goto failed
)

set "FAILED=Installing the packages"
echo [3/7] Installing the packages. This takes a few minutes and needs the internet
"%PYTHON%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo If the message says that no version was found, this computer could not reach the internet.
    goto failed
)

set "FAILED=Creating .env"
echo [4/7] Creating .env
"%PYTHON%" config\make_env.py
if errorlevel 1 goto failed

set "FAILED=Downloading the face models"
echo [5/7] Downloading the face models, 37 MB. On a slow connection this takes several minutes
"%PYTHON%" manage.py download_models
if errorlevel 1 goto failed

set "FAILED=Preparing the database"
echo [6/7] Preparing the database
"%PYTHON%" manage.py migrate --noinput --verbosity 0
if errorlevel 1 goto failed

set "FAILED=Creating the Admin login"
echo [7/7] Admin login
"%PYTHON%" manage.py first_setup
if errorlevel 1 goto failed

echo.
echo Setup is done. Start the app with run.bat.
pause
exit /b 0

:failed
echo.
echo Setup stopped at this step: %FAILED%. The reason is shown above.
echo An existing .env or database is never overwritten. It is safe to run setup.bat again.
pause
exit /b 1
