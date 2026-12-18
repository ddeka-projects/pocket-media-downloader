@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Double-click to start Pocket Media Downloader. The first start sets up a private
rem Python environment in .venv; later starts reinstall packages only when needed.
title Pocket Media Downloader
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if exist "%VENV_PY%" goto packages
echo Setting up Pocket Media Downloader for the first time...
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv "%~dp0.venv"
) else (
    python -m venv "%~dp0.venv"
)
if not exist "%VENV_PY%" (
    echo.
    echo Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/windows/
    echo and tick "Add python.exe to PATH" during setup. Then start this again.
    goto fail
)

:packages
"%VENV_PY%" -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 (
    echo The Python in the .venv folder is older than 3.11.
    echo Install a newer Python, delete the .venv folder, and start this again.
    goto fail
)
fc /b "%~dp0requirements.txt" "%~dp0.venv\requirements.installed" >nul 2>&1
if errorlevel 1 (
    echo Installing the Python packages this app needs...
    "%VENV_PY%" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
    if errorlevel 1 goto fail
    copy /y "%~dp0requirements.txt" "%~dp0.venv\requirements.installed" >nul
)

:run
"%VENV_PY%" -m pocket_media_downloader
set "CODE=%ERRORLEVEL%"
rem Exit code 3 means "yt-dlp was updated, start again to load it".
if "%CODE%"=="3" goto run
if not "%CODE%"=="0" goto fail
exit /b 0

:fail
echo.
pause
exit /b 1
