import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

# Соответствие ISO-2 -> Windows Nation GeoID (GetUserGeoID / SetUserGeoID, GEOCLASS_NATION = 16)
# Изменение GeoID меняет только регион ОС и НЕ трогает язык интерфейса Windows.
ISO_TO_WIN_GEOID = {
    'JP': 122, 'US': 244, 'GB': 242, 'NL': 176, 'DE': 94, 'FR': 84, 'SG': 215,
    'FI': 77, 'CA': 39, 'CH': 223, 'SE': 221, 'NO': 177, 'AT': 14, 'PL': 191,
    'CZ': 75, 'SK': 143, 'ES': 217, 'IT': 118, 'IE': 68, 'PT': 193, 'BE': 21,
    'LU': 147, 'DK': 61, 'EE': 233, 'LV': 140, 'LT': 141, 'RO': 200, 'BG': 35,
    'HU': 109, 'GR': 98, 'CY': 59, 'HR': 108, 'RS': 271, 'MD': 152, 'SI': 212,
    'MT': 163, 'LI': 145, 'NG': 175, 'IS': 110, 'TR': 235, 'KR': 134, 'TW': 237,
    'HK': 104, 'AU': 12, 'NZ': 183, 'IN': 113, 'AE': 224, 'IL': 117, 'BR': 32,
    'MX': 166, 'AR': 11, 'CL': 46, 'UA': 241, 'KZ': 137, 'GE': 88, 'AM': 7,
    'ZA': 209, 'VN': 251, 'TH': 227, 'MY': 167, 'ID': 111, 'PH': 201, 'RU': 203,
    'BY': 29, 'CN': 45,
}
WIN_GEOID_TO_ISO = {v: k for k, v in ISO_TO_WIN_GEOID.items()}

GEOCLASS_NATION = 16
CREATE_NO_WINDOW = 0x08000000


def get_user_geoid():
    if sys.platform != 'win32':
        return None
    try:
        geoid = int(ctypes.windll.kernel32.GetUserGeoID(GEOCLASS_NATION))
        return geoid if geoid > 0 else None
    except Exception:
        return None


def set_user_geoid(geoid):
    if sys.platform != 'win32' or not geoid:
        return False
    try:
        return bool(ctypes.windll.kernel32.SetUserGeoID(int(geoid)))
    except Exception:
        return False


def country_to_win_geoid(country_code):
    return ISO_TO_WIN_GEOID.get((country_code or '').strip().upper())


def geoid_to_country(geoid):
    return WIN_GEOID_TO_ISO.get(geoid, '')


def get_current_tz():
    try:
        return subprocess.check_output(
            ['tzutil', '/g'], stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).decode('utf-8', 'ignore').strip()
    except Exception:
        return ''


def set_current_tz(tz_name):
    if not tz_name:
        return False
    try:
        res = subprocess.run(['tzutil', '/s', tz_name], creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0
    except Exception:
        return False


def write_recovery_state(recovery_path, home_tz, target_tz, home_geoid=None, target_geoid=None):
    payload = {
        'active': True,
        'home_tz': home_tz or '',
        'target_tz': target_tz or '',
        'home_geoid': home_geoid,
        'target_geoid': target_geoid,
        'ts': time.time(),
    }
    try:
        os.makedirs(os.path.dirname(recovery_path), exist_ok=True)
        tmp = recovery_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, recovery_path)
        return True
    except Exception:
        return False


def clear_recovery_state(recovery_path):
    try:
        if os.path.exists(recovery_path):
            os.remove(recovery_path)
    except OSError:
        pass


def recover_after_crash(recovery_path, watcher_alive_fn=None):
    """Если ПК выключился при открытом Chrome, возвращает родной часовой пояс и GeoID.
    Уважает ручную смену пояса пользователем: откатывает только если ОС осталась на target_tz."""
    if not os.path.exists(recovery_path):
        return {'recovered': False, 'tz_restored': False, 'geo_restored': False}
    if watcher_alive_fn and watcher_alive_fn():
        return {'recovered': False, 'tz_restored': False, 'geo_restored': False}
    try:
        with open(recovery_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        clear_recovery_state(recovery_path)
        return {'recovered': False, 'tz_restored': False, 'geo_restored': False}

    tz_restored = False
    geo_restored = False
    if isinstance(data, dict) and data.get('active'):
        home_tz = data.get('home_tz') or ''
        target_tz = data.get('target_tz') or ''
        cur_tz = get_current_tz()
        if home_tz and cur_tz and cur_tz.lower() == target_tz.lower() and cur_tz.lower() != home_tz.lower():
            tz_restored = set_current_tz(home_tz)

        home_geo = data.get('home_geoid')
        target_geo = data.get('target_geoid')
        cur_geo = get_user_geoid()
        if home_geo and cur_geo and cur_geo == target_geo and cur_geo != home_geo:
            geo_restored = set_user_geoid(home_geo)

    clear_recovery_state(recovery_path)
    return {'recovered': tz_restored or geo_restored, 'tz_restored': tz_restored, 'geo_restored': geo_restored}


# === Нативный системный трей Windows (Shell_NotifyIconW, 0 внешних зависимостей) ===
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080
MF_STRING = 0x0000
MF_SEPARATOR = 0x0800


if sys.platform == 'win32':
    LRESULT = ctypes.c_ssize_t
    WNDPROCTYPE = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ('style', wintypes.UINT),
            ('lpfnWndProc', WNDPROCTYPE),
            ('cbClsExtra', ctypes.c_int),
            ('cbWndExtra', ctypes.c_int),
            ('hInstance', wintypes.HINSTANCE),
            ('hIcon', wintypes.HICON),
            ('hCursor', wintypes.HANDLE),
            ('hbrBackground', wintypes.HBRUSH),
            ('lpszMenuName', wintypes.LPCWSTR),
            ('lpszClassName', wintypes.LPCWSTR),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ('cbSize', wintypes.DWORD),
            ('hWnd', wintypes.HWND),
            ('uID', wintypes.UINT),
            ('uFlags', wintypes.UINT),
            ('uCallbackMessage', wintypes.UINT),
            ('hIcon', wintypes.HICON),
            ('szTip', wintypes.WCHAR * 128),
            ('dwState', wintypes.DWORD),
            ('dwStateMask', wintypes.DWORD),
            ('szInfo', wintypes.WCHAR * 256),
            ('uVersion', wintypes.UINT),
            ('szInfoTitle', wintypes.WCHAR * 64),
            ('dwInfoFlags', wintypes.DWORD),
        ]


class Win32TrayIcon:
    """Лёгкий значок в системном трее Windows без сторонних библиотек."""

    def __init__(self, icon_path, tooltip, menu_items_fn, on_open):
        self.icon_path = icon_path
        self.tooltip = (tooltip or 'Чистый хром')[:120]
        self.menu_items_fn = menu_items_fn
        self.on_open = on_open
        self._hwnd = None
        self._hicon = None
        self._thread = None
        self._running = False
        self._wndproc_ref = None

    def start(self):
        if sys.platform != 'win32' or self._running:
            return False
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._running = False
        if sys.platform == 'win32' and self._hwnd:
            try:
                nid = NOTIFYICONDATAW()
                nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid.hWnd = self._hwnd
                nid.uID = 1
                ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                ctypes.windll.user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)
            except Exception:
                pass
            self._hwnd = None

    def update_tooltip(self, tooltip):
        self.tooltip = (tooltip or 'Чистый хром')[:120]
        if sys.platform != 'win32' or not self._hwnd:
            return
        try:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            nid.uFlags = NIF_TIP
            nid.szTip = self.tooltip
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    def _run_loop(self):
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            shell32 = ctypes.windll.shell32

            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = LRESULT

            hinst = kernel32.GetModuleHandleW(None)
            cls_name = f'CleanChromeTray_{os.getpid()}_{int(time.time() * 1000)}'

            def wnd_proc(hwnd, msg, wparam, lparam):
                if msg == WM_TRAYICON:
                    if lparam == WM_LBUTTONDBLCLK:
                        if self.on_open:
                            self.on_open()
                        return 0
                    if lparam == WM_RBUTTONUP:
                        self._show_menu(hwnd)
                        return 0
                elif msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = WNDPROCTYPE(wnd_proc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            user32.RegisterClassW(ctypes.byref(wc))

            hwnd = user32.CreateWindowExW(0, cls_name, 'CleanChromeTray', 0, 0, 0, 0, 0, 0, 0, hinst, None)
            if not hwnd:
                return
            self._hwnd = hwnd

            hicon = None
            if self.icon_path and os.path.exists(self.icon_path):
                hicon = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if not hicon:
                hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
            self._hicon = hicon

            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAYICON
            nid.hIcon = hicon
            nid.szTip = self.tooltip
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

            msg = wintypes.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            pass
        finally:
            self._running = False

    def _show_menu(self, hwnd):
        user32 = ctypes.windll.user32
        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            items = self.menu_items_fn() if self.menu_items_fn else []
            callbacks = {}
            cmd_id = 1001
            for item in items:
                if item is None:
                    user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                else:
                    label, cb = item
                    user32.AppendMenuW(hmenu, MF_STRING, cmd_id, str(label))
                    callbacks[cmd_id] = cb
                    cmd_id += 1
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            selected = user32.TrackPopupMenu(
                hmenu,
                TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RETURNCMD | TPM_NONOTIFY,
                pt.x, pt.y, 0, hwnd, None
            )
            if selected in callbacks and callbacks[selected]:
                callbacks[selected]()
        except Exception:
            pass
        finally:
            user32.DestroyMenu(hmenu)
