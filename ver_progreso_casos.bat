@echo off
chcp 65001 >nul
cd /d "%~dp0"
python progreso_casos.py
echo.
pause
