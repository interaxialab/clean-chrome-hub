"""Движок Google Chrome: поиск exe/версии, анти-слив флаги, патчинг Local State и Preferences,
профили, очистка гео-следов, нормализация per-profile прокси и встроенный Kill-Switch watcher."""

import ctypes
import glob
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from ctypes import wintypes

from core.ai_guard import DEFAULT_AI_GUARD_APPS, normalize_guard_apps
from core.browsers import (
    all_lock_paths,
    browser_exe_name,
    find_browser_exe,
    normalize_browser_key,
)
from core.constants import (
    BLOCKED_AI_COUNTRIES,
    CONFIG_PATH,
    COUNTRY_PROFILES,
    DEFAULT_DOH_TEMPLATE,
    DEFAULT_SAFE_COUNTRY,
    GEO_HARDEN_DISABLE_FEATURES,
    GLIC_DISABLE,
    GLIC_FEATURES,
    IANA_TO_WINDOWS_TZ,
    KILL_EVENT_PATH,
    LEGACY_LOCK_ALL,
    LEGACY_LOCK_PID,
    LOCK_PID,
    PROFILE_SOFT_DIRS,
    PROFILE_SOFT_FILES,
    PROFILE_TRACE_DIRS,
    PROFILE_TRACE_FILES,
    TEMP_DIR,
    USER_DATA_DIR,
    WATCH_PY,
)
from core.kill_switch import KS_BLIND, KS_WATCHING, is_ipv4
from core.win_proc import get_chrome_pids


_PROXY_RE = re.compile(
    r'^(?P<scheme>socks5h?|socks4|http|https)://'
    r'(?P<host>\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)'
    r':(?P<port>\d{1,5})/?$',
    re.IGNORECASE,
)


def normalize_proxy_url(raw):
    """Нормализует прокси профиля (socks5://, http://, https:// или host:port) или возвращает ''.

    Строгий формат scheme://host:port: Chrome игнорирует логин/пароль в --proxy-server, а символы
    вроде ';' или ',' меняют синтаксис правил прокси (вплоть до тихого отката на DIRECT)."""
    s = (raw or '').strip()
    if not s:
        return ''
    if any(ch.isspace() for ch in s):
        raise ValueError('Адрес прокси не должен содержать пробелы.')
    if '://' not in s:
        s = 'http://' + s
    if '@' in s:
        raise ValueError('Chrome не поддерживает логин/пароль в адресе прокси. Используйте локальный клиент (v2rayN, Clash и т.п.) без авторизации.')
    m = _PROXY_RE.match(s)
    if not m:
        raise ValueError('Некорректный формат прокси. Примеры: socks5://127.0.0.1:10808 или http://127.0.0.1:7890')
    port = int(m.group('port'))
    if not 1 <= port <= 65535:
        raise ValueError('Порт прокси должен быть в диапазоне 1–65535.')
    scheme = m.group('scheme').lower()
    if scheme == 'socks5h':
        scheme = 'socks5'  # Chrome всегда резолвит DNS на стороне SOCKS5-сервера
    return f"{scheme}://{m.group('host')}:{port}"


def parse_proxy_spec(raw):
    """V15-2: разбирает прокси профиля, в том числе с логином и паролем (scheme://user:pass@host:port).

    Возвращает {'scheme', 'host', 'port', 'username', 'password', 'base_url'} или None для пустой строки.
    base_url — чистый scheme://host:port (как у normalize_proxy_url). Логин/пароль можно писать в
    URL-кодировке (%40 для @). SOCKS4 логин/пароль не поддерживает — ValueError."""
    from urllib.parse import unquote

    s = (raw or '').strip()
    if not s:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ch in ';,' for ch in s):
        raise ValueError('Адрес прокси не должен содержать пробелы, управляющие символы, «;» или «,».')
    scheme_part, sep, rest = s.partition('://')
    if not sep:
        scheme_part, rest = 'http', s
    username = password = ''
    if '@' in rest:
        cred, _, hostpart = rest.rpartition('@')
        if ':' not in cred:
            raise ValueError('Логин и пароль прокси указываются как логин:пароль@хост:порт.')
        u_raw, _, p_raw = cred.partition(':')
        username, password = unquote(u_raw), unquote(p_raw)
        if not username:
            raise ValueError('Пустой логин прокси.')
        if len(username.encode('utf-8')) > 255 or len(password.encode('utf-8')) > 255:
            raise ValueError('Логин и пароль прокси — не длиннее 255 байт.')
        if any(ord(ch) < 32 for ch in username + password):
            raise ValueError('Логин или пароль прокси содержит управляющие символы.')
        rest = hostpart
    base_url = normalize_proxy_url(f'{scheme_part}://{rest}')
    m = _PROXY_RE.match(base_url)
    scheme = m.group('scheme').lower()
    if username and scheme == 'socks4':
        raise ValueError('SOCKS4 не поддерживает логин и пароль. Используйте socks5:// или http://.')
    return {
        'scheme': scheme,
        'host': m.group('host'),
        'port': int(m.group('port')),
        'username': username,
        'password': password,
        'base_url': base_url,
    }


def host_resolver_rules_for_proxy(proxy_url):
    """L3: правила --host-resolver-rules, запрещающие Chrome локальный DNS при работе через прокси.

    MAP * ~NOTFOUND применяется и к IP-литералам, поэтому хост самого прокси обязательно
    в EXCLUDE (иначе Chrome не достучится даже до 127.0.0.1 и потеряет сеть — проверено headless).
    SOCKS4 резолвит имена локально — для него правила сломали бы всё, возвращаем ''.
    IPv6-литерал прокси — синтаксис EXCLUDE не проверен, правила не добавляем (как раньше)."""
    m = _PROXY_RE.match((proxy_url or '').strip())
    if not m:
        return ''
    scheme = m.group('scheme').lower()
    if scheme not in ('http', 'https', 'socks5', 'socks5h'):
        return ''
    host = m.group('host')
    if host.startswith('['):
        return ''
    excl = ['localhost']
    if host.lower() != 'localhost':
        excl.append(host)
    return 'MAP * ~NOTFOUND , ' + ' , '.join(f'EXCLUDE {h}' for h in excl)


def build_proxy_launch_args(proxy_url):
    """Флаги прокси для запуска Chrome: --proxy-server, loopback через прокси и (L3) запрет локального DNS."""
    px = (proxy_url or '').strip()
    if not px:
        return []
    args = [f'--proxy-server={px}', '--proxy-bypass-list=<-loopback>']
    rules = host_resolver_rules_for_proxy(px)
    if rules:
        args.append(f'--host-resolver-rules={rules}')
    return args


def _strip_proxy_scheme(v):
    v = (v or '').strip()
    return v.split('://', 1)[1] if '://' in v else v


def parse_windows_proxy_settings(raw):
    """L1: системный прокси Windows (Internet Settings) -> нормализованный URL для --proxy-server или ''.

    raw: {'enable': int, 'server': str, 'autoconfig': str}. Форматы ProxyServer:
    '127.0.0.1:10808' (один прокси на всё), 'http=h:p;https=h:p', 'socks=h:p'.
    PAC-скрипт (AutoConfigURL) имеет приоритет в Windows — его не угадываем, возвращаем ''."""
    if not isinstance(raw, dict) or not raw.get('enable'):
        return ''
    if (raw.get('autoconfig') or '').strip():
        return ''
    s = (raw.get('server') or '').strip()
    if not s:
        return ''
    if '=' not in s:
        cand = s if '://' in s else 'http://' + s
    else:
        entries = {}
        for part in s.split(';'):
            k, _, v = part.partition('=')
            k = k.strip().lower()
            v = v.strip()
            if k and v and k not in entries:
                entries[k] = v
        if entries.get('https'):
            cand = 'http://' + _strip_proxy_scheme(entries['https'])
        elif entries.get('http'):
            cand = 'http://' + _strip_proxy_scheme(entries['http'])
        elif entries.get('socks'):
            # socks5: имена резолвит сервер (без утечки DNS); чистый SOCKS4-сервер просто не ответит (fail-closed)
            cand = 'socks5://' + _strip_proxy_scheme(entries['socks'])
        else:
            return ''
    try:
        return normalize_proxy_url(cand)
    except ValueError:
        return ''


def proxy_dns_leak_warning(url):
    """Возвращает предупреждение о локальной утечке DNS для socks4:// или ''."""
    s = (url or '').strip().lower()
    if s.startswith('socks4://'):
        return (
            'Протокол SOCKS4 резолвит доменные имена (DNS) локально, мимо прокси — '
            'возможна утечка DNS-запросов вашему провайдеру.\n'
            'Рекомендуется использовать socks5:// или http://.'
        )
    return ''


def launch_conflict(active_meta, effective_proxy, region=''):
    """Возвращает причину конфликта ('proxy' | 'region' | '') при запуске в уже открытом Chrome.

    Флаги --proxy-server и --lang/--accept-lang действуют на весь процесс Chrome (один User Data),
    поэтому открытие профиля с другим прокси или регионом без перезапуска молча унаследует параметры
    первого запуска. Отсутствие поля в lock-файле старой версии трактуется fail-closed."""
    if not active_meta:
        return ''
    if 'proxy' not in active_meta:
        return 'proxy'
    if (active_meta.get('proxy') or '').strip().lower() != (effective_proxy or '').strip().lower():
        return 'proxy'
    want_reg = (region or '').strip().upper()
    if want_reg:
        if 'region' not in active_meta:
            return 'region'
        cur_reg = (active_meta.get('region') or '').strip().upper()
        if cur_reg != want_reg:
            return 'region'
    return ''


def proxy_conflict(active_meta, effective_proxy):
    """True, если уже запущенный Хабом Chrome работает с другим прокси."""
    return launch_conflict(active_meta, effective_proxy, region='') == 'proxy'


def _read_kill_switch_module():
    """Код core/kill_switch.py для встраивания в watcher (он работает отдельным файлом в %TEMP%)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kill_switch.py')
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


_WATCHER_TEMPLATE = r'''import ctypes, glob, json, os, re, shutil, subprocess, sys, threading, time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM_CB, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

CREATE_NO_WINDOW = 0x08000000

# __KILL_SWITCH_MODULE__

def pid_alive(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)
    finally:
        kernel32.CloseHandle(h)

def get_exe(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(512)
        sz = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value
        return ''
    finally:
        kernel32.CloseHandle(h)

def get_iso_browser_pids(token='AI_Isolated_Session'):
    safe_tok = re.sub(r'[^A-Za-z0-9_-]', '', token or 'AI_Isolated_Session') or 'AI_Isolated_Session'
    try:
        out = subprocess.check_output(
            ['powershell', '-NoProfile', '-Command',
             f"Get-CimInstance Win32_Process -Filter \"Name='{BROWSER_EXE}'\" | Where-Object {{ $_.CommandLine -like '*{safe_tok}*' -and $_.CommandLine -notlike '*--type=*' }} | Select-Object -ExpandProperty ProcessId"],
            stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).decode('utf-8', 'ignore')
        return {int(x) for x in out.split() if x.strip().isdigit()}
    except Exception:
        return set()

def has_visible_chrome(target_pids=None):
    found = []
    def cb(hwnd, lp):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == 'Chrome_WidgetWin_1':
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if target_pids is not None:
                    if pid.value in target_pids:
                        found.append(pid.value)
                else:
                    if get_exe(pid.value).lower().endswith('\\' + BROWSER_EXE):
                        found.append(pid.value)
        return True
    user32.EnumWindows(ENUM_CB(cb), 0)
    return bool(found)

def kill_all_chrome():
    subprocess.run(
        ['taskkill', '/F', '/IM', BROWSER_EXE, '/T'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
    )

def has_any_chrome_process():
    try:
        out = subprocess.check_output(
            ['tasklist', '/FI', f'IMAGENAME eq {BROWSER_EXE}', '/NH'],
            stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).decode('utf-8', 'ignore').lower()
        return BROWSER_EXE in out
    except Exception:
        return False

def has_pending_update(chrome_exe_path):
    try:
        app_dir = os.path.dirname(chrome_exe_path or '')
        return bool(chrome_exe_path) and any(
            os.path.exists(os.path.join(app_dir, n)) for n in ('new_' + BROWSER_EXE, 'new_chrome.exe')
        )
    except Exception:
        return False

def write_kill_event(path, payload):
    if not path:
        return
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass

def _expand_lock_paths(paths, exclude=''):
    out = []
    excl = os.path.normcase(os.path.abspath(exclude)) if exclude else ''
    for p in paths or ():
        if not p:
            continue
        cands = glob.glob(p) if any(ch in p for ch in '*?') else [p]
        for c in cands:
            if excl and os.path.normcase(os.path.abspath(c)) == excl:
                continue
            if c not in out:
                out.append(c)
    return out

def peer_lock_alive(paths, exclude=''):
    for p in _expand_lock_paths(paths, exclude):
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding='utf-8') as pf:
                first = pf.readline().strip()
            if first.isdigit() and pid_alive(int(first)):
                return True
        except Exception:
            pass
    return False

job_path = sys.argv[1]
with open(job_path, 'r', encoding='utf-8') as jf:
    job = json.load(jf)

mode = job['mode']
orig_tz = job['orig_tz']
target_tz = job.get('target_tz', '')
orig_geoid = job.get('orig_geoid')
target_geoid = job.get('target_geoid')
recovery_path = job.get('recovery_path', '')
chrome_exe = job['chrome_exe']
# V15-8: Chrome / Edge / Brave — имя процесса берём из пути exe (строгий белый список символов)
BROWSER_EXE = os.path.basename(chrome_exe or '').lower()
if not re.match(r'^[a-z0-9_.-]{1,40}\.exe$', BROWSER_EXE):
    BROWSER_EXE = 'chrome.exe'
clean_dir = job.get('clean_dir', '')
watch_dir_token = job.get('watch_dir_token') or 'AI_Isolated_Session'
chrome_args = job.get('chrome_args', [])
proxy = (job.get('proxy') or '').strip()
kill_switch = bool(job.get('kill_switch', True))
expected_ip = (job.get('expected_ip') or '').strip()
expected_country = (job.get('expected_country') or '').strip().upper()
poll_interval = float(job.get('poll_interval', 2.0))
kill_event_path = job.get('kill_event_path', '')
ks_state_path = job.get('ks_state_path', '')
my_lock = job['my_lock']
peer_locks = job.get('peer_locks', [])

def _restore_tz_and_geo(force=False):
    if orig_tz:
        try:
            cur_tz = subprocess.check_output(['tzutil', '/g'], stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW).decode('utf-8', 'ignore').strip()
        except Exception:
            cur_tz = ''
        if force or not target_tz or cur_tz.lower() == target_tz.lower():
            subprocess.run(['tzutil', '/s', orig_tz], creationflags=CREATE_NO_WINDOW)
    if orig_geoid:
        try:
            cur_geo = int(kernel32.GetUserGeoID(16))
            if force or not target_geoid or cur_geo == int(target_geoid):
                kernel32.SetUserGeoID(int(orig_geoid))
        except Exception:
            pass
    if recovery_path and os.path.exists(recovery_path):
        try:
            os.remove(recovery_path)
        except OSError:
            pass

if ks_state_path and os.path.exists(ks_state_path):
    try:
        os.remove(ks_state_path)  # остался от аварийно завершённого watcher
    except OSError:
        pass

lock_meta = {
    'pid': os.getpid(),
    'mode': mode,
    'orig_tz': orig_tz,
    'target_tz': target_tz,
    'expected_ip': expected_ip,
    'expected_country': expected_country,
    'kill_switch': kill_switch,
    'proxy': job.get('proxy', ''),
    'region': (job.get('region') or '').strip().upper(),
    'token': watch_dir_token,
}
with open(my_lock, 'w', encoding='utf-8') as f:
    f.write(f"{os.getpid()}\n{json.dumps(lock_meta, ensure_ascii=False)}\n")

stop_event = threading.Event()
killed_by_ks = [False]

def on_ip_changed(new_ip, new_loc):
    killed_by_ks[0] = True
    kill_all_chrome()
    _restore_tz_and_geo(force=True)
    write_kill_event(kill_event_path, {
        'reason': 'ip_changed',
        'old_ip': expected_ip,
        'new_ip': new_ip,
        'old_country': expected_country,
        'new_country': new_loc,
        'ts': time.time(),
    })
    stop_event.set()

if kill_switch and is_ipv4(expected_ip):
    ks_monitor = KillSwitchMonitor(
        expected_ip,
        probe_first=lambda: probe_first_ip(timeout=2, proxy=proxy),
        probe_all=lambda: probe_ip_sources(timeout=2, proxy=proxy),
        on_state=lambda state: write_state_file(ks_state_path, state),
    )
    threading.Thread(
        target=run_kill_switch, args=(ks_monitor, stop_event, poll_interval, on_ip_changed), daemon=True
    ).start()

proc = None
try:
    proc = subprocess.Popen([chrome_exe] + chrome_args)
    target_pids = {proc.pid} if mode == 'pid' else None
    seen_window = False
    for i in range(120):
        if stop_event.is_set():
            break
        if mode == 'pid' and proc.poll() is not None:
            extra = get_iso_browser_pids(watch_dir_token)
            if extra:
                target_pids = extra
            elif i > 16:
                break
        elif mode == 'all' and proc.poll() is not None and i > 16:
            break
        if has_visible_chrome(target_pids):
            seen_window = True
            break
        stop_event.wait(0.25)

    if seen_window and not stop_event.is_set():
        closed_streak = 0
        while not stop_event.is_set():
            if stop_event.wait(1.0):
                break
            if mode == 'pid' and proc.poll() is not None and not get_iso_browser_pids(watch_dir_token):
                break
            if has_visible_chrome(target_pids):
                closed_streak = 0
            else:
                closed_streak += 1
                # При автообновлении Chrome ("Перезапустить для обновления") окна исчезают на 3–6 сек,
                # пока new_chrome.exe заменяет chrome.exe: держим пояс и Kill-Switch до 10 сек.
                if mode == 'all' and (has_pending_update(chrome_exe) or has_any_chrome_process()):
                    max_streak = 10
                else:
                    max_streak = 2
                if closed_streak >= max_streak:
                    break
finally:
    stop_event.set()
    if killed_by_ks[0] or not peer_lock_alive(peer_locks, exclude=my_lock):
        _restore_tz_and_geo(force=killed_by_ks[0])
    for fp in (my_lock, job_path, ks_state_path):
        try:
            if fp and os.path.exists(fp):
                os.remove(fp)
        except OSError:
            pass
    if clean_dir:
        time.sleep(0.8)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                pass
        def_d = os.path.join(clean_dir, 'Default')
        for rel in ('Cookies', os.path.join('Network', 'Cookies')):
            fp = os.path.join(def_d, rel)
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass
        for rel in ('Session Storage', 'Local Storage', 'IndexedDB', 'WebStorage'):
            dp = os.path.join(def_d, rel)
            if os.path.isdir(dp):
                shutil.rmtree(dp, ignore_errors=True)
'''
WATCHER_SOURCE = _WATCHER_TEMPLATE.replace('# __KILL_SWITCH_MODULE__', _read_kill_switch_module())

_WIN_TZ_CACHE = None


def country_code_to_chrome_id(cc):
    cc = (cc or '').strip().upper()
    if len(cc) == 2 and cc.isalpha():
        return (ord(cc[0]) << 8) | ord(cc[1])
    return (ord('J') << 8) | ord('P')


def get_country_display_name(cc):
    cc = (cc or '').strip().upper()
    prof = COUNTRY_PROFILES.get(cc)
    if prof:
        return prof['name']
    return cc if cc and cc != '?' else 'Неизвестно'


def list_windows_timezones():
    global _WIN_TZ_CACHE
    if _WIN_TZ_CACHE is not None:
        return _WIN_TZ_CACHE
    valid_ids = set()
    offset_map = {}
    try:
        out = subprocess.check_output(
            ['tzutil', '/l'], stderr=subprocess.DEVNULL, creationflags=0x08000000
        ).decode('utf-8', 'ignore')
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        i = 0
        while i + 1 < len(lines):
            disp = lines[i]
            tz_id = lines[i + 1]
            if disp.startswith('(UTC'):
                valid_ids.add(tz_id)
                m = re.match(r'^\(UTC([+-])(\d{2}):(\d{2})\)', disp)
                if m:
                    sign = 1 if m.group(1) == '+' else -1
                    mins = sign * (int(m.group(2)) * 60 + int(m.group(3)))
                    offset_map.setdefault(mins, tz_id)
                elif disp.startswith('(UTC)'):
                    offset_map.setdefault(0, tz_id)
                i += 2
            else:
                i += 1
    except Exception:
        pass
    _WIN_TZ_CACHE = (valid_ids, offset_map)
    return _WIN_TZ_CACHE


def resolve_windows_tz(iana_tz=None, country_code=None, utc_offset=None, valid_tz_ids=None, offset_map=None):
    if valid_tz_ids is None or offset_map is None:
        cached_ids, cached_offsets = list_windows_timezones()
        if valid_tz_ids is None:
            valid_tz_ids = cached_ids
        if offset_map is None:
            offset_map = cached_offsets

    def _is_ok(tz_id):
        if not tz_id:
            return False
        if not valid_tz_ids:
            return True
        return tz_id in valid_tz_ids

    iana_s = (iana_tz or '').strip()
    if iana_s:
        cand = IANA_TO_WINDOWS_TZ.get(iana_s)
        if _is_ok(cand):
            return cand

    cc = (country_code or '').strip().upper()
    prof = COUNTRY_PROFILES.get(cc)
    if prof and _is_ok(prof.get('default_tz')):
        return prof['default_tz']

    if isinstance(utc_offset, (int, float)):
        mins = int(round(utc_offset / 60.0))
        cand = offset_map.get(mins)
        if _is_ok(cand):
            return cand

    if _is_ok('UTC'):
        return 'UTC'
    return prof['default_tz'] if prof else 'UTC'


def build_region_config(country_code='JP', iana_tz=None, utc_offset=None, city=None):
    cc = (country_code or '').strip().upper()
    if len(cc) != 2 or not cc.isalpha():
        cc = DEFAULT_SAFE_COUNTRY
    prof = COUNTRY_PROFILES.get(cc, {})
    lang = prof.get('lang', 'en-US')
    accept_lang = prof.get('accept_lang', 'en-US,en')
    win_tz = resolve_windows_tz(iana_tz=iana_tz, country_code=cc, utc_offset=utc_offset)
    return {
        'country': cc,
        'country_lower': cc.lower(),
        'name': prof.get('name', cc),
        'city': (city or '').strip(),
        'chrome_country_id': country_code_to_chrome_id(cc),
        'lang': lang,
        'accept_lang': accept_lang,
        'iana_tz': (iana_tz or '').strip(),
        'win_tz': win_tz,
    }


def resolve_launch_region(mode, ip_state=None, proxy_geo=None):
    """Вычисляет целевой регион запуска (region_cfg, is_fallback).

    Приоритет:
    1. Ручной выбор региона (mode != 'AUTO') всегда главнее.
    2. В режиме AUTO при наличии proxy_geo (пользовательский прокси профиля) регион берётся из него
       (страны из BLOCKED_AI_COUNTRIES -> DEFAULT_SAFE_COUNTRY).
    3. Иначе в режиме AUTO регион берётся из системного ip_state (или DEFAULT_SAFE_COUNTRY)."""
    m = (mode or 'AUTO').strip().upper()
    if m and m != 'AUTO':
        return build_region_config(m), False
    if proxy_geo is not None:
        cc = (proxy_geo.get('country') or '').strip().upper()
        if len(cc) == 2 and cc.isalpha() and cc not in BLOCKED_AI_COUNTRIES:
            return build_region_config(
                cc,
                iana_tz=proxy_geo.get('iana_tz'),
                utc_offset=proxy_geo.get('utc_offset'),
                city=proxy_geo.get('city'),
            ), False
        return build_region_config(DEFAULT_SAFE_COUNTRY), True
    if ip_state:
        cc = (ip_state.get('ipinfo_country') or '').strip().upper()
        if len(cc) == 2 and cc.isalpha() and cc not in BLOCKED_AI_COUNTRIES:
            return build_region_config(
                cc,
                iana_tz=ip_state.get('iana_tz'),
                utc_offset=ip_state.get('utc_offset'),
                city=ip_state.get('city'),
            ), False
    return build_region_config(DEFAULT_SAFE_COUNTRY), True


_BOOL_CONFIG_KEYS = (
    'sync_win_geoid', 'kill_switch', 'vpn_guard', 'ai_guard_enabled',
    'glic_enabled', 'chrome_doh', 'block_speech_api', 'seasonal_theme', 'mask_ip_ui',
    'exclude_from_capture', 'auto_update_check',
)
_TZ_ID_RE = re.compile(r'^[A-Za-z0-9 ()+.,_-]{1,64}$')


def _coerce_bool(val, default):
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ('1', 'true', 'yes', 'on', 'да'):
            return True
        if low in ('0', 'false', 'no', 'off', 'нет', ''):
            return False
    return default


def sanitize_app_config(cfg, defaults=None):
    """Приводит типы значений конфигурации (config.json / импорт настроек) к ожидаемым.

    Защищает от строк вроде "false" (truthy в Python — защита считалась бы включённой/выключенной
    наоборот), мусорных GeoID и некорректных имён часовых поясов из импортированных файлов."""
    base = dict(defaults or {})
    out = dict(cfg or {})
    for k in _BOOL_CONFIG_KEYS:
        if k in out:
            out[k] = _coerce_bool(out[k], bool(base.get(k, True)))
    tz = out.get('home_tz')
    if not isinstance(tz, str) or (tz and not _TZ_ID_RE.match(tz)):
        out['home_tz'] = ''
    geo = out.get('home_geoid')
    if isinstance(geo, bool) or not isinstance(geo, (int, type(None))):
        try:
            geo = int(str(geo).strip())
        except (TypeError, ValueError):
            geo = None
    out['home_geoid'] = geo if isinstance(geo, int) and 0 < geo < 1_000_000 else None
    gw_port = out.get('gateway_port', 0)
    if isinstance(gw_port, bool):
        gw_port = 0
    elif not isinstance(gw_port, int):
        try:
            gw_port = int(str(gw_port).strip())
        except (TypeError, ValueError):
            gw_port = 0
    out['gateway_port'] = gw_port if 1024 <= gw_port <= 65535 else 0
    rm = out.get('region_mode')
    if not isinstance(rm, str) or not (rm == 'AUTO' or (len(rm) == 2 and rm.isalpha())):
        out['region_mode'] = 'AUTO'
    else:
        out['region_mode'] = rm.upper() if rm != 'AUTO' else rm
    pm = out.get('profile_meta')
    if not isinstance(pm, dict):
        pm = {}
    out['profile_meta'] = {str(k): dict(v) for k, v in pm.items() if isinstance(v, dict)}
    out['ai_guard_apps'] = normalize_guard_apps(out.get('ai_guard_apps'))
    out['browser_flavor'] = normalize_browser_key(out.get('browser_flavor'))
    return out


def _read_config_dict(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('config.json: ожидался объект')
    return data


def load_app_config(config_path=CONFIG_PATH, report=None):
    """Настройки Хаба. Если config.json не читается, берёт предыдущую версию из .bak.

    report (dict) получает 'problem': 'restored' — взята копия .bak, 'reset' — копии нет, настройки сброшены.
    Нечитаемый файл сохраняется рядом как config.json.corrupt."""
    defaults = {
        'home_tz': '',
        'home_geoid': None,
        'sync_win_geoid': True,
        'kill_switch': True,
        'vpn_guard': True,
        'gateway_port': 0,
        'ai_guard_enabled': False,
        'ai_guard_apps': dict(DEFAULT_AI_GUARD_APPS),
        'region_mode': 'AUTO',
        'glic_enabled': True,
        'chrome_doh': True,
        'block_speech_api': True,
        'seasonal_theme': True,
        'mask_ip_ui': False,
        'exclude_from_capture': False,
        'auto_update_check': True,
        'browser_flavor': 'chrome',
        'profile_meta': {},
    }
    if not os.path.exists(config_path):
        return defaults
    problem = ''
    data = {}
    try:
        data = _read_config_dict(config_path)
    except (OSError, ValueError):
        try:
            shutil.copyfile(config_path, config_path + '.corrupt')
        except OSError:
            pass
        try:
            data = _read_config_dict(config_path + '.bak')
            problem = 'restored'
        except (OSError, ValueError):
            problem = 'reset'
    if report is not None:
        report['problem'] = problem
    return sanitize_app_config({**defaults, **data}, defaults)


def save_app_config(cfg, config_path=CONFIG_PATH):
    """Атомарно сохраняет настройки, прежнюю исправную версию оставляет в .bak. False — записать не удалось."""
    try:
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        tmp = config_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())  # без этого сбой питания может оставить файл из нулей
    except (OSError, TypeError, ValueError):
        return False
    try:
        _read_config_dict(config_path)  # повреждённый файл не должен вытеснить исправную копию
        shutil.copyfile(config_path, config_path + '.bak.tmp')
        os.replace(config_path + '.bak.tmp', config_path + '.bak')
    except (OSError, ValueError):
        pass
    try:
        os.replace(tmp, config_path)
    except OSError:
        return False
    return True


def find_chrome(browser=None):
    """exe активного браузера (Chrome / Edge / Brave, V15-8) или указанного browser."""
    return find_browser_exe(browser)


def get_chrome_version(chrome_exe, local_state_data=None):
    ls = local_state_data if isinstance(local_state_data, dict) else {}
    if chrome_exe:
        app_dir = os.path.dirname(chrome_exe)
        vers = [x for x in os.listdir(app_dir) if re.match(r'^\d+\.\d+\.\d+\.\d+$', x)] if os.path.isdir(app_dir) else []
        if vers:
            return sorted(vers, key=lambda s: [int(t) for t in s.split('.')])[-1]
    return (ls.get('variations_permanent_consistency_country') or ['136.0.0.0'])[0]


def has_pending_chrome_update(chrome_exe=None):
    exe = chrome_exe or find_chrome()
    if not exe:
        return False
    app_dir = os.path.dirname(exe)
    names = {'new_' + os.path.basename(exe).lower(), 'new_chrome.exe'}
    return any(os.path.exists(os.path.join(app_dir, n)) for n in names)


_CACHED_CHROME_UA = None


def get_chrome_user_agent(chrome_exe=None):
    global _CACHED_CHROME_UA
    if chrome_exe is None and _CACHED_CHROME_UA:
        return _CACHED_CHROME_UA
    exe = chrome_exe or find_chrome()
    ver = get_chrome_version(exe, {}) if exe else '136.0.0.0'
    major = ver.split('.')[0] if ver and ver.split('.')[0].isdigit() else '136'
    ua = f'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36'
    if chrome_exe is None:
        _CACHED_CHROME_UA = ua
    return ua


def pid_alive(pid):
    kernel32 = ctypes.windll.kernel32
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)
    finally:
        kernel32.CloseHandle(h)


def read_lock_info(lock_path):
    if not os.path.exists(lock_path):
        return None
    try:
        with open(lock_path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        if not lines or not lines[0].strip().isdigit():
            return None
        pid = int(lines[0].strip())
        if not pid_alive(pid):
            return None
        if len(lines) > 1 and lines[1].strip().startswith('{'):
            meta = json.loads(lines[1].strip())
            if isinstance(meta, dict):
                meta['pid'] = pid
                return meta
        return {'pid': pid}
    except Exception:
        return None


def lock_alive(lock_path):
    return read_lock_info(lock_path) is not None


PID_LOCK_PREFIX = 'clean_chrome_tz_pid_'


def pid_lock_glob(temp_dir=TEMP_DIR):
    return os.path.join(temp_dir, PID_LOCK_PREFIX + '*.pid')


def make_pid_lock_path(token, temp_dir=TEMP_DIR):
    """Уникальный lock-файл для каждого watcher в режиме 'pid' (Сейф / изолированная сессия).

    Раньше все Сейфы делили один clean_chrome_tz_pid.pid: закрытие второго Сейфа удаляло lock
    первого и возвращало родной часовой пояс, пока первый Сейф ещё был открыт под VPN."""
    safe = re.sub(r'[^A-Za-z0-9_-]', '', token or '')[:40] or 'session'
    return os.path.join(temp_dir, f'{PID_LOCK_PREFIX}{safe}_{uuid.uuid4().hex[:8]}.pid')


def list_pid_lock_paths(temp_dir=TEMP_DIR):
    paths = sorted(glob.glob(pid_lock_glob(temp_dir)))
    for legacy in (LOCK_PID, LEGACY_LOCK_PID):
        if legacy not in paths:
            paths.append(legacy)
    return paths


def read_active_pid_locks(temp_dir=TEMP_DIR):
    out = []
    for p in list_pid_lock_paths(temp_dir):
        meta = read_lock_info(p)
        if meta:
            meta['lock_path'] = p
            out.append(meta)
    return out


def browsers_with_other_timezone(target_tz, skip_lock='', skip_token=''):
    """Открытые Хабом браузеры, которым запуск сменит часовой пояс (в Windows он один на всех).

    skip_lock / skip_token — браузер, который сейчас запускается или перезапускается."""
    metas = [read_lock_info(p) for p in all_lock_paths() if p != skip_lock]
    metas += [m for m in read_active_pid_locks() if not skip_token or m.get('token') != skip_token]
    return [m for m in metas if m and m.get('target_tz') and m['target_tz'] != target_tz]


def kill_switch_state_path(lock_path):
    """Файл состояния слежения рядом с lock-файлом watcher (не попадает под pid_lock_glob)."""
    return os.path.splitext(lock_path)[0] + '.ks'


def read_kill_switch_state(lock_paths=None):
    """Что на самом деле делает Kill-Switch в открытых Хабом браузерах (худшее состояние из всех).

    'idle' — браузеров нет; 'watching' — следит; 'blind' — узлы проверки IP не отвечают;
    'unarmed' — браузер открыт без слежения (не был известен исходный IP или защиту включили позже)."""
    paths = lock_paths if lock_paths is not None else all_lock_paths() + list_pid_lock_paths()
    states = set()
    for lp in paths:
        meta = read_lock_info(lp)
        if not meta or 'kill_switch' not in meta:
            continue
        if not meta.get('kill_switch') or not is_ipv4(meta.get('expected_ip')):
            states.add('unarmed')
            continue
        try:
            with open(kill_switch_state_path(lp), 'r', encoding='utf-8') as f:
                blind = json.load(f).get('state') == KS_BLIND
        except (OSError, ValueError, AttributeError):
            blind = False
        states.add(KS_BLIND if blind else KS_WATCHING)
    for st in (KS_BLIND, 'unarmed', KS_WATCHING):
        if st in states:
            return st
    return 'idle'


def any_watcher_alive():
    if any(lock_alive(p) for p in all_lock_paths() + [LEGACY_LOCK_ALL]):
        return True
    return bool(read_active_pid_locks())


def collect_tz_status_snapshot(home_tz=''):
    """Чистая функция сбора статуса пояса ОС и активных watcher'ов (вызывается в фоновом потоке)."""
    tz = get_current_tz()
    meta_all = None
    for lp in all_lock_paths():
        meta_all = read_lock_info(lp)
        if meta_all:
            break
    pid_metas = read_active_pid_locks()
    meta_pid = pid_metas[0] if pid_metas else None
    leg_all = lock_alive(LEGACY_LOCK_ALL)
    watcher_alive = bool(meta_all or leg_all or pid_metas)

    eff_home = (home_tz or '').strip()
    inferred_home = ''
    if not eff_home and tz and not watcher_alive:
        eff_home = tz
        inferred_home = tz

    extra = []
    if meta_all or leg_all:
        if meta_all and meta_all.get('kill_switch') and meta_all.get('expected_ip'):
            extra.append(f"Kill-Switch: {meta_all['expected_ip']}")
        else:
            extra.append('основной Chrome')
    if meta_pid:
        if meta_pid.get('kill_switch') and meta_pid.get('expected_ip'):
            extra.append(f"Инкогнито KS: {meta_pid['expected_ip']}")
        else:
            extra.append('изолированная сессия')

    home_part = f" | Родной: {eff_home}" if eff_home else ''
    note = (' [' + ', '.join(extra) + ']') if extra else ''
    return {
        'tz': tz,
        'home_tz': eff_home,
        'inferred_home_tz': inferred_home,
        'watcher_alive': watcher_alive,
        'extra': extra,
        'label_text': f'Пояс ОС: {tz}{home_part}{note}',
        'pending_chrome_update': has_pending_chrome_update(),
    }


def get_current_tz():
    try:
        return subprocess.check_output(['tzutil', '/g'], creationflags=0x08000000).decode('utf-8', 'ignore').strip()
    except Exception:
        return ''


def set_tz(tz_name):
    if not tz_name:
        return
    subprocess.run(['tzutil', '/s', tz_name], creationflags=0x08000000)


def get_running_chrome_pids(exclude_iso=True, match_token=None, exe_name=None):
    """Мгновенный поиск процессов браузера (по умолчанию активного) через нативный Win32 (< 3 мс)."""
    exe = exe_name or browser_exe_name()
    try:
        if match_token:
            return get_chrome_pids(include_substrings=(match_token,), exe_name=exe)
        if exclude_iso:
            return get_chrome_pids(exclude_substrings=('ai_isolated_session', 'cleanchromehub\\vaults'), exe_name=exe)
        return get_chrome_pids(exe_name=exe)
    except Exception:
        return []


def kill_pids(pids):
    if not pids:
        return
    args = ['taskkill', '/F']
    for p in pids:
        args.extend(['/PID', str(p)])
    subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    time.sleep(1.5)


def kill_all_chrome_processes(exe_name=None):
    """Закрывает все процессы активного браузера (Kill-Switch / перезапуск под новый регион)."""
    subprocess.run(
        ['taskkill', '/F', '/IM', exe_name or browser_exe_name(), '/T'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000
    )


def list_profile_dirs(user_data_dir=USER_DATA_DIR):
    if not os.path.isdir(user_data_dir):
        return []
    dirs = [
        x for x in os.listdir(user_data_dir)
        if os.path.isdir(os.path.join(user_data_dir, x)) and (x == 'Default' or x.startswith('Profile '))
    ]
    def sort_key(name):
        m = re.match(r'^Profile (\d+)$', name)
        if name == 'Default':
            return (0, 0, '')
        if m:
            return (1, int(m.group(1)), '')
        return (2, 0, name)
    return sorted(dirs, key=sort_key)


def next_free_profile_dir(user_data_dir=USER_DATA_DIR):
    used = set(list_profile_dirs(user_data_dir))
    ls_path = os.path.join(user_data_dir, 'Local State')
    if os.path.exists(ls_path):
        try:
            with open(ls_path, 'r', encoding='utf-8') as f:
                ls = json.load(f)
            used.update(ls.get('profile', {}).get('info_cache', {}).keys())
        except Exception:
            pass
    max_num = 0
    for name in used:
        m = re.match(r'^Profile (\d+)$', name)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f'Profile {max_num + 1}'


def create_new_profile_dir(display_name, user_data_dir=USER_DATA_DIR, region=None, update_local_state=True):
    os.makedirs(user_data_dir, exist_ok=True)
    pdir = next_free_profile_dir(user_data_dir)
    clean_name = (display_name or '').strip() or pdir
    full_dir = os.path.join(user_data_dir, pdir)
    os.makedirs(full_dir, exist_ok=True)

    prefs = {'profile': {'name': clean_name}}
    patch_prefs_dict(prefs, region=region)
    with open(os.path.join(full_dir, 'Preferences'), 'w', encoding='utf-8') as f:
        json.dump(prefs, f, ensure_ascii=False)

    if update_local_state:
        ls_path = os.path.join(user_data_dir, 'Local State')
        try:
            if os.path.exists(ls_path):
                with open(ls_path, 'r', encoding='utf-8') as f:
                    ls = json.load(f)
            else:
                ls = {}
            cache = ls.setdefault('profile', {}).setdefault('info_cache', {})
            cache[pdir] = {
                'name': clean_name,
                'user_name': '',
                'is_using_default_name': False,
                'active_time': time.time(),
            }
            # Атомарно: обрыв записи Local State стёр бы список ВСЕХ профилей Chrome
            _atomic_write_json(ls_path, ls)
        except Exception:
            pass

    return {'dir': pdir, 'email': '(без аккаунта)', 'name': clean_name}


def load_profiles(user_data_dir=USER_DATA_DIR):
    ls_path = os.path.join(user_data_dir, 'Local State')
    cache = {}
    if os.path.exists(ls_path):
        try:
            with open(ls_path, 'r', encoding='utf-8') as f:
                ls = json.load(f)
            cache = ls.get('profile', {}).get('info_cache', {}) or {}
        except Exception:
            cache = {}

    # Chrome помнит в Local State и удалённые профили. Их не показываем: открытие пустышки заняло бы
    # папку, из-за чего профиль нельзя было бы вернуть из Корзины
    all_dirs = {d for d in cache if os.path.isdir(os.path.join(user_data_dir, d))} | set(list_profile_dirs(user_data_dir))
    rows = []
    for pdir in all_dirs:
        info = cache.get(pdir) or {}
        email = (info.get('user_name') or '').strip()
        name = (info.get('gaia_name') or info.get('name') or '').strip()
        pref_p = os.path.join(user_data_dir, pdir, 'Preferences')
        if (not email or not name) and os.path.exists(pref_p):
            try:
                with open(pref_p, 'r', encoding='utf-8') as f:
                    pr = json.load(f)
                if not email:
                    accts = pr.get('account_info') or []
                    if accts:
                        email = ', '.join(a.get('email', '') for a in accts if a.get('email'))
                if not name:
                    name = (pr.get('profile', {}).get('name') or '').strip()
            except Exception:
                pass
        rows.append({'dir': pdir, 'email': email or '(без аккаунта)', 'name': name or pdir})
    def sort_key(r):
        m = re.match(r'^Profile (\d+)$', r['dir'])
        if r['dir'] == 'Default':
            return (0, 0, '')
        if m:
            return (1, int(m.group(1)), '')
        return (2, 0, r['dir'])
    return sorted(rows, key=sort_key)


def _atomic_write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def build_chrome_hardening_args(reg, enable_glic=True, block_quic=False, block_speech_api=True):
    """Единый набор анти-слив флагов запуска Chrome (WebRTC 3x, WinRT Geo, Speech TTS, QUIC)."""
    args = [
        f"--lang={reg['lang']}",
        f"--accept-lang={reg['accept_lang']}",
        '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
        '--enforce-webrtc-ip-permission-check',
        '--disable-background-mode',
    ]
    if block_speech_api:
        args.append('--disable-speech-api')
    if block_quic:
        args.append('--disable-quic')
    else:
        args.append('--enable-quic')

    disable_feats = [GEO_HARDEN_DISABLE_FEATURES]
    if enable_glic:
        args.append(f'--enable-features={GLIC_FEATURES}')
        disable_feats.append(GLIC_DISABLE)
    args.append('--disable-features=' + ','.join(disable_feats))
    return args


def patch_prefs_dict(p, region=None):
    reg = region or build_region_config('JP')
    cc_up = (reg.get('country') or 'JP').upper()
    p['countryid_at_install'] = reg['chrome_country_id']
    intl = p.setdefault('intl', {})
    intl['selected_languages'] = reg['accept_lang']
    intl['accept_languages'] = reg['accept_lang']
    acc_vals = p.get('account_values')
    if isinstance(acc_vals, dict):
        acc_intl = acc_vals.setdefault('intl', {})
        if isinstance(acc_intl, dict):
            acc_intl['selected_languages'] = reg['accept_lang']
            acc_intl['accept_languages'] = reg['accept_lang']

    # Выравниваем словари орфографии и список языков перевода под регион VPN (без утечки 'ru')
    if cc_up not in BLOCKED_AI_COUNTRIES:
        sc = p.setdefault('spellcheck', {})
        if isinstance(sc, dict):
            sc['dictionaries'] = [reg['lang']]
        tbl = p.get('translate_blocked_languages')
        if isinstance(tbl, list):
            cleaned_tbl = [x for x in tbl if str(x).lower() not in ('ru', 'ru-ru', 'be', 'be-by')]
            primary_lang = reg['lang'].split('-')[0].lower()
            if primary_lang and primary_lang not in [str(x).lower() for x in cleaned_tbl]:
                cleaned_tbl.insert(0, primary_lang)
            p['translate_blocked_languages'] = cleaned_tbl

    # Жёсткий запрет геолокации, датчиков, Bluetooth и перечисления локальных шрифтов + очистка исключений Allow
    prof_obj = p.setdefault('profile', {})
    cs = prof_obj.setdefault('default_content_setting_values', {})
    cs['geolocation'] = 2
    cs['sensors'] = 2
    cs['bluetooth_guard'] = 2
    cs['local_fonts'] = 2
    exc = prof_obj.get('content_settings', {}).get('exceptions', {})
    if isinstance(exc, dict) and isinstance(exc.get('geolocation'), dict):
        geo_exc = exc['geolocation']
        for site_key in list(geo_exc.keys()):
            entry = geo_exc.get(site_key)
            if isinstance(entry, dict) and entry.get('setting') == 1:
                del geo_exc[site_key]

    # Полный 3-ключевой блок WebRTC (STUN UDP, multiple_routes, nonproxied_udp)
    wr = p.setdefault('webrtc', {})
    wr['ip_handling_policy'] = 'disable_non_proxied_udp'
    wr['multiple_routes_enabled'] = False
    wr['nonproxied_udp_enabled'] = False

    # Запрет спекулятивной предзагрузки DNS
    net = p.setdefault('net', {})
    if isinstance(net, dict):
        net['network_prediction_options'] = 2
    alt_err = p.setdefault('alternate_error_pages', {})
    if isinstance(alt_err, dict):
        alt_err['enabled'] = False

    # L7: рекламные API Privacy Sandbox (Topics, Protected Audience/FLEDGE, Ad measurement) — выкл
    ps = p.setdefault('privacy_sandbox', {})
    if isinstance(ps, dict):
        ps['apis_enabled_v2'] = False
        m1 = ps.setdefault('m1', {})
        if isinstance(m1, dict):
            m1['topics_enabled'] = False
            m1['fledge_enabled'] = False
            m1['ad_measurement_enabled'] = False

    dsp = p.get('default_search_provider_data', {})
    if isinstance(dsp.get('template_url_data'), dict):
        dsp['template_url_data']['send_x_geo_header'] = False
    if isinstance(dsp.get('mirrored_template_url_data'), dict):
        dsp['mirrored_template_url_data']['send_x_geo_header'] = False
    return p


def harden_user_data(
    chrome_exe, user_data_dir=USER_DATA_DIR, target_profile=None, region=None,
    doh_enabled=True, doh_template=DEFAULT_DOH_TEMPLATE,
):
    reg = region or build_region_config('JP')
    cc_low = reg['country_lower']
    ls_p = os.path.join(user_data_dir, 'Local State')
    if os.path.exists(ls_p):
        with open(ls_p, 'r', encoding='utf-8') as f:
            d = json.load(f)
    else:
        os.makedirs(user_data_dir, exist_ok=True)
        d = {}
    ver = get_chrome_version(chrome_exe, d) if chrome_exe else (
        (d.get('variations_permanent_consistency_country') or ['158.0.8127.37'])[0]
    )
    d['variations_country'] = cc_low
    d['variations_geo_level1'] = ''
    d['variations_permanent_consistency_country'] = [ver, cc_low]
    d.pop('variations_country_consistency_country', None)
    d['variations_safe_seed_permanent_consistency_country'] = cc_low
    d['variations_safe_seed_session_consistency_country'] = cc_low
    d['variations_safe_seed_locale'] = reg['lang']

    ls_intl = d.setdefault('intl', {})
    if isinstance(ls_intl, dict):
        ls_intl['app_locale'] = reg['lang']

    # Отключаем фоновый режим Chrome, чтобы браузер не висел и не ходил в сеть до VPN
    bg_mode = d.setdefault('background_mode', {})
    if isinstance(bg_mode, dict):
        bg_mode['enabled'] = False

    # Встроенный Secure DNS (DoH поверх HTTPS/443 внутри VPN в обход Windows SMHNR)
    if doh_enabled:
        d['dns_over_https'] = {'mode': 'secure', 'templates': doh_template or DEFAULT_DOH_TEMPLATE}
    elif isinstance(d.get('dns_over_https'), dict) and d['dns_over_https'].get('mode') == 'secure':
        d['dns_over_https'] = {'mode': 'automatic', 'templates': ''}

    _atomic_write_json(ls_p, d)

    dirs = [target_profile] if target_profile else list_profile_dirs(user_data_dir)
    for pdir in dirs:
        pr_dir = os.path.join(user_data_dir, pdir)
        os.makedirs(pr_dir, exist_ok=True)
        pr_p = os.path.join(pr_dir, 'Preferences')
        try:
            if os.path.exists(pr_p):
                with open(pr_p, 'r', encoding='utf-8') as f:
                    p = json.load(f)
            else:
                p = {}
            patch_prefs_dict(p, region=reg)
            _atomic_write_json(pr_p, p)
        except Exception:
            pass


def clean_profile_dir(pdir, mode='full'):
    removed = 0
    failed = 0
    if not os.path.isdir(pdir):
        return removed, failed
    files_to_clean = PROFILE_SOFT_FILES if mode == 'soft' else PROFILE_TRACE_FILES
    dirs_to_clean = PROFILE_SOFT_DIRS if mode == 'soft' else PROFILE_TRACE_DIRS
    for rel in files_to_clean:
        fp = os.path.join(pdir, rel)
        if os.path.exists(fp):
            try:
                os.remove(fp)
                removed += 1
            except OSError:
                failed += 1
    for rel in dirs_to_clean:
        dp = os.path.join(pdir, rel)
        if os.path.isdir(dp):
            had_err = [False]
            def on_err(func, path, exc_info):
                had_err[0] = True
            shutil.rmtree(dp, onerror=on_err)
            if had_err[0] and os.path.isdir(dp):
                failed += 1
            else:
                removed += 1
    return removed, failed



def write_watcher():
    with open(WATCH_PY, 'w', encoding='utf-8') as f:
        f.write(WATCHER_SOURCE)


def consume_kill_event(path=KILL_EVENT_PATH):
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        try:
            os.remove(path)
        except OSError:
            pass
        return data if isinstance(data, dict) else None
    except Exception:
        return None

