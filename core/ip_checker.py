"""Параллельная диагностика внешнего IP, чистоты, сплит-роутинга Google
(Terms, One, валюта тарифов, YouTube GL, Search CAPTCHA) и доступности/TTFB 6 AI-сервисов."""

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from core.chrome_engine import get_chrome_user_agent, get_country_display_name, resolve_windows_tz
from core.constants import (
    BLOCKED_AI_COUNTRIES,
    BLOCKED_TERMS_KEYWORDS,
    COUNTRY_PROFILES,
    EEA_RESTRICTED_COUNTRIES,
    IANA_TO_WINDOWS_TZ,
    KNOWN_CURRENCIES,
)


def _valid_ip_str(val):
    s = (val or '').strip()
    return bool(s and ('.' in s or ':' in s) and re.match(r'^[\da-fA-F\.:]+$', s))


_HOSTING_HINT_RE = re.compile(
    r'\b(?:hosting|cloud|data\s?cent(?:er|re)|server(?:s)?|vps|amazon|aws|google\s+cloud|'
    r'microsoft|azure|digitalocean|ovh|hetzner|vultr|linode|akamai|oracle|contabo|'
    r'choopa|m247|leaseweb|colo(?:cation)?|quadranet|datacamp|aeza|selectel|timeweb|'
    r'scaleway|kamatera|upcloud|hostinger|ionos|aruba|rackspace)\b',
    re.IGNORECASE,
)
_VPN_HINT_RE = re.compile(
    r'\b(?:vpn|proxy|mullvad|nordvpn|protonvpn|surfshark|expressvpn|windscribe|privadovpn|cyberghost)\b',
    re.IGNORECASE,
)


def detect_provider_heuristic(org_text):
    """Эвристика по названию провайдера/ASN на случай, если API чистоты упёрлись в HTTP 429."""
    txt = (org_text or '').strip()
    if not txt or txt == '?':
        return {'hosting_hint': False, 'vpn_hint': False}
    return {
        'hosting_hint': bool(_HOSTING_HINT_RE.search(txt)),
        'vpn_hint': bool(_VPN_HINT_RE.search(txt)),
    }


# Старые и новые имена одного пояса в разных GeoIP-базах — это не расхождение
_TZ_ALIASES = {
    'Europe/Kiev': 'Europe/Kyiv',
    'Asia/Calcutta': 'Asia/Kolkata',
    'Asia/Saigon': 'Asia/Ho_Chi_Minh',
    'Asia/Katmandu': 'Asia/Kathmandu',
    'Asia/Rangoon': 'Asia/Yangon',
    'America/Buenos_Aires': 'America/Argentina/Buenos_Aires',
    'Atlantic/Faeroe': 'Atlantic/Faroe',
    'Europe/Nicosia': 'Asia/Nicosia',
    'US/Eastern': 'America/New_York',
    'US/Central': 'America/Chicago',
    'US/Mountain': 'America/Denver',
    'US/Pacific': 'America/Los_Angeles',
}


def analyze_geo_consensus(sources):
    """Сверяет страну и IANA-пояс между независимыми GeoIP-источниками.

    sources: dict {name: {'country': 'DE', 'tz': 'Europe/Berlin'}}.
    Возвращает консенсус по стране (большинство >=2, иначе первый валидный) и флаги расхождения."""
    countries_by_source = {}
    tzs_by_source = {}
    counts = {}
    ordered_cc = []
    for name, item in (sources or {}).items():
        if not isinstance(item, dict):
            continue
        cc = (item.get('country') or '').strip().upper()
        if len(cc) == 2 and cc.isalpha() and cc != 'XX':
            countries_by_source[name] = cc
            counts[cc] = counts.get(cc, 0) + 1
            ordered_cc.append(cc)
        tz = (item.get('tz') or '').strip()
        tz = _TZ_ALIASES.get(tz, tz)
        if tz:
            tzs_by_source[name] = tz

    country = '?'
    if counts:
        # Предпочитаем большинство (>=2 источника); при равенстве — порядок приоритета источников
        best_cc, best_n = max(counts.items(), key=lambda kv: kv[1])
        country = best_cc if best_n >= 2 else ordered_cc[0]

    distinct_cc = sorted(set(countries_by_source.values()))
    distinct_tz = sorted(set(tzs_by_source.values()))
    country_mismatch = len(distinct_cc) > 1
    tz_mismatch = len(distinct_tz) > 1
    parts = []
    if country_mismatch:
        parts.append('страны: ' + ', '.join(f'{k}={v}' for k, v in countries_by_source.items()))
    if tz_mismatch:
        parts.append('пояса: ' + ', '.join(f'{k}={v}' for k, v in tzs_by_source.items()))
    return {
        'country': country,
        'countries_by_source': countries_by_source,
        'tzs_by_source': tzs_by_source,
        'country_mismatch': country_mismatch,
        'tz_mismatch': tz_mismatch,
        'mismatch': country_mismatch or tz_mismatch,
        'mismatch_summary': '; '.join(parts),
    }


def parse_cf_warp(cf_trace):
    """Извлекает статус Cloudflare WARP из ответа /cdn-cgi/trace -> (is_warp, warp_raw)."""
    raw = (cf_trace.get('warp') or '').strip().lower() if isinstance(cf_trace, dict) else ''
    return (raw in ('on', 'plus'), raw)


def mask_ip_address(ip_str):
    """Маскирует IPv4/IPv6 для безопасных скриншотов интерфейса (203.0.113.45 -> 203.0.*.*)."""
    s = (ip_str or '').strip()
    if not s or not _valid_ip_str(s):
        return s
    if '.' in s and ':' not in s:
        octets = s.split('.')
        if len(octets) == 4:
            return f'{octets[0]}.{octets[1]}.*.*'
    if ':' in s:
        parts = [p for p in s.split(':') if p]
        head = ':'.join(parts[:2]) if len(parts) >= 2 else (parts[0] if parts else '')
        return f'{head}:*:*' if head else '*:*:*'
    return s


IPV6_TRACE_URL = 'https://[2606:4700:4700::1111]/cdn-cgi/trace'


def analyze_ipv6_exposure(v6_trace, ipv4_country):
    """L2: утечка IPv6 мимо IPv4-туннеля (Dual-Stack / Happy Eyeballs).

    v6_trace — разобранный ответ /cdn-cgi/trace, полученный по IPv6-адресу Cloudflare.
    Утечка: внешний IPv6 есть, и его страна в блок-листе AI или не совпадает со страной IPv4."""
    tr = v6_trace if isinstance(v6_trace, dict) else {}
    ip6 = (tr.get('ip') or '').strip()
    if ':' not in ip6 or not _valid_ip_str(ip6):
        return {'exposed': False, 'ip': '', 'country': '', 'leak': False}
    cc6 = (tr.get('loc') or '').strip().upper()
    cc4 = (ipv4_country or '').strip().upper()
    if len(cc6) != 2 or not cc6.isalpha() or cc6 == 'XX':
        cc6 = ''
    leak = bool(cc6) and (cc6 in BLOCKED_AI_COUNTRIES or (len(cc4) == 2 and cc4 != '?' and cc6 != cc4))
    return {'exposed': True, 'ip': ip6, 'country': cc6 or '?', 'leak': leak}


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


def quick_check_ip(timeout=2, proxy=''):
    proxy_args = build_curl_proxy_args(proxy)
    for url, is_trace in (
        ('https://1.1.1.1/cdn-cgi/trace', True),
        ('https://www.cloudflare.com/cdn-cgi/trace', True),
        ('https://icanhazip.com', False),
        ('https://api.ipify.org', False),
    ):
        try:
            cmd = ['curl.exe', '-s', '--max-time', str(timeout)] + proxy_args + [url]
            out = subprocess.check_output(
                cmd,
                stderr=subprocess.DEVNULL, creationflags=0x08000000
            ).decode('utf-8', 'ignore').strip()
        except Exception:
            continue
        if not out:
            continue
        if is_trace:
            tr = _parse_cf_trace(out)
            ip_val = tr.get('ip', '')
            if _valid_ip_str(ip_val):
                return ip_val, tr.get('loc', '').upper()
        else:
            first = out.splitlines()[0].strip()
            if _valid_ip_str(first):
                return first, ''
    return None, ''


QUICK_IP_URLS = (
    ('https://1.1.1.1/cdn-cgi/trace', True),
    ('https://www.cloudflare.com/cdn-cgi/trace', True),
    ('https://icanhazip.com', False),
    ('https://api.ipify.org', False),
)
_TIMING_MARKER = '\n__CC_TIMING__:'


def _parse_curl_seconds(val):
    """'0,0421' / '0.0421' → 0.0421 (десятичная запятая в некоторых локалях curl); мусор → None."""
    try:
        return float((val or '').strip().replace(',', '.'))
    except (TypeError, ValueError):
        return None


def _split_timing(raw):
    """Отрезает маркер -w от тела: (body, rtt_ms, total_ms).

    rtt = starttransfer − appconnect: запрос после TLS и первый байт ответа — один круг через
    туннель до узла (ответ /cdn-cgi/trace мгновенный). TCP-рукопожатие (connect − namelookup)
    не годится: TUN-клиенты VPN (sing-box/Clash и т.п.) завершают TCP локально, и оно ≈ 1 мс."""
    idx = raw.rfind(_TIMING_MARKER)
    if idx == -1:
        return raw, None, None
    tail = raw[idx + len(_TIMING_MARKER):].strip()
    body = raw[:idx]
    parts = tail.split('|')
    vals = [_parse_curl_seconds(x) for x in parts] + [None] * 3
    t_tls, t_first, t_total = vals[:3]
    rtt_ms = None
    if t_tls is not None and t_first is not None and t_tls > 0:
        rtt = int(round((t_first - t_tls) * 1000))
        rtt_ms = rtt if rtt > 0 else None
    total_ms = int(round(t_total * 1000)) if t_total is not None and t_total > 0 else None
    return body, rtt_ms, total_ms


def quick_check_ip_timed(timeout=2, proxy=''):
    """Как quick_check_ip, но ещё меряет сеть: (ip, loc, rtt_ms, total_ms).

    rtt_ms — %{time_starttransfer} − %{time_appconnect}: один круг «запрос → первый байт»
    по уже открытому TLS через туннель, то есть почти пинг до узла Cloudflare.
    total_ms — вся HTTPS-проверка (запуск curl, TCP, TLS, ответ). Нет тайминга — rtt_ms None."""
    proxy_args = build_curl_proxy_args(proxy)
    w_fmt = _TIMING_MARKER + '%{time_appconnect}|%{time_starttransfer}|%{time_total}'
    for url, is_trace in QUICK_IP_URLS:
        try:
            cmd = ['curl.exe', '-s', '--max-time', str(timeout)] + proxy_args + ['-w', w_fmt, url]
            raw = subprocess.check_output(
                cmd,
                stderr=subprocess.DEVNULL, creationflags=0x08000000
            ).decode('utf-8', 'ignore')
        except Exception:
            continue
        out, rtt_ms, total_ms = _split_timing(raw)
        out = out.strip()
        if not out:
            continue
        if is_trace:
            tr = _parse_cf_trace(out)
            ip_val = tr.get('ip', '')
            if _valid_ip_str(ip_val):
                return ip_val, tr.get('loc', '').upper(), rtt_ms, total_ms
        else:
            first = out.splitlines()[0].strip()
            if _valid_ip_str(first):
                return first, '', rtt_ms, total_ms
    return None, '', None, None


def summarize_proxy_probe(geo, elapsed_ms=None, mask=False):
    """V15-3: короткая строка результата кнопки «Проверить» прокси профиля -> (текст, уровень).

    geo — ответ check_proxy_geo (или None). Уровень: 'good' | 'warn' | 'bad'."""
    if not isinstance(geo, dict) or not geo.get('ip'):
        return '✕ Прокси не отвечает (нет соединения, неверный адрес/порт или логин)', 'bad'
    ip = mask_ip_address(geo['ip']) if mask else geo['ip']
    cc = (geo.get('country') or '').strip().upper() or '?'
    parts = [ip, cc]
    city = (geo.get('city') or '').strip()
    if city:
        parts.append(city[:40])
    if isinstance(elapsed_ms, (int, float)) and elapsed_ms >= 0:
        parts.append(f'{int(elapsed_ms)} мс')
    body = '  ·  '.join(parts)
    if cc in BLOCKED_AI_COUNTRIES:
        return f'⚠ {body}  ·  регион заблокирован для AI', 'bad'
    if cc == '?':
        return f'⚠ {body}  ·  страна не определена', 'warn'
    return f'✓ {body}', 'good'


def check_proxy_geo(proxy, timeout=4):
    """Определяет внешний IP и геолокацию через заданный прокси профиля.

    Использует только уже применяемые в Хабе сервисы: Cloudflare trace, ipinfo.io/json
    и при неизвестных IANA-зоне и стране — ip-api.com для подбора utc_offset.
    Возвращает {'ip', 'country', 'iana_tz', 'utc_offset', 'city', 'org'} или None при сбое/мусоре."""
    proxy_args = build_curl_proxy_args(proxy)
    if not proxy_args:
        return None
    try:
        trace_cmd = ['curl.exe', '-s', '--max-time', str(timeout)] + proxy_args + ['https://1.1.1.1/cdn-cgi/trace']
        trace_raw = subprocess.check_output(
            trace_cmd,
            stderr=subprocess.DEVNULL, creationflags=0x08000000,
        ).decode('utf-8', 'ignore').strip()
    except Exception:
        return None
    tr = _parse_cf_trace(trace_raw)
    ip = (tr.get('ip') or '').strip()
    if not _valid_ip_str(ip):
        return None
    country = (tr.get('loc') or '').strip().upper()
    iana_tz = ''
    city = ''
    org = ''
    utc_offset = None

    try:
        geo_cmd = ['curl.exe', '-s', '--max-time', str(timeout)] + proxy_args + ['https://ipinfo.io/json']
        geo_raw = subprocess.check_output(
            geo_cmd,
            stderr=subprocess.DEVNULL, creationflags=0x08000000,
        ).decode('utf-8', 'ignore').strip()
        if geo_raw.startswith('{'):
            info = json.loads(geo_raw)
            if isinstance(info, dict):
                info_cc = (info.get('country') or '').strip().upper()
                if (len(country) != 2 or not country.isalpha() or country == 'XX') and len(info_cc) == 2 and info_cc.isalpha():
                    country = info_cc
                iana_tz = str(info.get('timezone') or '').strip()
                city = str(info.get('city') or '').strip()
                org = str(info.get('org') or '').strip()
                off_val = info.get('offset')
                if isinstance(off_val, (int, float)) and not isinstance(off_val, bool):
                    utc_offset = off_val
    except Exception:
        pass

    # Резервный запрос смещения только если IANA-зоны нет в IANA_TO_WINDOWS_TZ и страны нет в COUNTRY_PROFILES
    if utc_offset is None and iana_tz not in IANA_TO_WINDOWS_TZ and country not in COUNTRY_PROFILES:
        try:
            ipapi_cmd = [
                'curl.exe', '-s', '--max-time', str(timeout),
            ] + proxy_args + [
                'http://ip-api.com/json/?fields=status,countryCode,timezone,offset',
            ]
            ipapi_raw = subprocess.check_output(
                ipapi_cmd,
                stderr=subprocess.DEVNULL, creationflags=0x08000000,
            ).decode('utf-8', 'ignore').strip()
            if ipapi_raw.startswith('{'):
                ia = json.loads(ipapi_raw)
                if isinstance(ia, dict) and ia.get('status') == 'success':
                    off_val = ia.get('offset')
                    if isinstance(off_val, (int, float)) and not isinstance(off_val, bool):
                        utc_offset = off_val
                    if not iana_tz and ia.get('timezone'):
                        iana_tz = str(ia.get('timezone') or '').strip()
                    if (len(country) != 2 or not country.isalpha() or country == 'XX') and ia.get('countryCode'):
                        ia_cc = str(ia.get('countryCode') or '').strip().upper()
                        if len(ia_cc) == 2 and ia_cc.isalpha():
                            country = ia_cc
        except Exception:
            pass

    if len(country) != 2 or not country.isalpha() or country == 'XX':
        return None
    return {
        'ip': ip,
        'country': country,
        'iana_tz': iana_tz,
        'utc_offset': utc_offset,
        'city': city,
        'org': org,
    }


def check_registration_proxy(proxy, timeout=5):
    """REG-2: check_proxy_geo + то, что важно при регистрации: Google Terms и репутация IP через сам прокси.

    Данные системной сети к прокси не относятся. Сервис не ответил — поле остаётся 'unknown' / None."""
    geo = check_proxy_geo(proxy, timeout=timeout)
    if not geo:
        return None
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_terms = ex.submit(
            _curl_request, 'https://policies.google.com/terms?hl=en', 'GET', None, None, True, timeout, proxy)
        f_risk = ex.submit(
            _curl_request, 'https://api.ipquery.io/?format=json', 'GET', None, None, True, timeout, proxy)
        terms_body = f_terms.result()['body']
        risk_body = f_risk.result()['body']
    geo['g_terms'] = _parse_google_terms_country(terms_body)
    geo['g_terms_code'] = _short_terms_code(geo['g_terms'])
    geo['flags'], geo['clean_level'] = [], None
    try:
        risk = json.loads(risk_body).get('risk')
    except (ValueError, AttributeError):
        risk = None
    if isinstance(risk, dict) and risk:
        geo['flags'] = [name for key, name in (
            ('is_tor', 'Tor'), ('is_vpn', 'VPN'), ('is_proxy', 'Proxy'), ('is_datacenter', 'Datacenter/Hosting'),
        ) if risk.get(key)]
        score = risk.get('risk_score')
        risky = isinstance(score, (int, float)) and score >= 33
        geo['clean_level'] = 'warn' if geo['flags'] or risky else 'good'
    return geo


def _curl_request(url, method='GET', headers=None, data=None, follow=True, timeout=5, proxy=''):
    ua = get_chrome_user_agent()
    cmd = ['curl.exe', '-s', '-i', '--max-time', str(timeout), '-A', ua] + build_curl_proxy_args(proxy)
    if follow:
        cmd.append('-L')
    if method and method != 'GET':
        cmd.extend(['-X', method])

    req_headers = {
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
    }
    if headers:
        for k, v in headers.items():
            req_headers[k] = v
    for k, v in req_headers.items():
        cmd.extend(['-H', f'{k}: {v}'])

    if data is not None:
        cmd.extend(['-d', data])
    cmd.extend(['-w', '\n__CC_TTFB__:%{time_starttransfer}', url])

    t0 = time.perf_counter()
    try:
        raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=0x08000000).decode('utf-8', 'ignore')
    except Exception as e:
        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
        return {'status': 0, 'headers': {}, 'locations': [], 'body': '', 'ttfb_ms': elapsed_ms, 'error': str(e)}

    ttfb_ms = int(round((time.perf_counter() - t0) * 1000))
    marker = '\n__CC_TTFB__:'
    idx_m = raw.rfind(marker)
    if idx_m != -1:
        ttfb_raw = raw[idx_m + len(marker):].strip().replace(',', '.')
        raw = raw[:idx_m]
        try:
            val_s = float(ttfb_raw)
            if val_s > 0:
                ttfb_ms = int(round(val_s * 1000))
        except Exception:
            pass

    blocks = re.split(r'\r?\n\r?\n', raw)
    header_blocks = []
    body_start = 0
    for idx, blk in enumerate(blocks):
        first = blk.lstrip().splitlines()[0] if blk.strip() else ''
        if first.startswith('HTTP/'):
            header_blocks.append(blk)
            body_start = idx + 1
        else:
            break
    body = '\n\n'.join(blocks[body_start:]) if body_start < len(blocks) else ''
    locations = []
    last_status = 0
    last_headers = {}
    for hb in header_blocks:
        lines = hb.splitlines()
        if not lines:
            continue
        m = re.match(r'^HTTP/\S+\s+(\d{3})', lines[0].strip())
        code = int(m.group(1)) if m else 0
        if 'connection established' in lines[0].lower():
            continue
        last_status = code
        hdrs = {}
        for ln in lines[1:]:
            if ':' in ln:
                hk, hv = ln.split(':', 1)
                hk_l = hk.strip().lower()
                hv_s = hv.strip()
                hdrs[hk_l] = hv_s
                if hk_l == 'location':
                    locations.append(hv_s)
        last_headers = hdrs
    return {
        'status': last_status,
        'headers': last_headers,
        'locations': locations,
        'body': body,
        'ttfb_ms': ttfb_ms,
        'error': '',
    }


def _parse_cf_trace(body):
    res = {}
    for ln in (body or '').splitlines():
        if '=' in ln:
            k, v = ln.split('=', 1)
            res[k.strip()] = v.strip()
    return res


def _is_cf_challenge(resp):
    body = (resp.get('body') or '').lower()
    hdrs = resp.get('headers') or {}
    return (
        hdrs.get('cf-mitigated', '').lower() == 'challenge'
        or '<title>just a moment...</title>' in body
        or 'attention required! | cloudflare' in body
    )


def _google_terms_matches_country(g_terms, country_code):
    gt_l = (g_terms or '').strip().lower()
    if not gt_l or gt_l == 'unknown':
        return False
    if any(w in gt_l for w in BLOCKED_TERMS_KEYWORDS):
        return False
    cc = (country_code or '').strip().upper()
    prof = COUNTRY_PROFILES.get(cc)
    if prof and prof.get('terms'):
        return any(t in gt_l for t in prof['terms'])
    return True


def _short_terms_code(g_terms):
    gt_l = (g_terms or '').strip().lower()
    if not gt_l or gt_l == 'unknown':
        return '?'
    if 'russia' in gt_l:
        return 'RU'
    if 'belarus' in gt_l:
        return 'BY'
    if 'china' in gt_l:
        return 'CN'
    for cc, prof in COUNTRY_PROFILES.items():
        if any(t in gt_l for t in prof.get('terms', ())):
            return cc
    return g_terms[:8]


def _parse_google_terms_country(body):
    m = re.search(r'Country version:(?:<[^>]+>|\s)*([A-Za-z][A-Za-z &\-\'\.]{1,40})', body or '')
    if not m:
        return 'unknown'
    return re.sub(r'\s+', ' ', m.group(1)).strip(' .,:;')


def _parse_google_one_country(body):
    m = re.search(r'country="([A-Z]{2})"', body or '')
    return m.group(1) if m else 'unknown'


def _parse_google_one_currency(body):
    txt = body or ''
    if not txt:
        return 'unknown'
    # 1. Приоритет: массив тарифов AF_initDataCallback вида ["JPY", 290000000] / ["SGD", ...] / ["SEK", ...]
    counts = {}
    for code in re.findall(r'\["([A-Z]{3})",\s*\d', txt):
        if code in KNOWN_CURRENCIES:
            counts[code] = counts.get(code, 0) + 1
    if counts:
        return max(counts.items(), key=lambda kv: kv[1])[0]

    # 2. Видимые цены на карточках тарифов (игнорируя статический JSON-LD "priceCurrency": "USD")
    sym_rules = (
        (r'(?:S\$|SGD)\s*\d', 'SGD'),
        (r'(?:HK\$|HKD)\s*\d', 'HKD'),
        (r'(?:NT\$|TWD)\s*\d', 'TWD'),
        (r'(?:A\$|AUD)\s*\d', 'AUD'),
        (r'(?:CA\$|C\$|CAD)\s*\d', 'CAD'),
        (r'(?:NZ\$|NZD)\s*\d', 'NZD'),
        (r'(?:¥|￥|JPY)\s*\d', 'JPY'),
        (r'(?:€|EUR)\s*\d|\d[\d,\.\s]*€', 'EUR'),
        (r'(?:£|GBP)\s*\d', 'GBP'),
        (r'(?:CHF)\s*\d|\d[\d,\.\s]*CHF', 'CHF'),
        (r'(?:SEK)\s*\d|\d[\d,\.\s]*SEK', 'SEK'),
        (r'(?:NOK)\s*\d|\d[\d,\.\s]*NOK', 'NOK'),
        (r'(?:DKK)\s*\d|\d[\d,\.\s]*DKK', 'DKK'),
        (r'(?:₹|INR)\s*\d', 'INR'),
        (r'(?:₩|KRW)\s*\d', 'KRW'),
        (r'(?:₽|RUB)\s*\d', 'RUB'),
        (r'(?:₺|TRY)\s*\d', 'TRY'),
        (r'(?:zł|PLN)\s*\d|\d[\d,\.\s]*zł', 'PLN'),
        (r'(?:R\$|BRL)\s*\d', 'BRL'),
        (r'(?:US\$|\$)\s*\d[\d,\.]*\s*(?:/mo|/month|per month)', 'USD'),
    )
    for pat, code in sym_rules:
        if re.search(pat, txt, re.I):
            return code
    if re.search(r'\d[\d,\.\s]*kr\s*(?:/mo|/mån|/month)', txt, re.I):
        return 'SEK'
    return 'unknown'


def _parse_youtube_gl(body):
    m = re.search(r'"GL"\s*:\s*"([A-Z]{2})"', body or '')
    return m.group(1) if m else 'unknown'


def _parse_google_search_captcha(resp):
    status = resp.get('status', 0)
    locs = ' '.join(resp.get('locations') or []).lower()
    body = (resp.get('body') or '').lower()
    if status == 0:
        return 'error', 'Нет сети', f'HTTP 0 ({resp.get("ttfb_ms", 0)} ms)'
    if '/sorry/' in locs or 'sorry/index' in body or 'unusual traffic from your computer network' in body or status == 429:
        return 'warn', 'Капча (/sorry/)', f'HTTP {status} → /sorry/ ({resp.get("ttfb_ms", 0)} ms)'
    if status == 200:
        return 'good', 'Без капчи', f'HTTP 200 ({resp.get("ttfb_ms", 0)} ms)'
    if status in (301, 302, 303, 307, 308):
        if 'consent.google.' in locs:
            return 'good', 'Без капчи (consent)', f'HTTP {status} → consent ({resp.get("ttfb_ms", 0)} ms)'
        return 'warn', f'Редирект {status}', f'HTTP {status} ({resp.get("ttfb_ms", 0)} ms)'
    return 'warn', f'HTTP {status}', f'HTTP {status} ({resp.get("ttfb_ms", 0)} ms)'


def _classify_google_region(g_terms, g_terms_code):
    gt_l = (g_terms or '').strip().lower()
    code = (g_terms_code or '').strip().upper()
    if any(w in gt_l for w in BLOCKED_TERMS_KEYWORDS) or code in BLOCKED_AI_COUNTRIES:
        return 'bad', f'Заблокированный регион Google ({g_terms})'
    if code in EEA_RESTRICTED_COUNTRIES:
        return 'warn', f'ЕЭЗ/ограниченный регион ({g_terms}): часть функций Gemini (Задачи и др.) может быть недоступна'
    if not gt_l or gt_l == 'unknown':
        return 'warn', 'Не удалось определить регион в Google Terms'
    return 'good', ''


def _has_geo_block_redirect(resp):
    locs = ' '.join(resp.get('locations') or []).lower()
    return any(w in locs for w in ('unsupported', 'notavailable', 'not-available', 'available_regions', '/blocked', 'country-not-supported'))


def check_ip_and_ai_services():
    with ThreadPoolExecutor(max_workers=20) as ex:
        f_ipinfo = ex.submit(_curl_request, 'https://ipinfo.io/json', 'GET', None, None, True, 5)
        f_ipquery = ex.submit(_curl_request, 'https://api.ipquery.io/?format=json', 'GET', None, None, True, 5)
        f_ipapi = ex.submit(
            _curl_request,
            'http://ip-api.com/json/?fields=status,countryCode,city,timezone,offset,isp,org,as,proxy,hosting,mobile',
            'GET', None, None, True, 5
        )
        f_cf_fast = ex.submit(_curl_request, 'https://1.1.1.1/cdn-cgi/trace', 'GET', None, None, True, 4)
        # L2: тот же trace по IPv6-адресу Cloudflare — есть ли у ОС внешний IPv6 мимо туннеля
        f_cf_v6 = ex.submit(_curl_request, IPV6_TRACE_URL, 'GET', None, None, False, 3)

        # Раздельная проверка реальной геолокации в Google (устойчиво к сплит-роутингу / WARP)
        f_g_terms = ex.submit(_curl_request, 'https://policies.google.com/terms?hl=en', 'GET', None, None, True, 5)
        f_g_one = ex.submit(_curl_request, 'https://one.google.com/', 'GET', None, None, True, 5)
        f_g_plans = ex.submit(
            _curl_request, 'https://one.google.com/about/plans', 'GET',
            {'Accept-Language': 'en-US,en;q=0.9'}, None, True, 5
        )
        f_yt = ex.submit(_curl_request, 'https://www.youtube.com/', 'GET', None, None, True, 5)
        f_g_search = ex.submit(_curl_request, 'https://www.google.com/search?q=weather', 'GET', None, None, False, 5)
        f_g_gemini = ex.submit(_curl_request, 'https://gemini.google.com/app', 'GET', None, None, False, 5)
        f_g_aistudio = ex.submit(_curl_request, 'https://aistudio.google.com/', 'GET', None, None, False, 5)

        # AI-сервисы и скорость отклика (TTFB)
        f_oai_api = ex.submit(_curl_request, 'https://api.openai.com/v1/models', 'GET', None, None, True, 5)
        f_oai_web = ex.submit(_curl_request, 'https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27', 'GET', None, None, True, 5)
        f_oai_trace = ex.submit(_curl_request, 'https://chatgpt.com/cdn-cgi/trace', 'GET', None, None, True, 5)

        f_cl_api = ex.submit(
            _curl_request, 'https://api.anthropic.com/v1/messages', 'POST',
            {'Content-Type': 'application/json', 'anthropic-version': '2023-06-01'}, '{}', True, 5
        )
        f_cl_trace = ex.submit(_curl_request, 'https://claude.ai/cdn-cgi/trace', 'GET', None, None, True, 5)

        f_gr_api = ex.submit(_curl_request, 'https://api.x.ai/v1/models', 'GET', None, None, True, 5)
        f_gr_trace = ex.submit(_curl_request, 'https://grok.com/cdn-cgi/trace', 'GET', None, None, True, 5)

        f_px_api = ex.submit(
            _curl_request, 'https://api.perplexity.ai/chat/completions', 'POST',
            {'Content-Type': 'application/json'}, '{}', True, 5
        )
        f_px_trace = ex.submit(_curl_request, 'https://www.perplexity.ai/cdn-cgi/trace', 'GET', None, None, True, 5)

        f_ms_api = ex.submit(_curl_request, 'https://api.mistral.ai/v1/models', 'GET', None, None, True, 5)

        r_ipinfo = f_ipinfo.result()
        r_ipquery = f_ipquery.result()
        r_ipapi = f_ipapi.result()
        r_cf_fast = f_cf_fast.result()

        info = {}
        if r_ipinfo['body'].strip().startswith('{'):
            try:
                info = json.loads(r_ipinfo['body'])
            except Exception:
                pass
        iq = {}
        if r_ipquery['body'].strip().startswith('{'):
            try:
                iq = json.loads(r_ipquery['body'])
            except Exception:
                pass
        ia = {}
        if r_ipapi['body'].strip().startswith('{'):
            try:
                ia = json.loads(r_ipapi['body'])
            except Exception:
                pass
        cf_tr = _parse_cf_trace(r_cf_fast['body'])
        r_cf_v6 = f_cf_v6.result()

        ip = info.get('ip') or iq.get('ip') or cf_tr.get('ip') or '?'
        r_pcheck = {'body': ''}
        if ip and ip != '?' and _valid_ip_str(ip):
            r_pcheck = _curl_request(f'https://proxycheck.io/v2/{ip}?vpn=1&asn=1&risk=1', timeout=5)
        pc_data = {}
        if r_pcheck['body'].strip().startswith('{'):
            try:
                pc_raw = json.loads(r_pcheck['body'])
                if pc_raw.get('status') == 'ok' and isinstance(pc_raw.get(ip), dict):
                    pc_data = pc_raw[ip]
            except Exception:
                pass

        r_g_terms = f_g_terms.result()
        r_g_one = f_g_one.result()
        r_g_plans = f_g_plans.result()
        r_yt = f_yt.result()
        r_g_search = f_g_search.result()
        r_g_gemini = f_g_gemini.result()
        r_g_aistudio = f_g_aistudio.result()
        r_oai_api = f_oai_api.result()
        r_oai_web = f_oai_web.result()
        r_oai_trace = f_oai_trace.result()
        r_cl_api = f_cl_api.result()
        r_cl_trace = f_cl_trace.result()
        r_gr_api = f_gr_api.result()
        r_gr_trace = f_gr_trace.result()
        r_px_api = f_px_api.result()
        r_px_trace = f_px_trace.result()
        r_ms_api = f_ms_api.result()

    geo_consensus = analyze_geo_consensus({
        'ipinfo': {'country': info.get('country'), 'tz': info.get('timezone')},
        'ipquery': {'country': iq.get('location', {}).get('country_code'), 'tz': iq.get('location', {}).get('timezone')},
        'ip-api': {'country': ia.get('countryCode'), 'tz': ia.get('timezone')},
        'cloudflare': {'country': cf_tr.get('loc'), 'tz': ''},
    })
    country = geo_consensus['country']
    cf_warp, cf_warp_raw = parse_cf_warp(cf_tr)
    city = info.get('city') or iq.get('location', {}).get('city') or ia.get('city') or '?'
    org_full = info.get('org') or (
        f"{iq.get('isp', {}).get('asn', '')} {iq.get('isp', {}).get('org', '')}".strip()
    ) or ia.get('as') or '?'
    m_asn = re.search(r'\b(AS\d+)\b', org_full or '')
    asn = m_asn.group(1) if m_asn else (iq.get('isp', {}).get('asn') or pc_data.get('asn') or '?')
    org_name = re.sub(r'^AS\d+\s*', '', org_full or '').strip() or ia.get('org') or ia.get('isp') or '?'
    iana_tz = info.get('timezone') or iq.get('location', {}).get('timezone') or ia.get('timezone') or ''
    utc_offset = ia.get('offset') if isinstance(ia.get('offset'), (int, float)) else None
    win_tz = resolve_windows_tz(iana_tz=iana_tz, country_code=country, utc_offset=utc_offset)
    country_name = get_country_display_name(country)

    iq_risk = iq.get('risk') if isinstance(iq.get('risk'), dict) else {}
    is_tor = bool(iq_risk.get('is_tor'))
    is_vpn = bool(iq_risk.get('is_vpn')) or (str(pc_data.get('type', '')).upper() == 'VPN') or (pc_data.get('proxy') == 'yes')
    is_proxy = bool(iq_risk.get('is_proxy')) or bool(ia.get('proxy'))
    is_dc = bool(iq_risk.get('is_datacenter')) or bool(ia.get('hosting')) or ('host' in str(pc_data.get('type', '')).lower())
    is_mobile = bool(iq_risk.get('is_mobile')) or bool(ia.get('mobile'))

    # Эвристика по названию провайдера — только если ни один сервис чистоты не дал флагов
    # (лимит HTTP 429 / сбой). Явный ответ API она не перекрывает: иначе ложный warn у ISP со словом cloud/server.
    risk_apis_answered = bool(pc_data) or bool(iq_risk)  # профильные сервисы риска (proxycheck.io, ipquery.io)
    provider_hint = detect_provider_heuristic(f"{org_full} {org_name} {ia.get('isp', '')} {pc_data.get('provider', '')}")
    hosting_hint = bool(provider_hint['hosting_hint'] and not is_dc and not is_mobile and not risk_apis_answered)
    vpn_hint = bool(provider_hint['vpn_hint'] and not is_vpn and not risk_apis_answered)

    scores = []
    if isinstance(pc_data.get('risk'), (int, float)):
        scores.append(int(pc_data['risk']))
    if isinstance(iq_risk.get('risk_score'), (int, float)):
        scores.append(int(iq_risk['risk_score']))
    risk_score = max(scores) if scores else None

    flags = []
    if is_tor:
        flags.append('Tor')
    if is_vpn:
        flags.append('VPN')
    elif vpn_hint:
        flags.append('VPN*')
    if is_proxy:
        flags.append('Proxy')
    if is_dc:
        flags.append('Datacenter/Hosting')
    elif hosting_hint:
        flags.append('Hosting*')
    if is_mobile:
        flags.append('Mobile')
    if cf_warp:
        flags.append('WARP')
    if not flags and ip != '?':
        flags.append('Residential')
    ip_type = (
        'Datacenter/Hosting' if is_dc else (
            'Tor' if is_tor else (
                'VPN' if is_vpn else (
                    'Proxy' if is_proxy else (
                        'Mobile' if is_mobile else (
                            'VPN (по провайдеру)*' if vpn_hint else (
                                'Hosting (по провайдеру)*' if hosting_hint else (
                                    'Residential' if ip != '?' else '?'
                                )
                            )
                        )
                    )
                )
            )
        )
    )
    ip_short_type = (
        'VPS' if is_dc else (
            'VPN' if is_vpn else (
                'Proxy' if is_proxy else (
                    'Tor' if is_tor else (
                        'Mobile' if is_mobile else (
                            'VPN*' if vpn_hint else (
                                'VPS*' if hosting_hint else 'Res'
                            )
                        )
                    )
                )
            )
        )
    )

    if ip == '?' or country in BLOCKED_AI_COUNTRIES or is_tor or (risk_score is not None and risk_score >= 67):
        clean_level = 'bad'
    elif is_vpn or is_proxy or is_dc or vpn_hint or hosting_hint or (risk_score is not None and risk_score >= 33):
        clean_level = 'warn'
    else:
        clean_level = 'good'

    if clean_level == 'good':
        clean_label = f"Чистый (риск {risk_score if risk_score is not None else 0}/100, {ip_type})"
    elif clean_level == 'warn':
        r_txt = f"риск {risk_score}/100, " if risk_score is not None else ''
        clean_label = f"Средний ({r_txt}{', '.join(flags)})"
    else:
        r_txt = f"риск {risk_score}/100, " if risk_score is not None else ''
        why = 'страна в блоке' if country in BLOCKED_AI_COUNTRIES else (', '.join(flags) or 'нет сети')
        clean_label = f"Грязный ({r_txt}{why})"

    # --- 1. Google AI + раздельная геолокация (сплит-роутинг / WARP) ---
    g_terms = _parse_google_terms_country(r_g_terms['body'])
    g_terms_code = _short_terms_code(g_terms)
    g_one = _parse_google_one_country(r_g_one['body'])
    if g_one == 'unknown':
        g_one = _parse_google_one_country(r_g_plans['body'])
    g_one_currency = _parse_google_one_currency(r_g_plans['body'])
    yt_gl = _parse_youtube_gl(r_yt['body'])
    g_search_level, g_search_label, g_search_detail = _parse_google_search_captcha(r_g_search)

    gem_locs = ' '.join(r_g_gemini['locations']).lower()
    gem_ok = r_g_gemini['status'] in (200, 301, 302, 303, 307, 308) and not any(
        w in gem_locs for w in ('/faq', 'unsupported', 'notavailable', 'not-available')
    )
    ais_locs = ' '.join(r_g_aistudio['locations']).lower()
    ais_ok = r_g_aistudio['status'] in (200, 301, 302, 303, 307, 308) and not any(
        w in ais_locs for w in ('available_regions', 'unsupported', 'notavailable')
    )

    g_reg_level, g_reg_warning = _classify_google_region(g_terms, g_terms_code)
    g_one_blocked = g_one in BLOCKED_AI_COUNTRIES
    g_one_restricted = g_one in EEA_RESTRICTED_COUNTRIES
    if not g_reg_warning and g_one_restricted:
        g_reg_warning = f'Google One в ограниченном/ЕЭЗ регионе ({g_one}): часть функций Gemini может быть ограничена'

    # Сплит-роутинг: базовый IP (ipinfo) != реальная страна в Google Terms / Google One
    known_google_cc = g_terms_code if (len(g_terms_code) == 2 and g_terms_code.isalpha()) else (g_one if g_one != 'unknown' else '')
    split_routing = bool(
        country not in ('?', '')
        and known_google_cc
        and (
            (len(g_terms_code) == 2 and g_terms_code != country)
            or (g_one != 'unknown' and g_one != country)
        )
    )

    if (
        g_reg_level == 'bad'
        or g_one_blocked
        or not gem_ok
        or not ais_ok
        or r_g_terms['status'] == 0
    ):
        g_level = 'bad'
        g_short = 'БЛОК' if (g_reg_level == 'bad' or g_one_blocked or not gem_ok or not ais_ok) else 'Ошибка'
    elif g_reg_level == 'warn' or g_one_restricted:
        g_level = 'warn'
        g_short = f"ЕЭЗ ({g_terms_code})" if g_terms_code in EEA_RESTRICTED_COUNTRIES else f"Огр. ({g_terms_code})"
    elif known_google_cc and (g_one == 'unknown' or g_one == known_google_cc):
        g_level = 'good'
        g_short = f'OK ({known_google_cc})'
    else:
        g_level = 'warn'
        g_short = f"{g_terms_code}/One:{g_one}"

    g_ttfb = r_g_gemini['ttfb_ms']
    one_cur_txt = f"{g_one} ({g_one_currency})" if g_one_currency != 'unknown' else g_one
    g_detail = (
        f"Terms: {g_terms} [{g_terms_code}] | One: {one_cur_txt} | YT: {yt_gl} | "
        f"Search: {g_search_label} | "
        f"Gemini: {'OK' if gem_ok else 'Блок/редирект'} (HTTP {r_g_gemini['status']}, {r_g_gemini['ttfb_ms']} ms) | "
        f"AI Studio: {'OK' if ais_ok else 'Блок/редирект'} (HTTP {r_g_aistudio['status']}, {r_g_aistudio['ttfb_ms']} ms)"
    )

    # --- 2. ChatGPT / OpenAI ---
    oai_tr = _parse_cf_trace(r_oai_trace['body'])
    oai_loc = oai_tr.get('loc', '?')
    oai_api_body = r_oai_api['body'].lower()
    oai_web_body = r_oai_web['body'].lower()
    oai_geo_block = (
        'unsupported_country' in oai_api_body
        or 'unsupported_country' in oai_web_body
        or _has_geo_block_redirect(r_oai_api)
        or _has_geo_block_redirect(r_oai_web)
        or oai_loc in BLOCKED_AI_COUNTRIES
    )
    oai_api_ok = r_oai_api['status'] in (200, 401) and not oai_geo_block
    oai_web_ok = r_oai_web['status'] in (200, 401) and not oai_geo_block
    oai_web_cf = _is_cf_challenge(r_oai_web)
    if oai_geo_block or r_oai_api['status'] in (403, 451):
        oai_level, oai_short = 'bad', f"БЛОК ({oai_loc})"
    elif oai_api_ok and oai_web_ok:
        oai_level, oai_short = 'good', f"OK ({oai_loc})"
    elif oai_api_ok and oai_web_cf:
        oai_level, oai_short = 'warn', f"CF-чек ({oai_loc})"
    elif r_oai_api['status'] == 0:
        oai_level, oai_short = 'bad', 'Нет сети'
    else:
        oai_level, oai_short = 'warn', f"HTTP {r_oai_api['status']}/{r_oai_web['status']}"
    oai_ttfb = r_oai_api['ttfb_ms']
    oai_detail = (
        f"CF: {oai_loc} ({oai_tr.get('colo', '?')}) | "
        f"API: HTTP {r_oai_api['status']} ({r_oai_api['ttfb_ms']} ms) | "
        f"Web: HTTP {r_oai_web['status']} ({'OK' if oai_web_ok else ('CF-капча' if oai_web_cf else 'блок/ошибка')}, {r_oai_web['ttfb_ms']} ms)"
    )

    # --- 3. Claude / Anthropic ---
    cl_tr = _parse_cf_trace(r_cl_trace['body'])
    cl_loc = cl_tr.get('loc', '?')
    cl_body = r_cl_api['body'].lower()
    cl_geo_block = (
        r_cl_api['status'] in (403, 451)
        or _has_geo_block_redirect(r_cl_api)
        or 'not available' in cl_body
        or 'region' in cl_body
        or cl_loc in BLOCKED_AI_COUNTRIES
    )
    cl_ok = r_cl_api['status'] in (200, 400, 401) and not cl_geo_block
    if cl_geo_block:
        cl_level, cl_short = 'bad', f"БЛОК ({cl_loc})"
    elif cl_ok:
        cl_level, cl_short = 'good', f"OK ({cl_loc})"
    elif r_cl_api['status'] == 0:
        cl_level, cl_short = 'bad', 'Нет сети'
    else:
        cl_level, cl_short = 'warn', f"HTTP {r_cl_api['status']}"
    cl_ttfb = r_cl_api['ttfb_ms']
    cl_detail = (
        f"CF: {cl_loc} ({cl_tr.get('colo', '?')}) | "
        f"API: HTTP {r_cl_api['status']} ({'OK' if cl_ok else 'блок/ошибка'}, {cl_ttfb} ms)"
    )

    # --- 4. Grok / xAI ---
    gr_tr = _parse_cf_trace(r_gr_trace['body'])
    gr_loc = gr_tr.get('loc', '?')
    gr_geo_block = r_gr_api['status'] in (403, 451) or _has_geo_block_redirect(r_gr_api) or gr_loc in BLOCKED_AI_COUNTRIES
    gr_ok = r_gr_api['status'] in (200, 401) and not gr_geo_block
    if gr_geo_block:
        gr_level, gr_short = 'bad', f"БЛОК ({gr_loc})"
    elif gr_ok:
        gr_level, gr_short = 'good', f"OK ({gr_loc})"
    elif r_gr_api['status'] == 0:
        gr_level, gr_short = 'bad', 'Нет сети'
    else:
        gr_level, gr_short = 'warn', f"HTTP {r_gr_api['status']}"
    gr_ttfb = r_gr_api['ttfb_ms']
    gr_detail = (
        f"CF: {gr_loc} ({gr_tr.get('colo', '?')}) | "
        f"API: HTTP {r_gr_api['status']} ({'OK' if gr_ok else 'блок/ошибка'}, {gr_ttfb} ms)"
    )

    # --- 5. Perplexity ---
    px_tr = _parse_cf_trace(r_px_trace['body'])
    px_loc = px_tr.get('loc', '?')
    px_cf = _is_cf_challenge(r_px_api)
    px_geo_block = (
        (r_px_api['status'] in (403, 451) and not px_cf)
        or _has_geo_block_redirect(r_px_api)
        or px_loc in BLOCKED_AI_COUNTRIES
    )
    px_ok = r_px_api['status'] in (200, 400, 401) and not px_geo_block
    if px_geo_block:
        px_level, px_short = 'bad', f"БЛОК ({px_loc})"
    elif px_ok:
        px_level, px_short = 'good', f"OK ({px_loc})"
    elif px_cf:
        px_level, px_short = 'warn', f"CF-чек ({px_loc})"
    elif r_px_api['status'] == 0:
        px_level, px_short = 'bad', 'Нет сети'
    else:
        px_level, px_short = 'warn', f"HTTP {r_px_api['status']}"
    px_ttfb = r_px_api['ttfb_ms']
    px_detail = (
        f"CF: {px_loc} ({px_tr.get('colo', '?')}) | "
        f"API: HTTP {r_px_api['status']} ({'OK' if px_ok else ('CF-капча' if px_cf else 'блок/ошибка')}, {px_ttfb} ms)"
    )

    # --- 6. Mistral ---
    ms_geo_block = r_ms_api['status'] in (403, 451) or _has_geo_block_redirect(r_ms_api) or country in BLOCKED_AI_COUNTRIES
    ms_ok = r_ms_api['status'] in (200, 401) and not ms_geo_block
    if ms_geo_block:
        ms_level, ms_short = 'bad', 'БЛОК'
    elif ms_ok:
        ms_level, ms_short = 'good', 'OK'
    elif r_ms_api['status'] == 0:
        ms_level, ms_short = 'bad', 'Нет сети'
    else:
        ms_level, ms_short = 'warn', f"HTTP {r_ms_api['status']}"
    ms_ttfb = r_ms_api['ttfb_ms']
    ms_detail = f"API: HTTP {r_ms_api['status']} ({'OK' if ms_ok else 'блок/ошибка'}, {ms_ttfb} ms)"

    services = [
        {'key': 'google', 'name': 'Google AI', 'level': g_level, 'short': g_short, 'region': known_google_cc or g_terms_code, 'ttfb_ms': g_ttfb, 'detail': g_detail},
        {'key': 'chatgpt', 'name': 'ChatGPT', 'level': oai_level, 'short': oai_short, 'region': oai_loc, 'ttfb_ms': oai_ttfb, 'detail': oai_detail},
        {'key': 'claude', 'name': 'Claude', 'level': cl_level, 'short': cl_short, 'region': cl_loc, 'ttfb_ms': cl_ttfb, 'detail': cl_detail},
        {'key': 'grok', 'name': 'Grok', 'level': gr_level, 'short': gr_short, 'region': gr_loc, 'ttfb_ms': gr_ttfb, 'detail': gr_detail},
        {'key': 'perplexity', 'name': 'Perplexity', 'level': px_level, 'short': px_short, 'region': px_loc, 'ttfb_ms': px_ttfb, 'detail': px_detail},
        {'key': 'mistral', 'name': 'Mistral', 'level': ms_level, 'short': ms_short, 'region': country, 'ttfb_ms': ms_ttfb, 'detail': ms_detail},
    ]

    any_service_bad = any(s['level'] == 'bad' for s in services)
    ipv6 = analyze_ipv6_exposure(
        _parse_cf_trace(r_cf_v6['body']) if r_cf_v6.get('status') == 200 else {}, country,
    )
    overall_ok = (
        g_level == 'good' and not any_service_bad and clean_level != 'bad'
        and country not in BLOCKED_AI_COUNTRIES and not ipv6['leak']
    )

    return {
        'ok': overall_ok,
        'ip': ip,
        'ipinfo_country': country,
        'country_name': country_name,
        'city': city,
        'asn': asn,
        'org_name': org_name,
        'org': org_full,
        'ip_type': ip_type,
        'ip_short_type': ip_short_type,
        'iana_tz': iana_tz,
        'utc_offset': utc_offset,
        'win_tz': win_tz,
        'g_terms': g_terms,
        'g_terms_code': g_terms_code,
        'g_terms_ms': r_g_terms['ttfb_ms'],
        'g_one': g_one,
        'g_one_ms': r_g_one['ttfb_ms'],
        'g_one_currency': g_one_currency,
        'g_plans_ms': r_g_plans['ttfb_ms'],
        'yt_gl': yt_gl,
        'yt_ms': r_yt['ttfb_ms'],
        'g_search_level': g_search_level,
        'g_search_label': g_search_label,
        'g_search_detail': g_search_detail,
        'g_search_status': r_g_search['status'],
        'g_search_ms': r_g_search['ttfb_ms'],
        'g_gemini_status': r_g_gemini['status'],
        'g_gemini_ok': gem_ok,
        'g_gemini_ms': r_g_gemini['ttfb_ms'],
        'g_aistudio_status': r_g_aistudio['status'],
        'g_aistudio_ok': ais_ok,
        'g_aistudio_ms': r_g_aistudio['ttfb_ms'],
        'g_region_level': g_reg_level,
        'g_region_warning': g_reg_warning,
        'split_routing': split_routing,
        'ipv6_exposed': ipv6['exposed'],
        'ipv6_ip': ipv6['ip'],
        'ipv6_country': ipv6['country'],
        'ipv6_leak': ipv6['leak'],
        'geo_mismatch': geo_consensus['mismatch'],
        'geo_country_mismatch': geo_consensus['country_mismatch'],
        'geo_mismatch_summary': geo_consensus['mismatch_summary'],
        'geo_sources': geo_consensus['countries_by_source'],
        'cf_warp': cf_warp,
        'cf_warp_raw': cf_warp_raw,
        'hosting_hint': hosting_hint,
        'vpn_hint': vpn_hint,
        'clean_level': clean_level,
        'clean_label': clean_label,
        'risk_score': risk_score,
        'flags': flags,
        'pc_type': pc_data.get('type', '?'),
        'pc_proxy': pc_data.get('proxy', '?'),
        'pc_risk': pc_data.get('risk', '?'),
        'iq_risk': iq_risk.get('risk_score', '?'),
        'services': services,
        'any_service_bad': any_service_bad,
    }

