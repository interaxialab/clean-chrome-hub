"""Общее пространство имён Хаба (V15-1): stdlib, tkinter и все реэкспорты из core/*.

hub.py и миксины (core/ui_dialogs.py, core/ui_hub_main.py, core/hub_launch.py) делают
`from core.hub_env import *`, поэтому код методов не менялся при разделении hub.py.
__all__ включает и имена с подчёркиванием (hub._parse_cf_trace и т.п. — обратная совместимость)."""

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

# Каталог приложения (корень проекта, где лежит hub.py)
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Реэкспорт всех публичных констант и функций из core/ (100% обратная совместимость)
from core.browsers import (
    BROWSER_ORDER,
    all_lock_paths,
    browser_exe_name,
    browser_name,
    browser_user_data_dir,
    find_browser_exe,
    get_active_browser,
    lock_all_path,
    normalize_browser_key,
    profile_meta_key,
    set_active_browser,
)
from core.auth_proxy import LocalAuthProxyForwarder, decrypt_proxy_auth, encrypt_proxy_auth
from core.account_wizard import (
    GOOGLE_COUNTRY_FORM_URL,
    GOOGLE_SIGNIN_URL,
    GOOGLE_SIGNUP_URL,
    GOOGLE_TERMS_VERIFY_URL,
    build_default_account_name,
    build_signup_url,
    evaluate_registration_readiness,
    next_account_number,
)
from core.ai_guard import (
    AIAppGuard,
    DEFAULT_AI_GUARD_APPS,
    is_protected_process,
    normalize_guard_apps,
    sanitize_exe_name,
)
from core.backup_manager import (
    backup_profile_to_zip,
    changed_proxies,
    export_settings_json,
    import_settings_json,
    restore_profile_from_zip,
)
from core.chrome_engine import (
    WATCHER_SOURCE,
    _atomic_write_json,
    any_watcher_alive,
    build_chrome_hardening_args,
    build_proxy_launch_args,
    browsers_with_other_timezone,
    build_region_config,
    clean_profile_dir,
    collect_tz_status_snapshot,
    consume_kill_event,
    country_code_to_chrome_id,
    create_new_profile_dir,
    find_chrome,
    get_chrome_user_agent,
    get_chrome_version,
    get_country_display_name,
    get_current_tz,
    get_running_chrome_pids,
    harden_user_data,
    has_pending_chrome_update,
    kill_all_chrome_processes,
    kill_pids,
    kill_switch_state_path,
    launch_conflict,
    list_profile_dirs,
    list_windows_timezones,
    load_app_config,
    load_profiles,
    lock_alive,
    make_pid_lock_path,
    next_free_profile_dir,
    normalize_proxy_url,
    parse_proxy_spec,
    parse_windows_proxy_settings,
    patch_prefs_dict,
    pid_alive,
    pid_lock_glob,
    proxy_conflict,
    proxy_dns_leak_warning,
    read_active_pid_locks,
    read_kill_switch_state,
    read_lock_info,
    resolve_launch_region,
    resolve_windows_tz,
    sanitize_app_config,
    save_app_config,
    set_tz,
    write_watcher,
)
from core.constants import (
    APP_VERSION,
    BACKUP_DIR,
    BLOCKED_AI_COUNTRIES,
    BLOCKED_TERMS_KEYWORDS,
    CHROME_CANDIDATES,
    CONFIG_DIR,
    CONFIG_PATH,
    COUNTRY_PROFILES,
    DEFAULT_DOH_TEMPLATE,
    DEFAULT_SAFE_COUNTRY,
    EEA_RESTRICTED_COUNTRIES,
    EVENT_LOG_PATH,
    GEO_HARDEN_DISABLE_FEATURES,
    GITHUB_LATEST_RELEASE_API,
    GITHUB_REPO,
    GLIC_DISABLE,
    GLIC_FEATURES,
    IANA_TO_WINDOWS_TZ,
    ICON_PATH,
    IPC_SIGNAL_PATH,
    ISO_DIR,
    KILL_EVENT_PATH,
    KNOWN_CURRENCIES,
    LEGACY_LOCK_ALL,
    LEGACY_LOCK_PID,
    LOCK_ALL,
    LOCK_PID,
    MANUAL_REGION_CHOICES,
    PROFILE_COLORS,
    PROFILE_COLOR_ORDER,
    PROFILE_SOFT_DIRS,
    PROFILE_SOFT_FILES,
    PROFILE_TRACE_DIRS,
    PROFILE_TRACE_FILES,
    RECOVERY_PATH,
    SEASONAL_THEME_END_DATE,
    SHIELD_BACKUP_PATH,
    TELEGRAM_CHAT_URL,
    TELEGRAM_TOPIC_URL,
    TEMP_DIR,
    THEME,
    TRASH_DIR,
    USER_DATA_DIR,
    VAULTS_DIR,
    WATCH_PY,
)
from core.event_log import EventLog, anonymize_text, build_anonymous_support_report
from core.ip_checker import (
    _classify_google_region,
    _curl_request,
    _google_terms_matches_country,
    _has_geo_block_redirect,
    _is_cf_challenge,
    _parse_cf_trace,
    _parse_google_one_country,
    _parse_google_one_currency,
    _parse_google_search_captcha,
    _parse_google_terms_country,
    _parse_youtube_gl,
    _short_terms_code,
    _valid_ip_str,
    analyze_geo_consensus,
    check_ip_and_ai_services,
    check_proxy_geo,
    check_registration_proxy,
    detect_provider_heuristic,
    mask_ip_address,
    parse_cf_warp,
    quick_check_ip,
    quick_check_ip_timed,
    summarize_proxy_probe,
)
from core.kill_switch import is_ipv4, probe_ip_sources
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
    LatencyHistory,
    LatencySparkline,
    OledButton,
    OledDotPill,
    ProfileListView,
    ShieldRing,
    configure_oled_ttk_styles,
    enable_hidpi,
    make_oled_menu,
    resolve_fonts,
)
from core.ui_seasonal import (
    SnowField,
    SnowOverlay,
    draw_snowflake,
    seasonal_theme_available,
    seasonal_theme_enabled,
)
from core.updater import (
    UPDATE_ALLOWED_EXTS,
    UPDATE_CHECK_INTERVAL_S,
    UPDATE_MAX_UNCOMPRESSED_BYTES,
    UPDATE_TICK_MS,
    _sha256_file,
    apply_update_from_zip,
    check_github_update,
    download_and_apply_update,
    parse_semver,
    update_check_due,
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
    close_doh_sessions,
    detect_vpn_clients,
    get_best_vpn_adapter,
    read_windows_system_proxy,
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
    centered_dialog_position,
    get_monitor_work_area,
    set_window_capture_exclusion,
    build_profile_shortcut_spec,
    create_profile_desktop_shortcut,
    is_valid_profile_key,
    clear_recovery_state,
    country_to_win_geoid,
    geoid_to_country,
    get_user_geoid,
    recover_after_crash,
    set_user_geoid,
    write_recovery_state,
)


# v1.7 (#23): флаг «Скрывать окна Хаба от записи экрана»; HubApp выставляет его из config.json
_UI_WINDOW_STATE = {'exclude_from_capture': False}


def set_capture_exclusion_default(enabled):
    _UI_WINDOW_STATE['exclude_from_capture'] = bool(enabled)


def window_hwnd(win):
    """HWND верхнего уровня Tk-окна (у Tk winfo_id — внутренняя рамка, нужен её родитель)."""
    if sys.platform != 'win32':
        return 0
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        return hwnd or win.winfo_id()
    except Exception:
        return 0


def apply_capture_exclusion(win, enabled=None):
    """Применяет WDA_EXCLUDEFROMCAPTURE к окну; возвращает (ok, код_ошибки)."""
    flag = _UI_WINDOW_STATE['exclude_from_capture'] if enabled is None else bool(enabled)
    hwnd = window_hwnd(win)
    if not hwnd:
        return False, 0
    return set_window_capture_exclusion(hwnd, flag)


def center_dialog_on_parent(win):
    """#26: диалог открывается по центру главного окна — на том же мониторе, не за краем экрана."""
    parent = getattr(win, 'master', None)
    if parent is None:
        return
    try:
        win.update_idletasks()
        m = re.match(r'^(\d+)x(\d+)', win.geometry())
        cw, ch = (int(m.group(1)), int(m.group(2))) if m else (win.winfo_reqwidth(), win.winfo_reqheight())
        top = parent.winfo_toplevel()
        prect = (top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(), top.winfo_height())
        if prect[2] <= 1 or prect[3] <= 1 or not top.winfo_viewable():
            return  # главное окно в трее — оставляем размещение Windows
        work = get_monitor_work_area(window_hwnd(top))
        x, y = centered_dialog_position(prect, (cw, ch), work)
        win.geometry(f'+{x}+{y}')
    except Exception:
        pass


def apply_oled_titlebar(win):
    if os.path.exists(ICON_PATH):
        try:
            win.iconbitmap(ICON_PATH)
        except Exception:
            pass
    if sys.platform != 'win32':
        return
    center_dialog_on_parent(win)
    try:
        hwnd = window_hwnd(win)
        dwm = ctypes.windll.dwmapi
        val_dark = ctypes.c_int(1)
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val_dark), ctypes.sizeof(val_dark))
        cap_color = ctypes.c_int(0x00000000)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_color), ctypes.sizeof(cap_color))
        brd_color = ctypes.c_int(0x002C1F1A)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(brd_color), ctypes.sizeof(brd_color))
    except Exception:
        pass
    if _UI_WINDOW_STATE['exclude_from_capture']:
        apply_capture_exclusion(win, True)


# filter+lambda, а не list comprehension: с Python 3.12 (PEP 709) переменная comprehension
# попадает в таблицу символов модуля и ломает проверку имён в тестах
__all__ = list(filter(lambda name: not name.startswith('__'), list(globals())))
