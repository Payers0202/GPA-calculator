@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 gpa_calculator.py
) else (
    python gpa_calculator.py
)
if errorlevel 1 pause
