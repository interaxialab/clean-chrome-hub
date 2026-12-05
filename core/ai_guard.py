import ctypes
import sys
import threading
import time
from ctypes import wintypes

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# Системные и VPN-процессы, которые НИКОГДА нельзя добавить в блок-лист
PROTECTED_PROCESSES = frozenset({
    'system', 'registry', 'smss.exe', 'csrss.exe', 'wininit.exe', 'services.exe',
    'lsass.exe', 'winlogon.exe', 'svchost.exe', 'dwm.exe', 'explorer.exe',
    'taskmgr.exe', 'cmd.exe', 'powershell.exe', 'conhost.exe', 'ctfmon.exe',
    'python.exe', 'pythonw.exe', 'chrome.exe', 'msedge.exe',
    # VPN-клиенты и службы туннелей
    'wireguard.exe', 'amneziavpn.exe', 'amneziawg.exe', 'hiddify.exe',
    'v2rayn.exe', 'v2ray.exe', 'xray.exe', 'sing-box.exe', 'clash.exe',
    'flclash.exe', 'mihomo.exe', 'nekoray.exe', 'nekobox.exe', 'openvpn.exe',
    'openvpn-gui.exe', 'cloudflare warp.exe', 'warp-svc.exe', 'outline.exe',
    'tailscaled.exe', 'tailscale-ipn.exe', 'zerotier-one_x64.exe', 'tun2socks.exe',
})

DEFAULT_AI_GUARD_APPS = {
    'Antigravity.exe': True,
    'ChatGPT.exe': True,
    'Claude.exe': True,
    'Gemini.exe': True,
    'Codex.exe': True,
    'Perplexity.exe': True,
    'Cursor.exe': False,
    'DeepSeek.exe': False,
}


if sys.platform == 'win32':
    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ('dwSize', wintypes.DWORD),
            ('cntUsage', wintypes.DWORD),
            ('th32ProcessID', wintypes.DWORD),
            ('th32DefaultHeapID', ctypes.c_size_t),
            ('th32ModuleID', wintypes.DWORD),
            ('cntThreads', wintypes.DWORD),
            ('th32ParentProcessID', wintypes.DWORD),
            ('pcPriClassBase', wintypes.LONG),
            ('dwFlags', wintypes.DWORD),
            ('szExeFile', wintypes.WCHAR * 260),
        ]


def sanitize_exe_name(name):
    s = (name or '').strip()
    if not s:
        return ''
    s = s.replace('\\', '/').split('/')[-1].strip()
    if not s:
        return ''
    if not s.lower().endswith('.exe'):
        s += '.exe'
    return s


def is_protected_process(exe_name):
    norm = sanitize_exe_name(exe_name).lower()
    return (not norm) or (norm in PROTECTED_PROCESSES)


def normalize_guard_apps(apps_dict):
    result = dict(DEFAULT_AI_GUARD_APPS)
    if isinstance(apps_dict, dict):
        for k, v in apps_dict.items():
            clean = sanitize_exe_name(k)
            if clean and not is_protected_process(clean):
                result[clean] = bool(v)
    return result


def snapshot_processes():
    """Сверхбыстрый снимок всех процессов Windows через CreateToolhelp32Snapshot (< 0.2 мс)."""
    if sys.platform != 'win32':
        return []
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    procs = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                procs.append((int(pe.th32ProcessID), pe.szExeFile))
                if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return procs


def terminate_pid(pid):
    if sys.platform != 'win32' or not pid:
        return False
    kernel32 = ctypes.windll.kernel32
    h = kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
    if not h:
        return False
    try:
        return bool(kernel32.TerminateProcess(h, 1))
    finally:
        kernel32.CloseHandle(h)


class AIAppGuard:
    """Фоновый Win32-наблюдатель (< 0.2 мс/проход): блокирует запуск отмеченных AI-программ
    при выключенном VPN, но не трогает уже открытые до включения защиты окна."""

    def __init__(self, is_vpn_safe_fn, on_blocked_fn=None, poll_interval=0.45):
        self.is_vpn_safe_fn = is_vpn_safe_fn
        self.on_blocked_fn = on_blocked_fn
        self.poll_interval = float(poll_interval)
        self._lock = threading.Lock()
        self._enabled = False
        self._apps = dict(DEFAULT_AI_GUARD_APPS)
        self._exempt_pids = set()
        self._last_alert_ts = {}
        self._stop = threading.Event()
        self._thread = None

    @property
    def enabled(self):
        with self._lock:
            return self._enabled

    def get_apps(self):
        with self._lock:
            return dict(self._apps)

    def set_apps(self, apps_dict):
        clean = normalize_guard_apps(apps_dict)
        with self._lock:
            self._apps = clean

    def set_enabled(self, enabled):
        flag = bool(enabled)
        preexisting = []
        if flag:
            # Запоминаем уже открытые процессы, чтобы не убить несохранённую работу
            cur_procs = snapshot_processes()
            with self._lock:
                watched = {k.lower() for k, v in self._apps.items() if v and not is_protected_process(k)}
                self._exempt_pids = {pid for pid, exe in cur_procs if exe.lower() in watched}
                preexisting = sorted({exe for pid, exe in cur_procs if pid in self._exempt_pids})
                self._enabled = True
        else:
            with self._lock:
                self._enabled = False
                self._exempt_pids.clear()
        return preexisting

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(self.poll_interval):
            with self._lock:
                if not self._enabled:
                    continue
                watched = {k.lower(): k for k, v in self._apps.items() if v and not is_protected_process(k)}
                exempt = set(self._exempt_pids)
            if not watched:
                continue
            try:
                if self.is_vpn_safe_fn():
                    continue
            except Exception:
                continue

            procs = snapshot_processes()
            alive_pids = {pid for pid, _ in procs}
            with self._lock:
                self._exempt_pids.intersection_update(alive_pids)

            for pid, exe in procs:
                exe_l = exe.lower()
                if exe_l in watched and pid not in exempt:
                    if terminate_pid(pid):
                        now = time.time()
                        last_t = self._last_alert_ts.get(exe_l, 0.0)
                        if now - last_t >= 2.0:
                            self._last_alert_ts[exe_l] = now
                            if self.on_blocked_fn:
                                try:
                                    self.on_blocked_fn(watched[exe_l], pid)
                                except Exception:
                                    pass
