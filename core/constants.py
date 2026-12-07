"""Центральные константы, пути, профили стран, маппинг часовых поясов и настройки темы.
Редактируйте этот файл, чтобы добавить новые страны, домены, пути или поменять репозиторий форка."""

import datetime
import os
import tempfile

from core.ui_oled import OLED_TAG_COLORS, OLED_TOKENS

APP_VERSION = '1.8.0'
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_PATH = os.path.join(APP_DIR, 'icon.ico')
# Новогодняя тема (снег поверх окна) автоматически выключается с этой локальной даты включительно
SEASONAL_THEME_END_DATE = datetime.date(2027, 3, 1)
GITHUB_REPO = os.environ.get('CLEAN_CHROME_GITHUB_REPO', 'interaxialab/clean-chrome-hub')
GITHUB_LATEST_RELEASE_API = f'https://api.github.com/repos/{GITHUB_REPO}/releases/latest'
# Открытые ключи Ed25519 (hex), которыми подписан SHA256SUMS релиза (tools/sign_release.py).
# Автообновление ставит только релизы с верной подписью одним из этих ключей. В форке
# создайте свои ключи (python tools\sign_release.py keygen) и замените значения здесь.
UPDATE_SIGNING_PUBKEYS = (
    # основной ключ мейнтейнера (хранится на его ПК)
    '9a676975fbb371674bcafd68bc2a0514c58b754550a1ac7f20e4b7a92947afb1',
    # резервный ключ (хранится отдельно, офлайн) — на случай потери основного
    'abda8c7785e326a36424bc3fa4f8573dc5141944f2021d93220c7094f11a3ab2',
)
TELEGRAM_CHAT_URL = 'https://t.me/+73KogL_TiNg0NTYy'
TELEGRAM_TOPIC_URL = 'https://t.me/c/5784026794/2'

CHROME_CANDIDATES = [
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
]
USER_DATA_DIR = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Google', 'Chrome', 'User Data')
ISO_DIR = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Google', 'Chrome', 'AI_Isolated_Session')
TEMP_DIR = tempfile.gettempdir()
CONFIG_DIR = os.path.join(os.environ.get('LOCALAPPDATA') or TEMP_DIR, 'CleanChromeHub')
CONFIG_PATH = os.path.join(CONFIG_DIR, 'config.json')
RECOVERY_PATH = os.path.join(CONFIG_DIR, 'timezone_recovery.json')
SHIELD_BACKUP_PATH = os.path.join(CONFIG_DIR, 'shield_backup.json')
VAULTS_DIR = os.path.join(CONFIG_DIR, 'vaults')
TRASH_DIR = os.path.join(CONFIG_DIR, 'trash')
BACKUP_DIR = os.path.join(CONFIG_DIR, 'backup_prev')
IPC_SIGNAL_PATH = os.path.join(TEMP_DIR, 'clean_chrome_ipc.json')
EVENT_LOG_PATH = os.path.join(CONFIG_DIR, 'events.log')

GEO_HARDEN_DISABLE_FEATURES = 'WinrtGeolocationImplementation,SensorExtraClasses,GenericSensorExtraClasses'
DEFAULT_DOH_TEMPLATE = 'https://cloudflare-dns.com/dns-query'

LOCK_ALL = os.path.join(TEMP_DIR, 'clean_chrome_tz_all.pid')
LOCK_PID = os.path.join(TEMP_DIR, 'clean_chrome_tz_pid.pid')
LEGACY_LOCK_ALL = os.path.join(TEMP_DIR, 'interaxia_tz_all.pid')
LEGACY_LOCK_PID = os.path.join(TEMP_DIR, 'interaxia_tz_pid.pid')
WATCH_PY = os.path.join(TEMP_DIR, 'clean_chrome_watch.py')
KILL_EVENT_PATH = os.path.join(TEMP_DIR, 'clean_chrome_kill_event.json')

BLOCKED_AI_COUNTRIES = {'RU', 'BY', 'CN', 'KP', 'IR', 'SY', 'CU'}
BLOCKED_TERMS_KEYWORDS = ('russia', 'belarus', 'china', 'north korea', 'iran', 'syria', 'cuba')
EEA_RESTRICTED_COUNTRIES = {
    'AT', 'BE', 'BG', 'HR', 'CY', 'CZ', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU',
    'IE', 'IT', 'LV', 'LT', 'LU', 'MT', 'NL', 'PL', 'PT', 'RO', 'SK', 'SI', 'ES',
    'SE', 'IS', 'LI', 'NO', 'GB', 'CH', 'NG',
}
KNOWN_CURRENCIES = {
    'USD', 'JPY', 'EUR', 'GBP', 'SGD', 'SEK', 'NOK', 'DKK', 'CHF', 'CAD', 'AUD',
    'NZD', 'KRW', 'HKD', 'TWD', 'INR', 'AED', 'ILS', 'BRL', 'MXN', 'ARS', 'CLP',
    'PLN', 'CZK', 'HUF', 'RON', 'BGN', 'TRY', 'UAH', 'KZT', 'GEL', 'AMD', 'ZAR',
    'VND', 'THB', 'MYR', 'IDR', 'PHP', 'NGN', 'RUB', 'BYN', 'CNY',
}
DEFAULT_SAFE_COUNTRY = 'US'

THEME = {
    'bg': OLED_TOKENS['bg'],
    'card': OLED_TOKENS['card'],
    'surface': OLED_TOKENS['surface'],
    'border': OLED_TOKENS['border'],
    'border_strong': OLED_TOKENS['border_strong'],
    'btn': OLED_TOKENS['btn'],
    'btn_alt': OLED_TOKENS['btn_alt'],
    'btn_hover': OLED_TOKENS['btn_hover'],
    'fg': OLED_TOKENS['fg'],
    'fg_sec': OLED_TOKENS['fg_sec'],
    'muted': OLED_TOKENS['muted'],
    'accent': OLED_TOKENS['accent'],
    'accent_fg': OLED_TOKENS['accent_fg'],
    'good': OLED_TOKENS['good'],
    'warn': OLED_TOKENS['warn'],
    'bad': OLED_TOKENS['bad'],
    'badge_good_bg': OLED_TOKENS['good_bg'],
    'badge_warn_bg': OLED_TOKENS['warn_bg'],
    'badge_bad_bg': OLED_TOKENS['bad_bg'],
}

PROFILE_COLORS = {
    k: {
        'name': v['label'],
        'bg': v['pill_bg'],
        'fg': v['pill_fg'],
        'dot': v['dot'],
    }
    for k, v in OLED_TAG_COLORS.items()
}
PROFILE_COLOR_ORDER = ('none', 'green', 'blue', 'yellow', 'orange', 'red', 'purple', 'cyan')


COUNTRY_PROFILES = {
    'JP': {'name': 'Япония', 'lang': 'en-US', 'accept_lang': 'en-US,ja-JP,ja,en', 'default_tz': 'Tokyo Standard Time', 'terms': ('japan',)},
    'US': {'name': 'США', 'lang': 'en-US', 'accept_lang': 'en-US,en', 'default_tz': 'Eastern Standard Time', 'terms': ('united states',)},
    'GB': {'name': 'Великобритания', 'lang': 'en-GB', 'accept_lang': 'en-GB,en-US,en', 'default_tz': 'GMT Standard Time', 'terms': ('united kingdom',)},
    'NL': {'name': 'Нидерланды', 'lang': 'en-US', 'accept_lang': 'en-US,nl-NL,nl,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('netherlands',)},
    'DE': {'name': 'Германия', 'lang': 'en-US', 'accept_lang': 'en-US,de-DE,de,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('germany',)},
    'FR': {'name': 'Франция', 'lang': 'en-US', 'accept_lang': 'en-US,fr-FR,fr,en', 'default_tz': 'Romance Standard Time', 'terms': ('france',)},
    'SG': {'name': 'Сингапур', 'lang': 'en-US', 'accept_lang': 'en-US,en-SG,en', 'default_tz': 'Singapore Standard Time', 'terms': ('singapore',)},
    'FI': {'name': 'Финляндия', 'lang': 'en-US', 'accept_lang': 'en-US,fi-FI,fi,en', 'default_tz': 'FLE Standard Time', 'terms': ('finland',)},
    'CA': {'name': 'Канада', 'lang': 'en-US', 'accept_lang': 'en-CA,en-US,en', 'default_tz': 'Eastern Standard Time', 'terms': ('canada',)},
    'CH': {'name': 'Швейцария', 'lang': 'en-US', 'accept_lang': 'en-US,de-CH,fr-CH,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('switzerland',)},
    'SE': {'name': 'Швеция', 'lang': 'en-US', 'accept_lang': 'en-US,sv-SE,sv,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('sweden',)},
    'NO': {'name': 'Норвегия', 'lang': 'en-US', 'accept_lang': 'en-US,nb-NO,no,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('norway',)},
    'AT': {'name': 'Австрия', 'lang': 'en-US', 'accept_lang': 'en-US,de-AT,de,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('austria',)},
    'PL': {'name': 'Польша', 'lang': 'en-US', 'accept_lang': 'en-US,pl-PL,pl,en', 'default_tz': 'Central European Standard Time', 'terms': ('poland',)},
    'CZ': {'name': 'Чехия', 'lang': 'en-US', 'accept_lang': 'en-US,cs-CZ,cs,en', 'default_tz': 'Central Europe Standard Time', 'terms': ('czech',)},
    'SK': {'name': 'Словакия', 'lang': 'en-US', 'accept_lang': 'en-US,sk-SK,en', 'default_tz': 'Central Europe Standard Time', 'terms': ('slovakia',)},
    'ES': {'name': 'Испания', 'lang': 'en-US', 'accept_lang': 'en-US,es-ES,es,en', 'default_tz': 'Romance Standard Time', 'terms': ('spain',)},
    'IT': {'name': 'Италия', 'lang': 'en-US', 'accept_lang': 'en-US,it-IT,it,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('italy',)},
    'IE': {'name': 'Ирландия', 'lang': 'en-IE', 'accept_lang': 'en-IE,en-US,en', 'default_tz': 'GMT Standard Time', 'terms': ('ireland',)},
    'PT': {'name': 'Португалия', 'lang': 'en-US', 'accept_lang': 'en-US,pt-PT,pt,en', 'default_tz': 'GMT Standard Time', 'terms': ('portugal',)},
    'BE': {'name': 'Бельгия', 'lang': 'en-US', 'accept_lang': 'en-US,nl-BE,fr-BE,en', 'default_tz': 'Romance Standard Time', 'terms': ('belgium',)},
    'LU': {'name': 'Люксембург', 'lang': 'en-US', 'accept_lang': 'en-US,fr-LU,de-LU,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('luxembourg',)},
    'DK': {'name': 'Дания', 'lang': 'en-US', 'accept_lang': 'en-US,da-DK,da,en', 'default_tz': 'Romance Standard Time', 'terms': ('denmark',)},
    'EE': {'name': 'Эстония', 'lang': 'en-US', 'accept_lang': 'en-US,et-EE,et,en', 'default_tz': 'FLE Standard Time', 'terms': ('estonia',)},
    'LV': {'name': 'Латвия', 'lang': 'en-US', 'accept_lang': 'en-US,lv-LV,lv,en', 'default_tz': 'FLE Standard Time', 'terms': ('latvia',)},
    'LT': {'name': 'Литва', 'lang': 'en-US', 'accept_lang': 'en-US,lt-LT,lt,en', 'default_tz': 'FLE Standard Time', 'terms': ('lithuania',)},
    'RO': {'name': 'Румыния', 'lang': 'en-US', 'accept_lang': 'en-US,ro-RO,ro,en', 'default_tz': 'GTB Standard Time', 'terms': ('romania',)},
    'BG': {'name': 'Болгария', 'lang': 'en-US', 'accept_lang': 'en-US,bg-BG,bg,en', 'default_tz': 'FLE Standard Time', 'terms': ('bulgaria',)},
    'HU': {'name': 'Венгрия', 'lang': 'en-US', 'accept_lang': 'en-US,hu-HU,hu,en', 'default_tz': 'Central Europe Standard Time', 'terms': ('hungary',)},
    'GR': {'name': 'Греция', 'lang': 'en-US', 'accept_lang': 'en-US,el-GR,el,en', 'default_tz': 'GTB Standard Time', 'terms': ('greece',)},
    'CY': {'name': 'Кипр', 'lang': 'en-US', 'accept_lang': 'en-US,el-CY,en', 'default_tz': 'GTB Standard Time', 'terms': ('cyprus',)},
    'HR': {'name': 'Хорватия', 'lang': 'en-US', 'accept_lang': 'en-US,hr-HR,en', 'default_tz': 'Central European Standard Time', 'terms': ('croatia',)},
    'RS': {'name': 'Сербия', 'lang': 'en-US', 'accept_lang': 'en-US,sr-RS,en', 'default_tz': 'Central Europe Standard Time', 'terms': ('serbia',)},
    'MD': {'name': 'Молдова', 'lang': 'en-US', 'accept_lang': 'en-US,ro-MD,en', 'default_tz': 'E. Europe Standard Time', 'terms': ('moldova',)},
    'SI': {'name': 'Словения', 'lang': 'en-US', 'accept_lang': 'en-US,sl-SI,en', 'default_tz': 'Central European Standard Time', 'terms': ('slovenia',)},
    'MT': {'name': 'Мальта', 'lang': 'en-MT', 'accept_lang': 'en-MT,en-US,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('malta',)},
    'LI': {'name': 'Лихтенштейн', 'lang': 'en-US', 'accept_lang': 'en-US,de-LI,en', 'default_tz': 'W. Europe Standard Time', 'terms': ('liechtenstein',)},
    'NG': {'name': 'Нигерия', 'lang': 'en-NG', 'accept_lang': 'en-NG,en-US,en', 'default_tz': 'W. Central Africa Standard Time', 'terms': ('nigeria',)},
    'IS': {'name': 'Исландия', 'lang': 'en-US', 'accept_lang': 'en-US,is-IS,en', 'default_tz': 'Greenwich Standard Time', 'terms': ('iceland',)},
    'TR': {'name': 'Турция', 'lang': 'en-US', 'accept_lang': 'en-US,tr-TR,tr,en', 'default_tz': 'Turkey Standard Time', 'terms': ('turkey', 'türkiye')},
    'KR': {'name': 'Южная Корея', 'lang': 'en-US', 'accept_lang': 'en-US,ko-KR,ko,en', 'default_tz': 'Korea Standard Time', 'terms': ('south korea', 'korea')},
    'TW': {'name': 'Тайвань', 'lang': 'en-US', 'accept_lang': 'en-US,zh-TW,en', 'default_tz': 'Taipei Standard Time', 'terms': ('taiwan',)},
    'HK': {'name': 'Гонконг', 'lang': 'en-US', 'accept_lang': 'en-US,zh-HK,en', 'default_tz': 'China Standard Time', 'terms': ('hong kong',)},
    'AU': {'name': 'Австралия', 'lang': 'en-AU', 'accept_lang': 'en-AU,en-US,en', 'default_tz': 'AUS Eastern Standard Time', 'terms': ('australia',)},
    'NZ': {'name': 'Новая Зеландия', 'lang': 'en-NZ', 'accept_lang': 'en-NZ,en-US,en', 'default_tz': 'New Zealand Standard Time', 'terms': ('new zealand',)},
    'IN': {'name': 'Индия', 'lang': 'en-IN', 'accept_lang': 'en-IN,en-US,en', 'default_tz': 'India Standard Time', 'terms': ('india',)},
    'AE': {'name': 'ОАЭ', 'lang': 'en-US', 'accept_lang': 'en-US,ar-AE,en', 'default_tz': 'Arabian Standard Time', 'terms': ('united arab emirates',)},
    'IL': {'name': 'Израиль', 'lang': 'en-US', 'accept_lang': 'en-US,he-IL,en', 'default_tz': 'Israel Standard Time', 'terms': ('israel',)},
    'BR': {'name': 'Бразилия', 'lang': 'en-US', 'accept_lang': 'en-US,pt-BR,pt,en', 'default_tz': 'E. South America Standard Time', 'terms': ('brazil',)},
    'MX': {'name': 'Мексика', 'lang': 'en-US', 'accept_lang': 'en-US,es-MX,es,en', 'default_tz': 'Central Standard Time (Mexico)', 'terms': ('mexico',)},
    'AR': {'name': 'Аргентина', 'lang': 'en-US', 'accept_lang': 'en-US,es-AR,es,en', 'default_tz': 'Argentina Standard Time', 'terms': ('argentina',)},
    'CL': {'name': 'Чили', 'lang': 'en-US', 'accept_lang': 'en-US,es-CL,es,en', 'default_tz': 'Pacific SA Standard Time', 'terms': ('chile',)},
    'UA': {'name': 'Украина', 'lang': 'en-US', 'accept_lang': 'en-US,uk-UA,en', 'default_tz': 'FLE Standard Time', 'terms': ('ukraine',)},
    'KZ': {'name': 'Казахстан', 'lang': 'en-US', 'accept_lang': 'en-US,kk-KZ,en', 'default_tz': 'West Asia Standard Time', 'terms': ('kazakhstan',)},
    'GE': {'name': 'Грузия', 'lang': 'en-US', 'accept_lang': 'en-US,ka-GE,en', 'default_tz': 'Georgian Standard Time', 'terms': ('georgia',)},
    'AM': {'name': 'Армения', 'lang': 'en-US', 'accept_lang': 'en-US,hy-AM,en', 'default_tz': 'Caucasus Standard Time', 'terms': ('armenia',)},
    'ZA': {'name': 'ЮАР', 'lang': 'en-ZA', 'accept_lang': 'en-ZA,en-US,en', 'default_tz': 'South Africa Standard Time', 'terms': ('south africa',)},
    'VN': {'name': 'Вьетнам', 'lang': 'en-US', 'accept_lang': 'en-US,vi-VN,en', 'default_tz': 'SE Asia Standard Time', 'terms': ('vietnam',)},
    'TH': {'name': 'Таиланд', 'lang': 'en-US', 'accept_lang': 'en-US,th-TH,en', 'default_tz': 'SE Asia Standard Time', 'terms': ('thailand',)},
    'MY': {'name': 'Малайзия', 'lang': 'en-US', 'accept_lang': 'en-US,ms-MY,en', 'default_tz': 'Singapore Standard Time', 'terms': ('malaysia',)},
    'ID': {'name': 'Индонезия', 'lang': 'en-US', 'accept_lang': 'en-US,id-ID,en', 'default_tz': 'SE Asia Standard Time', 'terms': ('indonesia',)},
    'PH': {'name': 'Филиппины', 'lang': 'en-US', 'accept_lang': 'en-US,en-PH,en', 'default_tz': 'Singapore Standard Time', 'terms': ('philippines',)},
}

MANUAL_REGION_CHOICES = ('JP', 'US', 'NL', 'DE', 'GB', 'SG', 'FI', 'FR', 'CA', 'CH', 'SE', 'PL', 'KR', 'AU', 'TR')

IANA_TO_WINDOWS_TZ = {
    # Americas
    'America/New_York': 'Eastern Standard Time',
    'America/Detroit': 'Eastern Standard Time',
    'America/Indiana/Indianapolis': 'US Eastern Standard Time',
    'America/Toronto': 'Eastern Standard Time',
    'America/Montreal': 'Eastern Standard Time',
    'America/Chicago': 'Central Standard Time',
    'America/Winnipeg': 'Central Standard Time',
    'America/Denver': 'Mountain Standard Time',
    'America/Edmonton': 'Mountain Standard Time',
    'America/Phoenix': 'US Mountain Standard Time',
    'America/Los_Angeles': 'Pacific Standard Time',
    'America/Vancouver': 'Pacific Standard Time',
    'America/Anchorage': 'Alaskan Standard Time',
    'Pacific/Honolulu': 'Hawaiian Standard Time',
    'America/Halifax': 'Atlantic Standard Time',
    'America/St_Johns': 'Newfoundland Standard Time',
    'America/Mexico_City': 'Central Standard Time (Mexico)',
    'America/Sao_Paulo': 'E. South America Standard Time',
    'America/Buenos_Aires': 'Argentina Standard Time',
    'America/Argentina/Buenos_Aires': 'Argentina Standard Time',
    'America/Santiago': 'Pacific SA Standard Time',
    'America/Bogota': 'SA Pacific Standard Time',
    'America/Lima': 'SA Pacific Standard Time',
    # Europe
    'Europe/London': 'GMT Standard Time',
    'Europe/Dublin': 'GMT Standard Time',
    'Europe/Lisbon': 'GMT Standard Time',
    'Atlantic/Reykjavik': 'Greenwich Standard Time',
    'Europe/Amsterdam': 'W. Europe Standard Time',
    'Europe/Berlin': 'W. Europe Standard Time',
    'Europe/Zurich': 'W. Europe Standard Time',
    'Europe/Vienna': 'W. Europe Standard Time',
    'Europe/Stockholm': 'W. Europe Standard Time',
    'Europe/Oslo': 'W. Europe Standard Time',
    'Europe/Rome': 'W. Europe Standard Time',
    'Europe/Luxembourg': 'W. Europe Standard Time',
    'Europe/Paris': 'Romance Standard Time',
    'Europe/Brussels': 'Romance Standard Time',
    'Europe/Madrid': 'Romance Standard Time',
    'Europe/Copenhagen': 'Romance Standard Time',
    'Europe/Warsaw': 'Central European Standard Time',
    'Europe/Zagreb': 'Central European Standard Time',
    'Europe/Prague': 'Central Europe Standard Time',
    'Europe/Budapest': 'Central Europe Standard Time',
    'Europe/Bratislava': 'Central Europe Standard Time',
    'Europe/Belgrade': 'Central Europe Standard Time',
    'Europe/Ljubljana': 'Central Europe Standard Time',
    'Europe/Helsinki': 'FLE Standard Time',
    'Europe/Tallinn': 'FLE Standard Time',
    'Europe/Riga': 'FLE Standard Time',
    'Europe/Vilnius': 'FLE Standard Time',
    'Europe/Sofia': 'FLE Standard Time',
    'Europe/Kyiv': 'FLE Standard Time',
    'Europe/Kiev': 'FLE Standard Time',
    'Europe/Bucharest': 'GTB Standard Time',
    'Europe/Athens': 'GTB Standard Time',
    'Asia/Nicosia': 'GTB Standard Time',
    'Europe/Chisinau': 'E. Europe Standard Time',
    'Europe/Istanbul': 'Turkey Standard Time',
    'Europe/Moscow': 'Russian Standard Time',
    'Europe/Minsk': 'Belarus Standard Time',
    # Asia & Middle East
    'Asia/Tokyo': 'Tokyo Standard Time',
    'Asia/Seoul': 'Korea Standard Time',
    'Asia/Singapore': 'Singapore Standard Time',
    'Asia/Kuala_Lumpur': 'Singapore Standard Time',
    'Asia/Manila': 'Singapore Standard Time',
    'Asia/Hong_Kong': 'China Standard Time',
    'Asia/Shanghai': 'China Standard Time',
    'Asia/Taipei': 'Taipei Standard Time',
    'Asia/Bangkok': 'SE Asia Standard Time',
    'Asia/Ho_Chi_Minh': 'SE Asia Standard Time',
    'Asia/Jakarta': 'SE Asia Standard Time',
    'Asia/Kolkata': 'India Standard Time',
    'Asia/Calcutta': 'India Standard Time',
    'Asia/Dubai': 'Arabian Standard Time',
    'Asia/Jerusalem': 'Israel Standard Time',
    'Asia/Almaty': 'West Asia Standard Time',
    'Asia/Tashkent': 'West Asia Standard Time',
    'Asia/Tbilisi': 'Georgian Standard Time',
    'Asia/Yerevan': 'Caucasus Standard Time',
    'Asia/Baku': 'Azerbaijan Standard Time',
    'Asia/Yekaterinburg': 'Ekaterinburg Standard Time',
    'Asia/Novosibirsk': 'N. Central Asia Standard Time',
    'Asia/Krasnoyarsk': 'North Asia Standard Time',
    'Asia/Irkutsk': 'North Asia East Standard Time',
    'Asia/Vladivostok': 'Vladivostok Standard Time',
    # Oceania & Africa
    'Australia/Sydney': 'AUS Eastern Standard Time',
    'Australia/Melbourne': 'AUS Eastern Standard Time',
    'Australia/Brisbane': 'E. Australia Standard Time',
    'Australia/Adelaide': 'Cen. Australia Standard Time',
    'Australia/Perth': 'W. Australia Standard Time',
    'Pacific/Auckland': 'New Zealand Standard Time',
    'Africa/Johannesburg': 'South Africa Standard Time',
    'Africa/Cairo': 'Egypt Standard Time',
    'UTC': 'UTC',
    'Etc/UTC': 'UTC',
}

PROFILE_SOFT_FILES = (
    os.path.join('Network', 'Network Persistent State'),
    os.path.join('Network', 'Reporting and NEL'),
    os.path.join('Network', 'Reporting and NEL-journal'),
    'DIPS',
    'DIPS-wal',
    'DIPS-shm',
    'Network Action Predictor',
    'Network Action Predictor-journal',
)

PROFILE_SOFT_DIRS = (
    'Service Worker',
    'GPUCache',
    'Cache',
    'Code Cache',
    'Shared Dictionary',
)

PROFILE_TRACE_FILES = (
    'Cookies',
    'Cookies-journal',
    os.path.join('Network', 'Cookies'),
    os.path.join('Network', 'Cookies-journal'),
    os.path.join('Network', 'Device Bound Sessions'),
    os.path.join('Network', 'Device Bound Sessions-journal'),
    os.path.join('Network', 'Trust Tokens'),
    os.path.join('Network', 'Trust Tokens-journal'),
    'Extension Cookies',
    'Extension Cookies-journal',
) + PROFILE_SOFT_FILES

PROFILE_TRACE_DIRS = (
    'Session Storage',
    'Local Storage',
    'IndexedDB',
    'WebStorage',
) + PROFILE_SOFT_DIRS

GLIC_FEATURES = (
    'Glic,GEiC,SidePanelCompanion,GlicToolbarButton,ToolbarGlicButton,'
    'TabStripGlicButton,GlicHorizontalTabToolbarButton,PinnedGlicButton,GlicShowForSignedOut'
)
GLIC_DISABLE = (
    'GlicCountryFiltering,GlicLocaleFiltering,GlicUserStatusCheck,GlicUseSessionCountryForFiltering'
)

