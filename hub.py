"""Чистый хром — Universal AI Hub (главное окно и UI-контроллер).

Вся системная, сетевая, профильная и анти-слив логика вынесена в модули `core/`:
- `core/constants.py`      — константы, пути, профили стран, маппинг часовых поясов
- `core/chrome_engine.py`  — запуск Chrome, 3x WebRTC/DoH/TTS харденинг, watcher, очистка
- `core/ip_checker.py`     — параллельная проверка IP, Google Terms/One/YT/Search и 6 AI
- `core/updater.py`        — защищённый автообновлятор с SHA-256 и откатом
- `core/event_log.py`      — журнал событий и анонимная диагностика для чата/Issues
- `core/win_system.py`     — GeoID, crash-recovery, нативный Win32 системный трей
- `core/win_net.py`        — Win32 TUN/VPN адаптеры, поиск VPN-клиентов, сокетный шлюз (0 мс)
- `core/win_proc.py`       — Win32 PEB поиск chrome.exe (< 10 мс), Single-Instance и IPC
- `core/ai_guard.py`       — Win32-сторож настольных AI-программ
- `core/privacy_shield.py` — read-only аудит утечек и обратимый HKCU user-щит (без UAC)
- `core/vault_trash.py`    — изолированные Сейфы и обратимая 30-дневная Корзина
- `core/backup_manager.py` — 1-клик экспорт/импорт настроек (.json) и бэкап профилей (.zip)
- `core/ui_oled.py`        — минималистичная дизайн-система Obsidian True OLED (HiDPI), кольцо защиты и пульс сети
- `core/ui_seasonal.py`    — новогодняя тема: снег поверх окна (до SEASONAL_THEME_END_DATE)
"""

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

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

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
from core.chrome_engine import (
    WATCHER_SOURCE,
    _atomic_write_json,
    build_chrome_hardening_args,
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
    build_proxy_launch_args,
    parse_windows_proxy_settings,
    patch_prefs_dict,
    pid_alive,
    pid_lock_glob,
    proxy_conflict,
    proxy_dns_leak_warning,
    read_active_pid_locks,
    read_lock_info,
    resolve_launch_region,
    sanitize_app_config,
    resolve_windows_tz,
    save_app_config,
    set_tz,
    write_watcher,
    any_watcher_alive,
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
    detect_provider_heuristic,
    mask_ip_address,
    parse_cf_warp,
    quick_check_ip,
    quick_check_ip_timed,
    summarize_proxy_probe,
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
    UPDATE_MAX_UNCOMPRESSED_BYTES,
    _sha256_file,
    apply_update_from_zip,
    check_github_update,
    download_and_apply_update,
    parse_semver,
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
        cap_color = ctypes.c_int(0x00000000)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_color), ctypes.sizeof(cap_color))
        brd_color = ctypes.c_int(0x002C1F1A)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(brd_color), ctypes.sizeof(brd_color))
    except Exception:
        pass


class HubApp:
    def __init__(self, root, pending_url=None, start_hidden=False, single_instance=None, pending_profile=None):
        self.root = root
        self._single_instance = single_instance
        self.root.title(f'Чистый хром v.{APP_VERSION}')
        self.root.geometry('980x740')
        self.root.minsize(880, 620)
        self.root.configure(bg=THEME['bg'])
        self.fonts = resolve_fonts(self.root)
        apply_oled_titlebar(self.root)

        self.cfg = load_app_config()
        self.event_log = EventLog(EVENT_LOG_PATH)
        # V15-8: активный браузер (Chrome / Edge / Brave); если выбранный не установлен — Chrome
        want_browser = set_active_browser(self.cfg.get('browser_flavor'))
        if not find_browser_exe(want_browser) and find_browser_exe('chrome'):
            set_active_browser('chrome')
        self.event_log.record('hub', f'Старт Хаба v.{APP_VERSION}')
        # Аварийный откат пояса/GeoID после неожиданного выключения ПК
        self._crash_recovery = recover_after_crash(RECOVERY_PATH, watcher_alive_fn=any_watcher_alive)
        if self._crash_recovery.get('recovered'):
            self.event_log.record('recovery', 'Аварийное восстановление пояса/GeoID после прошлого сбоя', level='warn')
        purge_expired_trash(TRASH_DIR)
        self._init_home_tz()

        self.ip_state = None
        self._ip_refreshing = False
        self._tz_refreshing = False
        self._tz_poll_active = False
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
        self._pending_profile = pending_profile if is_valid_profile_key(pending_profile) else ''

        self.glic_var = tk.BooleanVar(value=bool(self.cfg.get('glic_enabled', True)))
        self.kill_switch_var = tk.BooleanVar(value=bool(self.cfg.get('kill_switch', True)))
        # Копия флага для фоновых потоков (шлюз VPN Guard): Tk-переменные читаем только из GUI-потока
        self._kill_switch_on = bool(self.kill_switch_var.get())
        self.kill_switch_var.trace_add(
            'write', lambda *_: setattr(self, '_kill_switch_on', bool(self.kill_switch_var.get()))
        )
        self.vpn_guard_var = tk.BooleanVar(value=bool(self.cfg.get('vpn_guard', True)))
        self.geo_sync_var = tk.BooleanVar(value=bool(self.cfg.get('sync_win_geoid', True)))
        self.ai_guard_var = tk.BooleanVar(value=bool(self.cfg.get('ai_guard_enabled', False)))
        self.doh_var = tk.BooleanVar(value=bool(self.cfg.get('chrome_doh', True)))
        self.speech_block_var = tk.BooleanVar(value=bool(self.cfg.get('block_speech_api', True)))
        self.browser_var = tk.StringVar(value=get_active_browser())
        self.mask_ip_var = tk.BooleanVar(value=bool(self.cfg.get('mask_ip_ui', False)))
        self.autostart_var = tk.BooleanVar(value=bool(get_autostart_status().get('enabled', False)))
        # Новогодняя тема: переключатель в «Опции ▾», сама гаснет с SEASONAL_THEME_END_DATE
        self.seasonal_var = tk.BooleanVar(value=seasonal_theme_enabled(self.cfg))
        self.latency_history = LatencyHistory(maxlen=20)
        self._layer_levels = {}
        self.snow = None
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
        self.snow = SnowOverlay(self.root, ledge_provider=self._snow_ledges)
        if self.seasonal_var.get():
            self.root.after(900, self._apply_seasonal_theme)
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
        elif self._pending_profile:
            key_mem = self._pending_profile
            self._pending_profile = ''
            self.root.after(600, lambda k=key_mem: self._launch_profile_by_key(k))

    def _load_all_profiles(self):
        return load_profiles(browser_user_data_dir()) + list_vault_profiles(VAULTS_DIR)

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
        for meta in [read_lock_info(p) for p in all_lock_paths()] + read_active_pid_locks():
            if meta and meta.get('orig_tz'):
                return meta['orig_tz']
        cur = get_current_tz()
        if cur and not any_watcher_alive():
            self.cfg['home_tz'] = cur
            save_app_config(self.cfg)
        return cur or 'UTC'

    def _selected_region_mode(self):
        return self._label_to_region_code.get(self.region_var.get(), 'AUTO')

    def _resolve_target_region(self, st=None, proxy_geo=None):
        mode = self._selected_region_mode()
        state = st if st is not None else self.ip_state
        return resolve_launch_region(mode, ip_state=state, proxy_geo=proxy_geo)

    def _on_prefs_changed(self):
        self.cfg['kill_switch'] = bool(self.kill_switch_var.get())
        self.cfg['vpn_guard'] = bool(self.vpn_guard_var.get())
        self.cfg['sync_win_geoid'] = bool(self.geo_sync_var.get())
        self.cfg['ai_guard_enabled'] = bool(self.ai_guard_var.get())
        self.cfg['glic_enabled'] = bool(self.glic_var.get())
        self.cfg['chrome_doh'] = bool(self.doh_var.get())
        self.cfg['block_speech_api'] = bool(self.speech_block_var.get())
        self.cfg['mask_ip_ui'] = bool(self.mask_ip_var.get())
        self.cfg['region_mode'] = self._selected_region_mode()
        save_app_config(self.cfg)
        self._update_region_ui()
        self._refresh_protection_layers()
        if self.ip_state:
            self._apply_ip_state(self.ip_state)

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
            prof = sig.get('profile')
            if url:
                self.root.after(150, lambda u=url: self.open_external_link_dialog(prefill_url=u))
            elif is_valid_profile_key(prof):
                self.root.after(150, lambda k=prof: self._launch_profile_by_key(k))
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
        # Точка-акцент бренда; в новогодней теме — тонкая sky-снежинка (минимум декора)
        self.brand_mark = tk.Canvas(brand, width=16, height=16, bg=bg, highlightthickness=0, bd=0)
        self.brand_mark.pack(side='left', padx=(0, 7), pady=(2, 0))
        self._draw_brand_mark()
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

        self._build_status_hero(self.status_card)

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

    # --- Новогодняя тема ---
    def _draw_brand_mark(self):
        c = self.brand_mark
        c.delete('all')
        if self.seasonal_var.get():
            draw_snowflake(c, 8, 8, 6.5, THEME['accent'], width=1.3)
        else:
            c.create_oval(4, 4, 12, 12, fill=THEME['accent'], outline='')

    def _snow_ledges(self):
        # Снег копится «местами» на верхних краях карточки статуса, списка и главных кнопок
        return [
            ('status', self.status_card),
            ('list', self.listbox),
            ('launch', self.launch_btn),
            ('iso', self.iso_btn),
            ('opts', self.opts_menu_btn),
        ]

    def _apply_seasonal_theme(self):
        on = bool(self.seasonal_var.get()) and seasonal_theme_available()
        if hasattr(self, 'brand_mark'):
            self._draw_brand_mark()
        if self.snow is None:
            return
        if on and not self.snow.running:
            self.snow.start()
        elif not on and self.snow.running:
            self.snow.stop()

    def _on_seasonal_toggled(self):
        if seasonal_theme_available():
            self.cfg['seasonal_theme'] = bool(self.seasonal_var.get())
            save_app_config(self.cfg)
        else:
            self.seasonal_var.set(False)
        self._apply_seasonal_theme()

    def _build_status_hero(self, parent):
        """Hero-ряд карточки статуса: Кольцо защиты · строки IP/чистоты/пояса · [кнопки над Пульсом сети].

        Пульс сети стоит в правой колонке под кнопками, а не в одной строке с текстом,
        чтобы главная строка (страна · IP · провайдер) помещалась целиком и при minsize 880."""
        card = THEME['card']
        f_ui = self.fonts['ui']
        hero = tk.Frame(parent, bg=card)
        hero.pack(fill='x', pady=(0, 8))
        self.status_hero = hero

        self.shield_ring = ShieldRing(hero, self.fonts, size=64, bg_parent=card, command=self.show_leak_audit_dialog)
        self.shield_ring.pack(side='left', padx=(0, 14), anchor='n')

        right_col = tk.Frame(hero, bg=card)
        right_col.pack(side='right', anchor='n', padx=(10, 0))
        self.status_right_col = right_col
        hero_btns = tk.Frame(right_col, bg=card)
        hero_btns.pack(side='top', anchor='e')
        OledButton(
            hero_btns, text='VPN', command=self.show_vpn_guard_dialog,
            variant='accent_soft', height=26, radius=7, padx=11, font=(f_ui, 8, 'bold'), bg_parent=card,
        ).pack(side='left', padx=(0, 5))
        OledButton(
            hero_btns, text='Ссылка', command=self.open_external_link_dialog,
            variant='ghost', height=26, radius=7, padx=10, font=(f_ui, 8, 'bold'), bg_parent=card,
        ).pack(side='left', padx=(0, 5))
        self.trash_btn = OledButton(
            hero_btns, text='Корзина', command=self.show_trash_dialog,
            variant='ghost', height=26, radius=7, padx=10, font=(f_ui, 8, 'bold'), bg_parent=card,
        )
        self.trash_btn.pack(side='left')

        self.pulse_spark = LatencySparkline(right_col, self.fonts, width=224, height=42, bg_parent=card)
        self.pulse_spark.pack(side='top', anchor='e', pady=(6, 0))

        info = tk.Frame(hero, bg=card)
        info.pack(side='left', fill='x', expand=True)

        self.vpn_lbl = tk.Label(
            info, text='Проверка IP, геолокации Google и нейросетей...',
            bg=card, fg=THEME['fg'], font=(f_ui, 10, 'bold'), anchor='w',
        )
        self.vpn_lbl.pack(fill='x', pady=(4, 0))

        self.clean_lbl = tk.Label(
            info, text='Анализ чистоты IP, Google Terms, Google One и капчи Search...',
            bg=card, fg=THEME['fg_sec'], font=(f_ui, 9), anchor='w',
        )
        self.clean_lbl.pack(fill='x', pady=(3, 1))

        self.geo_tz_lbl = tk.Label(
            info, text='Определение часового пояса VPN...',
            bg=card, fg=THEME['muted'], font=(f_ui, 8), anchor='w',
        )
        self.geo_tz_lbl.pack(fill='x')
        return hero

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
            label='Скрывать IP в интерфейсе (для скриншотов)',
            variable=self.mask_ip_var,
            command=self._on_prefs_changed,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Автозапуск с Windows (тихо в трей)',
            variable=self.autostart_var,
            command=self._on_autostart_toggled,
            selectcolor=THEME['accent'],
        )
        if seasonal_theme_available():
            menu.add_checkbutton(
                label=f"Новогодняя тема — снег (до {SEASONAL_THEME_END_DATE.strftime('%d.%m.%Y')})",
                variable=self.seasonal_var,
                command=self._on_seasonal_toggled,
                selectcolor=THEME['accent'],
            )
        br_menu = make_oled_menu(menu, self.fonts, OLED_TOKENS)
        for bkey in BROWSER_ORDER:
            installed = bool(find_browser_exe(bkey))
            br_menu.add_radiobutton(
                label=browser_name(bkey) + ('' if installed else '  (не установлен)'),
                variable=self.browser_var, value=bkey,
                command=lambda k=bkey: self._switch_browser(k),
                state='normal' if installed else 'disabled',
                selectcolor=THEME['accent'],
            )
        menu.add_cascade(label=f'Браузер: {browser_name()}', menu=br_menu)
        menu.add_separator()
        menu.add_command(label='Аудит утечек и User-Щит (без UAC)...', command=self.show_leak_audit_dialog)
        menu.add_command(label='Журнал событий и диагностика...', command=self.show_event_log_dialog)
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

    def _sync_chrome_upd_banner(self, pending_override=None):
        pending = has_pending_chrome_update() if pending_override is None else bool(pending_override)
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
        m = all_meta.get(profile_meta_key(pdir))
        if not isinstance(m, dict):
            return {
                'color': 'none', 'note': '', 'home_country': '', 'proxy_url': '', 'pinned': False,
                'proxy_auth_dpapi': '', 'proxy_fwd_port': 0,
            }
        color = m.get('color', 'none')
        if color not in PROFILE_COLORS:
            color = 'none'
        hc = (m.get('home_country') or '').strip().upper()
        if len(hc) != 2 or not hc.isalpha():
            hc = ''
        px = (m.get('proxy_url') or '').strip()
        auth = m.get('proxy_auth_dpapi') if isinstance(m.get('proxy_auth_dpapi'), str) else ''
        fwd_port = m.get('proxy_fwd_port') if isinstance(m.get('proxy_fwd_port'), int) else 0
        return {
            'color': color, 'note': (m.get('note') or '').strip(), 'home_country': hc, 'proxy_url': px,
            'pinned': m.get('pinned') is True,
            'proxy_auth_dpapi': auth if px else '',
            'proxy_fwd_port': fwd_port if 1024 <= fwd_port <= 65535 else 0,
        }

    def _set_profile_meta(
        self, pdir, color=None, note=None, home_country=None, proxy_url=None, pinned=None, proxy_auth=None,
    ):
        all_meta = self.cfg.setdefault('profile_meta', {})
        cur = self._get_profile_meta(pdir)
        new_color = cur['color'] if color is None else (color if color in PROFILE_COLORS else 'none')
        new_note = cur['note'] if note is None else (note or '').strip()
        new_hc = cur['home_country'] if home_country is None else (home_country or '').strip().upper()
        if len(new_hc) != 2 or not new_hc.isalpha():
            new_hc = ''
        new_px = cur['proxy_url'] if proxy_url is None else (proxy_url or '').strip()
        new_pin = cur['pinned'] if pinned is None else bool(pinned)
        new_auth = cur['proxy_auth_dpapi'] if proxy_auth is None else (proxy_auth or '')
        if not new_px:
            new_auth = ''
        meta_key = profile_meta_key(pdir)
        if new_color == 'none' and not new_note and not new_hc and not new_px and not new_pin:
            all_meta.pop(meta_key, None)
        else:
            entry = {'color': new_color, 'note': new_note}
            if new_hc:
                entry['home_country'] = new_hc
            if new_px:
                entry['proxy_url'] = new_px
            if new_auth:
                entry['proxy_auth_dpapi'] = new_auth
                if cur['proxy_fwd_port']:
                    entry['proxy_fwd_port'] = cur['proxy_fwd_port']
            if new_pin:
                entry['pinned'] = True
            all_meta[meta_key] = entry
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
        pinned_dirs = set()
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
            if meta.get('pinned'):
                pinned_dirs.add(r['dir'])
            self.filtered.append(r)
        # V15-7: закреплённые профили — наверху списка (стабильная сортировка сохраняет порядок внутри групп)
        self.filtered.sort(key=lambda row: row['dir'] not in pinned_dirs)

        active_cc = (self.ip_state or {}).get('ipinfo_country', '')
        self.listbox.set_items(self.filtered, self._get_profile_meta, select_dir=keep_dir, active_country=active_cc)
        if hasattr(self, 'count_lbl'):
            br_note = '' if get_active_browser() == 'chrome' else f"  ·  {browser_name()}"
            self.count_lbl.config(text=f"Профилей: {len(self.filtered)} / {len(self.profiles)}{br_note}")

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
        is_pinned = self._get_profile_meta(target['dir']).get('pinned')
        menu.add_command(
            label='☆  Открепить' if is_pinned else '★  Закрепить наверху (и в трее)',
            command=lambda p=target['dir'], v=not is_pinned: self._set_profile_meta(p, pinned=v),
        )
        menu.add_command(label='Открыть профиль', command=self.launch_selected)
        menu.add_command(label='Открыть ссылку в этом профиле...', command=lambda r=target: self.open_external_link_dialog(target_row=r))
        menu.add_command(label='Ярлык профиля на Рабочем столе', command=lambda r=target: self.create_profile_shortcut(r))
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
        next_dir = next_free_profile_dir(browser_user_data_dir())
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
                        region=reg, chrome_exe=chrome_exe, browser=get_active_browser(),
                    )
                else:
                    new_row = create_new_profile_dir(
                        display_name,
                        user_data_dir=browser_user_data_dir(),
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
                px, is_custom = self._resolve_profile_proxy_for_check(new_row)
                self._prepare_fresh_ip_then(
                    lambda st, cur_ip, proxy_geo: self._do_launch_selected(
                        new_row, st, cur_ip, start_url='https://accounts.google.com/', proxy_geo=proxy_geo
                    ),
                    proxy=px, is_custom_proxy=is_custom,
                )
            else:
                kind_txt = 'изолированный Сейф' if is_vault else f"профиль {new_row['dir']}"
                messagebox.showinfo(
                    'Профиль создан',
                    f"Создан новый чистый {kind_txt} ({display_name}).\n"
                    f"Откройте его из списка, чтобы войти в Google-аккаунт."
                )

        OledButton(
            bar, text='Создать профиль', command=on_create, variant='primary', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Отмена', command=dlg.destroy, variant='secondary', height=32, padx=12,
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
        dlg.title(f"Метка, страна и прокси — {target['dir']}")
        dlg.geometry('540x480')
        dlg.minsize(490, 450)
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
        bound_cb.pack(fill='x', padx=16, pady=(4, 10))

        tk.Label(
            dlg, text='Свой прокси (необязательно): socks5://127.0.0.1:10808 или socks5://логин:пароль@хост:порт',
            bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w'
        ).pack(fill='x', padx=16)
        old_creds = decrypt_proxy_auth(cur_meta['proxy_auth_dpapi']) if cur_meta.get('proxy_auth_dpapi') else None
        proxy_var = tk.StringVar(value=self._proxy_display_text(cur_meta.get('proxy_url', ''), old_creds))
        px_row = tk.Frame(dlg, bg=THEME['bg'])
        px_row.pack(fill='x', padx=16, pady=(4, 2))
        tk.Entry(
            px_row, textvariable=proxy_var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
            relief='flat', font=(self.fonts['mono'], 9), highlightbackground=THEME['border'], highlightcolor=THEME['accent'], highlightthickness=1
        ).pack(side='left', fill='x', expand=True, ipady=5)
        probe_lbl = tk.Label(dlg, text='', bg=THEME['bg'], fg=THEME['fg_sec'], font=('Segoe UI', 8), anchor='w')
        probe_lbl.pack(fill='x', padx=16, pady=(0, 8))
        probe_busy = [False]

        def on_probe():
            if probe_busy[0]:
                return
            try:
                spec = self._resolve_entered_proxy(proxy_var.get(), old_creds)
            except ValueError as e:
                probe_lbl.config(text=f'✕ {e}', fg=THEME['bad'])
                return
            if not spec:
                probe_lbl.config(text='Прокси не задан — профиль пойдёт через VPN / шлюз VPN Guard', fg=THEME['fg_sec'])
                return
            px = spec['base_url']
            probe_busy[0] = True
            probe_lbl.config(text='Проверяю прокси…', fg=THEME['fg_sec'])
            masked = bool(self.mask_ip_var.get())
            leak_hint = proxy_dns_leak_warning(px)

            def worker():
                t0 = time.monotonic()
                fwd = None
                try:
                    probe_px = px
                    if spec['username']:
                        # Временный форвардер: пароль не попадает в командную строку curl
                        fwd = LocalAuthProxyForwarder(spec['scheme'], spec['host'], spec['port'], spec['username'], spec['password'])
                        fwd.start()
                        probe_px = fwd.proxy_url
                    geo = check_proxy_geo(probe_px, timeout=5)
                except OSError:
                    geo = None
                finally:
                    if fwd is not None:
                        fwd.stop()
                text, level = summarize_proxy_probe(geo, (time.monotonic() - t0) * 1000, mask=masked)
                if not geo and spec['username']:
                    text = '✕ Прокси не отвечает или неверный логин/пароль'
                if geo and leak_hint and level == 'good':
                    text, level = text + '  ·  SOCKS4: DNS мимо прокси', 'warn'

                def done():
                    probe_busy[0] = False
                    try:
                        if probe_lbl.winfo_exists():
                            probe_lbl.config(text=text, fg=THEME.get(level, THEME['fg']))
                    except tk.TclError:
                        pass
                try:
                    self.root.after(0, done)
                except Exception:
                    pass
            threading.Thread(target=worker, daemon=True).start()

        OledButton(px_row, text='Проверить', command=on_probe, variant='ghost', height=30, padx=12, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))

        tk.Label(dlg, text='Цвет маркировки:', bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=16, pady=(0, 4))
        sw_holder = tk.Frame(dlg, bg=THEME['bg'])
        sw_holder.pack(fill='x', padx=13, pady=(0, 14))
        picked_color = self._build_color_swatch_picker(sw_holder, initial_color=cur_meta['color'])

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_save():
            try:
                spec = self._resolve_entered_proxy(proxy_var.get(), old_creds)
            except ValueError as e:
                messagebox.showerror('Некорректный прокси', str(e), parent=dlg)
                return
            clean_px = spec['base_url'] if spec else ''
            auth_blob = ''
            if spec and spec['username']:
                try:
                    auth_blob = encrypt_proxy_auth(spec['username'], spec['password'])
                except Exception as e:
                    messagebox.showerror('Пароль прокси', f'Не удалось зашифровать пароль (DPAPI): {e}', parent=dlg)
                    return
            warn = proxy_dns_leak_warning(clean_px)
            if warn:
                if not messagebox.askyesno(
                    'Предупреждение об утечке DNS (SOCKS4)',
                    f"{warn}\n\nВсё равно сохранить прокси {clean_px}?",
                    parent=dlg,
                ):
                    return
            self._set_profile_meta(
                target['dir'],
                color=picked_color[0],
                note=note_var.get(),
                home_country=lbl_to_cc.get(bound_var.get(), ''),
                proxy_url=clean_px,
                proxy_auth=auth_blob,
            )
            self._stop_profile_forwarder(target['dir'], keep_signature=self._forwarder_signature(spec))
            dlg.destroy()

        def on_clear():
            self._set_profile_meta(target['dir'], color='none', note='', home_country='', proxy_url='')
            dlg.destroy()

        OledButton(bar, text='Сохранить', command=on_save, variant='primary', height=32, padx=14, bg_parent=THEME['bg']).pack(side='left')
        OledButton(bar, text='Сбросить метку', command=on_clear, variant='danger', height=32, padx=12, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))
        OledButton(bar, text='Отмена', command=dlg.destroy, variant='ghost', height=32, padx=14, bg_parent=THEME['bg']).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_save())

    # === Системный трей, слои защиты, VPN Guard, AI Guard, Корзина, Внешние ссылки ===

    def _tray_menu_items(self):
        ai_lbl = f"AI Guard: {'ВКЛ ✓' if self.ai_guard.enabled else 'выкл'}"
        pinned_items = []
        for prow in self._pinned_profiles(limit=5):
            lbl = prow.get('email') if (prow.get('email') and not str(prow.get('email')).startswith('(')) else (prow.get('name') or prow['dir'])
            lbl = str(lbl)
            if len(lbl) > 40:
                lbl = lbl[:39] + '…'
            pinned_items.append((f'▶  {lbl}', lambda d=prow['dir']: self.root.after(0, lambda: self._quick_launch_from_tray(d))))
        if pinned_items:
            pinned_items.append(None)
        return [
            ('Открыть Чистый хром', lambda: self.root.after(0, self.restore_from_tray)),
            None,
            *pinned_items,
            (ai_lbl, lambda: self.root.after(0, self._toggle_ai_guard_quick)),
            ('VPN Guard / Адаптеры...', lambda: self.root.after(0, self.show_vpn_guard_dialog)),
            None,
            ('Вернуть родной пояс и регион', lambda: self.root.after(0, self.restore_home_tz)),
            None,
            ('Выход', lambda: self.root.after(0, self.exit_app)),
        ]

    def _pinned_profiles(self, limit=5):
        """Закреплённые профили в порядке списка (для быстрого запуска из трея)."""
        out = []
        for r in list(self.profiles or []):
            if self._get_profile_meta(r['dir']).get('pinned'):
                out.append(r)
                if len(out) >= limit:
                    break
        return out

    _PROXY_PW_PLACEHOLDER = '••••••'

    @staticmethod
    def _proxy_display_text(base_url, creds):
        """Текст поля прокси: пароль никогда не показывается, вместо него — заглушка."""
        base = (base_url or '').strip()
        if not base or not creds:
            return base
        from urllib.parse import quote
        scheme, _, rest = base.partition('://')
        return f"{scheme}://{quote(creds[0], safe='')}:{HubApp._PROXY_PW_PLACEHOLDER}@{rest}"

    @staticmethod
    def _resolve_entered_proxy(text, old_creds=None):
        """Разбор поля прокси; заглушка пароля означает «оставить сохранённый пароль»."""
        spec = parse_proxy_spec(text)
        if spec and spec['username'] and spec['password'] == HubApp._PROXY_PW_PLACEHOLDER:
            if not old_creds or old_creds[0] != spec['username']:
                raise ValueError('Введите пароль прокси заново (сохранённый пароль относится к другому логину).')
            spec['password'] = old_creds[1]
        return spec

    @staticmethod
    def _forwarder_signature(spec):
        if not spec or not spec.get('username'):
            return ''
        import hashlib
        pw_hash = hashlib.sha256(spec['password'].encode('utf-8')).hexdigest()
        return f"{spec['base_url']}|{spec['username']}|{pw_hash}"

    def _stop_profile_forwarder(self, pdir, keep_signature=''):
        fwds = getattr(self, '_auth_forwarders', None) or {}
        key = profile_meta_key(pdir)
        cur = fwds.get(key)
        if cur and cur[1] != keep_signature:
            fwds.pop(key, None)
            try:
                cur[0].stop()
            except Exception:
                pass

    def _profile_proxy_endpoint(self, row):
        """Адрес прокси профиля для Chrome и проверок: чистый URL или локальный форвардер (V15-2).

        ValueError — некорректный прокси или пароль не расшифровывается; OSError — не открылся порт."""
        if not row:
            return ''
        meta = self._get_profile_meta(row['dir'])
        base = normalize_proxy_url(meta.get('proxy_url'))
        if not base or not meta.get('proxy_auth_dpapi'):
            return base
        creds = decrypt_proxy_auth(meta['proxy_auth_dpapi'])
        if not creds:
            raise ValueError(
                'Не удалось расшифровать пароль прокси (настройки перенесены с другого ПК или пользователя Windows). '
                'Введите логин и пароль заново.'
            )
        spec = parse_proxy_spec(base)
        spec['username'], spec['password'] = creds
        sig = self._forwarder_signature(spec)
        if not hasattr(self, '_auth_forwarders'):
            self._auth_forwarders = {}
        key = profile_meta_key(row['dir'])
        cur = self._auth_forwarders.get(key)
        if cur and cur[1] == sig and cur[0].is_running:
            return cur[0].proxy_url
        self._stop_profile_forwarder(row['dir'])
        fwd = LocalAuthProxyForwarder(spec['scheme'], spec['host'], spec['port'], creds[0], creds[1])
        # Тот же порт после перезапуска Хаба: уже открытый Chrome продолжит работать через форвардер
        port = fwd.start(preferred_port=meta.get('proxy_fwd_port') or 0)
        self._auth_forwarders[key] = (fwd, sig)
        entry = (self.cfg.get('profile_meta') or {}).get(key)
        if isinstance(entry, dict) and entry.get('proxy_fwd_port') != port:
            entry['proxy_fwd_port'] = port
            save_app_config(self.cfg)
        return fwd.proxy_url

    def _row_browser(self, row):
        """Браузер строки: Сейф помнит свой, обычные профили — активный браузер Хаба."""
        if row and row.get('is_vault'):
            return normalize_browser_key(row.get('browser'))
        return get_active_browser()

    def _row_exe_name(self, row):
        return browser_exe_name(self._row_browser(row))

    def _switch_browser(self, key):
        """V15-8: переключение активного браузера (Chrome / Edge / Brave) для обычных профилей."""
        key = normalize_browser_key(key)
        if key == get_active_browser():
            return
        if not find_browser_exe(key):
            self.browser_var.set(get_active_browser())
            messagebox.showerror('Браузер', f'{browser_name(key)} не найден на этом компьютере.')
            return
        set_active_browser(key)
        self.cfg['browser_flavor'] = key
        save_app_config(self.cfg)
        self.event_log.record('browser', f'Активный браузер: {browser_name(key)}')
        self.reload_profiles()

    def _quick_launch_from_tray(self, pdir):
        self._launch_profile_by_key(pdir)

    def _launch_profile_by_key(self, key):
        """Запуск профиля по ключу (трей, ярлык на Рабочем столе, --profile) через обычный защищённый пайплайн."""
        self.restore_from_tray()
        if not is_valid_profile_key(key):
            return
        row = next((r for r in (self.profiles or []) if r['dir'] == key), None)
        if not row:
            self.reload_profiles(quiet=True)
            row = next((r for r in (self.profiles or []) if r['dir'] == key), None)
        if not row:
            messagebox.showwarning('Профиль не найден', f'Профиль «{key}» не найден. Возможно, он удалён или перемещён в Корзину.')
            return
        self.refresh_list(select_dir=key)
        self.launch_selected(row)

    def create_profile_shortcut(self, row):
        """V15-5: ярлык на Рабочем столе, открывающий профиль через Хаб (со всеми проверками IP/региона)."""
        if not row or not is_valid_profile_key(row.get('dir')):
            messagebox.showerror('Ярлык профиля', 'Для этого профиля ярлык создать нельзя.')
            return
        email = row.get('email') or ''
        title = email if (email and not email.startswith('(')) else (row.get('name') or row['dir'])
        pyw = sys.executable.replace('python.exe', 'pythonw.exe')
        if not os.path.exists(pyw):
            pyw = sys.executable
        try:
            spec = build_profile_shortcut_spec(row['dir'], title, os.path.abspath(__file__), pyw, ICON_PATH)
        except ValueError as e:
            messagebox.showerror('Ярлык профиля', str(e))
            return

        def worker():
            path = create_profile_desktop_shortcut(spec)

            def done():
                if path:
                    self.event_log.record('shortcut', f"Создан ярлык профиля {row['dir']} на Рабочем столе", level='good')
                    messagebox.showinfo('Ярлык профиля', f"Ярлык создан:\n{path}\n\nОн откроет профиль через Хаб со всеми проверками IP и региона.")
                else:
                    messagebox.showerror('Ярлык профиля', 'Не удалось создать ярлык (PowerShell / WScript.Shell недоступны).')
            try:
                self.root.after(0, done)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def _tray_notify(self, title, message, level='info'):
        """Уведомление Windows от значка трея; IP в тексте уже должен пройти через _disp_ip."""
        tray = getattr(self, 'tray', None)
        if tray is None:
            return False
        try:
            return tray.notify(title, message, level)
        except Exception:
            return False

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
            if self.snow:
                self.snow.stop()
        except Exception:
            pass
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
            close_doh_sessions()
        except Exception:
            pass
        for fwd, _sig in list(getattr(self, '_auth_forwarders', {}).values()):
            try:
                fwd.stop()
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
        self.event_log.record('ai_guard', f'Заблокирован запуск {exe_name} без VPN', level='warn')
        self._show_alert_banner(
            f'AI GUARD ЗАБЛОКИРОВАЛ ЗАПУСК {exe_name} — VPN не активен или IP в блокируемой стране! Включите VPN.'
        )
        self._tray_notify('AI Guard: запуск заблокирован', f'{exe_name} закрыт: VPN не активен или IP в блокируемой стране.', 'warn')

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
        if self.seasonal_var.get() and not seasonal_theme_available():
            self.seasonal_var.set(False)  # 1 марта 2027: тема гаснет сама, без перезапуска
            self._apply_seasonal_theme()
        self.active_vpn_adapter = get_best_vpn_adapter()
        self._refresh_protection_layers()
        self.root.after(5000, self._poll_vpn_adapter)

    def _refresh_protection_layers(self):
        if not self.layer_badges:
            return
        good_s = (THEME['good'], '#cbd5e1', '#0d1514', OLED_TOKENS['good_border'])
        warn_s = (THEME['warn'], '#fde68a', '#161207', OLED_TOKENS['warn_border'])
        off_s = (THEME['muted'], THEME['muted'], '#0c0f15', THEME['border'])

        level_of = {id(good_s): 'good', id(warn_s): 'warn', id(off_s): 'off'}

        def set_pill(key, label, st_tuple):
            self._layer_levels[key] = level_of.get(id(st_tuple), 'off')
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
        if hasattr(self, 'shield_ring'):
            self.shield_ring.set_layers(
                [self._layer_levels.get(k, 'off') for k in ('vpnguard', 'ks', 'aiguard', 'geoid', 'webrtc')]
            )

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
        # Вызывается из фонового потока шлюза — kill Chrome и откат пояса делаем вне GUI-потока
        if self._kill_switch_on:
            kill_all_chrome_processes()

        def handle():
            self.event_log.record('vpn_guard', f'Обрыв туннеля {adapter_name} — трафик перекрыт (0 мс)', level='bad')
            if self.kill_switch_var.get():
                self.restore_home_tz()
            self._show_alert_banner(
                f'VPN GUARD: туннель {adapter_name} оборвался! Сокетный шлюз мгновенно перекрыл трафик (0 мс) и закрыл Chrome.'
            )
            self._tray_notify(
                'VPN Guard: туннель оборвался',
                f'{adapter_name}: трафик Chrome перекрыт, браузер закрыт. Переподключите VPN.', 'bad',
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
            gw.start(preferred_port=self.cfg.get('gateway_port', 0))
            if gw.port and gw.port != self.cfg.get('gateway_port'):
                self.cfg['gateway_port'] = gw.port
                save_app_config(self.cfg)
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
                OledButton(
                    c_row, text=cl['name'], command=lambda p=cl['path']: launch_vpn_client(p), variant='accent_soft', height=28, padx=12, font=('Segoe UI', 8, 'bold'),
                ).pack(side='left', padx=(0, 5))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        OledButton(
            bar, text='Обновить адаптеры', command=fill_status, variant='secondary', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Параметры VPN Windows', command=open_windows_vpn_settings, variant='ghost', height=32, padx=12,
        ).pack(side='left', padx=(8, 0))
        OledButton(
            bar, text='Закрыть', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        dlg.bind('<Return>', lambda _e: fill_status())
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

        OledButton(
            add_row, text='+ Добавить .exe', command=on_add_exe, variant='primary', height=32, padx=12,
        ).pack(side='right')

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))
        OledButton(
            bar, text='Закрыть', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        dlg.bind('<Return>', lambda _e: on_add_exe() if add_var.get().strip() else dlg.destroy())
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def delete_selected_to_trash(self, row=None):
        target = row or self._selected_profile()
        if not target:
            return
        if not target.get('is_vault') and target['dir'] == 'Default':
            messagebox.showwarning('Защита Default', 'Основной системный профиль Default нельзя удалять в Корзину.')
            return
        is_vault = bool(target.get('is_vault'))
        src_path = target['user_data_dir'] if is_vault else os.path.join(browser_user_data_dir(), target['dir'])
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

        def _kill_and_move():
            pids = (
                get_running_chrome_pids(match_token=target['vault_id'], exe_name=self._row_exe_name(target))
                if is_vault else get_running_chrome_pids(exclude_iso=True)
            )
            if pids:
                kill_pids(pids)

        def _after_kill():
            try:
                move_profile_to_trash(
                    TRASH_DIR, src_path, kind=kind, original_key=orig_key,
                    display_name=target['name'], email=target['email'], vaults_root=VAULTS_DIR,
                    browser=self._row_browser(target),
                )
                self.reload_profiles()
                messagebox.showinfo('Перемещено в Корзину', f"Профиль «{target['name']}» перемещён в Корзину (хранится 30 дней).")
            except Exception as e:
                messagebox.showerror('Ошибка удаления', str(e))

        self._run_kill_async(_kill_and_move, _after_kill)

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
        OledButton(
            bar, text='Восстановить выбранный', command=on_restore, variant='emerald', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Удалить навсегда', command=on_perm_delete, variant='danger', height=32, padx=12,
        ).pack(side='left', padx=(8, 0))
        OledButton(
            bar, text='Закрыть', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        dlg.bind('<Return>', lambda _e: on_restore())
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
            px, is_custom = self._resolve_profile_proxy_for_check(row)
            self._prepare_fresh_ip_then(
                lambda st, cur_ip, proxy_geo: self._do_launch_selected(row, st, cur_ip, start_url=u, proxy_geo=proxy_geo),
                proxy=px, is_custom_proxy=is_custom,
            )

        OledButton(
            bar, text='Открыть в выбранном профиле', command=on_go, variant='primary', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Отмена', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_go())

    def refresh_tz_label(self, _from_poll=False):
        if _from_poll:
            self._tz_poll_active = False
        if not self._tz_refreshing:
            self._tz_refreshing = True
            saved_home = self.cfg.get('home_tz') or ''

            def worker():
                try:
                    snap = collect_tz_status_snapshot(home_tz=saved_home)
                except Exception:
                    snap = None

                def apply_snap():
                    self._tz_refreshing = False
                    if not snap:
                        return
                    try:
                        if not self.root.winfo_exists():
                            return
                    except Exception:
                        return
                    if snap.get('inferred_home_tz') and not self.cfg.get('home_tz'):
                        self.cfg['home_tz'] = snap['inferred_home_tz']
                        save_app_config(self.cfg)
                    self.tz_lbl.config(text=snap['label_text'])
                    self._sync_chrome_upd_banner(pending_override=snap.get('pending_chrome_update'))

                try:
                    self.root.after(0, apply_snap)
                except Exception:
                    self._tz_refreshing = False

            threading.Thread(target=worker, daemon=True).start()

        if not self._tz_poll_active:
            self._tz_poll_active = True
            self.root.after(2500, lambda: self.refresh_tz_label(_from_poll=True))

    def _poll_kill_event(self):
        ev = consume_kill_event()
        if ev:
            old_ip = self._disp_ip(ev.get('old_ip', '?'))
            new_ip = self._disp_ip(ev.get('new_ip', '?'))
            old_cc = ev.get('old_country') or '?'
            new_cc = ev.get('new_country') or '?'
            msg = (
                f"KILL-SWITCH СРАБОТАЛ: IP изменился ({old_ip} [{old_cc}] -> {new_ip} [{new_cc}]). "
                f"Все процессы Chrome экстренно закрыты, часовой пояс возвращён."
            )
            self._show_alert_banner(msg)
            self._tray_notify(
                'Kill-Switch: Chrome закрыт',
                f'IP сменился: {old_ip} ({old_cc}) → {new_ip} ({new_cc}). Часовой пояс возвращён.', 'bad',
            )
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
            # Пульс сети: RTT = запрос→первый байт по открытому TLS через туннель (почти пинг), а не вся проверка
            cur_ip, _, rtt_ms, _total_ms = quick_check_ip_timed(timeout=2)
            self.root.after(0, lambda m=rtt_ms, ip=cur_ip: self._record_pulse(m, ip or ''))
            known_ip = (self.ip_state or {}).get('ip')
            if cur_ip and known_ip and known_ip != '?' and cur_ip != known_ip:
                self.root.after(0, self.refresh_ip_async)
        threading.Thread(target=worker, daemon=True).start()
        self.root.after(10000, self._background_ip_watch)

    def _record_pulse(self, ms, ip=''):
        if ip and ms is None:
            self.latency_history.note_ip(ip)  # IP есть, тайминга нет — это не сбой, точку не ставим
        else:
            self.latency_history.add(ms if ip else None, ip)
        if hasattr(self, 'pulse_spark'):
            self.pulse_spark.set_history(self.latency_history)

    def refresh_ip_async(self, on_done=None):
        if self._ip_refreshing:
            return
        self._ip_refreshing = True
        self.shield_ring.set_center('…', THEME['muted'])
        self.vpn_lbl.config(text='Проверка IP, геолокации Google и нейросетей...', fg=THEME['fg_sec'])
        self.clean_lbl.config(text='Чистота IP и сплит-роутинг: проверяется...', fg=THEME['muted'])
        self.geo_tz_lbl.config(text='Часовой пояс VPN: определяется...', fg=THEME['muted'])
        for key, (title, pill) in self.service_badges.items():
            pill.set_state(text=f'{title} · …', dot_color=THEME['muted'], fg=THEME['muted'], fill='#0c0f15', border=THEME['border'], meta='')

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

        disp_ip = self._disp_ip(st['ip'])
        head = f"{st['ipinfo_country']} — {st['country_name']} ({st['city']})  ·  {disp_ip}  ·  {st['org']}"
        ring_cc = (st.get('ipinfo_country') or '?')[:3]
        if st['ok'] and st['clean_level'] == 'good':
            self.shield_ring.set_center(ring_cc, THEME['fg'])
            self.vpn_lbl.config(text=head, fg=THEME['fg'])
        elif st['ipinfo_country'] in BLOCKED_AI_COUNTRIES:
            self.shield_ring.set_center(ring_cc, THEME['bad'])
            self.vpn_lbl.config(text='БЛОКИРУЕМАЯ СТРАНА (ВКЛЮЧИТЕ VPN) · ' + head, fg=THEME['bad'])
        elif st['any_service_bad'] or st['clean_level'] == 'bad':
            self.shield_ring.set_center(ring_cc, THEME['bad'])
            self.vpn_lbl.config(text='ОПАСНО · ' + head, fg=THEME['bad'])
        else:
            self.shield_ring.set_center(ring_cc, THEME['warn'])
            self.vpn_lbl.config(text=head, fg='#fde68a')

        one_cur = st.get('g_one_currency', 'unknown')
        one_txt = f"{st['g_one']} ({one_cur})" if one_cur and one_cur != 'unknown' else st['g_one']
        gt_code = st.get('g_terms_code') or _short_terms_code(st.get('g_terms'))
        prefixes = []
        if st.get('split_routing'):
            prefixes.append('Сплит')
        if st.get('cf_warp'):
            prefixes.append('WARP')
        if st.get('geo_country_mismatch'):
            prefixes.append('Расхождение гео')
        if st.get('ipv6_leak'):
            prefixes.insert(0, 'УТЕЧКА IPv6')
        prefix_str = (' · '.join(prefixes) + ' · ') if prefixes else ''
        summary_line = (
            f"{prefix_str}База: {st['ipinfo_country']} ({st.get('ip_short_type', '?')})  ·  "
            f"Terms: {gt_code}  ·  One: {one_txt}  ·  YT: {st.get('yt_gl', '?')}  ·  "
            f"Search: {st.get('g_search_label', '?')}"
        )
        clean_fg = THEME['fg_sec']
        if st.get('g_region_level') == 'bad' or st.get('ipv6_leak'):
            clean_fg = THEME['bad']
        elif st.get('g_region_level') == 'warn' or st.get('g_search_level') == 'warn' or st.get('geo_country_mismatch'):
            clean_fg = THEME['warn']
        self.clean_lbl.config(text=summary_line, fg=clean_fg)

        g_warn = st.get('g_region_warning') or ''
        iana_txt = st.get('iana_tz') or 'не определён'
        if st.get('ipv6_leak'):
            self.geo_tz_lbl.config(
                text=(
                    f"⚠ Утечка IPv6: {st.get('ipv6_country') or '?'} мимо VPN (IPv4 = {st['ipinfo_country']})  ·  "
                    f"включите VPN Guard или выключите IPv6 у адаптера"
                ),
                fg=THEME['bad'],
                font=(f_ui, 8, 'bold'),
            )
        elif g_warn:
            self.geo_tz_lbl.config(
                text=f"⚠ {g_warn}",
                fg=THEME['bad'] if st.get('g_region_level') == 'bad' else THEME['warn'],
                font=(f_ui, 8, 'bold'),
            )
        elif st.get('geo_country_mismatch') and st.get('geo_mismatch_summary'):
            self.geo_tz_lbl.config(
                text=f"⚠ Расхождение гео-баз ({st['geo_mismatch_summary']})  ·  Пояс VPN: {iana_txt} → {st.get('win_tz') or '?'}",
                fg=THEME['warn'],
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
                ttfb = svc.get('ttfb_ms')
                pill.set_state(
                    text=lbl_txt,
                    dot_color=dot_colors.get(lv, THEME['muted']),
                    fg=fg_c, fill=fill_c, border=bd_c,
                    meta=f'{int(ttfb)}мс' if isinstance(ttfb, (int, float)) and ttfb > 0 else '',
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

        disp_ip = self._disp_ip(st['ip'])
        warp_note = f"ВКЛ ({st.get('cf_warp_raw')})" if st.get('cf_warp') else 'выкл'
        lines = [
            f'=== ЧИСТЫЙ ХРОМ v.{APP_VERSION} — СВОДКА ПО IP, GOOGLE И AI ===',
            f"{browser_name() + ':':<21}v.{chrome_ver}{chrome_upd_note}",
            f"Внешний IPv4:        {disp_ip}",
            f"Внешний IPv6:        {(self._disp_ip(st.get('ipv6_ip')) + ' (' + (st.get('ipv6_country') or '?') + ')' + (' — УТЕЧКА мимо VPN' if st.get('ipv6_leak') else '')) if st.get('ipv6_exposed') else 'не светится'}",
            f"База (консенсус):    {base_cc} — {st['country_name']} ({st['city']})",
            f"ASN / Организация:   {st.get('asn', '?')} | {st.get('org_name', st.get('org', '?'))}",
            f"Тип IP и чистота:    {icons.get(st['clean_level'], '')} {st['clean_label']}",
            f"  proxycheck.io:     риск={st['pc_risk']}/100, proxy={st['pc_proxy']}, тип={st['pc_type']}",
            f"  ipquery.io:        риск={st['iq_risk']}/100, флаги={', '.join(st['flags'])}",
            f"Cloudflare WARP:     {warp_note}",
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
        if st.get('ipv6_leak'):
            warnings.append(
                f"• Утечка IPv6: внешний IPv6 {self._disp_ip(st.get('ipv6_ip'))} ({st.get('ipv6_country')}) идёт мимо "
                f"IPv4-туннеля (IPv4 = {st['ipinfo_country']}). Chrome без прокси может открыть Google/AI по IPv6 "
                f"(Happy Eyeballs). VPN Guard и прокси профиля это перекрывают; иначе выключите IPv6 у сетевого адаптера."
            )
        if st.get('g_region_warning'):
            warnings.append(f"• {st['g_region_warning']}")
        if st.get('geo_mismatch') and st.get('geo_mismatch_summary'):
            warnings.append(
                f"• Расхождение гео-баз ({st['geo_mismatch_summary']}): у подсети устаревшая/спорная геолокация — "
                f"сервисы могут видеть разные страны."
            )
        if st.get('cf_warp'):
            warnings.append('• Активен Cloudflare WARP (warp=on/plus): возможны сплит-роутинг и частые капчи.')
        if st.get('hosting_hint') or st.get('vpn_hint'):
            warnings.append('• Тип сети определён эвристикой по названию провайдера (*), т.к. API чистоты не вернули явных флагов (возможен лимит HTTP 429).')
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
        OledButton(
            bar, text='Журнал', command=lambda: (win.destroy(), self.show_event_log_dialog()),
            variant='ghost', height=32, padx=10, bg_parent=THEME['bg']
        ).pack(side='left', padx=(6, 0))
        OledButton(bar, text='Закрыть', command=win.destroy, variant='ghost', height=32, padx=12, bg_parent=THEME['bg']).pack(side='right')
        win.bind('<Return>', lambda _e: win.destroy())
        win.bind('<Escape>', lambda _e: win.destroy())

    def show_event_log_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title('Журнал событий и анонимная диагностика')
        dlg.geometry('760x540')
        dlg.minsize(640, 440)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text='Журнал событий Хаба (email и имя пользователя Windows скрываются автоматически)',
            bg=THEME['bg'], fg=THEME['accent'], font=(self.fonts['ui'], 10, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 8))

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

        def reload_log():
            txt.config(state='normal')
            txt.delete('1.0', 'end')
            txt.insert('1.0', self.event_log.format_text(limit=120))
            txt.config(state='disabled')

        reload_log()

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_copy_anon():
            chrome_exe = find_chrome()
            chrome_ver = get_chrome_version(chrome_exe, {}) if chrome_exe else ''
            bundle = build_anonymous_support_report(
                APP_VERSION, chrome_ver, self._build_report_text(), self.event_log.format_text(limit=40)
            )
            self.root.clipboard_clear()
            self.root.clipboard_append(bundle)
            copy_btn.config(text='Скопировано (анонимно)!')
            dlg.after(1800, lambda: dlg.winfo_exists() and copy_btn.config(text='Копировать для чата (анонимно)'))

        def on_clear():
            self.event_log.clear()
            reload_log()

        copy_btn = OledButton(bar, text='Копировать для чата (анонимно)', command=on_copy_anon, variant='primary', height=32, padx=12, bg_parent=THEME['bg'])
        copy_btn.pack(side='left')
        OledButton(bar, text='Очистить', command=on_clear, variant='danger', height=32, padx=10, bg_parent=THEME['bg']).pack(side='left', padx=(8, 0))
        OledButton(bar, text='Закрыть', command=dlg.destroy, variant='ghost', height=32, padx=12, bg_parent=THEME['bg']).pack(side='right')
        dlg.bind('<Return>', lambda _e: dlg.destroy())
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def show_leak_audit_dialog(self):
        row = self._selected_profile()
        is_vault = bool(row and row.get('is_vault'))
        ud_dir = row['user_data_dir'] if is_vault else browser_user_data_dir()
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
                        f"Внешний IPv6:            {'[РИСК] ' + self._disp_ip(v6['ip']) + ' (' + v6['country'] + ', ' + v6['org'] + ')' if v6['exposed'] else '[OK] Не светится'}",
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
        dlg.bind('<Return>', lambda _e: run_check())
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
            self.seasonal_var.set(seasonal_theme_enabled(self.cfg))
            self._apply_seasonal_theme()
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

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Бэкап профиля — {target['dir']}")
        dlg.geometry('520x235')
        dlg.minsize(460, 215)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        tk.Label(
            dlg, text=f"Архивировать профиль «{target['name']}» ({target['email']})",
            bg=THEME['bg'], fg=THEME['accent'], font=(self.fonts['ui'], 10, 'bold'), anchor='w'
        ).pack(fill='x', padx=16, pady=(14, 6))
        tk.Label(
            dlg,
            text='Тяжёлые кэши (Cache, Code Cache, GPUCache) пропускаются автоматически.\n'
                 'Закладки, куки, пароли, настройки и метки сохраняются.',
            bg=THEME['bg'], fg=THEME['muted'], font=(self.fonts['ui'], 8), anchor='w', justify='left'
        ).pack(fill='x', padx=16, pady=(0, 10))

        encrypt_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            dlg,
            text='Зашифровать (только для этого пользователя Windows)',
            variable=encrypt_var, bg=THEME['bg'], fg=THEME['good'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff',
            font=(self.fonts['ui'], 9, 'bold'), anchor='w',
        ).pack(fill='x', padx=16, pady=(0, 14))

        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(fill='x', padx=16, pady=(0, 14))

        def on_backup():
            do_enc = bool(encrypt_var.get())
            dlg.destroy()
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
                res = backup_profile_to_zip(
                    target, meta, dest,
                    chrome_user_data_dir=browser_user_data_dir(),
                    app_version=APP_VERSION,
                    encrypt=do_enc,
                )
                enc_note = f"\nЗашифровано (DPAPI): {res.get('files_encrypted', 0)} чувств. файлов" if res.get('encrypted') else '\nШифрование: выключено'
                messagebox.showinfo(
                    'Бэкап создан',
                    f"Профиль «{target['name']}» сохранён в архив:\n{dest}\n\n"
                    f"Файлов: {res['files_added']} (пропущено кэшей/lock: {res['files_skipped']})"
                    f"{enc_note}\nРазмер: {res['size_mb']:.2f} МБ",
                )
            except Exception as e:
                messagebox.showerror('Ошибка бэкапа', str(e))

        OledButton(bar, text='Сохранить ZIP-бэкап...', command=on_backup, variant='primary', height=32, padx=14, bg_parent=THEME['bg']).pack(side='left')
        OledButton(bar, text='Отмена', command=dlg.destroy, variant='ghost', height=32, padx=14, bg_parent=THEME['bg']).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_backup())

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
        OledButton(
            bar, text='Открыть чат в Telegram', command=self.open_telegram_chat, variant='accent_soft', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Закрыть', command=win.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        win.bind('<Return>', lambda _e: win.destroy())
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

        upd_btn = OledButton(
            bar, text='Скачать и установить', command=start_update, variant='emerald', height=32, padx=12,
        )
        upd_btn.pack(side='left')
        close_btn = OledButton(
            bar, text='Позже', command=dlg.destroy, variant='secondary', height=32, padx=12,
        )
        close_btn.pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def _disp_ip(self, ip):
        """IP для показа в окнах Хаба: маскируется, если включено «Скрывать IP в интерфейсе»."""
        ip = ip or '?'
        try:
            masked = bool(self.mask_ip_var.get())
        except Exception:
            masked = False
        return mask_ip_address(ip) if masked else ip

    def _confirm_ip_if_bad(self, st=None, proxy_geo=None):
        state = st if st is not None else self.ip_state
        proxy_blocked = bool(proxy_geo and (proxy_geo.get('country') or '').upper() in BLOCKED_AI_COUNTRIES)
        if proxy_geo:
            p_cc = (proxy_geo.get('country') or '?').upper()
            p_name = get_country_display_name(p_cc)
            p_city = (proxy_geo.get('city') or '').strip()
            city_part = f", {p_city}" if p_city else ''
            proxy_line = f"IP прокси профиля: {self._disp_ip(proxy_geo.get('ip'))} ({p_cc} — {p_name}{city_part})"
            if proxy_blocked:
                return messagebox.askyesno(
                    'Проверка прокси профиля',
                    f"Прокси профиля выходит через блокируемую страну:\n\n"
                    f"{proxy_line}\n\n"
                    f"Нейросети (Google AI, ChatGPT, Claude и др.) в этой стране ограничены.\n"
                    f"Всё равно запустить браузер?",
                    default='no',
                )
            if state and not state['ok']:
                svc_lines = '\n'.join(
                    f"• {s['name']}: {s['short']} ({s.get('ttfb_ms', 0)} ms)" for s in state['services']
                )
                return messagebox.askyesno(
                    'Проверка прокси и системной сети',
                    f"Запуск идёт через прокси профиля:\n{proxy_line}\n\n"
                    f"Справка по системной сети ({self._disp_ip(state['ip'])} — {state['ipinfo_country']}):\n"
                    f"{svc_lines}\n\n"
                    f"Продолжить запуск через прокси профиля?"
                )
            return True
        if state and not state['ok']:
            svc_lines = '\n'.join(
                f"• {s['name']}: {s['short']} ({s.get('ttfb_ms', 0)} ms)" for s in state['services']
            )
            cur = state.get('g_one_currency', 'unknown')
            one_txt = f"{state['g_one']} ({cur})" if cur and cur != 'unknown' else state['g_one']
            warn_line = f"\n⚠ {state['g_region_warning']}\n" if state.get('g_region_warning') else ''
            if state.get('ipv6_leak'):
                warn_line += (
                    f"\n⚠ Утечка IPv6: {state.get('ipv6_country') or '?'} мимо VPN "
                    f"(включите VPN Guard или выключите IPv6 у адаптера)\n"
                )
            return messagebox.askyesno(
                'Проверка IP и нейронок',
                f"Сейчас есть замечания по IP или доступности нейронок:\n\n"
                f"IP: {self._disp_ip(state['ip'])} ({state['ipinfo_country']} — {state['country_name']}, {state['city']})\n"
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

    def _resolve_profile_proxy_for_check(self, row):
        if row:
            try:
                custom = self._profile_proxy_endpoint(row)
            except (ValueError, OSError):
                custom = ''
            if custom:
                return custom, True
        if self.vpn_guard_var.get() and self.vpn_gateway and self.vpn_gateway.is_running:
            return self.vpn_gateway.proxy_url, False
        sys_px = self._pinned_system_proxy()
        if sys_px:
            return sys_px, True
        return '', False

    def _pinned_system_proxy(self):
        """L1: системный прокси Windows (v2rayN / Clash / Hiddify без TUN) для явного --proxy-server.

        Закреплённый прокси не даёт открытому Chrome молча уйти на прямой IP, когда VPN-клиент
        выключает системный прокси (fail-closed: ERR_PROXY_CONNECTION_FAILED). '' — если VPN Guard
        сам поднимет шлюз по TUN-адаптеру, системный прокси выключен или задан PAC-скриптом."""
        try:
            if self.vpn_guard_var.get() and (
                (self.vpn_gateway and self.vpn_gateway.is_running) or get_best_vpn_adapter()
            ):
                return ''
            return parse_windows_proxy_settings(read_windows_system_proxy())
        except Exception:
            return ''

    def _prepare_fresh_ip_then(self, callback, proxy='', is_custom_proxy=False):
        if self._launching:
            return
        self._launching = True
        self._set_launch_buttons_state(False)
        px = (proxy or '').strip()
        snap_ip_state = self.ip_state

        def worker():
            if px and is_custom_proxy:
                proxy_geo = check_proxy_geo(px, timeout=4)
                cur_ip = proxy_geo['ip'] if proxy_geo else None
                need_full = (
                    snap_ip_state is None
                    or not snap_ip_state.get('ip')
                    or snap_ip_state.get('ip') == '?'
                )
                fresh_st = check_ip_and_ai_services() if need_full else snap_ip_state
                effective_ip = cur_ip or ''
            else:
                proxy_geo = None
                cur_ip, _ = quick_check_ip(timeout=2, proxy=px)
                need_full = (
                    snap_ip_state is None
                    or not snap_ip_state.get('ip')
                    or snap_ip_state.get('ip') == '?'
                    or (not px and cur_ip and cur_ip != snap_ip_state.get('ip'))
                )
                fresh_st = check_ip_and_ai_services() if need_full else snap_ip_state
                effective_ip = cur_ip if px else (cur_ip or (fresh_st.get('ip') if fresh_st else ''))

            def finish():
                self._launching = False
                self._set_launch_buttons_state(True)
                if need_full and fresh_st:
                    self._apply_ip_state(fresh_st)
                callback(fresh_st, effective_ip, proxy_geo)

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _spawn_watcher(
        self, mode, orig_tz, reg, chrome_exe, clean_dir, chrome_args, expected_ip,
        orig_geoid=None, target_geoid=None, watch_dir_token='', proxy='', expected_country=''
    ):
        write_watcher()
        token = watch_dir_token or 'AI_Isolated_Session'
        # Каждый Сейф/изолированная сессия получает СВОЙ lock: пояс/GeoID возвращаются,
        # только когда закрыт последний браузер Хаба (glob-шаблон проверяется в момент выхода).
        pid_peers = [pid_lock_glob(), LOCK_PID, LEGACY_LOCK_PID]
        # Пояс/GeoID возвращаются только когда закрыт последний браузер Хаба (Chrome, Edge, Brave, Сейфы)
        peer_locks = all_lock_paths() + [LEGACY_LOCK_ALL] + pid_peers
        if mode == 'all':
            my_lock = lock_all_path()
        else:
            my_lock = make_pid_lock_path(token)
        exp_cc = (expected_country or (self.ip_state or {}).get('ipinfo_country') or reg['country'] or '').strip().upper()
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
            'watch_dir_token': token,
            'chrome_args': chrome_args,
            'proxy': proxy or '',
            'region': (reg.get('country') or '').strip().upper(),
            'kill_switch': bool(self.kill_switch_var.get()),
            'expected_ip': expected_ip if _valid_ip_str(expected_ip) else '',
            'expected_country': exp_cc,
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

    def launch_selected(self, row=None):
        row = row or self._selected_profile()
        if not row:
            return
        px, is_custom = self._resolve_profile_proxy_for_check(row)
        self._prepare_fresh_ip_then(
            lambda st, cur_ip, proxy_geo: self._do_launch_selected(row, st, cur_ip, proxy_geo=proxy_geo),
            proxy=px, is_custom_proxy=is_custom,
        )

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

    def _do_launch_selected(self, row, st, cur_ip, start_url=None, proxy_geo=None):
        is_vault = bool(row.get('is_vault'))
        prof_meta = self._get_profile_meta(row['dir'])
        try:
            # Повторная нормализация (fail-closed): невалидный прокси из импорта/старого конфига
            # Chrome проигнорировал бы и молча пошёл в сеть напрямую с реальным IP.
            # Прокси с паролем -> адрес локального форвардера (пароль не попадает в командную строку).
            custom_proxy = self._profile_proxy_endpoint(row)
        except (ValueError, OSError) as e:
            messagebox.showerror(
                'Прокси профиля',
                f"У профиля «{row['name']}» не удалось подготовить прокси:\n{prof_meta.get('proxy_url')}\n\n{e}\n\n"
                f"Запуск отменён, чтобы не открыть профиль с реальным IP. Исправьте прокси в «Метка / прокси»."
            )
            return

        sys_proxy = '' if custom_proxy else self._pinned_system_proxy()
        active_proxy_geo = proxy_geo if (custom_proxy or sys_proxy) else None
        if custom_proxy and active_proxy_geo is None:
            if not messagebox.askyesno(
                'Прокси профиля не отвечает',
                'Прокси профиля не отвечает, регион определить нельзя. Открыть всё равно?',
                default='no',
            ):
                return

        if not self._confirm_ip_if_bad(st, proxy_geo=active_proxy_geo):
            return
        chrome_exe = find_chrome(self._row_browser(row))
        if not chrome_exe:
            messagebox.showerror('Ошибка', f'{browser_name(self._row_browser(row))} не найден на этом компьютере.')
            return

        reg, _ = self._resolve_target_region(st, proxy_geo=active_proxy_geo)
        if not self._confirm_bound_country(row, reg):
            return
        gw = None if (custom_proxy or sys_proxy) else self._ensure_vpn_gateway()
        effective_proxy = custom_proxy or sys_proxy or (gw.proxy_url if (gw and gw.is_running) else '')
        use_proxy = bool(effective_proxy)
        expected_country = (
            (active_proxy_geo.get('country') if active_proxy_geo else '')
            or (st or {}).get('ipinfo_country')
            or reg['country']
        )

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
            args.extend(build_proxy_launch_args(effective_proxy))
        if start_url:
            args.append(start_url)
        proxy_tag = (
            f"custom:{active_proxy_geo['country']}" if (custom_proxy and active_proxy_geo)
            else ('custom' if custom_proxy else ('system' if sys_proxy else ('vpn_guard' if use_proxy else 'direct')))
        )
        self.event_log.record(
            'launch',
            f"Запуск {'Сейфа' if is_vault else row['dir']} (регион={reg['country']}, proxy={proxy_tag})",
            level='good',
        )

        if is_vault:
            vault_token = row.get('vault_id') or row['dir']
            same_vault = [m for m in read_active_pid_locks() if m.get('token') == vault_token]
            conflict_reason = launch_conflict(same_vault[0], effective_proxy, reg['country']) if same_vault else ''
            if conflict_reason:
                if not self._confirm_proxy_restart(row, same_vault[0], effective_proxy, reg['country'], reason=conflict_reason):
                    return
                self._run_kill_async(
                    lambda: kill_pids(get_running_chrome_pids(exclude_iso=False, match_token=vault_token, exe_name=self._row_exe_name(row))),
                    lambda: self._finish_launch_vault(row, reg, chrome_exe, args, cur_ip, vault_token, effective_proxy, expected_country=expected_country),
                )
                return
            self._finish_launch_vault(row, reg, chrome_exe, args, cur_ip, vault_token, effective_proxy, expected_country=expected_country)
            return

        active_meta = read_lock_info(lock_all_path())
        if active_meta:
            active_ip = active_meta.get('expected_ip') or ''
            if self.kill_switch_var.get() and active_ip and cur_ip and cur_ip != active_ip:
                def on_ks_killed():
                    self.restore_home_tz()
                    messagebox.showwarning(
                        'IP изменился',
                        f'IP сменился ({active_ip} → {cur_ip}).\n'
                        f'Предыдущий Chrome закрыт для защиты. Нажмите «Открыть профиль» ещё раз для запуска под новым регионом.'
                    )
                self._run_kill_async(kill_all_chrome_processes, on_ks_killed)
                return
            conflict_reason = launch_conflict(active_meta, effective_proxy, reg['country'])
            if not conflict_reason:
                subprocess.Popen([chrome_exe] + args)
                return
            # Chrome уже открыт Хабом с ДРУГИМ прокси или регионом: новые флаги будут проигнорированы,
            # и профиль молча унаследует чужой прокси/язык/гео. Только полный перезапуск.
            if not self._confirm_proxy_restart(row, active_meta, effective_proxy, reg['country'], reason=conflict_reason):
                return
            def after_conflict_kill():
                self._set_launch_buttons_state(False)
                self._relaunch_when_lock_free(
                    lock_all_path(), lambda: self._do_launch_selected(row, st, cur_ip, start_url=start_url, proxy_geo=active_proxy_geo)
                )
            self._run_kill_async(lambda: kill_pids(get_running_chrome_pids(exclude_iso=True)), after_conflict_kill)
            return

        running = get_running_chrome_pids(exclude_iso=True)
        if running:
            if not messagebox.askyesno(
                'Перезапуск Chrome',
                f"Обычный Chrome сейчас запущен (возможно без флагов региона {reg['country']} — {reg['name']}).\n"
                f"Закрыть его и открыть выбранный профиль в чистом режиме?"
            ):
                return
            self._run_kill_async(
                lambda: kill_pids(running),
                lambda: self._finish_launch_regular(reg, chrome_exe, args, cur_ip, effective_proxy, expected_country=expected_country),
            )
            return

        self._finish_launch_regular(reg, chrome_exe, args, cur_ip, effective_proxy, expected_country=expected_country)

    def _run_kill_async(self, kill_fn, on_done):
        """Выполняет kill_pids/kill_all_chrome_processes в фоновом потоке без зависания GUI."""
        self._set_launch_buttons_state(False)

        def worker():
            try:
                kill_fn()
            finally:
                def finish():
                    self._set_launch_buttons_state(True)
                    if on_done:
                        on_done()
                try:
                    self.root.after(0, finish)
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _finish_launch_vault(self, row, reg, chrome_exe, args, cur_ip, vault_token, effective_proxy, expected_country=''):
        orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
        harden_user_data(
            chrome_exe, row['user_data_dir'], target_profile='Default',
            region=reg, doh_enabled=bool(self.doh_var.get()),
        )
        self._spawn_watcher(
            'pid', orig_tz, reg, chrome_exe, '', args, cur_ip,
            orig_geoid=orig_geo, target_geoid=target_geo, watch_dir_token=vault_token,
            proxy=effective_proxy, expected_country=expected_country,
        )
        self.root.after(1000, self.refresh_tz_label)
        self._refresh_protection_layers()

    def _finish_launch_regular(self, reg, chrome_exe, args, cur_ip, effective_proxy, expected_country=''):
        orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
        harden_user_data(chrome_exe, browser_user_data_dir(), region=reg, doh_enabled=bool(self.doh_var.get()))
        self._spawn_watcher(
            'all', orig_tz, reg, chrome_exe, '', args, cur_ip,
            orig_geoid=orig_geo, target_geoid=target_geo, proxy=effective_proxy,
            expected_country=expected_country,
        )
        self.root.after(1000, self.refresh_tz_label)
        self._refresh_protection_layers()

    def _relaunch_when_lock_free(self, lock_path, callback, timeout_s=15.0):
        deadline = time.time() + timeout_s

        def poll():
            if lock_alive(lock_path) and time.time() < deadline:
                self.root.after(300, poll)
                return
            self._set_launch_buttons_state(True)
            if lock_alive(lock_path):
                messagebox.showwarning(
                    'Перезапуск Chrome',
                    'Предыдущий Chrome ещё завершается. Подождите несколько секунд и нажмите «Открыть профиль» ещё раз.'
                )
                return
            callback()

        self.root.after(300, poll)

    def _confirm_proxy_restart(self, row, active_meta, new_proxy, new_region='', reason='proxy'):
        if reason == 'region':
            old_reg = active_meta.get('region') if 'region' in active_meta else ''
            old_txt = f"{old_reg} ({get_country_display_name(old_reg)})" if old_reg else 'неизвестно (запущен старой версией Хаба)'
            new_cc = (new_region or '').strip().upper()
            new_txt = f"{new_cc} ({get_country_display_name(new_cc)})" if new_cc else 'неизвестно'
            return messagebox.askyesno(
                'Chrome уже открыт с другим регионом',
                f"Chrome уже запущен Хабом под регионом: {old_txt}.\n"
                f"Для профиля «{row['name']}» сейчас выбран регион: {new_txt}.\n\n"
                f"Флаги языка и локали Chrome действуют на ВЕСЬ процесс браузера: если открыть профиль сейчас, "
                f"он унаследует старый регион и часовой пояс.\n\n"
                f"Закрыть открытые окна этого Chrome и перезапустить под регионом {new_txt}?"
            )

        def _fmt(px):
            return px or 'напрямую (без прокси)'
        old_px = active_meta.get('proxy') if 'proxy' in active_meta else 'неизвестно (запущен старой версией Хаба)'
        return messagebox.askyesno(
            'Chrome уже открыт с другим прокси',
            f"Chrome уже запущен Хабом через: {_fmt(old_px)}.\n"
            f"Профилю «{row['name']}» нужен: {_fmt(new_proxy)}.\n\n"
            f"Прокси Chrome действует на ВЕСЬ процесс браузера: если открыть профиль сейчас, он пойдёт "
            f"через чужой прокси (возможна утечка реального IP или смена страны аккаунта).\n\n"
            f"Закрыть открытые окна этого Chrome и перезапустить с правильным прокси?"
        )

    def launch_isolated(self):
        px, is_custom = self._resolve_profile_proxy_for_check(None)
        self._prepare_fresh_ip_then(
            lambda st, cur_ip, _proxy_geo: self._do_launch_isolated(st, cur_ip),
            proxy=px, is_custom_proxy=is_custom,
        )

    def _do_launch_isolated(self, st, cur_ip):
        if not self._confirm_ip_if_bad(st):
            return
        chrome_exe = find_chrome()
        if not chrome_exe:
            messagebox.showerror('Ошибка', f'{browser_name()} не найден на этом компьютере.')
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
            args.extend(build_proxy_launch_args(gw.proxy_url))
        args.append('https://one.google.com/about/google-ai-plans/')
        self._spawn_watcher(
            'pid', orig_tz, reg, chrome_exe, ISO_DIR, args, cur_ip,
            orig_geoid=orig_geo, target_geoid=target_geo, watch_dir_token='AI_Isolated_Session',
            proxy=gw.proxy_url if use_proxy else '',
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

        ok_btn = OledButton(
            bar, text=confirm_label, command=on_confirm, variant='danger', height=32, padx=12,
        )
        ok_btn.config(state='disabled')
        ok_btn.pack(side='left')

        OledButton(
            bar, text='Отмена', command=on_cancel, variant='secondary', height=32, padx=12,
        ).pack(side='right')

        dlg.bind('<Return>', lambda _e: on_confirm())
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
        running = get_running_chrome_pids(match_token=vault_tok, exe_name=self._row_exe_name(row)) if is_vault else get_running_chrome_pids(exclude_iso=True)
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
                pids = get_running_chrome_pids(match_token=vault_tok, exe_name=self._row_exe_name(row)) if is_vault else get_running_chrome_pids(exclude_iso=True)
                if pids:
                    kill_pids(pids)
                if is_vault:
                    pdir = os.path.join(row['user_data_dir'], 'Default')
                    removed, failed = clean_profile_dir(pdir, mode=mode)
                    chrome_exe = find_chrome(self._row_browser(row))
                    harden_user_data(chrome_exe, row['user_data_dir'], target_profile='Default', region=reg)
                else:
                    pdir = os.path.join(browser_user_data_dir(), row['dir'])
                    removed, failed = clean_profile_dir(pdir, mode=mode)
                    chrome_exe = find_chrome()
                    harden_user_data(chrome_exe, browser_user_data_dir(), target_profile=row['dir'], region=reg)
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
        dirs = list_profile_dirs(browser_user_data_dir())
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
                    r, f = clean_profile_dir(os.path.join(browser_user_data_dir(), dname), mode=mode)
                    total_removed += r
                    total_failed += f
                    cleaned_count += 1
                chrome_exe = find_chrome()
                harden_user_data(chrome_exe, browser_user_data_dir(), target_profile=None, region=reg)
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


def _parse_cli_profile(argv=None):
    """--profile <ключ> (ярлык профиля на Рабочем столе); невалидный ключ игнорируется."""
    args = list(sys.argv[1:] if argv is None else argv)
    val = ''
    for i, a in enumerate(args):
        if a == '--profile' and i + 1 < len(args):
            val = args[i + 1].strip()
            break
        if a.startswith('--profile='):
            val = a.split('=', 1)[1].strip()
            break
    return val if is_valid_profile_key(val) else ''


def _parse_cli_flags(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    return {
        'open_url': _parse_cli_open_url(args),
        'profile': _parse_cli_profile(args),
        'startup': ('--startup' in args),
    }


if __name__ == '__main__':
    cli = _parse_cli_flags()
    guard = SingleInstanceGuard()
    if not guard.acquire():
        write_ipc_signal(IPC_SIGNAL_PATH, {'action': 'show', 'url': cli['open_url'], 'profile': cli['profile']})
        activate_existing_window('Чистый хром')
        sys.exit(0)
    try:
        enable_hidpi()
        root = tk.Tk()
        HubApp(
            root, pending_url=cli['open_url'], start_hidden=cli['startup'], single_instance=guard,
            pending_profile=cli['profile'],
        )
        root.mainloop()
    finally:
        guard.release()
