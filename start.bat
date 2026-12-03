@echo off
setlocal
cd /d "%~dp0"

if exist "vendor\imageio_ffmpeg" if exist "vendor\PIL" goto run

echo Installing local dependencies (ffmpeg, Pillow). This needs internet once...
python -m pip install --quiet --target vendor imageio-ffmpeg tkinterdnd2 pillow
if errorlevel 1 (
    echo.
    echo Could not install dependencies. Check your internet connection
    echo or run setup.bat manually.
    pause
    exit /b 1
)

:run
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "converter.py"
) else (
    start "" python "converter.py"
)
