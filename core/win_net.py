import ctypes
import ipaddress
import os
import random
import select
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from ctypes import wintypes

AF_INET = 2
GAA_FLAG_SKIP_MULTICAST = 0x0004
GAA_FLAG_SKIP_DNS_SERVER = 0x0008
IF_OPER_STATUS_UP = 1
IP_UNICAST_IF = 31

IF_TYPE_PPP = 23
IF_TYPE_PROP_VIRTUAL = 53
IF_TYPE_TUNNEL = 131

VPN_ADAPTER_KEYWORDS = (
    'wintun', 'wireguard', 'amnezia', 'tun2socks', 'sing-box', 'singbox',
    'hiddify', 'v2ray', 'clash', 'flclash', 'mihomo', 'nekoray', 'nekobox',
    'openvpn', 'tap-windows', 'tap-nordvpn', 'nordlynx', 'proton', 'mullvad',
    'surfshark', 'expressvpn', 'cloudflarewarp', 'warp', 'outline', 'adguard',
    'tailscale', 'zerotier', 'incy', 'vpn', 'tun', 'utun', 'ikev2', 'l2tp', 'sstp', 'ppp',
)
NON_VPN_VIRTUAL_KEYWORDS = (
    'vethernet', 'hyper-v', 'wsl', 'docker', 'vmware', 'virtualbox', 'vbox',
    'loopback', 'teredo', 'isatap', '6to4', 'bluetooth', 'npcap', 'radmin',
)


if sys.platform == 'win32':
    class SOCKADDR_IN(ctypes.Structure):
        _fields_ = [
            ('sin_family', ctypes.c_ushort),
            ('sin_port', ctypes.c_ushort),
            ('sin_addr', ctypes.c_ubyte * 4),
            ('sin_zero', ctypes.c_char * 8),
        ]

    class SOCKET_ADDRESS(ctypes.Structure):
        _fields_ = [
            ('lpSockaddr', ctypes.c_void_p),
            ('iSockaddrLength', ctypes.c_int),
        ]

    class IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
        pass

    IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
        ('Length', wintypes.ULONG),
        ('Flags', wintypes.DWORD),
        ('Next', ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
        ('Address', SOCKET_ADDRESS),
    ]

    class IP_ADAPTER_ADDRESSES(ctypes.Structure):
        pass

    IP_ADAPTER_ADDRESSES._fields_ = [
        ('Length', wintypes.ULONG),
        ('IfIndex', wintypes.DWORD),
        ('Next', ctypes.POINTER(IP_ADAPTER_ADDRESSES)),
        ('AdapterName', ctypes.c_char_p),
        ('FirstUnicastAddress', ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
        ('FirstAnycastAddress', ctypes.c_void_p),
        ('FirstMulticastAddress', ctypes.c_void_p),
        ('FirstDnsServerAddress', ctypes.c_void_p),
        ('DnsSuffix', wintypes.LPWSTR),
        ('Description', wintypes.LPWSTR),
        ('FriendlyName', wintypes.LPWSTR),
        ('PhysicalAddress', ctypes.c_ubyte * 8),
        ('PhysicalAddressLength', wintypes.DWORD),
        ('Flags', wintypes.DWORD),
        ('Mtu', wintypes.DWORD),
        ('IfType', wintypes.DWORD),
        ('OperStatus', ctypes.c_int),
    ]


def is_vpn_adapter_info(name, desc, if_type, ipv4_list):
    hay = f'{name or ""} {desc or ""}'.lower()
    if any(bad in hay for bad in NON_VPN_VIRTUAL_KEYWORDS):
        return False
    valid_ips = [ip for ip in (ipv4_list or []) if ip and not ip.startswith('127.') and not ip.startswith('169.254.')]
    if not valid_ips:
        return False
    if any(k in hay for k in VPN_ADAPTER_KEYWORDS):
        return True
    if if_type in (IF_TYPE_PROP_VIRTUAL, IF_TYPE_TUNNEL, IF_TYPE_PPP):
        return True
    return False


def list_active_adapters():
    """Возвращает активные сетевые адаптеры IPv4 через Win32 GetAdaptersAddresses (< 2 мс)."""
    if sys.platform != 'win32':
        return []
    try:
        iphlpapi = ctypes.windll.iphlpapi
        flags = GAA_FLAG_SKIP_MULTICAST | GAA_FLAG_SKIP_DNS_SERVER
        size = wintypes.ULONG(32768)
        buf = ctypes.create_string_buffer(size.value)
        rc = iphlpapi.GetAdaptersAddresses(AF_INET, flags, None, buf, ctypes.byref(size))
        if rc == 111:  # ERROR_BUFFER_OVERFLOW
            buf = ctypes.create_string_buffer(size.value)
            rc = iphlpapi.GetAdaptersAddresses(AF_INET, flags, None, buf, ctypes.byref(size))
        if rc != 0:
            return []
        out = []
        cur = ctypes.cast(buf, ctypes.POINTER(IP_ADAPTER_ADDRESSES))
        while cur:
            a = cur.contents
            if a.OperStatus == IF_OPER_STATUS_UP:
                ips = []
                u = a.FirstUnicastAddress
                while u:
                    sa_ptr = u.contents.Address.lpSockaddr
                    if sa_ptr:
                        sa = ctypes.cast(sa_ptr, ctypes.POINTER(SOCKADDR_IN)).contents
                        if sa.sin_family == AF_INET:
                            ips.append('.'.join(str(b) for b in sa.sin_addr))
                    u = u.contents.Next
                if ips:
                    name = a.FriendlyName or ''
                    desc = a.Description or ''
                    out.append({
                        'if_index': int(a.IfIndex),
                        'if_type': int(a.IfType),
                        'name': name,
                        'desc': desc,
                        'ips': ips,
                        'is_vpn': is_vpn_adapter_info(name, desc, int(a.IfType), ips),
                    })
            cur = a.Next
        return out
    except Exception:
        return []


def get_best_interface_for_ip(ip_str='1.1.1.1'):
    """Возвращает IfIndex интерфейса Windows, через который уходит трафик до ip_str (< 0.1 мс)."""
    if sys.platform != 'win32':
        return None
    try:
        packed = socket.inet_aton(ip_str)
        sa = SOCKADDR_IN()
        sa.sin_family = AF_INET
        sa.sin_port = 0
        for i in range(4):
            sa.sin_addr[i] = packed[i]
        idx = wintypes.DWORD(0)
        rc = ctypes.windll.iphlpapi.GetBestInterfaceEx(ctypes.byref(sa), ctypes.byref(idx))
        return int(idx.value) if rc == 0 else None
    except Exception:
        return None


def list_vpn_adapters():
    return [a for a in list_active_adapters() if a.get('is_vpn')]


def read_windows_system_proxy():
    """L1: только ЧТЕНИЕ системного прокси текущего пользователя (HKCU Internet Settings).

    Возвращает {'enable': 0|1, 'server': str, 'autoconfig': str}; при ошибке — выключенный прокси."""
    out = {'enable': 0, 'server': '', 'autoconfig': ''}
    if sys.platform != 'win32':
        return out
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Internet Settings',
            0, winreg.KEY_READ,
        ) as k:
            for name, key in (('ProxyEnable', 'enable'), ('ProxyServer', 'server'), ('AutoConfigURL', 'autoconfig')):
                try:
                    val, _typ = winreg.QueryValueEx(k, name)
                except OSError:
                    continue
                if key == 'enable':
                    try:
                        out['enable'] = 1 if int(val) else 0
                    except (TypeError, ValueError):
                        out['enable'] = 0
                else:
                    out[key] = str(val or '').strip()
    except OSError:
        return {'enable': 0, 'server': '', 'autoconfig': ''}
    return out


def get_best_vpn_adapter():
    """Находит активный VPN/TUN-адаптер, отдавая приоритет текущему маршруту по умолчанию."""
    vpns = list_vpn_adapters()
    if not vpns:
        return None
    best_idx = get_best_interface_for_ip('1.1.1.1')
    for a in vpns:
        if a['if_index'] == best_idx:
            return a
    return vpns[0]


def is_adapter_up(if_index):
    if not if_index:
        return False
    for a in list_active_adapters():
        if a['if_index'] == int(if_index):
            return True
    return False


def detect_vpn_clients():
    """Находит популярные установленные VPN-клиенты на ПК любого пользователя Windows."""
    local_app = os.environ.get('LOCALAPPDATA', '')
    pf = os.environ.get('ProgramFiles', r'C:\Program Files')
    pf86 = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
    candidates = [
        ('AmneziaVPN', [
            os.path.join(pf, 'AmneziaVPN', 'AmneziaVPN.exe'),
            os.path.join(local_app, 'Programs', 'AmneziaVPN', 'AmneziaVPN.exe'),
        ]),
        ('WireGuard', [
            os.path.join(pf, 'WireGuard', 'wireguard.exe'),
        ]),
        ('Hiddify', [
            os.path.join(pf, 'Hiddify', 'Hiddify.exe'),
            os.path.join(local_app, 'Programs', 'Hiddify', 'Hiddify.exe'),
        ]),
        ('FlClash', [
            os.path.join(pf, 'FlClash', 'FlClash.exe'),
            os.path.join(local_app, 'Programs', 'FlClash', 'FlClash.exe'),
        ]),
        ('v2rayN', [
            os.path.join(local_app, 'Programs', 'v2rayN', 'v2rayN.exe'),
            os.path.join(pf, 'v2rayN', 'v2rayN.exe'),
        ]),
        ('Cloudflare WARP', [
            os.path.join(pf, 'Cloudflare', 'Cloudflare WARP', 'Cloudflare WARP.exe'),
        ]),
        ('OpenVPN GUI', [
            os.path.join(pf, 'OpenVPN', 'bin', 'openvpn-gui.exe'),
            os.path.join(pf86, 'OpenVPN', 'bin', 'openvpn-gui.exe'),
        ]),
        ('Outline', [
            os.path.join(local_app, 'Programs', 'Outline', 'Outline.exe'),
            os.path.join(pf86, 'Outline', 'Outline.exe'),
        ]),
    ]
    found = []
    for name, paths in candidates:
        for p in paths:
            if p and os.path.exists(p):
                found.append({'name': name, 'path': p})
                break
    return found


def open_windows_vpn_settings():
    try:
        os.startfile('ms-settings:network-vpn')
        return True
    except Exception:
        return False


def launch_vpn_client(exe_path):
    if not exe_path or not os.path.exists(exe_path):
        return False
    try:
        subprocess.Popen([exe_path], cwd=os.path.dirname(exe_path))
        return True
    except Exception:
        return False


_HOP_BY_HOP_PREFIXES = (b'proxy-connection:', b'connection:', b'keep-alive:', b'proxy-authorization:')

_DOH_SERVERS = ('1.1.1.1', '1.0.0.1')
_DOH_SERVER_HOSTNAME = 'cloudflare-dns.com'
_DOH_CACHE = {}
_DOH_CACHE_LOCK = threading.Lock()
_DOH_CACHE_MAX = 512
_DOH_MAX_BODY = 65536
_DOH_MAX_HEADER = 16384
_DOH_IDLE_TIMEOUT = 30.0
_DOH_SESSIONS_PER_SERVER = 2
_DOH_SESSIONS = {}
_DOH_SESSIONS_LOCK = threading.Lock()
_DOH_POOL_COND = threading.Condition(_DOH_SESSIONS_LOCK)
_DOH_SSL_CTX = ssl.create_default_context()


def build_dns_query(qname, qtype=1):
    """Строит DNS-запрос в wire-format (RFC 1035). qtype=1 (A), 16 (TXT)."""
    tid = random.randint(1, 65535)
    header = struct.pack('!HHHHHH', tid, 0x0100, 1, 0, 0, 0)
    labels = [lbl for lbl in (qname or '').strip().strip('.').split('.') if lbl]
    if not labels:
        raise ValueError('Пустое доменное имя для DNS-запроса')
    qbody = b''.join(bytes([len(lbl.encode('idna'))]) + lbl.encode('idna') for lbl in labels) + b'\x00'
    return tid, header + qbody + struct.pack('!HH', int(qtype), 1)


def skip_dns_name(data, offset):
    """Пропускает сжатое или обычное DNS-имя в wire-format (RFC 1035)."""
    n = len(data)
    while offset < n:
        b = data[offset]
        if b == 0:
            return offset + 1
        if (b & 0xC0) == 0xC0:
            return offset + 2
        offset += 1 + b
    return offset


def parse_dns_a_records(data, expected_tid=None):
    """Разбирает A-записи (IPv4) из DNS wire-format ответа. Возвращает (ips, min_ttl)."""
    if not data or len(data) < 12:
        return [], 0
    tid, flags, qd, an, _ns, _ar = struct.unpack('!HHHHHH', data[:12])
    if expected_tid is not None and tid != expected_tid:
        return [], 0
    rcode = flags & 0x0F
    if rcode != 0 or an == 0:
        return [], 0
    off = 12
    for _ in range(qd):
        off = skip_dns_name(data, off) + 4
        if off > len(data):
            return [], 0
    ips = []
    seen = set()
    min_ttl = 300
    for _ in range(an):
        if off >= len(data):
            break
        off = skip_dns_name(data, off)
        if off + 10 > len(data):
            break
        rtype, rclass, ttl, rdlen = struct.unpack('!HHIH', data[off:off + 10])
        off += 10
        rdata = data[off:off + rdlen]
        off += rdlen
        if rtype == 1 and rclass == 1 and rdlen == 4 and len(rdata) == 4:
            ip_s = socket.inet_ntoa(rdata)
            if ip_s not in seen:
                seen.add(ip_s)
                ips.append(ip_s)
                if ttl > 0:
                    min_ttl = min(min_ttl, int(ttl))
    return ips, max(30, min(min_ttl, 600)) if ips else 0


def is_public_unicast_ip(ip_str):
    """True только для глобального unicast-адреса (L5: защита шлюза от DNS rebinding и сканирования LAN).

    Отсекает 0.0.0.0/8, 10/8, 172.16/12, 192.168/16, 127/8, 169.254/16, 100.64/10 (CGNAT),
    multicast, broadcast и зарезервированные диапазоны — через стандартный модуль ipaddress."""
    try:
        ip = ipaddress.ip_address((ip_str or '').strip().strip('[]'))
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_private
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def is_ipv4_literal(host):
    s = (host or '').strip()
    if s.count('.') != 3:
        return False
    try:
        socket.inet_aton(s)
        return True
    except OSError:
        return False


def clear_doh_cache():
    with _DOH_CACHE_LOCK:
        _DOH_CACHE.clear()


class DoHSession:
    """Постоянное TLS keep-alive соединение к DoH-серверу (RFC 8484), привязанное к VPN-интерфейсу."""

    def __init__(self, if_index, server_ip, idle_timeout=_DOH_IDLE_TIMEOUT):
        self.if_index = int(if_index)
        self.server_ip = str(server_ip)
        self.idle_timeout = float(idle_timeout)
        self._lock = threading.Lock()
        self._raw_sock = None
        self._tls_sock = None
        self._buf = bytearray()
        self._last_used = 0.0
        self._closed = False

    def _close_locked(self):
        tls = self._tls_sock
        raw = self._raw_sock
        self._tls_sock = None
        self._raw_sock = None
        self._buf.clear()
        self._last_used = 0.0
        for s in (tls, raw):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    def close(self):
        # Закрытая сессия больше не переподключается: иначе запрос, шедший в момент
        # close_doh_sessions(), открыл бы новое соединение вне пула, которое никто не закроет
        self._closed = True
        if self._lock.acquire(blocking=False):
            try:
                self._close_locked()
            finally:
                self._lock.release()
            return
        # Если другой поток занят в recv() — закрываем сокеты без блокировки, чтобы прервать ожидание
        for s in (self._tls_sock, self._raw_sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    def _ensure_connected_locked(self, timeout):
        """Открывает TLS-соединение при необходимости. Возвращает True, если переиспользовано старое."""
        if self._closed:
            self._close_locked()
            raise ConnectionError('DoH session closed')
        now = time.monotonic()
        if self._tls_sock is not None and self._last_used and (now - self._last_used) > self.idle_timeout:
            self._close_locked()
        if self._tls_sock is not None:
            return True
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tls_sock = None
        try:
            raw_sock.settimeout(timeout)
            if sys.platform == 'win32':
                raw_sock.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack('!I', self.if_index))
            raw_sock.connect((self.server_ip, 443))
            tls_sock = _DOH_SSL_CTX.wrap_socket(raw_sock, server_hostname=_DOH_SERVER_HOSTNAME)
            tls_sock.settimeout(timeout)
            self._raw_sock = raw_sock
            self._tls_sock = tls_sock
            self._buf.clear()
            self._last_used = time.monotonic()
            return False
        except Exception:
            for s in (tls_sock, raw_sock):
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
            raise

    def _recv_more_locked(self):
        part = self._tls_sock.recv(4096)
        if not part:
            return False
        self._buf.extend(part)
        return True

    def _read_exact_locked(self, n):
        while len(self._buf) < n:
            if not self._recv_more_locked():
                raise ConnectionError('Unexpected EOF in DoH response body')
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _read_line_locked(self, max_len=4096):
        while True:
            idx = self._buf.find(b'\r\n')
            if idx != -1:
                line = bytes(self._buf[:idx])
                del self._buf[:idx + 2]
                return line
            if len(self._buf) > max_len:
                raise ValueError('DoH response line too long')
            if not self._recv_more_locked():
                raise ConnectionError('Unexpected EOF in DoH chunked stream')

    def _read_response_locked(self):
        while True:
            sep = self._buf.find(b'\r\n\r\n')
            if sep != -1:
                break
            if len(self._buf) > _DOH_MAX_HEADER:
                raise ValueError('DoH response headers exceed limit')
            if not self._recv_more_locked():
                raise ConnectionError('DoH connection closed before headers')

        hdr_bytes = bytes(self._buf[:sep])
        del self._buf[:sep + 4]
        lines = hdr_bytes.split(b'\r\n')
        status_line = lines[0].decode('latin-1', 'ignore') if lines else ''
        if ' 200 ' not in status_line and not status_line.endswith(' 200'):
            raise ConnectionError(f'DoH HTTP error: {status_line}')

        headers = {}
        for ln in lines[1:]:
            if b':' in ln:
                k, v = ln.split(b':', 1)
                headers[k.strip().lower().decode('latin-1', 'ignore')] = v.strip().decode('latin-1', 'ignore')

        conn_close = 'close' in headers.get('connection', '').lower()
        te = headers.get('transfer-encoding', '').lower()

        if 'chunked' in te:
            out = bytearray()
            while True:
                size_line = self._read_line_locked()
                size_hex = size_line.split(b';', 1)[0].strip()
                try:
                    chunk_len = int(size_hex, 16)
                except ValueError as e:
                    raise ConnectionError('Invalid DoH chunk size') from e
                if chunk_len < 0:
                    raise ConnectionError('Negative DoH chunk size')
                if chunk_len == 0:
                    while self._read_line_locked() != b'':
                        pass
                    break
                if len(out) + chunk_len > _DOH_MAX_BODY:
                    raise ValueError('DoH response body exceeds 64 KiB')
                out.extend(self._read_exact_locked(chunk_len))
                if self._read_exact_locked(2) != b'\r\n':
                    raise ConnectionError('Malformed DoH chunk terminator')
            return bytes(out), conn_close

        if 'content-length' in headers:
            try:
                clen = int(headers['content-length'].strip())
            except ValueError as e:
                raise ConnectionError('Invalid DoH Content-Length') from e
            if clen < 0 or clen > _DOH_MAX_BODY:
                raise ValueError('DoH response body exceeds 64 KiB')
            body = self._read_exact_locked(clen) if clen > 0 else b''
            return body, conn_close

        # Без Content-Length и без chunked: читаем до EOF и закрываем соединение
        while self._recv_more_locked():
            if len(self._buf) > _DOH_MAX_BODY:
                raise ValueError('DoH response body exceeds 64 KiB')
        if len(self._buf) > _DOH_MAX_BODY:
            raise ValueError('DoH response body exceeds 64 KiB')
        body = bytes(self._buf)
        self._buf.clear()
        return body, True

    def _post_locked(self, wire_query, timeout=4):
        req = (
            f'POST /dns-query HTTP/1.1\r\n'
            f'Host: {_DOH_SERVER_HOSTNAME}\r\n'
            f'Content-Type: application/dns-message\r\n'
            f'Accept: application/dns-message\r\n'
            f'Content-Length: {len(wire_query)}\r\n'
            f'Connection: keep-alive\r\n\r\n'
        ).encode('ascii') + wire_query

        best = get_best_interface_for_ip(self.server_ip)
        if best is not None and best != self.if_index:
            self._close_locked()
            raise ConnectionError(f'DoH route mismatch: {best} != {self.if_index}')

        last_err = None
        for attempt in range(2):
            reused = False
            try:
                reused = self._ensure_connected_locked(timeout)
                self._tls_sock.settimeout(timeout)
                self._tls_sock.sendall(req)
                body, conn_close = self._read_response_locked()
                self._last_used = time.monotonic()
                if conn_close:
                    self._close_locked()
                return body
            except ValueError:
                self._close_locked()
                raise
            except Exception as e:
                last_err = e
                self._close_locked()
                # Повтор нужен только если первая попытка шла по старому keep-alive соединению
                if attempt == 0 and reused:
                    continue
                raise
        raise last_err or ConnectionError('DoH request failed')

    def post(self, wire_query, timeout=4):
        with self._lock:
            return self._post_locked(wire_query, timeout=timeout)


def _acquire_doh_session(if_index, server_ip, timeout=4):
    """Захватывает любую свободную DoHSession из пула (до _DOH_SESSIONS_PER_SERVER на сервер).

    Возвращает сессию с уже захваченным _lock; вторую сессию создаёт лениво при занятой первой.
    Если все сессии заняты — ждёт освобождения любой сессии до timeout через _DOH_POOL_COND."""
    key = (int(if_index), str(server_ip))
    deadline = time.monotonic() + max(0.01, float(timeout))
    with _DOH_POOL_COND:
        while True:
            pool = _DOH_SESSIONS.get(key)
            if pool is None:
                pool = []
                _DOH_SESSIONS[key] = pool
            for sess in pool:
                if not sess._closed and sess._lock.acquire(blocking=False):
                    return sess
            alive_count = sum(1 for s in pool if not s._closed)
            if alive_count < _DOH_SESSIONS_PER_SERVER:
                if alive_count != len(pool):
                    pool[:] = [s for s in pool if not s._closed]
                sess = DoHSession(if_index=key[0], server_ip=key[1])
                sess._lock.acquire()
                pool.append(sess)
                return sess
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ConnectionError('DoH session busy')
            _DOH_POOL_COND.wait(remaining)


def _release_doh_session(sess):
    """Освобождает блокировку DoHSession и будит все ожидающие потоки пула.

    Условие общее для всех серверов, поэтому notify() мог разбудить поток, ждущий
    другой сервер, а нужный простаивал бы до таймаута; ждущих единицы — будим всех."""
    sess._lock.release()
    with _DOH_POOL_COND:
        _DOH_POOL_COND.notify_all()


def close_doh_sessions(if_index=None):
    """Закрывает все активные DoH keep-alive сессии пула (или только для указанного if_index)."""
    with _DOH_POOL_COND:
        if if_index is None:
            pools = list(_DOH_SESSIONS.values())
            _DOH_SESSIONS.clear()
        else:
            idx = int(if_index)
            keys = [k for k in _DOH_SESSIONS if k[0] == idx]
            pools = [_DOH_SESSIONS.pop(k) for k in keys]
        _DOH_POOL_COND.notify_all()
    for pool in pools:
        for sess in pool:
            try:
                sess.close()
            except Exception:
                pass


def _doh_post_via_interface(doh_ip, wire_query, if_index, timeout=4):
    sess = _acquire_doh_session(if_index, doh_ip, timeout=timeout)
    try:
        return sess._post_locked(wire_query, timeout=timeout)
    finally:
        _release_doh_session(sess)


# #27: упавший DoH-сервер уходит в конец очереди на минуту, чтобы каждый новый домен не ждал
# его таймаут (до 4 с). Сервер не исключается совсем: если живых нет, пробуем все (fail-closed —
# системный DNS не используется никогда).
_DOH_FAIL_COOLDOWN_S = 60.0
_DOH_SERVER_COOLDOWN = {}
_DOH_COOLDOWN_LOCK = threading.Lock()


def doh_server_order(servers=None, now=None):
    """Порядок опроса DoH: сначала серверы без cooldown (в исходном порядке), затем остывающие."""
    servers = tuple(servers if servers is not None else _DOH_SERVERS)
    now = time.monotonic() if now is None else now
    with _DOH_COOLDOWN_LOCK:
        cooling = {ip for ip, until in _DOH_SERVER_COOLDOWN.items() if until > now}
    return [ip for ip in servers if ip not in cooling] + [ip for ip in servers if ip in cooling]


def mark_doh_server_failed(server_ip, now=None, cooldown_s=_DOH_FAIL_COOLDOWN_S):
    now = time.monotonic() if now is None else now
    with _DOH_COOLDOWN_LOCK:
        _DOH_SERVER_COOLDOWN[server_ip] = now + cooldown_s


def mark_doh_server_ok(server_ip):
    with _DOH_COOLDOWN_LOCK:
        _DOH_SERVER_COOLDOWN.pop(server_ip, None)


def resolve_via_doh(host, if_index, timeout=4):
    """Резолвит IPv4 (A-запись) через DNS-over-HTTPS по IP (1.1.1.1 / 1.0.0.1),
    привязывая сокет строго к VPN-туннелю (IP_UNICAST_IF). При ошибке — fail-closed без системного DNS."""
    clean = (host or '').strip().strip('[]').rstrip('.').lower()
    if not clean:
        raise ConnectionError('Empty host')
    if is_ipv4_literal(clean):
        return [clean]

    cache_key = (int(if_index), clean)
    now = time.monotonic()
    with _DOH_CACHE_LOCK:
        cached = _DOH_CACHE.get(cache_key)
        if cached and cached[1] > now:
            return list(cached[0])

    tid, wire = build_dns_query(clean, qtype=1)
    last_err = None
    for doh_ip in doh_server_order():
        try:
            body = _doh_post_via_interface(doh_ip, wire, if_index, timeout=timeout)
            ips, ttl = parse_dns_a_records(body, expected_tid=tid)
            mark_doh_server_ok(doh_ip)
            if ips:
                with _DOH_CACHE_LOCK:
                    if len(_DOH_CACHE) >= _DOH_CACHE_MAX:
                        expired = [k for k, v in _DOH_CACHE.items() if v[1] <= now]
                        for k in expired:
                            _DOH_CACHE.pop(k, None)
                        if len(_DOH_CACHE) >= _DOH_CACHE_MAX:
                            oldest = min(_DOH_CACHE.items(), key=lambda kv: kv[1][1])[0]
                            _DOH_CACHE.pop(oldest, None)
                    _DOH_CACHE[cache_key] = (tuple(ips), now + ttl)
                return ips
        except Exception as e:
            last_err = e
            mark_doh_server_failed(doh_ip)
            continue
    raise ConnectionError(f'DoH resolution failed for {clean}: {last_err}')


def build_forward_request_head(header_bytes, method, path, version='HTTP/1.1'):
    """Готовит заголовки plain-HTTP запроса для пересылки на целевой сервер.

    Всегда ставит 'Connection: close': Chrome переиспользует keep-alive соединение с прокси
    для РАЗНЫХ хостов, а шлюз после первого запроса привязан к одному серверу — без этого
    следующий запрос (с куками другого сайта) ушёл бы не тому серверу."""
    lines = header_bytes.split(b'\r\n')
    out = [f'{method} {path} {version}'.encode('latin-1')]
    for ln in lines[1:]:
        if not ln or ln.lower().startswith(_HOP_BY_HOP_PREFIXES):
            continue
        out.append(ln)
    out.append(b'Connection: close')
    return b'\r\n'.join(out) + b'\r\n\r\n'


class VPNGatewayServer:
    """Локальный сокетный HTTP/HTTPS CONNECT-шлюз строго на 127.0.0.1.
    Привязывает каждый исходящий TCP-сокет к индексу TUN/VPN-адаптера (IP_UNICAST_IF)
    и мгновенно рвёт все активные соединения при падении туннеля (0 мс утечки)."""

    def __init__(self, if_index, adapter_name='', on_tunnel_drop=None):
        self.if_index = int(if_index)
        self.adapter_name = adapter_name or f'IfIndex {if_index}'
        self.on_tunnel_drop = on_tunnel_drop
        self.port = 0
        self._srv = None
        self._stop = threading.Event()
        self._tunnel_alive = True
        self._lock = threading.Lock()
        self._active_sockets = set()
        self._accept_thread = None
        self._watch_thread = None

    @property
    def proxy_url(self):
        return f'http://127.0.0.1:{self.port}' if self.port else ''

    @property
    def is_running(self):
        return self._srv is not None and not self._stop.is_set() and self._tunnel_alive

    def _make_listen_socket(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # На Windows SO_REUSEADDR позволяет другому процессу перехватить тот же порт;
        # SO_EXCLUSIVEADDRUSE гарантирует, что трафик Chrome получит только этот шлюз.
        excl = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if sys.platform == 'win32' and excl is not None:
            srv.setsockopt(socket.SOL_SOCKET, excl, 1)
        return srv

    def start(self, preferred_port=0):
        if self._srv is not None:
            return self.port
        if not is_adapter_up(self.if_index):
            raise RuntimeError(f'VPN-адаптер ({self.adapter_name}) не активен.')
        want_port = int(preferred_port) if isinstance(preferred_port, int) and not isinstance(preferred_port, bool) and 1024 <= preferred_port <= 65535 else 0
        srv = self._make_listen_socket()
        try:
            if want_port:
                try:
                    srv.bind(('127.0.0.1', want_port))
                except OSError:
                    srv.close()
                    srv = self._make_listen_socket()
                    srv.bind(('127.0.0.1', 0))
            else:
                srv.bind(('127.0.0.1', 0))
            srv.listen(128)
            srv.settimeout(0.5)
        except Exception:
            try:
                srv.close()
            except Exception:
                pass
            raise
        self.port = srv.getsockname()[1]
        self._srv = srv
        self._stop.clear()
        self._tunnel_alive = True

        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._watch_thread = threading.Thread(target=self._adapter_watch_loop, daemon=True)
        self._accept_thread.start()
        self._watch_thread.start()
        return self.port

    def stop(self):
        self._stop.set()
        if self._srv:
            try:
                self._srv.close()
            except Exception:
                pass
            self._srv = None
        self._close_all_sockets()
        close_doh_sessions(self.if_index)

    def _register_sock(self, sock):
        with self._lock:
            self._active_sockets.add(sock)

    def _unregister_sock(self, sock):
        with self._lock:
            self._active_sockets.discard(sock)

    def _close_all_sockets(self):
        with self._lock:
            socks = list(self._active_sockets)
            self._active_sockets.clear()
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                s.close()
            except Exception:
                pass

    def _adapter_watch_loop(self):
        while not self._stop.wait(0.25):
            if not is_adapter_up(self.if_index):
                self._tunnel_alive = False
                self._close_all_sockets()
                close_doh_sessions(self.if_index)
                if self.on_tunnel_drop:
                    try:
                        self.on_tunnel_drop(self.if_index, self.adapter_name)
                    except Exception:
                        pass
                self.stop()
                return

    def _accept_loop(self):
        while not self._stop.is_set():
            srv = self._srv  # локальная копия: stop() из другого потока обнуляет self._srv
            if srv is None:
                break
            try:
                cli, _addr = srv.accept()
            except socket.timeout:
                continue
            except (OSError, AttributeError):
                break
            if not self._tunnel_alive or self._stop.is_set():
                try:
                    cli.close()
                except Exception:
                    pass
                continue
            threading.Thread(target=self._handle_client, args=(cli,), daemon=True).start()

    def _connect_via_vpn(self, host, port, timeout=6):
        if not self._tunnel_alive or not is_adapter_up(self.if_index):
            raise ConnectionError('VPN tunnel is down')
        # Резолвим строго через DoH внутри VPN-туннеля (fail-closed, без системного getaddrinfo)
        dest_ips = resolve_via_doh(host, self.if_index, timeout=min(timeout, 4))
        last_err = None
        public_ips = [ip for ip in dest_ips if is_public_unicast_ip(ip)]
        if not public_ips:
            # DNS rebinding / прямой адрес LAN: в туннель пускаем только глобальные unicast-адреса
            raise ConnectionError(f'Non-public target blocked: {host}')
        for dest_ip in public_ips:
            best = get_best_interface_for_ip(dest_ip)
            if best is not None and best != self.if_index:
                raise ConnectionError(f'Route mismatch: {best} != {self.if_index}')
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.settimeout(timeout)
                if sys.platform == 'win32':
                    # IP_UNICAST_IF на Windows требует network byte order (big-endian)
                    s.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack('!I', self.if_index))
                s.connect((dest_ip, int(port)))
                s.settimeout(None)
                return s
            except Exception as e:
                last_err = e
                try:
                    s.close()
                except Exception:
                    pass
        raise last_err or ConnectionError(f'Cannot connect to {host}:{port}')

    def _relay(self, cli, rem):
        sockets = [cli, rem]
        while not self._stop.is_set() and self._tunnel_alive:
            try:
                r, _, _ = select.select(sockets, [], [], 0.5)
            except Exception:
                break
            if not r:
                continue
            for src in r:
                dst = rem if src is cli else cli
                try:
                    chunk = src.recv(32768)
                    if not chunk:
                        return
                    if not self._tunnel_alive:
                        return
                    dst.sendall(chunk)
                except Exception:
                    return

    def _handle_client(self, cli):
        rem = None
        self._register_sock(cli)
        try:
            cli.settimeout(5)
            raw = b''
            while b'\r\n\r\n' not in raw and len(raw) < 16384:
                part = cli.recv(4096)
                if not part:
                    return
                raw += part
            head_end = raw.find(b'\r\n\r\n')
            if head_end == -1:
                return
            header_bytes = raw[:head_end]
            rest = raw[head_end + 4:]
            first_line = header_bytes.split(b'\r\n', 1)[0].decode('latin-1', 'ignore').strip()
            parts = first_line.split()
            if len(parts) < 2:
                return
            method, target = parts[0].upper(), parts[1]

            if method == 'CONNECT':
                if ':' in target:
                    host, port_s = target.rsplit(':', 1)
                    port = int(port_s)
                else:
                    host, port = target, 443
                try:
                    rem = self._connect_via_vpn(host, port)
                except Exception:
                    cli.sendall(b'HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n')
                    return
                self._register_sock(rem)
                cli.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                if rest:
                    rem.sendall(rest)
                cli.settimeout(None)
                self._relay(cli, rem)
            else:
                # Обычный HTTP-запрос (GET http://host/path ...)
                host = ''
                port = 80
                path = target
                if target.lower().startswith('http://'):
                    no_scheme = target[7:]
                    if '/' in no_scheme:
                        host_port, path = no_scheme.split('/', 1)
                        path = '/' + path
                    else:
                        host_port, path = no_scheme, '/'
                    if ':' in host_port:
                        host, p_s = host_port.rsplit(':', 1)
                        port = int(p_s)
                    else:
                        host = host_port
                if not host:
                    cli.sendall(b'HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n')
                    return
                try:
                    rem = self._connect_via_vpn(host, port)
                except Exception:
                    cli.sendall(b'HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n')
                    return
                self._register_sock(rem)
                ver = parts[2] if len(parts) > 2 else 'HTTP/1.1'
                rem.sendall(build_forward_request_head(header_bytes, method, path, ver) + rest)
                cli.settimeout(None)
                self._relay(cli, rem)
        except Exception:
            pass
        finally:
            self._unregister_sock(cli)
            try:
                cli.close()
            except Exception:
                pass
            if rem is not None:
                self._unregister_sock(rem)
                try:
                    rem.close()
                except Exception:
                    pass
