param(
    [string]$InstallDir = "",
    [string]$DesktopDir = "",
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

$hubMarker = Join-Path $InstallDir "hub.py"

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

    # Автозапуск убираем, только если он ведёт в удаляемую копию (рядом может жить портативная)
    $runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    $runCmd = [string](Get-ItemProperty -Path $runKey -ErrorAction SilentlyContinue).CleanChromeHub
    if ($runCmd -and $runCmd.IndexOf($hubMarker, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
        Remove-ItemProperty -Path $runKey -Name "CleanChromeHub" -ErrorAction SilentlyContinue
        Write-Host "Автозапуск Хаба убран." -ForegroundColor Gray
    }

    # Щит: возвращаем доступ к геолокации и автозапуск Chrome, которые Хаб отключал с резервной копией
    $shieldPath = Join-Path $baseDataDir "shield_backup.json"
    if (Test-Path $shieldPath) {
        try {
            $bk = Get-Content -Path $shieldPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $locKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location\NonPackaged"
            if ((Get-ItemProperty -Path $locKey -ErrorAction SilentlyContinue).Value -eq "Deny") {
                $orig = if ($bk.orig_nonpkg_location) { [string]$bk.orig_nonpkg_location } else { "Allow" }
                Set-ItemProperty -Path $locKey -Name "Value" -Value $orig -ErrorAction Stop
            }
            if ($bk.removed_run_entries) {
                foreach ($e in $bk.removed_run_entries.PSObject.Properties) {
                    Set-ItemProperty -Path $runKey -Name $e.Name -Value ([string]$e.Value) -ErrorAction Stop
                }
            }
            Remove-Item $shieldPath -Force -ErrorAction SilentlyContinue
            Write-Host "Настройки геолокации и автозапуска Chrome возвращены." -ForegroundColor Gray
        } catch {
            Write-Host "Не удалось вернуть настройки щита. Копия осталась здесь: $shieldPath" -ForegroundColor Yellow
        }
    }
}

# Ярлыки профилей: только те, что запускают удаляемую копию
if (-not $DesktopDir -and -not $SkipSystemHooks) { $DesktopDir = [Environment]::GetFolderPath("Desktop") }
if ($DesktopDir -and (Test-Path $DesktopDir)) {
    try {
        $shell = New-Object -ComObject WScript.Shell
        Get-ChildItem -Path $DesktopDir -Filter "*.lnk" -File | ForEach-Object {
            # Читаем через копию с ASCII-именем: WScript.Shell не открывает кириллицу на английской Windows
            $probe = Join-Path ([IO.Path]::GetTempPath()) ("cc_lnk_" + [Guid]::NewGuid().ToString("N") + ".lnk")
            Copy-Item -LiteralPath $_.FullName -Destination $probe -Force
            $lnkArgs = $shell.CreateShortcut($probe).Arguments
            Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
            if ($lnkArgs -like "*--profile*" -and $lnkArgs.IndexOf($hubMarker, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue
            }
        }
    } catch {
        Write-Host "Ярлыки профилей на Рабочем столе удалите вручную." -ForegroundColor Yellow
    }
}

$cfgPath = Join-Path $baseDataDir "config.json"
if ((Test-Path $cfgPath) -and (-not $KeepConfig)) {
    $delCfg = $false
    if (-not $Silent) {
        $cAns = Read-Host "Удалить также ваши настройки, родной часовой пояс и цветовые метки профилей? [Y = Да / Enter = Сохранить]"
        if ($cAns -match '^[yYдД]') { $delCfg = $true }
    }
    if ($delCfg) {
        foreach ($n in "config.json", "config.json.bak", "config.json.corrupt", "events.log") {
            Remove-Item (Join-Path $baseDataDir $n) -Force -ErrorAction SilentlyContinue
        }
    }
}

# Сейфы и Корзина — это профили со входами в аккаунты: молча не удаляем и молча не оставляем
$leftovers = @()
foreach ($d in @(@{ Name = "vaults"; Title = "Сейфы" }, @{ Name = "trash"; Title = "Корзина профилей" })) {
    $dir = Join-Path $baseDataDir $d.Name
    if (-not (Test-Path $dir)) { continue }
    $count = @(Get-ChildItem -Path $dir -Directory -Force -ErrorAction SilentlyContinue).Count
    if ($count -eq 0) { continue }
    $remove = $false
    if (-not $Silent) {
        Write-Host ""
        Write-Host "$($d.Title): $count шт. Внутри входы в аккаунты, куки и пароли." -ForegroundColor Yellow
        $remove = (Read-Host "Удалить их БЕЗВОЗВРАТНО? [Y = Да / Enter = Оставить]") -match '^[yYдД]'
    }
    if ($remove) { & cmd.exe /c rmdir /s /q "$dir" 2>$null }  # rmdir не заходит в junction
    if (Test-Path $dir) { $leftovers += "$($d.Title) ($count шт.): $dir" }
}

if (Test-Path $InstallDir) {
    # Отложенное удаление, если скрипт запущен изнутри самой папки установки
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c ping -n 2 127.0.0.1 >nul & rmdir /s /q `"$InstallDir`"" -WindowStyle Hidden
}

Write-Host ""
Write-Host "«Чистый хром» успешно удалён." -ForegroundColor Green
if ($leftovers.Count -gt 0) {
    Write-Host "На диске остались профили с вашими входами:" -ForegroundColor Yellow
    foreach ($l in $leftovers) { Write-Host "  $l" -ForegroundColor Yellow }
}
if (-not $Silent) {
    Read-Host "Нажмите Enter для закрытия"
}