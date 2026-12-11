@echo off
setlocal
cd /d "%~dp0"

set VERSION=1.1.0
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe

echo Building DropConvert %VERSION% ...
python -m PyInstaller --noconfirm DropConvert.spec
if errorlevel 1 (
    echo.
    echo Build failed.
    pause
    exit /b 1
)

if not exist release mkdir release

echo Packing portable build ...
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\DropConvert\*' -DestinationPath 'release\DropConvert-%VERSION%-portable.zip'"
if errorlevel 1 (
    echo.
    echo Portable archive failed.
    pause
    exit /b 1
)

if exist "%ISCC%" (
    echo Building installer ...
    "%ISCC%" installer.iss
    if errorlevel 1 (
        echo.
        echo Installer build failed.
        pause
        exit /b 1
    )
) else (
    echo.
    echo Inno Setup 6 not found - installer skipped.
    echo Install it from https://jrsoftware.org/isinfo.php and run build.bat again.
)

echo.
echo Done. Files in release\:
dir /b release
pause
