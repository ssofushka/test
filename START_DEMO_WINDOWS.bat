@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py start_demo.py
) else (
  python start_demo.py
)
echo.
echo Для выхода нажмите любую клавишу.
pause >nul
