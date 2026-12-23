"""Главное окно Хаба: построение интерфейса, меню, статус IP, отчёт, слои защиты.

Вынесено из hub.py (V15-1) без изменения кода методов; имена берутся из core.hub_env."""
from core.hub_env import *  # noqa: F401,F403


class HubMainUIMixin:
    def _build_ui(self):
        bg = THEME['bg']
        card = THEME['card']
        surface = THEME['surface']
        border = THEME['border']
        fg = THEME['fg']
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
            label='Скрывать окна Хаба от записи экрана и звонков',
            variable=self.capture_exclude_var,
            command=self._on_capture_exclusion_toggled,
            selectcolor=THEME['accent'],
        )
        menu.add_checkbutton(
            label='Проверять обновления раз в 8 часов',
            variable=self.auto_update_var,
            command=self._on_auto_update_toggled,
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
        menu.add_command(
            label='Создать новый Google-аккаунт под регион VPN...',
            command=lambda: self.add_account_dialog(initial_mode='signup'),
        )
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

    def _apply_ip_state(self, st):
        if st is not self.ip_state:
            self._note_new_ip_state(st)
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
                        self._save_cfg()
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
        ks_problem = {'blind': 'нет связи', 'unarmed': 'не следит'}.get(self._ks_state, '')
        if not self.kill_switch_var.get():
            set_pill('ks', 'Kill-Switch · выкл', warn_s)
        elif ks_problem:
            set_pill('ks', f'Kill-Switch · {ks_problem}', warn_s)
        else:
            set_pill('ks', 'Kill-Switch', good_s)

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

    def change_account_region(self, row):
        """REG-3: официальная форма Google для смены страны аккаунта."""
        if messagebox.askokcancel(
            'Смена региона аккаунта',
            f"Откроется официальная форма Google в профиле «{row['name']}».\n\n"
            f"Перед отправкой проверьте:\n"
            f"• включён VPN нужной страны;\n"
            f"• закрыт российский платёжный профиль на payments.google.com.\n\n"
            f"Решение принимает Google, срок и результат Хаб не контролирует.",
        ):
            self._open_url_in_profile(row, build_signup_url('country_form'))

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
        menu.add_command(
            label='Проверить регион аккаунта (Google Terms)',
            command=lambda r=target: self._open_url_in_profile(r, build_signup_url('verify_terms')),
        )
        menu.add_command(label='Сменить регион аккаунта (форма Google)...', command=lambda r=target: self.change_account_region(r))
        menu.add_command(label='Ярлык профиля на Рабочем столе', command=lambda r=target: self.create_profile_shortcut(r))
        menu.add_command(label='Сделать ZIP-бэкап профиля...', command=lambda r=target: self.backup_selected_profile_dialog(r))
        menu.add_separator()
        menu.add_command(label='Удалить в Корзину (30 дней)...', foreground=THEME['bad'], command=lambda r=target: self.delete_selected_to_trash(r))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
