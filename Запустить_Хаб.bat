@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Чистый хром — Universal AI Hub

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
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PYTHON_EXE=%%D\python.exe"
    )
)

if not defined PYTHON_EXE (
    echo [ОШИБКА] Python 3 не найден! Установите Python 3.10+ с python.org.
    pause
    exit /b 1
)

set "PYTHONW_EXE="
for %%I in ("%PYTHON_EXE%") do (
    if exist "%%~dpIpythonw.exe" set "PYTHONW_EXE=%%~dpIpythonw.exe"
)

set "HUB_PY=%~dp0hub.py"
if not exist "%HUB_PY%" (
    echo [ОШИБКА] Не найден файл %HUB_PY%
    pause
    exit /b 1
)

if defined PYTHONW_EXE (
    start "" "%PYTHONW_EXE%" "%HUB_PY%"
) else (
    start "" "%PYTHON_EXE%" "%HUB_PY%"
)
exit /b 0
