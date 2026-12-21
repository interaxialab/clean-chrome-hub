# Чек-лист готовности к тегу `v1.9.0`

**Дата проверки:** 2026-12-21  
**Ветка `main` (HEAD):** `8de06de65781681eeb2e41f0771bdbb2ad9a1128` (`Merge pull request #39 from interaxialab/release/v1.9.0`)  
**Открытые PR:** нет (`0`)  
**Открытые issues:** `#26` и `#27` (отдельные enhancement-задачи от 2026-12-06, к `v1.9.0` не относятся)

> [!IMPORTANT]
> **Тег `v1.9.0` и GitHub Release `Чистый хром v.1.9.0` уже созданы, подписаны и опубликованы как `Latest` 2026-12-16T10:04:22Z** (коммит `8de06de`, `git diff v1.9.0..HEAD` пустой).  
> При этом указанное в PR #38 и PR #39 обязательное условие **«До тега: пройти регистрацию вживую со своим VPN или прокси»** в репозитории и PR не подтверждено.  
> **Не перезаписывайте и не удаляйте уже опубликованный тег `v1.9.0`.** Выполните ручные проверки ниже; если найдутся проблемы — выпускайте исправление отдельным патч-тегом `v1.9.1`.

---

## 1. Краткий итог

- **Техническая и релизная готовность:** **готово** (версии, `README.md`, `AGENTS.md`, кодировки, `py_compile`, `ruff`, CI на `windows-latest`, Release workflow, подпись Ed25519, `SHA256SUMS`, build provenance — всё зелёное).
- **Что блокирует подтверждённую готовность к тегу:**
  1. **Не пройдена живая проверка регистрации в Google** (`accounts.google.com/signup`) и работы с **живым VPN / прокси (в т.ч. `user:pass` с DPAPI)** — явно помечено как непроверенное в PR #38 и как обязательное «До тега» в PR #39.
  2. **Факт уже опубликованного тега/релиза `v1.9.0` (процедурное расхождение):** релиз вышел `2026-12-16` со статусом `Latest` до фиксации результатов живой проверки.

---

## 2. Что уже готово (проверено 2026-12-21)

### Git, PR и релизный пайплайн
- [x] **PR #36** смержен (`2026-12-07T13:58:03Z`): тесты больше не перезаписывают `%LOCALAPPDATA%\CleanChromeHub\backup_prev`, добавлен резервный ключ подписи в `UPDATE_SIGNING_PUBKEYS`, добавлена офлайн-команда `tools/sign_release.py verify-files`.
- [x] **PR #37** смержен (`2026-12-16T06:55:45Z`): спецификация `docs/SPEC_CREATE_ACCOUNT_VPN_REGION.md` (`REG-1…REG-5`).
- [x] **PR #38** смержен (`2026-12-16T06:55:44Z`): реализация `REG-1…REG-5` (`core/account_wizard.py`, `add_account_dialog`, `check_registration_proxy`, пункты в `Опции ▾` и ПКМ-меню профиля, раздел 12 справки, 8 новых тестов `test_reg*`). Оба job CI — `success`.
- [x] **PR #39** смержен (`2026-12-16T07:17:32Z`): обновление версии до `1.9.0` и раздела `## Новое в v.1.9.0` в `README.md`. Оба job CI — `success`.
- [x] **Открытых PR нет** (`gh pr list --state open` → `[]`).
- [x] **CI на `main` (`8de06de`, run `49742394931`):** `Tests & build (Python 3.10)` и `Tests & build (Python 3.x)` — `success` (`ruff`, unit tests без ошибок и `ResourceWarning`, `build_release.py` ZIP + EXE).
- [x] **Release workflow на теге `v1.9.0` (`8de06de`, run `49742519846`):** все шаги — `success` (сверка версий, тесты, сборка ZIP + EXE, `SHA256SUMS`, release notes из README, `Attest build provenance`, создание релиза).
- [x] **Опубликованный релиз `v1.9.0` (`Latest`):** приложены `CleanChrome_v1.9.0_Setup.exe`, `CleanChrome_v1.9.0_Setup.zip`, `SHA256SUMS`, `SHA256SUMS.sig`.
- [x] **Подпись и подлинность проверены повторно 2026-12-21:**
  - `python3 tools/sign_release.py verify v1.9.0` → подпись верна (`SHA-256` ZIP: `95318AFC7163296503B6551C5A090C1F98D7A136411FF4586FD29CF3E3429ED2`);
  - `python3 tools/sign_release.py verify-files <tmp>` → подпись `SHA256SUMS` верна, `.exe` и `.zip` подлинные;
  - `gh attestation verify` для `.exe` и `.zip` с `--source-digest 8de06de65781681eeb2e41f0771bdbb2ad9a1128 --source-ref refs/tags/v1.9.0 --signer-workflow interaxialab/clean-chrome-hub/.github/workflows/release.yml --deny-self-hosted-runners` → exit code `0`.

### Синхронность версий, кодировки и статические проверки
- [x] `VERSION` = `1.9.0`
- [x] `core/constants.py` → `APP_VERSION = '1.9.0'`
- [x] `README.md` → заголовок `v.1.9.0`, ссылки на `CleanChrome_v1.9.0_Setup.{exe,zip}`, раздел `## Новое в v.1.9.0` (описание релиза подтянулось корректно)
- [x] `AGENTS.md` → `v.1.9.0`, карта модулей содержит `core/account_wizard.py`, длина **9 761 символ** (лимит `< 12 000`)
- [x] `tests/test_hub.py:279` → `self.assertEqual(hub.APP_VERSION, '1.9.0')`, всего **116** методов `test_*` (в т.ч. 8 `test_reg*`)
- [x] Все 4 `.bat` (`Запустить_Хаб.bat`, `Собрать_Релиз.bat`, `Удалить.bat`, `Установить.bat`): без BOM, `bare_LF=0` (строго CRLF)
- [x] Оба `.ps1` (`installer/install.ps1`, `installer/uninstall.ps1`): UTF-8 с BOM
- [x] `python3 -W default -m py_compile hub.py build_release.py tools/sign_release.py core/*.py` → ОК
- [x] `ruff check .` → `All checks passed!`
- [x] Внешних Python-зависимостей по-прежнему нет
- [x] Содержимое `docs/SPEC_CREATE_ACCOUNT_VPN_REGION.md` (`REG-1…REG-5`) сверено с кодом:
  - `core/account_wizard.py`: `evaluate_registration_readiness`, `build_signup_url`, `build_default_account_name`, `next_account_number`;
  - `core/hub_env.py`: реэкспорт `core.account_wizard`;
  - `core/ip_checker.py`: `check_registration_proxy` (проверка `Google Terms` и репутации IP через сам прокси);
  - `core/ui_dialogs.py`: `add_account_dialog(initial_mode='signin')`, `OledButton`, фоновый поток, `finally: fwd.stop()`, fail-closed при `block`/пустой стране;
  - `core/hub_launch.py`: `_launch_signup` с повторной проверкой готовности прямо перед запуском;
  - `core/ui_hub_main.py`: пункт «Создать новый Google-аккаунт под регион VPN...» в `Опции ▾` и пункты «Проверить регион аккаунта (Google Terms)» / «Сменить регион аккаунта (форма Google)...» в ПКМ-меню профиля;
  - `core/guide_content.py`: раздел «12. Создание нового Google-аккаунта под регион VPN».

---

## 3. Что блокирует (и ограничения проверки)

- [ ] **Живая проверка регистрации в Google и живой сети (БЛОКЕР из PR #38 / PR #39):**
  - не проверена настоящая регистрация на `https://accounts.google.com/signup?hl=en` через созданный Сейф;
  - не проверена работа `check_registration_proxy` и локального DPAPI-форвардера на живом VPN (TUN и System Proxy) и живом зарубежном прокси (в т.ч. с `user:pass`).
- [ ] **Процедурное расхождение:** тег и релиз `v1.9.0` уже опубликованы (`2026-12-16`) до закрытия живой проверки. Нужно либо провести проверки и зафиксировать результат (подтвердить `v1.9.0`), либо при обнаружении проблем выпустить `v1.9.1`.

### Неблокирующие замечания (на будущее / для отдельного doc-PR)
- [ ] `CONTRIBUTING.md`: в карте модулей отсутствует `core/account_wizard.py`, а строка «Изменить главное окно, меню или диалоги» всё ещё ссылается на `hub.py` (после `V15-1` это `core/ui_hub_main.py`, `core/ui_dialogs.py`, `core/hub_launch.py`, `core/guide_content.py`).
- [ ] `docs/github_ci_example.yml`: в `docs/ROADMAP_V1_5.md:195` указано, что файл-пример удалён, но он остался в репозитории (и устарел относительно `.github/workflows/ci.yml`).
- [ ] `docs/ROADMAP_V1_5.md`: таблица статусов датирована релизами `v1.5.0`/`v1.6.0` (отложенные/отклонённые пункты `V15-6`, `V15-7`, `V15-8` Ungoogled, `L1` `RegNotifyChangeKeyValue`, `L6` RLZ, `RU-1…RU-5` не являются блокерами `v1.9.0`).
- [ ] `docs/SPEC_CREATE_ACCOUNT_VPN_REGION.md`: в тексте остался черновой промпт для Claude Code и формулировка `add_account_dialog(mode='signup')` (фактически параметр `initial_mode='signin'` по умолчанию ради совместимости со старой кнопкой «+ Аккаунт»).
- [ ] Потенциальный флак в тестах Windows (упомянут в PR #38): `test_p2_5_oled_button_keyboard_focus_and_activation` один раз упал в раннем локальном прогоне (вероятно из-за фокуса активного окна Windows). В CI на `main` и `Release` тест зелёный.
- [ ] Ограничение текущей среды проверки: проверка выполнялась на Linux VM без `iexpress.exe`, Win32/DPAPI и Chrome; полная Windows-сборка и тесты подтверждены прогонами GitHub Actions (`49742394931`, `49742519846`) на `windows-latest`.

---

## 4. Ручные проверки на Windows 10/11 (обязательно перед тегом / для подтверждения `v1.9.0`)

### A. Живая регистрация Google-аккаунта под регион VPN (обязательно)
- [ ] Включить живой зарубежный **TUN VPN** (например, JP/NL/US), открыть Хаб → `Опции ▾` → `Создать новый Google-аккаунт под регион VPN...`.
- [ ] Убедиться, что по умолчанию включён **«Изолированный Сейф»**, автоматически подставилось имя `Google <CC> #1`, а карточка Pre-Flight показывает страну выхода, `Google Terms`, тип IP, IPv6 и слои защиты.
- [ ] Нажать «Создать профиль» → убедиться, что создаётся Сейф (`vault_*`), сохраняется `home_country`, открывается `https://accounts.google.com/signup?hl=en`, приходит уведомление из трея, а в `events.log` нет паролей/email/токенов.
- [ ] **Пройти живую регистрацию** тестового аккаунта на настоящем Google и зафиксировать: какая страна присвоена (`Country version` в Google Terms), сработала ли SMS-проверка (и соответствует ли поведение честному предупреждению о типе IP), не прилип ли регион РФ.
- [ ] Повторить проверку сценария в режиме **System Proxy** (без TUN, например v2rayN / Hiddify / Clash): убедиться, что системный прокси проверяется корректно и закрепляется за Chrome.

### B. Живой прокси и авторизация DPAPI (обязательно)
- [ ] При системном российском IP (или выключенном VPN) указать в `add_account_dialog` зарубежный прокси (`socks5://user:pass@host:port` и/или `http://user:pass@host:port`) и нажать «Проверить готовность».
- [ ] Убедиться, что `country`, `Google Terms` и репутация IP берутся **от прокси**, а системный `RU` IP не блокирует запуск.
- [ ] Проверить, что после проверки временный `LocalAuthProxyForwarder` закрыт (порт не остался висеть).
- [ ] Проверить, что пароль прокси:
  - отсутствует в командной строке `chrome.exe` и `curl.exe`;
  - отсутствует в `config.json` в открытом виде (только `proxy_auth_dpapi`);
  - отсутствует в `events.log` и в экспорте настроек `.json`.
- [ ] Закрыть Хаб при открытом профиле с auth-прокси → убедиться, что браузер теряет сеть (fail-closed), а не уходит на прямой IP.

### C. Fail-closed блокировки (обязательно)
- [ ] Отключить VPN (выходной IP `RU`) → убедиться, что `exit_country` блокирует открытие страницы регистрации (`can_launch = False`).
- [ ] Проверить кейс с `Google Terms = Russia` (при зарубежном IP, если воспроизводится) → `google_terms` блокирует регистрацию.
- [ ] Проверить кейс с неработающим / неверным прокси (неверный порт или пароль) → `Прокси не отвечает`, запуск регистрации заблокирован.
- [ ] При наличии Dual-Stack IPv6 без VPN-маршрутизации IPv6: без `VPN Guard` и без прокси → блок `ipv6`; с активным `VPN Guard` / прокси → `warn` (перекрыто).

### D. Пост-проверка и смена региона (ПКМ-меню)
- [ ] На созданном Сейфе открыть ПКМ → `Проверить регион аккаунта (Google Terms)` → убедиться, что открывается `policies.google.com/terms?hl=en` и отображается ожидаемая `Country version`.
- [ ] На созданном Сейфе открыть ПКМ → `Сменить регион аккаунта (форма Google)...` → убедиться, что показывается напоминание про VPN нужной страны и закрытый РФ платёжный профиль на `payments.google.com`, а после подтверждения открывается `policies.google.com/country-association-form`.

### E. Установка, автообновление и проверка подлинности
- [ ] Проверить чистую установку из `CleanChrome_v1.9.0_Setup.exe` и из `CleanChrome_v1.9.0_Setup.zip` (`Установить.bat`).
- [ ] Проверить автообновление с установленной `v1.8.0` до `v1.9.0` (подпись Ed25519 принимается, конфиг и `backup_prev` сохраняются).
- [ ] Вручную проверить команду из README: `python tools\sign_release.py verify-files <папка со скачанными файлами>`.
- [ ] Проверить вёрстку `add_account_dialog` при масштабе Windows 125% / 150% и минимальном размере окна `860x540`, а также убедиться, что в главном окне нет новых кнопок.
- [ ] Прогнать `python -W default tests\test_hub.py` локально на Windows (в т.ч. убедиться в стабильности `test_p2_5_oled_button_keyboard_focus_and_activation`).
