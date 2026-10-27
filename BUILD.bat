@echo off
title NDT Inspector Build
echo ============================================================
echo   NDT Inspector Build (Cython protection + installer)
echo ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found.
    pause
    exit /b 1
)

REM Use venv so only app dependencies get bundled (not tensorflow etc.)
if not exist ".venv" (
    echo [1/4] Creating clean virtual environment...
    python -m venv .venv
) else (
    echo [1/4] Virtual environment exists.
)

call .venv\Scripts\activate.bat

echo [2/4] Installing dependencies...
python -m pip install --require-hashes -r requirements.lock --quiet
if errorlevel 1 (
    echo ERROR: Dependency install failed.
    call deactivate
    pause
    exit /b 1
)

echo [3/4] Compiling + Packaging + Self-test + Installer...
echo.
python build_app.py --name "NDT Inspector"
set BUILD_RC=%errorlevel%

call deactivate

echo.
if "%BUILD_RC%"=="0" if exist "dist\NDT Inspector\NDT Inspector.exe" (
    echo   BUILD SUCCESSFUL
    echo   Give users the installer: dist\NDT-Inspector-*-Setup.exe
) else (
    echo   BUILD FAILED
)
pause