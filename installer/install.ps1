param(
    [string]$SourceDir = "",
    [string]$InstallDir = "",
    [switch]$NoLaunch,
    [switch]$Silent,
    [switch]$SkipSystemHooks
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if (-not $SourceDir) {
    $here = Split-Path -Parent $MyInvocation.MyCommand.Path
    if (Test-Path (Join-Path $here "hub.py")) {
        $SourceDir = $here
    } else {
        $SourceDir = Split-Path -Parent $here
    }
}
$SourceDir = $SourceDir.TrimEnd('\', '"')

if (-not $InstallDir) {
    $InstallDir = Join-Path $env:LOCALAPPDATA "CleanChromeHub\app"
}

$versionFile = Join-Path $SourceDir "VERSION"
$appVersion = "1.0.0"
if (Test-Path $versionFile) {
    $v = (Get-Content -Raw -Encoding UTF8 $versionFile).Trim()
    if ($v) { $appVersion = $v }
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host "   Чистый хром v.$appVersion — Установщик (Universal AI Hub)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host ""

function Find-RealPython {
    $candidates = New-Object System.Collections.Generic.List[string]
    try {
        $whereOut = & where.exe python 2>$null
        foreach ($line in $whereOut) {
            $p = $line.Trim()
            if ($p -and ($p -notmatch "WindowsApps") -and (Test-Path $p)) {
                $candidates.Add($p)
            }
        }
    } catch {}

    try {
        $pyExe = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($pyExe -and ($pyExe.Trim() -notmatch "WindowsApps") -and (Test-Path $pyExe.Trim())) {
            $candidates.Add($pyExe.Trim())
        }
    } catch {}

    $globs = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"),
        (Join-Path $env:ProgramFiles "Python3*\python.exe"),
        "C:\Python3*\python.exe"
    )
    foreach ($g in $globs) {
        Get-Item $g -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object {
            $candidates.Add($_.FullName)
        }
    }

    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $verStr = & $exe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($verStr -match '^(\d+)\.(\d+)$') {
                $maj = [int]$Matches[1]
                $min = [int]$Matches[2]
                if ($maj -gt 3 -or ($maj -eq 3 -and $min -ge 10)) {
                    return $exe
                }
            }
        } catch {}
    }
    return $null
}

Write-Host "[1/4] Поиск Python 3.10+..." -ForegroundColor Yellow
$pythonExe = Find-RealPython

if (-not $pythonExe) {
    Write-Host "Python 3.10+ не найден на этом ПК." -ForegroundColor Red
    $doInstallPy = $true
    if (-not $Silent) {
        $ans = Read-Host "Установить Python 3.12 автоматически? [Enter = Да / N = Отмена]"
        if ($ans -match '^[nNнН]') { $doInstallPy = $false }
    }
    if (-not $doInstallPy) {
        Write-Host "Установка отменена. Установите Python 3.10+ с https://www.python.org/downloads/ и повторите." -ForegroundColor Red
        exit 1
    }

    $winget = $null
    try { $winget = (Get-Command winget -ErrorAction SilentlyContinue).Source } catch {}
    if ($winget) {
        Write-Host "Устанавливаю Python 3.12 через winget (это займёт 1-2 минуты)..." -ForegroundColor Cyan
        & $winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    } else {
        Write-Host "Скачиваю официальный установщик Python 3.12 с python.org..." -ForegroundColor Cyan
        $pySetup = Join-Path $env:TEMP "python-3.12-amd64.exe"
        & curl.exe -L -s -o $pySetup "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
        if (-not (Test-Path $pySetup)) {
            Write-Host "[ОШИБКА] Не удалось скачать Python. Проверьте интернет." -ForegroundColor Red
            exit 1
        }
        Write-Host "Выполняю тихую установку Python 3.12..." -ForegroundColor Cyan
        Start-Process -FilePath $pySetup -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_tcltk=1" -Wait
        Remove-Item $pySetup -Force -ErrorAction SilentlyContinue
    }

    $pythonExe = Find-RealPython
    if (-not $pythonExe) {
        Write-Host "[ОШИБКА] Python установлен, но не найден в PATH. Перезапустите установщик." -ForegroundColor Red
        exit 1
    }
}

$pythonDir = Split-Path -Parent $pythonExe
$pythonwExe = Join-Path $pythonDir "pythonw.exe"
if (-not (Test-Path $pythonwExe)) { $pythonwExe = $pythonExe }
Write-Host "  Найден: $pythonExe" -ForegroundColor Green

Write-Host "[2/4] Копирование файлов в $InstallDir..." -ForegroundColor Yellow

# Останавливаем только уже запущенный hub.py из папки установки (Chrome не трогаем)
try {
    $running = Get-CimInstance Win32_Process | Where-Object {
        ($_.Name -match '^pythonw?\.exe$') -and ($_.CommandLine -match 'hub\.py') -and ($_.CommandLine -like "*CleanChromeHub*")
    }
    foreach ($proc in $running) {
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Milliseconds 300
} catch {}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "core") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "installer") | Out-Null

$requiredFiles = @("hub.py", "VERSION")
foreach ($rf in $requiredFiles) {
    $src = Join-Path $SourceDir $rf
    if (-not (Test-Path $src)) {
        Write-Host "[ОШИБКА] Не найден обязательный файл: $src" -ForegroundColor Red
        exit 1
    }
}

$copyMap = @(
    @{ Src = "hub.py"; Alt = ""; Dst = "hub.py" },
    @{ Src = "core\__init__.py"; Alt = "core___init__.py"; Dst = "core\__init__.py" },
    @{ Src = "core\win_system.py"; Alt = "core_win_system.py"; Dst = "core\win_system.py" },
    @{ Src = "core\win_net.py"; Alt = "core_win_net.py"; Dst = "core\win_net.py" },
    @{ Src = "core\win_proc.py"; Alt = "core_win_proc.py"; Dst = "core\win_proc.py" },
    @{ Src = "core\ai_guard.py"; Alt = "core_ai_guard.py"; Dst = "core\ai_guard.py" },
    @{ Src = "core\vault_trash.py"; Alt = "core_vault_trash.py"; Dst = "core\vault_trash.py" },
    @{ Src = "core\privacy_shield.py"; Alt = "core_privacy_shield.py"; Dst = "core\privacy_shield.py" },
    @{ Src = "core\backup_manager.py"; Alt = "core_backup_manager.py"; Dst = "core\backup_manager.py" },
    @{ Src = "core\ui_oled.py"; Alt = "core_ui_oled.py"; Dst = "core\ui_oled.py" },
    @{ Src = "icon.ico"; Alt = ""; Dst = "icon.ico" },
    @{ Src = "README.md"; Alt = ""; Dst = "README.md" },
    @{ Src = "VERSION"; Alt = ""; Dst = "VERSION" },
    @{ Src = "Запустить_Хаб.bat"; Alt = "run_hub.bat"; Dst = "Запустить_Хаб.bat" },
    @{ Src = "Удалить.bat"; Alt = "uninstall_hub.bat"; Dst = "Удалить.bat" }
)
foreach ($item in $copyMap) {
    $sp = Join-Path $SourceDir $item.Src
    if ((-not (Test-Path $sp)) -and $item.Alt) {
        $sp = Join-Path $SourceDir $item.Alt
    }
    if (Test-Path $sp) {
        Copy-Item -Path $sp -Destination (Join-Path $InstallDir $item.Dst) -Force
    }
}

$uninstSrc = Join-Path $SourceDir "installer\uninstall.ps1"
if (-not (Test-Path $uninstSrc)) { $uninstSrc = Join-Path $SourceDir "uninstall.ps1" }
if (Test-Path $uninstSrc) {
    Copy-Item -Path $uninstSrc -Destination (Join-Path $InstallDir "installer\uninstall.ps1") -Force
}

# Если bat-обёртки не скопировались (например, в плоском self-extract пакете), создадим универсальный Удалить.bat
$uninstBatPath = Join-Path $InstallDir "Удалить.bat"
if (-not (Test-Path $uninstBatPath)) {
    $ubContent = "@echo off`r`nchcp 65001 >nul`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0installer\uninstall.ps1`"`r`n"
    [System.IO.File]::WriteAllText($uninstBatPath, $ubContent, (New-Object System.Text.UTF8Encoding($false)))
}

$hubInstalled = Join-Path $InstallDir "hub.py"
$iconInstalled = Join-Path $InstallDir "icon.ico"

if (-not $SkipSystemHooks) {
    Write-Host "[3/4] Создание ярлыков (Рабочий стол и меню Пуск)..." -ForegroundColor Yellow
    $wsh = New-Object -ComObject WScript.Shell
    $desktopDir = [Environment]::GetFolderPath("Desktop")
    $startMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "Чистый хром"
    New-Item -ItemType Directory -Force -Path $startMenuDir | Out-Null

    $lnkPaths = @(
        (Join-Path $desktopDir "Чистый хром.lnk"),
        (Join-Path $startMenuDir "Чистый хром.lnk")
    )
    foreach ($lp in $lnkPaths) {
        $sc = $wsh.CreateShortcut($lp)
        $sc.TargetPath = $pythonwExe
        $sc.Arguments = "`"$hubInstalled`""
        $sc.WorkingDirectory = $InstallDir
        $sc.Description = "Чистый хром v.$appVersion — Universal AI Hub"
        if (Test-Path $iconInstalled) { $sc.IconLocation = "$iconInstalled,0" }
        $sc.Save()
    }

    $unLnk = $wsh.CreateShortcut((Join-Path $startMenuDir "Удалить Чистый хром.lnk"))
    $unLnk.TargetPath = "cmd.exe"
    $unLnk.Arguments = "/c `"`"$uninstBatPath`"`""
    $unLnk.WorkingDirectory = $InstallDir
    $unLnk.Description = "Удалить Чистый хром v.$appVersion"
    if (Test-Path $iconInstalled) { $unLnk.IconLocation = "$iconInstalled,0" }
    $unLnk.Save()

    Write-Host "[4/4] Регистрация в «Приложениях и возможностях» Windows..." -ForegroundColor Yellow
    $regKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CleanChromeHub"
    New-Item -Path $regKey -Force | Out-Null
    $sizeKb = [int][Math]::Ceiling(((Get-ChildItem -Path $InstallDir -Recurse -File | Measure-Object -Property Length -Sum).Sum) / 1KB)
    Set-ItemProperty -Path $regKey -Name "DisplayName" -Value "Чистый хром (Universal AI Hub)"
    Set-ItemProperty -Path $regKey -Name "DisplayVersion" -Value $appVersion
    Set-ItemProperty -Path $regKey -Name "Publisher" -Value "CleanChromeHub"
    Set-ItemProperty -Path $regKey -Name "InstallLocation" -Value $InstallDir
    Set-ItemProperty -Path $regKey -Name "UninstallString" -Value "cmd.exe /c `"`"$uninstBatPath`"`""
    if (Test-Path $iconInstalled) {
        Set-ItemProperty -Path $regKey -Name "DisplayIcon" -Value $iconInstalled
    }
    Set-ItemProperty -Path $regKey -Name "EstimatedSize" -Type DWord -Value $sizeKb
    Set-ItemProperty -Path $regKey -Name "NoModify" -Type DWord -Value 1
    Set-ItemProperty -Path $regKey -Name "NoRepair" -Type DWord -Value 1
} else {
    Write-Host "[3/4] Пропуск ярлыков (-SkipSystemHooks)" -ForegroundColor DarkGray
    Write-Host "[4/4] Пропуск реестра (-SkipSystemHooks)" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "Установка «Чистый хром v.$appVersion» успешно завершена!" -ForegroundColor Green
Write-Host "Папка программы: $InstallDir" -ForegroundColor Gray
Write-Host "Ярлык создан на Рабочем столе и в меню Пуск." -ForegroundColor Gray
Write-Host ""

if (-not $NoLaunch) {
    $runNow = $true
    if (-not $Silent) {
        $ans = Read-Host "Запустить «Чистый хром v.$appVersion» сейчас? [Enter = Да / N = Нет]"
        if ($ans -match '^[nNнН]') { $runNow = $false }
    }
    if ($runNow) {
        Start-Process -FilePath $pythonwExe -ArgumentList "`"$hubInstalled`"" -WorkingDirectory $InstallDir
    }
}