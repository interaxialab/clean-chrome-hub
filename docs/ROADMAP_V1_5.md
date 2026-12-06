# План и ТЗ для Claude Code: «Чистый хром» v1.5 (Roadmap & Engineering Spec)

Этот документ содержит полное техническое задание на следующую итерацию развития проекта **«Чистый хром»** (6 фаз: архитектура, прокси с авторизацией, ежедневный UX, масштабирование, анти-слив харденинг `L1`–`L7` и изолированный «РФ-контур мимо VPN» `RU-1`–`RU-4`). Задачи спроектированы с учётом всех архитектурных и защитных инвариантов из `AGENTS.md`.

---

## Статус пунктов после ревью (декабрь 2026, релиз v1.5.0 и следующая версия)

| Пункт | Статус | Где / почему |
|---|---|---|
| V15-1 Разделение `hub.py` | Сделано | PR #17: миксины `core/ui_hub_main.py`, `core/ui_dialogs.py`, `core/hub_launch.py`, текст справки `core/guide_content.py`, общее пространство имён `core/hub_env.py`; `hub.py` ~3 900 → ~1 180 строк, поведение не менялось. |
| V15-2 Прокси с логином/паролем | Сделано | PR #16 (`core/auth_proxy.py`): локальный форвардер на 127.0.0.1 для http/https/socks5, пароль только в DPAPI, не попадает в командную строку, журнал и экспорт. Без запущенного Хаба Chrome с таким прокси остаётся без сети (fail-closed). |
| V15-3 Кнопка «Проверить» прокси | Сделано | PR #9 (`summarize_proxy_probe`). |
| V15-4 Уведомления и быстрый запуск из трея | Сделано | PR #9 (`Win32TrayIcon.notify`, до 5 закреплённых профилей в меню трея). |
| V15-5 Ярлыки профилей и `--profile` | Сделано | PR #11, #12 (пути только через env PowerShell, белый список ключей). |
| V15-6 Клон профиля в Сейф | **Отклонено** | С Chrome 127+ cookies защищены App-Bound Encryption, а ключ `os_crypt` привязан к своему User Data: у копии в другом `--user-data-dir` входы и пароли не сохранятся, поэтому «в 1 клик» не получится. Вместо этого: новый Сейф и повторный вход. |
| V15-7 Закрепление ★ | Сделано частично | PR #9: закрепление, сортировка, ★, трей. Индикатор «Открыт сейчас ●» отложен: общий lock обычных профилей не говорит, какой профиль открыт. |
| V15-8 Brave / Edge / Ungoogled | Сделано частично | PR #15 (`core/browsers.py`): Edge и Brave, Chrome по умолчанию. Ungoogled Chromium не поддержан: тот же `chrome.exe`, его нельзя надёжно отличить от Chrome. |
| V15-9 Релиз по тегу | Сделано | PR #8 (`.github/workflows/release.yml`). |
| L1 Закрепление системного прокси | Сделано | PR #10 (только чтение HKCU). Сторож `RegNotifyChangeKeyValue` (п. 3) отложен. |
| L2 Утечка IPv6 | Сделано | PR #8 (`analyze_ipv6_exposure`). |
| L3 `--host-resolver-rules` | Сделано с исправлением | PR #10. Строка из ТЗ без `EXCLUDE <хост прокси>` **полностью отключает сеть Chrome** (правило `MAP *` действует и на IP-литералы; проверено в headless Chrome), поэтому хост прокси всегда исключается. Для SOCKS4 и IPv6-литералов правила не добавляются. |
| L4 Мгновенный Kill-Switch | Отклонено частично | Убивать или замораживать NetworkService Chrome бессмысленно: браузер сразу его перезапускает, а заморозка подвешивает вкладки. Пробуждение по `NotifyAddrChange` — возможно позже. |
| L5 Шлюз только на публичные адреса | Сделано | PR #8 (`is_public_unicast_ip`). |
| L6 Бренд-код RLZ | Отложено | Низкий приоритет: правка HKCU ради бренд-кода требует отдельной оценки пользы. |
| L7 Privacy Sandbox / Shared Dictionary | Сделано | PR #8. |
| RU-1…RU-5 РФ-контур | Отложено до решения владельца | Намеренный выход мимо VPN через физический адаптер — новый класс риска утечки для AI-профилей. Нужны отдельный дизайн и ручная проверка на реальной сети. Приём RU-2 с `TZ` в окружении не проверен: в Windows ICU Chrome берёт пояс из системного API. |

---

## 0. Подготовка перед стартом (обязательно)

1. Прочитай `AGENTS.md`, `CONTRIBUTING.md`, `hub.py`, модули `core/*.py` и `tests/test_hub.py`.
2. **Сначала проверь и слей открытые PR #5 и PR #6** (если они ещё открыты), чтобы не получить конфликты слияния в `hub.py` и `core/ip_checker.py`:
   - PR #5 (`feat/visuals-new-year`) — графика статуса и сезонная тема (`core/ui_seasonal.py`, `core/ui_oled.py`, `hub.py`).
   - PR #6 (`feat/ip-diagnostics`) — эвристика провайдера при HTTP 429, консенсус гео-баз, флаг WARP и маскировка IP в UI (`core/ip_checker.py`, `hub.py`).
3. Работай от свежего `main` в тематических ветках (по одной фазе на PR или по одному коммиту на задачу `V15-1` … `V15-9`), после каждой задачи прогоняя полный набор тестов.

---

## Жёсткие ограничения (нарушать нельзя)

- **Ноль внешних Python-зависимостей:** только стандартная библиотека Python 3.10+, `ctypes` и штатные утилиты Windows (`curl.exe`, `tzutil`, `taskkill`, `powershell`, `iexpress.exe`). Не использовать `zoneinfo` без `tzdata`.
- **Приватные `ctypes.WinDLL(..., use_last_error=True)`:** никогда не мутировать глобальный `ctypes.windll.*` (`test_win32_modules_do_not_mutate_global_windll`).
- **Потокобезопасность Tkinter:** любые виджеты и `tk.*Var` читать и менять строго в GUI-потоке; в фоновые потоки передавать простые значения, результат возвращать через `root.after(0, ...)`.
- **Главное окно без новых кнопок:** придерживаться минимализма **Obsidian True OLED** (`core/ui_oled.py`). Новые переключатели — в меню `Опции ▾`, действия над профилем — в ПКМ-меню карточки профиля. В модальных окнах использовать только `OledButton` (единственный `tk.Button` в проекте — палитра цветовых меток).
- **Fail-closed и безопасность секретов:** при сбое прокси/шлюза никогда не откатываться на прямой выход с реальным IP и системным DNS; пароли прокси никогда не хранить в открытом виде на диске, в `events.log`, в экспорте `.json` и не передавать в открытых аргументах командной строки `chrome.exe`.
- **Изоляция автотестов:** в `tests/test_hub.py` работать только внутри `tempfile.mkdtemp()`, сеть и Win32 — через `unittest.mock`; не трогать реальный браузер, реестр, Рабочий стол, часовой пояс и GeoID ОС. Никаких реальных IP/email/токенов (для тестов использовать только зарезервированные RFC 5737: `192.0.2.x`, `198.51.100.x`, `203.0.113.x`, `2001:db8::/32`).
- **Форматы файлов:** `.bat` — строго CRLF без BOM; `.ps1` — UTF-8 с BOM. `AGENTS.md` держать короче 12 000 символов.

---

## Фаза 1. Архитектурная разгрузка

### V15-1. Разделить `hub.py` (~3 700 строк) на модули диалогов и справки
**Проблема.** Вся бизнес-логика уже вынесена в `core/`, но сам `hub.py` содержит 12 модальных окон и большой массив текста руководства, что раздувает контекст для ИИ-агентов и создаёт конфликты при параллельных PR.

**Что сделать:**
1. Вынести секции текста руководства (`show_guide`) в `core/guide_content.py` (константа/функция `build_guide_sections(telegram_url)`).
2. Вынести модальные диалоги из `HubApp` в `core/ui_dialogs.py` (в виде функций `open_<name>_dialog(app, ...)` или чистого миксина `HubDialogsMixin`), сохранив:
   - привязку `<Escape>` и безопасные привязки `<Return>` (проверяются в `test_p2_review_thread_safety_and_enter_bindings`);
   - правило `OledButton` — расширить `test_modal_dialogs_use_oled_buttons`, чтобы он проверял и `hub.py`, и `core/ui_dialogs.py` (суммарно ровно 1 `tk.Button(` на палитре цветов).
3. Сохранить в `hub.py` все существующие реэкспорты из `core/*` и методы-обёртки на `HubApp`, чтобы ни один внешний вызов и ни один существующий тест не сломались.
4. Убедиться, что `build_release.py` и `installer/install.ps1` автоматически подхватывают новые файлы в `core/`.

**Тесты:**
- `test_v15_1_hub_modular_dialogs_and_guide`: импорт `core.guide_content` и `core.ui_dialogs`, проверка непустых секций руководства, проверка `hub.py` < 1 800 строк, проверка лимита `tk.Button(` по обоим файлам.

---

## Фаза 2. Прокси с авторизацией и проверка прокси

### V15-2. Поддержка прокси с логином и паролем (`user:pass@host:port`) через локальный DPAPI-форвардер
**Проблема.** Почти все коммерческие резидентские/мобильные прокси выдаются с авторизацией (`http://user:pass@ip:port` или `socks5://user:pass@ip:port`), но Chrome игнорирует логин/пароль в `--proxy-server`.

**Что сделать:**
1. В `core/chrome_engine.py`:
   - Добавить `parse_proxy_spec(raw) -> {'scheme', 'host', 'port', 'username', 'password', 'base_url'}` (строгая валидация: запрет пробелов, `;`, `,`, управляющих символов; поддержка `http://`, `https://`, `socks5://`, `socks5h://`, `socks4://`; для `socks4://` с паролем — понятный `ValueError`, т.к. SOCKS4 не поддерживает RFC 1929).
   - `normalize_proxy_url` оставить строгой для безавторизационных URL либо научить возвращать канонический вид без поломки существующего `test_proxy_normalization_is_strict` (лучше добавить отдельную `parse_proxy_spec`, чтобы регрессионный тест остался нетронутым).
2. Хранение секретов в `core/backup_manager.py` / `core/chrome_engine.py`:
   - Логин/пароль прокси хранить в `profile_meta[pdir]` зашифрованными через `dpapi_protect` в base64-поле `proxy_auth_dpapi` (а в `proxy_url` хранить чистый `scheme://host:port` + флаг `proxy_has_auth: true`).
   - В `export_settings_json` (`PORTABLE_CONFIG_KEYS` / `profile_meta`) **не экспортировать** `proxy_auth_dpapi` в открытый переносной `.json` (либо оставлять только `proxy_url` с предупреждением, что пароль привязан к учётной записи Windows).
   - В `event_log.py` (`anonymize_text`) добавить редактирование `scheme://user:pass@host:port` → `scheme://***:***@host:port` на случай попадания в текст ошибки.
3. В `core/win_net.py` добавить `LocalAuthProxyForwarder`:
   - Слушает `127.0.0.1:<port>` с `SO_EXCLUSIVEADDRUSE` (постоянный/предпочтительный порт по аналогии с `VPNGatewayServer`).
   - Принимает локальные соединения от Chrome/curl без пароля (`http://127.0.0.1:<local_port>`).
   - Для upstream `http://` (и `https://` при необходимости): пробрасывает `CONNECT` и обычные HTTP-запросы с заголовком `Proxy-Authorization: Basic <base64>` (при plain-HTTP релее не отправлять `Proxy-Authorization` целевому веб-серверу после прокси!).
   - Для upstream `socks5://`: выполняет SOCKS5 handshake (RFC 1928 + RFC 1929 `0x02` username/password) и отправляет `CONNECT` с `ATYP = 0x03` (доменное имя, чтобы DNS резолвился строго на стороне удалённого SOCKS5-прокси, без локальной утечки DNS!).
   - Если одновременно активен TUN-адаптер и включён VPN Guard — при желании привязывать исходящий сокет форвардера или уважать системную маршрутизацию прокси-клиента; при ошибке авторизации (`407` / SOCKS5 auth fail) возвращать `502`/`503` (fail-closed).
4. Интеграция с запуском и Kill-Switch:
   - Chrome, `check_proxy_geo`, `quick_check_ip` и `WATCHER_SOURCE` работают через локальный адрес форвардера `http://127.0.0.1:<local_port>` — пароль ни разу не попадает в командную строку `chrome.exe` или `curl.exe`!
   - Останавливать неиспользуемые форвардеры при `exit_app()` и смене настроек прокси профиля.

**Тесты** (строго локальные сокеты на `127.0.0.1` / моки, без внешней сети):
- `test_v15_2_proxy_spec_dpapi_storage_and_anonymizer`: парсинг валидных/инъекционных прокси с `user:pass@`, шифрование в `proxy_auth_dpapi`, отсутствие пароля в открытом тексте и экспорте.
- `test_v15_2_local_auth_forwarder_http_and_socks5`: локальный фейковый upstream HTTP-прокси (проверяет `Proxy-Authorization: Basic`) и локальный фейковый SOCKS5-сервер на `127.0.0.1` (проверяет RFC 1929 auth и `ATYP=0x03` domain connect + fail-closed при неверном пароле), 0 `ResourceWarning`.

---

### V15-3. Кнопка «Проверить прокси» прямо в окне «Метка / прокси»
**Что сделать:**
1. В модальном окне редактирования профиля (`edit_profile_meta_dialog`) рядом с полем прокси добавить `OledButton(text='Проверить', variant='secondary')` и строку статуса под полем.
2. По нажатию — валидировать введённую строку в GUI-потоке, затем в фоновом потоке поднимать временный `LocalAuthProxyForwarder` (если есть `user:pass@`) и вызывать `check_proxy_geo(..., timeout=4)` с замером времени отклика.
3. Результат выводить через `root.after(0, ...)`:
   - успех: `✓ <IP (с учётом mask_ip_ui)> — <CC> (<Страна>, <Город>), пояс <IANA>, <мс> мс` (зелёным, или жёлтым если страна в `BLOCKED_AI_COUNTRIES`);
   - ошибка: `✕ Прокси не отвечает или ошибка авторизации` (красным).
4. Кнопку блокировать (`state='disabled'`) на время проверки, временный форвардер гарантированно закрывать в `finally`.

**Тесты:**
- `test_v15_3_probe_profile_proxy_helper`: чистая функция `probe_proxy_connection(raw_spec, mask_ip=False)` с моком `check_proxy_geo` (успех, блокируемая страна, таймаут, невалидный формат).

---

## Фаза 3. Ежедневное удобство и интеграция с Windows (0 новых кнопок в главном окне)

### V15-4. Нативные уведомления из трея (`NIF_INFO`) и быстрый запуск профилей из трея
**Что сделать:**
1. В `core/win_system.py` в `Win32TrayIcon` добавить метод `notify(title, message, level='info')`:
   - Использовать уже объявленные в `NOTIFYICONDATAW` поля `szInfoTitle` (обрезка до 63 симв.), `szInfo` (обрезка до 255 симв.), `uFlags = NIF_INFO`, `dwInfoFlags` (`0x01` info, `0x02` warning, `0x03` error, `0x20` `NIIF_NOSOUND` опционально).
   - Потокобезопасно отправлять `Shell_NotifyIconW(NIM_MODIFY, ...)`; если не Windows или значок не запущен — безопасно возвращать `False`.
2. Вызывать `self.tray.notify(...)` при:
   - срабатывании `Kill-Switch` (`_poll_kill_event`);
   - обрыве туннеля `VPN Guard` (`_on_vpn_tunnel_dropped`);
   - блокировке запуска в `AI Guard` (`_on_ai_app_blocked`).
   Никаких реальных IP в тексте системного тоста, если включён `mask_ip_ui`!
3. В ПКМ-меню трея (`menu_items_fn`) добавить секцию быстрого запуска до 5 закреплённых (см. V15-7) или первых профилей/Сейфов.

**Тесты:**
- `test_v15_4_tray_notify_truncation_and_flags`: мок `_apis` у `Win32TrayIcon` — проверка длинных русских строк (> 255 символов не переполняют буфер `WCHAR * 256`), корректных флагов `NIF_INFO` и `dwInfoFlags`.

---

### V15-5. Ярлыки профилей на Рабочем столе и CLI-ключ `--profile <id>`
**Что сделать:**
1. Расширить парсер аргументов в `hub.py` (`main` / разбор `sys.argv`): поддержка `--profile <dir_or_vault_id>`.
2. В `core/win_proc.py` расширить IPC-сигнал (`write_ipc_signal` / `consume_ipc_signal`), чтобы помимо `url` передавалось поле `profile` (валидировать длину <= 80 и допустимые символы). Если Хаб уже открыт, второй процесс передаёт сигнал в запущенный Хаб и тихо завершается, а активный Хаб запускает указанный профиль через стандартный защищённый пайплайн `launch_profile_row(row)`.
3. В `core/win_system.py` (или `core/shortcut_Helper`) добавить `create_profile_desktop_shortcut(profile_id, title, hub_dir, icon_path, desktop_dir=None)`:
   - Строгий белый список символов для `profile_id` (`Default`, `Profile \d+`, `vault_[0-9a-f]+`) и очистка имени файла `.lnk` от `<>:"/\|?*`.
   - Создание `.lnk` через PowerShell `New-Object -ComObject WScript.Shell` с передачей путей через переменные окружения процесса (`env`), а **не** конкатенацией в строку команды PowerShell (нулевой риск command injection!).
4. В ПКМ-меню карточки профиля в `hub.py` добавить пункт **«Создать ярлык профиля на Рабочем столе»**.

**Тесты:**
- `test_v15_5_ipc_profile_signal_and_shortcut_sanitization`: roundtrip IPC-сигнала с `profile`, проверка санитизации имени `.lnk`, проверка генерации аргументов без вызова реального Рабочего стола (через `desktop_dir=self.tmp` и мок `subprocess.run`).

---

### V15-6. Клонирование обычного профиля Chrome в независимый Сейф в 1 клик
**Проблема.** Обычные профили делят один процесс Chrome (`User Data`), поэтому нельзя одновременно держать открытыми два обычных профиля под разными странами или прокси (`launch_conflict`). Сейфы (`--user-data-dir`) полностью изолированы друг от друга.

**Что сделать:**
1. В `core/vault_trash.py` добавить `clone_chrome_profile_to_vault(src_profile_path, vaults_root, display_name, email='', patch_prefs_fn=None, region=None)`:
   - Создаёт новый Сейф (`vault_<id>/Default`), копирует содержимое `src_profile_path`, пропуская кэши (`SKIP_DIR_NAMES`), lock-файлы (`SKIP_FILE_SUFFIXES`) и любые симлинки/junction (`is_symlink_or_junction`).
   - При сбое копирования атомарно удаляет недосозданную папку Сейфа.
2. В ПКМ-меню обычного профиля (`not is_vault`) добавить пункт **«Скопировать в независимый Сейф...»**:
   - Если обычный Chrome сейчас запущен — предупредить и закрыть его перед копированием (через `_run_kill_async`), чтобы SQLite-базы (`Cookies`, `Web Data`) скопировались консистентно.
   - Копировать также пользовательские метаданные профиля (`color`, `note`, `home_country`, `proxy_url`, `proxy_auth_dpapi`) на новый ключ Сейфа.
   - Копирование выполнять в фоновом потоке с индикацией статуса, без фриза GUI.

**Тесты:**
- `test_v15_6_clone_profile_to_vault_skips_caches_and_preserves_data`: проверка переноса `Bookmarks`, `Cookies`, `Preferences`, пропуска `Cache`/`Code Cache`/`SingletonLock` и отката при ошибке.

---

### V15-7. Закрепление профилей (★ Избранное) и индикатор «Открыт сейчас ●»
**Что сделать:**
1. В `_get_profile_meta` / `_set_profile_meta` добавить булево поле `'pinned': False` (сохраняется в `config.json` и переносится при экспорте/импорте настроек).
2. В `refresh_list` сортировать закреплённые профили (`pinned == True`) выше остальных, сохраняя привычный порядок внутри каждой группы.
3. В ПКМ-меню профиля добавить пункт **«★ Закрепить наверху»** / **«☆ Открепить»**.
4. Добавить чистую функцию `detect_running_profile_keys(user_data_dir, vaults_dir)` (по `LOCK_ALL`, `read_active_pid_locks()` и командным строкам живых браузерных процессов из `win_proc.py`) и передавать множество активных ключей в `ProfileListView.set_items(...)`:
   - На карточке в `core/ui_oled.py` аккуратно рисовать `★` у закреплённых и изумрудный бейдж/точку `● открыт` у запущенных прямо сейчас профилей/Сейфов.

**Тесты:**
- `test_v15_7_pin_sorting_and_running_indicator_headless`: проверка сортировки закреплённых профилей, сохранения `pinned` в `config.json` и рендера `ProfileListView` в headless Tk.

---

## Фаза 4. Масштабирование Open-Source проекта

### V15-8. Опциональная поддержка Brave, Microsoft Edge и Ungoogled Chromium
**Что сделать:**
1. В `core/constants.py` описать словарь `BROWSER_FLAVORS` для `'chrome'` (по умолчанию), `'brave'`, `'edge'`, `'chromium'`:
   - пути поиска `.exe` (`ProgramFiles`, `ProgramFiles(x86)`, `LOCALAPPDATA`);
   - относительный путь к `User Data` (например, `BraveSoftware\Brave-Browser\User Data`, `Microsoft\Edge\User Data`, `Chromium\User Data`);
   - имя исполняемого файла (`chrome.exe`, `brave.exe`, `msedge.exe`).
2. В `core/chrome_engine.py` и `core/win_proc.py` параметризовать поиск процессов, `WATCHER_SOURCE` (`exe_name` в `job`) и `user_data_dir` выбранным браузером (`cfg['browser_flavor']`, валидируется в `sanitize_app_config`, по умолчанию `'chrome'`).
3. В меню `Опции ▾` добавить каскадное подменю **«Браузер ▸»**, активируя пункты для установленных в системе браузеров. Сейфы должны помнить или корректно открываться выбранным движком.

**Тесты:**
- `test_v15_8_browser_flavors_config_and_watcher_exe`: санитизация `browser_flavor`, поиск профилей во временном `Brave-Browser/User Data`, компиляция `WATCHER_SOURCE` с кастомным `exe_name`.

---

### V15-9. Автоматический выпуск GitHub Releases по тегу `v*`
**Что сделать:**
1. (Сделано: шаблон перенесён в `.github/workflows/release.yml`, файл-пример удалён.) Исходный пункт: перенести шаблон релизного workflow в `.github/workflows/release.yml`:
   - триггер `on: push: tags: ['v*']`;
   - сверка совпадения тега `vX.Y.Z` с файлом `VERSION` и `core/constants.py:APP_VERSION` (чтобы нельзя было случайно выпустить релиз с рассинхроненной версией);
   - запуск `python -W default tests\test_hub.py` и `python build_release.py`;
   - публикация GitHub Release с артефактами `CleanChrome_v*_Setup.zip`, `CleanChrome_v*_Setup.exe` и SHA-256 контрольными суммами в теле релиза (в формате, который сразу понимает `core/updater.py:check_github_update`!).
2. Добавить в `tests/test_hub.py` тест совместимости формата SHA-256 из `release.yml` с парсером `core/updater.py`.

---

## Фаза 5. Углублённая защита от утечек (`L1`–`L7`)

### L1. Защита «0 мс» для VPN в режиме System Proxy (без TUN)
**Проблема.** В режиме «Системный прокси» (v2rayN, Hiddify, Clash, Nekoray без TUN) `VPNGatewayServer` не поднимается, и Chrome читает прокси из `HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`. При закрытии/падении VPN-клиента тот ставит `ProxyEnable = 0`, и открытый Chrome **в ту же миллисекунду молча переходит на прямой домашний IP**, пока Kill-Switch спит 2–4 с.

**Что сделать:**
1. В `core/win_net.py` добавить `read_windows_system_proxy() -> str` (чтение `ProxyEnable` и `ProxyServer` из `HKCU\...\Internet Settings`, парсинг форматов `127.0.0.1:10808`, `http=127.0.0.1:7890;https=...`, `socks=127.0.0.1:1080`).
2. Если у профиля нет собственного `proxy_url`, нет активного TUN-адаптера, но включён системный прокси Windows — передавать его в Chrome **явно** через `--proxy-server=...` (пиннинг прокси на всю сессию браузера). Тогда при выключении v2rayN/Hiddify порт закроется и Chrome выдаст `ERR_PROXY_CONNECTION_FAILED` (**0 мс утечки, fail-closed без отката на DIRECT**).
3. Дополнительно подписать фоновый сторож на `RegNotifyChangeKeyValue` по `Internet Settings` для мгновенного оповещения пользователя в UI/трее.
4. **Тест:** `test_l1_system_proxy_parsing_and_pinning` (все форматы `ProxyServer`, `ProxyEnable=0/1`).

---

### L2. Контроль утечки IPv6 мимо IPv4-туннеля на главном экране (Dual-Stack Happy Eyeballs)
**Проблема.** Если провайдер выдаёт реальный IPv6, а VPN маршрутизирует только IPv4 (`0.0.0.0/0`), главная проверка по IPv4 показывает `NL`/`JP`, но открытый без прокси Chrome по Happy Eyeballs за 25 мс уходит на `google.com` и `gemini.google.com` с реального российского IPv6.

**Что сделать:**
1. В `core/ip_checker.py` (`check_ip_and_ai_services`) добавить быстрый параллельный `curl.exe -6 -s --max-time 2 https://[2606:4700:4700::1111]/cdn-cgi/trace` (или эквивалент без новых доменов).
2. Если обнаружен внешний IPv6 и его страна входит в `BLOCKED_AI_COUNTRIES` или не совпадает со страной IPv4 (`ipv6_leak = True`):
   - помечать `overall_ok = False`, выводить явное предупреждение на главном экране и в `_confirm_ip_if_bad`;
   - при включённом `VPNGatewayServer` или прокси профиля (`--proxy-server=http://127.0.0.1:...`) отмечать, что локальный IPv4-шлюз перекрывает утечку IPv6 для Chrome, а при запуске напрямую — рекомендовать включить `VPN Guard`.
3. **Тест:** `test_l2_dual_stack_ipv6_leak_detection` (мок IPv4=NL + IPv6=RU → `ipv6_leak=True`, `ok=False`; нет IPv6 → `ipv6_leak=False`).

---

### L3. Жёсткий запрет локального DNS в Chrome при работе через прокси (`--host-resolver-rules`)
**Проблема.** Даже при `--proxy-server=...` отдельные внутренние подсистемы Chromium (предзагрузка, проверка компонентов, старт до инициализации DoH) могут обратиться к системному резолверу ОС.

**Что сделать:**
1. В `build_chrome_hardening_args` / формировании флагов прокси: когда активен прокси (`socks5://` или `http://` с удалённым/шлюзовым резолвингом), добавлять `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1, EXCLUDE ::1, EXCLUDE localhost`.
2. Проверить совместимость с `dns_over_https` в `Local State`: при активном `--host-resolver-rules` и прокси не создавать цикл резолвинга шаблона `cloudflare-dns.com` (либо добавлять хост DoH-шаблона в `EXCLUDE`, если трафик к нему всё равно идёт через `--proxy-server`, либо переводить встроенный DoH в `automatic`, т.к. наш шлюз `VPNGatewayServer` уже сам резолвит через `DoHSession` внутри туннеля!). Тщательно проверить этот момент перед включением.
3. **Тест:** `test_l3_host_resolver_rules_with_proxy`.

---

### L4. Мгновенный событийный Kill-Switch (< 5 мс) и заморозка сетевого процесса Chrome
**Проблема.** Опрос IP раз в 2 с + `taskkill` (200–400 мс) оставляют окно, в которое сетевой подпроцесс Chrome успевает дослать пакеты при внезапном падении не-TUN соединения.

**Что сделать:**
1. В `WATCHER_SOURCE` добавить фоновый слушатель `iphlpapi.NotifyAddrChange` / `NotifyRouteChange` (приватный `WinDLL('iphlpapi')` с `OVERLAPPED` + `CreateEventW`), который мгновенно будит `kill_switch_loop()` при любом изменении IP-адресов или таблицы маршрутизации Windows, не дожидаясь истечения 2-секундного таймера.
2. Перед вызовом `taskkill` в экстренном Kill-Switch быстро находить процесс `--utility-sub-type=network.mojom.NetworkService` (и корневые браузерные PID) и первыми вызывать для них `TerminateProcess` (или `ntdll.NtSuspendProcess`), обрубая сокеты Chrome за < 1 мс.
3. **Тест:** проверка компиляции `WATCHER_SOURCE` и модульный тест поиска/приоритета `NetworkService` на моках PEB/командных строк.

---

### L5. Защита шлюзов от DNS Rebinding и сканирования локальной сети (`ipaddress.is_global`)
**Проблема.** В `VPNGatewayServer._connect_via_vpn` сейчас проверяется только `dest_ip.startswith('127.')`, но не блокируются `0.0.0.0`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `100.64.0.0/10` (CGNAT) и multicast. Через DNS-rebinding сайт мог бы прощупать домашний роутер `192.168.1.1` или соседние локальные сервисы.

**Что сделать:**
1. Вынести функцию `is_public_unicast_ip(ip_str) -> bool` на базе стандартного модуля `ipaddress` (`ip.is_global and not ip.is_multicast and not ip.is_Loopback ...`).
2. Применять её во всех исходящих коннекторах (`VPNGatewayServer._connect_via_vpn` и `LocalAuthProxyForwarder`).
3. **Тест:** `test_l5_gateway_blocks_private_linklocal_cgnat_and_loopback_ips`.

---

### L6. Аудит и очистка регионального бренд-кода установки Chrome (`RLZ` / `brand`)
**Проблема.** Установщик Chrome, скачанный когда-то без VPN с регионального сайта Google, прописывает промо-код бренда в `Local State` (`brand` / `rlz_ping_delay`) и `HKCU\Software\Google\Common\Rlz`, который отправляется в `X-Rlz-String`.

**Что сделать:**
1. В `core/privacy_shield.py` (`run_leak_audit`) добавить read-only проверку наличия `HKCU\Software\Google\Common\Rlz` и ключей `brand` в `Local State`.
2. В `apply_user_shield` / `restore_user_shield` добавить обратимое резервное копирование и очистку `HKCU\Software\Google\Common\Rlz` (строго HKCU, без UAC, с полным восстановлением при откате щита), а в `harden_user_data` — очистку регионального `brand` в изолированных профилях/Сейфах.
3. **Тест:** `test_l6_rlz_audit_and_reversible_shield` на моках `winreg`.

---

### L7. Очистка новых трекинг-хранилищ Chrome 130+ (`Shared Dictionary`, `Privacy Sandbox`)
**Что сделать:**
1. В `patch_prefs_dict` отключать локальные рекламные/антифрод API `privacy_sandbox` (`m1.topics_enabled = False`, `m1.fledge_enabled = False`, `m1.ad_measurement_enabled = False`).
2. В `PROFILE_SOFT_DIRS` (`core/constants.py`) добавить `'Shared Dictionary'` (кэш словарей сжатия Chrome, способный работать как кросс-сессионный идентификатор; его удаление **не** разлогинивает из аккаунтов).
3. **Тест:** `test_l7_privacy_sandbox_prefs_and_shared_dictionary_soft_clean`.

---

## Фаза 6. Изолированный «РФ-контур мимо VPN» (банки, Госуслуги, маркетплейсы без выключения VPN и без видимости для Google)

### Архитектурный разбор (ПОЧЕМУ НЕЛЬЗЯ делать `--proxy-bypass-list=*.ru` в AI-профиле!)
Наивный обход прокси по маске `*.ru;*.рф` внутри обычного/AI-профиля Chrome **категорически запрещён** по трём причинам:
1. **Маяк утечки реального IP на любом сайте:** любая зарубежная страница, открытая в AI-профиле, может вставить скрытый `<img src="https://any-domain.ru/1.png">` — Chrome обойдёт прокси и мгновенно засветит домашний IP пользователя с привязкой к текущей веб-сессии.
2. **Слив истории РФ-сайтов напрямую в Google:** в профиле с Google-аккаунтом Chrome Sync, SafeBrowsing, GTM/Google Analytics/reCAPTCHA на российских сайтах (Ozon, Avito, Habr, HH и др.) сразу связывают посещение `.ru`-ресурсов с иностранным Google-профилем и куками.
3. **Бан со стороны самих банков/Госуслуг:** в AI-профиле выставлены иностранный язык (`en-US`/`ja-JP`), иностранный часовой пояс и отключены привычные параметры — антифрод банков воспринимает это как взлом.

### Правильное решение: Двухконтурная архитектура («Чистый AI-контур» + «Прямой РФ-контур»)

#### RU-1. Локальный шлюз прямого выхода через физический адаптер провайдера (`DirectNICGateway`)
**Что сделать (`core/win_net.py`):**
1. Добавить `get_best_physical_adapter()`: находит активный физический Ethernet/Wi-Fi адаптер (`not is_vpn`, есть IPv4-адрес и локальный шлюз провайдера, например `192.168.x.1`), даже когда поверх системы поднят TUN-интерфейс VPN с маршрутом `0.0.0.0/1`.
2. Реализовать `DirectNICGateway` на `127.0.0.1:<port>` (`SO_EXCLUSIVEADDRUSE`):
   - Привязывает исходящие TCP-сокеты через `setsockopt(IPPROTO_IP, IP_UNICAST_IF, phys_if_index)` напрямую к физическому адаптеру провайдера **в обход TUN-интерфейса VPN** (без прав администратора и без изменения таблиц маршрутизации Windows!).
   - Резолвит домены строго через DNS на этом же физическом адаптере (`IP_UNICAST_IF` к DNS шлюза роутера / `77.88.8.8`), чтобы российские CDN (Сбер, Госуслуги, Кинопоиск, ВК, Ozon) отдавали ближайшие российские узлы, а не зарубежные.
   - Блокирует приватные/loopback IP (`is_public_unicast_ip` из `L5`).
   - Добавить самопроверку `probe_direct_nic(timeout=2.5)`: проверяет, пропускает ли VPN-клиент пакеты с физического `if_index` (если в стороннем VPN-клиенте включён жёсткий ядерный WFP Kill-Switch, блокирующий физическую карту — честно сообщает пользователю и подсказывает настройку).
   - **Важно:** даже если VPN работает в режиме **System Proxy** (без TUN), РФ-контур всё равно обязан идти через локальный `DirectNICGateway` (`--proxy-server=http://127.0.0.1:<ru_port>`), а НЕ через `--no-proxy-server`! Сырые TCP-сокеты Python и так игнорируют системный прокси Windows, а проход через `DirectNICGateway` гарантирует работу фильтра **Zero-Google-Direct (`RU-5`)**.

#### RU-2. Отдельный «РФ-контур» (`%LOCALAPPDATA%\CleanChromeHub\ru_contour`) — невидимый для Google
**Что сделать (`core/chrome_engine.py`, `core/vault_trash.py`, `hub.py`):**
1. Создать специальный изолированный профиль-контур со своим собственным `--user-data-dir=%LOCALAPPDATA%\CleanChromeHub\ru_contour` (полностью вне `Google\Chrome\User Data` и вне AI-Сейфов — общих кук, кэшей, `Local State` и истории с Google-профилями **ноль**).
2. При запуске РФ-контура **вырезать все фоновые обращения Chrome к Google**, чтобы браузер не стучал об открытых `.ru`-сайтах:
   - флаги: `--disable-sync`, `--disable-background-networking`, `--disable-domain-reliability`, `--disable-client-side-phishing-detection`, `--no-pings`, `--metrics-recording-only`, `--no-first-run`, `--no-default-browser-check`;
   - в `ru_contour/Default/Preferences`: `safebrowsing.enabled = False`, `safebrowsing.enhanced = False`, `url_keyed_anonymized_data_collection.enabled = False`, `signin.allowed = False` (запрет случайного входа в Google-аккаунт внутри РФ-контура!), `intl.accept_languages = 'ru-RU,ru'`;
   - язык интерфейса и заголовков: `--lang=ru`, `--accept-lang=ru-RU,ru`.
3. **Часовой пояс без поломки открытых AI-профилей:**
   - Передавать процессу РФ-контура переменную окружения `TZ=<home_iana_tz>` (например, `Asia/Vladivostok` или `Europe/Moscow`, вычисленную из `home_tz` по обратной карте `WINDOWS_TO_IANA_TZ`), чтобы V8/ICU внутри процесса РФ-контура видел родной российский часовой пояс **даже тогда, когда параллельно открыт AI-профиль под Токио/США**! (Проверить поведение `env['TZ']` в Chromium на Windows; если ни один AI-профиль не открыт — системный пояс ОС и так родной.)
4. Опционально (если реализован `V15-8`): позволить выбрать для РФ-контура другой установленный в системе браузер (например, Edge или Яндекс.Браузер), чтобы бинарник `chrome.exe` вообще не касался российских сайтов.

#### RU-3. Защита AI-профилей от случайного открытия `.ru` / `.рф` ссылок (Перехватчик в шлюзе)
**Что сделать (`core/win_net.py`, `hub.py`):**
1. Добавить переключатель в `Опции ▾` (по умолчанию **включён**): **«Не пускать `.ru / .рф` сайты внутрь AI-профилей»** (`block_ru_in_ai_profiles: True`).
2. В `VPNGatewayServer` (и `LocalAuthProxyForwarder`): если запрос идёт к домену из зоны `.ru`, `.su`, `.рф` (`xn--p1ai`) или базовому списку чисто российских порталов (`gosuslugi.ru`, `nalog.ru`, `mos.ru`, `sberbank.ru`, `tbank.ru`, `vtb.ru`, `alfabank.ru`, `ozon.ru`, `wildberries.ru`, `avito.ru`, `vk.com`, `yandex.ru`, `kinopoisk.ru`):
   - для `GET http://...` — возвращать аккуратную локальную HTML-заглушку Obsidian OLED («Домен заблокирован в AI-профиле для защиты аккаунта») без единого пакета в сеть;
   - для `CONNECT host:443` — закрывать соединение с кодом `403 Blocked by Clean Chrome AI Contour` (запрос **не уходит** ни в VPN, ни к провайдеру, куки и Google не видят перехода) и писать событие в Хаб (с предложением/кнопкой в трее открыть этот домен в РФ-контуре, без сохранения полного URL на диск!).

#### RU-4. Точка входа в UI без перегруза главного окна
- Не добавлять лишних кнопок в нижнюю панель, чтобы не ломать минимализм: добавить запуск **«Открыть РФ-контур (мимо VPN, без Google)»** в меню `Опции ▾`, в ПКМ-меню трея (`Win32TrayIcon`) и как специальную закреплённую карточку/строку `[РФ-КОНТУР]` в списке (опционально скрываемую в `Опции ▾`).

#### RU-5. Сетевой экран «Zero-Google-Direct» внутри `DirectNICGateway` (гарантия 0 пакетов в Google с реального IP)
**Критическая тонкость.** Даже в полностью отдельном `--user-data-dir` без аккаунта есть 4 скрытых канала, через которые серверы Google и AI-компаний могли бы увидеть реальный домашний IP во время работы в РФ-контуре:
1. Сам бинарник `chrome.exe` при старте пингует `www.gstatic.com/generate_204`, `clients2.google.com`, `gvt1.com`, `gvt2.com`, `clientservices.googleapis.com`.
2. Почти все крупные российские сайты (Ozon, Avito, СМИ, маркетплейсы) подгружают на страницах `googletagmanager.com`, `google-analytics.com`, `doubleclick.net`, `fonts.googleapis.com`, `fonts.gstatic.com`, `recaptcha`.
3. WebRTC по умолчанию шлёт UDP STUN на `stun.l.google.com:19302`.
4. Сторонний домен может через CNAME резолвиться в IP-подсети Google (`AS15169`).

**Что сделать (`core/win_net.py`, `core/chrome_engine.py`):**
1. **Блок по домену на входе `DirectNICGateway` (до DNS-резолвинга):**
   - Чёрный список доменов Google и AI-сервисов внутри `DirectNICGateway`: `*.google.*`, `*.googleapis.com`, `*.gstatic.com`, `*.googletagmanager.com`, `*.google-analytics.com`, `*.doubleclick.net`, `*.googlesyndication.com`, `*.googleadservices.com`, `*.gvt1.com`, `*.gvt2.com`, `*.gvt3.com`, `*.1e100.net`, `*.youtube.com`, `*.ytimg.com`, `*.ggpht.com`, `*.recaptcha.net`, `*.chromium.org`, а также `*.openai.com`, `*.chatgpt.com`, `*.anthropic.com`, `*.claude.ai`, `*.x.ai`, `*.grok.com`, `*.perplexity.ai`.
   - Для проверок captive-portal (`*/generate_204`) отдавать локальный пустой `HTTP/1.1 204 No Content` (0 байт в сеть, Chrome считает интернет рабочим); для остальных заблокированных доменов — мгновенно возвращать `403` / пустой ответ (трекеры режутся, российские сайты открываются ещё быстрее, системный шрифт заменяет Google Fonts).
2. **Блок по целевому IP после DNS-резолвинга (`is_google_or_ai_ip`):**
   - Сверять полученный IP с ключевыми CIDR-блоками Google (`8.8.8.0/24`, `8.8.4.0/24`, `142.250.0.0/15`, `172.217.0.0/16`, `172.253.0.0/16`, `216.58.192.0/19`, `74.125.0.0/16`, `64.233.160.0/19`, `108.177.0.0/17`, `209.85.128.0/17`) — никогда не открывать к ним прямой сокет с физического адаптера.
   - В качестве DNS внутри `DirectNICGateway` никогда не использовать `8.8.8.8` / `8.8.4.4` (только локальный шлюз роутера или `77.88.8.8`).
3. **Защита от обхода `DirectNICGateway` самим браузером в РФ-контуре:**
   - Включить в РФ-контуре те же `--disable-quic`, 3x блок WebRTC (`disable_non_proxied_udp` — блокирует UDP на `stun.l.google.com:19302`), `--proxy-bypass-list=<-loopback>` и `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1, EXCLUDE ::1, EXCLUDE localhost`.

**Тесты по Фазе 6 (`tests/test_hub.py`):**
- `test_ru1_best_physical_adapter_and_direct_gateway_routing`: выбор физического адаптера при активном TUN, блокировка приватных IP.
- `test_ru2_ru_contour_prefs_and_telemetry_strip`: проверка `signin.allowed == False`, `safebrowsing.enabled == False`, флагов `--disable-sync`, `--lang=ru` и обратной карты `WINDOWS_TO_IANA_TZ` для `env['TZ']`.
- `test_ru3_ai_gateway_blocks_ru_domains_before_network`: проверка блокировки `.ru`, `.рф` (`xn--p1ai`), `gosuslugi.ru`, `vk.com` в `VPNGatewayServer` (0 вызовов `resolve_via_doh`, мгновенный `403`), и пропуска обычных зарубежных доменов (`google.com`, `claude.ai`) и несовпадающих суффиксов (`peru.com`, `guru.com` НЕ должны блокироваться!).
- `test_ru5_direct_gateway_zero_google_direct_firewall`: проверка, что `DirectNICGateway` режет `googletagmanager.com`, `gstatic.com`, `clients2.google.com`, `claude.ai`, `gemini.google.com` и прямые IP `142.250.x.x` / `8.8.8.8` до открытия сокета на физическом адаптере (0 пакетов в сторону Google/AI с реального IP).

---

## Чек-лист перед закрытием каждой фазы / PR

1. `python -W default tests\test_hub.py` → 0 ошибок, 0 `ResourceWarning`.
2. `python build_release.py` → `EXIT 0` (`py_compile`, CRLF-проверка `.bat`, сборка `.zip` и `.exe`).
3. `gitleaks detect --no-banner -s .` → `no leaks found`.
4. Проверить размер `AGENTS.md` (< 12 000 символов) и актуальность карты модулей в `AGENTS.md` и `CONTRIBUTING.md`.
5. `git status -s` → чисто, без артефактов сборки.
