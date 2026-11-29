param(
    [string]$InstallDir = "",
    [switch]$Silent,
    [switch]$KeepConfig,
    [switch]$SkipSystemHooks
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$baseDataDir = Join-Path $env:LOCALAPPDATA "CleanChromeHub"
if (-not $InstallDir) {
    $InstallDir = Join-Path $baseDataDir "app"
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor DarkRed
Write-Host "   Удаление «Чистый хром» (Universal AI Hub)" -ForegroundColor Red
Write-Host "============================================================" -ForegroundColor DarkRed
Write-Host ""

if (-not $Silent) {
    $ans = Read-Host "Удалить «Чистый хром» с этого компьютера? [Enter = Да / N = Отмена]"
    if ($ans -match '^[nNнН]') {
        Write-Host "Удаление отменено." -ForegroundColor Yellow
        exit 0
    }
}

# Останавливаем только hub.py из установленной папки (Chrome не трогаем)
try {
    $running = Get-CimInstance Win32_Process | Where-Object {
        ($_.Name -match '^pythonw?\.exe$') -and ($_.CommandLine -match 'hub\.py') -and ($_.CommandLine -like "*CleanChromeHub*")
    }
    foreach ($proc in $running) {
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Milliseconds 300
} catch {}

if (-not $SkipSystemHooks) {
    $desktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Чистый хром.lnk"
    if (Test-Path $desktopLnk) { Remove-Item $desktopLnk -Force -ErrorAction SilentlyContinue }

    $startMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "Чистый хром"
    if (Test-Path $startMenuDir) { Remove-Item $startMenuDir -Recurse -Force -ErrorAction SilentlyContinue }

    $regKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CleanChromeHub"
    if (Test-Path $regKey) { Remove-Item $regKey -Recurse -Force -ErrorAction SilentlyContinue }
}

$cfgPath = Join-Path $baseDataDir "config.json"
if ((Test-Path $cfgPath) -and (-not $KeepConfig)) {
    $delCfg = $false
    if (-not $Silent) {
        $cAns = Read-Host "Удалить также ваши настройки, родной часовой пояс и цветовые метки профилей? [Y = Да / Enter = Сохранить]"
        if ($cAns -match '^[yYдД]') { $delCfg = $true }
    }
    if ($delCfg) {
        Remove-Item $cfgPath -Force -ErrorAction SilentlyContinue
    }
}

if (Test-Path $InstallDir) {
    # Отложенное удаление, если скрипт запущен изнутри самой папки установки
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c ping -n 2 127.0.0.1 >nul & rmdir /s /q `"$InstallDir`"" -WindowStyle Hidden
}

Write-Host ""
Write-Host "«Чистый хром» успешно удалён." -ForegroundColor Green
if (-not $Silent) {
    Read-Host "Нажмите Enter для закрытия"
}