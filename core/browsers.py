"""Поддерживаемые браузеры на движке Chromium (V15-8): Google Chrome, Microsoft Edge, Brave.

Хаб работает с одним «активным» браузером за раз (cfg['browser_flavor']): от него зависят
поиск exe, папка User Data, имя процесса для Kill-Switch и lock-файл основного окна.
Сейфы помнят браузер, в котором созданы (vault_index.json -> 'browser').

Ungoogled Chromium намеренно не поддерживается: его процесс тоже называется chrome.exe,
и Kill-Switch / закрытие «по имени процесса» задели бы обычный Google Chrome пользователя."""
import os
import re

from core.constants import CHROME_CANDIDATES, LOCK_ALL, TEMP_DIR, USER_DATA_DIR

DEFAULT_BROWSER = 'chrome'


def _env_dirs(*names):
    out = []
    for n in names:
        v = os.environ.get(n, '')
        if v and v not in out:
            out.append(v)
    return out


def _program_dirs():
    return _env_dirs('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)')


def _local_app_data():
    return os.environ.get('LOCALAPPDATA', '')


def _candidates(rel_parts, exe, include_local=True):
    roots = _program_dirs() + ([_local_app_data()] if include_local and _local_app_data() else [])
    return [os.path.join(r, *rel_parts, exe) for r in roots]


BROWSER_FLAVORS = {
    'chrome': {
        'name': 'Google Chrome',
        'exe': 'chrome.exe',
        'candidates': lambda: list(CHROME_CANDIDATES) + _candidates(('Google', 'Chrome', 'Application'), 'chrome.exe'),
        'user_data': lambda: USER_DATA_DIR,
    },
    'edge': {
        'name': 'Microsoft Edge',
        'exe': 'msedge.exe',
        'candidates': lambda: _candidates(('Microsoft', 'Edge', 'Application'), 'msedge.exe'),
        'user_data': lambda: os.path.join(_local_app_data(), 'Microsoft', 'Edge', 'User Data'),
    },
    'brave': {
        'name': 'Brave',
        'exe': 'brave.exe',
        'candidates': lambda: _candidates(('BraveSoftware', 'Brave-Browser', 'Application'), 'brave.exe'),
        'user_data': lambda: os.path.join(_local_app_data(), 'BraveSoftware', 'Brave-Browser', 'User Data'),
    },
}
BROWSER_ORDER = ('chrome', 'edge', 'brave')

_EXE_NAME_RE = re.compile(r'^[a-z0-9_.-]{1,40}\.exe$')
_ACTIVE = [DEFAULT_BROWSER]


def normalize_browser_key(key):
    k = (key or '').strip().lower() if isinstance(key, str) else ''
    return k if k in BROWSER_FLAVORS else DEFAULT_BROWSER


def set_active_browser(key):
    _ACTIVE[0] = normalize_browser_key(key)
    return _ACTIVE[0]


def get_active_browser():
    return _ACTIVE[0]


def browser_name(key=None):
    return BROWSER_FLAVORS[normalize_browser_key(key or _ACTIVE[0])]['name']


def browser_exe_name(key=None):
    return BROWSER_FLAVORS[normalize_browser_key(key or _ACTIVE[0])]['exe']


def is_safe_exe_name(name):
    return isinstance(name, str) and bool(_EXE_NAME_RE.match(name.lower()))


def find_browser_exe(key=None):
    for p in BROWSER_FLAVORS[normalize_browser_key(key or _ACTIVE[0])]['candidates']():
        if p and os.path.isfile(p):
            return p
    return None


def browser_user_data_dir(key=None):
    return BROWSER_FLAVORS[normalize_browser_key(key or _ACTIVE[0])]['user_data']()


def installed_browsers():
    return [k for k in BROWSER_ORDER if find_browser_exe(k)]


def lock_all_path(key=None):
    """Lock основного окна браузера (режим 'all'): у Chrome — исторический путь, у других — свой."""
    k = normalize_browser_key(key or _ACTIVE[0])
    if k == 'chrome':
        return LOCK_ALL
    return os.path.join(TEMP_DIR, f'clean_chrome_tz_all_{k}.pid')


def all_lock_paths():
    return [lock_all_path(k) for k in BROWSER_ORDER]


def profile_meta_key(pdir, key=None):
    """Ключ profile_meta: у Chrome и Сейфов — без префикса (совместимость), у Edge/Brave — 'edge:Profile 1'."""
    k = normalize_browser_key(key or _ACTIVE[0])
    p = str(pdir or '')
    if k == 'chrome' or p.startswith('vault:'):
        return p
    return f'{k}:{p}'
