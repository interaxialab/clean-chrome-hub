import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from tkinter import filedialog, messagebox, ttk

APP_VERSION = '1.3.0'
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
ICON_PATH = os.path.join(APP_DIR, 'icon.ico')
GITHUB_REPO = 'interaxialab/clean-chrome-hub'
GITHUB_LATEST_RELEASE_API = f'https://api.github.com/repos/{GITHUB_REPO}/releases/latest'
TELEGRAM_CHAT_URL = 'https://t.me/+73KogL_TiNg0NTYy'
TELEGRAM_TOPIC_URL = 'https://t.me/c/5784026794/2'

from core.ai_guard import (
    AIAppGuard,
    DEFAULT_AI_GUARD_APPS,
    is_protected_process,
    normalize_guard_apps,
    sanitize_exe_name,
)
from core.backup_manager import (
    backup_profile_to_zip,
    export_settings_json,
    import_settings_json,
    restore_profile_from_zip,
)
from core.privacy_shield import (
    apply_user_shield,
    get_autostart_status,
    inspect_profile_privacy,
    restore_user_shield,
    run_leak_audit,
    set_autostart_enabled,
)
from core.ui_oled import (
    OLED_TAG_COLORS,
    OLED_TOKENS,
    OledButton,
    OledDotPill,
    ProfileListView,
    configure_oled_ttk_styles,
    enable_hidpi,
    make_oled_menu,
    resolve_fonts,
)
from core.vault_trash import (
    create_vault_profile,
    delete_trash_item_permanently,
    list_trash_items,
    list_vault_profiles,
    move_profile_to_trash,
    purge_expired_trash,
    restore_trash_item,
)
from core.win_net import (
    VPNGatewayServer,
    detect_vpn_clients,
    get_best_vpn_adapter,
    launch_vpn_client,
    list_vpn_adapters,
    open_windows_vpn_settings,
)
from core.win_proc import (
    SingleInstanceGuard,
    activate_existing_window,
    consume_ipc_signal,
    get_chrome_pids,
    write_ipc_signal,
)
from core.win_system import (
    Win32TrayIcon,
    clear_recovery_state,
    country_to_win_geoid,
    geoid_to_country,
    get_user_geoid,
    recover_after_crash,
    set_user_geoid,
    write_recovery_state,
)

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


def apply_oled_titlebar(win):
    if os.path.exists(ICON_PATH):
        try:
            win.iconbitmap(ICON_PATH)
        except Exception:
            pass
    if sys.platform != 'win32':
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        dwm = ctypes.windll.dwmapi
        val_dark = ctypes.c_int(1)
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val_dark), ctypes.sizeof(val_dark))
        # DWMWA_CAPTION_COLOR = 35 (pure OLED black #000000), DWMWA_BORDER_COLOR = 34 (#1a1f2c)
        cap_color = ctypes.c_int(0x00000000)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_color), ctypes.sizeof(cap_color))
        brd_color = ctypes.c_int(0x002C1F1A)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(brd_color), ctypes.sizeof(brd_color))
    except Exception:
        pass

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

WATCHER_SOURCE = r'''import ctypes, json, os, re, shutil, subprocess, sys, threading, time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM_CB, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

CREATE_NO_WINDOW = 0x08000000
IP_RE = re.compile(r'^[\da-fA-F\.:]+$')

def pid_alive(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)
    finally:
        kernel32.CloseHandle(h)

def get_exe(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(512)
        sz = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value
        return ''
    finally:
        kernel32.CloseHandle(h)

def get_iso_browser_pids(token='AI_Isolated_Session'):
    safe_tok = re.sub(r'[^A-Za-z0-9_-]', '', token or 'AI_Isolated_Session') or 'AI_Isolated_Session'
    try:
        out = subprocess.check_output(
            ['powershell', '-NoProfile', '-Command',
             f"Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object {{ $_.CommandLine -like '*{safe_tok}*' -and $_.CommandLine -notlike '*--type=*' }} | Select-Object -ExpandProperty ProcessId"],
            stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).decode('utf-8', 'ignore')
        return {int(x) for x in out.split() if x.strip().isdigit()}
    except Exception:
        return set()

def has_visible_chrome(target_pids=None):
    found = []
    def cb(hwnd, lp):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == 'Chrome_WidgetWin_1':
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if target_pids is not None:
                    if pid.value in target_pids:
                        found.append(pid.value)
                else:
                    if get_exe(pid.value).lower().endswith('\\chrome.exe'):
                        found.append(pid.value)
        return True
    user32.EnumWindows(ENUM_CB(cb), 0)
    return bool(found)

def _valid_ip(val):
    s = (val or '').strip()
    return bool(s and ('.' in s or ':' in s) and IP_RE.match(s))

def quick_check_ip(timeout=2):
    for url, is_trace in (
        ('https://1.1.1.1/cdn-cgi/trace', True),
        ('https://www.cloudflare.com/cdn-cgi/trace', True),
        ('https://icanhazip.com', False),
        ('https://api.ipify.org', False),
    ):
        try:
            out = subprocess.check_output(
                ['curl.exe', '-s', '--max-time', str(timeout), url],
                stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
            ).decode('utf-8', 'ignore').strip()
        except Exception:
            continue
        if not out:
            continue
        if is_trace:
            ip_val, loc_val = '', ''
            for ln in out.splitlines():
                if '=' in ln:
                    k, v = ln.split('=', 1)
                    k = k.strip()
                    if k == 'ip':
                        ip_val = v.strip()
                    elif k == 'loc':
                        loc_val = v.strip().upper()
            if _valid_ip(ip_val):
                return ip_val, loc_val
        else:
            first = out.splitlines()[0].strip()
            if _valid_ip(first):
                return first, ''
    return None, ''

def kill_all_chrome():
    subprocess.run(
        ['taskkill', '/F', '/IM', 'chrome.exe', '/T'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
    )

def has_any_chrome_process():
    try:
        out = subprocess.check_output(
            ['tasklist', '/FI', 'IMAGENAME eq chrome.exe', '/NH'],
            stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).decode('utf-8', 'ignore').lower()
        return 'chrome.exe' in out
    except Exception:
        return False

def has_pending_update(chrome_exe_path):
    try:
        return bool(chrome_exe_path and os.path.exists(os.path.join(os.path.dirname(chrome_exe_path), 'new_chrome.exe')))
    except Exception:
        return False

def write_kill_event(path, payload):
    if not path:
        return
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass

def peer_lock_alive(paths):
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        try:
            with open(p, encoding='utf-8') as pf:
                first = pf.readline().strip()
            if first.isdigit() and pid_alive(int(first)):
                return True
        except Exception:
            pass
    return False

job_path = sys.argv[1]
with open(job_path, 'r', encoding='utf-8') as jf:
    job = json.load(jf)

mode = job['mode']
orig_tz = job['orig_tz']
target_tz = job.get('target_tz', '')
orig_geoid = job.get('orig_geoid')
target_geoid = job.get('target_geoid')
recovery_path = job.get('recovery_path', '')
chrome_exe = job['chrome_exe']
clean_dir = job.get('clean_dir', '')
watch_dir_token = job.get('watch_dir_token') or 'AI_Isolated_Session'
chrome_args = job.get('chrome_args', [])
kill_switch = bool(job.get('kill_switch', True))
expected_ip = (job.get('expected_ip') or '').strip()
expected_country = (job.get('expected_country') or '').strip().upper()
poll_interval = float(job.get('poll_interval', 2.0))
kill_event_path = job.get('kill_event_path', '')
my_lock = job['my_lock']
peer_locks = job.get('peer_locks', [])

def _restore_tz_and_geo(force=False):
    if orig_tz:
        try:
            cur_tz = subprocess.check_output(['tzutil', '/g'], stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW).decode('utf-8', 'ignore').strip()
        except Exception:
            cur_tz = ''
        if force or not target_tz or cur_tz.lower() == target_tz.lower():
            subprocess.run(['tzutil', '/s', orig_tz], creationflags=CREATE_NO_WINDOW)
    if orig_geoid:
        try:
            cur_geo = int(kernel32.GetUserGeoID(16))
            if force or not target_geoid or cur_geo == int(target_geoid):
                kernel32.SetUserGeoID(int(orig_geoid))
        except Exception:
            pass
    if recovery_path and os.path.exists(recovery_path):
        try:
            os.remove(recovery_path)
        except OSError:
            pass

lock_meta = {
    'pid': os.getpid(),
    'mode': mode,
    'orig_tz': orig_tz,
    'target_tz': target_tz,
    'expected_ip': expected_ip,
    'expected_country': expected_country,
    'kill_switch': kill_switch,
}
with open(my_lock, 'w', encoding='utf-8') as f:
    f.write(f"{os.getpid()}\n{json.dumps(lock_meta, ensure_ascii=False)}\n")

stop_event = threading.Event()
killed_by_ks = [False]

def kill_switch_loop():
    if not kill_switch or not _valid_ip(expected_ip):
        return
    wait_sec = poll_interval
    while not stop_event.wait(wait_sec):
        cur_ip, cur_loc = quick_check_ip(timeout=2)
        if not cur_ip:
            # Сеть временно пропала / VPN переподключается — проверяем чаще
            wait_sec = 0.5
            continue
        wait_sec = poll_interval
        if cur_ip != expected_ip:
            killed_by_ks[0] = True
            kill_all_chrome()
            _restore_tz_and_geo(force=True)
            write_kill_event(kill_event_path, {
                'reason': 'ip_changed',
                'old_ip': expected_ip,
                'new_ip': cur_ip,
                'old_country': expected_country,
                'new_country': cur_loc,
                'ts': time.time(),
            })
            stop_event.set()
            return

ks_thread = threading.Thread(target=kill_switch_loop, daemon=True)
if kill_switch and _valid_ip(expected_ip):
    ks_thread.start()

proc = None
try:
    proc = subprocess.Popen([chrome_exe] + chrome_args)
    target_pids = {proc.pid} if mode == 'pid' else None
    seen_window = False
    for i in range(120):
        if stop_event.is_set():
            break
        if mode == 'pid' and proc.poll() is not None:
            extra = get_iso_browser_pids(watch_dir_token)
            if extra:
                target_pids = extra
            elif i > 16:
                break
        elif mode == 'all' and proc.poll() is not None and i > 16:
            break
        if has_visible_chrome(target_pids):
            seen_window = True
            break
        stop_event.wait(0.25)

    if seen_window and not stop_event.is_set():
        closed_streak = 0
        while not stop_event.is_set():
            if stop_event.wait(1.0):
                break
            if mode == 'pid' and proc.poll() is not None and not get_iso_browser_pids(watch_dir_token):
                break
            if has_visible_chrome(target_pids):
                closed_streak = 0
            else:
                closed_streak += 1
                # При автообновлении Chrome ("Перезапустить для обновления") окна исчезают на 3–6 сек,
                # пока new_chrome.exe заменяет chrome.exe: держим пояс и Kill-Switch до 10 сек.
                if mode == 'all' and (has_pending_update(chrome_exe) or has_any_chrome_process()):
                    max_streak = 10
                else:
                    max_streak = 2
                if closed_streak >= max_streak:
                    break
finally:
    stop_event.set()
    if killed_by_ks[0] or not peer_lock_alive(peer_locks):
        _restore_tz_and_geo(force=killed_by_ks[0])
    for fp in (my_lock, job_path):
        try:
            if fp and os.path.exists(fp):
                os.remove(fp)
        except OSError:
            pass
    if clean_dir:
        time.sleep(0.8)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                pass
        def_d = os.path.join(clean_dir, 'Default')
        for rel in ('Cookies', os.path.join('Network', 'Cookies')):
            fp = os.path.join(def_d, rel)
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass
        for rel in ('Session Storage', 'Local Storage', 'IndexedDB', 'WebStorage'):
            dp = os.path.join(def_d, rel)
            if os.path.isdir(dp):
                shutil.rmtree(dp, ignore_errors=True)
'''

_WIN_TZ_CACHE = None


def country_code_to_chrome_id(cc):
    cc = (cc or '').strip().upper()
    if len(cc) == 2 and cc.isalpha():
        return (ord(cc[0]) << 8) | ord(cc[1])
    return (ord('J') << 8) | ord('P')


def get_country_display_name(cc):
    cc = (cc or '').strip().upper()
    prof = COUNTRY_PROFILES.get(cc)
    if prof:
        return prof['name']
    return cc if cc and cc != '?' else 'Неизвестно'


def list_windows_timezones():
    global _WIN_TZ_CACHE
    if _WIN_TZ_CACHE is not None:
        return _WIN_TZ_CACHE
    valid_ids = set()
    offset_map = {}
    try:
        out = subprocess.check_output(
            ['tzutil', '/l'], stderr=subprocess.DEVNULL, creationflags=0x08000000
        ).decode('utf-8', 'ignore')
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        i = 0
        while i + 1 < len(lines):
            disp = lines[i]
            tz_id = lines[i + 1]
            if disp.startswith('(UTC'):
                valid_ids.add(tz_id)
                m = re.match(r'^\(UTC([+-])(\d{2}):(\d{2})\)', disp)
                if m:
                    sign = 1 if m.group(1) == '+' else -1
                    mins = sign * (int(m.group(2)) * 60 + int(m.group(3)))
                    offset_map.setdefault(mins, tz_id)
                elif disp.startswith('(UTC)'):
                    offset_map.setdefault(0, tz_id)
                i += 2
            else:
                i += 1
    except Exception:
        pass
    _WIN_TZ_CACHE = (valid_ids, offset_map)
    return _WIN_TZ_CACHE


def resolve_windows_tz(iana_tz=None, country_code=None, utc_offset=None, valid_tz_ids=None, offset_map=None):
    if valid_tz_ids is None or offset_map is None:
        cached_ids, cached_offsets = list_windows_timezones()
        if valid_tz_ids is None:
            valid_tz_ids = cached_ids
        if offset_map is None:
            offset_map = cached_offsets

    def _is_ok(tz_id):
        if not tz_id:
            return False
        if not valid_tz_ids:
            return True
        return tz_id in valid_tz_ids

    iana_s = (iana_tz or '').strip()
    if iana_s:
        cand = IANA_TO_WINDOWS_TZ.get(iana_s)
        if _is_ok(cand):
            return cand

    cc = (country_code or '').strip().upper()
    prof = COUNTRY_PROFILES.get(cc)
    if prof and _is_ok(prof.get('default_tz')):
        return prof['default_tz']

    if isinstance(utc_offset, (int, float)):
        mins = int(round(utc_offset / 60.0))
        cand = offset_map.get(mins)
        if _is_ok(cand):
            return cand

    if _is_ok('UTC'):
        return 'UTC'
    return prof['default_tz'] if prof else 'UTC'


def build_region_config(country_code='JP', iana_tz=None, utc_offset=None, city=None):
    cc = (country_code or '').strip().upper()
    if len(cc) != 2 or not cc.isalpha():
        cc = DEFAULT_SAFE_COUNTRY
    prof = COUNTRY_PROFILES.get(cc, {})
    lang = prof.get('lang', 'en-US')
    accept_lang = prof.get('accept_lang', 'en-US,en')
    win_tz = resolve_windows_tz(iana_tz=iana_tz, country_code=cc, utc_offset=utc_offset)
    return {
        'country': cc,
        'country_lower': cc.lower(),
        'name': prof.get('name', cc),
        'city': (city or '').strip(),
        'chrome_country_id': country_code_to_chrome_id(cc),
        'lang': lang,
        'accept_lang': accept_lang,
        'iana_tz': (iana_tz or '').strip(),
        'win_tz': win_tz,
    }


def load_app_config(config_path=CONFIG_PATH):
    defaults = {
        'home_tz': '',
        'home_geoid': None,
        'sync_win_geoid': True,
        'kill_switch': True,
        'vpn_guard': True,
        'ai_guard_enabled': False,
        'ai_guard_apps': dict(DEFAULT_AI_GUARD_APPS),
        'region_mode': 'AUTO',
        'glic_enabled': True,
        'chrome_doh': True,
        'block_speech_api': True,
        'profile_meta': {},
    }
    if not os.path.exists(config_path):
        return defaults
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            defaults.update(data)
    except Exception:
        pass
    if not isinstance(defaults.get('profile_meta'), dict):
        defaults['profile_meta'] = {}
    defaults['ai_guard_apps'] = normalize_guard_apps(defaults.get('ai_guard_apps'))
    return defaults


def save_app_config(cfg, config_path=CONFIG_PATH):
    try:
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        tmp = config_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, config_path)
    except Exception:
        pass


def find_chrome():
    for p in CHROME_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return None


def get_chrome_version(chrome_exe, local_state_data=None):
    ls = local_state_data if isinstance(local_state_data, dict) else {}
    if chrome_exe:
        app_dir = os.path.dirname(chrome_exe)
        vers = [x for x in os.listdir(app_dir) if re.match(r'^\d+\.\d+\.\d+\.\d+$', x)] if os.path.isdir(app_dir) else []
        if vers:
            return sorted(vers, key=lambda s: [int(t) for t in s.split('.')])[-1]
    return (ls.get('variations_permanent_consistency_country') or ['136.0.0.0'])[0]


def has_pending_chrome_update(chrome_exe=None):
    exe = chrome_exe or find_chrome()
    if not exe:
        return False
    return os.path.exists(os.path.join(os.path.dirname(exe), 'new_chrome.exe'))


_CACHED_CHROME_UA = None


def get_chrome_user_agent(chrome_exe=None):
    global _CACHED_CHROME_UA
    if chrome_exe is None and _CACHED_CHROME_UA:
        return _CACHED_CHROME_UA
    exe = chrome_exe or find_chrome()
    ver = get_chrome_version(exe, {}) if exe else '136.0.0.0'
    major = ver.split('.')[0] if ver and ver.split('.')[0].isdigit() else '136'
    ua = f'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36'
    if chrome_exe is None:
        _CACHED_CHROME_UA = ua
    return ua


def pid_alive(pid):
    kernel32 = ctypes.windll.kernel32
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)
    finally:
        kernel32.CloseHandle(h)


def read_lock_info(lock_path):
    if not os.path.exists(lock_path):
        return None
    try:
        with open(lock_path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        if not lines or not lines[0].strip().isdigit():
            return None
        pid = int(lines[0].strip())
        if not pid_alive(pid):
            return None
        if len(lines) > 1 and lines[1].strip().startswith('{'):
            meta = json.loads(lines[1].strip())
            if isinstance(meta, dict):
                meta['pid'] = pid
                return meta
        return {'pid': pid}
    except Exception:
        return None


def lock_alive(lock_path):
    return read_lock_info(lock_path) is not None


def any_watcher_alive():
    return any(lock_alive(p) for p in (LOCK_ALL, LOCK_PID, LEGACY_LOCK_ALL, LEGACY_LOCK_PID))


def get_current_tz():
    try:
        return subprocess.check_output(['tzutil', '/g'], creationflags=0x08000000).decode('utf-8', 'ignore').strip()
    except Exception:
        return ''


def set_tz(tz_name):
    if not tz_name:
        return
    subprocess.run(['tzutil', '/s', tz_name], creationflags=0x08000000)


def get_running_chrome_pids(exclude_iso=True, match_token=None):
    """Мгновенный поиск процессов chrome.exe через нативный Win32 (< 3 мс, без PowerShell)."""
    try:
        if match_token:
            return get_chrome_pids(include_substrings=(match_token,))
        if exclude_iso:
            return get_chrome_pids(exclude_substrings=('ai_isolated_session', 'cleanchromehub\\vaults'))
        return get_chrome_pids()
    except Exception:
        return []


def kill_pids(pids):
    if not pids:
        return
    args = ['taskkill', '/F']
    for p in pids:
        args.extend(['/PID', str(p)])
    subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    time.sleep(1.5)


def kill_all_chrome_processes():
    subprocess.run(
        ['taskkill', '/F', '/IM', 'chrome.exe', '/T'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000
    )


def list_profile_dirs(user_data_dir=USER_DATA_DIR):
    if not os.path.isdir(user_data_dir):
        return []
    dirs = [
        x for x in os.listdir(user_data_dir)
        if os.path.isdir(os.path.join(user_data_dir, x)) and (x == 'Default' or x.startswith('Profile '))
    ]
    def sort_key(name):
        m = re.match(r'^Profile (\d+)$', name)
        if name == 'Default':
            return (0, 0, '')
        if m:
            return (1, int(m.group(1)), '')
        return (2, 0, name)
    return sorted(dirs, key=sort_key)


def next_free_profile_dir(user_data_dir=USER_DATA_DIR):
    used = set(list_profile_dirs(user_data_dir))
    ls_path = os.path.join(user_data_dir, 'Local State')
    if os.path.exists(ls_path):
        try:
            with open(ls_path, 'r', encoding='utf-8') as f:
                ls = json.load(f)
            used.update(ls.get('profile', {}).get('info_cache', {}).keys())
        except Exception:
            pass
    max_num = 0
    for name in used:
        m = re.match(r'^Profile (\d+)$', name)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f'Profile {max_num + 1}'


def create_new_profile_dir(display_name, user_data_dir=USER_DATA_DIR, region=None, update_local_state=True):
    os.makedirs(user_data_dir, exist_ok=True)
    pdir = next_free_profile_dir(user_data_dir)
    clean_name = (display_name or '').strip() or pdir
    full_dir = os.path.join(user_data_dir, pdir)
    os.makedirs(full_dir, exist_ok=True)

    prefs = {'profile': {'name': clean_name}}
    patch_prefs_dict(prefs, region=region)
    with open(os.path.join(full_dir, 'Preferences'), 'w', encoding='utf-8') as f:
        json.dump(prefs, f, ensure_ascii=False)

    if update_local_state:
        ls_path = os.path.join(user_data_dir, 'Local State')
        try:
            if os.path.exists(ls_path):
                with open(ls_path, 'r', encoding='utf-8') as f:
                    ls = json.load(f)
            else:
                ls = {}
            cache = ls.setdefault('profile', {}).setdefault('info_cache', {})
            cache[pdir] = {
                'name': clean_name,
                'user_name': '',
                'is_using_default_name': False,
                'active_time': time.time(),
            }
            with open(ls_path, 'w', encoding='utf-8') as f:
                json.dump(ls, f, ensure_ascii=False)
        except Exception:
            pass

    return {'dir': pdir, 'email': '(без аккаунта)', 'name': clean_name}


def load_profiles(user_data_dir=USER_DATA_DIR):
    ls_path = os.path.join(user_data_dir, 'Local State')
    cache = {}
    if os.path.exists(ls_path):
        try:
            with open(ls_path, 'r', encoding='utf-8') as f:
                ls = json.load(f)
            cache = ls.get('profile', {}).get('info_cache', {}) or {}
        except Exception:
            cache = {}

    all_dirs = set(cache.keys()) | set(list_profile_dirs(user_data_dir))
    rows = []
    for pdir in all_dirs:
        info = cache.get(pdir) or {}
        email = (info.get('user_name') or '').strip()
        name = (info.get('gaia_name') or info.get('name') or '').strip()
        pref_p = os.path.join(user_data_dir, pdir, 'Preferences')
        if (not email or not name) and os.path.exists(pref_p):
            try:
                with open(pref_p, 'r', encoding='utf-8') as f:
                    pr = json.load(f)
                if not email:
                    accts = pr.get('account_info') or []
                    if accts:
                        email = ', '.join(a.get('email', '') for a in accts if a.get('email'))
                if not name:
                    name = (pr.get('profile', {}).get('name') or '').strip()
            except Exception:
                pass
        rows.append({'dir': pdir, 'email': email or '(без аккаунта)', 'name': name or pdir})
    def sort_key(r):
        m = re.match(r'^Profile (\d+)$', r['dir'])
        if r['dir'] == 'Default':
            return (0, 0, '')
        if m:
            return (1, int(m.group(1)), '')
        return (2, 0, r['dir'])
    return sorted(rows, key=sort_key)


def _atomic_write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def build_chrome_hardening_args(reg, enable_glic=True, block_quic=False, block_speech_api=True):
    """Единый набор анти-слив флагов запуска Chrome (WebRTC 3x, WinRT Geo, Speech TTS, QUIC)."""
    args = [
        f"--lang={reg['lang']}",
        f"--accept-lang={reg['accept_lang']}",
        '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
        '--enforce-webrtc-ip-permission-check',
        '--disable-background-mode',
    ]
    if block_speech_api:
        args.append('--disable-speech-api')
    if block_quic:
        args.append('--disable-quic')
    else:
        args.append('--enable-quic')

    disable_feats = [GEO_HARDEN_DISABLE_FEATURES]
    if enable_glic:
        args.append(f'--enable-features={GLIC_FEATURES}')
        disable_feats.append(GLIC_DISABLE)
    args.append('--disable-features=' + ','.join(disable_feats))
    return args


def patch_prefs_dict(p, region=None):
    reg = region or build_region_config('JP')
    cc_up = (reg.get('country') or 'JP').upper()
    p['countryid_at_install'] = reg['chrome_country_id']
    intl = p.setdefault('intl', {})
    intl['selected_languages'] = reg['accept_lang']
    intl['accept_languages'] = reg['accept_lang']
    acc_vals = p.get('account_values')
    if isinstance(acc_vals, dict):
        acc_intl = acc_vals.setdefault('intl', {})
        if isinstance(acc_intl, dict):
            acc_intl['selected_languages'] = reg['accept_lang']
            acc_intl['accept_languages'] = reg['accept_lang']

    # Выравниваем словари орфографии и список языков перевода под регион VPN (без утечки 'ru')
    if cc_up not in BLOCKED_AI_COUNTRIES:
        sc = p.setdefault('spellcheck', {})
        if isinstance(sc, dict):
            sc['dictionaries'] = [reg['lang']]
        tbl = p.get('translate_blocked_languages')
        if isinstance(tbl, list):
            cleaned_tbl = [x for x in tbl if str(x).lower() not in ('ru', 'ru-ru', 'be', 'be-by')]
            primary_lang = reg['lang'].split('-')[0].lower()
            if primary_lang and primary_lang not in [str(x).lower() for x in cleaned_tbl]:
                cleaned_tbl.insert(0, primary_lang)
            p['translate_blocked_languages'] = cleaned_tbl

    # Жёсткий запрет геолокации, датчиков, Bluetooth и перечисления локальных шрифтов + очистка исключений Allow
    prof_obj = p.setdefault('profile', {})
    cs = prof_obj.setdefault('default_content_setting_values', {})
    cs['geolocation'] = 2
    cs['sensors'] = 2
    cs['bluetooth_guard'] = 2
    cs['local_fonts'] = 2
    exc = prof_obj.get('content_settings', {}).get('exceptions', {})
    if isinstance(exc, dict) and isinstance(exc.get('geolocation'), dict):
        geo_exc = exc['geolocation']
        for site_key in list(geo_exc.keys()):
            entry = geo_exc.get(site_key)
            if isinstance(entry, dict) and entry.get('setting') == 1:
                del geo_exc[site_key]

    # Полный 3-ключевой блок WebRTC (STUN UDP, multiple_routes, nonproxied_udp)
    wr = p.setdefault('webrtc', {})
    wr['ip_handling_policy'] = 'disable_non_proxied_udp'
    wr['multiple_routes_enabled'] = False
    wr['nonproxied_udp_enabled'] = False

    # Запрет спекулятивной предзагрузки DNS
    net = p.setdefault('net', {})
    if isinstance(net, dict):
        net['network_prediction_options'] = 2
    alt_err = p.setdefault('alternate_error_pages', {})
    if isinstance(alt_err, dict):
        alt_err['enabled'] = False

    dsp = p.get('default_search_provider_data', {})
    if isinstance(dsp.get('template_url_data'), dict):
        dsp['template_url_data']['send_x_geo_header'] = False
    if isinstance(dsp.get('mirrored_template_url_data'), dict):
        dsp['mirrored_template_url_data']['send_x_geo_header'] = False
    return p


def harden_user_data(
    chrome_exe, user_data_dir=USER_DATA_DIR, target_profile=None, region=None,
    doh_enabled=True, doh_template=DEFAULT_DOH_TEMPLATE,
):
    reg = region or build_region_config('JP')
    cc_low = reg['country_lower']
    ls_p = os.path.join(user_data_dir, 'Local State')
    if os.path.exists(ls_p):
        with open(ls_p, 'r', encoding='utf-8') as f:
            d = json.load(f)
    else:
        os.makedirs(user_data_dir, exist_ok=True)
        d = {}
    ver = get_chrome_version(chrome_exe, d) if chrome_exe else (
        (d.get('variations_permanent_consistency_country') or ['158.0.8127.37'])[0]
    )
    d['variations_country'] = cc_low
    d['variations_geo_level1'] = ''
    d['variations_permanent_consistency_country'] = [ver, cc_low]
    d.pop('variations_country_consistency_country', None)
    d['variations_safe_seed_permanent_consistency_country'] = cc_low
    d['variations_safe_seed_session_consistency_country'] = cc_low
    d['variations_safe_seed_locale'] = reg['lang']

    ls_intl = d.setdefault('intl', {})
    if isinstance(ls_intl, dict):
        ls_intl['app_locale'] = reg['lang']

    # Отключаем фоновый режим Chrome, чтобы браузер не висел и не ходил в сеть до VPN
    bg_mode = d.setdefault('background_mode', {})
    if isinstance(bg_mode, dict):
        bg_mode['enabled'] = False

    # Встроенный Secure DNS (DoH поверх HTTPS/443 внутри VPN в обход Windows SMHNR)
    if doh_enabled:
        d['dns_over_https'] = {'mode': 'secure', 'templates': doh_template or DEFAULT_DOH_TEMPLATE}
    elif isinstance(d.get('dns_over_https'), dict) and d['dns_over_https'].get('mode') == 'secure':
        d['dns_over_https'] = {'mode': 'automatic', 'templates': ''}

    _atomic_write_json(ls_p, d)

    dirs = [target_profile] if target_profile else list_profile_dirs(user_data_dir)
    for pdir in dirs:
        pr_dir = os.path.join(user_data_dir, pdir)
        os.makedirs(pr_dir, exist_ok=True)
        pr_p = os.path.join(pr_dir, 'Preferences')
        try:
            if os.path.exists(pr_p):
                with open(pr_p, 'r', encoding='utf-8') as f:
                    p = json.load(f)
            else:
                p = {}
            patch_prefs_dict(p, region=reg)
            _atomic_write_json(pr_p, p)
        except Exception:
            pass


def clean_profile_dir(pdir, mode='full'):
    removed = 0
    failed = 0
    if not os.path.isdir(pdir):
        return removed, failed
    files_to_clean = PROFILE_SOFT_FILES if mode == 'soft' else PROFILE_TRACE_FILES
    dirs_to_clean = PROFILE_SOFT_DIRS if mode == 'soft' else PROFILE_TRACE_DIRS
    for rel in files_to_clean:
        fp = os.path.join(pdir, rel)
        if os.path.exists(fp):
            try:
                os.remove(fp)
                removed += 1
            except OSError:
                failed += 1
    for rel in dirs_to_clean:
        dp = os.path.join(pdir, rel)
        if os.path.isdir(dp):
            had_err = [False]
            def on_err(func, path, exc_info):
                had_err[0] = True
            shutil.rmtree(dp, onerror=on_err)
            if had_err[0] and os.path.isdir(dp):
                failed += 1
            else:
                removed += 1
    return removed, failed


def _valid_ip_str(val):
    s = (val or '').strip()
    return bool(s and ('.' in s or ':' in s) and re.match(r'^[\da-fA-F\.:]+$', s))


def quick_check_ip(timeout=2):
    for url, is_trace in (
        ('https://1.1.1.1/cdn-cgi/trace', True),
        ('https://www.cloudflare.com/cdn-cgi/trace', True),
        ('https://icanhazip.com', False),
        ('https://api.ipify.org', False),
    ):
        try:
            out = subprocess.check_output(
                ['curl.exe', '-s', '--max-time', str(timeout), url],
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


def _curl_request(url, method='GET', headers=None, data=None, follow=True, timeout=5):
    ua = get_chrome_user_agent()
    cmd = ['curl.exe', '-s', '-i', '--max-time', str(timeout), '-A', ua]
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

    country = (
        info.get('country')
        or iq.get('location', {}).get('country_code')
        or ia.get('countryCode')
        or cf_tr.get('loc')
        or '?'
    ).upper()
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
    if is_proxy:
        flags.append('Proxy')
    if is_dc:
        flags.append('Datacenter/Hosting')
    if is_mobile:
        flags.append('Mobile')
    if not flags and ip != '?':
        flags.append('Residential')
    ip_type = 'Datacenter/Hosting' if is_dc else ('Tor' if is_tor else ('VPN' if is_vpn else ('Proxy' if is_proxy else ('Mobile' if is_mobile else ('Residential' if ip != '?' else '?')))))
    ip_short_type = 'VPS' if is_dc else ('VPN' if is_vpn else ('Proxy' if is_proxy else ('Tor' if is_tor else ('Mobile' if is_mobile else 'Res'))))

    if ip == '?' or country in BLOCKED_AI_COUNTRIES or is_tor or (risk_score is not None and risk_score >= 67):
        clean_level = 'bad'
    elif is_vpn or is_proxy or is_dc or (risk_score is not None and risk_score >= 33):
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
    overall_ok = (g_level == 'good' and not any_service_bad and clean_level != 'bad' and country not in BLOCKED_AI_COUNTRIES)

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


def write_watcher():
    with open(WATCH_PY, 'w', encoding='utf-8') as f:
        f.write(WATCHER_SOURCE)


def consume_kill_event(path=KILL_EVENT_PATH):
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        try:
            os.remove(path)
        except OSError:
            pass
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def parse_semver(ver_str):
    s = (ver_str or '').strip().lstrip('vV.')
    nums = [int(x) for x in re.findall(r'\d+', s)[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def check_github_update(current_version=APP_VERSION, api_url=GITHUB_LATEST_RELEASE_API):
    resp = _curl_request(
        api_url,
        headers={
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
        },
        timeout=8,
    )
    if resp['status'] != 200 or not resp['body'].strip().startswith('{'):
        err = resp.get('error') or f"HTTP {resp.get('status', 0)}"
        return {'ok': False, 'error': err, 'current_version': current_version}
    try:
        data = json.loads(resp['body'])
    except Exception as e:
        return {'ok': False, 'error': str(e), 'current_version': current_version}

    tag = (data.get('tag_name') or '').strip()
    latest_ver = tag.lstrip('vV')
    if not latest_ver:
        return {'ok': False, 'error': 'Не удалось определить версию релиза.', 'current_version': current_version}

    assets = data.get('assets') or []
    zip_asset = None
    for a in assets:
        name = (a.get('name') or '').lower()
        if name.endswith('.zip') and 'setup' in name:
            zip_asset = a
            break
    if not zip_asset:
        for a in assets:
            if (a.get('name') or '').lower().endswith('.zip'):
                zip_asset = a
                break

    zip_url = (zip_asset or {}).get('browser_download_url') or ''
    zip_name = (zip_asset or {}).get('name') or ''
    digest = ((zip_asset or {}).get('digest') or '').strip()
    expected_sha256 = digest.split(':', 1)[1].strip().upper() if digest.lower().startswith('sha256:') else ''
    update_avail = parse_semver(latest_ver) > parse_semver(current_version)

    return {
        'ok': True,
        'update_available': update_avail,
        'current_version': current_version,
        'latest_version': latest_ver,
        'tag': tag,
        'zip_url': zip_url,
        'zip_name': zip_name,
        'expected_sha256': expected_sha256,
        'release_url': data.get('html_url') or f'https://github.com/{GITHUB_REPO}/releases/latest',
        'notes': (data.get('body') or '').strip(),
    }


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest().upper()


UPDATE_ALLOWED_EXTS = frozenset({'.py', '.ico', '.md', '.bat', '.ps1', '.json', ''})
UPDATE_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


def apply_update_from_zip(zip_path, target_dir=APP_DIR, expected_sha256='', backup_dir=BACKUP_DIR):
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f'Архив обновления не найден: {zip_path}')
    if expected_sha256:
        actual = _sha256_file(zip_path)
        if actual != expected_sha256.upper():
            raise RuntimeError(f'Ошибка SHA-256: ожидалось {expected_sha256}, получено {actual}')

    stage = tempfile.mkdtemp(prefix='cc_upd_')
    try:
        stage_real = os.path.realpath(stage)
        total_size = 0
        with zipfile.ZipFile(zip_path, 'r') as zf:
            for info in zf.infolist():
                norm_name = info.filename.replace('\\', '/')
                if norm_name.startswith('/') or '..' in norm_name.split('/'):
                    raise RuntimeError(f'Заблокирован Zip-Slip путь в архиве: {info.filename}')
                dest_real = os.path.realpath(os.path.join(stage_real, info.filename))
                if not (dest_real == stage_real or dest_real.startswith(stage_real + os.sep)):
                    raise RuntimeError(f'Заблокирован выход за пределы каталога: {info.filename}')
                total_size += max(0, info.file_size)
                if total_size > UPDATE_MAX_UNCOMPRESSED_BYTES:
                    raise RuntimeError('Превышен допустимый размер архива обновления (Zip-Bomb защита).')
                if not info.is_dir():
                    base = os.path.basename(norm_name)
                    _, ext = os.path.splitext(base.lower())
                    if ext not in UPDATE_ALLOWED_EXTS and base != 'VERSION':
                        raise RuntimeError(f'Запрещённый тип файла в архиве обновления: {base}')
            zf.extractall(stage_real)

        src_root = None
        for root_dir, _dirs, files in os.walk(stage_real):
            if 'hub.py' in files:
                src_root = root_dir
                break
        if not src_root:
            raise RuntimeError('В архиве обновления не найден hub.py')

        # Проверяем синтаксис ВСЕХ .py файлов до копирования
        py_files = []
        for rdir, _ds, fs in os.walk(src_root):
            for fn in fs:
                if fn.endswith('.py'):
                    fp = os.path.join(rdir, fn)
                    py_files.append(fp)
                    with open(fp, 'r', encoding='utf-8') as f:
                        compile(f.read(), fp, 'exec')

        rel_to_copy = []
        for base_rel in (
            'hub.py', 'icon.ico', 'README.md', 'VERSION',
            'Запустить_Хаб.bat', 'Установить.bat', 'Удалить.bat',
            os.path.join('installer', 'install.ps1'),
            os.path.join('installer', 'uninstall.ps1'),
        ):
            if os.path.exists(os.path.join(src_root, base_rel)):
                rel_to_copy.append(base_rel)
        core_src = os.path.join(src_root, 'core')
        if os.path.isdir(core_src):
            for fn in sorted(os.listdir(core_src)):
                if fn.endswith('.py'):
                    rel_to_copy.append(os.path.join('core', fn))

        os.makedirs(target_dir, exist_ok=True)
        # Бэкап перед обновлением с откатом при ошибке
        backed_up = []
        if backup_dir:
            shutil.rmtree(backup_dir, ignore_errors=True)
            os.makedirs(backup_dir, exist_ok=True)
            for rel in rel_to_copy:
                cur_fp = os.path.join(target_dir, rel)
                if os.path.exists(cur_fp):
                    bk_fp = os.path.join(backup_dir, rel)
                    os.makedirs(os.path.dirname(bk_fp), exist_ok=True)
                    shutil.copy2(cur_fp, bk_fp)
                    backed_up.append(rel)

        try:
            for rel in rel_to_copy:
                sp = os.path.join(src_root, rel)
                dp = os.path.join(target_dir, rel)
                os.makedirs(os.path.dirname(dp), exist_ok=True)
                shutil.copy2(sp, dp)
        except Exception:
            if backup_dir:
                for rel in backed_up:
                    bk_fp = os.path.join(backup_dir, rel)
                    if os.path.exists(bk_fp):
                        shutil.copy2(bk_fp, os.path.join(target_dir, rel))
            raise
        return True
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def download_and_apply_update(update_info, target_dir=APP_DIR):
    zip_url = (update_info or {}).get('zip_url') or ''
    if not zip_url:
        raise RuntimeError('В релизе не найден ZIP-архив для обновления.')
    tmp_dir = tempfile.mkdtemp(prefix='cc_dl_')
    try:
        zip_path = os.path.join(tmp_dir, update_info.get('zip_name') or 'update.zip')
        res = subprocess.run(
            ['curl.exe', '-f', '-L', '-s', '--max-time', '60', '-o', zip_path, zip_url],
            stderr=subprocess.PIPE,
            creationflags=0x08000000,
        )
        if res.returncode != 0 or not os.path.exists(zip_path) or os.path.getsize(zip_path) < 1024:
            raise RuntimeError('Не удалось скачать архив обновления с GitHub.')
        apply_update_from_zip(
            zip_path,
            target_dir=target_dir,
            expected_sha256=(update_info or {}).get('expected_sha256') or '',
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


class HubApp:
    def __init__(self, root, pending_url=None, start_hidden=False, single_instance=None):
        self.root = root
        self._single_instance = single_instance
        self.root.title(f'Чистый хром v.{APP_VERSION}')
        self.root.geometry('980x740')
        self.root.minsize(880, 620)
        self.root.configure(bg=THEME['bg'])
        self.fonts = resolve_fonts(self.root)
        apply_oled_titlebar(self.root)

        self.cfg = load_app_config()
        # Аварийный откат пояса/GeoID после неожиданного выключения ПК
        self._crash_recovery = recover_after_crash(RECOVERY_PATH, watcher_alive_fn=any_watcher_alive)
        purge_expired_trash(TRASH_DIR)
        self._init_home_tz()

        self.ip_state = None
        self._ip_refreshing = False
        self._launching = False
        self._last_focus_reload = 0.0
        self.update_info = None
        self._checking_update = False
        self._update_interactive_pending = False
        self._chrome_update_dismissed = False
        self.color_filter = 'all'
        self.vpn_gateway = None
        self.active_vpn_adapter = get_best_vpn_adapter()
        self.profiles = self._load_all_profiles()
        self.filtered = list(self.profiles)
        self._pending_open_url = (pending_url or '').strip()

        self.glic_var = tk.BooleanVar(value=bool(self.cfg.get('glic_enabled', True)))
        self.kill_switch_var = tk.BooleanVar(value=bool(self.cfg.get('kill_switch', True)))
        self.vpn_guard_var = tk.BooleanVar(value=bool(self.cfg.get('vpn_guard', True)))
        self.geo_sync_var = tk.BooleanVar(value=bool(self.cfg.get('sync_win_geoid', True)))
        self.ai_guard_var = tk.BooleanVar(value=bool(self.cfg.get('ai_guard_enabled', False)))
        self.doh_var = tk.BooleanVar(value=bool(self.cfg.get('chrome_doh', True)))
        self.speech_block_var = tk.BooleanVar(value=bool(self.cfg.get('block_speech_api', True)))
        self.autostart_var = tk.BooleanVar(value=bool(get_autostart_status().get('enabled', False)))
        self.search_var = tk.StringVar()
        self.search_var.trace_add('write', lambda *_: self.refresh_list())

        self._region_items = [('AUTO', 'Авто (по VPN)')] + [
            (cc, f"{cc} — {get_country_display_name(cc)}") for cc in MANUAL_REGION_CHOICES
        ]
        self._label_to_region_code = {label: code for code, label in self._region_items}
        self._code_to_region_label = {code: label for code, label in self._region_items}
        saved_mode = self.cfg.get('region_mode', 'AUTO')
        if saved_mode not in self._code_to_region_label:
            saved_mode = 'AUTO'
        self.region_var = tk.StringVar(value=self._code_to_region_label[saved_mode])

        self.service_badges = {}
        self.layer_badges = {}
        self.color_filter_btns = {}

        # Win32-блокировщик настольных AI-программ (< 0.2 мс, без PowerShell)
        self.ai_guard = AIAppGuard(
            is_vpn_safe_fn=self._is_vpn_safe_for_ai_guard,
            on_blocked_fn=lambda exe, _pid: self.root.after(0, lambda e=exe: self._on_ai_app_blocked(e)),
        )
        self.ai_guard.set_apps(self.cfg.get('ai_guard_apps'))
        if self.ai_guard_var.get():
            self.ai_guard.set_enabled(True)
        self.ai_guard.start()

        # Системный трей Windows (Shell_NotifyIconW)
        self.tray = Win32TrayIcon(
            icon_path=ICON_PATH,
            tooltip=f'Чистый хром v.{APP_VERSION}',
            menu_items_fn=self._tray_menu_items,
            on_open=lambda: self.root.after(0, self.restore_from_tray),
        )
        self.tray.start()

        self._build_ui()
        self.refresh_list()
        self.refresh_tz_label()
        self._refresh_protection_layers()
        self._update_region_ui()
        self.refresh_ip_async()
        self.root.bind('<FocusIn>', self._on_window_focus)
        self.root.protocol('WM_DELETE_WINDOW', self._on_close_window)
        self.root.after(200, lambda: self.check_updates_async(silent=True))
        self.root.after(600, self._poll_ipc_signal)
        self.root.after(1500, self._poll_kill_event)
        self.root.after(5000, self._poll_vpn_adapter)
        self.root.after(10000, self._background_ip_watch)
        if start_hidden:
            self.root.after(120, self.hide_to_tray)
        if self._crash_recovery.get('recovered'):
            self.root.after(
                600,
                lambda: self._show_alert_banner(
                    'Аварийное восстановление: возвращён родной часовой пояс/регион Windows после прошлого сбоя.'
                ),
            )
        if self._pending_open_url:
            url_mem = self._pending_open_url
            self._pending_open_url = ''
            self.root.after(400, lambda u=url_mem: self.open_external_link_dialog(prefill_url=u))

    def _load_all_profiles(self):
        return load_profiles(USER_DATA_DIR) + list_vault_profiles(VAULTS_DIR)

    def _init_home_tz(self):
        changed = False
        if not self.cfg.get('home_tz') and not any_watcher_alive():
            cur = get_current_tz()
            if cur:
                self.cfg['home_tz'] = cur
                changed = True
        if not self.cfg.get('home_geoid') and not any_watcher_alive():
            geo = get_user_geoid()
            if geo:
                self.cfg['home_geoid'] = geo
                changed = True
        if changed:
            save_app_config(self.cfg)

    def _get_home_geoid(self):
        if self.cfg.get('home_geoid'):
            return self.cfg['home_geoid']
        geo = get_user_geoid()
        if geo and not any_watcher_alive():
            self.cfg['home_geoid'] = geo
            save_app_config(self.cfg)
        return geo

    def _get_home_tz(self):
        if self.cfg.get('home_tz'):
            return self.cfg['home_tz']
        for lp in (LOCK_ALL, LOCK_PID):
            meta = read_lock_info(lp)
            if meta and meta.get('orig_tz'):
                return meta['orig_tz']
        cur = get_current_tz()
        if cur and not any_watcher_alive():
            self.cfg['home_tz'] = cur
            save_app_config(self.cfg)
        return cur or 'UTC'

    def _selected_region_mode(self):
        return self._label_to_region_code.get(self.region_var.get(), 'AUTO')

    def _resolve_target_region(self, st=None):
        mode = self._selected_region_mode()
        state = st if st is not None else self.ip_state
        if mode != 'AUTO':
            return build_region_config(mode), False
        if state:
            cc = (state.get('ipinfo_country') or '').upper()
            if len(cc) == 2 and cc.isalpha() and cc not in BLOCKED_AI_COUNTRIES:
                return build_region_config(
                    cc,
                    iana_tz=state.get('iana_tz'),
                    utc_offset=state.get('utc_offset'),
                    city=state.get('city'),
                ), False
        return build_region_config(DEFAULT_SAFE_COUNTRY), True

    def _on_prefs_changed(self):
        self.cfg['kill_switch'] = bool(self.kill_switch_var.get())
        self.cfg['vpn_guard'] = bool(self.vpn_guard_var.get())
        self.cfg['sync_win_geoid'] = bool(self.geo_sync_var.get())
        self.cfg['ai_guard_enabled'] = bool(self.ai_guard_var.get())
        self.cfg['glic_enabled'] = bool(self.glic_var.get())
        self.cfg['chrome_doh'] = bool(self.doh_var.get())
        self.cfg['block_speech_api'] = bool(self.speech_block_var.get())
        self.cfg['region_mode'] = self._selected_region_mode()
        save_app_config(self.cfg)
        self._update_region_ui()
        self._refresh_protection_layers()

    def _on_autostart_toggled(self):
        want = bool(self.autostart_var.get())
        ok = set_autostart_enabled(want, os.path.abspath(__file__))
        if not ok:
            self.autostart_var.set(not want)
            messagebox.showerror('Автозапуск Windows', 'Не удалось изменить запись автозапуска в реестре HKCU.')
        else:
            status_txt = 'включён (тихий запуск в трей при входе в Windows)' if want else 'отключён'
            messagebox.showinfo('Автозапуск Windows', f'Автозапуск «Чистый хром» {status_txt}.')

    def _poll_ipc_signal(self):
        sig = consume_ipc_signal(IPC_SIGNAL_PATH)
        if sig:
            self.restore_from_tray()
            url = (sig.get('url') or '').strip()
            if url:
                self.root.after(150, lambda u=url: self.open_external_link_dialog(prefill_url=u))
        self.root.after(600, self._poll_ipc_signal)

    def _update_region_ui(self):
        reg, is_fallback = self._resolve_target_region()
        mode = self._selected_region_mode()
        if mode == 'AUTO':
            if is_fallback:
                btn_txt = f"▶  Открыть профиль · нет VPN ({reg['country']})"
            else:
                btn_txt = f"▶  Открыть профиль · {reg['country']} ({reg['name']})"
        else:
            btn_txt = f"▶  Открыть профиль · {reg['country']} ({reg['name']})"
        self.launch_btn.config(text=btn_txt)

    def _build_ui(self):
        bg = THEME['bg']
        card = THEME['card']
        surface = THEME['surface']
        border = THEME['border']
        fg = THEME['fg']
        fg_sec = THEME['fg_sec']
        muted = THEME['muted']
        accent = THEME['accent']
        f_ui = self.fonts['ui']
        f_disp = self.fonts['display']
        f_mono = self.fonts['mono']

        configure_oled_ttk_styles(self.root, self.fonts, OLED_TOKENS)

        # === ЗОНА 1: Минималистичная шапка на чистом OLED-чёрном ===
        header = tk.Frame(self.root, bg=bg)
        header.pack(fill='x', padx=18, pady=(14, 10))

        brand = tk.Frame(header, bg=bg)
        brand.pack(side='left')
        b_dot = tk.Canvas(brand, width=10, height=10, bg=bg, highlightthickness=0, bd=0)
        b_dot.create_oval(1, 1, 9, 9, fill=accent, outline='')
        b_dot.pack(side='left', padx=(0, 8), pady=(2, 0))
        tk.Label(
            brand, text='Чистый хром', bg=bg, fg=fg,
            font=(f_disp, 13, 'bold'),
        ).pack(side='left')
        tk.Label(
            brand, text=f'v{APP_VERSION}', bg=card, fg=muted,
            font=(f_mono, 8, 'bold'), padx=6, pady=2,
            highlightbackground=border, highlightthickness=1,
        ).pack(side='left', padx=(9, 0), pady=(2, 0))

        nav = tk.Frame(header, bg=bg)
        nav.pack(side='right')
        OledButton(
            nav, text='В трей', command=self.hide_to_tray,
            variant='subtle', height=28, radius=7, padx=10, font=(f_ui, 8), bg_parent=bg,
        ).pack(side='right')
        OledButton(
            nav, text='Telegram', command=self.open_telegram_chat,
            variant='subtle', height=28, radius=7, padx=10, font=(f_ui, 8), bg_parent=bg,
        ).pack(side='right', padx=(0, 4))
        OledButton(
            nav, text='Руководство', command=self.show_guide,
            variant='subtle', height=28, radius=7, padx=10, font=(f_ui, 8), bg_parent=bg,
        ).pack(side='right', padx=(0, 4))
        OledButton(
            nav, text='Подробнее', command=self.show_ip_details,
            variant='subtle', height=28, radius=7, padx=10, font=(f_ui, 8), bg_parent=bg,
        ).pack(side='right', padx=(0, 4))
        OledButton(
            nav, text='↻ Обновить IP', command=self.refresh_ip_async,
            variant='ghost', height=28, radius=7, padx=11, font=(f_ui, 8, 'bold'), bg_parent=bg,
        ).pack(side='right', padx=(0, 6))

        # === ЗОНА 2: Единая Obsidian Bento-карточка сети, AI и слоёв защиты ===
        self.status_card = tk.Frame(
            self.root, bg=card, padx=16, pady=12,
            highlightbackground=border, highlightthickness=1,
        )
        self.status_card.pack(fill='x', padx=18, pady=(0, 10))

        net_row = tk.Frame(self.status_card, bg=card)
        net_row.pack(fill='x')

        self.ip_dot = tk.Canvas(net_row, width=10, height=10, bg=card, highlightthickness=0, bd=0)
        self._ip_dot_id = self.ip_dot.create_oval(1, 1, 9, 9, fill=THEME['warn'], outline='')
        self.ip_dot.pack(side='left', padx=(0, 9), pady=(1, 0))

        self.vpn_lbl = tk.Label(
            net_row, text='Проверка IP, геолокации Google и нейросетей...',
            bg=card, fg=fg, font=(f_ui, 10, 'bold'), anchor='w',
        )
        self.vpn_lbl.pack(side='left', fill='x', expand=True, padx=(0, 10))

        OledButton(
            net_row, text='Корзина', command=self.show_trash_dialog,
            variant='ghost', height=26, radius=7, padx=10, font=(f_ui, 8, 'bold'), bg_parent=card,
        ).pack(side='right')
        self.trash_btn = net_row.winfo_children()[-1]

        OledButton(
            net_row, text='Ссылка', command=self.open_external_link_dialog,
            variant='ghost', height=26, radius=7, padx=10, font=(f_ui, 8, 'bold'), bg_parent=card,
        ).pack(side='right', padx=(0, 5))

        OledButton(
            net_row, text='VPN', command=self.show_vpn_guard_dialog,
            variant='accent_soft', height=26, radius=7, padx=11, font=(f_ui, 8, 'bold'), bg_parent=card,
        ).pack(side='right', padx=(0, 5))

        self.clean_lbl = tk.Label(
            self.status_card, text='Анализ чистоты IP, Google Terms, Google One и капчи Search...',
            bg=card, fg=fg_sec, font=(f_ui, 9), anchor='w',
        )
        self.clean_lbl.pack(fill='x', padx=(19, 0), pady=(3, 1))

        self.geo_tz_lbl = tk.Label(
            self.status_card, text='Определение часового пояса VPN...',
            bg=card, fg=muted, font=(f_ui, 8), anchor='w',
        )
        self.geo_tz_lbl.pack(fill='x', padx=(19, 0), pady=(0, 8))

        # Тонкий hairline-разделитель внутри Bento-карточки
        tk.Frame(self.status_card, bg='#141925', height=1).pack(fill='x', pady=(0, 9))

        # Ряд статус-капсул AI-сервисов
        svc_row = tk.Frame(self.status_card, bg=card)
        svc_row.pack(fill='x', pady=(0, 7))
        tk.Label(svc_row, text='AI', bg=card, fg=muted, font=(f_mono, 8, 'bold'), width=7, anchor='w').pack(side='left')
        for key, title in (
            ('google', 'Google'),
            ('chatgpt', 'ChatGPT'),
            ('claude', 'Claude'),
            ('grok', 'Grok'),
            ('perplexity', 'Perplexity'),
            ('mistral', 'Mistral'),
        ):
            pill = OledDotPill(
                svc_row, text=f'{title} · …', dot_color=muted,
                command=self.show_ip_details, bg_parent=card, height=25, font=(f_ui, 8, 'bold'), padx=9,
            )
            pill.pack(side='left', padx=(0, 6))
            self.service_badges[key] = (title, pill)

        # Ряд кликабельных слоёв защиты
        layer_row = tk.Frame(self.status_card, bg=card)
        layer_row.pack(fill='x')
        tk.Label(layer_row, text='ЗАЩИТА', bg=card, fg=muted, font=(f_mono, 8, 'bold'), width=7, anchor='w').pack(side='left')
        for lkey, ltitle, lcmd in (
            ('vpnguard', 'VPN Guard', self.show_vpn_guard_dialog),
            ('ks', 'Kill-Switch', self._toggle_ks_pill),
            ('aiguard', 'AI Guard', self.show_ai_guard_dialog),
            ('geoid', 'Регион ОС', self._toggle_geo_sync),
            ('webrtc', 'WebRTC · Пояс · Язык', self.show_leak_audit_dialog),
        ):
            pl = OledDotPill(
                layer_row, text=ltitle, dot_color=muted,
                command=lcmd, bg_parent=card, height=25, font=(f_ui, 8, 'bold'), padx=9,
            )
            pl.pack(side='left', padx=(0, 6))
            self.layer_badges[lkey] = pl

        # Контекстные баннеры (скрыты по умолчанию, появляются только при событиях)
        self.alert_frame = tk.Frame(
            self.root, bg=THEME['badge_bad_bg'], padx=14, pady=8,
            highlightbackground=OLED_TOKENS['bad_border'], highlightthickness=1,
        )
        self.alert_lbl = tk.Label(
            self.alert_frame, text='', bg=THEME['badge_bad_bg'], fg='#fecaca',
            font=(f_ui, 9, 'bold'), anchor='w', justify='left',
        )
        self.alert_lbl.pack(side='left', fill='x', expand=True)
        OledButton(
            self.alert_frame, text='Скрыть', command=self._hide_alert_banner,
            variant='danger', height=24, radius=6, padx=9, font=(f_ui, 8), bg_parent=THEME['badge_bad_bg'],
        ).pack(side='right')

        self.chrome_upd_frame = tk.Frame(
            self.root, bg=THEME['badge_warn_bg'], padx=14, pady=7,
            highlightbackground=OLED_TOKENS['warn_border'], highlightthickness=1,
        )
        tk.Label(
            self.chrome_upd_frame,
            text='Chrome скачал обновление (new_chrome.exe) — закройте Chrome и откройте профиль через Хаб для безопасного применения.',
            bg=THEME['badge_warn_bg'], fg='#fde68a', font=(f_ui, 8, 'bold'), anchor='w', justify='left',
        ).pack(side='left', fill='x', expand=True)
        OledButton(
            self.chrome_upd_frame, text='Скрыть', command=self._dismiss_chrome_upd_banner,
            variant='ghost', height=24, radius=6, padx=9, font=(f_ui, 8), bg_parent=THEME['badge_warn_bg'],
        ).pack(side='right')

        self.app_upd_frame = tk.Frame(
            self.root, bg=THEME['badge_good_bg'], padx=14, pady=7,
            highlightbackground=OLED_TOKENS['good_border'], highlightthickness=1,
        )
        self.app_upd_lbl = tk.Label(
            self.app_upd_frame, text='', bg=THEME['badge_good_bg'], fg='#6ee7b7',
            font=(f_ui, 9, 'bold'), anchor='w', justify='left',
        )
        self.app_upd_lbl.pack(side='left', fill='x', expand=True)
        OledButton(
            self.app_upd_frame, text='Позже', command=self._hide_app_upd_banner,
            variant='ghost', height=24, radius=6, padx=9, font=(f_ui, 8), bg_parent=THEME['badge_good_bg'],
        ).pack(side='right')
        OledButton(
            self.app_upd_frame, text='Обновить', command=lambda: self.update_info and self._show_update_dialog(self.update_info),
            variant='emerald', height=24, radius=6, padx=11, font=(f_ui, 8, 'bold'), bg_parent=THEME['badge_good_bg'],
        ).pack(side='right', padx=(0, 6))

        # === ЗОНА 3: Рабочая панель + Минималистичный список профилей + Hero-панель действий ===
        toolbar = tk.Frame(self.root, bg=bg)
        toolbar.pack(fill='x', padx=18, pady=(2, 8))

        search_box = tk.Frame(
            toolbar, bg=card, highlightbackground=border, highlightthickness=1, padx=9, pady=3,
        )
        search_box.pack(side='left', fill='x', expand=True, padx=(0, 10))
        tk.Label(search_box, text='⌕', bg=card, fg=muted, font=(f_ui, 11)).pack(side='left', padx=(0, 5))
        self._search_placeholder = 'Поиск по email, профилю или заметке...'
        self._search_has_placeholder = True
        ent = tk.Entry(
            search_box, textvariable=self.search_var, bg=card, fg=muted, insertbackground=accent,
            relief='flat', font=(f_ui, 9), bd=0,
        )
        ent.pack(side='left', fill='x', expand=True, ipady=3)
        ent.insert(0, self._search_placeholder)

        def _on_search_focus_in(_e):
            search_box.config(highlightbackground=accent)
            if self._search_has_placeholder:
                self._search_has_placeholder = False
                ent.delete(0, tk.END)
                ent.config(fg=fg)

        def _on_search_focus_out(_e):
            search_box.config(highlightbackground=border)
            if not ent.get().strip():
                self._search_has_placeholder = True
                ent.config(fg=muted)
                ent.insert(0, self._search_placeholder)

        ent.bind('<FocusIn>', _on_search_focus_in)
        ent.bind('<FocusOut>', _on_search_focus_out)

        # Компактные цветные точки фильтра
        filter_box = tk.Frame(toolbar, bg=card, highlightbackground=border, highlightthickness=1, padx=5, pady=3)
        filter_box.pack(side='left', padx=(0, 10))

        btn_all = tk.Label(
            filter_box, text='Все', bg=surface, fg=accent,
            font=(f_ui, 8, 'bold'), padx=7, pady=2, cursor='hand2',
        )
        btn_all.pack(side='left', padx=(0, 2))
        btn_all.bind('<Button-1>', lambda _e: self.set_color_filter('all'))
        self.color_filter_btns['all'] = btn_all

        for ck in PROFILE_COLOR_ORDER[1:]:
            cinfo = PROFILE_COLORS[ck]
            b = tk.Label(
                filter_box, text='●', bg=card, fg=cinfo['dot'],
                font=(f_ui, 10), padx=4, pady=0, cursor='hand2',
            )
            b.pack(side='left')
            b.bind('<Button-1>', lambda _e, k=ck: self.set_color_filter(k))
            self.color_filter_btns[ck] = b

        btn_none = tk.Label(
            filter_box, text='○', bg=card, fg=muted,
            font=(f_ui, 9), padx=5, pady=0, cursor='hand2',
        )
        btn_none.pack(side='left', padx=(1, 0))
        btn_none.bind('<Button-1>', lambda _e: self.set_color_filter('none'))
        self.color_filter_btns['none'] = btn_none

        self.region_cb = ttk.Combobox(
            toolbar, textvariable=self.region_var, state='readonly', width=18,
            values=[label for _, label in self._region_items], style='Dark.TCombobox', font=(f_ui, 9),
        )
        self.region_cb.pack(side='left', padx=(0, 8))
        self.region_cb.bind('<<ComboboxSelected>>', lambda _e: (self.region_cb.selection_clear(), self._on_prefs_changed()))

        OledButton(
            toolbar, text='+ Аккаунт', command=self.add_account_dialog,
            variant='secondary', height=32, radius=8, padx=12, font=(f_ui, 9, 'bold'), bg_parent=bg,
        ).pack(side='right')

        # Главный список профилей (Obsidian Canvas Cards)
        self.listbox = ProfileListView(
            self.root, fonts=self.fonts, tokens=OLED_TOKENS,
            on_double_click=lambda _r: self.launch_selected(),
            on_right_click=self._on_listbox_right_click,
        )
        self.listbox.pack(fill='both', expand=True, padx=18, pady=(0, 12))

        # Hero-панель действий: 1 главный sky-акцент + спокойные вторичные кнопки и меню
        actions = tk.Frame(self.root, bg=bg)
        actions.pack(fill='x', padx=18, pady=(0, 12))

        self.launch_btn = OledButton(
            actions, text='▶  Открыть профиль · Авто', command=self.launch_selected,
            variant='primary', height=38, radius=10, padx=18, font=(f_ui, 10, 'bold'), bg_parent=bg,
        )
        self.launch_btn.pack(side='left')

        self.iso_btn = OledButton(
            actions, text='Инкогнито', command=self.launch_isolated,
            variant='emerald', height=38, radius=10, padx=14, font=(f_ui, 9, 'bold'), bg_parent=bg,
        )
        self.iso_btn.pack(side='left', padx=(8, 0))

        self.opts_menu_btn = OledButton(
            actions, text='Опции ▾', command=self._show_options_menu,
            variant='ghost', height=36, radius=9, padx=12, font=(f_ui, 9), bg_parent=bg,
        )
        self.opts_menu_btn.pack(side='right')

        self.clean_menu_btn = OledButton(
            actions, text='Сброс следов ▾', command=self._show_clean_menu,
            variant='ghost', height=36, radius=9, padx=12, font=(f_ui, 9), bg_parent=bg,
        )
        self.clean_menu_btn.pack(side='right', padx=(0, 6))
        self._clean_buttons = [self.clean_menu_btn]

        OledButton(
            actions, text='Метка', command=self.edit_profile_meta_dialog,
            variant='secondary', height=36, radius=9, padx=12, font=(f_ui, 9), bg_parent=bg,
        ).pack(side='right', padx=(0, 6))

        # === ЗОНА 4: Тихий нижний статус-бар ===
        tk.Frame(self.root, bg='#141925', height=1).pack(fill='x')
        bot = tk.Frame(self.root, bg=card, padx=18, pady=7)
        bot.pack(fill='x')

        self.tz_lbl = tk.Label(bot, text='', bg=card, fg=muted, font=(f_ui, 8), anchor='w')
        self.tz_lbl.pack(side='left', padx=(0, 8))

        OledButton(
            bot, text='Вернуть пояс', command=self.restore_home_tz,
            variant='ghost', height=22, radius=6, padx=8, font=(f_ui, 8), bg_parent=card,
        ).pack(side='left', padx=(0, 4))
        OledButton(
            bot, text='Запомнить', command=self.remember_home_tz,
            variant='subtle', height=22, radius=6, padx=8, font=(f_ui, 8), bg_parent=card,
        ).pack(side='left')

        self.count_lbl = tk.Label(bot, text='', bg=card, fg=muted, font=(f_mono, 8), anchor='e')
        self.count_lbl.pack(side='right')

        self.update_btn = OledButton(
            bot, text='Обновления', command=lambda: self.check_updates_async(silent=False),
            variant='subtle', height=22, radius=6, padx=8, font=(f_ui, 8), bg_parent=card,
        )
        self.update_btn.pack(side='right', padx=(0, 10))

    def _popup_under_widget(self, widget, menu):
        try:
            x = widget.winfo_rootx()
            y = widget.winfo_rooty() + widget.winfo_height() + 4
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _show_clean_menu(self):
        menu = make_oled_menu(self.root, self.fonts, OLED_TOKENS)
        menu.add_command(
            label='Мягкий сброс: выбранный профиль (без разлогина)',
            foreground=THEME['good'],
            command=lambda: self.clean_selected('soft'),
        )
        menu.add_command(
            label='Мягкий сброс: ВСЕ профили (без разлогина)',
            foreground=THEME['good'],
            command=lambda: self.clean_all_profiles('soft'),
        )
        menu.add_separator()
        menu.add_command(
            label='Полный сброс: выбранный профиль (с разлогином)',
            foreground=THEME['bad'],
            command=lambda: self.clean_selected('full'),
        )
        menu.add_command(
            label='Полный сброс: ВСЕ профили (с разлогином)',
            foreground=THEME['bad'],
            command=lambda: self.clean_all_profiles('full'),
        )
        self._popup_under_widget(self.clean_menu_btn, menu)

    def _show_options_menu(self):
        menu = make_oled_menu(self.root, self.fonts, OLED_TOKENS)
        menu.add_checkbutton(
            label='Kill-Switch (закрывать Chrome при смене IP)',
            variable=self.kill_switch_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Разблокировать встроенный Gemini в Chrome (Glic)',
            variable=self.glic_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Защищённый DNS (DoH) в Chrome поверх VPN',
            variable=self.doh_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Скрывать русские TTS-голоса (--disable-speech-api)',
            variable=self.speech_block_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Сокетный VPN Guard (0 мс при TUN)',
            variable=self.vpn_guard_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Синхронизация региона Windows (GeoID)',
            variable=self.geo_sync_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Автозапуск с Windows (тихо в трей)',
            variable=self.autostart_var,
            command=self._on_autostart_toggled,
            selectcolor=THEME['accent'],
        )
        menu.add_separator()
        menu.add_command(label='Аудит утечек и User-Щит (без UAC)...', command=self.show_leak_audit_dialog)
        menu.add_command(label='Настроить AI Guard (настольные AI)...', command=self.show_ai_guard_dialog)
        menu.add_command(label='VPN Guard и список VPN-клиентов...', command=self.show_vpn_guard_dialog)
        menu.add_separator()
        menu.add_command(label='Бэкап профиля в .zip...', command=self.backup_selected_profile_dialog)
        menu.add_command(label='Восстановить .zip-бэкап как Сейф...', command=self.restore_profile_zip_dialog)
        menu.add_command(label='Экспорт настроек и меток (.json)...', command=self.export_settings_dialog)
        menu.add_command(label='Импорт настроек и меток (.json)...', command=self.import_settings_dialog)
        menu.add_separator()
        menu.add_command(label='Обновить список профилей', command=self.reload_profiles)
        self._popup_under_widget(self.opts_menu_btn, menu)

    def _show_alert_banner(self, text):
        self.alert_lbl.config(text=text)
        if not self.alert_frame.winfo_ismapped():
            self.alert_frame.pack(fill='x', padx=18, pady=(0, 8), after=self.status_card)

    def _hide_alert_banner(self):
        if self.alert_frame.winfo_ismapped():
            self.alert_frame.pack_forget()

    def _dismiss_chrome_upd_banner(self):
        self._chrome_update_dismissed = True
        if self.chrome_upd_frame.winfo_ismapped():
            self.chrome_upd_frame.pack_forget()

    def _show_app_upd_banner(self, latest_ver):
        self.app_upd_lbl.config(text=f'Доступно обновление Чистый хром v.{latest_ver} (у вас v.{APP_VERSION})')
        if not self.app_upd_frame.winfo_ismapped():
            self.app_upd_frame.pack(fill='x', padx=18, pady=(0, 8), after=self.status_card)

    def _hide_app_upd_banner(self):
        if self.app_upd_frame.winfo_ismapped():
            self.app_upd_frame.pack_forget()

    def _sync_chrome_upd_banner(self):
        pending = has_pending_chrome_update()
        if pending and not self._chrome_update_dismissed:
            if not self.chrome_upd_frame.winfo_ismapped():
                self.chrome_upd_frame.pack(fill='x', padx=18, pady=(0, 8), after=self.status_card)
        elif not pending:
            self._chrome_update_dismissed = False
            if self.chrome_upd_frame.winfo_ismapped():
                self.chrome_upd_frame.pack_forget()

    def _on_window_focus(self, event):
        if event.widget is not self.root:
            return
        now = time.time()
        if now - self._last_focus_reload < 5.0:
            return
        self._last_focus_reload = now
        self.reload_profiles(quiet=True)

    def _get_profile_meta(self, pdir):
        all_meta = self.cfg.get('profile_meta') or {}
        m = all_meta.get(pdir)
        if not isinstance(m, dict):
            return {'color': 'none', 'note': '', 'home_country': ''}
        color = m.get('color', 'none')
        if color not in PROFILE_COLORS:
            color = 'none'
        hc = (m.get('home_country') or '').strip().upper()
        if len(hc) != 2 or not hc.isalpha():
            hc = ''
        return {'color': color, 'note': (m.get('note') or '').strip(), 'home_country': hc}

    def _set_profile_meta(self, pdir, color=None, note=None, home_country=None):
        all_meta = self.cfg.setdefault('profile_meta', {})
        cur = self._get_profile_meta(pdir)
        new_color = cur['color'] if color is None else (color if color in PROFILE_COLORS else 'none')
        new_note = cur['note'] if note is None else (note or '').strip()
        new_hc = cur['home_country'] if home_country is None else (home_country or '').strip().upper()
        if len(new_hc) != 2 or not new_hc.isalpha():
            new_hc = ''
        if new_color == 'none' and not new_note and not new_hc:
            all_meta.pop(pdir, None)
        else:
            entry = {'color': new_color, 'note': new_note}
            if new_hc:
                entry['home_country'] = new_hc
            all_meta[pdir] = entry
        save_app_config(self.cfg)
        self.refresh_list(select_dir=pdir)

    def reload_profiles(self, select_dir=None, quiet=False):
        cur_row = self._selected_profile()
        keep_dir = select_dir or (cur_row['dir'] if cur_row else None)
        self.profiles = self._load_all_profiles()
        self.refresh_list(select_dir=keep_dir)
        self._refresh_protection_layers()

    def set_color_filter(self, color_key):
        if color_key != 'all' and self.color_filter == color_key:
            self.color_filter = 'all'
        else:
            self.color_filter = color_key
        for k, btn in self.color_filter_btns.items():
            active = (k == self.color_filter)
            if k == 'all':
                btn.config(bg=THEME['surface'] if active else THEME['card'], fg=THEME['accent'] if active else THEME['muted'])
            elif k == 'none':
                btn.config(bg=THEME['surface'] if active else THEME['card'], fg=THEME['fg'] if active else THEME['muted'])
            else:
                cinfo = PROFILE_COLORS[k]
                btn.config(
                    bg=THEME['surface'] if active else THEME['card'],
                    fg='#ffffff' if active else cinfo['dot'],
                )
        self.refresh_list()

    def refresh_list(self, select_dir=None):
        cur_row = self._selected_profile()
        keep_dir = select_dir or (cur_row['dir'] if cur_row else None)
        q_raw = '' if getattr(self, '_search_has_placeholder', False) else self.search_var.get()
        q = q_raw.strip().lower()
        self.filtered = []
        for r in self.profiles:
            meta = self._get_profile_meta(r['dir'])
            ck = meta['color']
            note = meta['note']
            cname = PROFILE_COLORS[ck]['name'].lower()
            if self.color_filter != 'all' and ck != self.color_filter:
                continue
            if q:
                hay = f"{r['dir']} {r['email']} {r['name']} {note} {cname} {meta.get('home_country', '')}".lower()
                if q not in hay:
                    continue
            self.filtered.append(r)

        active_cc = (self.ip_state or {}).get('ipinfo_country', '')
        self.listbox.set_items(self.filtered, self._get_profile_meta, select_dir=keep_dir, active_country=active_cc)
        if hasattr(self, 'count_lbl'):
            self.count_lbl.config(text=f"Профилей: {len(self.filtered)} / {len(self.profiles)}")

    def _on_listbox_right_click(self, event, row=None):
        target = row or self._selected_profile()
        if not target:
            return
        menu = make_oled_menu(self.root, self.fonts, OLED_TOKENS)
        for ck in PROFILE_COLOR_ORDER[1:]:
            cinfo = PROFILE_COLORS[ck]
            menu.add_command(
                label=f"●  {cinfo['name']}",
                foreground=cinfo['fg'],
                command=lambda p=target['dir'], k=ck: self._set_profile_meta(p, color=k),
            )
        menu.add_command(
            label='○  Сбросить цвет',
            command=lambda p=target['dir']: self._set_profile_meta(p, color='none'),
        )
        menu.add_separator()
        menu.add_command(label='Изменить метку и заметку...', command=lambda r=target: self.edit_profile_meta_dialog(r))
        menu.add_command(label='Открыть профиль', command=self.launch_selected)
        menu.add_command(label='Открыть ссылку в этом профиле...', command=lambda r=target: self.open_external_link_dialog(target_row=r))
        menu.add_command(label='Сделать ZIP-бэкап профиля...', command=lambda r=target: self.backup_selected_profile_dialog(r))
        menu.add_separator()
        menu.add_command(label='Удалить в Корзину (30 дней)...', foreground=THEME['bad'], command=lambda r=target: self.delete_selected_to_trash(r))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _build_color_swatch_picker(self, parent, initial_color='none'):
        selected = [initial_color if initial_color in PROFILE_COLORS else 'none']
        btns = {}
        row1 = tk.Frame(parent, bg=THEME['bg'])
        row1.pack(fill='x')

        def pick(ck):
            selected[0] = ck
            for k, b in btns.items():
                ci = PROFILE_COLORS[k]
                is_sel = (k == ck)
                b.config(
                    bg=THEME['accent'] if is_sel else ci['bg'],
                    fg='#ffffff' if is_sel else ci['fg'],
                    highlightbackground='#ffffff' if is_sel else THEME['border'],
                    highlightthickness=2 if is_sel else 1,
                )

        for idx, ck in enumerate(PROFILE_COLOR_ORDER):
            ci = PROFILE_COLORS[ck]
            dot = '● ' if ck != 'none' else '○ '
            b = tk.Button(
                row1, text=f"{dot}{ci['name']}", command=lambda k=ck: pick(k),
                relief='flat', padx=8, pady=5, font=('Segoe UI', 8, 'bold'), cursor='hand2'
            )
            b.grid(row=idx // 4, column=idx % 4, padx=3, pady=3, sticky='ew')
            row1.grid_columnconfigure(idx % 4, weight=1)
            btns[ck] = b

        pick(selected[0])
        return selected

    def add_account_dialog(self):
        next_dir = next_free_profile_dir(USER_DATA_DIR)
        dlg = tk.Toplevel(self.root)
        dlg.title('Добавить Google-аккаунт (профиль или Сейф Chrome)')
        dlg.geometry('540x430')
        dlg.minsize(500, 400)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text=f'Создание нового профиля Chrome ({next_dir} или Сейф)',
            bg=THEME['bg'], fg=THEME['accent'], font=('Segoe UI', 11, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 10))

        tk.Label(dlg, text='Название профиля (например: Рабочий, Gemini Pro #2):', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16)
        name_var = tk.StringVar(value=f"Аккаунт {next_dir.replace('Profile ', '#')}")
        name_ent = tk.Entry(
            dlg, textvariable=name_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=('Segoe UI', 10), highlightbackground=THEME['border'], highlightcolor=THEME['accent'], highlightthickness=1
        )
        name_ent.pack(fill='x', padx=16, pady=(4, 10), ipady=5)
        name_ent.focus_set()
        name_ent.select_range(0, tk.END)

        tk.Label(dlg, text='Заметка (необязательно — подписка, регион, статус):', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16)
        note_var = tk.StringVar()
        tk.Entry(
            dlg, textvariable=note_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=('Segoe UI', 10), highlightbackground=THEME['border'], highlightcolor=THEME['accent'], highlightthickness=1
        ).pack(fill='x', padx=16, pady=(4, 10), ipady=5)

        tk.Label(dlg, text='Цвет метки:', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16, pady=(0, 4))
        sw_holder = tk.Frame(dlg, bg=THEME['bg'])
        sw_holder.pack(fill='x', padx=13, pady=(0, 10))
        picked_color = self._build_color_swatch_picker(sw_holder, initial_color='green')

        vault_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            dlg, text='Создать как изолированный Сейф (отдельный --user-data-dir, нулевая связь с другими)',
            variable=vault_var, bg=THEME['bg'], fg='#38bdf8', selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#7dd3fc', font=('Segoe UI', 9, 'bold')
        ).pack(anchor='w', padx=16, pady=(0, 6))

        open_now_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            dlg, text='Сразу открыть новый профиль на странице входа в Google',
            variable=open_now_var, bg=THEME['bg'], fg=THEME['fg'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff', font=('Segoe UI', 9)
        ).pack(anchor='w', padx=16, pady=(0, 12))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_create():
            display_name = name_var.get().strip() or next_dir
            note_val = note_var.get().strip()
            color_val = picked_color[0]
            open_now = bool(open_now_var.get())
            is_vault = bool(vault_var.get())
            reg, _ = self._resolve_target_region()
            chrome_exe = find_chrome()
            chrome_running = bool(get_running_chrome_pids(exclude_iso=True))
            try:
                if is_vault:
                    new_row = create_vault_profile(
                        VAULTS_DIR, display_name,
                        patch_prefs_fn=patch_prefs_dict,
                        harden_fn=harden_user_data,
                        region=reg, chrome_exe=chrome_exe,
                    )
                else:
                    new_row = create_new_profile_dir(
                        display_name,
                        user_data_dir=USER_DATA_DIR,
                        region=reg,
                        update_local_state=not chrome_running,
                    )
            except Exception as e:
                messagebox.showerror('Ошибка создания профиля', str(e), parent=dlg)
                return

            self._set_profile_meta(new_row['dir'], color=color_val, note=note_val)
            self.reload_profiles(select_dir=new_row['dir'])
            dlg.destroy()

            if open_now:
                self._prepare_fresh_ip_then(
                    lambda st, cur_ip: self._do_launch_selected(
                        new_row, st, cur_ip, start_url='https://accounts.google.com/'
                    )
                )
            else:
                kind_txt = 'изолированный Сейф' if is_vault else f"профиль {new_row['dir']}"
                messagebox.showinfo(
                    'Профиль создан',
                    f"Создан новый чистый {kind_txt} ({display_name}).\n"
                    f"Откройте его из списка, чтобы войти в Google-аккаунт."
                )

        tk.Button(
            bar, text='Создать профиль', command=on_create,
            bg=THEME['accent'], fg='#ffffff', relief='flat', padx=14, pady=7, font=('Segoe UI', 9, 'bold')
        ).pack(side='left')
        tk.Button(
            bar, text='Отмена', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=14, pady=7, font=('Segoe UI', 9)
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_create())

    def edit_profile_meta_dialog(self, row=None):
        target = row or self._selected_profile()
        if not target:
            messagebox.showinfo('Нет профиля', 'Выберите профиль в списке.')
            return
        cur_meta = self._get_profile_meta(target['dir'])

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Метка, цвет и страна — {target['dir']}")
        dlg.geometry('520x385')
        dlg.minsize(470, 355)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text=f"{target['dir']}  ·  {target['email']}  ({target['name']})",
            bg=THEME['bg'], fg=THEME['accent'], font=('Segoe UI', 10, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 10))

        tk.Label(dlg, text='Заметка (отображается в списке и участвует в поиске):', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16)
        note_var = tk.StringVar(value=cur_meta['note'])
        note_ent = tk.Entry(
            dlg, textvariable=note_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=('Segoe UI', 10), highlightbackground=THEME['border'], highlightcolor=THEME['accent'], highlightthickness=1
        )
        note_ent.pack(fill='x', padx=16, pady=(4, 10), ipady=5)
        note_ent.focus_set()

        bound_items = [('', 'Не привязана (любой VPN)')] + [
            (cc, f"{cc} — {get_country_display_name(cc)}") for cc in MANUAL_REGION_CHOICES
        ]
        lbl_to_cc = {lbl: cc for cc, lbl in bound_items}
        cc_to_lbl = {cc: lbl for cc, lbl in bound_items}
        init_cc = cur_meta.get('home_country', '')
        if init_cc and init_cc not in cc_to_lbl:
            lbl = f"{init_cc} — {get_country_display_name(init_cc)}"
            bound_items.append((init_cc, lbl))
            lbl_to_cc[lbl] = init_cc
            cc_to_lbl[init_cc] = lbl

        tk.Label(
            dlg, text='Привязка к стране аккаунта (предупредит при запуске под другим VPN):',
            bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w'
        ).pack(fill='x', padx=16)
        bound_var = tk.StringVar(value=cc_to_lbl.get(init_cc, bound_items[0][1]))
        bound_cb = ttk.Combobox(
            dlg, textvariable=bound_var, state='readonly',
            values=[lbl for _, lbl in bound_items], style='Dark.TCombobox', font=('Segoe UI', 9)
        )
        bound_cb.pack(fill='x', padx=16, pady=(4, 12))

        tk.Label(dlg, text='Цвет маркировки:', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16, pady=(0, 4))
        sw_holder = tk.Frame(dlg, bg=THEME['bg'])
        sw_holder.pack(fill='x', padx=13, pady=(0, 14))
        picked_color = self._build_color_swatch_picker(sw_holder, initial_color=cur_meta['color'])

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_save():
            self._set_profile_meta(
                target['dir'],
                color=picked_color[0],
                note=note_var.get(),
                home_country=lbl_to_cc.get(bound_var.get(), ''),
            )
            dlg.destroy()

        def on_clear():
            self._set_profile_meta(target['dir'], color='none', note='', home_country='')
            dlg.destroy()

        OledButton(bar, text='Сохранить', command=on_save, variant='primary', height=32, padx=14, bg_parent=THEME['bg']).pack(side='left')
        OledButton(bar, text='Сбросить метку', command=on_clear, variant='danger', height=32, padx=12, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))
        OledButton(bar, text='Отмена', command=dlg.destroy, variant='ghost', height=32, padx=14, bg_parent=THEME['bg']).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_save())

    # === Системный трей, слои защиты, VPN Guard, AI Guard, Корзина, Внешние ссылки ===

    def _tray_menu_items(self):
        ai_lbl = f"AI Guard: {'ВКЛ ✓' if self.ai_guard.enabled else 'выкл'}"
        return [
            ('Открыть Чистый хром', lambda: self.root.after(0, self.restore_from_tray)),
            (ai_lbl, lambda: self.root.after(0, self._toggle_ai_guard_quick)),
            ('VPN Guard / Адаптеры...', lambda: self.root.after(0, self.show_vpn_guard_dialog)),
            None,
            ('Вернуть родной пояс и регион', lambda: self.root.after(0, self.restore_home_tz)),
            None,
            ('Выход', lambda: self.root.after(0, self.exit_app)),
        ]

    def hide_to_tray(self):
        try:
            self.root.withdraw()
        except Exception:
            pass

    def restore_from_tray(self):
        try:
            self.root.deiconify()
            self.root.state('normal')
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def _on_close_window(self):
        # Если активен AI Guard или сокетный VPN-шлюз — сворачиваем в трей, чтобы защита не отключилась
        if self.ai_guard.enabled or (self.vpn_gateway and self.vpn_gateway.is_running):
            self.hide_to_tray()
            return
        self.exit_app()

    def exit_app(self):
        try:
            self.ai_guard.stop()
        except Exception:
            pass
        try:
            if self.vpn_gateway:
                self.vpn_gateway.stop()
        except Exception:
            pass
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            if self._single_instance:
                self._single_instance.release()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def _is_vpn_safe_for_ai_guard(self):
        # Безопасно, если последний проверенный IP не из заблокированной страны (или активен TUN и IP не РФ)
        st = self.ip_state
        if st:
            cc = (st.get('ipinfo_country') or '').upper()
            if cc and cc != '?' and cc not in BLOCKED_AI_COUNTRIES:
                return True
            if cc in BLOCKED_AI_COUNTRIES:
                return False
        return bool(get_best_vpn_adapter())

    def _on_ai_app_blocked(self, exe_name):
        self._show_alert_banner(
            f'AI GUARD ЗАБЛОКИРОВАЛ ЗАПУСК {exe_name} — VPN не активен или IP в блокируемой стране! Включите VPN.'
        )

    def _toggle_ai_guard_quick(self):
        new_val = not self.ai_guard.enabled
        pre = self.ai_guard.set_enabled(new_val)
        self.ai_guard_var.set(new_val)
        self._on_prefs_changed()
        if new_val and pre:
            messagebox.showinfo(
                'AI Guard включён',
                f"Защита настольных AI-программ включена.\n\n"
                f"Уже открытые процессы НЕ закрыты, чтобы не потерять данные:\n• " + '\n• '.join(pre)
            )

    def _toggle_geo_sync(self):
        self.geo_sync_var.set(not self.geo_sync_var.get())
        self._on_prefs_changed()

    def _toggle_ks_pill(self):
        self.kill_switch_var.set(not self.kill_switch_var.get())
        self._on_prefs_changed()

    def _explain_static_layers(self):
        cur_geo = get_user_geoid()
        geo_iso = geoid_to_country(cur_geo) or str(cur_geo or '?')
        messagebox.showinfo(
            'Слои защиты Chrome',
            f"При каждом запуске профиля из Хаба автоматически применяются:\n"
            f"• WebRTC — запрет утечки реального UDP IP (disable_non_proxied_udp)\n"
            f"• Пояс ОС — переключение на часовой пояс VPN с аварийным откатом (timezone_recovery.json)\n"
            f"• Регион ОС (GeoID) — сейчас {geo_iso}; синхронизация {'ВКЛ' if self.geo_sync_var.get() else 'выкл'} (русский язык ОС не меняется)\n"
            f"• Язык/Гео — патчинг Local State / Preferences под страну VPN и запрет X-Geo"
        )

    def _poll_vpn_adapter(self):
        self.active_vpn_adapter = get_best_vpn_adapter()
        self._refresh_protection_layers()
        self.root.after(5000, self._poll_vpn_adapter)

    def _refresh_protection_layers(self):
        if not self.layer_badges:
            return
        good_s = (THEME['good'], '#cbd5e1', '#0d1514', OLED_TOKENS['good_border'])
        warn_s = (THEME['warn'], '#fde68a', '#161207', OLED_TOKENS['warn_border'])
        off_s = (THEME['muted'], THEME['muted'], '#0c0f15', THEME['border'])

        def set_pill(key, label, st_tuple):
            pill = self.layer_badges.get(key)
            if pill:
                dot_c, fg_c, fill_c, bd_c = st_tuple
                pill.set_state(text=label, dot_color=dot_c, fg=fg_c, fill=fill_c, border=bd_c)

        set_pill('webrtc', 'WebRTC · Пояс · Язык', good_s)
        set_pill('geoid', 'Регион ОС' if self.geo_sync_var.get() else 'Регион ОС · выкл', good_s if self.geo_sync_var.get() else off_s)
        set_pill('ks', 'Kill-Switch' if self.kill_switch_var.get() else 'Kill-Switch · выкл', good_s if self.kill_switch_var.get() else warn_s)

        if self.vpn_guard_var.get():
            if self.vpn_gateway and self.vpn_gateway.is_running:
                set_pill('vpnguard', 'VPN Guard 0ms', good_s)
            elif self.active_vpn_adapter:
                set_pill('vpnguard', 'VPN Guard', good_s)
            else:
                set_pill('vpnguard', 'VPN Guard · прокси', warn_s)
        else:
            set_pill('vpnguard', 'VPN Guard · выкл', off_s)

        set_pill('aiguard', 'AI Guard' if self.ai_guard.enabled else 'AI Guard · выкл', good_s if self.ai_guard.enabled else off_s)

        if hasattr(self, 'trash_btn'):
            cnt = len(list_trash_items(TRASH_DIR))
            self.trash_btn.config(
                text=f'Корзина ({cnt})' if cnt else 'Корзина',
                variant='danger' if cnt else 'ghost',
            )
        if hasattr(self, 'tray'):
            tun_txt = self.active_vpn_adapter['name'] if self.active_vpn_adapter else 'нет TUN'
            self.tray.update_tooltip(f"Чистый хром v.{APP_VERSION} | {tun_txt} | AI Guard: {'ВКЛ' if self.ai_guard.enabled else 'выкл'}")

    def _on_vpn_tunnel_dropped(self, _if_index, adapter_name):
        def handle():
            if self.kill_switch_var.get():
                kill_all_chrome_processes()
                self.restore_home_tz()
            self._show_alert_banner(
                f'VPN GUARD: туннель {adapter_name} оборвался! Сокетный шлюз мгновенно перекрыл трафик (0 мс) и закрыл Chrome.'
            )
            self.active_vpn_adapter = get_best_vpn_adapter()
            self._refresh_protection_layers()
            self.refresh_ip_async()
        self.root.after(0, handle)

    def _ensure_vpn_gateway(self):
        if not self.vpn_guard_var.get():
            return None
        adapter = get_best_vpn_adapter()
        self.active_vpn_adapter = adapter
        if not adapter:
            return None
        if self.vpn_gateway and self.vpn_gateway.is_running and self.vpn_gateway.if_index == adapter['if_index']:
            return self.vpn_gateway
        if self.vpn_gateway:
            self.vpn_gateway.stop()
            self.vpn_gateway = None
        gw = VPNGatewayServer(
            if_index=adapter['if_index'],
            adapter_name=adapter['name'] or adapter['desc'],
            on_tunnel_drop=self._on_vpn_tunnel_dropped,
        )
        try:
            gw.start()
            self.vpn_gateway = gw
            self._refresh_protection_layers()
            return gw
        except Exception:
            return None

    def show_vpn_guard_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title('VPN Guard — сокетный шлюз 0 мс и адаптеры')
        dlg.geometry('620x460')
        dlg.minsize(560, 400)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Сокетный VPN Guard (127.0.0.1 + IP_UNICAST_IF)',
            bg=THEME['bg'], fg=THEME['accent'], font=('Segoe UI', 11, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 4))
        tk.Label(
            dlg,
            text='Привязывает сокеты Chrome к активному TUN/VPN-адаптеру: при падении туннеля трафик\n'
                 'обрывается за 0 мс. Если VPN работает в режиме системного прокси/роутера (без TUN),\n'
                 'шлюз автоматически уходит в режим ожидания и не мешает подключению.',
            bg=THEME['bg'], fg=THEME['muted'], font=('Segoe UI', 9), anchor='w', justify='left'
        ).pack(fill='x', padx=16, pady=(0, 10))

        tk.Checkbutton(
            dlg, text='Включить сокетный VPN Guard при наличии TUN-адаптера',
            variable=self.vpn_guard_var, command=self._on_prefs_changed,
            bg=THEME['bg'], fg=THEME['good'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff', font=('Segoe UI', 9, 'bold')
        ).pack(anchor='w', padx=16, pady=(0, 10))

        txt = tk.Text(
            dlg, bg=THEME['card'], fg=THEME['fg'], relief='flat', font=('Consolas', 9),
            wrap='word', padx=12, pady=10, height=9, highlightbackground=THEME['border'], highlightthickness=1
        )
        txt.pack(fill='both', expand=True, padx=16, pady=(0, 10))

        def fill_status():
            vpns = list_vpn_adapters()
            self.active_vpn_adapter = vpns[0] if vpns else None
            gw_txt = f"АКТИВЕН ({self.vpn_gateway.proxy_url} → {self.vpn_gateway.adapter_name})" if (self.vpn_gateway and self.vpn_gateway.is_running) else 'Ожидание запуска Chrome'
            lines = [f"Сокетный шлюз: {gw_txt}", '']
            if vpns:
                lines.append(f"Найдено активных VPN/TUN-адаптеров: {len(vpns)}")
                for a in vpns:
                    lines.append(f"  • [{a['if_index']}] {a['name']} — {a['desc']} (IP: {', '.join(a['ips'])})")
            else:
                lines.append('Активный TUN/VPN-адаптер сейчас не обнаружен.')
                lines.append('Если вы используете режим системного прокси или роутерный VPN — это нормально,')
                lines.append('защиту обеспечивает IP Kill-Switch.')
            txt.config(state='normal')
            txt.delete('1.0', 'end')
            txt.insert('1.0', '\n'.join(lines))
            txt.config(state='disabled')
            self._refresh_protection_layers()

        fill_status()

        clients = detect_vpn_clients()
        if clients:
            c_row = tk.Frame(dlg, bg=THEME['bg'])
            c_row.pack(fill='x', padx=16, pady=(0, 8))
            tk.Label(c_row, text='Открыть VPN-клиент:', bg=THEME['bg'], fg=THEME['muted'], font=('Segoe UI', 8, 'bold')).pack(side='left', padx=(0, 6))
            for cl in clients[:4]:
                tk.Button(
                    c_row, text=cl['name'], command=lambda p=cl['path']: launch_vpn_client(p),
                    bg='#09192e', fg='#38bdf8', relief='flat', padx=8, pady=3, font=('Segoe UI', 8, 'bold')
                ).pack(side='left', padx=(0, 5))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        tk.Button(
            bar, text='Обновить адаптеры', command=fill_status,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=12, pady=6, font=('Segoe UI', 9)
        ).pack(side='left')
        tk.Button(
            bar, text='Параметры VPN Windows', command=open_windows_vpn_settings,
            bg=THEME['btn_alt'], fg=THEME['muted'], relief='flat', padx=12, pady=6, font=('Segoe UI', 9)
        ).pack(side='left', padx=(8, 0))
        tk.Button(
            bar, text='Закрыть', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=14, pady=6, font=('Segoe UI', 9)
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def show_ai_guard_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title('AI Guard — защита настольных AI-программ без VPN')
        dlg.geometry('560x500')
        dlg.minsize(500, 440)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Win32 AI Guard (CreateToolhelp32Snapshot, < 0.2 мс)',
            bg=THEME['bg'], fg=THEME['accent'], font=('Segoe UI', 11, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 4))
        tk.Label(
            dlg,
            text='Не даёт случайно открыть отмеченные десктопные AI-программы при выключенном VPN\n'
                 'или РФ-IP. Уже открытые окна не закрывает. Системные и VPN-процессы защищены.',
            bg=THEME['bg'], fg=THEME['muted'], font=('Segoe UI', 9), anchor='w', justify='left'
        ).pack(fill='x', padx=16, pady=(0, 10))

        en_var = tk.BooleanVar(value=self.ai_guard.enabled)

        def on_toggle_en():
            pre = self.ai_guard.set_enabled(en_var.get())
            self.ai_guard_var.set(en_var.get())
            self._on_prefs_changed()
            if en_var.get() and pre:
                messagebox.showinfo(
                    'AI Guard включён',
                    'Уже открытые окна оставлены без изменений:\n• ' + '\n• '.join(pre),
                    parent=dlg
                )

        tk.Checkbutton(
            dlg, text='Включить блокировку запуска AI-программ без VPN',
            variable=en_var, command=on_toggle_en,
            bg=THEME['bg'], fg=THEME['good'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff', font=('Segoe UI', 9, 'bold')
        ).pack(anchor='w', padx=16, pady=(0, 8))

        apps_box = tk.Frame(dlg, bg=THEME['card'], padx=12, pady=10, highlightbackground=THEME['border'], highlightthickness=1)
        apps_box.pack(fill='both', expand=True, padx=16, pady=(0, 10))

        app_vars = {}

        def render_apps():
            for w in apps_box.winfo_children():
                w.destroy()
            app_vars.clear()
            cur_apps = self.ai_guard.get_apps()
            for idx, (exe, flag) in enumerate(sorted(cur_apps.items(), key=lambda kv: kv[0].lower())):
                v = tk.BooleanVar(value=bool(flag))
                app_vars[exe] = v

                def on_chk():
                    new_map = {k: bool(var.get()) for k, var in app_vars.items()}
                    self.ai_guard.set_apps(new_map)
                    self.cfg['ai_guard_apps'] = self.ai_guard.get_apps()
                    save_app_config(self.cfg)

                tk.Checkbutton(
                    apps_box, text=exe, variable=v, command=on_chk,
                    bg=THEME['card'], fg=THEME['fg'], selectcolor='#000000',
                    activebackground=THEME['card'], activeforeground='#ffffff', font=('Consolas', 9), anchor='w'
                ).grid(row=idx // 2, column=idx % 2, sticky='w', padx=6, pady=3)
            apps_box.grid_columnconfigure(0, weight=1)
            apps_box.grid_columnconfigure(1, weight=1)

        render_apps()

        add_row = tk.Frame(dlg, bg=THEME['bg'])
        add_row.pack(fill='x', padx=16, pady=(0, 10))
        add_var = tk.StringVar()
        tk.Entry(
            add_row, textvariable=add_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=('Consolas', 9), highlightbackground=THEME['border'], highlightthickness=1
        ).pack(side='left', fill='x', expand=True, ipady=4, padx=(0, 8))

        def on_add_exe():
            exe = sanitize_exe_name(add_var.get())
            if not exe:
                return
            if is_protected_process(exe):
                messagebox.showwarning('Защищённый процесс', f'{exe} относится к системным или VPN-процессам и не может быть добавлен в блок-лист.', parent=dlg)
                return
            cur = self.ai_guard.get_apps()
            cur[exe] = True
            self.ai_guard.set_apps(cur)
            self.cfg['ai_guard_apps'] = self.ai_guard.get_apps()
            save_app_config(self.cfg)
            add_var.set('')
            render_apps()

        tk.Button(
            add_row, text='+ Добавить .exe', command=on_add_exe,
            bg=THEME['accent'], fg='#ffffff', relief='flat', padx=10, pady=4, font=('Segoe UI', 9, 'bold')
        ).pack(side='right')

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        tk.Button(
            bar, text='Закрыть', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=16, pady=6, font=('Segoe UI', 9)
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def delete_selected_to_trash(self, row=None):
        target = row or self._selected_profile()
        if not target:
            return
        if not target.get('is_vault') and target['dir'] == 'Default':
            messagebox.showwarning('Защита Default', 'Основной системный профиль Default нельзя удалять в Корзину.')
            return
        is_vault = bool(target.get('is_vault'))
        src_path = target['user_data_dir'] if is_vault else os.path.join(USER_DATA_DIR, target['dir'])
        kind = 'vault' if is_vault else 'chrome_profile'
        orig_key = target['vault_id'] if is_vault else target['dir']

        body = (
            f"Объект: {'Изолированный Сейф' if is_vault else 'Профиль Chrome'} — {target['name']} ({target['email']})\n"
            f"Путь: {src_path}\n\n"
            f"ЧТО ПРОИЗОЙДЁТ:\n"
            f"• Папка профиля будет перемещена в обратимую Корзину на 30 дней (%LOCALAPPDATA%\\CleanChromeHub\\trash).\n"
            f"• Вы сможете в любой момент полностью восстановить профиль кнопкой «Корзина».\n"
            f"• Если Chrome открыт, перед переносом его процессы будут закрыты."
        )
        ok = self._confirm_clean_dialog(
            title='Переместить профиль в Корзину',
            header_text=f"ПЕРЕМЕСТИТЬ В КОРЗИНУ (30 ДНЕЙ): {target['name']}",
            accent_bg='#3d0c12',
            accent_fg='#ffb4b4',
            body_text=body,
            check_text='Я подтверждаю перенос выбранного профиля в обратимую Корзину',
            confirm_label='Переместить в Корзину',
        )
        if not ok:
            return

        pids = get_running_chrome_pids(match_token=target['vault_id']) if is_vault else get_running_chrome_pids(exclude_iso=True)
        if pids:
            kill_pids(pids)
        try:
            move_profile_to_trash(
                TRASH_DIR, src_path, kind=kind, original_key=orig_key,
                display_name=target['name'], email=target['email'], vaults_root=VAULTS_DIR
            )
            self.reload_profiles()
            messagebox.showinfo('Перемещено в Корзину', f"Профиль «{target['name']}» перемещён в Корзину (хранится 30 дней).")
        except Exception as e:
            messagebox.showerror('Ошибка удаления', str(e))

    def show_trash_dialog(self):
        purge_expired_trash(TRASH_DIR)
        dlg = tk.Toplevel(self.root)
        dlg.title('Корзина профилей (хранение 30 дней)')
        dlg.geometry('680x440')
        dlg.minsize(580, 380)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Обратимая Корзина (квота 10 ГиБ, автоочистка через 30 дней)',
            bg=THEME['bg'], fg=THEME['accent'], font=('Segoe UI', 10, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 8))

        frame = tk.Frame(dlg, bg=THEME['card'], padx=2, pady=2, highlightbackground=THEME['border'], highlightthickness=1)
        frame.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        lb = tk.Listbox(
            frame, bg=THEME['card'], fg=THEME['fg'], selectbackground=THEME['accent'],
            selectforeground='#ffffff', relief='flat', highlightthickness=0, font=('Consolas', 9)
        )
        lb.pack(fill='both', expand=True)

        items_ref = []

        def reload_trash():
            items_ref.clear()
            items_ref.extend(list_trash_items(TRASH_DIR))
            lb.delete(0, tk.END)
            for it in items_ref:
                sz_mb = it.get('size_bytes', 0) / (1024 * 1024)
                tag = '[СЕЙФ]' if it.get('kind') == 'vault' else '[Chrome]'
                lb.insert(tk.END, f" {tag:<8} | {it.get('name', '?'):<20} | {it.get('email', ''):<24} | {sz_mb:5.1f} МБ | {it.get('days_left', 0)} дн.")
            if items_ref:
                lb.selection_set(0)
            self._refresh_protection_layers()

        reload_trash()

        def on_restore():
            sel = lb.curselection()
            if not sel:
                return
            it = items_ref[sel[0]]
            try:
                restore_trash_item(TRASH_DIR, it['id'], vaults_root=VAULTS_DIR)
                reload_trash()
                self.reload_profiles()
                messagebox.showinfo('Восстановлено', f"Профиль «{it.get('name')}» успешно восстановлен.", parent=dlg)
            except Exception as e:
                messagebox.showerror('Ошибка восстановления', str(e), parent=dlg)

        def on_perm_delete():
            sel = lb.curselection()
            if not sel:
                return
            it = items_ref[sel[0]]
            if not messagebox.askyesno('Удалить навсегда', f"Удалить «{it.get('name')}» из Корзины БЕЗВОЗВРАТНО?", parent=dlg):
                return
            delete_trash_item_permanently(TRASH_DIR, it['id'])
            reload_trash()

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        tk.Button(
            bar, text='Восстановить выбранный', command=on_restore,
            bg='#1c7c38', fg='#ffffff', relief='flat', padx=12, pady=6, font=('Segoe UI', 9, 'bold')
        ).pack(side='left')
        tk.Button(
            bar, text='Удалить навсегда', command=on_perm_delete,
            bg='#3d0c12', fg='#ffb4b4', relief='flat', padx=12, pady=6, font=('Segoe UI', 9)
        ).pack(side='left', padx=(8, 0))
        tk.Button(
            bar, text='Закрыть', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=14, pady=6, font=('Segoe UI', 9)
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def open_external_link_dialog(self, prefill_url='', target_row=None):
        """Маршрутизатор внешних ссылок: URL хранится только в RAM, не пишется на диск."""
        init_url = (prefill_url or '').strip()
        if not init_url:
            try:
                clip = (self.root.clipboard_get() or '').strip()
                if clip.startswith(('http://', 'https://')):
                    init_url = clip
            except Exception:
                pass

        dlg = tk.Toplevel(self.root)
        dlg.title('Открыть внешнюю ссылку в чистом профиле')
        dlg.geometry('580x260')
        dlg.minsize(520, 240)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Внешняя ссылка (хранится только в памяти, на диск не записывается):',
            bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 4))

        url_var = tk.StringVar(value=init_url)
        url_ent = tk.Entry(
            dlg, textvariable=url_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=('Consolas', 9), highlightbackground=THEME['border'], highlightcolor=THEME['accent'], highlightthickness=1
        )
        url_ent.pack(fill='x', padx=16, pady=(0, 12), ipady=5)
        url_ent.focus_set()

        all_profs = self.profiles or self._load_all_profiles()
        prof_labels = [
            f"{'[СЕЙФ]' if p.get('is_vault') else p['dir']} — {p['name']} ({p['email']})" for p in all_profs
        ]
        sel_idx = 0
        chosen = target_row or self._selected_profile()
        if chosen:
            for i, p in enumerate(all_profs):
                if p['dir'] == chosen['dir']:
                    sel_idx = i
                    break

        tk.Label(dlg, text='Выберите профиль или Сейф:', bg=THEME['bg'], fg=THEME['muted'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16, pady=(0, 4))
        prof_var = tk.StringVar(value=prof_labels[sel_idx] if prof_labels else '')
        cb = ttk.Combobox(dlg, textvariable=prof_var, values=prof_labels, state='readonly', style='Dark.TCombobox', font=('Segoe UI', 9))
        cb.pack(fill='x', padx=16, pady=(0, 14))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_go():
            u = url_var.get().strip()
            if not u.startswith(('http://', 'https://')):
                messagebox.showwarning('Некорректная ссылка', 'Введите ссылку, начинающуюся с http:// или https://', parent=dlg)
                return
            idx = cb.current()
            if idx < 0 or idx >= len(all_profs):
                return
            row = all_profs[idx]
            dlg.destroy()
            self._prepare_fresh_ip_then(lambda st, cur_ip: self._do_launch_selected(row, st, cur_ip, start_url=u))

        tk.Button(
            bar, text='Открыть в выбранном профиле', command=on_go,
            bg=THEME['accent'], fg='#ffffff', relief='flat', padx=14, pady=7, font=('Segoe UI', 9, 'bold')
        ).pack(side='left')
        tk.Button(
            bar, text='Отмена', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=14, pady=7, font=('Segoe UI', 9)
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_go())

    def refresh_tz_label(self):
        tz = get_current_tz()
        home_tz = self.cfg.get('home_tz') or ''
        if not home_tz and tz and not any_watcher_alive():
            self.cfg['home_tz'] = tz
            save_app_config(self.cfg)
            home_tz = tz

        meta_all = read_lock_info(LOCK_ALL)
        meta_pid = read_lock_info(LOCK_PID)
        leg_all = lock_alive(LEGACY_LOCK_ALL)
        leg_pid = lock_alive(LEGACY_LOCK_PID)

        extra = []
        if meta_all or leg_all:
            if meta_all and meta_all.get('kill_switch') and meta_all.get('expected_ip'):
                extra.append(f"Kill-Switch: {meta_all['expected_ip']}")
            else:
                extra.append('основной Chrome')
        if meta_pid or leg_pid:
            if meta_pid and meta_pid.get('kill_switch') and meta_pid.get('expected_ip'):
                extra.append(f"Инкогнито KS: {meta_pid['expected_ip']}")
            else:
                extra.append('изолированная сессия')

        home_part = f" | Родной: {home_tz}" if home_tz else ''
        note = (' [' + ', '.join(extra) + ']') if extra else ''
        self.tz_lbl.config(text=f'Пояс ОС: {tz}{home_part}{note}')
        self._sync_chrome_upd_banner()
        self.root.after(2500, self.refresh_tz_label)

    def _poll_kill_event(self):
        ev = consume_kill_event()
        if ev:
            old_ip = ev.get('old_ip', '?')
            new_ip = ev.get('new_ip', '?')
            old_cc = ev.get('old_country') or '?'
            new_cc = ev.get('new_country') or '?'
            msg = (
                f"KILL-SWITCH СРАБОТАЛ: IP изменился ({old_ip} [{old_cc}] -> {new_ip} [{new_cc}]). "
                f"Все процессы Chrome экстренно закрыты, часовой пояс возвращён."
            )
            self._show_alert_banner(msg)
            self.refresh_tz_label()
            self.refresh_ip_async()
            try:
                self.root.deiconify()
                self.root.lift()
            except Exception:
                pass
            messagebox.showwarning(
                'Kill-Switch — Chrome закрыт',
                f"Обнаружена смена IP-адреса:\n"
                f"{old_ip} ({old_cc})  →  {new_ip} ({new_cc})\n\n"
                f"Все процессы Google Chrome принудительно закрыты, чтобы браузер не успел определить новое местоположение.\n"
                f"Часовой пояс ОС возвращён на родной. Сейчас хаб обновит данные под новый IP."
            )
        self.root.after(1500, self._poll_kill_event)

    def _background_ip_watch(self):
        def worker():
            if self._ip_refreshing or self._launching:
                return
            cur_ip, _ = quick_check_ip(timeout=2)
            known_ip = (self.ip_state or {}).get('ip')
            if cur_ip and known_ip and known_ip != '?' and cur_ip != known_ip:
                self.root.after(0, self.refresh_ip_async)
        threading.Thread(target=worker, daemon=True).start()
        self.root.after(10000, self._background_ip_watch)

    def refresh_ip_async(self, on_done=None):
        if self._ip_refreshing:
            return
        self._ip_refreshing = True
        self.ip_dot.itemconfig(self._ip_dot_id, fill=THEME['warn'])
        self.vpn_lbl.config(text='Проверка IP, геолокации Google и нейросетей...', fg=THEME['fg_sec'])
        self.clean_lbl.config(text='Чистота IP и сплит-роутинг: проверяется...', fg=THEME['muted'])
        self.geo_tz_lbl.config(text='Часовой пояс VPN: определяется...', fg=THEME['muted'])
        for key, (title, pill) in self.service_badges.items():
            pill.set_state(text=f'{title} · …', dot_color=THEME['muted'], fg=THEME['muted'], fill='#0c0f15', border=THEME['border'])

        def worker():
            st = check_ip_and_ai_services()
            def finish():
                self._ip_refreshing = False
                self._apply_ip_state(st)
                if on_done:
                    on_done(st)
            self.root.after(0, finish)
        threading.Thread(target=worker, daemon=True).start()

    def _apply_ip_state(self, st):
        self.ip_state = st
        f_ui = self.fonts['ui']
        dot_colors = {'good': THEME['good'], 'warn': THEME['warn'], 'bad': THEME['bad']}
        pill_styles = {
            'good': ('#e2e8f0', '#0c1514', OLED_TOKENS['good_border']),
            'warn': ('#fde68a', '#171207', OLED_TOKENS['warn_border']),
            'bad': ('#fca5a5', '#1c0a0d', OLED_TOKENS['bad_border']),
        }

        head = f"{st['ipinfo_country']} — {st['country_name']} ({st['city']})  ·  {st['ip']}  ·  {st['org']}"
        if st['ok'] and st['clean_level'] == 'good':
            self.ip_dot.itemconfig(self._ip_dot_id, fill=THEME['good'])
            self.vpn_lbl.config(text=head, fg=THEME['fg'])
        elif st['ipinfo_country'] in BLOCKED_AI_COUNTRIES:
            self.ip_dot.itemconfig(self._ip_dot_id, fill=THEME['bad'])
            self.vpn_lbl.config(text='БЛОКИРУЕМАЯ СТРАНА (ВКЛЮЧИТЕ VPN) · ' + head, fg=THEME['bad'])
        elif st['any_service_bad'] or st['clean_level'] == 'bad':
            self.ip_dot.itemconfig(self._ip_dot_id, fill=THEME['bad'])
            self.vpn_lbl.config(text='ОПАСНО · ' + head, fg=THEME['bad'])
        else:
            self.ip_dot.itemconfig(self._ip_dot_id, fill=THEME['warn'])
            self.vpn_lbl.config(text=head, fg='#fde68a')

        one_cur = st.get('g_one_currency', 'unknown')
        one_txt = f"{st['g_one']} ({one_cur})" if one_cur and one_cur != 'unknown' else st['g_one']
        gt_code = st.get('g_terms_code') or _short_terms_code(st.get('g_terms'))
        split_prefix = 'Сплит · ' if st.get('split_routing') else ''
        summary_line = (
            f"{split_prefix}База: {st['ipinfo_country']} ({st.get('ip_short_type', '?')})  ·  "
            f"Terms: {gt_code}  ·  One: {one_txt}  ·  YT: {st.get('yt_gl', '?')}  ·  "
            f"Search: {st.get('g_search_label', '?')}"
        )
        clean_fg = THEME['fg_sec']
        if st.get('g_region_level') == 'bad':
            clean_fg = THEME['bad']
        elif st.get('g_region_level') == 'warn' or st.get('g_search_level') == 'warn':
            clean_fg = THEME['warn']
        self.clean_lbl.config(text=summary_line, fg=clean_fg)

        g_warn = st.get('g_region_warning') or ''
        iana_txt = st.get('iana_tz') or 'не определён'
        if g_warn:
            self.geo_tz_lbl.config(
                text=f"⚠ {g_warn}",
                fg=THEME['bad'] if st.get('g_region_level') == 'bad' else THEME['warn'],
                font=(f_ui, 8, 'bold'),
            )
        else:
            self.geo_tz_lbl.config(
                text=f"Чистота: {st['clean_label']}  ·  Пояс VPN: {iana_txt} → {st.get('win_tz') or '?'}",
                fg=THEME['muted'],
                font=(f_ui, 8),
            )

        for svc in st['services']:
            entry = self.service_badges.get(svc['key'])
            if entry:
                title, pill = entry
                lv = svc['level']
                fg_c, fill_c, bd_c = pill_styles.get(lv, ('#cbd5e1', '#0e1118', THEME['border']))
                short_txt = svc['short']
                if short_txt == 'OK':
                    lbl_txt = title
                elif short_txt.startswith('OK (') and short_txt.endswith(')'):
                    lbl_txt = f"{title} · {short_txt[4:-1]}"
                else:
                    lbl_txt = f"{title} · {short_txt}"
                pill.set_state(
                    text=lbl_txt,
                    dot_color=dot_colors.get(lv, THEME['muted']),
                    fg=fg_c, fill=fill_c, border=bd_c,
                )
        self._update_region_ui()
        self.refresh_list()

    def _build_report_text(self):
        st = self.ip_state
        if not st:
            return 'Проверка ещё не завершена.'
        reg, is_fb = self._resolve_target_region(st)
        chrome_exe = find_chrome()
        chrome_ver = get_chrome_version(chrome_exe, {}) if chrome_exe else 'не найден'
        chrome_upd_note = ' [ожидает перезапуск для обновления]' if has_pending_chrome_update(chrome_exe) else ''
        icons = {'good': '[OK]', 'warn': '[ВНИМАНИЕ]', 'bad': '[БЛОК/РИСК]'}

        gt_code = st.get('g_terms_code') or '?'
        g_terms = st.get('g_terms') or 'unknown'
        g_one = st.get('g_one') or 'unknown'
        g_cur = st.get('g_one_currency') or 'unknown'
        yt_gl = st.get('yt_gl') or 'unknown'
        base_cc = st.get('ipinfo_country') or '?'
        split_note = 'Да (база != Google)' if st.get('split_routing') else 'Нет'

        base_val = f"{base_cc} ({st['city']})"[:20]
        terms_val = f"{gt_code} ({g_terms})"[:20]
        search_val = str(st.get('g_search_label', '?'))[:20]
        gem_val = f"HTTP {st.get('g_gemini_status', 0)}"
        ais_val = f"HTTP {st.get('g_aistudio_status', 0)}"

        lines = [
            f'=== ЧИСТЫЙ ХРОМ v.{APP_VERSION} — СВОДКА ПО IP, GOOGLE И AI ===',
            f"Google Chrome:       v.{chrome_ver}{chrome_upd_note}",
            f"Внешний IPv4:        {st['ip']}",
            f"База (ipinfo):       {base_cc} — {st['country_name']} ({st['city']})",
            f"ASN / Организация:   {st.get('asn', '?')} | {st.get('org_name', st.get('org', '?'))}",
            f"Тип IP и чистота:    {icons.get(st['clean_level'], '')} {st['clean_label']}",
            f"  proxycheck.io:     риск={st['pc_risk']}/100, proxy={st['pc_proxy']}, тип={st['pc_type']}",
            f"  ipquery.io:        риск={st['iq_risk']}/100, флаги={', '.join(st['flags'])}",
            f"Часовой пояс VPN:    {st.get('iana_tz') or '?'} → Windows: {st.get('win_tz') or '?'}",
            f"Целевой регион:      {reg['country']} ({reg['name']}), языки: {reg['accept_lang']}" + (' [fallback]' if is_fb else ''),
            f"Сплит-роутинг:       {split_note} | Kill-Switch: {'ВКЛ' if self.kill_switch_var.get() else 'выкл'}",
            '',
            '=== СВОДНАЯ ТАБЛИЦА ГЕОЛОКАЦИИ (GOOGLE / СПЛИТ-РОУТИНГ) ===',
            f"{'Источник':<22} | {'Код / Значение':<20} | {'Статус и задержка'}",
            f"{'-'*22}-+-{'-'*20}-+-{'-'*42}",
            f"{'ipinfo (базовый IP)':<22} | {base_val:<20} | {st.get('ip_type', '?')}, {st.get('asn', '?')}",
            f"{'Google Terms':<22} | {terms_val:<20} | {icons.get(st.get('g_region_level', 'warn'), '')} {st.get('g_terms_ms', 0)} ms",
            f"{'Google One':<22} | {g_one:<20} | {'Ограничен/ЕЭЗ' if g_one in EEA_RESTRICTED_COUNTRIES else ('БЛОК' if g_one in BLOCKED_AI_COUNTRIES else 'OK')} ({st.get('g_one_ms', 0)} ms)",
            f"{'One Plans Currency':<22} | {g_cur:<20} | Реальная валюта тарифов ({st.get('g_plans_ms', 0)} ms)",
            f"{'YouTube (GL)':<22} | {yt_gl:<20} | {'Совпадает с Terms' if yt_gl == gt_code else 'Отличается (CDN/сплит)'} ({st.get('yt_ms', 0)} ms)",
            f"{'Google Search':<22} | {search_val:<20} | {st.get('g_search_detail', '')}",
            f"{'Gemini (/app)':<22} | {gem_val:<20} | {'Доступен' if st.get('g_gemini_ok') else 'Блок/редирект'} ({st.get('g_gemini_ms', 0)} ms)",
            f"{'AI Studio':<22} | {ais_val:<20} | {'Доступен' if st.get('g_aistudio_ok') else 'Блок/редирект'} ({st.get('g_aistudio_ms', 0)} ms)",
        ]

        warnings = []
        if st.get('g_region_warning'):
            warnings.append(f"• {st['g_region_warning']}")
        if st.get('split_routing'):
            warnings.append(
                f"• Обнаружен сплит-роутинг: базовый IP = {base_cc} ({st.get('ip_short_type', '?')}), "
                f"а Google видит {gt_code} / One: {g_one} ({g_cur}). Это нормально при WARP/роутинге на сервере."
            )
        if st.get('g_search_level') == 'warn':
            warnings.append('• Google Search выдаёт капчу (/sorry/) — возможны доп. проверки при поиске.')
        if warnings:
            lines.extend(['', '=== ПРЕДУПРЕЖДЕНИЯ ==='] + warnings)

        lines.extend([
            '',
            '=== ДОСТУПНОСТЬ И СКОРОСТЬ AI-СЕРВИСОВ (TTFB) ===',
            f"{'Сервис':<12} | {'Статус':<12} | {'Регион':<6} | {'TTFB':<8} | {'Детали'}",
            f"{'-'*12}-+-{'-'*12}-+-{'-'*6}-+-{'-'*8}-+-{'-'*42}",
        ])
        for svc in st['services']:
            st_txt = f"{icons.get(svc['level'], '')}"
            reg_txt = str(svc.get('region') or '?')[:6]
            ms_txt = f"{svc.get('ttfb_ms', 0)} ms"
            lines.append(f"{svc['name']:<12} | {st_txt:<12} | {reg_txt:<6} | {ms_txt:<8} | {svc['detail']}")

        lines.extend([
            '',
            '=== ПОДСКАЗКА ===',
            '- Реальные ограничения Google/Gemini зависят от блока Country version в Google Terms, а не только от базового IP.',
            '- Страны ЕЭЗ/ЕС, UK, CH и NG могут ограничивать отдельные функции Gemini (например, Задачи/действия).',
            '- Все проверки выполняются параллельно с заголовками Cache-Control: no-cache и таймаутом 5 сек.',
        ])
        return '\n'.join(lines)

    def show_ip_details(self):
        win = tk.Toplevel(self.root)
        win.title('Подробная проверка IP, Google и AI-сервисов')
        win.geometry('860x660')
        win.minsize(740, 520)
        win.configure(bg=THEME['bg'])
        win.transient(self.root)
        apply_oled_titlebar(win)

        wrap = tk.Frame(win, bg=THEME['card'], highlightbackground=THEME['border'], highlightthickness=1)
        wrap.pack(fill='both', expand=True, padx=14, pady=(14, 10))

        sb = ttk.Scrollbar(wrap, orient='vertical', style='OLED.Vertical.TScrollbar')
        sb.pack(side='right', fill='y')

        txt = tk.Text(
            wrap, bg=THEME['card'], fg=THEME['fg'], insertbackground=THEME['fg'],
            relief='flat', font=('Consolas', 9), wrap='word', padx=12, pady=10,
            yscrollcommand=sb.set
        )
        txt.pack(side='left', fill='both', expand=True)
        sb.config(command=txt.yview)
        report = self._build_report_text()
        txt.insert('1.0', report)
        txt.config(state='disabled')

        bar = tk.Frame(win, bg=THEME['bg'])
        bar.pack(fill='x', padx=14, pady=(0, 14))

        def copy_report():
            self.root.clipboard_clear()
            self.root.clipboard_append(report)
            copy_btn.config(text='Скопировано!')
            win.after(1500, lambda: copy_btn.config(text='Копировать отчёт'))

        copy_btn = OledButton(bar, text='Копировать отчёт', command=copy_report, variant='secondary', height=32, padx=12, bg_parent=THEME['bg'])
        copy_btn.pack(side='left')
        OledButton(
            bar, text='Обновить', command=lambda: (win.destroy(), self.refresh_ip_async()),
            variant='primary', height=32, padx=12, bg_parent=THEME['bg']
        ).pack(side='left', padx=(8, 0))
        OledButton(
            bar, text='Аудит утечек и Щит', command=lambda: (win.destroy(), self.show_leak_audit_dialog()),
            variant='accent_soft', height=32, padx=12, bg_parent=THEME['bg']
        ).pack(side='left', padx=(8, 0))
        OledButton(bar, text='Закрыть', command=win.destroy, variant='ghost', height=32, padx=12, bg_parent=THEME['bg']).pack(side='right')
        win.bind('<Escape>', lambda _e: win.destroy())

    def show_leak_audit_dialog(self):
        row = self._selected_profile()
        is_vault = bool(row and row.get('is_vault'))
        ud_dir = row['user_data_dir'] if is_vault else USER_DATA_DIR
        p_dir = 'Default' if (is_vault or not row) else row['dir']
        reg, _ = self._resolve_target_region()

        dlg = tk.Toplevel(self.root)
        dlg.title('Аудит утечек и безопасный User-Щит (без UAC)')
        dlg.geometry('760x580')
        dlg.minsize(640, 480)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Диагностика утечек (read-only) и безопасный User-Щит без прав администратора',
            bg=THEME['bg'], fg=THEME['accent'], font=(self.fonts['ui'], 10, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 4))
        tk.Label(
            dlg,
            text='Щит не трогает системные службы Windows, Bluetooth, mDNS, NetBIOS и IPv6 — закрывает только\n'
                 'HKCU-геолокацию для Chrome и очищает фоновый предзапуск Chrome до VPN (с бэкапом для отката).',
            bg=THEME['bg'], fg=THEME['muted'], font=(self.fonts['ui'], 8), anchor='w', justify='left'
        ).pack(fill='x', padx=16, pady=(0, 10))

        wrap = tk.Frame(dlg, bg=THEME['card'], highlightbackground=THEME['border'], highlightthickness=1)
        wrap.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        sb = ttk.Scrollbar(wrap, orient='vertical', style='OLED.Vertical.TScrollbar')
        sb.pack(side='right', fill='y')
        txt = tk.Text(
            wrap, bg=THEME['card'], fg=THEME['fg'], relief='flat',
            font=(self.fonts['mono'], 9), wrap='word', padx=12, pady=10, yscrollcommand=sb.set
        )
        txt.pack(side='left', fill='both', expand=True)
        sb.config(command=txt.yview)

        def render_text(content):
            txt.config(state='normal')
            txt.delete('1.0', 'end')
            txt.insert('1.0', content)
            txt.config(state='disabled')

        def run_check():
            render_text('Выполняется параллельный аудит IPv6, DNS egress, ОС Windows и настроек профиля...')

            def worker():
                res = run_leak_audit(
                    user_data_dir=ud_dir,
                    profile_dir=p_dir,
                    target_country=reg['country'],
                    block_speech_api=bool(self.speech_block_var.get()),
                )

                def finish():
                    if not dlg.winfo_exists():
                        return
                    os_i = res['os']
                    pr_i = res['profile']
                    v6 = res['ipv6']
                    egress = res['dns_egress']
                    lines = [
                        f"=== АУДИТ ПРОФИЛЯ: {row['dir'] if row else 'Default'} (целевой регион: {reg['country']}) ===",
                        f"WebRTC 3x блок:          {'[OK] 3/3 ключа' if pr_i['webrtc_full_lock'] else '[ВНИМАНИЕ] ' + pr_i['webrtc_policy']}",
                        f"Геолокация / Датчики:    {'[OK] Запрещено' if (pr_i['geo_blocked'] and pr_i['sensors_blocked']) else '[ВНИМАНИЕ] Не всё закрыто'} (исключений Allow: {pr_i['geo_allow_count']})",
                        f"Шрифты / Bluetooth:      {'[OK] Запрещено' if (pr_i['fonts_blocked'] and pr_i['bt_blocked']) else '[ВНИМАНИЕ] Частично'}",
                        f"Chrome Secure DNS (DoH): {'[OK] Включён (HTTPS/443)' if pr_i['doh_secure'] else '[ВНИМАНИЕ] Выключен'}",
                        f"Фоновый режим Chrome:    {'[OK] Отключён' if pr_i['bg_mode_off'] else '[ВНИМАНИЕ] Активен'}",
                        f"Русские TTS-голоса:      {'[OK] Скрыты (--disable-speech-api)' if res['block_speech_api'] else '[ВНИМАНИЕ] Открыты'}",
                        f"app_locale / spellcheck: {pr_i['app_locale']}  |  {', '.join(pr_i['spellcheck']) or '—'}",
                        '',
                        '=== СЕТЬ (IPv6 и DNS EGRESS) ===',
                        f"Внешний IPv6:            {'[РИСК] ' + v6['ip'] + ' (' + v6['country'] + ', ' + v6['org'] + ')' if v6['exposed'] else '[OK] Не светится'}",
                        f"Системные DNS (Win):     {', '.join(res['dns_servers']) or 'не определены'}",
                        f"DNS egress (Google TXT): {', '.join(e['egress_ip'] + ' via ' + e['server'] for e in egress) or 'нет ответа / перекрыто DoH'}",
                        '',
                        '=== ПАССИВНАЯ ДИАГНОСТИКА WINDOWS (READ-ONLY) ===',
                        f"HKCU Location (Chrome):  {'[OK] Deny (закрыто)' if os_i['user_loc_blocked'] else '[РИСК] ' + os_i['hkcu_nonpkg_location'] + ' (можно закрыть без UAC)'}",
                        f"Предзапуск до VPN (Run): {'[OK] Чисто' if os_i['pre_vpn_clean'] else '[РИСК] ' + ', '.join(x['name'] for x in os_i['pre_vpn_apps'])}",
                        f"Служба lfsvc (Geo ОС):   {os_i['lfsvc_status']}  (перекрывается HKCU Deny + флагами Chrome)",
                        f"SMHNR / LLMNR / mDNS:    SMHNR={'выкл' if os_i['smhnr_disabled'] else 'вкл'} · LLMNR={'выкл' if os_i['llmnr_disabled'] else 'вкл'} · mDNS={'выкл' if os_i['mdns_disabled'] else 'вкл'}",
                    ]
                    if res['risks']:
                        lines.extend(['', '=== НАЙДЕННЫЕ ЗАМЕЧАНИЯ ==='])
                        for lv, msg in res['risks']:
                            tag = '[!]' if lv == 'warn' else '[i]'
                            lines.append(f"  {tag} {msg}")
                    else:
                        lines.extend(['', '✓ Критичных утечек не обнаружено!'])
                    render_text('\n'.join(lines))

                self.root.after(0, finish)

            threading.Thread(target=worker, daemon=True).start()

        def on_apply_shield():
            r = apply_user_shield(SHIELD_BACKUP_PATH)
            rem = ', '.join(r['removed_pre_vpn']) if r['removed_pre_vpn'] else 'не найдены'
            messagebox.showinfo(
                'User-Щит применён',
                f"Безопасный щит (без UAC) применён:\n"
                f"• HKCU геолокация Chrome (NonPackaged): {'Deny ✓' if r['location_ok'] else 'ошибка'}\n"
                f"• Удалён предзапуск до VPN: {rem}\n\n"
                f"Резервная копия сохранена — в любой момент можно нажать «↩ Откатить щит».",
                parent=dlg,
            )
            run_check()

        def on_restore_shield():
            r = restore_user_shield(SHIELD_BACKUP_PATH)
            if not r.get('restored'):
                messagebox.showinfo('Откат щита', r.get('reason', 'Нечего откатывать.'), parent=dlg)
                return
            messagebox.showinfo('Щит откатан', 'Исходные значения HKCU и автозапуска восстановлены из резервной копии.', parent=dlg)
            run_check()

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        OledButton(bar, text='Применить user-щит (без UAC)', command=on_apply_shield, variant='emerald', height=32, padx=12, bg_parent=THEME['bg']).pack(side='left')
        OledButton(bar, text='↩ Откатить щит', command=on_restore_shield, variant='ghost', height=32, padx=10, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))
        OledButton(bar, text='↻ Повторить', command=run_check, variant='secondary', height=32, padx=10, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))
        OledButton(bar, text='Закрыть', command=dlg.destroy, variant='ghost', height=32, padx=12, bg_parent=THEME['bg']).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        run_check()

    def export_settings_dialog(self):
        dest = filedialog.asksaveasfilename(
            parent=self.root,
            title='Экспорт настроек и меток профилей',
            defaultextension='.json',
            initialfile=f'clean_chrome_settings_v{APP_VERSION}.json',
            filetypes=[('JSON файлы', '*.json'), ('Все файлы', '*.*')],
        )
        if not dest:
            return
        try:
            export_settings_json(self.cfg, dest, app_version=APP_VERSION)
            messagebox.showinfo('Экспорт завершён', f'Настройки, цвета, заметки и привязки стран сохранены:\n{dest}')
        except Exception as e:
            messagebox.showerror('Ошибка экспорта', str(e))

    def import_settings_dialog(self):
        src = filedialog.askopenfilename(
            parent=self.root,
            title='Импорт настроек и меток профилей',
            filetypes=[('JSON файлы', '*.json'), ('Все файлы', '*.*')],
        )
        if not src:
            return
        try:
            merged = import_settings_json(src, self.cfg, merge=True)
            self.cfg = merged
            save_app_config(self.cfg)
            self.kill_switch_var.set(bool(self.cfg.get('kill_switch', True)))
            self.vpn_guard_var.set(bool(self.cfg.get('vpn_guard', True)))
            self.geo_sync_var.set(bool(self.cfg.get('sync_win_geoid', True)))
            self.glic_var.set(bool(self.cfg.get('glic_enabled', True)))
            self.doh_var.set(bool(self.cfg.get('chrome_doh', True)))
            self.speech_block_var.set(bool(self.cfg.get('block_speech_api', True)))
            self.reload_profiles()
            self._refresh_protection_layers()
            messagebox.showinfo('Импорт завершён', 'Настройки, цветовые метки, заметки и привязки стран успешно импортированы.')
        except Exception as e:
            messagebox.showerror('Ошибка импорта', str(e))

    def backup_selected_profile_dialog(self, row=None):
        target = row or self._selected_profile()
        if not target:
            messagebox.showinfo('Нет профиля', 'Выберите профиль или Сейф в списке.')
            return
        safe_name = re.sub(r'[^A-Za-z0-9_-]+', '_', target.get('vault_id') or target['dir']).strip('_') or 'profile'
        dest = filedialog.asksaveasfilename(
            parent=self.root,
            title=f"Бэкап профиля {target['dir']}",
            defaultextension='.zip',
            initialfile=f'backup_{safe_name}_{time.strftime("%Y%m%d")}.zip',
            filetypes=[('ZIP архивы', '*.zip')],
        )
        if not dest:
            return
        meta = self._get_profile_meta(target['dir'])
        try:
            res = backup_profile_to_zip(target, meta, dest, chrome_user_data_dir=USER_DATA_DIR, app_version=APP_VERSION)
            messagebox.showinfo(
                'Бэкап создан',
                f"Профиль «{target['name']}» сохранён в архив:\n{dest}\n\n"
                f"Файлов: {res['files_added']} (пропущено кэшей/lock: {res['files_skipped']})\n"
                f"Размер: {res['size_mb']:.2f} МБ",
            )
        except Exception as e:
            messagebox.showerror('Ошибка бэкапа', str(e))

    def restore_profile_zip_dialog(self):
        src = filedialog.askopenfilename(
            parent=self.root,
            title='Восстановить ZIP-бэкап как изолированный Сейф',
            filetypes=[('ZIP архивы', '*.zip')],
        )
        if not src:
            return
        try:
            restored = restore_profile_from_zip(src, VAULTS_DIR)
            rm = restored.get('restored_meta') or {}
            if rm:
                self._set_profile_meta(
                    restored['dir'],
                    color=rm.get('color', 'none'),
                    note=rm.get('note', ''),
                    home_country=rm.get('home_country', ''),
                )
            self.reload_profiles(select_dir=restored['dir'])
            messagebox.showinfo(
                'Сейф восстановлен',
                f"Бэкап восстановлен как новый изолированный Сейф «{restored['name']}».\n"
                f"Извлечено файлов: {restored['files_extracted']}.",
            )
        except Exception as e:
            messagebox.showerror('Ошибка восстановления', str(e))

    def show_guide(self):
        win = tk.Toplevel(self.root)
        win.title(f'Руководство — Чистый хром v.{APP_VERSION}')
        win.geometry('740x600')
        win.minsize(640, 480)
        win.configure(bg=THEME['bg'])
        win.transient(self.root)
        apply_oled_titlebar(win)

        wrap = tk.Frame(win, bg=THEME['card'], highlightbackground=THEME['border'], highlightthickness=1)
        wrap.pack(fill='both', expand=True, padx=14, pady=(14, 10))

        sb = ttk.Scrollbar(wrap, orient='vertical', style='OLED.Vertical.TScrollbar')
        sb.pack(side='right', fill='y')

        txt = tk.Text(
            wrap, bg=THEME['card'], fg=THEME['fg'], relief='flat', font=('Segoe UI', 10),
            wrap='word', padx=16, pady=12, spacing1=2, spacing3=4, yscrollcommand=sb.set
        )
        txt.pack(side='left', fill='both', expand=True)
        sb.config(command=txt.yview)

        txt.tag_configure('h1', foreground=THEME['accent'], font=('Segoe UI', 11, 'bold'), spacing1=10, spacing3=4)
        txt.tag_configure('b', foreground='#ffffff', font=('Segoe UI', 10, 'bold'))
        txt.tag_configure('warn', foreground=THEME['warn'], font=('Segoe UI', 10, 'bold'))
        txt.tag_configure('ok', foreground=THEME['good'], font=('Segoe UI', 10, 'bold'))
        txt.tag_configure('bad', foreground=THEME['bad'], font=('Segoe UI', 10, 'bold'))

        sections = [
            ('1. Как пользоваться (3 шага)', [
                ('• Включите VPN. Хаб сам определит страну, чистоту IP и часовой пояс (обновляется автоматически или кнопкой ', None),
                ('«Обновить IP»', 'b'),
                (').\n', None),
                ('• Убедитесь, что нужные нейронки без статуса ', None),
                ('БЛОК', 'bad'),
                (', выберите профиль в списке.\n', None),
                ('• Нажмите ', None),
                ('«Открыть профиль»', 'b'),
                (' (или двойной клик по профилю). При запуске часовой пояс ОС переключится на регион VPN, а после закрытия Chrome — вернётся обратно.\n', None),
            ]),
            ('2. Регион: «Авто (по VPN)» и ручной выбор', [
                ('• ', None), ('Авто (по VPN)', 'b'),
                (' — оптимальный режим: язык, настройки Chrome и часовой пояс Windows подстраиваются под текущий VPN. Если VPN выключен (РФ и др. блокируемые страны), Chrome под них не патчится.\n', None),
                ('• Ручной выбор (JP, US, NL и др.) — нужен, только если хотите жёстко зафиксировать конкретную страну.\n', None),
            ]),
            ('3. Kill-Switch (экстренное закрытие при смене IP)', [
                ('• Пока открыт Chrome, фоновый watcher проверяет внешний IP каждые ', None), ('2 секунды', 'b'), ('.\n', None),
                ('• Если VPN оборвался или сменился сервер — ', None),
                ('все процессы Chrome мгновенно закрываются', 'warn'),
                (', чтобы браузер не успел определить реальный регион, а часовой пояс сразу возвращается на родной.\n', None),
            ]),
            ('4. Кнопки запуска и встроенный Gemini в Chrome', [
                ('• ', None), ('Открыть профиль', 'b'),
                (' — запускает выбранный профиль с регионом VPN, защитой WebRTC/X-Geo и автопоясом.\n', None),
                ('• ', None), ('Чистая сессия (Инкогнито)', 'b'),
                (' — отдельный изолированный профиль для проверок и регистраций; куки и хранилище стираются сразу после закрытия.\n', None),
                ('• ', None), ('Разблокировать встроенный Gemini в Chrome', 'b'),
                (' — включает встроенную кнопку Gemini в верхней панели Chrome (Glic) и снимает геоблок Google на неё. Если пользуетесь нейронками только через сайты — можно отключить.\n', None),
            ]),
            ('5. Учёт аккаунтов: добавление, цвета и заметки', [
                ('• ', None), ('+ Добавить аккаунт', 'b'),
                (' — создаёт новый чистый профиль Chrome с настройками текущего VPN и сразу открывает вход в Google. После входа email автоматически появится в списке.\n', None),
                ('• ', None), ('Метка / Цвет', 'b'),
                (' (или ', None), ('правый клик по строке', 'b'),
                (') — позволяет раскрасить профиль одним из 7 цветов и добавить текстовую заметку (например, статус подписки или назначение).\n', None),
                ('• Полоса ', None), ('Цвет:', 'b'),
                (' над списком фильтрует аккаунты по цвету, а строка ', None), ('Поиск:', 'b'),
                (' ищет также по заметкам и названиям цветов.\n', None),
            ]),
            ('6. Сброс следов (если сайт запомнил старую страну)', [
                ('• ', None), ('Мягкий (без разлогина)', 'ok'),
                (' — удаляет кэши, Service Worker и сетевые следы, обновляет регион. Входы в аккаунты, куки, пароли и закладки ', None),
                ('сохраняются', 'b'), ('. Всегда начинайте с него.\n', None),
                ('• ', None), ('Полный (с разлогином)', 'bad'),
                (' — дополнительно удаляет Cookies, токены и Local/Session Storage (придётся заново войти на сайты). Закладки, сохранённые пароли, история и расширения ', None),
                ('не удаляются', 'b'), ('.\n', None),
            ]),
            ('7. Часовой пояс (нижняя панель)', [
                ('• При первом запуске (без открытого Chrome) хаб сам запоминает ваш ', None), ('родной часовой пояс', 'b'), ('.\n', None),
                ('• ', None), ('Вернуть родной пояс', 'b'), (' — вручную вернуть ваше время, если нужно.\n', None),
                ('• ', None), ('Запомнить родной', 'b'),
                (' — обновить сохранённый родной пояс (нажимайте только когда Chrome закрыт и в Windows стоит ваше реальное время).\n', None),
            ]),
            ('8. Индикаторы в шапке', [
                ('• ', None), ('Зелёный (OK)', 'ok'), (' — IP чистый, гео совпадает, сервис доступен.\n', None),
                ('• ', None), ('Жёлтый (ВНИМАНИЕ / CF-чек)', 'warn'),
                (' — IP определяется как VPN/датацентр или Google Terms/One расходятся; чаты обычно работают, но возможна капча или отказ оплаты.\n', None),
                ('• ', None), ('Красный (ОПАСНО / БЛОК)', 'bad'),
                (' — страна или IP в блоке; переключите сервер VPN и нажмите «Обновить IP».\n', None),
            ]),
            ('9. Слои защиты v.1.1: VPN Guard, AI Guard, Сейфы и Трей', [
                ('• ', None), ('VPN Guard (0 мс)', 'ok'),
                (' — локальный сокетный шлюз (127.0.0.1 + IP_UNICAST_IF), привязывающий трафик Chrome к активному TUN-адаптеру VPN. При падении туннеля соединение обрывается мгновенно (0 мс). Если ваш VPN работает без TUN (прокси/роутер) — шлюз сам уходит в режим ожидания.\n', None),
                ('• ', None), ('AI Guard', 'b'),
                (' — легковесный Win32-сторож настольных AI-программ (ChatGPT, Claude, Cursor, Antigravity и др.): блокирует их запуск без VPN, но никогда не трогает уже открытые окна и системные/VPN-процессы.\n', None),
                ('• ', None), ('Регион ОС (GeoID)', 'b'),
                (' — мягко синхронизирует код страны Windows под VPN без смены русского языка системы и автоматически восстанавливает всё после аварийного выключения ПК.\n', None),
                ('• ', None), ('Изолированные Сейфы и Корзина (30 дней)', 'b'),
                (' — в «+ Добавить аккаунт» можно создать полностью отдельный Сейф (--user-data-dir), а удаление профиля переносит его в обратимую Корзину на 30 дней (ПКМ по профилю или кнопка «Корзина»).\n', None),
                ('• ', None), ('Системный трей и Внешние ссылки', 'b'),
                (' — кнопка «В трей» прячет Хаб в область уведомлений (если включён AI Guard или VPN Guard, крестик окна также свернёт Хаб в трей). Кнопка «Ссылка» или аргумент --open-url <url> открывает нужный URL в выбранном профиле.\n', None),
            ]),
            ('10. Автообновление Chrome и поддержка', [
                ('• Если Chrome скачал обновление в фоне, хаб покажет жёлтую подсказку: лучше ', None),
                ('закрыть Chrome и открыть профиль заново через Хаб', 'b'),
                (', чтобы обновились все флаги и патчи. Даже если вы нажали «Перезапустить» внутри Chrome, watcher удержит часовой пояс и Kill-Switch до 10 сек.\n', None),
                ('• По любым вопросам и предложениям пишите в наш Telegram-чат (тема Clean-chrome): ', None),
                (TELEGRAM_CHAT_URL, 'b'), ('\n', None),
            ]),
        ]

        for heading, parts in sections:
            txt.insert('end', heading + '\n', 'h1')
            for text_part, tag in parts:
                if tag:
                    txt.insert('end', text_part, tag)
                else:
                    txt.insert('end', text_part)

        txt.config(state='disabled')

        bar = tk.Frame(win, bg=THEME['bg'])
        bar.pack(fill='x', padx=14, pady=(0, 14))
        tk.Button(
            bar, text='Открыть чат в Telegram', command=self.open_telegram_chat,
            bg='#082330', fg='#38bdf8', relief='flat', padx=14, pady=6, font=('Segoe UI', 9, 'bold')
        ).pack(side='left')
        tk.Button(
            bar, text='Закрыть', command=win.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=16, pady=6, font=('Segoe UI', 9, 'bold')
        ).pack(side='right')
        win.bind('<Escape>', lambda _e: win.destroy())

    def open_telegram_chat(self):
        try:
            webbrowser.open(TELEGRAM_CHAT_URL)
        except Exception as e:
            messagebox.showerror('Ошибка', f'Не удалось открыть ссылку:\n{TELEGRAM_CHAT_URL}\n{e}')

    def check_updates_async(self, silent=False):
        if self._checking_update:
            if not silent:
                self._update_interactive_pending = True
            return
        if not silent and self.update_info and self.update_info.get('update_available'):
            self._show_update_dialog(self.update_info)
            return
        self._checking_update = True
        self._update_interactive_pending = not silent
        if hasattr(self, 'update_btn'):
            self.update_btn.config(text='Проверка...', state='disabled')

        def worker():
            info = check_github_update(APP_VERSION)
            self.root.after(0, lambda: self._on_update_checked(info))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_checked(self, info):
        self._checking_update = False
        interactive = self._update_interactive_pending
        self._update_interactive_pending = False
        if not info.get('ok'):
            if hasattr(self, 'update_btn'):
                self.update_btn.config(
                    text='Обновления', state='normal', variant='subtle'
                )
            if interactive:
                messagebox.showerror(
                    'Проверка обновлений',
                    f"Не удалось проверить обновления на GitHub:\n{info.get('error', 'ошибка сети')}"
                )
            return

        self.update_info = info
        if info.get('update_available'):
            latest = info.get('latest_version', '?')
            if hasattr(self, 'update_btn'):
                self.update_btn.config(
                    text=f'Обновить до v.{latest}', state='normal', variant='emerald'
                )
            self._show_app_upd_banner(latest)
            if interactive:
                self._show_update_dialog(info)
        else:
            self._hide_app_upd_banner()
            if hasattr(self, 'update_btn'):
                self.update_btn.config(
                    text='Обновления', state='normal', variant='subtle'
                )
            if interactive:
                messagebox.showinfo(
                    'Обновления',
                    f"У вас установлена актуальная версия: v.{APP_VERSION}\n"
                    f"Последний релиз на GitHub: v.{info.get('latest_version', APP_VERSION)}"
                )

    def _show_update_dialog(self, info):
        dlg = tk.Toplevel(self.root)
        dlg.title(f"Доступно обновление v.{info.get('latest_version', '?')}")
        dlg.geometry('600x440')
        dlg.minsize(520, 380)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg,
            text=f"Новая версия: v.{info.get('latest_version', '?')}  (у вас v.{APP_VERSION})",
            bg=THEME['bg'], fg=THEME['good'], font=('Segoe UI', 11, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 6))

        tk.Label(
            dlg,
            text='Настройки, родной часовой пояс и цветовые метки профилей полностью сохранятся.',
            bg=THEME['bg'], fg=THEME['muted'], font=('Segoe UI', 9), anchor='w'
        ).pack(fill='x', padx=16, pady=(0, 8))

        txt = tk.Text(
            dlg, bg=THEME['card'], fg=THEME['fg'], relief='flat', font=('Segoe UI', 9),
            wrap='word', padx=12, pady=10, highlightbackground=THEME['border'], highlightthickness=1
        )
        txt.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        notes = info.get('notes') or f"Релиз {info.get('tag', '')} готов к установке."
        txt.insert('1.0', notes)
        txt.config(state='disabled')

        status_lbl = tk.Label(dlg, text='', bg=THEME['bg'], fg=THEME['warn'], font=('Segoe UI', 9), anchor='w')
        status_lbl.pack(fill='x', padx=16, pady=(0, 6))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def start_update():
            upd_btn.config(state='disabled')
            close_btn.config(state='disabled')
            status_lbl.config(text='Скачивание и проверка обновления...', fg=THEME['warn'])

            def worker():
                try:
                    download_and_apply_update(info, target_dir=APP_DIR)
                    err_msg = ''
                except Exception as e:
                    err_msg = str(e)
                self.root.after(0, lambda: on_done(err_msg))

            def on_done(err_msg):
                if err_msg:
                    upd_btn.config(state='normal')
                    close_btn.config(state='normal')
                    status_lbl.config(text=f'Ошибка: {err_msg}', fg=THEME['bad'])
                    messagebox.showerror('Ошибка обновления', err_msg, parent=dlg)
                    return
                status_lbl.config(text='Обновление установлено! Перезапуск хаба...', fg=THEME['good'])
                pyw = sys.executable.replace('python.exe', 'pythonw.exe')
                if not os.path.exists(pyw):
                    pyw = sys.executable
                subprocess.Popen([pyw, os.path.join(APP_DIR, 'hub.py')], cwd=APP_DIR)
                self.root.after(300, self.exit_app)

            threading.Thread(target=worker, daemon=True).start()

        upd_btn = tk.Button(
            bar, text='Скачать и установить', command=start_update,
            bg='#1c7c38', fg='#ffffff', relief='flat', padx=14, pady=7, font=('Segoe UI', 9, 'bold')
        )
        upd_btn.pack(side='left')
        close_btn = tk.Button(
            bar, text='Позже', command=dlg.destroy,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=14, pady=7, font=('Segoe UI', 9)
        )
        close_btn.pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def _confirm_ip_if_bad(self, st=None):
        state = st if st is not None else self.ip_state
        if state and not state['ok']:
            svc_lines = '\n'.join(
                f"• {s['name']}: {s['short']} ({s.get('ttfb_ms', 0)} ms)" for s in state['services']
            )
            cur = state.get('g_one_currency', 'unknown')
            one_txt = f"{state['g_one']} ({cur})" if cur and cur != 'unknown' else state['g_one']
            warn_line = f"\n⚠ {state['g_region_warning']}\n" if state.get('g_region_warning') else ''
            return messagebox.askyesno(
                'Проверка IP и нейронок',
                f"Сейчас есть замечания по IP или доступности нейронок:\n\n"
                f"IP: {state['ip']} ({state['ipinfo_country']} — {state['country_name']}, {state['city']})\n"
                f"Чистота IP: {state['clean_label']}\n"
                f"Google Terms: {state['g_terms']} | One: {one_txt} | YT: {state.get('yt_gl', '?')} | Search: {state.get('g_search_label', '?')}\n"
                f"{warn_line}\n"
                f"{svc_lines}\n\n"
                f"Всё равно запустить браузер?"
            )
        return True

    def _selected_profile(self):
        sel = self.listbox.curselection()
        if not sel:
            return None
        return self.filtered[sel[0]]

    def restore_home_tz(self):
        home_tz = self._get_home_tz()
        home_geo = self._get_home_geoid()
        if not home_tz and not home_geo:
            messagebox.showinfo('Часовой пояс и регион', 'Родной часовой пояс и регион ещё не заданы.')
            return
        if home_tz:
            set_tz(home_tz)
        if home_geo:
            set_user_geoid(home_geo)
        clear_recovery_state(RECOVERY_PATH)
        self.refresh_tz_label()
        self._refresh_protection_layers()

    def remember_home_tz(self):
        if any_watcher_alive():
            messagebox.showwarning(
                'Активен Chrome Хаба',
                'Сейчас открыт браузер с временным часовым поясом VPN.\n'
                'Закройте Chrome или сначала верните свой реальный пояс в Windows, затем нажмите «Запомнить родной».'
            )
            return
        cur = get_current_tz()
        cur_geo = get_user_geoid()
        if cur or cur_geo:
            if cur:
                self.cfg['home_tz'] = cur
            if cur_geo:
                self.cfg['home_geoid'] = cur_geo
            save_app_config(self.cfg)
            self.refresh_tz_label()
            self._refresh_protection_layers()
            geo_cc = geoid_to_country(cur_geo) if cur_geo else '?'
            messagebox.showinfo(
                'Родные настройки сохранены',
                f'Родной часовой пояс: {cur or "?"}\nРодной регион Windows (GeoID): {cur_geo or "?"} ({geo_cc})'
            )

    def _set_launch_buttons_state(self, enabled):
        st = 'normal' if enabled else 'disabled'
        self.launch_btn.config(state=st)
        self.iso_btn.config(state=st)

    def _prepare_fresh_ip_then(self, callback):
        if self._launching:
            return
        self._launching = True
        self._set_launch_buttons_state(False)

        def worker():
            cur_ip, _ = quick_check_ip(timeout=2)
            need_full = (
                self.ip_state is None
                or not self.ip_state.get('ip')
                or self.ip_state.get('ip') == '?'
                or (cur_ip and cur_ip != self.ip_state.get('ip'))
            )
            fresh_st = check_ip_and_ai_services() if need_full else self.ip_state
            effective_ip = cur_ip or (fresh_st.get('ip') if fresh_st else '')

            def finish():
                self._launching = False
                self._set_launch_buttons_state(True)
                if need_full and fresh_st:
                    self._apply_ip_state(fresh_st)
                callback(fresh_st, effective_ip)

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _spawn_watcher(
        self, mode, orig_tz, reg, chrome_exe, clean_dir, chrome_args, expected_ip,
        orig_geoid=None, target_geoid=None, watch_dir_token=''
    ):
        write_watcher()
        my_lock = LOCK_ALL if mode == 'all' else LOCK_PID
        peer_locks = [LOCK_PID, LEGACY_LOCK_PID] if mode == 'all' else [LOCK_ALL, LEGACY_LOCK_ALL]
        job_path = os.path.join(TEMP_DIR, f'clean_chrome_job_{mode}_{int(time.time() * 1000)}.json')
        job = {
            'mode': mode,
            'orig_tz': orig_tz,
            'target_tz': reg['win_tz'],
            'orig_geoid': orig_geoid,
            'target_geoid': target_geoid,
            'recovery_path': RECOVERY_PATH,
            'chrome_exe': chrome_exe,
            'clean_dir': clean_dir,
            'watch_dir_token': watch_dir_token or 'AI_Isolated_Session',
            'chrome_args': chrome_args,
            'kill_switch': bool(self.kill_switch_var.get()),
            'expected_ip': expected_ip if _valid_ip_str(expected_ip) else '',
            'expected_country': (self.ip_state or {}).get('ipinfo_country', reg['country']),
            'poll_interval': 2.0,
            'kill_event_path': KILL_EVENT_PATH,
            'my_lock': my_lock,
            'peer_locks': peer_locks,
        }
        with open(job_path, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        pyw = sys.executable.replace('python.exe', 'pythonw.exe')
        if not os.path.exists(pyw):
            pyw = sys.executable
        subprocess.Popen([pyw, WATCH_PY, job_path])

    def launch_selected(self):
        row = self._selected_profile()
        if not row:
            return
        self._prepare_fresh_ip_then(lambda st, cur_ip: self._do_launch_selected(row, st, cur_ip))

    def _apply_region_os_state(self, reg):
        orig_tz = self._get_home_tz()
        orig_geo = self._get_home_geoid()
        target_geo = country_to_win_geoid(reg['country']) if self.geo_sync_var.get() else None
        set_tz(reg['win_tz'])
        if target_geo:
            set_user_geoid(target_geo)
        write_recovery_state(RECOVERY_PATH, orig_tz, reg['win_tz'], orig_geo, target_geo)
        return orig_tz, orig_geo, target_geo

    def _confirm_bound_country(self, row, reg):
        meta = self._get_profile_meta(row['dir'])
        bound_cc = (meta.get('home_country') or '').strip().upper()
        cur_cc = (reg.get('country') or '').strip().upper()
        if bound_cc and cur_cc and bound_cc != cur_cc:
            return messagebox.askyesno(
                'Несовпадение страны аккаунта',
                f"Профиль «{row['name']}» ({row['email']}) привязан к стране: {bound_cc} ({get_country_display_name(bound_cc)}).\n"
                f"Сейчас активен регион VPN: {cur_cc} ({get_country_display_name(cur_cc)}).\n\n"
                f"Запуск под другой страной может вызвать проверку или смену региона аккаунта.\n"
                f"Всё равно открыть профиль?"
            )
        return True

    def _do_launch_selected(self, row, st, cur_ip, start_url=None):
        if not self._confirm_ip_if_bad(st):
            return
        chrome_exe = find_chrome()
        if not chrome_exe:
            messagebox.showerror('Ошибка', 'chrome.exe не найден!')
            return

        reg, _ = self._resolve_target_region(st)
        if not self._confirm_bound_country(row, reg):
            return
        is_vault = bool(row.get('is_vault'))
        gw = self._ensure_vpn_gateway()
        use_proxy = bool(gw and gw.is_running)

        args = []
        if is_vault:
            args.extend([
                f"--user-data-dir={row['user_data_dir']}",
                '--profile-directory=Default',
                '--no-first-run',
                '--no-default-browser-check',
            ])
        else:
            args.append(f"--profile-directory={row['dir']}")

        args.extend(build_chrome_hardening_args(
            reg,
            enable_glic=bool(self.glic_var.get()),
            block_quic=use_proxy,
            block_speech_api=bool(self.speech_block_var.get()),
        ))
        if use_proxy:
            args.extend([f'--proxy-server={gw.proxy_url}', '--proxy-bypass-list=<-loopback>'])
        if start_url:
            args.append(start_url)

        if is_vault:
            orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
            harden_user_data(
                chrome_exe, row['user_data_dir'], target_profile='Default',
                region=reg, doh_enabled=bool(self.doh_var.get()),
            )
            self._spawn_watcher(
                'pid', orig_tz, reg, chrome_exe, '', args, cur_ip,
                orig_geoid=orig_geo, target_geoid=target_geo, watch_dir_token=row.get('vault_id') or row['dir']
            )
            self.root.after(1000, self.refresh_tz_label)
            self._refresh_protection_layers()
            return

        active_meta = read_lock_info(LOCK_ALL)
        if active_meta:
            active_ip = active_meta.get('expected_ip') or ''
            if self.kill_switch_var.get() and active_ip and cur_ip and cur_ip != active_ip:
                kill_all_chrome_processes()
                self.restore_home_tz()
                messagebox.showwarning(
                    'IP изменился',
                    f'IP сменился ({active_ip} → {cur_ip}).\n'
                    f'Предыдущий Chrome закрыт для защиты. Нажмите «Открыть профиль» ещё раз для запуска под новым регионом.'
                )
                return
            subprocess.Popen([chrome_exe] + args)
            return

        running = get_running_chrome_pids(exclude_iso=True)
        if running:
            if not messagebox.askyesno(
                'Перезапуск Chrome',
                f"Обычный Chrome сейчас запущен (возможно без флагов региона {reg['country']} — {reg['name']}).\n"
                f"Закрыть его и открыть выбранный профиль в чистом режиме?"
            ):
                return
            kill_pids(running)

        orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
        harden_user_data(chrome_exe, USER_DATA_DIR, region=reg, doh_enabled=bool(self.doh_var.get()))
        self._spawn_watcher(
            'all', orig_tz, reg, chrome_exe, '', args, cur_ip,
            orig_geoid=orig_geo, target_geoid=target_geo
        )
        self.root.after(1000, self.refresh_tz_label)
        self._refresh_protection_layers()

    def launch_isolated(self):
        self._prepare_fresh_ip_then(lambda st, cur_ip: self._do_launch_isolated(st, cur_ip))

    def _do_launch_isolated(self, st, cur_ip):
        if not self._confirm_ip_if_bad(st):
            return
        chrome_exe = find_chrome()
        if not chrome_exe:
            messagebox.showerror('Ошибка', 'chrome.exe не найден!')
            return

        reg, _ = self._resolve_target_region(st)
        gw = self._ensure_vpn_gateway()
        use_proxy = bool(gw and gw.is_running)
        orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
        harden_user_data(chrome_exe, ISO_DIR, target_profile='Default', region=reg, doh_enabled=bool(self.doh_var.get()))
        args = [
            f'--user-data-dir={ISO_DIR}',
            '--incognito',
            '--no-first-run',
            '--no-default-browser-check',
            '--deny-permission-prompts',
        ]
        args.extend(build_chrome_hardening_args(
            reg,
            enable_glic=False,
            block_quic=use_proxy,
            block_speech_api=bool(self.speech_block_var.get()),
        ))
        if use_proxy:
            args.extend([f'--proxy-server={gw.proxy_url}', '--proxy-bypass-list=<-loopback>'])
        args.append('https://one.google.com/about/google-ai-plans/')
        self._spawn_watcher(
            'pid', orig_tz, reg, chrome_exe, ISO_DIR, args, cur_ip,
            orig_geoid=orig_geo, target_geoid=target_geo, watch_dir_token='AI_Isolated_Session'
        )
        self.root.after(1000, self.refresh_tz_label)
        self._refresh_protection_layers()

    def _set_clean_buttons_state(self, enabled):
        st = 'normal' if enabled else 'disabled'
        for b in self._clean_buttons:
            b.config(state=st)

    def _confirm_clean_dialog(self, title, header_text, accent_bg, accent_fg, body_text, check_text, confirm_label):
        confirmed = [False]
        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.geometry('620x480')
        dlg.minsize(560, 420)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        banner = tk.Frame(dlg, bg=accent_bg, padx=14, pady=10)
        banner.pack(fill='x', padx=14, pady=(14, 10))
        tk.Label(
            banner, text=header_text, bg=accent_bg, fg=accent_fg,
            font=('Segoe UI', 10, 'bold'), anchor='w', justify='left', wraplength=560
        ).pack(fill='x')

        txt = tk.Text(
            dlg, bg=THEME['card'], fg=THEME['fg'], relief='flat', font=('Segoe UI', 9),
            wrap='word', padx=12, pady=10, height=13,
            highlightbackground=THEME['border'], highlightthickness=1
        )
        txt.pack(fill='both', expand=True, padx=14, pady=(0, 10))
        txt.insert('1.0', body_text)
        txt.config(state='disabled')

        ack_var = tk.BooleanVar(value=False)

        def toggle_confirm():
            ok_btn.config(state='normal' if ack_var.get() else 'disabled')

        chk = tk.Checkbutton(
            dlg, text=check_text, variable=ack_var, command=toggle_confirm,
            bg=THEME['bg'], fg=THEME['fg'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff',
            font=('Segoe UI', 9, 'bold'), anchor='w', justify='left', wraplength=570
        )
        chk.pack(fill='x', padx=14, pady=(0, 12))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=14, pady=(0, 14))

        def on_confirm():
            if ack_var.get():
                confirmed[0] = True
                dlg.destroy()

        def on_cancel():
            confirmed[0] = False
            dlg.destroy()

        ok_btn = tk.Button(
            bar, text=confirm_label, command=on_confirm, state='disabled',
            bg=accent_bg, fg=accent_fg, disabledforeground='#48484a',
            relief='flat', padx=14, pady=8, font=('Segoe UI', 9, 'bold')
        )
        ok_btn.pack(side='left')

        tk.Button(
            bar, text='Отмена', command=on_cancel,
            bg=THEME['btn'], fg=THEME['fg'], relief='flat', padx=16, pady=8, font=('Segoe UI', 9)
        ).pack(side='right')

        dlg.bind('<Escape>', lambda _e: on_cancel())
        dlg.protocol('WM_DELETE_WINDOW', on_cancel)
        self.root.wait_window(dlg)
        return confirmed[0]

    def _build_clean_warning_text(self, mode, scope_desc, chrome_running, reg, is_fallback=False):
        reg_desc = f"{reg['name']} (country={reg['country_lower']}, языки {reg['accept_lang']})"
        fb_note = ' [VPN не активен — используется безопасный регион по умолчанию]' if is_fallback else ''
        if mode == 'soft':
            lines = [
                f"Область действия: {scope_desc}",
                f"Целевой регион: {reg_desc}{fb_note}",
                "",
                "ЧТО СДЕЛАЕТ ЭТА КНОПКА (Мягкий сброс — БЕЗ разлогина):",
                "• Очистит HTTP-кэш (Cache, Code Cache, GPUCache), в котором могли застрять старые редиректы.",
                "• Удалит Service Worker (фоновые кэши сайтов) и сетевые следы: Network Persistent State, Reporting and NEL, DIPS, Network Action Predictor.",
                f"• Перезапишет настройки Chrome (Local State и Preferences) под регион {reg['country']} — {reg['name']} (запрет геолокации, WebRTC UDP и X-Geo заголовка).",
                "",
                "ЧТО ОСТАНЕТСЯ НЕТРОНУТЫМ:",
                "• Cookies, Trust Tokens, Device Bound Sessions, Local Storage, Session Storage и IndexedDB НЕ удаляются.",
                "• Вы НЕ вылетите из Google, ChatGPT, Claude и других аккаунтов.",
                "• Закладки, сохранённые пароли, история, вкладки и расширения сохранятся.",
            ]
        else:
            lines = [
                f"Область действия: {scope_desc}",
                f"Целевой регион: {reg_desc}{fb_note}",
                "",
                "ЧТО СДЕЛАЕТ ЭТА КНОПКА (Полный сброс — С разлогином):",
                "• Удалит все сессионные куки и токены: Cookies, Trust Tokens, Device Bound Sessions, Extension Cookies.",
                "• Удалит хранилища сайтов: Local Storage, Session Storage, IndexedDB, WebStorage.",
                "• Удалит Service Worker, кэши (Cache, Code Cache, GPUCache) и сетевые следы (Network Persistent State, Reporting and NEL, DIPS).",
                f"• Перезапишет настройки Chrome (Local State и Preferences) под регион {reg['country']} — {reg['name']}.",
                "",
                "ВАЖНОЕ ПОСЛЕДСТВИЕ:",
                "• Профили НЕ удаляются, но на всех сайтах (Google, ChatGPT, Claude и др.) потребуется заново войти в аккаунт.",
                "",
                "ЧТО ОСТАНЕТСЯ НЕТРОНУТЫМ:",
                "• Закладки, сохранённые пароли (Login Data), история, вкладки и расширения.",
            ]
        if chrome_running:
            lines.extend([
                "",
                "ВНИМАНИЕ — CHROME СЕЙЧАС ОТКРЫТ:",
                "• Перед очисткой открытый Chrome будет принудительно закрыт, иначе файлы профилей заблокированы системой.",
            ])
        return '\n'.join(lines)

    def clean_selected(self, mode='full'):
        row = self._selected_profile()
        if not row:
            return
        reg, is_fb = self._resolve_target_region()
        is_vault = bool(row.get('is_vault'))
        vault_tok = row.get('vault_id') or row['dir']
        running = get_running_chrome_pids(match_token=vault_tok) if is_vault else get_running_chrome_pids(exclude_iso=True)
        is_soft = (mode == 'soft')
        scope_desc = f"один {'Сейф' if is_vault else 'профиль'} — {row['dir']} ({row['email']})"
        body = self._build_clean_warning_text(mode, scope_desc, bool(running), reg, is_fallback=is_fb)
        ok = self._confirm_clean_dialog(
            title='Подтверждение мягкого сброса профиля' if is_soft else 'Подтверждение полного сброса профиля',
            header_text=(
                f"МЯГКИЙ СБРОС ПРОФИЛЯ {row['dir']} (БЕЗ РАЗЛОГИНА)"
                if is_soft else
                f"ПОЛНЫЙ СБРОС ПРОФИЛЯ {row['dir']} (С РАЗЛОГИНОМ АККАУНТОВ)"
            ),
            accent_bg='#0b2922' if is_soft else '#3d0c12',
            accent_fg='#7ee787' if is_soft else '#ffb4b4',
            body_text=body,
            check_text=(
                'Я прочитал(а), что делает кнопка, и подтверждаю мягкий сброс выбранного профиля'
                if is_soft else
                'Я понимаю, что выйду из аккаунтов в этом профиле, и подтверждаю полный сброс'
            ),
            confirm_label='Подтвердить и выполнить мягкий сброс' if is_soft else 'Подтвердить и выполнить полный сброс',
        )
        if not ok:
            return

        self._set_clean_buttons_state(False)

        def worker():
            try:
                pids = get_running_chrome_pids(match_token=vault_tok) if is_vault else get_running_chrome_pids(exclude_iso=True)
                if pids:
                    kill_pids(pids)
                if is_vault:
                    pdir = os.path.join(row['user_data_dir'], 'Default')
                    removed, failed = clean_profile_dir(pdir, mode=mode)
                    chrome_exe = find_chrome()
                    harden_user_data(chrome_exe, row['user_data_dir'], target_profile='Default', region=reg)
                else:
                    pdir = os.path.join(USER_DATA_DIR, row['dir'])
                    removed, failed = clean_profile_dir(pdir, mode=mode)
                    chrome_exe = find_chrome()
                    harden_user_data(chrome_exe, USER_DATA_DIR, target_profile=row['dir'], region=reg)
                res = (True, removed, failed, '')
            except Exception as e:
                res = (False, 0, 0, str(e))
            self.root.after(0, lambda: self._on_clean_one_done(row, mode, reg, res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_clean_one_done(self, row, mode, reg, res):
        self._set_clean_buttons_state(True)
        ok, removed, failed, err = res
        if not ok:
            messagebox.showerror('Ошибка очистки', f'Не удалось выполнить очистку:\n{err}')
            return
        mode_txt = 'Мягкий сброс (без разлогина)' if mode == 'soft' else 'Полный сброс (с разлогином)'
        extra = f"\nНе удалось удалить (занято): {failed}" if failed else ''
        messagebox.showinfo(
            'Готово',
            f"{mode_txt} для {row['dir']} завершён.\n"
            f"Удалено объектов кэша/следов: {removed}.\n"
            f"Local State и Preferences переведены на регион {reg['country']} ({reg['name']}).{extra}"
        )

    def clean_all_profiles(self, mode='full'):
        dirs = list_profile_dirs(USER_DATA_DIR)
        has_iso = os.path.isdir(os.path.join(ISO_DIR, 'Default'))
        if not dirs and not has_iso:
            messagebox.showinfo('Нет профилей', 'Папки профилей Chrome не найдены.')
            return
        reg, is_fb = self._resolve_target_region()
        is_soft = (mode == 'soft')
        iso_note = ' + изолированная сессия' if has_iso else ''
        running = get_running_chrome_pids(exclude_iso=False)
        scope_desc = f"ВСЕ профили Chrome ({len(dirs)} шт.{iso_note})"
        body = self._build_clean_warning_text(mode, scope_desc, bool(running), reg, is_fallback=is_fb)
        ok = self._confirm_clean_dialog(
            title='Подтверждение мягкого сброса ВСЕХ профилей' if is_soft else 'Подтверждение полного сброса ВСЕХ профилей',
            header_text=(
                f"МЯГКИЙ СБРОС ВСЕХ ПРОФИЛЕЙ ({len(dirs)} шт.) — БЕЗ РАЗЛОГИНА"
                if is_soft else
                f"ВНИМАНИЕ: ПОЛНЫЙ СБРОС ВСЕХ ПРОФИЛЕЙ ({len(dirs)} шт.) — С РАЗЛОГИНОМ!"
            ),
            accent_bg='#0b2922' if is_soft else '#3d0c12',
            accent_fg='#7ee787' if is_soft else '#ffb4b4',
            body_text=body,
            check_text=(
                f"Я прочитал(а) описание и подтверждаю мягкий сброс для всех {len(dirs)} профилей"
                if is_soft else
                f"Я понимаю, что во всех {len(dirs)} профилях потребуется заново войти в аккаунты, и подтверждаю сброс"
            ),
            confirm_label='Подтвердить и выполнить мягкий сброс ВСЕХ' if is_soft else 'Подтвердить и выполнить полный сброс ВСЕХ',
        )
        if not ok:
            return

        self._set_clean_buttons_state(False)

        def worker():
            try:
                pids = get_running_chrome_pids(exclude_iso=False)
                if pids:
                    kill_pids(pids)
                total_removed = 0
                total_failed = 0
                cleaned_count = 0
                for dname in dirs:
                    r, f = clean_profile_dir(os.path.join(USER_DATA_DIR, dname), mode=mode)
                    total_removed += r
                    total_failed += f
                    cleaned_count += 1
                chrome_exe = find_chrome()
                harden_user_data(chrome_exe, USER_DATA_DIR, target_profile=None, region=reg)
                if has_iso:
                    r, f = clean_profile_dir(os.path.join(ISO_DIR, 'Default'), mode=mode)
                    total_removed += r
                    total_failed += f
                    harden_user_data(chrome_exe, ISO_DIR, target_profile='Default', region=reg)
                result = (True, cleaned_count, has_iso, total_removed, total_failed, '')
            except Exception as e:
                result = (False, 0, False, 0, 0, str(e))
            self.root.after(0, lambda: self._on_clean_all_done(mode, reg, result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_clean_all_done(self, mode, reg, result):
        self._set_clean_buttons_state(True)
        ok, cleaned_count, has_iso, total_removed, total_failed, err = result
        if not ok:
            messagebox.showerror('Ошибка очистки', f'Не удалось завершить очистку:\n{err}')
            return
        mode_txt = 'Мягкий сброс (без разлогина)' if mode == 'soft' else 'Полный сброс (с разлогином)'
        iso_txt = ' + изолированная сессия' if has_iso else ''
        fail_txt = f"\nПропущено (занято системой): {total_failed}" if total_failed else ''
        messagebox.showinfo(
            'Готово',
            f"{mode_txt} выполнен для всех профилей: {cleaned_count} шт.{iso_txt}.\n"
            f"Удалено объектов кэша/следов: {total_removed}.\n"
            f"Local State и Preferences всех профилей переведены на регион {reg['country']} ({reg['name']}).{fail_txt}"
        )


def _parse_cli_open_url(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    for i, a in enumerate(args):
        if a == '--open-url' and i + 1 < len(args):
            return args[i + 1].strip()
        if a.startswith('--open-url='):
            return a.split('=', 1)[1].strip()
    return ''


def _parse_cli_flags(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    return {
        'open_url': _parse_cli_open_url(args),
        'startup': ('--startup' in args),
    }


if __name__ == '__main__':
    cli = _parse_cli_flags()
    guard = SingleInstanceGuard()
    if not guard.acquire():
        write_ipc_signal(IPC_SIGNAL_PATH, {'action': 'show', 'url': cli['open_url']})
        activate_existing_window('Чистый хром')
        sys.exit(0)
    try:
        enable_hidpi()
        root = tk.Tk()
        HubApp(root, pending_url=cli['open_url'], start_hidden=cli['startup'], single_instance=guard)
        root.mainloop()
    finally:
        guard.release()
