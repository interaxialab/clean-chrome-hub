"""Логика Kill-Switch: проверка внешнего IP из независимых сетей, подтверждение смены и состояние слежения.

Этот файл целиком встраивается в WATCHER_SOURCE (core/chrome_engine.py) и исполняется отдельным процессом
из %TEMP%, поэтому здесь только стандартная библиотека и никаких импортов из core/."""

import json
import os
import re
import subprocess
import threading
import time

# Узлы только с IPv4: смешение IPv4 и IPv6 выглядело бы как смена IP при живом VPN.
# Сети разные (Cloudflare, Google Cloud, Amazon): блокировка одной не должна ослеплять Kill-Switch.
QUICK_IP_URLS = (
    ('https://1.1.1.1/cdn-cgi/trace', True),
    ('https://ipinfo.io/ip', False),
    ('https://checkip.amazonaws.com', False),
    ('https://api.ipify.org', False),
)

KS_WATCHING = 'watching'
KS_BLIND = 'blind'
KS_BLIND_AFTER_S = 10.0
KS_BLIND_MIN_MISSES = 3

_IPV4_RE = re.compile(r'^(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)$')


def is_ipv4(val):
    return isinstance(val, str) and bool(_IPV4_RE.match(val.strip()))


def build_curl_proxy_args(proxy=''):
    """Формирует аргументы прокси для curl.exe (--socks5-hostname для socks5://, -x для остальных)."""
    px = (proxy or '').strip().rstrip('/')
    if not px:
        return []
    low = px.lower()
    if low.startswith('socks5h://'):
        return ['--socks5-hostname', px[len('socks5h://'):]]
    if low.startswith('socks5://'):
        return ['--socks5-hostname', px[len('socks5://'):]]
    return ['-x', px]


def parse_ip_answer(text, is_trace):
    """(ip, страна) из ответа узла; (None, '') — мусор или не IPv4."""
    out = (text or '').strip()
    if not out:
        return None, ''
    if not is_trace:
        first = out.splitlines()[0].strip()
        return (first, '') if is_ipv4(first) else (None, '')
    fields = dict(ln.split('=', 1) for ln in out.splitlines() if '=' in ln)
    ip = fields.get('ip', '').strip()
    return (ip, fields.get('loc', '').strip().upper()) if is_ipv4(ip) else (None, '')


def fetch_ip(url, is_trace, timeout=2, proxy=''):
    cmd = ['curl.exe', '-s', '--max-time', str(timeout)] + build_curl_proxy_args(proxy) + [url]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception:
        return None, ''
    return parse_ip_answer(out.decode('utf-8', 'ignore'), is_trace)


def probe_ip_sources(urls=QUICK_IP_URLS, timeout=2, proxy=''):
    """Параллельно опрашивает узлы; возвращает ответы [(ip, страна)] в порядке urls, без молчащих."""
    results = [(None, '')] * len(urls)

    def ask(i, url, is_trace):
        results[i] = fetch_ip(url, is_trace, timeout, proxy)

    threads = [threading.Thread(target=ask, args=(i, u, t), daemon=True) for i, (u, t) in enumerate(urls)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout + 2)
    return [r for r in list(results) if r[0]]


def probe_first_ip(timeout=2, proxy=''):
    """Обычная проверка: основной узел, а если он молчит — все запасные сразу."""
    ip, loc = fetch_ip(*QUICK_IP_URLS[0], timeout, proxy)
    if ip:
        return ip, loc
    answers = probe_ip_sources(QUICK_IP_URLS[1:], timeout, proxy)
    return answers[0] if answers else (None, '')


def write_state_file(path, state):
    if not path:
        return True
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'state': state, 'ts': time.time()}, f)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


class KillSwitchMonitor:
    """Решает по ответам узлов: всё в порядке, IP неизвестен или Chrome пора закрывать.

    Другой IP сам по себе не повод закрывать браузер: его перепроверяют все узлы. Если хоть один видит
    исходный IP, VPN жив. Долгое молчание всех узлов переводит слежение в состояние KS_BLIND."""

    def __init__(self, expected_ip, probe_first, probe_all, on_state=None,
                 clock=time.monotonic, blind_after_s=KS_BLIND_AFTER_S):
        self.expected_ip = expected_ip
        self.probe_first = probe_first
        self.probe_all = probe_all
        self.on_state = on_state
        self.clock = clock
        self.blind_after_s = blind_after_s
        self.state = KS_WATCHING
        self._reported = KS_WATCHING
        self._first_miss = None
        self._misses = 0
        self._suspects = 0

    def _set_state(self, state):
        self.state = state
        # Состояние повторяем, пока оно не записано: файл мог быть занят чтением Хаба
        if self.on_state and self._reported != state and self.on_state(state) is not False:
            self._reported = state

    def _ok(self):
        self._first_miss = None
        self._misses = 0
        self._suspects = 0
        self._set_state(KS_WATCHING)
        return 'ok', self.expected_ip, ''

    def _miss(self):
        now = self.clock()
        if self._first_miss is None:
            self._first_miss = now
        self._misses += 1
        if self._misses >= KS_BLIND_MIN_MISSES and now - self._first_miss >= self.blind_after_s:
            self._set_state(KS_BLIND)
        return 'unknown', None, ''

    def step(self):
        """Одна проверка -> ('ok' | 'unknown' | 'kill', новый IP, страна)."""
        try:
            ip, loc = self.probe_first()
            if not ip:
                return self._miss()
            if ip == self.expected_ip:
                return self._ok()
            answers = self.probe_all()
        except Exception:
            # Исключение не должно молча остановить слежение
            return self._miss()
        if any(a[0] == self.expected_ip for a in answers):
            return self._ok()
        self._suspects += 1
        if answers:
            ip, loc = answers[0]
        elif self._suspects < 2:
            # Подтвердить некому — ещё одна попытка, второе расхождение подряд уже закрывает Chrome
            return 'unknown', ip, loc
        return 'kill', ip, loc


def run_kill_switch(monitor, stop_event, poll_interval, on_kill, retry_interval=0.5):
    """Цикл слежения до stop_event или срабатывания; on_kill(новый IP, страна) вызывается один раз."""
    wait_sec = poll_interval
    while not stop_event.wait(wait_sec):
        verdict, ip, loc = monitor.step()
        if stop_event.is_set():
            return
        if verdict == 'kill':
            on_kill(ip, loc)
            return
        wait_sec = poll_interval if verdict == 'ok' else retry_interval
