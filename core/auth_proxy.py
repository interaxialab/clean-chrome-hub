"""V15-2: прокси с логином и паролем через локальный форвардер.

Chrome игнорирует логин/пароль в --proxy-server, поэтому Хаб поднимает на 127.0.0.1 маленький
HTTP-прокси без авторизации, который сам авторизуется у удалённого прокси:
- upstream http:// / https:// — CONNECT и обычные HTTP-запросы с Proxy-Authorization: Basic;
- upstream socks5:// — RFC 1928 + RFC 1929 (логин/пароль), CONNECT по доменному имени (ATYP=3),
  чтобы DNS резолвил удалённый прокси, а не локальный провайдер.
Пароль хранится только в DPAPI (привязан к пользователю Windows) и никогда не попадает в
командную строку chrome.exe или curl.exe. При ошибке авторизации/связи — 502 (fail-closed).
"""
import base64
import ipaddress
import json
import select
import socket
import ssl
import struct
import threading

from core.backup_manager import dpapi_protect, dpapi_unprotect

_HDR_LIMIT = 64 * 1024
_IO_TIMEOUT = 20
_HOP_HEADERS = ('proxy-authorization', 'proxy-connection', 'connection', 'keep-alive')


# --- хранение логина/пароля -------------------------------------------------

def encrypt_proxy_auth(username, password):
    """Логин/пароль -> base64(DPAPI(JSON)) для profile_meta['proxy_auth_dpapi']."""
    raw = json.dumps({'u': str(username), 'p': str(password)}, ensure_ascii=False).encode('utf-8')
    return base64.b64encode(dpapi_protect(raw)).decode('ascii')


def decrypt_proxy_auth(blob):
    """Обратное к encrypt_proxy_auth; None при ошибке (другой пользователь Windows, мусор)."""
    try:
        data = json.loads(dpapi_unprotect(base64.b64decode(str(blob or ''), validate=True)).decode('utf-8'))
        u, p = data.get('u'), data.get('p')
        if isinstance(u, str) and isinstance(p, str) and u:
            return u, p
    except Exception:
        pass
    return None


# --- протокол ------------------------------------------------------------------

def _recv_headers(sock):
    buf = b''
    while b'\r\n\r\n' not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError('Соединение закрыто до конца заголовков')
        buf += chunk
        if len(buf) > _HDR_LIMIT:
            raise ConnectionError('Слишком длинные заголовки')
    head, _, rest = buf.partition(b'\r\n\r\n')
    return head.decode('iso-8859-1'), rest


def _recv_exact(sock, n):
    buf = b''
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError('SOCKS5: соединение закрыто')
        buf += chunk
    return buf


def _split_host_port(target, default_port):
    t = target.strip()
    if t.startswith('['):
        host, _, rest = t[1:].partition(']')
        port = rest[1:] if rest.startswith(':') else ''
    elif t.count(':') == 1:
        host, port = t.split(':')
    else:
        host, port = t, ''
    port = int(port) if port else default_port
    if not host or not 0 < port < 65536:
        raise ValueError('Некорректный адрес назначения')
    return host, port


def basic_auth_header(username, password):
    tok = base64.b64encode(f'{username}:{password}'.encode('utf-8')).decode('ascii')
    return f'Basic {tok}'


def socks5_handshake(sock, host, port, username, password):
    """RFC 1928/1929: авторизация логином/паролем и CONNECT по имени (DNS — на стороне прокси)."""
    u = username.encode('utf-8')
    p = password.encode('utf-8')
    if not (0 < len(u) < 256 and len(p) < 256):
        raise ConnectionError('SOCKS5: логин/пароль длиннее 255 байт')
    sock.sendall(b'\x05\x01\x02')
    ver, method = _recv_exact(sock, 2)
    if ver != 5 or method != 2:
        raise ConnectionError('SOCKS5: сервер не принял авторизацию логином/паролем')
    sock.sendall(b'\x01' + bytes([len(u)]) + u + bytes([len(p)]) + p)
    _ver, status = _recv_exact(sock, 2)
    if status != 0:
        raise PermissionError('SOCKS5: неверный логин или пароль')
    try:
        ip = ipaddress.ip_address(host)
        addr = (b'\x01' + ip.packed) if ip.version == 4 else (b'\x04' + ip.packed)
    except ValueError:
        hb = host.encode('idna')
        if not 0 < len(hb) < 256:
            raise ConnectionError('SOCKS5: слишком длинное имя хоста')
        addr = b'\x03' + bytes([len(hb)]) + hb
    sock.sendall(b'\x05\x01\x00' + addr + struct.pack('>H', port))
    ver, rep, _rsv, atyp = _recv_exact(sock, 4)
    if ver != 5 or rep != 0:
        raise ConnectionError(f'SOCKS5: CONNECT отклонён (код {rep})')
    if atyp == 1:
        _recv_exact(sock, 4 + 2)
    elif atyp == 4:
        _recv_exact(sock, 16 + 2)
    elif atyp == 3:
        ln = _recv_exact(sock, 1)[0]
        _recv_exact(sock, ln + 2)
    else:
        raise ConnectionError('SOCKS5: неизвестный тип адреса в ответе')


def _rewrite_headers(lines, add=None):
    out = []
    for ln in lines:
        name = ln.split(':', 1)[0].strip().lower()
        if name in _HOP_HEADERS:
            continue
        out.append(ln)
    out.extend(add or [])
    out.append('Connection: close')
    return out


def _pipe(a, b):
    socks = [a, b]
    try:
        while True:
            r, _, x = select.select(socks, [], socks, 300)
            if x or not r:
                return
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except (OSError, ValueError):
        return


class LocalAuthProxyForwarder:
    """HTTP-прокси без пароля на 127.0.0.1, авторизующийся у удалённого прокси (http/https/socks5)."""

    def __init__(self, scheme, host, port, username, password, connect_timeout=10):
        self.scheme = (scheme or '').lower()
        if self.scheme == 'socks5h':
            self.scheme = 'socks5'
        if self.scheme not in ('http', 'https', 'socks5'):
            raise ValueError(f'Форвардер не поддерживает схему {scheme}')
        self.up_host = host.strip('[]')
        self.up_port = int(port)
        self.username = username
        self.password = password
        self.connect_timeout = connect_timeout
        self.port = 0
        self._srv = None
        self._stop = threading.Event()
        self._thread = None

    @property
    def proxy_url(self):
        return f'http://127.0.0.1:{self.port}' if self.port else ''

    @property
    def is_running(self):
        return self._srv is not None and not self._stop.is_set()

    def start(self, preferred_port=0):
        last = None
        for p in ([int(preferred_port)] if preferred_port else []) + [0]:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                    srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                srv.bind(('127.0.0.1', p))
                srv.listen(64)
            except OSError as e:
                srv.close()
                last = e
                continue
            self._srv = srv
            self.port = srv.getsockname()[1]
            self._thread = threading.Thread(target=self._accept_loop, daemon=True)
            self._thread.start()
            return self.port
        raise OSError(f'Не удалось открыть локальный порт форвардера: {last}')

    def stop(self):
        self._stop.set()
        srv, self._srv = self._srv, None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(2)

    def _accept_loop(self):
        while not self._stop.is_set():
            srv = self._srv
            if srv is None:
                return
            try:
                cli, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(cli,), daemon=True).start()

    # --- соединение с удалённым прокси ---
    def _open_upstream(self):
        sock = socket.create_connection((self.up_host, self.up_port), timeout=self.connect_timeout)
        if self.scheme == 'https':
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=self.up_host)
        return sock

    def _upstream_connect(self, host, port):
        """Туннель до host:port через удалённый прокси (CONNECT или SOCKS5)."""
        up = self._open_upstream()
        try:
            if self.scheme == 'socks5':
                socks5_handshake(up, host, port, self.username, self.password)
                return up, b''
            hp = f'[{host}]:{port}' if ':' in host else f'{host}:{port}'
            req = (
                f'CONNECT {hp} HTTP/1.1\r\nHost: {hp}\r\n'
                f'Proxy-Authorization: {basic_auth_header(self.username, self.password)}\r\n\r\n'
            )
            up.sendall(req.encode('utf-8'))
            head, rest = _recv_headers(up)
            parts = head.split('\r\n', 1)[0].split(' ', 2)
            code = parts[1] if len(parts) > 1 else ''
            if code == '407':
                raise PermissionError('Прокси отклонил логин или пароль (407)')
            if code != '200':
                raise ConnectionError(f'Прокси отклонил CONNECT ({code or "?"})')
            return up, rest
        except Exception:
            up.close()
            raise

    def _fail(self, cli, code, reason):
        try:
            body = reason.encode('utf-8')
            cli.sendall(
                f'HTTP/1.1 {code} {"Bad Gateway" if code == 502 else "Bad Request"}\r\n'
                f'Content-Type: text/plain; charset=utf-8\r\nContent-Length: {len(body)}\r\n'
                f'Connection: close\r\n\r\n'.encode('ascii') + body
            )
        except OSError:
            pass

    def _handle(self, cli):
        up = None
        try:
            cli.settimeout(_IO_TIMEOUT)
            head, rest = _recv_headers(cli)
            lines = head.split('\r\n')
            req_line = lines[0].split(' ')
            if len(req_line) != 3:
                self._fail(cli, 400, 'Некорректный запрос')
                return
            method, target, version = req_line
            if method.upper() == 'CONNECT':
                host, port = _split_host_port(target, 443)
                try:
                    up, extra = self._upstream_connect(host, port)
                except Exception as e:
                    self._fail(cli, 502, f'Прокси профиля недоступен: {e}')
                    return
                cli.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                if extra:
                    cli.sendall(extra)
                if rest:
                    up.sendall(rest)
            else:
                if not target.lower().startswith('http://'):
                    self._fail(cli, 400, 'Ожидался абсолютный http:// URL')
                    return
                after = target[7:]
                hostport, slash, path = after.partition('/')
                host, port = _split_host_port(hostport, 80)
                try:
                    if self.scheme == 'socks5':
                        up = self._open_upstream()
                        socks5_handshake(up, host, port, self.username, self.password)
                        out_lines = [f'{method} /{path if slash else ""} {version}'] + _rewrite_headers(lines[1:])
                    else:
                        up = self._open_upstream()
                        auth = f'Proxy-Authorization: {basic_auth_header(self.username, self.password)}'
                        out_lines = [lines[0]] + _rewrite_headers(lines[1:], add=[auth])
                except Exception as e:
                    if up is not None:
                        up.close()
                        up = None
                    self._fail(cli, 502, f'Прокси профиля недоступен: {e}')
                    return
                up.sendall(('\r\n'.join(out_lines) + '\r\n\r\n').encode('iso-8859-1') + rest)
            cli.settimeout(None)
            up.settimeout(None)
            _pipe(cli, up)
        except (OSError, ValueError, ConnectionError):
            pass
        finally:
            for s in (up, cli):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
