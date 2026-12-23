# AGENTS.md — инструкция для AI-агентов проекта «Чистый хром»

Файл читают **Claude Code** (`CLAUDE.md`), **Cursor** (`.cursorrules`), **Google Antigravity**, **Codex**, **DeepSeek** и любые другие ИИ-агенты. Держите файл короче 12 000 символов.

---

## 1. Назначение и философия (Open-Source, MIT)

**«Чистый хром» v.1.9.1** — открытая локальная Windows-утилита на Python + Tkinter (**0 внешних пакетов**) в минималистичной теме **Obsidian True OLED** для безопасной работы с профилями Google Chrome под **любым VPN или per-profile прокси**.

Проект намеренно разделён на небольшие автономные модули в `core/`, чтобы любой пользователь мог легко форкнуть репозиторий и доработать его под себя с помощью своего ИИ-агента (подробные рецепты — в `CONTRIBUTING.md`).

---

## 2. Карта модулей (что где лежит)

```text
Чистый хром/
├── hub.py                  # HubApp: состояние, профили, прокси, трей/IPC + реэкспорт из core/ (V15-1: окно — в миксинах ниже)
├── core/
│   ├── __init__.py
│   ├── constants.py        # APP_VERSION='1.9.1', SEASONAL_THEME_END_DATE (2027-03-01), пути, COUNTRY_PROFILES, IANA_TO_WINDOWS_TZ, THEME, GITHUB_REPO
│   ├── chrome_engine.py    # Поиск Chrome, 3x WebRTC/DoH/TTS харденинг, патчинг, профили, normalize_proxy_url, build_proxy_launch_args (L3: --host-resolver-rules MAP * ~NOTFOUND с EXCLUDE хоста прокси — без него Chrome теряет сеть), parse_windows_proxy_settings (L1), proxy_dns_leak_warning, launch_conflict, resolve_launch_region, collect_tz_status_snapshot, WATCHER_SOURCE
│   ├── ip_checker.py       # Параллельная проверка IP, check_proxy_geo, консенсус гео-баз (analyze_geo_consensus), эвристика провайдера, WARP, утечка IPv6 (analyze_ipv6_exposure), mask_ip_address, summarize_proxy_probe (кнопка «Проверить» прокси), Google Terms/One/валюты/YT/Search CAPTCHA и 6 AI (TTFB)
│   ├── updater.py          # Защищённый автообновлятор GitHub Releases (подпись Ed25519 SHA256SUMS, SHA-256, защита от отката, Zip-Slip/Bomb, backup_prev)
│   ├── event_log.py        # Кольцевой JSONL журнал событий + anonymize_text + анонимный отчёт для чата/Issues
│   ├── ui_oled.py          # Obsidian True OLED дизайн-система: токены, HiDPI, OledButton (Tab/Enter/Space), OledDotPill, ProfileListView, ShieldRing (кольцо 5 слоёв защиты), LatencySparkline (пульс сети)
│   ├── ui_seasonal.py      # Новогодняя тема: SnowOverlay (снег поверх окна, сугробы, смахивание мышью, ≤24 FPS), гаснет сама с SEASONAL_THEME_END_DATE
│   ├── win_system.py       # Windows GeoID, timezone_recovery.json, нативный Win32TrayIcon (Shell_NotifyIconW, notify() — уведомления NIF_INFO; ярлыки профилей create_profile_desktop_shortcut — пути только через env PowerShell, ключ профиля по белому списку is_valid_profile_key, CLI --profile <ключ> и IPC 'profile'; в меню быстрый запуск до 5 закреплённых профилей: profile_meta[...]['pinned'])
│   ├── win_net.py          # Win32 TUN/VPN адаптеры, поиск VPN-клиентов, сокетный VPNGatewayServer (IP_UNICAST_IF, только публичные адреса is_public_unicast_ip, пул DoHSession (2 на сервер) / resolve_via_doh / close_doh_sessions, постоянный gateway_port, read_windows_system_proxy — только чтение HKCU: без TUN системный прокси закрепляется в --proxy-server)
│   ├── win_proc.py         # Нативный Win32 поиск chrome.exe (< 10 мс без PowerShell), SingleInstanceGuard + IPC
│   ├── kill_switch.py      # Логика Kill-Switch: узлы IP из разных сетей (только IPv4), подтверждение смены IP, состояние «ослеп» (.ks рядом с lock). Файл встраивается в WATCHER_SOURCE целиком — только stdlib, без импортов core/
│   ├── ai_guard.py         # Win32 CreateToolhelp32Snapshot сторож настольных AI-программ
│   ├── account_wizard.py   # REG-1: evaluate_registration_readiness (block/warn/ready перед регистрацией Google-аккаунта; данные прокси заменяют системные), build_signup_url, имена аккаунтов; без Tk и сети. Проверка через прокси — ip_checker.check_registration_proxy
│   ├── auth_proxy.py       # V15-2: LocalAuthProxyForwarder на 127.0.0.1 (http/https: Proxy-Authorization, socks5: RFC 1929 + ATYP=3), пароль только в DPAPI (proxy_auth_dpapi), не в командной строке Chrome/curl и не в экспорте (strip_proxy_secrets)
│   ├── hub_env.py          # V15-1: общее пространство имён окна (stdlib, tkinter, все core/*); hub.py и миксины делают `from core.hub_env import *`
│   ├── ui_hub_main.py      # V15-1: HubMainUIMixin — _build_ui, меню «Опции ▾»/очистки, статус IP, отчёт, слои защиты
│   ├── ui_dialogs.py       # V15-1: HubDialogsMixin — все модальные окна (метки/прокси, аудит, Guard, Корзина, бэкапы, журнал, справка)
│   ├── hub_launch.py       # V15-1: HubLaunchMixin — запуск профилей/Сейфов/изолированной сессии, watcher, очистка
│   ├── guide_content.py    # V15-1: build_guide_sections() — текст встроенного руководства
│   ├── browsers.py         # V15-8: Chrome / Edge / Brave — exe, User Data, имя процесса, lock_all_path, profile_meta_key ('edge:Profile 1'); Ungoogled Chromium не поддержан (тот же chrome.exe)
│   ├── privacy_shield.py   # Read-only аудит утечек (IPv6, DNS egress, профиль, ОС) + обратимый HKCU user-щит (без UAC)
│   ├── vault_trash.py      # Изолированные Сейфы (--user-data-dir) и обратимая 30-дневная Корзина
│   └── backup_manager.py   # 1-клик экспорт/импорт настроек (.json) и .zip бэкап/восстановление профилей с DPAPI-шифрованием (dpapi_protect/dpapi_unprotect)
├── VERSION                 # Версия релиза (синхронизирована с core.constants.APP_VERSION)
├── LICENSE                 # MIT License
├── CONTRIBUTING.md         # Рецепты кастомизации для пользователей и ИИ-агентов
├── docs/ROADMAP_V1_5.md    # ТЗ v1.5 (V15-1..9, L1..L7, RU-1..5) и таблица статусов пунктов после ревью
├── .cursorrules / CLAUDE.md
├── .github/workflows/      # ci.yml — тесты и сборка на каждом PR; release.yml — релиз по тегу vX.Y.Z
├── build_release.py        # Автоматически пакует hub.py + все core/*.py в ZIP и iexpress EXE
├── installer/install.ps1   # Универсальный установщик (UTF-8 BOM, автоподхватывает все core/*.py)
├── installer/uninstall.ps1 # Деинсталлятор (UTF-8 BOM)
└── tests/test_hub.py       # Автотесты (unittest) во временных папках
```

---

## 3. Хранилища и пути пользователя

- `USER_DATA_DIR`: `%LOCALAPPDATA%\Google\Chrome\User Data`
- `ISO_DIR`: `%LOCALAPPDATA%\Google\Chrome\AI_Isolated_Session`
- `CONFIG_DIR`: `%LOCALAPPDATA%\CleanChromeHub\` (`config.json` включая `gateway_port` 1024–65535, `seasonal_theme`, `mask_ip_ui` и `browser_flavor`, `timezone_recovery.json`, `shield_backup.json`, `events.log`, `vaults\`, `trash\`, `backup_prev\`)
- `WATCH_PY`: `%TEMP%\clean_chrome_watch.py` + lock-файлы `clean_chrome_tz_all.pid` (основной Chrome) и **уникальный на каждый Сейф/изолированную сессию** `clean_chrome_tz_pid_<token>_<id>.pid` (`make_pid_lock_path`); старый общий `clean_chrome_tz_pid.pid` только читается для совместимости. В lock пишутся `proxy` и `region` — Хаб проверяет оба через `launch_conflict` (fail-closed) и не открывает профиль в уже запущенном Chrome с чужим прокси или регионом. Kill-Switch в watcher проверяет IP через тот же `proxy`.

---

## 4. Обязательные правила для всех агентов

1. **Ноль внешних Python-зависимостей.** Только стандартная библиотека Python 3.10+, Win32 `ctypes` и встроенные утилиты Windows (`curl.exe`, `tzutil`, `taskkill`, `powershell`, `iexpress.exe`).
2. **Приватные `ctypes.WinDLL(...)` экземпляры.** Если задаёте `argtypes`/`restype` на Win32-функциях в новом модуле `core/`, создавайте `ctypes.WinDLL('kernel32')`, а не мутируйте глобальный `ctypes.windll.kernel32` (иначе сломаются другие модули).
3. **Модульность.** Новую логику кладите в соответствующий `core/*.py` (сборщик и установщик подхватывают новые `core/*.py` автоматически); `hub.py` хранит состояние HubApp и реэкспорты; новые окна — в `core/ui_dialogs.py`, главное окно — в `core/ui_hub_main.py`, новые импорты для них — в `core/hub_env.py`.
4. **Кодировки и переносы строк:** `.bat` — строго **CRLF (`\r\n`, UTF-8 без BOM)**; `.ps1` с кириллицей — **UTF-8 с BOM** (для PowerShell 5.1).
5. **Безопасность тестов:** никогда не трогать реальные профили Chrome, реестр Windows, Рабочий стол и часовой пояс ОС — только `tempfile.mkdtemp()` и `-SkipSystemHooks`.
6. **Не закрывать рабочий Chrome пользователя** при перезапуске Хаба — останавливать только `hub.py`.
7. **Неприкосновенные данные Chrome:** никогда не удалять `Bookmarks`, `AccountBookmarks`, `Login Data`, `Login Data For Account`, `Web Data`, `History`, `Extensions`, `Sessions`.
8. **Обязательное подтверждение опасных действий** (модальное окно с галочкой — сброс следов, удаление в Корзину).
9. **Приватность:** никаких имён пользователей, email, IP, кук, токенов или паролей в репозитории и тестах.
10. **Синхронность версий:** при релизе обновлять одновременно `core/constants.py` (`APP_VERSION`) и `VERSION`, затем запускать `python build_release.py`. По тегу `vX.Y.Z` (тег обязан совпадать с `VERSION`) `release.yml` собирает релиз и создаёт **черновик**. Публикует его только мейнтейнер командой `python tools\sign_release.py sign vX.Y.Z` на своём ПК: скрипт проверяет файлы и происхождение сборки, подписывает `SHA256SUMS` ключом Ed25519 и прикладывает `SHA256SUMS.sig`. Хаб ставит только обновления с верной подписью ключом из `UPDATE_SIGNING_PUBKEYS` (`core/constants.py`; там два ключа — основной и резервный, хранящийся офлайн на случай потери основного). Не публикуйте релиз в обход скрипта, не меняйте `UPDATE_SIGNING_PUBKEYS` без просьбы мейнтейнера и никогда не кладите закрытый ключ (`*.key`) в репозиторий.

---

## 5. Чек-лист перед коммитом / PR

1. `python -W default tests\test_hub.py` (0 ошибок, 0 `ResourceWarning`).
2. `python build_release.py` (собирает ZIP + EXE и прогоняет `py_compile` + CRLF-проверку).
3. `ruff check .` — линтер (правила pyflakes, настройки в `ruff.toml`). Он проверяется в CI; локально: `pip install ruff`. В само приложение ruff не входит.
4. Если менялись установщик/новые модули — проверить распаковку ZIP и `install.ps1 -SkipSystemHooks` во временную папку.
