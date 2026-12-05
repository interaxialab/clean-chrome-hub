# AGENTS.md — инструкция для AI-агентов проекта «Чистый хром»

Файл читают **Claude Code** (через `CLAUDE.md`), **Google Antigravity**, **DeepSeek** и любые другие агенты, работающие с этим проектом. Держите файл короче 12 000 символов.

---

## 1. Назначение проекта

**«Чистый хром» v.1.3.0** (окно приложения — `Чистый хром v.1.3.0`) — универсальная локальная Windows-утилита на Python + Tkinter (без внешних пакетов) в минималистичной теме **Obsidian True OLED** (`core/ui_oled.py`, HiDPI) для безопасной работы с профилями Google Chrome под **любым VPN и IP**.

Ключевые возможности:
1. **Автоподстройка профилей Chrome под любой VPN** — определяет страну, языки (`en-US` + язык страны VPN), `countryid_at_install`, отключает WebRTC UDP и `send_x_geo_header`, патчит `Local State` и `Preferences`, опционально разблокирует встроенный Gemini в Chrome (`Glic`). Никогда не патчит Chrome под заблокированную страну (`RU`, `BY`, `CN`, `KP`, `IR`, `SY`, `CU`).
2. **Сокетный VPN Guard (0 мс)** (`core/win_net.py`) — локальный HTTPS CONNECT-шлюз (`127.0.0.1:0` + `IP_UNICAST_IF`) привязанный к активному TUN/VPN-адаптеру (`GetAdaptersAddresses` + `GetBestInterfaceEx`); мгновенно разрывает соединения при падении туннеля. Если VPN работает без TUN (прокси/роутер), автоматически остаётся в режиме ожидания. Также детектирует установленные VPN-клиенты.
3. **Win32 AI Guard** (`core/ai_guard.py`) — легковесный сторож настольных AI-программ (`CreateToolhelp32Snapshot`, < 0.2 мс, без PowerShell): блокирует запуск отмеченных программ без VPN, никогда не убивает уже открытые окна и жёстко защищает системные/VPN-процессы.
4. **Часовой пояс + Windows GeoID + Crash-Recovery** (`core/win_system.py`) — запоминает родной пояс и `GetUserGeoID`, синхронизирует их под VPN (без смены языка ОС), сохраняет `timezone_recovery.json` и восстанавливает всё после сбоя/отключения питания; уважает ручную смену пояса пользователем.
5. **IP Kill-Switch** — встроенный в watcher контроль внешнего IP (каждые 2 сек / 0.5 сек при переподключении) + 10-сек `Relaunch`-щит для автообновления Chrome (`new_chrome.exe`).
6. **Изолированные Сейфы и Корзина (30 дней)** (`core/vault_trash.py`) — отдельные `--user-data-dir` Сейфы в `%LOCALAPPDATA%\CleanChromeHub\vaults\` и обратимая Корзина в `%LOCALAPPDATA%\CleanChromeHub\trash\` (квота 10 GiB, защита от symlink/junction).
7. **Матрица слоёв, Системный трей и Внешние ссылки** — кликабельная панель статусов в OLED UI, нативный Win32-трей (`Shell_NotifyIconW`) и запуск URL в выбранном профиле (кнопка `Ссылка`, ПКМ или `--open-url <url>`).
8. **Глубокая проверка IP / Google / AI и защищённый автообновлятор** — параллельная проверка `ipinfo`, `Google Terms`, `Google One`, валюты тарифов, `YouTube GL`, капчи Google Search и TTFB для 6 нейронок; автообновление из GitHub Releases с проверкой SHA-256, защитой от Zip-Slip/Zip-Bomb, компиляцией всех `.py` и автооткатом через `backup_prev`.

---

## 2. Структура проекта

```text
Чистый хром/
├── hub.py                  # Главный модуль (APP_VERSION='1.3.0'), Obsidian OLED UI и встроенный watcher
├── core/
│   ├── __init__.py
│   ├── ui_oled.py          # Obsidian True OLED дизайн-система: токены, HiDPI, OledButton, OledDotPill, ProfileListView
│   ├── win_system.py       # GeoID, timezone_recovery.json, нативный Win32TrayIcon
│   ├── win_net.py          # Win32 TUN/VPN адаптеры, поиск VPN-клиентов, VPNGatewayServer (IP_UNICAST_IF)
│   ├── win_proc.py         # Нативный Win32 поиск chrome.exe (< 3 мс без PowerShell), SingleInstanceGuard + IPC
│   ├── ai_guard.py         # Win32 CreateToolhelp32Snapshot сторож настольных AI-программ
│   ├── privacy_shield.py   # Read-only аудит утечек (IPv6, DNS egress, профиль, ОС) + обратимый HKCU user-щит (без UAC)
│   ├── backup_manager.py   # 1-клик экспорт/импорт настроек (.json) и компактный .zip бэкап/восстановление профилей
│   └── vault_trash.py      # Изолированные Сейфы и обратимая 30-дневная Корзина
├── VERSION                 # Версия релиза (синхронизирована с hub.APP_VERSION)
├── icon.ico                # Кастомная OLED-иконка (16/32/48/256px)
├── Запустить_Хаб.bat       # Портативный лаунчер (CRLF!)
├── Установить.bat          # Точка входа установщика (CRLF!)
├── Удалить.bat             # Точка входа деинсталлятора (CRLF!)
├── Собрать_Релиз.bat       # Сборка ZIP + EXE в dist\ (CRLF!)
├── build_release.py        # Сборка релиза (тесты + py_compile + CRLF + ZIP + iexpress EXE)
├── installer/
│   ├── install.ps1         # Универсальный установщик (UTF-8 BOM, ставит hub.py и core\*.py)
│   └── uninstall.ps1       # Деинсталлятор (UTF-8 BOM)
├── dist/                   # Собранные дистрибутивы CleanChrome_vX.Y.Z_Setup.{zip,exe}
├── tests/
│   └── test_hub.py         # Автотесты (unittest) во временных папках
├── AGENTS.md / CLAUDE.md / README.md
```

---

## 3. Хранилища и пути

- `USER_DATA_DIR`: `%LOCALAPPDATA%\Google\Chrome\User Data`
- `ISO_DIR`: `%LOCALAPPDATA%\Google\Chrome\AI_Isolated_Session`
- `CONFIG_DIR`: `%LOCALAPPDATA%\CleanChromeHub\` (`config.json`, `timezone_recovery.json`, `vaults\`, `trash\`, `backup_prev\`)
- `WATCH_PY`: `%TEMP%\clean_chrome_watch.py` + lock-файлы `clean_chrome_tz_all.pid` / `clean_chrome_tz_pid.pid`

---

## 4. Обязательные правила для агентов

1. **Никаких внешних Python-зависимостей.** Только стандартная библиотека Python 3.10+, Win32 `ctypes` и системные утилиты Windows (`curl.exe`, `tzutil`, `taskkill`, `powershell`, `iexpress.exe`).
2. **Окончания строк в `.bat` файлах — строго CRLF (`\r\n`, UTF-8 без BOM).** `.ps1` файлы с кириллицей — **UTF-8 с BOM** (для Windows PowerShell 5.1).
3. **Не трогать реальные профили Chrome и реальный реестр/Рабочий стол/ОС-пояс в тестах.** Тестировать только во временных каталогах (`tempfile.mkdtemp()`, `-SkipSystemHooks`).
4. **Не закрывать рабочий Chrome пользователя без его явной команды.** При перезапуске окна хаба завершать только процесс `hub.py`, не трогая `chrome.exe` и watcher.
5. **Неприкосновенные данные пользователя в профилях Chrome.** Никогда не удалять `Bookmarks`, `AccountBookmarks`, `Login Data`, `Login Data For Account`, `Web Data`, `History`, `Extensions`, `Sessions`.
6. **Обязательное подтверждение опасных действий** (модальное окно с галочкой — включая сброс следов и удаление профиля в Корзину).
7. **Приватность и универсальность.** Никаких путей с именем пользователя Windows, email, IP, кук, токенов или паролей в файлах проекта и релизах.
8. **Синхронность версии.** При смене версии обновлять одновременно `hub.py` (`APP_VERSION`) и файл `VERSION`, затем пересобирать релиз через `python build_release.py`.

---

## 5. Проверка изменений перед сдачей

1. `python -m py_compile hub.py core\*.py` и `python tests\test_hub.py`.
2. Если менялись сетевые проверки — прогнать `check_ip_and_ai_services()` и `quick_check_ip()`.
3. Если менялись `.bat`/установщик/версия — прогнать `python build_release.py` и проверить установку во временную папку с `-SkipSystemHooks`.
4. Перезапустить окно хаба (не трогая открытый Chrome) и отчитаться пользователю.
