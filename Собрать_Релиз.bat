@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Сборка релиза — Чистый хром

set "PYTHON_EXE="
for /f "delims=" %%I in ('where python 2^>nul') do (
    echo %%I | findstr /i "WindowsApps" >nul
    if errorlevel 1 (
        if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
    )
)
if not defined PYTHON_EXE (
    for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
    )
)
if not defined PYTHON_EXE (
    echo [ОШИБКА] Python 3 не найден!
    pause
    exit /b 1
)

"%PYTHON_EXE%" "%~dp0build_release.py"
echo.
pause
exit /b %errorlevel%
