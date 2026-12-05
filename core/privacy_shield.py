"""Диагностика реальных утечек (read-only) + безопасный user-level щит без UAC
(только HKCU NonPackaged Location для Chrome + очистка предзапуска Chrome до VPN с бэкапом)
+ опциональный автозапуск Хаба с Windows."""

import ctypes
import json
import os
import random
import re
import socket
import ssl
import struct
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

if sys.platform == 'win32':
    import winreg
else:
    winreg = None

_SSL_CTX = ssl.create_default_context()
_IP_RE = re.compile(r'^(?:\d{1,3}\.){3}\d{1,3}$|^[0-9a-fA-F:]+$')

HKCU_NONPKG_LOCATION_KEY = r'Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location\NonPackaged'
HKCU_RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
AUTOSTART_VALUE_NAME = 'CleanChromeHub'
PRE_VPN_RUN_PREFIXES = ('googlechromeautolaunch',)
PRE_VPN_RUN_EXACT = frozenset({'gemini'})


def _reg_read(hive, subkey, name, default=None):
    if sys.platform != 'win32' or winreg is None:
        return default
    for extra in (winreg.KEY_WOW64_64KEY, 0):
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | extra) as k:
                val, _ = winreg.QueryValueEx(k, name)
                return val
        except OSError:
            continue
    return default


def _reg_write_hkcu(subkey, name, value):
    if sys.platform != 'win32' or winreg is None:
        return False
    rtype = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, rtype, value)
        return True
    except OSError:
        return False


def _reg_delete_hkcu(subkey, name):
    if sys.platform != 'win32' or winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _reg_enum_hkcu(subkey):
    out = {}
    if sys.platform != 'win32' or winreg is None:
        return out
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as k:
            cnt = winreg.QueryInfoKey(k)[1]
            for i in range(cnt):
                try:
                    n, v, _t = winreg.EnumValue(k, i)
                    out[n] = v
                except OSError:
                    continue
    except OSError:
        pass
    return out


def get_service_state(service_name):
    """Быстрый read-only опрос статуса службы Windows (< 1 мс, advapi32 + winreg)."""
    res = {'name': service_name, 'running': False, 'status': 'Unknown', 'start_type': None}
    if sys.platform != 'win32':
        return res
    st_reg = _reg_read(
        winreg.HKEY_LOCAL_MACHINE,
        rf'SYSTEM\CurrentControlSet\Services\{service_name}',
        'Start',
    )
    if isinstance(st_reg, int):
        res['start_type'] = st_reg
    try:
        adv = ctypes.WinDLL('advapi32')  # приватный экземпляр: не мутируем ctypes.windll
        adv.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenSCManagerW.restype = wintypes.HANDLE
        adv.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenServiceW.restype = wintypes.HANDLE
        adv.CloseServiceHandle.argtypes = [wintypes.HANDLE]
        adv.CloseServiceHandle.restype = wintypes.BOOL

        class SERVICE_STATUS(ctypes.Structure):
            _fields_ = [
                ('dwServiceType', wintypes.DWORD),
                ('dwCurrentState', wintypes.DWORD),
                ('dwControlsAccepted', wintypes.DWORD),
                ('dwWin32ExitCode', wintypes.DWORD),
                ('dwServiceSpecificExitCode', wintypes.DWORD),
                ('dwCheckPoint', wintypes.DWORD),
                ('dwWaitHint', wintypes.DWORD),
            ]

        adv.QueryServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(SERVICE_STATUS)]
        adv.QueryServiceStatus.restype = wintypes.BOOL
        scm = adv.OpenSCManagerW(None, None, 0x0001)
        if scm:
            try:
                svc = adv.OpenServiceW(scm, service_name, 0x0004)
                if svc:
                    try:
                        ss = SERVICE_STATUS()
                        if adv.QueryServiceStatus(svc, ctypes.byref(ss)):
                            states = {1: 'Stopped', 2: 'StartPending', 3: 'StopPending', 4: 'Running', 7: 'Paused'}
                            res['status'] = states.get(int(ss.dwCurrentState), str(ss.dwCurrentState))
                            res['running'] = (int(ss.dwCurrentState) == 4)
                    finally:
                        adv.CloseServiceHandle(svc)
            finally:
                adv.CloseServiceHandle(scm)
    except Exception:
        pass
    return res


def detect_pre_vpn_autolaunchers():
    """Ищет фоновые автозапуски Chrome/Gemini до VPN в HKCU\\...\\Run."""
    vals = _reg_enum_hkcu(HKCU_RUN_KEY)
    found = []
    for name, cmd in vals.items():
        nl = name.lower()
        if nl.startswith(PRE_VPN_RUN_PREFIXES) or nl in PRE_VPN_RUN_EXACT:
            found.append({'name': name, 'command': str(cmd)})
    return found


# === Опциональный автозапуск Хаба с Windows (HKCU\...\Run, без UAC) ===

def get_autostart_status():
    cmd = _reg_read(winreg.HKEY_CURRENT_USER, HKCU_RUN_KEY, AUTOSTART_VALUE_NAME, '') if winreg else ''
    return {'enabled': bool(cmd), 'command': str(cmd or '')}


def set_autostart_enabled(enabled, hub_py_path):
    if not enabled:
        return _reg_delete_hkcu(HKCU_RUN_KEY, AUTOSTART_VALUE_NAME)
    pyw = sys.executable.replace('python.exe', 'pythonw.exe')
    if not os.path.exists(pyw):
        pyw = sys.executable
    cmd = f'"{pyw}" "{os.path.abspath(hub_py_path)}" --startup'
    return _reg_write_hkcu(HKCU_RUN_KEY, AUTOSTART_VALUE_NAME, cmd)


# === Безопасный user-level щит без UAC (с резервной копией для отката) ===

def apply_user_shield(backup_path):
    """Применяет ТОЛЬКО 2 безопасных user-level пункта без UAC:
    1. Запрет геолокации Windows для Win32/Chrome (HKCU NonPackaged Location = Deny).
    2. Удаление фонового предзапуска Chrome/Gemini до VPN (с сохранением копии в backup_path).
    Не трогает системные службы, Bluetooth, mDNS, NetBIOS и IPv6."""
    prev_backup = {}
    if backup_path and os.path.exists(backup_path):
        try:
            with open(backup_path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                prev_backup = loaded
        except Exception:
            prev_backup = {}

    cur_nonpkg = _reg_read(winreg.HKEY_CURRENT_USER, HKCU_NONPKG_LOCATION_KEY, 'Value', None) if winreg else None
    pre_vpn = detect_pre_vpn_autolaunchers()

    # Сохраняем исходное значение только если ещё не перезаписано нашим Deny
    if 'orig_nonpkg_location' not in prev_backup:
        prev_backup['orig_nonpkg_location'] = cur_nonpkg
    saved_runs = dict(prev_backup.get('removed_run_entries') or {})
    for item in pre_vpn:
        saved_runs[item['name']] = item['command']
    prev_backup['removed_run_entries'] = saved_runs
    prev_backup['applied_ts'] = time.time()

    if backup_path:
        os.makedirs(os.path.dirname(os.path.abspath(backup_path)), exist_ok=True)
        tmp = backup_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(prev_backup, f, ensure_ascii=False, indent=2)
        os.replace(tmp, backup_path)

    loc_ok = _reg_write_hkcu(HKCU_NONPKG_LOCATION_KEY, 'Value', 'Deny')
    removed_names = []
    for item in pre_vpn:
        if _reg_delete_hkcu(HKCU_RUN_KEY, item['name']):
            removed_names.append(item['name'])

    return {
        'location_ok': loc_ok,
        'removed_pre_vpn': removed_names,
        'backup_path': backup_path,
    }


def restore_user_shield(backup_path):
    """Откатывает изменения user-level щита из резервной копии."""
    if not backup_path or not os.path.exists(backup_path):
        return {'restored': False, 'reason': 'Резервная копия щита не найдена.'}
    try:
        with open(backup_path, 'r', encoding='utf-8') as f:
            bk = json.load(f)
    except Exception as e:
        return {'restored': False, 'reason': str(e)}

    orig_loc = bk.get('orig_nonpkg_location')
    if orig_loc is None:
        _reg_write_hkcu(HKCU_NONPKG_LOCATION_KEY, 'Value', 'Allow')
    else:
        _reg_write_hkcu(HKCU_NONPKG_LOCATION_KEY, 'Value', str(orig_loc))

    restored_runs = []
    for name, cmd in (bk.get('removed_run_entries') or {}).items():
        if _reg_write_hkcu(HKCU_RUN_KEY, name, str(cmd)):
            restored_runs.append(name)

    try:
        os.remove(backup_path)
    except OSError:
        pass
    return {'restored': True, 'restored_pre_vpn': restored_runs, 'restored_location': orig_loc or 'Allow'}


# === Read-only сетевые и профильные проверки утечек ===

def _https_get_text(url, timeout=3.5):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
            return resp.read().decode('utf-8', 'ignore')
    except Exception:
        return ''


def probe_external_ipv6(timeout=3.0):
    ip6 = _https_get_text('https://api6.ipify.org', timeout=timeout).strip()
    if not ip6 or ':' not in ip6 or not _IP_RE.match(ip6):
        return {'exposed': False, 'ip': '', 'country': '', 'org': ''}
    raw = _https_get_text(f'https://ipwho.is/{ip6}', timeout=3.5)
    gd = {}
    try:
        gd = json.loads(raw) if raw else {}
    except Exception:
        gd = {}
    return {
        'exposed': True,
        'ip': ip6,
        'country': (gd.get('country_code') or '?').upper(),
        'org': (gd.get('connection') or {}).get('org') or (gd.get('connection') or {}).get('isp') or '?',
    }


def _build_dns_txt_query(qname):
    tid = random.randint(1, 65535)
    header = struct.pack('!HHHHHH', tid, 0x0100, 1, 0, 0, 0)
    qbody = b''.join(bytes([len(lbl)]) + lbl.encode('ascii') for lbl in qname.strip('.').split('.')) + b'\x00'
    return tid, header + qbody + struct.pack('!HH', 16, 1)


def _skip_dns_name(data, offset):
    n = len(data)
    while offset < n:
        b = data[offset]
        if b == 0:
            return offset + 1
        if (b & 0xC0) == 0xC0:
            return offset + 2
        offset += 1 + b
    return offset


def _parse_dns_txt_ips(data, expected_tid):
    if len(data) < 12:
        return []
    tid, _fl, qd, an, _ns, _ar = struct.unpack('!HHHHHH', data[:12])
    if tid != expected_tid or an == 0:
        return []
    off = 12
    for _ in range(qd):
        off = _skip_dns_name(data, off) + 4
    found = []
    for _ in range(an):
        if off >= len(data):
            break
        off = _skip_dns_name(data, off)
        if off + 10 > len(data):
            break
        rtype, _rc, _ttl, rdlen = struct.unpack('!HHIH', data[off:off + 10])
        off += 10
        rdata = data[off:off + rdlen]
        off += rdlen
        if rtype == 16 and rdata:
            idx = 0
            while idx < len(rdata):
                slen = rdata[idx]
                idx += 1
                chunk = rdata[idx:idx + slen].decode('utf-8', 'ignore').strip()
                idx += slen
                if not chunk.startswith('edns0-client-subnet') and _IP_RE.match(chunk):
                    found.append(chunk)
    return found


def get_system_dns_servers():
    if sys.platform != 'win32' or winreg is None:
        return []
    servers = []
    seen = set()
    base = r'SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces'
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as rk:
            cnt = winreg.QueryInfoKey(rk)[0]
            for i in range(cnt):
                sub = winreg.EnumKey(rk, i)
                try:
                    with winreg.OpenKey(rk, sub) as ifk:
                        has_ip = False
                        for f_ip in ('DhcpIPAddress', 'IPAddress'):
                            try:
                                v, _ = winreg.QueryValueEx(ifk, f_ip)
                                if isinstance(v, list):
                                    v = v[0] if v else ''
                                if v and v != '0.0.0.0':
                                    has_ip = True
                                    break
                            except OSError:
                                pass
                        if not has_ip:
                            continue
                        for f_dns in ('NameServer', 'DhcpNameServer'):
                            try:
                                raw, _ = winreg.QueryValueEx(ifk, f_dns)
                                for p in str(raw or '').replace(',', ' ').split():
                                    ip_s = p.strip()
                                    if ip_s and ip_s != '0.0.0.0' and ip_s not in seen:
                                        seen.add(ip_s)
                                        servers.append(ip_s)
                            except OSError:
                                pass
                except OSError:
                    continue
    except OSError:
        pass
    return servers


def probe_dns_egress_ips(dns_servers=None, timeout=2.5):
    targets = [s for s in (dns_servers or ()) if ':' not in s][:4]
    egress = []
    seen = set()
    for srv in targets:
        try:
            tid, pkt = _build_dns_txt_query('o-o.myaddr.l.google.com')
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(timeout)
            try:
                sock.sendto(pkt, (srv, 53))
                resp, _ = sock.recvfrom(1024)
            finally:
                sock.close()
            for ip_s in _parse_dns_txt_ips(resp, tid):
                if ip_s not in seen:
                    seen.add(ip_s)
                    egress.append({'server': srv, 'egress_ip': ip_s})
        except Exception:
            continue
    return egress


def inspect_profile_privacy(user_data_dir, profile_dir='Default', target_country=''):
    """Read-only аудит Local State и Preferences выбранного профиля Chrome."""
    ls_p = os.path.join(user_data_dir, 'Local State')
    pr_p = os.path.join(user_data_dir, profile_dir, 'Preferences')
    ls, pr = {}, {}
    for fp, dst in ((ls_p, 'ls'), (pr_p, 'pr')):
        if os.path.exists(fp):
            try:
                with open(fp, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    if dst == 'ls':
                        ls = data
                    else:
                        pr = data
            except Exception:
                pass

    wr = pr.get('webrtc') or {}
    wr_policy = wr.get('ip_handling_policy') or 'default'
    wr_full = (
        wr_policy == 'disable_non_proxied_udp'
        and wr.get('multiple_routes_enabled') is False
        and wr.get('nonproxied_udp_enabled') is False
    )

    prof = pr.get('profile') or {}
    cs = prof.get('default_content_setting_values') or {}
    geo_blocked = (cs.get('geolocation') == 2)
    sensors_blocked = (cs.get('sensors') == 2)
    fonts_blocked = (cs.get('local_fonts') == 2)
    bt_blocked = (cs.get('bluetooth_guard') == 2)

    geo_exc = ((prof.get('content_settings') or {}).get('exceptions') or {}).get('geolocation') or {}
    geo_allow = [k for k, v in geo_exc.items() if isinstance(v, dict) and v.get('setting') == 1]

    doh = ls.get('dns_over_https') if isinstance(ls.get('dns_over_https'), dict) else {}
    doh_secure = (doh.get('mode') == 'secure' and bool(doh.get('templates')))
    bg_off = ((ls.get('background_mode') or {}).get('enabled') is False)
    app_locale = ((ls.get('intl') or {}).get('app_locale') or '').strip()
    var_cc = (ls.get('variations_country') or '').upper()
    spell = list((pr.get('spellcheck') or {}).get('dictionaries') or [])
    has_ru_spell = any(str(d).lower().startswith('ru') for d in spell)
    dns_prefetch_off = ((pr.get('net') or {}).get('network_prediction_options') == 2)

    issues = []
    if not wr_full:
        issues.append(f'WebRTC неполный блок (policy={wr_policy})')
    if not geo_blocked:
        issues.append('Геолокация браузера не запрещена')
    if geo_allow:
        issues.append(f'Сайты с разрешённой геолокацией: {len(geo_allow)} шт.')
    if not sensors_blocked:
        issues.append('Датчики (sensors) не запрещены')
    if not fonts_blocked:
        issues.append('Локальные шрифты (local_fonts) не запрещены')
    if not doh_secure:
        issues.append('Защищённый DNS (DoH) в Chrome не включён')
    if not bg_off:
        issues.append('Фоновый режим Chrome (background_mode) не отключён')
    if target_country and target_country.upper() != 'RU':
        if app_locale.lower().startswith('ru'):
            issues.append(f'Local State app_locale={app_locale}')
        if has_ru_spell:
            issues.append(f'Русский словарь spellcheck ({", ".join(spell)})')

    level = 'good' if not issues else ('bad' if (not geo_blocked or wr_policy != 'disable_non_proxied_udp') else 'warn')
    return {
        'level': level,
        'webrtc_full_lock': wr_full,
        'webrtc_policy': wr_policy,
        'geo_blocked': geo_blocked,
        'geo_allow_count': len(geo_allow),
        'sensors_blocked': sensors_blocked,
        'fonts_blocked': fonts_blocked,
        'bt_blocked': bt_blocked,
        'doh_secure': doh_secure,
        'bg_mode_off': bg_off,
        'dns_prefetch_off': dns_prefetch_off,
        'app_locale': app_locale or '—',
        'variations_country': var_cc or '—',
        'spellcheck': spell,
        'issues': issues,
    }


def audit_windows_passive():
    """Быстрая read-only диагностика рисков Windows (ничего не меняет в ОС)."""
    hkcu_nonpkg = str(_reg_read(winreg.HKEY_CURRENT_USER, HKCU_NONPKG_LOCATION_KEY, 'Value', 'Allow') or 'Allow') if winreg else 'Unknown'
    lfsvc = get_service_state('lfsvc')
    smhnr = int(_reg_read(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Policies\Microsoft\Windows NT\DNSClient', 'DisableSmartNameResolution', 0) or 0) if winreg else 0
    llmnr = int(_reg_read(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Policies\Microsoft\Windows NT\DNSClient', 'EnableMulticast', 1) if winreg else 1)
    mdns = int(_reg_read(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Services\Dnscache\Parameters', 'EnableMDNS', 1) if winreg else 1)
    pre_vpn = detect_pre_vpn_autolaunchers()

    user_loc_blocked = (hkcu_nonpkg.lower() == 'deny')
    return {
        'hkcu_nonpkg_location': hkcu_nonpkg,
        'user_loc_blocked': user_loc_blocked,
        'lfsvc_running': lfsvc['running'],
        'lfsvc_status': lfsvc['status'],
        'smhnr_disabled': (smhnr == 1),
        'llmnr_disabled': (llmnr == 0),
        'mdns_disabled': (mdns == 0),
        'pre_vpn_apps': pre_vpn,
        'pre_vpn_clean': (len(pre_vpn) == 0),
    }


def run_leak_audit(user_data_dir, profile_dir='Default', target_country='', block_speech_api=True):
    """Полный параллельный read-only аудит утечек (IPv6, DNS egress, ОС Windows, профиль Chrome)."""
    os_info = audit_windows_passive()
    prof_info = inspect_profile_privacy(user_data_dir, profile_dir=profile_dir, target_country=target_country)
    dns_servers = get_system_dns_servers()

    with ThreadPoolExecutor(max_workers=3) as ex:
        f_v6 = ex.submit(probe_external_ipv6, 3.0)
        f_dns = ex.submit(probe_dns_egress_ips, dns_servers, 2.5)
        ipv6_info = f_v6.result()
        dns_egress = f_dns.result()

    risks = []
    if not os_info['user_loc_blocked']:
        risks.append(('warn', 'HKCU геолокация Chrome открыта (NonPackaged=Allow) — можно закрыть без UAC кнопкой ниже'))
    if not os_info['pre_vpn_clean']:
        names = ', '.join(x['name'] for x in os_info['pre_vpn_apps'])
        risks.append(('warn', f'Найден предзапуск Chrome до VPN ({names}) — можно очистить с бэкапом кнопкой ниже'))
    if ipv6_info['exposed']:
        risks.append(('warn', f"Обнаружен внешний IPv6: {ipv6_info['ip']} ({ipv6_info['country']}, {ipv6_info['org']})"))
    if os_info['lfsvc_running']:
        risks.append(('info', 'Служба геолокации Windows (lfsvc) работает (перекрывается HKCU Deny + флагами Chrome)'))
    if not os_info['smhnr_disabled'] and not prof_info['doh_secure']:
        risks.append(('warn', 'Windows SMHNR активен и Chrome DoH выключен — включите DoH в «Опции ▾»'))
    if not block_speech_api:
        risks.append(('warn', 'Скрытие русских TTS-голосов (--disable-speech-api) выключено'))
    for pi in prof_info['issues']:
        risks.append(('warn', f'Профиль Chrome: {pi}'))

    return {
        'os': os_info,
        'profile': prof_info,
        'ipv6': ipv6_info,
        'dns_servers': dns_servers,
        'dns_egress': dns_egress,
        'block_speech_api': bool(block_speech_api),
        'risks': risks,
    }
