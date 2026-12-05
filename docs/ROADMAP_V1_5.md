# План и ТЗ для Claude Code: «Чистый хром» v1.5 (Roadmap & Engineering Spec)

Этот документ содержит полное техническое задание на следующую итерацию развития проекта **«Чистый хром»** (9 задач в 4 фазах). Задачи спроектированы с учётом всех архитектурных и защитных инвариантов из `AGENTS.md`.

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
1. Проверить готовый шаблон `docs/github_release_example.yml` и перенести его в `.github/workflows/release.yml` (если токен имеет scope `workflow`; иначе оставить инструкцию для владельца репозитория):
   - триггер `on: push: tags: ['v*']`;
   - сверка совпадения тега `vX.Y.Z` с файлом `VERSION` и `core/constants.py:APP_VERSION` (чтобы нельзя было случайно выпустить релиз с рассинхроненной версией);
   - запуск `python -W default tests\test_hub.py` и `python build_release.py`;
   - публикация GitHub Release с артефактами `CleanChrome_v*_Setup.zip`, `CleanChrome_v*_Setup.exe` и SHA-256 контрольными суммами в теле релиза (в формате, который сразу понимает `core/updater.py:check_github_update`!).
2. Добавить в `tests/test_hub.py` тест совместимости формата SHA-256 из `release.yml` с парсером `core/updater.py`.

---

## Чек-лист перед закрытием каждой фазы / PR

1. `python -W default tests\test_hub.py` → 0 ошибок, 0 `ResourceWarning`.
2. `python build_release.py` → `EXIT 0` (`py_compile`, CRLF-проверка `.bat`, сборка `.zip` и `.exe`).
3. `gitleaks detect --no-banner -s .` → `no leaks found`.
4. Проверить размер `AGENTS.md` (< 12 000 символов) и актуальность карты модулей в `AGENTS.md` и `CONTRIBUTING.md`.
5. `git status -s` → чисто, без артефактов сборки.
