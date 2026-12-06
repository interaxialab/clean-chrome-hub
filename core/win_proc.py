"""Нативные Win32-утилиты: мгновенный поиск процессов Chrome (< 3 мс без PowerShell)
и блокировка второго экземпляра приложения (Single-Instance + разворот из трея)."""

import ctypes
import os
import sys
from ctypes import wintypes

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9


if sys.platform == 'win32':
    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ('dwSize', wintypes.DWORD),
            ('cntUsage', wintypes.DWORD),
            ('th32ProcessID', wintypes.DWORD),
            ('th32DefaultHeapID', ctypes.c_void_p),
            ('th32ModuleID', wintypes.DWORD),
            ('cntThreads', wintypes.DWORD),
            ('th32ParentProcessID', wintypes.DWORD),
            ('pcPriClassBase', ctypes.c_long),
            ('dwFlags', wintypes.DWORD),
            ('szExeFile', ctypes.c_wchar * 260),
        ]

    class PROCESS_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ('Reserved1', ctypes.c_void_p),
            ('PebBaseAddress', ctypes.c_void_p),
            ('Reserved2', ctypes.c_void_p * 2),
            ('UniqueProcessId', ctypes.c_void_p),
            ('Reserved3', ctypes.c_void_p),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ('Length', wintypes.USHORT),
            ('MaximumLength', wintypes.USHORT),
            ('Buffer', ctypes.c_void_p),
        ]


def _init_apis():
    if sys.platform != 'win32':
        return None, None
    # Приватные WinDLL-экземпляры, чтобы не конфликтовать с argtypes на глобальном ctypes.windll
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    nt = ctypes.WinDLL('ntdll')
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wintypes.BOOL
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.restype = wintypes.BOOL
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.ReadProcessMemory.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.ReadProcessMemory.restype = wintypes.BOOL
    nt.NtQueryInformationProcess.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
    ]
    nt.NtQueryInformationProcess.restype = ctypes.c_long
    return k32, nt


_K32, _NT = _init_apis()


def list_pids_by_name(exe_name='chrome.exe'):
    """Возвращает PID всех процессов с именем exe_name за < 1 мс."""
    if sys.platform != 'win32' or _K32 is None:
        return []
    target = (exe_name or '').lower()
    snap = _K32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    pids = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = _K32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            if (pe.szExeFile or '').lower() == target:
                pids.append(int(pe.th32ProcessID))
            ok = _K32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        _K32.CloseHandle(snap)
    return pids


def get_process_cmdline(pid):
    """Читает полную Unicode командную строку процесса напрямую из PEB через Win32 API."""
    if sys.platform != 'win32' or _K32 is None or _NT is None:
        return ''
    h = _K32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, int(pid))
    if not h:
        return ''
    try:
        pbi = PROCESS_BASIC_INFORMATION()
        ret_len = ctypes.c_ulong(0)
        st = _NT.NtQueryInformationProcess(h, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), ctypes.byref(ret_len))
        if st != 0 or not pbi.PebBaseAddress:
            return ''

        is_64 = (ctypes.sizeof(ctypes.c_void_p) == 8)
        proc_params_offset = 0x20 if is_64 else 0x10
        cmdline_offset = 0x70 if is_64 else 0x40

        proc_params_ptr = ctypes.c_void_p()
        read = ctypes.c_size_t(0)
        if not _K32.ReadProcessMemory(
            h, ctypes.c_void_p(pbi.PebBaseAddress + proc_params_offset),
            ctypes.byref(proc_params_ptr), ctypes.sizeof(proc_params_ptr), ctypes.byref(read),
        ) or not proc_params_ptr.value:
            return ''

        us = UNICODE_STRING()
        if not _K32.ReadProcessMemory(
            h, ctypes.c_void_p(proc_params_ptr.value + cmdline_offset),
            ctypes.byref(us), ctypes.sizeof(us), ctypes.byref(read),
        ) or not us.Buffer or us.Length == 0:
            return ''

        byte_len = min(int(us.Length), 65534)
        buf = ctypes.create_unicode_buffer(byte_len // 2 + 1)
        if not _K32.ReadProcessMemory(h, ctypes.c_void_p(us.Buffer), buf, byte_len, ctypes.byref(read)):
            return ''
        return buf.value
    except Exception:
        return ''
    finally:
        _K32.CloseHandle(h)


def get_chrome_pids(exclude_substrings=None, include_substrings=None, main_browser_only=False, exe_name='chrome.exe'):
    """Фильтрует запущенные процессы браузера (chrome.exe / msedge.exe / brave.exe) без PowerShell (< 3 мс)."""
    excl = tuple(s.lower() for s in (exclude_substrings or ()) if s)
    incl = tuple(s.lower() for s in (include_substrings or ()) if s)
    out = []
    for pid in list_pids_by_name(exe_name or 'chrome.exe'):
        cmd_l = (get_process_cmdline(pid) or '').lower()
        if main_browser_only and '--type=' in cmd_l:
            continue
        if excl and any(s in cmd_l for s in excl):
            continue
        if incl and not all(s in cmd_l for s in incl):
            continue
        out.append(pid)
    return out


def activate_existing_window(title_prefix='Чистый хром'):
    """Находит уже открытое (или свёрнутое в трей) окно Хаба и выводит на передний план."""
    if sys.platform != 'win32':
        return False
    user32 = ctypes.windll.user32
    found_hwnd = [0]
    pref_l = (title_prefix or '').lower()
    ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.lower().startswith(pref_l):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == 'TkTopLevel':
                found_hwnd[0] = hwnd
                return False
        return True

    try:
        user32.EnumWindows(ENUM_CB(_cb), 0)
        if found_hwnd[0]:
            user32.ShowWindow(found_hwnd[0], SW_RESTORE)
            user32.SetForegroundWindow(found_hwnd[0])
            return True
    except Exception:
        pass
    return False


class SingleInstanceGuard:
    """Гарантирует один экземпляр приложения через именованный Win32-мьютекс."""

    def __init__(self, mutex_name='Local\\CleanChromeHub_SingleInstance_v1'):
        self.mutex_name = mutex_name
        self._handle = None
        self.already_running = False

    def acquire(self):
        if sys.platform != 'win32' or _K32 is None:
            return True
        # Приватный WinDLL(use_last_error=True): глобальный ctypes.windll не мутируется,
        # а код ошибки читается надёжно через ctypes.get_last_error()
        ctypes.set_last_error(0)
        h = _K32.CreateMutexW(None, False, self.mutex_name)
        err = ctypes.get_last_error()
        if not h:
            return True
        self._handle = h
        if err == ERROR_ALREADY_EXISTS:
            self.already_running = True
            return False
        return True

    def release(self):
        if sys.platform == 'win32' and self._handle and _K32 is not None:
            try:
                _K32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def write_ipc_signal(signal_path, payload):
    """Передаёт сигнал (show / open_url) уже работающему экземпляру через temp-файл."""
    try:
        os.makedirs(os.path.dirname(signal_path), exist_ok=True)
        tmp = signal_path + '.tmp'
        import json
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, signal_path)
        return True
    except Exception:
        return False


def consume_ipc_signal(signal_path):
    """Читает и сразу удаляет IPC-сигнал (URL никогда не остаётся на диске)."""
    if not signal_path or not os.path.exists(signal_path):
        return None
    try:
        import json
        with open(signal_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        data = None
    try:
        os.remove(signal_path)
    except OSError:
        pass
    return data if isinstance(data, dict) else None
