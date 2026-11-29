@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Чистый хром — Удаление

set "PS_SCRIPT=%~dp0installer\uninstall.ps1"
if not exist "%PS_SCRIPT%" set "PS_SCRIPT=%~dp0uninstall.ps1"
if not exist "%PS_SCRIPT%" (
    echo [ОШИБКА] Не найден скрипт удаления uninstall.ps1!
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%"
exit /b 0
