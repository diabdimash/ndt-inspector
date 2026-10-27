@echo off
title NDT Inspector Test Build
echo ============================================================
echo   NDT Inspector TEST BUILD (no protection, verify only)
echo ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Creating clean virtual environment...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
python -m pip install --require-hashes -r requirements.lock --quiet
if errorlevel 1 (
    echo ERROR: Dependency install failed.
    call deactivate
    pause
    exit /b 1
)

echo.
python build_app.py --skip-compile --no-installer --name "NDT Inspector"
set BUILD_RC=%errorlevel%

call deactivate

echo.
if "%BUILD_RC%"=="0" if exist "dist\NDT Inspector\NDT Inspector.exe" (
    echo   TEST BUILD OK - launching...
    start "" "dist\NDT Inspector\NDT Inspector.exe"
) else (
    echo   BUILD FAILED
)
pause