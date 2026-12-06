"""Лёгкий локальный журнал событий + анонимизатор диагностических отчётов
для безопасной отправки в Telegram-чат или GitHub Issues (без утечки email и путей)."""

import json
import os
import re
import threading
import time

MAX_LOG_ENTRIES = 250

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
_WIN_USER_PATH_RE = re.compile(r'([A-Za-z]:\\Users\\)([^\\/\r\n]+)', re.IGNORECASE)


def anonymize_text(text):
    """Удаляет email-адреса и имя пользователя Windows из текста диагностики."""
    s = str(text or '')
    # Логин/пароль прокси в URL (scheme://user:pass@host) — до замены email, чтобы не оставить пароль
    s = re.sub(r'(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]*@', r'\1***:***@', s)
    s = _EMAIL_RE.sub('<email>', s)
    s = _WIN_USER_PATH_RE.sub(r'\1<USER>', s)
    cur_user = (os.environ.get('USERNAME') or '').strip()
    if cur_user and len(cur_user) >= 3:
        s = re.sub(re.escape(cur_user), '<USER>', s, flags=re.IGNORECASE)
    return s


class EventLog:
    """Кольцевой JSONL-журнал событий (%LOCALAPPDATA%\\CleanChromeHub\\events.log)."""

    def __init__(self, log_path, max_entries=MAX_LOG_ENTRIES):
        self.log_path = log_path
        self.max_entries = int(max_entries)
        # record() вызывается из GUI и фоновых потоков (AI Guard, VPN Guard): без блокировки
        # параллельные read-modify-write теряли записи или падали на общем .tmp файле.
        self._lock = threading.RLock()

    def record(self, category, message, level='info'):
        entry = {
            'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
            'level': level,
            'cat': category,
            'msg': anonymize_text(message),
        }
        with self._lock:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.log_path)), exist_ok=True)
                entries = self.read_recent(self.max_entries - 1)
                entries.append(entry)
                tmp = self.log_path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    for it in entries[-self.max_entries:]:
                        f.write(json.dumps(it, ensure_ascii=False) + '\n')
                os.replace(tmp, self.log_path)
            except Exception:
                pass
        return entry

    def read_recent(self, limit=100):
        if not self.log_path or not os.path.exists(self.log_path):
            return []
        rows = []
        try:
            with open(self.log_path, 'r', encoding='utf-8') as f:
                for ln in f:
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        obj = json.loads(ln)
                        if isinstance(obj, dict):
                            rows.append(obj)
                    except Exception:
                        pass
        except Exception:
            return []
        return rows[-limit:]

    def clear(self):
        with self._lock:
            try:
                if self.log_path and os.path.exists(self.log_path):
                    os.remove(self.log_path)
            except OSError:
                pass

    def format_text(self, limit=80):
        rows = self.read_recent(limit)
        if not rows:
            return 'Журнал событий пока пуст.'
        icons = {'info': '[i]', 'good': '[OK]', 'warn': '[!]', 'bad': '[ERR]'}
        lines = []
        for r in reversed(rows):
            ic = icons.get(r.get('level', 'info'), '[i]')
            lines.append(f"{r.get('ts', '')}  {ic:<5} [{r.get('cat', 'hub')}] {r.get('msg', '')}")
        return '\n'.join(lines)


def build_anonymous_support_report(app_version, chrome_version, ip_report, events_text):
    """Собирает чистую анонимизированную сводку для Telegram-чата или GitHub Issue."""
    raw = (
        f"=== ДИАГНОСТИКА «ЧИСТЫЙ ХРОМ» v.{app_version} (АНОНИМНО) ===\n"
        f"Chrome: v.{chrome_version or 'не найден'}\n\n"
        f"{ip_report or 'IP ещё не проверен.'}\n\n"
        f"=== ПОСЛЕДНИЕ СОБЫТИЯ ===\n"
        f"{events_text or 'нет'}\n"
    )
    return anonymize_text(raw)
