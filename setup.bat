@echo off
setlocal
cd /d "%~dp0"

echo Installing / updating local dependencies into .\vendor ...
python -m pip install --upgrade --target vendor imageio-ffmpeg tkinterdnd2 pillow
if errorlevel 1 (
    echo.
    echo Installation failed. Check your internet connection and Python installation.
    pause
    exit /b 1
)

echo.
echo Checking ffmpeg...
python "converter.py" --check
echo.
pause
