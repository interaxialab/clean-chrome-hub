import ctypes
import json
import os
import re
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
WM_CLOSE = 0x0010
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
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001
NIIF_WARNING = 0x00000002
NIIF_ERROR = 0x00000003
_NOTIFY_LEVELS = {'info': NIIF_INFO, 'warn': NIIF_WARNING, 'bad': NIIF_ERROR, 'error': NIIF_ERROR}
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


def _tray_apis():
    """Приватные WinDLL-экземпляры с корректными argtypes/restype (64-bit HANDLE/HINSTANCE
    не обрезаются до c_int, глобальный ctypes.windll не мутируется)."""
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    shell32 = ctypes.WinDLL('shell32', use_last_error=True)
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID,
    ]
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    return user32, kernel32, shell32


# V15-5: ключ профиля из командной строки / IPC — строгий белый список
_PROFILE_KEY_RE = re.compile(r'^(?:Default|Profile [0-9]{1,4}|vault:vault_[0-9a-f]{4,32})$')
_LNK_BAD_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

_SHORTCUT_PS = (
    "$ErrorActionPreference = 'Stop'; "
    "$lnk = Join-Path $env:CC_LNK_DIR $env:CC_LNK_NAME; "
    "$w = New-Object -ComObject WScript.Shell; "
    "$s = $w.CreateShortcut($lnk); "
    "$s.TargetPath = $env:CC_TARGET; "
    "$s.Arguments = $env:CC_ARGS; "
    "$s.WorkingDirectory = $env:CC_WORKDIR; "
    "$s.Description = $env:CC_DESC; "
    "if ($env:CC_ICON) { $s.IconLocation = $env:CC_ICON + ',0' }; "
    "$s.Save()"
)
_LAST_SHORTCUT_ERROR = ['']


def get_desktop_dir():
    """Папка «Рабочий стол» текущего пользователя (с учётом переноса в OneDrive) или ''."""
    if sys.platform != 'win32':
        return ''
    try:
        shell32 = ctypes.WinDLL('shell32', use_last_error=True)
        fn = shell32.SHGetFolderPathW
        fn.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR]
        fn.restype = ctypes.c_long
        buf = ctypes.create_unicode_buffer(520)
        if fn(None, 0x0010, None, 0, buf) == 0 and buf.value and os.path.isdir(buf.value):  # CSIDL_DESKTOPDIRECTORY
            return buf.value
    except Exception:
        pass
    return ''


def is_valid_profile_key(key):
    """True для 'Default', 'Profile N' и 'vault:vault_<hex>' (ключи списка профилей Хаба)."""
    return isinstance(key, str) and len(key) <= 80 and bool(_PROFILE_KEY_RE.match(key))


def sanitize_shortcut_name(title, max_len=80):
    """Имя .lnk без запрещённых символов Windows, управляющих символов и хвостовых точек/пробелов."""
    t = _LNK_BAD_CHARS_RE.sub(' ', str(title or ''))
    t = ' '.join(t.split()).strip(' .')
    if len(t) > max_len:
        t = t[:max_len].rstrip(' .')
    return t or 'Профиль'


def build_profile_shortcut_spec(profile_key, title, hub_py_path, pythonw_path, icon_path='', desktop_dir=''):
    """Параметры ярлыка «Чистый хром — <профиль>.lnk», запускающего Хаб с --profile <ключ>."""
    if not is_valid_profile_key(profile_key):
        raise ValueError(f'Недопустимый ключ профиля: {profile_key!r}')
    hub_py = os.path.abspath(hub_py_path)
    return {
        'CC_LNK_DIR': desktop_dir or '',
        'CC_LNK_NAME': sanitize_shortcut_name(f'Чистый хром — {title or profile_key}') + '.lnk',
        'CC_TARGET': pythonw_path,
        'CC_ARGS': f'"{hub_py}" --profile "{profile_key}"',
        'CC_WORKDIR': os.path.dirname(hub_py),
        'CC_DESC': f'Чистый хром: открыть профиль {profile_key}',
        'CC_ICON': icon_path if (icon_path and os.path.exists(icon_path)) else '',
    }


def create_profile_desktop_shortcut(spec, timeout=20):
    """Создаёт .lnk через WScript.Shell. Все пути и аргументы идут через переменные окружения
    процесса PowerShell, а не конкатенацией в команду (нет риска инъекции). Возвращает путь или ''.

    Папка ярлыка — spec['CC_LNK_DIR'] или Рабочий стол (get_desktop_dir); итог проверяется по файлу,
    а не по выводу PowerShell (в службах/CI без консоли stdout ненадёжен)."""
    _LAST_SHORTCUT_ERROR[0] = ''
    if sys.platform != 'win32':
        return ''
    spec = dict(spec or {})
    lnk_dir = spec.get('CC_LNK_DIR') or get_desktop_dir()
    if not lnk_dir or not os.path.isdir(lnk_dir):
        _LAST_SHORTCUT_ERROR[0] = 'Папка Рабочего стола не найдена'
        return ''
    spec['CC_LNK_DIR'] = lnk_dir
    lnk_path = os.path.join(lnk_dir, spec.get('CC_LNK_NAME') or '')
    # WshShortcut.Save() не умеет имена вне ANSI-кодировки системы (кириллица на английской Windows):
    # сохраняем под ASCII-именем и переименовываем средствами Python (Unicode API)
    tmp_path = os.path.join(lnk_dir, f'cc_shortcut_{os.getpid()}_{int(time.time() * 1000)}.lnk')
    spec['CC_LNK_NAME'] = os.path.basename(tmp_path)
    env = dict(os.environ)
    env.update({k: str(v or '') for k, v in spec.items()})
    try:
        r = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', _SHORTCUT_PS],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=0x08000000,
        )
    except Exception as e:
        _LAST_SHORTCUT_ERROR[0] = str(e)
        return ''
    if r.returncode != 0 or not os.path.exists(tmp_path):
        _LAST_SHORTCUT_ERROR[0] = f'rc={r.returncode} ' + (r.stderr or b'').decode('utf-8', 'ignore')[-500:]
        return ''
    try:
        os.replace(tmp_path, lnk_path)
    except OSError as e:
        _LAST_SHORTCUT_ERROR[0] = str(e)
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return ''
    return lnk_path


def clip_tray_text(text, limit):
    """Обрезает текст под буфер NOTIFYICONDATAW (WCHAR[limit+1] с нулём в конце), добавляя «…»."""
    t = str(text or '').replace('\r', '').strip()
    if limit <= 0:
        return ''
    if len(t) <= limit:
        return t
    return t[:limit - 1].rstrip() + '…'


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
        self._apis = None

    def start(self):
        if sys.platform != 'win32' or self._running:
            return False
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def _make_nid(self, hwnd, flags=0):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = flags
        return nid

    def stop(self):
        self._running = False
        hwnd = self._hwnd
        if sys.platform == 'win32' and hwnd and self._apis:
            try:
                # WM_CLOSE -> DefWindowProc -> DestroyWindow -> WM_DESTROY -> PostQuitMessage:
                # окно, класс и иконка освобождаются в потоке трея (finally в _run_loop).
                self._apis[0].PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass

    def update_tooltip(self, tooltip):
        self.tooltip = (tooltip or 'Чистый хром')[:120]
        if sys.platform != 'win32' or not self._hwnd or not self._apis:
            return
        try:
            nid = self._make_nid(self._hwnd, NIF_TIP)
            nid.szTip = self.tooltip
            self._apis[2].Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    def notify(self, title, message, level='info'):
        """V15-4: всплывающее уведомление Windows от значка трея (виден и при свёрнутом Хабе).

        level: 'info' | 'warn' | 'bad'. Возвращает False, если трей не запущен или вызов не удался."""
        if sys.platform != 'win32' or not self._running or not self._hwnd or not self._apis:
            return False
        try:
            nid = self._make_nid(self._hwnd, NIF_INFO)
            nid.szInfoTitle = clip_tray_text(title, 63)
            nid.szInfo = clip_tray_text(message, 255) or ' '
            nid.dwInfoFlags = _NOTIFY_LEVELS.get(level, NIIF_INFO)
            return bool(self._apis[2].Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
        except Exception:
            return False

    def _add_icon(self, hwnd):
        nid = self._make_nid(hwnd, NIF_MESSAGE | NIF_ICON | NIF_TIP)
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = self.tooltip
        return bool(self._apis[2].Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))

    def _run_loop(self):
        hwnd = None
        hinst = None
        cls_name = ''
        icon_from_file = False
        try:
            self._apis = _tray_apis()
            user32, kernel32, shell32 = self._apis
            hinst = kernel32.GetModuleHandleW(None)
            cls_name = f'CleanChromeTray_{os.getpid()}_{int(time.time() * 1000)}'
            # После перезапуска explorer.exe значок нужно добавить заново
            taskbar_created = user32.RegisterWindowMessageW('TaskbarCreated')

            def wnd_proc(hwnd_, msg, wparam, lparam):
                try:
                    if msg == WM_TRAYICON:
                        if lparam == WM_LBUTTONDBLCLK:
                            if self.on_open:
                                self.on_open()
                            return 0
                        if lparam == WM_RBUTTONUP:
                            self._show_menu(hwnd_)
                            return 0
                    elif taskbar_created and msg == taskbar_created:
                        self._add_icon(hwnd_)
                        return 0
                    elif msg == WM_DESTROY:
                        user32.PostQuitMessage(0)
                        return 0
                except Exception:
                    pass
                return user32.DefWindowProcW(hwnd_, msg, wparam, lparam)

            self._wndproc_ref = WNDPROCTYPE(wnd_proc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            if not user32.RegisterClassW(ctypes.byref(wc)):
                return

            hwnd = user32.CreateWindowExW(0, cls_name, 'CleanChromeTray', 0, 0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                return
            self._hwnd = hwnd

            hicon = None
            if self.icon_path and os.path.exists(self.icon_path):
                hicon = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
                icon_from_file = bool(hicon)
            if not hicon:
                hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION (общий, не освобождается)
            self._hicon = hicon
            self._add_icon(hwnd)

            msg = wintypes.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            pass
        finally:
            self._running = False
            apis = self._apis
            if apis:
                user32, _k32, shell32 = apis
                if hwnd:
                    try:
                        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._make_nid(hwnd)))
                    except Exception:
                        pass
                    try:
                        user32.DestroyWindow(hwnd)  # no-op, если окно уже уничтожено через WM_CLOSE
                    except Exception:
                        pass
                if icon_from_file and self._hicon:
                    try:
                        user32.DestroyIcon(self._hicon)
                    except Exception:
                        pass
                if cls_name and hinst:
                    try:
                        user32.UnregisterClassW(cls_name, hinst)
                    except Exception:
                        pass
            self._hwnd = None
            self._hicon = None

    def _show_menu(self, hwnd):
        user32 = self._apis[0] if self._apis else None
        if user32 is None:
            return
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


# ---------------------------------------------------------------------------------------
# v1.7 (#23): исключение окон Хаба из захвата экрана и (#26) диалоги на мониторе главного окна
# ---------------------------------------------------------------------------------------
WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011  # Windows 10 2004+; на старых сборках вызов вернёт ошибку
MONITOR_DEFAULTTONEAREST = 0x00000002


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ('cbSize', wintypes.DWORD),
        ('rcMonitor', wintypes.RECT),
        ('rcWork', wintypes.RECT),
        ('dwFlags', wintypes.DWORD),
    ]


_DISPLAY_USER32 = None


def _display_user32():
    """Приватный user32 для SetWindowDisplayAffinity / MonitorFromWindow (глобальный windll не трогаем)."""
    global _DISPLAY_USER32
    if sys.platform != 'win32':
        return None
    if _DISPLAY_USER32 is None:
        u32 = ctypes.WinDLL('user32', use_last_error=True)
        u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.MonitorFromWindow.restype = wintypes.HMONITOR
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL
        _DISPLAY_USER32 = u32
    return _DISPLAY_USER32


def set_window_capture_exclusion(hwnd, enabled, user32=None):
    """Исключает окно из скриншотов, записи экрана и демонстрации в звонках (WDA_EXCLUDEFROMCAPTURE).

    Возвращает (ok, код_ошибки). На Windows старше 10 2004 или для чужого окна ОС вернёт ошибку —
    функция не падает, вызывающий пишет понятное сообщение в журнал."""
    u32 = user32 if user32 is not None else _display_user32()
    if u32 is None or not hwnd:
        return False, 0
    affinity = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
    try:
        ok = bool(u32.SetWindowDisplayAffinity(hwnd, affinity))
    except Exception:
        return False, 0
    if ok:
        return True, 0
    try:
        return False, int(ctypes.get_last_error())
    except Exception:
        return False, 0


def get_monitor_work_area(hwnd, user32=None):
    """Рабочая область (без панели задач) монитора, на котором окно: (left, top, right, bottom) или None."""
    u32 = user32 if user32 is not None else _display_user32()
    if u32 is None or not hwnd:
        return None
    try:
        hmon = u32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return None
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return None
        rc = info.rcWork
        return (int(rc.left), int(rc.top), int(rc.right), int(rc.bottom))
    except Exception:
        return None


def centered_dialog_position(parent_rect, child_size, work_area=None):
    """Позиция (x, y) диалога по центру родителя, прижатая к рабочей области его монитора.

    parent_rect=(x, y, w, h), child_size=(w, h), work_area=(left, top, right, bottom) или None.
    Окно не уезжает за край экрана и не прячется под панель задач."""
    px, py, pw, ph = (int(v) for v in parent_rect)
    cw, ch = (max(1, int(v)) for v in child_size)
    x = px + (pw - cw) // 2
    y = py + (ph - ch) // 2
    if work_area:
        left, top, right, bottom = (int(v) for v in work_area)
        x = max(left, min(x, right - cw))
        y = max(top, min(y, bottom - ch))
    return x, y
