# AGENTS.md — инструкция для AI-агентов проекта «Чистый хром»

Файл читают **Claude Code** (через `CLAUDE.md`), **Google Antigravity**, **DeepSeek** и любые другие агенты, работающие с этим проектом. Держите файл короче 12 000 символов.

---

## 1. Назначение проекта

**«Чистый хром» v.1.0.6** (окно приложения — `Чистый хром v.1.0.6 — Universal AI Hub`) — универсальная локальная Windows-утилита на Python + Tkinter в теме **True Dark OLED** для безопасной работы с профилями Google Chrome под **любым VPN и IP**, глубокой проверки чистоты IP, реального региона Google (Terms, One, валюта тарифов, YouTube GL, Search CAPTCHA) и доступности/TTFB популярных нейросетей, защиты через **IP Kill-Switch** и учёта Google-аккаунтов.

Основные задачи утилиты:
1. **Автоподстройка профилей Chrome под любой VPN** — автоматически определяет страну, языки (`en-US` + язык страны VPN), `countryid_at_install` (`(ord(c1) << 8) | ord(c2)`), отключает WebRTC UDP и `send_x_geo_header`, патчит `Local State` и `Preferences`, опционально разблокирует встроенный Gemini в Chrome (`Glic`). Никогда не патчит Chrome под заблокированную страну (`RU`, `BY`, `CN`, `KP`, `IR`, `SY`, `CU`).
2. **Универсальное управление часовым поясом Windows** — при первом запуске без активных watcher'ов автоматически сохраняет родной пояс ОС в `%LOCALAPPDATA%\CleanChromeHub\config.json`, переключает на Windows Timezone от VPN при старте Chrome и возвращает родной пояс после закрытия.
3. **IP Kill-Switch** — встроенный в watcher контроль внешнего IP (каждые 2 сек через `1.1.1.1/cdn-cgi/trace`, `cloudflare.com/cdn-cgi/trace`, `icanhazip.com`, `api.ipify.org`; 0.5 сек при переподключении). При смене IP мгновенно закрывает все процессы Chrome (`taskkill /F /IM chrome.exe /T`), возвращает родной часовой пояс и пишет `%TEMP%\clean_chrome_kill_event.json`.
4. **Учёт Google-аккаунтов и цветовая маркировка** — кнопка `+ Добавить аккаунт` (создаёт следующий свободный `Profile N` с настройками региона VPN и открывает вход в Google), 7 OLED-цветов и текстовые заметки (`profile_meta` в `config.json`), правый клик по строке и полоса фильтра по цветам.
5. **Изолированная чистая сессия (Инкогнито)** — отдельный `user-data-dir` (`AI_Isolated_Session`) с автоочисткой и Kill-Switch.
6. **Проверка IP и 6 популярных нейронок** — параллельная проверка чистоты IP и доступности **Google AI**, **ChatGPT**, **Claude**, **Grok**, **Perplexity**, **Mistral** адаптивно под текущий VPN.
7. **Сброс гео-следов (1 профиль или ВСЕ)** — **Мягкий** (без разлогина) и **Полный** (с разлогином), с обязательным окном подтверждения и галочкой.
8. **Установщик для любого ПК** — универсальный PowerShell-установщик без прав администратора (`Установить.bat` / `CleanChrome_v1.0.0_Setup.exe` / `CleanChrome_v1.0.0_Setup.zip`) с автопроверкой/доустановкой Python 3.10+, ярлыками, иконкой и регистрацией в «Приложениях и возможностях» Windows.

---

## 2. Структура проекта

```text
Чистый хром/
├── hub.py                  # Основной код хаба (APP_VERSION='1.0.0'), True Dark OLED UI и встроенный watcher
├── VERSION                 # Версия релиза (синхронизирована с hub.APP_VERSION)
├── icon.ico                # Кастомная OLED-иконка (16/32/48/256px)
├── Запустить_Хаб.bat       # Портативный лаунчер (CRLF!)
├── Установить.bat          # Точка входа установщика (CRLF!)
├── Удалить.bat             # Точка входа деинсталлятора (CRLF!)
├── Собрать_Релиз.bat       # Сборка ZIP + EXE в dist\ (CRLF!)
├── build_release.py        # Скрипт сборки релиза (проверка тестов + CRLF + ZIP + iexpress EXE)
├── installer/
│   ├── install.ps1         # Универсальный установщик (UTF-8 BOM для PS 5.1)
│   └── uninstall.ps1       # Деинсталлятор (UTF-8 BOM для PS 5.1)
├── dist/                   # Собранные дистрибутивы CleanChrome_vX.Y.Z_Setup.{zip,exe}
├── tests/
│   └── test_hub.py         # Автотесты (unittest) во временных папках
├── AGENTS.md               # Этот файл
├── CLAUDE.md               # Указатель для Claude Code на AGENTS.md
└── README.md               # Инструкция для пользователя
```

---

## 3. Архитектура `hub.py`

- `USER_DATA_DIR`: `%LOCALAPPDATA%\Google\Chrome\User Data`
- `ISO_DIR`: `%LOCALAPPDATA%\Google\Chrome\AI_Isolated_Session`
- `CONFIG_PATH`: `%LOCALAPPDATA%\CleanChromeHub\config.json` — хранит `home_tz`, `kill_switch`, `region_mode`, `glic_enabled`, `profile_meta`.
- `WATCH_PY`: `%TEMP%\clean_chrome_watch.py` — получает параметры через временный JSON-файл задания.
- Lock-файлы watcher'а: `%TEMP%\clean_chrome_tz_all.pid` и `%TEMP%\clean_chrome_tz_pid.pid` (+ обратная совместимость с `interaxia_tz_*.pid`).
- `THEME` + `apply_oled_titlebar(win)` — True Dark OLED (`#000000` фон, `#09090b` карточки, `#1e1e24` рамки, тёмный заголовок Windows через `dwmapi`, иконка `icon.ico`).
- `next_free_profile_dir` / `create_new_profile_dir` — безопасное создание нового профиля Chrome без перезаписи существующих.
- `country_code_to_chrome_id` / `resolve_windows_tz` / `build_region_config` / `harden_user_data` — динамический патчинг под любой регион.

---

## 4. Обязательные правила для агентов

1. **Никаких внешних Python-зависимостей.** Только стандартная библиотека Python 3.10+ и системные утилиты Windows (`curl.exe`, `tzutil`, `taskkill`, `powershell`, `iexpress.exe`).
2. **Окончания строк в `.bat` файлах — строго CRLF (`\r\n`, UTF-8 без BOM).** `.ps1` файлы с кириллицей — **UTF-8 с BOM** (для Windows PowerShell 5.1).
3. **Не трогать реальные профили Chrome и реальный реестр/Рабочий стол в тестах.** Тестировать только во временных каталогах (`tempfile.mkdtemp()`, `-SkipSystemHooks`).
4. **Не закрывать рабочий Chrome пользователя без его явной команды.** При перезапуске окна хаба завершать только процесс `hub.py`, не трогая `chrome.exe` и watcher.
5. **Неприкосновенные данные пользователя в профилях Chrome.** Никогда не удалять `Bookmarks`, `AccountBookmarks`, `Login Data`, `Login Data For Account`, `Web Data`, `History`, `Extensions`, `Sessions`.
6. **Обязательное подтверждение опасных действий** (модальное окно с галочкой).
7. **Приватность и универсальность.** Никаких путей с именем пользователя Windows, email, IP, кук, токенов или паролей в файлах проекта и релизах.
8. **Синхронность версии.** При смене версии обновлять одновременно `hub.py` (`APP_VERSION`) и файл `VERSION`, затем пересобирать релиз через `python build_release.py`.

---

## 5. Проверка изменений перед сдачей

1. `python -m py_compile hub.py` и `python tests\test_hub.py`.
2. Если менялись сетевые проверки — прогнать `check_ip_and_ai_services()` и `quick_check_ip()`.
3. Если менялись `.bat`/установщик/версия — прогнать `python build_release.py` и проверить установку во временную папку с `-SkipSystemHooks`.
4. Перезапустить окно хаба (не трогая открытый Chrome) и отчитаться пользователю.
