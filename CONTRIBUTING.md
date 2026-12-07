# Как доработать «Чистый хром» под себя (для людей и ИИ-агентов)

«Чистый хром» распространяется под лицензией **MIT** и специально разделён на небольшие автономные модули в `core/` без внешних Python-зависимостей, чтобы любой пользователь мог за 2 минуты доделать его под себя с помощью **Claude Code**, **Antigravity**, **Cursor**, **Codex** или **DeepSeek**.

---

## Быстрый старт для форка и разработки

```powershell
git clone https://github.com/interaxialab/clean-chrome-hub.git
cd clean-chrome-hub
python tests\test_hub.py
python hub.py
```

Для сборки собственного релиза (`dist\CleanChrome_v*_Setup.zip` и `.exe`):
```powershell
python build_release.py
```

Чтобы автообновлятор в вашем форке проверял релизы вашего репозитория, задайте переменную окружения `CLEAN_CHROME_GITHUB_REPO=your-user/your-fork` или измените значение по умолчанию в `core/constants.py`. Обновления подписываются ключом Ed25519: создайте свой ключ (`python tools\sign_release.py keygen`), замените `UPDATE_SIGNING_PUBKEYS` в `core/constants.py` на свой открытый ключ и после сборки релиза подписывайте его командой `python tools\sign_release.py sign vX.Y.Z`. Без этого автообновление в форке будет отклонять ваши релизы.

---

## Карта модулей (куда идти при доработке)

| Задача | Файл |
|---|---|
| Добавить страну, язык, часовой пояс или сменить репозиторий форка | `core/constants.py` |
| Поменять цвета, радиусы, шрифты, кнопки или карточки профилей | `core/ui_oled.py` |
| Добавить проверку нового AI-сервиса, сменить URL проверки IP или fallback смещения (`check_proxy_geo`) | `core/ip_checker.py` |
| Добавить флаг запуска Chrome или изменить патчинг `Preferences` / `Local State` | `core/chrome_engine.py` |
| Настроить список приложений `AI Guard` или защищённые процессы | `core/ai_guard.py` |
| Настроить сокетный `VPN Guard` (пул `DoHSession` 2 на сервер, постоянный `gateway_port`) или детектор VPN-клиентов | `core/win_net.py` |
| Изменить read-only аудит утечек или HKCU user-щит | `core/privacy_shield.py` |
| Доработать Сейфы, 30-дневную Корзину или DPAPI `.zip`/`.json` бэкапы | `core/vault_trash.py`, `core/backup_manager.py` |
| Изменить журнал событий или анонимизацию отчётов | `core/event_log.py` |
| Изменить главное окно, меню или диалоги | `hub.py` |

---

## Готовые промпты для вашего ИИ-агента

Просто откройте папку проекта в своём ИИ-агенте (он автоматически прочитает `AGENTS.md` / `CLAUDE.md` / `.cursorrules`) и напишите, например:

- **Добавить свой AI-сервис в шапку:**
  > «Прочитай AGENTS.md. Добавь проверку доступности и TTFB для DeepSeek (https://chat.deepseek.com) в `core/ip_checker.py` и бейдж в `hub.py`, напиши тест в `tests/test_hub.py` и прогони тесты.»
- **Поменять цветовую тему (например, на изумрудную или тёплую тёмную):**
  > «Прочитай AGENTS.md. Измени палитру акцентов в `core/ui_oled.py` (OLED_TOKENS) на тёплый янтарный акцент, сохранив `#000000` фон, и проверь тесты.»
- **Добавить своё десктопное приложение в AI Guard по умолчанию:**
  > «Прочитай AGENTS.md. Добавь `Windsurf.exe` в `DEFAULT_AI_GUARD_APPS` в `core/ai_guard.py` и проверь `python tests\test_hub.py`.»
- **Добавить свой флаг запуска Chrome:**
  > «Прочитай AGENTS.md. Добавь в `build_chrome_hardening_args` (`core/chrome_engine.py`) опциональный флаг и переключатель в меню `Опции ▾` в `hub.py`.»

---

## Правила для Pull Request

1. **Ноль внешних Python-зависимостей** — только стандартная библиотека Python 3.10+ и Win32 API.
2. **Все тесты зелёные:** `python tests\test_hub.py`, линтер `ruff check .` и GitHub Actions CI.
3. **Никаких личных данных** в коде, тестах и скриншотах (никаких email, IP, токенов и путей с именем пользователя).
4. **Окончания строк:** `.bat` — строго CRLF без BOM; `.ps1` с кириллицей — UTF-8 с BOM.
5. **Не трогать реальные профили Chrome, реестр и часовой пояс ОС в тестах** — только `tempfile.mkdtemp()`.
