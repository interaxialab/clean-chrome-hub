# ТЗ и промпт для Claude Code: создание нового Google-аккаунта под регион VPN

> **Целевая версия:** `v1.9.0` (база: `main` после `v1.8.0` / PR #36)  
> **Затрагиваемые файлы:** `core/account_wizard.py` (новый), `core/hub_env.py`, `core/ui_dialogs.py`, `core/ui_hub_main.py`, `core/guide_content.py`, `hub.py`, `tests/test_hub.py`, `AGENTS.md`

---

## 1. Контекст и проблема

Сейчас в Хабе есть базовый диалог `add_account_dialog()` (`core/ui_dialogs.py`), который создаёт обычный профиль Chrome или Сейф и открывает `https://accounts.google.com/` (страницу входа). При попытке **зарегистрировать новый Google-аккаунт под регион VPN** пользователи массово сталкиваются с тем, что аккаунт всё равно получает российский регион (`Country version: Russian Federation`) или упирается в SMS-проверку:

1. **Нет pre-flight проверки готовности к регистрации.** Пользователь запускает создание аккаунта, не видя:
   - видит ли сам `Google Terms` (`policies.google.com/terms`) нужную зарубежную страну или всё ещё `Russia`;
   - датацентровый ли это IP (`Hosting/VPN`, где Google почти всегда требует SMS) или чистый `Residential`;
   - есть ли утечка IPv6 (`analyze_ipv6_exposure`);
   - включены ли защитные слои Хаба (`Kill-Switch`, `DoH`, `GeoID Sync`, `Speech API block`).
2. **Обычный профиль по умолчанию вместо Сейфа.** В `add_account_dialog()` галочка «изолированный Сейф» по умолчанию выключена (`False`), из-за чего новый профиль попадает в общий `User Data` рядом с существующими РФ-профилями и общим `Local State`.
3. **Не фиксируется `home_country`.** В `add_account_dialog()` сохраняются только `color` и `note`, а `home_country` остаётся пустым — позже Хаб не предупреждает при открытии аккаунта под другой страной VPN.
4. **Нельзя сразу задать свой резидентский прокси для регистрации.** Сейчас приходится создавать профиль, закрывать, заходить в ПКМ → «Метка / прокси», добавлять `user:pass@host:port` и только потом запускать.
5. **Нет быстрого пути проверки и смены региона аккаунта.** После регистрации пользователю приходится вручную искать `policies.google.com/terms?hl=en` (для проверки `Country version`) и официальную форму Google `policies.google.com/country-association-form`.

---

## 2. Жёсткие архитектурные правила (из `AGENTS.md`)

Нарушать нельзя:
- **Ноль внешних Python-зависимостей:** только stdlib Python 3.10+, `ctypes` и штатные утилиты Windows.
- **Ноль новых кнопок в главном окне** (Obsidian True OLED минимализм): расширяем существующий диалог `add_account_dialog()`, добавляем пункт в `Опции ▾` и пункты в ПКМ-меню карточки профиля.
- **Все кнопки в модальных окнах — строго `OledButton`** (существующий тест `test_modal_dialogs_use_oled_buttons` обязан проходить; единственный `tk.Button` в проекте — палитра цветовых меток).
- **Потокобезопасность Tkinter:** все сетевые проверки — в фоновом потоке, обновление виджетов — строго через `root.after(0, ...)` с проверкой `dlg.winfo_exists()`.
- **Fail-closed и безопасность секретов:** пароль прокси — только в DPAPI (`proxy_auth_dpapi` через `core/auth_proxy.py`), не попадает в командную строку Chrome/curl, журнал `events.log` и экспорт `.json`. При `BLOCKED_AI_COUNTRIES` или `Google Terms = Russia` запуск регистрации блокируется (fail-closed).
- **Изоляция автотестов:** только `tempfile.mkdtemp()`, моки сети и Win32, IP только из RFC 5737 (`192.0.2.x`, `198.51.100.x`, `203.0.113.x`, `2001:db8::/32`), никаких реальных email/IP/токенов.
- **Приватные `ctypes.WinDLL(..., use_last_error=True)`:** не мутировать глобальный `ctypes.windll.*`.
- **Честность UX:** не обещать «обход SMS / антифрода Google». Честно объяснять, почему датацентровый IP и ввод российского номера `+7` приводят к запросу SMS или прилипанию региона РФ.

---

## 3. Спецификация реализации (`REG-1` … `REG-5`)

### REG-1. Модуль оценки готовности к регистрации — `core/account_wizard.py`

Создать компактный автономный модуль без зависимостей от Tkinter (чтобы его легко тестировать в изоляции) и реэкспортировать его функции в `core/hub_env.py` и `hub.py`.

1. **Константы URL:**
   - `GOOGLE_SIGNUP_URL = 'https://accounts.google.com/signup?hl=en'`
   - `GOOGLE_SIGNIN_URL = 'https://accounts.google.com/'`
   - `GOOGLE_TERMS_VERIFY_URL = 'https://policies.google.com/terms?hl=en'`
   - `GOOGLE_COUNTRY_FORM_URL = 'https://policies.google.com/country-association-form'`

2. **`build_signup_url(mode='signup', hl='en') -> str`:**
   - Валидировать `hl` по белому списку коротких кодов (`en`, `ja`, `de`, `nl`, `fr`, `es`, `ko`, `en-GB`, `en-US`, по умолчанию `'en'`).
   - Возвращать корректный URL для `mode in ('signup', 'signin', 'verify_terms', 'country_form')`.

3. **`build_default_account_name(country_code, next_num=None, is_vault=True) -> str`:**
   - Для нового аккаунта в Сейфе под регион `JP` → например, `Google JP #1` (или `Аккаунт JP` если `next_num` не передан). Безопасная санитизация кода страны (`A-Z`, 2 буквы; fallback `'VPN'`).

4. **`evaluate_registration_readiness(ip_state, proxy_geo=None, target_region=None, options=None) -> dict`:**
   - Входные данные:
     - `ip_state`: словарь от `check_ip_and_ai_services()` (или `None`, если проверка ещё не завершена);
     - `proxy_geo`: словарь от `check_proxy_geo()` (если пользователь ввёл свой прокси для создаваемого аккаунта — тогда страна, IP, `org`/`clean_level` и `timezone` берутся приоритетно из `proxy_geo`!);
     - `target_region`: результат `resolve_launch_region(...)` / `build_region_config(...)`;
     - `options`: словарь булевых флагов Хаба (`is_vault`, `kill_switch`, `doh`, `geo_sync`, `speech_block`, `vpn_guard`, `has_custom_proxy`).
   - Возвращает структуру:
     ```python
     {
         'level': 'ready' | 'warn' | 'block',
         'can_launch': bool,          # False при level == 'block'
         'country': 'JP',             # 2-буквенный код или ''
         'country_name': 'Япония',
         'timezone': 'Asia/Tokyo',
         'ip_type': 'residential' | 'datacenter' | 'unknown',
         'headline': str,             # Короткий статус для шапки карточки
         'checks': [                  # Список проверок для UI
             {'key': str, 'status': 'ok' | 'warn' | 'block', 'title': str, 'detail': str},
             ...
         ],
         'advisories': [str, ...],    # Короткие честные советы (SMS/+7/первые 72ч)
     }
     ```
   - Обязательные проверки внутри `checks`:
     1. **`exit_country` (Выходной IP / страна):**
        - если нет данных (`ip_state is None` и `proxy_geo is None`) → `warn` («Проверка IP не завершена — нажмите «Проверить»»);
        - если страна пуста или входит в `BLOCKED_AI_COUNTRIES` (`RU`, `BY`, `CN`, `KP`, `IR`, `SY`, `CU`) → **`block`** («Страна выхода в списке ограничений — включите зарубежный VPN или укажите зарубежный прокси»).
        - иначе → `ok`.
     2. **`google_terms` (Как видит Google — только при наличии данных `g_terms` / `g_terms_code`):**
        - если `g_terms_code` в `BLOCKED_AI_COUNTRIES` (например, `RU` / `Russian Federation`) → **`block`** («Google Terms определяет регион как РФ — аккаунт прилипнет к РФ»);
        - если `g_terms` не совпадает с `exit_country` (через `_google_terms_matches_country`) → `warn` (показать расхождение IP vs Google Terms);
        - если совпадает → `ok`.
     3. **`ip_reputation` (Тип IP — риск запроса SMS):**
        - определять по `clean_level`, `flags`, `pc_type`, `detect_provider_heuristic(org)`:
        - `Residential` / `clean_level == 'good'` и нет флагов `Hosting/Datacenter/VPN/Proxy` → `ok` («Чистый резидентский IP — минимальный риск запроса SMS»);
        - `Datacenter/Hosting/VPN` → **`warn`** («Датацентровый/VPN IP: Google может запросить SMS. Не вводите номер +7, иначе регион аккаунта часто привязывается к РФ»).
     4. **`ipv6` (Утечка IPv6):**
        - если `ip_state.get('ipv6_leak')` и нет прикрытия (`not has_custom_proxy and not vpn_guard`) → **`block`** («Обнаружена утечка IPv6 мимо VPN — включите VPN Guard или задайте прокси»);
        - если `ipv6_leak` при активном `vpn_guard` или `has_custom_proxy` → `warn` («IPv6-утечка перекрыта локальным шлюзом/прокси»).
        - иначе → `ok`.
     5. **`isolation` (Изоляция профиля):**
        - `is_vault == True` → `ok` («Изолированный Сейф — ноль общих кук и Local State с РФ-профилями»);
        - `is_vault == False` → `warn` («Обычный профиль делит User Data с другими профилями Chrome — для нового аккаунта лучше Сейф»).
     6. **`hardening` (Слои защиты Хаба):**
        - проверить `kill_switch`, `doh`, `geo_sync`, `speech_block`; если все включены → `ok`, если часть выключена → `warn` с перечнем выключенных слоёв.

---

### REG-2. Расширение `add_account_dialog()` в `core/ui_dialogs.py` и пункт в `Опции ▾`

1. **Точки входа (0 новых кнопок в главном окне!):**
   - Существующая кнопка/вызов `add_account_dialog(mode='signup')` (или параметр `initial_mode='signup' | 'signin'`, по умолчанию сохранить совместимость вызовов без аргументов!).
   - В меню `Опции ▾` (`core/ui_hub_main.py`) добавить пункт **«Создать новый Google-аккаунт под регион VPN...»** → вызывает `self.add_account_dialog(initial_mode='signup')`.

2. **Элементы обновлённого диалога `add_account_dialog` (стиль Obsidian True OLED, строго `OledButton`):**
   - **Переключатель сценария (2 радиокнопки):**
     - `Создать новый аккаунт под регион VPN (рекомендуется)` (`mode='signup'`)
     - `Войти в существующий Google-аккаунт` (`mode='signin'`)
   - **Поведение при переключении в `mode='signup'`:**
     - `vault_var` автоматически ставится в **`True`** (изолированный Сейф по умолчанию);
     - название профиля автоматически подстраивается под код страны (`Google JP #N`), если пользователь ещё не правил его руками;
     - целевой URL запуска — `GOOGLE_SIGNUP_URL` (`https://accounts.google.com/signup?hl=en`).
   - **Компактная карточка Pre-Flight готовности:**
     - Выводит `headline` цветом (`good` / `warn` / `bad`), целевой регион (`JP — Япония · Asia/Tokyo`), а также список проверок `checks` (`✓` / `⚠` / `✕`).
     - Кнопка `OledButton(text='Проверить готовность', variant='secondary')` — в фоновом потоке проверяет текущий прокси (если введён — через временный `LocalAuthProxyForwarder` + `check_proxy_geo`, гарантированно закрывая форвардер в `finally`!) или обновляет `check_ip_and_ai_services()`, после чего через `root.after(0, ...)` перерисовывает карточку.
   - **Поле «Свой прокси для этого аккаунта (необязательно)»:**
     - Поддержка `http://`, `https://`, `socks5://`, `socks5h://`, включая `user:pass@host:port` (парсинг через `parse_proxy_spec`).
     - При создании профиля:
       - чистый `base_url` сохраняется в `proxy_url`, флаг `proxy_has_auth`, а `user:pass` — строго через `dpapi_protect` в `proxy_auth_dpapi` (использовать ту же логику, что в `edit_profile_meta_dialog`, вынеся общий хелпер при необходимости — без дублирования!).
       - если прокси задан и проверен (`proxy_geo`), целевой регион берётся от прокси, а не от системного VPN!
   - **Автосохранение `home_country`:**
     - При создании профиля/Сейфа **всегда** вызывать `self._set_profile_meta(new_row['dir'], color=color_val, note=note_val, home_country=target_cc, ...)` (если `target_cc` валидный и не в `BLOCKED_AI_COUNTRIES`).
   - **Fail-closed при `mode == 'signup'` и `readiness['level'] == 'block'`:**
     - Не запускать браузер на регистрацию при заблокированном регионе (`RU`/утечка IPv6/`Google Terms = Russia`): показать понятный `messagebox.showwarning` с конкретной причиной из `checks` и предложением включить/сменить VPN или указать зарубежный прокси.
   - **Памятка после запуска регистрации (ненавязчивая):**
     - Записать событие в `event_log` (без персональных данных и паролей!).
     - В статусной строке / коротком уведомлении подсказать: *«После регистрации проверьте регион: ПКМ по профилю → Проверить регион (Google Terms)»*.

---

### REG-3. Пост-проверка и официальная смена региона в ПКМ-меню профиля (`core/ui_hub_main.py`)

В `_on_listbox_right_click` добавить два аккуратных пункта (или в подменю):
1. **«Проверить регион аккаунта (Google Terms)»** — запускает выбранный профиль на `GOOGLE_TERMS_VERIFY_URL` (`https://policies.google.com/terms?hl=en`) через стандартный защищённый `_prepare_fresh_ip_then` → `_do_launch_selected(..., start_url=...)`.
2. **«Сменить регион аккаунта (форма Google)...»** — открывает короткое информационное подтверждение (напомнить: должен быть включён VPN нужной страны и закрыт РФ платёжный профиль на `payments.google.com`) и запускает выбранный профиль на `GOOGLE_COUNTRY_FORM_URL` (`https://policies.google.com/country-association-form`).

---

### REG-4. Обновление справки (`core/guide_content.py`) и `AGENTS.md`

1. В `core/guide_content.py` (`build_guide_sections`) добавить раздел **«Создание нового Google-аккаунта под регион VPN»**:
   - почему аккаунт может получиться российским (`+7`, регистрация с телефона с активной SIM/десятком РФ-аккаунтов, общие куки Chrome, РФ платёжный профиль);
   - как использовать режим «Создать новый аккаунт под регион VPN» в Хабе (Сейф + Pre-Flight + `home_country`);
   - как проверить присвоенную страну (`Country version` в Google Terms) и как подать официальную заявку на смену страны (`country-association-form`).
2. Обновить карту модулей в `AGENTS.md` (добавить `core/account_wizard.py`, сохранив размер файла строго < 12 000 символов!).

---

### REG-5. Автотесты (`tests/test_hub.py`) и проверка сборки

Добавить тесты (все в `tempfile.mkdtemp()`, без реальной сети и реестра, только RFC 5737 IP):
1. `test_reg1_readiness_block_warn_ready`:
   - `RU` IP → `level='block'`, `can_launch=False`;
   - `JP` IP + `g_terms='Russian Federation'` → `level='block'`, `can_launch=False`;
   - `JP` IP + `ipv6_leak=True` без `vpn_guard`/прокси → `level='block'`; с `vpn_guard=True` → не `block` (`warn`);
   - `JP` Hosting/Datacenter IP + `g_terms='Japan'` → `level='warn'`, `can_launch=True`, в деталях/советах есть упоминание риска SMS и `+7`;
   - `JP` Residential IP + `g_terms='Japan'` + `is_vault=True` + все слои включены → `level='ready'`, `can_launch=True`;
   - приоритет `proxy_geo` над системным `ip_state` (например, системный IP `RU`, но прокси `NL` → целевая страна `NL`, не блокируется системным `RU`!).
2. `test_reg2_signup_urls_and_default_name`:
   - проверка `build_signup_url` для всех режимов и невалидных `hl` (санитизация);
   - проверка `build_default_account_name`.
3. `test_reg3_vault_creation_persists_home_country_and_dpapi_proxy`:
   - создание Сейфа под целевой регион с `home_country` и `user:pass@198.51.100.10:8080` → в `Preferences` записаны нужный `countryid_at_install` и `accept_languages`, в метаданных сохранён `home_country`, пароль прокси зашифрован в `proxy_auth_dpapi` и отсутствует в открытом виде и в `export_settings_json`.
4. Проверить, что существующие тесты UI-инвариантов (`test_modal_dialogs_use_oled_buttons`, `test_p2_review_thread_safety_and_enter_bindings`, `test_win32_modules_do_not_mutate_global_windll`) проходят без регрессий.

**Обязательный финальный чек-лист перед сдачей:**
- `python -W default tests\test_hub.py` — 0 ошибок, 0 `ResourceWarning`
- `ruff check .` — 0 замечаний
- `python build_release.py` — успешная сборка ZIP и EXE (`core/account_wizard.py` подхвачен автоматически)
- `AGENTS.md` < 12 000 символов

---

## 4. Готовый промпт для запуска Claude Code

```text
Реализуй фичу «Создание нового Google-аккаунта под регион VPN» в репозитории «Чистый хром» строго по спецификации docs/SPEC_CREATE_ACCOUNT_VPN_REGION.md и правилам AGENTS.md.

Порядок работы:
1. Прочитай AGENTS.md, docs/SPEC_CREATE_ACCOUNT_VPN_REGION.md, core/ui_dialogs.py (add_account_dialog, edit_profile_meta_dialog), core/ui_hub_main.py, core/hub_launch.py, core/ip_checker.py, core/auth_proxy.py и tests/test_hub.py.
2. Реализуй REG-1 (core/account_wizard.py + реэкспорты в core/hub_env.py и hub.py).
3. Реализуй REG-2 (обновлённый add_account_dialog с режимом «Создать новый аккаунт под регион VPN», Сейфом по умолчанию, карточкой Pre-Flight готовности, опциональным per-profile прокси с DPAPI и автосохранением home_country + пункт в «Опции ▾», 0 новых кнопок в главном окне, строго OledButton).
4. Реализуй REG-3 (пункты проверки Google Terms и официальной формы смены страны в ПКМ-меню профиля) и REG-4 (раздел в core/guide_content.py + обновление AGENTS.md < 12 000 симв.).
5. Напиши автотесты REG-5 в tests/test_hub.py (только tempfile и RFC 5737 IP, 0 реальных данных).
6. Прогони:
   - python -W default tests\test_hub.py
   - ruff check .
   - python build_release.py
7. Отчитайся кратко: что реализовано, результаты всех проверок и какие крайние случаи покрыты.
```
