@echo off
chcp 65001 > nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fetch_asan_gas.ps1"
echo.
pause
