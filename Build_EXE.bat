@echo off
REM Builds the standalone app on this PC (no Python needed to RUN it afterwards).
REM Most people should just download PressurePointScanner-Setup.exe from the GitHub Releases page instead.
setlocal
cd /d "%~dp0"

set "PY=py"
where py >nul 2>nul || set "PY=python"
%PY% --version >nul 2>nul || (
    echo Python 3 is required to BUILD the app. Install it with:  winget install -e --id Python.Python.3.12
    pause
    exit /b 1
)

echo Installing build tools and dependencies...
%PY% -m pip install --upgrade pip pyinstaller || goto :fail
%PY% -m pip install -r requirements.txt || goto :fail

echo Building PressurePointScanner.exe ...
%PY% build_app.py || goto :fail
rmdir /s /q build 2>nul
del /q PressurePointScanner.spec 2>nul

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    echo Building installer...
    "%ISCC%" installer\PressurePointScanner.iss
)

echo.
echo  Done!  The app is in:  %~dp0dist\PressurePointScanner\PressurePointScanner.exe
if exist "dist\PressurePointScanner-Setup.exe" echo  Installer:            %~dp0dist\PressurePointScanner-Setup.exe
echo  Tip: right-click PressurePointScanner.exe ^> Send to ^> Desktop (create shortcut).
echo.
pause
exit /b 0

:fail
echo.
echo  Build failed - see the messages above.
pause
exit /b 1
