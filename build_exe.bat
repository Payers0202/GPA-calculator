@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

%PY% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo Installing PyInstaller...
    %PY% -m pip install pyinstaller
    if errorlevel 1 goto :failed
)

set "VOICE_ARG="
if exist "%~dp0assets\voice\*.wav" (
    echo Bundling recorded assistant voice clips from assets\voice ...
    set VOICE_ARG=--add-data "%~dp0assets\voice;assets\voice"
)

echo Building dist\GPA_Calculator.exe ...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "GPA_Calculator" ^
    --icon "%~dp0assets\app.ico" ^
    --add-data "%~dp0assets\app.ico;assets" ^
    --add-data "%~dp0assets\course_catalog.csv;assets" ^
    %VOICE_ARG% ^
    --distpath "%~dp0dist" ^
    --workpath "%TEMP%\gpa_build" ^
    --specpath "%TEMP%\gpa_build" ^
    "%~dp0gpa_calculator.py"
if errorlevel 1 goto :failed

echo.
echo Done! The app is at dist\GPA_Calculator.exe
pause
exit /b 0

:failed
echo.
echo Build failed. Make sure Python 3.10+ is installed and pip can reach the internet the first time.
pause
exit /b 1
