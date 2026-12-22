@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python monitor.py --uninstall
) else (
  py monitor.py --uninstall
)
pause
