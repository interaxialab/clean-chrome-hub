@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Чистый хром v.1.0.0 — Установка

set "PS_SCRIPT=%~dp0installer\install.ps1"
if not exist "%PS_SCRIPT%" set "PS_SCRIPT=%~dp0install.ps1"
if not exist "%PS_SCRIPT%" (
    echo [ОШИБКА] Не найден скрипт установщика install.ps1!
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" -SourceDir "%~dp0"
if errorlevel 1 (
    echo.
    echo Установка завершилась с ошибкой.
    pause
    exit /b 1
)
exit /b 0
