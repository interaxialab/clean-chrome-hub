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
- `core/kill_switch.py`    — логика Kill-Switch (встраивается в watcher)
- `core/ai_guard.py`       — Win32-сторож настольных AI-программ
- `core/privacy_shield.py` — read-only аудит утечек и обратимый HKCU user-щит (без UAC)
- `core/vault_trash.py`    — изолированные Сейфы и обратимая 30-дневная Корзина
- `core/backup_manager.py` — 1-клик экспорт/импорт настроек (.json) и бэкап профилей (.zip)
- `core/ui_oled.py`        — минималистичная дизайн-система Obsidian True OLED (HiDPI), кольцо защиты и пульс сети
- `core/ui_seasonal.py`    — новогодняя тема: снег поверх окна (до SEASONAL_THEME_END_DATE)
- `core/browsers.py`       — Chrome / Edge / Brave: exe, User Data, блокировки (V15-8)
- `core/account_wizard.py` — готовность к регистрации Google-аккаунта под регион VPN (REG-1)
- `core/auth_proxy.py`     — локальный форвардер прокси с логином/паролем (V15-2)

Окно Хаба (V15-1) собрано из миксинов поверх общего пространства имён `core/hub_env.py`:
- `core/ui_hub_main.py`    — HubMainUIMixin: построение главного окна, меню, статус IP, слои защиты
- `core/ui_dialogs.py`     — HubDialogsMixin: модальные окна (метки, аудит, Корзина, бэкапы, справка)
- `core/hub_launch.py`     — HubLaunchMixin: запуск профилей/Сейфов, watcher, очистка
- `core/guide_content.py`  — текст встроенного руководства
"""

import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

# Реэкспорт всех публичных констант и функций из core/ (100% обратная совместимость)
from core.hub_env import *  # noqa: E402,F401,F403
from core.hub_launch import HubLaunchMixin  # noqa: E402
from core.ui_dialogs import HubDialogsMixin  # noqa: E402
from core.ui_hub_main import HubMainUIMixin  # noqa: E402

APP_DIR = os.path.dirname(os.path.abspath(__file__))


class HubApp(HubLaunchMixin, HubDialogsMixin, HubMainUIMixin):
    def __init__(self, root, pending_url=None, start_hidden=False, single_instance=None, pending_profile=None):
        self.root = root
        self._single_instance = single_instance
        self.root.title(f'Чистый хром v.{APP_VERSION}')
        self.root.geometry('980x740')
        self.root.minsize(880, 620)
        self.root.configure(bg=THEME['bg'])
        self.fonts = resolve_fonts(self.root)
        apply_oled_titlebar(self.root)

        self.root.report_callback_exception = self._on_ui_error

        cfg_report = {}
        self.cfg = load_app_config(report=cfg_report)
        # #23: окна Хаба можно скрыть от скриншотов, записи экрана и демонстрации в звонках
        set_capture_exclusion_default(self.cfg.get('exclude_from_capture', False))
        self.event_log = EventLog(EVENT_LOG_PATH)
        # V15-8: активный браузер (Chrome / Edge / Brave); если выбранный не установлен — Chrome
        want_browser = set_active_browser(self.cfg.get('browser_flavor'))
        if not find_browser_exe(want_browser) and find_browser_exe('chrome'):
            set_active_browser('chrome')
        self.event_log.record('hub', f'Старт Хаба v.{APP_VERSION}')
        if cfg_report.get('problem'):
            self._report_config_problem(cfg_report['problem'])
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
        self._ks_state = 'idle'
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
        self.capture_exclude_var = tk.BooleanVar(value=bool(self.cfg.get('exclude_from_capture', False)))
        self.auto_update_var = tk.BooleanVar(value=bool(self.cfg.get('auto_update_check', True)))
        self._last_update_check_ts = 0.0
        self.autostart_var = tk.BooleanVar(value=bool(get_autostart_status().get('enabled', False)))
        # Новогодняя тема: переключатель в «Опции ▾», сама гаснет с SEASONAL_THEME_END_DATE
        self.seasonal_var = tk.BooleanVar(value=seasonal_theme_enabled(self.cfg))
        self.latency_history = LatencyHistory(maxlen=20)
        self._layer_levels = {}
        self.snow = None
        self.search_var = tk.StringVar()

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
        # После _build_ui: подсказка в поле поиска пишется раньше, чем появляется список
        self.search_var.trace_add('write', lambda *_: self.refresh_list())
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
        if self.capture_exclude_var.get():
            self.root.after(300, lambda: self._apply_capture_exclusion_all(True, report=False))
        if self.auto_update_var.get():
            self.root.after(200, lambda: self.check_updates_async(silent=True))
        self.root.after(UPDATE_TICK_MS, self._periodic_update_tick)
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

    _last_ui_error = ('', 0.0)

    def _on_ui_error(self, exc_type, exc, tb):
        """Любая необработанная ошибка окна: в журнал и на экран (pythonw её иначе никуда не выводит)."""
        while tb and tb.tb_next:
            tb = tb.tb_next
        where = f'{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}' if tb else '?'
        text = f'{exc_type.__name__}: {exc} ({where})'
        prev, ts = self._last_ui_error
        if text == prev and time.monotonic() - ts < 60:
            return  # повторяющийся таймер не должен засыпать окнами
        self._last_ui_error = (text, time.monotonic())
        self.event_log.record('error', text, level='bad')
        if issubclass(exc_type, tk.TclError):
            return  # обычно обращение к уже закрытому окну: журнала достаточно
        messagebox.showerror('Ошибка Хаба', f'Действие не выполнено:\n{text}\n\nПодробности — в журнале событий.')

    _cfg_save_failed = False

    def _save_cfg(self):
        """Сохраняет настройки; о первой подряд неудаче сообщает, а не молчит."""
        ok = save_app_config(self.cfg)
        if not ok and not self._cfg_save_failed:
            self.event_log.record('config', 'Не удалось сохранить настройки', level='bad')
            self.root.after(0, lambda: self._show_alert_banner(
                'Не удалось сохранить настройки: изменения пропадут после перезапуска. Проверьте место на диске.'
            ))
        self._cfg_save_failed = not ok
        return ok

    def _report_config_problem(self, problem):
        """config.json не прочитался: говорим, что именно потеряно, до того как пользователь откроет профиль."""
        if problem == 'restored':
            self._save_cfg()
            log = 'Файл настроек повреждён — восстановлен из копии'
            text = ('Файл настроек был повреждён, Хаб восстановил его из последней копии.\n\n'
                    'Самое последнее изменение могло потеряться — проверьте прокси и метки профилей.')
        else:
            log = 'Файл настроек повреждён, копии нет — настройки сброшены'
            text = ('Файл настроек повреждён, а копии нет. Настройки сброшены, прокси и метки профилей пропали.\n\n'
                    'Не открывайте профили со своим прокси, пока не укажете его заново: они пойдут без него.\n\n'
                    'Повреждённый файл сохранён рядом как config.json.corrupt.')
        self.event_log.record('config', log, level='warn')
        self.root.after(700, lambda: messagebox.showwarning('Настройки Хаба', text))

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
            self._save_cfg()

    def _get_home_geoid(self):
        if self.cfg.get('home_geoid'):
            return self.cfg['home_geoid']
        geo = get_user_geoid()
        if geo and not any_watcher_alive():
            self.cfg['home_geoid'] = geo
            self._save_cfg()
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
            self._save_cfg()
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
        self._save_cfg()
        self._update_region_ui()
        self._refresh_protection_layers()
        if self.ip_state:
            self._apply_ip_state(self.ip_state)

    def _on_capture_exclusion_toggled(self):
        want = bool(self.capture_exclude_var.get())
        self.cfg['exclude_from_capture'] = want
        self._save_cfg()
        set_capture_exclusion_default(want)
        self._apply_capture_exclusion_all(want, report=True)

    def _apply_capture_exclusion_all(self, enabled, report=False):
        """#23: WDA_EXCLUDEFROMCAPTURE для главного окна и всех открытых диалогов Хаба."""
        wins = [self.root] + [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
        failed_code = None
        for w in wins:
            ok, code = apply_capture_exclusion(w, enabled)
            if not ok and failed_code is None:
                failed_code = code
        if failed_code is None:
            self.event_log.record(
                'hub', 'Окна Хаба скрыты от записи экрана' if enabled else 'Окна Хаба снова видны при записи экрана'
            )
            return True
        self.event_log.record(
            'hub', f'Скрытие окна от записи экрана не поддерживается этой Windows (код {failed_code})', level='warn'
        )
        if report and enabled:
            messagebox.showwarning(
                'Скрытие от записи экрана',
                'Windows не дала исключить окно из захвата экрана.\n'
                'Нужна Windows 10 версии 2004 (май 2020) или новее.\n\n'
                'Пока что используйте «Скрывать IP в интерфейсе».',
            )
        return False

    def _on_auto_update_toggled(self):
        self.cfg['auto_update_check'] = bool(self.auto_update_var.get())
        self._save_cfg()

    def _periodic_update_tick(self):
        """#24: пока Хаб живёт в трее, тихо проверяет релизы GitHub раз в 8 часов."""
        try:
            if update_check_due(self.auto_update_var.get(), self._last_update_check_ts, time.monotonic()):
                self.check_updates_async(silent=True)
        finally:
            self.root.after(UPDATE_TICK_MS, self._periodic_update_tick)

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
            self._save_cfg()
        else:
            self.seasonal_var.set(False)
        self._apply_seasonal_theme()

    def _popup_under_widget(self, widget, menu):
        try:
            x = widget.winfo_rootx()
            y = widget.winfo_rooty() + widget.winfo_height() + 4
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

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
        self._save_cfg()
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
            ('Выход', lambda: self.root.after(0, self._exit_from_tray)),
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
    _KS_BLIND_TEXT = (
        'Kill-Switch не видит IP и не заметит обрыв VPN. '
        'Проверьте VPN, при сомнении закройте браузер.'
    )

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
            self._save_cfg()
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
        self._save_cfg()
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
        if self._browser_needs_hub():
            self.hide_to_tray()
            self._tray_notify(
                'Хаб свёрнут в трей', 'Через него идёт прокси открытого профиля. Выйти можно из меню в трее.', 'info')
            return
        self.exit_app()

    def _browser_needs_hub(self):
        """Открытый браузер ходит в сеть через Хаб: форвардер прокси с паролем или шлюз VPN Guard."""
        forwarders = [f for f, _sig in (getattr(self, '_auth_forwarders', None) or {}).values() if f.is_running]
        gateway = self.vpn_gateway and self.vpn_gateway.is_running
        return bool(forwarders or gateway) and any_watcher_alive()

    def _exit_from_tray(self):
        if self._browser_needs_hub() and not messagebox.askyesno(
            'Выход из Хаба',
            'Открытый браузер ходит в сеть через Хаб. После выхода страницы в нём перестанут загружаться.\n\nВыйти?',
            default='no',
        ):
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
        adapter = bool(get_best_vpn_adapter())
        cc = ((self.ip_state or {}).get('ipinfo_country') or '').upper()
        if cc in BLOCKED_AI_COUNTRIES:
            return False
        # Старому IP верим, только пока его подтверждают проверки и туннель, при котором он получен, на месте
        confirmed = not self._ip_misses and (adapter or not self._ip_had_adapter)
        if cc and cc != '?' and confirmed:
            return True
        return adapter

    _ip_misses = 0
    _ip_had_adapter = False
    _ip_aliases = None
    _IP_ALIAS_TTL_S = 600

    def _note_new_ip_state(self, st):
        """Вызывается при каждом новом результате полной проверки IP."""
        if st.get('ip') != (self.ip_state or {}).get('ip'):
            self._ip_aliases = {}
        self._ip_misses = 0
        self._ip_had_adapter = bool(get_best_vpn_adapter())

    def _is_known_ip(self, ip):
        """IP совпадает с проверенным или это второй выход той же сети (сплит-роутинг)."""
        seen = (self._ip_aliases or {}).get(ip)
        return ip == (self.ip_state or {}).get('ip') or (
            seen is not None and time.monotonic() - seen < self._IP_ALIAS_TTL_S)

    def _refresh_after_ip_change(self, new_ip):
        def on_done(st):
            # Узлы видят разные IP даже после полной проверки: это сплит-роутинг, а не смена VPN.
            # Запоминаем второй адрес, иначе полная проверка (более 20 запросов) шла бы каждые 10 секунд
            if st.get('ip') not in (None, '', '?', new_ip):
                self._ip_aliases = {**(self._ip_aliases or {}), new_ip: time.monotonic()}
        self.refresh_ip_async(on_done=on_done)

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
                "Защита настольных AI-программ включена.\n\n"
                "Уже открытые процессы НЕ закрыты, чтобы не потерять данные:\n• " + '\n• '.join(pre)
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
        self._sync_kill_switch_state()
        self._refresh_protection_layers()
        self.root.after(5000, self._poll_vpn_adapter)

    def _sync_kill_switch_state(self):
        """Читает реальное состояние слежения из watcher и сообщает, когда Kill-Switch «ослеп»."""
        prev, cur = self._ks_state, read_kill_switch_state()
        self._ks_state = cur
        if cur == prev:
            return
        if cur == 'blind':
            self.event_log.record('kill_switch', 'Kill-Switch не может проверить IP: узлы не отвечают', level='warn')
            self._show_alert_banner(self._KS_BLIND_TEXT)
            self._tray_notify('Kill-Switch не видит IP', self._KS_BLIND_TEXT, 'warn')
        elif prev == 'blind':
            if self.alert_lbl.cget('text') == self._KS_BLIND_TEXT:
                self._hide_alert_banner()
            if cur == 'watching':
                self.event_log.record('kill_switch', 'Kill-Switch снова следит за IP', level='good')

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
                self._save_cfg()
            self.vpn_gateway = gw
            self._refresh_protection_layers()
            return gw
        except Exception:
            return None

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
            known = bool(cur_ip) and self._is_known_ip(cur_ip)
            self._ip_misses = 0 if known else self._ip_misses + 1
            if cur_ip and not known and (self.ip_state or {}).get('ip') not in (None, '', '?'):
                self.root.after(0, lambda: self._refresh_after_ip_change(cur_ip))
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
            st, err = None, None
            try:
                st = check_ip_and_ai_services()
            except Exception as e:
                err = e

            def finish():
                self._ip_refreshing = False
                if err is not None:
                    raise err  # покажет _on_ui_error; следующая проверка не заблокирована
                self._apply_ip_state(st)
                if on_done:
                    on_done(st)
            self.root.after(0, finish)
        threading.Thread(target=worker, daemon=True).start()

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
        self._last_update_check_ts = time.monotonic()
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

    def _disp_ip(self, ip):
        """IP для показа в окнах Хаба: маскируется, если включено «Скрывать IP в интерфейсе»."""
        ip = ip or '?'
        try:
            masked = bool(self.mask_ip_var.get())
        except Exception:
            masked = False
        return mask_ip_address(ip) if masked else ip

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
            self._save_cfg()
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

    def _finish_launch_regular(self, reg, chrome_exe, args, cur_ip, effective_proxy, expected_country=''):
        return self._start_browser(
            'all', reg, chrome_exe, browser_user_data_dir(), None, args, cur_ip,
            proxy=effective_proxy, expected_country=expected_country,
        )

    def launch_isolated(self):
        px, is_custom = self._resolve_profile_proxy_for_check(None)
        self._prepare_fresh_ip_then(
            lambda st, cur_ip, proxy_geo: self._do_launch_isolated(st, cur_ip, proxy_geo=proxy_geo),
            proxy=px, is_custom_proxy=is_custom,
        )

    def _set_clean_buttons_state(self, enabled):
        st = 'normal' if enabled else 'disabled'
        for b in self._clean_buttons:
            b.config(state=st)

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
