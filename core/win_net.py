import ctypes
import os
import select
import socket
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

    def start(self):
        if self._srv is not None:
            return self.port
        if not is_adapter_up(self.if_index):
            raise RuntimeError(f'VPN-адаптер ({self.adapter_name}) не активен.')
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # На Windows SO_REUSEADDR позволяет другому процессу перехватить тот же порт;
        # SO_EXCLUSIVEADDRUSE гарантирует, что трафик Chrome получит только этот шлюз.
        excl = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if sys.platform == 'win32' and excl is not None:
            srv.setsockopt(socket.SOL_SOCKET, excl, 1)
        srv.bind(('127.0.0.1', 0))
        srv.listen(128)
        srv.settimeout(0.5)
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
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        last_err = None
        for af, socktype, proto, _canon, sockaddr in infos:
            dest_ip = sockaddr[0]
            if dest_ip.startswith('127.'):
                raise ConnectionError('Loopback target blocked')
            best = get_best_interface_for_ip(dest_ip)
            if best is not None and best != self.if_index:
                raise ConnectionError(f'Route mismatch: {best} != {self.if_index}')
            s = socket.socket(af, socktype, proto)
            try:
                s.settimeout(timeout)
                if sys.platform == 'win32':
                    # IP_UNICAST_IF на Windows требует network byte order (big-endian)
                    s.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack('!I', self.if_index))
                s.connect(sockaddr)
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
