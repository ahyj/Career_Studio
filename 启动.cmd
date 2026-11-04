@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\local-run.ps1" -Action start
if errorlevel 1 (
    pause
    exit /b 1
)
