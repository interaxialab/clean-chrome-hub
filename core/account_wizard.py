"""REG-1: оценка готовности к регистрации Google-аккаунта под регион VPN (без Tkinter и без сети).

Модуль только анализирует уже собранные данные (check_ip_and_ai_services / check_registration_proxy)
и честно называет риски. Он не обходит SMS-проверку и антифрод Google."""
import re

from core.chrome_engine import get_country_display_name
from core.constants import BLOCKED_AI_COUNTRIES
from core.ip_checker import (
    _classify_google_region,
    _google_terms_matches_country,
    _short_terms_code,
    detect_provider_heuristic,
)

GOOGLE_SIGNUP_URL = 'https://accounts.google.com/signup?hl=en'
GOOGLE_SIGNIN_URL = 'https://accounts.google.com/'
GOOGLE_TERMS_VERIFY_URL = 'https://policies.google.com/terms?hl=en'
GOOGLE_COUNTRY_FORM_URL = 'https://policies.google.com/country-association-form'

_ALLOWED_HL = ('en', 'ja', 'de', 'nl', 'fr', 'es', 'ko', 'en-GB', 'en-US')
# Этих стран нет в COUNTRY_PROFILES (под них Chrome не настраивается), но назвать их в карточке нужно
_BLOCKED_NAMES = {
    'RU': 'Россия', 'BY': 'Беларусь', 'CN': 'Китай', 'KP': 'КНДР', 'IR': 'Иран', 'SY': 'Сирия', 'CU': 'Куба',
}
_RISKY_IP_RE = re.compile(r'hosting|datacenter|vpn|proxy|tor\b|warp', re.I)


def build_signup_url(mode='signup', hl='en'):
    """URL страницы Google по сценарию; hl — только из белого списка, неизвестный mode -> ValueError."""
    lang = hl if hl in _ALLOWED_HL else 'en'
    urls = {
        'signup': GOOGLE_SIGNUP_URL.replace('hl=en', f'hl={lang}'),
        'signin': GOOGLE_SIGNIN_URL,
        'verify_terms': GOOGLE_TERMS_VERIFY_URL.replace('hl=en', f'hl={lang}'),
        'country_form': GOOGLE_COUNTRY_FORM_URL,
    }
    if mode not in urls:
        raise ValueError(f'Неизвестный сценарий: {mode}')
    return urls[mode]


def _clean_country(code):
    """2 латинские буквы или '' (Cloudflare отдаёт XX, когда страна неизвестна, и T1 для Tor)."""
    cc = str(code or '').strip().upper()
    return cc if re.fullmatch(r'[A-Z]{2}', cc) and cc != 'XX' else ''


def build_default_account_name(country_code, next_num=None, is_vault=True):
    cc = _clean_country(country_code) or 'VPN'
    if isinstance(next_num, int) and not isinstance(next_num, bool) and next_num > 0:
        return f"{'Google' if is_vault else 'Аккаунт'} {cc} #{next_num}"
    return f'Аккаунт {cc}'


def next_account_number(existing_names, country_code, is_vault=True):
    """Следующий свободный номер для имён вида «Google JP #N»."""
    prefix = build_default_account_name(country_code, 1, is_vault)[:-1]
    nums = [int(n[len(prefix):]) for n in existing_names or ()
            if isinstance(n, str) and n.startswith(prefix) and re.fullmatch(r'[0-9]{1,6}', n[len(prefix):])]
    return max(nums, default=0) + 1


def classify_ip_type(src):
    """'residential' | 'datacenter' | 'unknown' по данным проверки IP (или прокси)."""
    flags = [str(f) for f in (src.get('flags') or ())]
    pc_type = str(src.get('pc_type') or '')
    if any(_RISKY_IP_RE.search(t) for t in flags + [pc_type]):
        return 'datacenter'
    hint = detect_provider_heuristic(f"{src.get('org') or ''} {src.get('org_name') or ''}")
    if src.get('clean_level') == 'good':
        # Ответ сервисов репутации важнее догадки по названию провайдера
        return 'residential'
    if hint['hosting_hint'] or hint['vpn_hint']:
        return 'datacenter'
    return 'unknown'


def evaluate_registration_readiness(ip_state, proxy_geo=None, target_region=None, options=None):
    """Готовность к регистрации: {'level', 'can_launch', 'country', ..., 'checks', 'advisories'}.

    proxy_geo (прокси создаваемого аккаунта) полностью заменяет данные системной сети: Google увидит
    IP прокси, поэтому системные страна, Google Terms и репутация IP к регистрации не относятся.
    options: is_vault, kill_switch, doh, geo_sync, speech_block, vpn_guard (шлюз реально доступен),
    has_custom_proxy, proxy_failed (прокси не ответил — fail-closed)."""
    opts = options or {}
    reg = target_region or {}
    has_proxy = bool(opts.get('has_custom_proxy') or proxy_geo)
    src = (proxy_geo or None) if has_proxy else (ip_state or None)
    checks = []

    def add(key, status, title, detail):
        checks.append({'key': key, 'status': status, 'title': title, 'detail': detail})

    country, tz, ip_type = '', '', 'unknown'
    if src:
        country = _clean_country(src.get('country') if has_proxy else src.get('ipinfo_country'))
        tz = str(src.get('iana_tz') or src.get('timezone') or '').strip()
    country_name = (_BLOCKED_NAMES.get(country) or get_country_display_name(country)) if country else ''
    country_label = f'{country} — {country_name}' if country_name != country else country
    target_cc = _clean_country(reg.get('country'))

    # 1. Страна выхода
    if src is None:
        if has_proxy and opts.get('proxy_failed'):
            add('exit_country', 'block', 'Прокси не отвечает',
                'Проверьте адрес, порт, логин и пароль прокси. Без ответа прокси страну выхода определить нельзя.')
        elif has_proxy:
            add('exit_country', 'warn', 'Прокси ещё не проверен', 'Нажмите «Проверить готовность».')
        else:
            add('exit_country', 'warn', 'Проверка IP не завершена', 'Нажмите «Проверить готовность».')
    elif not country:
        add('exit_country', 'block', 'Страна выхода не определена',
            'Нет сети или гео-сервисы не ответили — проверьте VPN или прокси.')
    elif country in BLOCKED_AI_COUNTRIES:
        add('exit_country', 'block', f'Страна выхода: {country_label}',
            'Страна в списке ограничений — включите зарубежный VPN или укажите зарубежный прокси.')
    elif target_cc and target_cc != country:
        add('exit_country', 'warn', f'Страна выхода: {country}, а регион Хаба: {target_cc}',
            'Регион выбран вручную и не совпадает с IP. Верните «Авто (по VPN)» или смените сервер.')
    else:
        add('exit_country', 'ok', f'Страна выхода: {country_label}', '')

    # 2. Google Terms
    terms = str((src or {}).get('g_terms') or '').strip()
    terms_code = str((src or {}).get('g_terms_code') or '').strip().upper()
    if not terms_code and terms:
        terms_code = _short_terms_code(terms).upper()
    terms_known = terms_code not in ('', '?', 'UNKNOWN') or terms.lower() not in ('', 'unknown')
    if terms_known:
        if _classify_google_region(terms, terms_code)[0] == 'bad':
            add('google_terms', 'block', f'Google Terms: {terms or terms_code}',
                f'Google видит заблокированный регион ({terms or terms_code}) — аккаунт привяжется к нему. Смените сервер VPN.')
        elif country and not (_google_terms_matches_country(terms, country) or terms_code == country):
            add('google_terms', 'warn', f'Google Terms: {terms or terms_code}, а IP: {country}',
                'Google считает страну по-своему — аккаунт может получить регион из Google Terms.')
        else:
            add('google_terms', 'ok', f'Google Terms: {terms or terms_code}', '')
    elif terms or terms_code:
        add('google_terms', 'warn', 'Google Terms: страна не определена',
            'Неизвестно, какой регион видит Google. Повторите проверку.')

    # 3. Тип IP
    if src:
        ip_type = classify_ip_type(src)
        if ip_type == 'residential':
            add('ip_reputation', 'ok', 'IP: резидентский', 'Риск запроса SMS ниже, но Google может запросить её всё равно.')
        elif ip_type == 'datacenter':
            add('ip_reputation', 'warn', 'IP: датацентр или VPN',
                'Google может запросить SMS. Не вводите номер +7: регион аккаунта часто привязывается к РФ.')
        else:
            add('ip_reputation', 'warn', 'IP: тип не определён',
                'Сервисы репутации не подтвердили, что IP чистый. Google может запросить SMS; не вводите номер +7.')

    # 4. IPv6 — всегда свойство системной сети, даже когда аккаунт идёт через прокси
    if (ip_state or {}).get('ipv6_leak'):
        if has_proxy or opts.get('vpn_guard'):
            add('ipv6', 'warn', 'IPv6-утечка перекрыта',
                f"Система выходит по IPv6 мимо VPN, но браузер пойдёт через {'прокси' if has_proxy else 'шлюз VPN Guard'}.")
        else:
            add('ipv6', 'block', 'Утечка IPv6 мимо VPN',
                'Включите VPN Guard (нужен TUN-адаптер), задайте прокси или выключите IPv6 у адаптера.')
    elif ip_state:
        add('ipv6', 'ok', 'IPv6: утечки нет', '')

    # 5. Изоляция
    if opts.get('is_vault'):
        add('isolation', 'ok', 'Изолированный Сейф', 'Ноль общих кук и Local State с другими профилями.')
    else:
        add('isolation', 'warn', 'Обычный профиль',
            'Делит User Data с другими профилями Chrome — для нового аккаунта лучше Сейф.')

    # 6. Слои защиты
    off = [name for key, name in (
        ('kill_switch', 'Kill-Switch'), ('doh', 'DoH'), ('geo_sync', 'Регион Windows'),
        ('speech_block', 'Скрытие TTS-голосов'),
    ) if not opts.get(key)]
    if off:
        add('hardening', 'warn', 'Выключены слои защиты', f"{', '.join(off)} — включаются в «Опции ▾».")
    else:
        add('hardening', 'ok', 'Слои защиты включены', '')

    statuses = {c['status'] for c in checks}
    level = 'block' if 'block' in statuses else ('warn' if 'warn' in statuses else 'ready')
    if level == 'block':
        headline = 'Регистрация заблокирована'
    elif src is None:
        headline = 'Сначала проверьте готовность'
    elif level == 'warn':
        headline = f'Можно регистрировать под {country}, но есть риски'
    else:
        headline = f'Готово к регистрации под {country}'
    return {
        'level': level,
        'can_launch': level != 'block',
        'country': country,
        'country_name': country_name,
        'country_label': country_label,
        'timezone': tz,
        'ip_type': ip_type,
        'headline': headline,
        'checks': checks,
        'advisories': [
            'SMS-проверку решает Google, Хаб её не отключает. Номер +7 часто привязывает аккаунт к РФ.',
            'Первые 72 часа лучше не менять страну VPN и не добавлять российскую карту.',
        ],
    }
