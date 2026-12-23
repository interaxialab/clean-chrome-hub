"""Модальные окна Хаба (метки, аккаунты, аудит, AI/VPN Guard, ссылки, Корзина, обновление, бэкапы, журнал, справка).

Вынесено из hub.py (V15-1) без изменения кода методов; имена берутся из core.hub_env."""
from core.hub_env import *  # noqa: F401,F403
from core.guide_content import build_guide_sections


class HubDialogsMixin:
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
            try:
                clean_px, auth_blob = self._build_proxy_meta(spec)
            except RuntimeError as e:
                messagebox.showerror('Пароль прокси', str(e), parent=dlg)
                return
            if not self._confirm_proxy_dns_leak(clean_px, dlg):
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

    def _build_proxy_meta(self, spec):
        """(чистый URL, DPAPI-блоб) для _set_profile_meta; ошибка шифрования -> RuntimeError."""
        if not spec:
            return '', ''
        blob = ''
        if spec['username']:
            try:
                blob = encrypt_proxy_auth(spec['username'], spec['password'])
            except Exception as e:
                raise RuntimeError(f'Не удалось зашифровать пароль (DPAPI): {e}') from e
        return spec['base_url'], blob

    def _confirm_proxy_dns_leak(self, proxy_url, parent):
        warn = proxy_dns_leak_warning(proxy_url)
        return not warn or messagebox.askyesno(
            'Предупреждение об утечке DNS (SOCKS4)',
            f"{warn}\n\nВсё равно сохранить прокси {proxy_url}?",
            parent=parent,
        )

    def _create_account_profile(self, display_name, is_vault, reg, home_country='', color='none', note='', proxy_spec=None):
        """Создаёт Сейф или профиль и сразу сохраняет метку, страну и прокси (пароль — только DPAPI)."""
        # Шифруем до создания папки: сбой DPAPI не должен оставить профиль без прокси
        clean_px, auth_blob = self._build_proxy_meta(proxy_spec)
        if is_vault:
            new_row = create_vault_profile(
                VAULTS_DIR, display_name,
                patch_prefs_fn=patch_prefs_dict,
                harden_fn=harden_user_data,
                region=reg, chrome_exe=find_chrome(), browser=get_active_browser(),
            )
        else:
            new_row = create_new_profile_dir(
                display_name,
                user_data_dir=browser_user_data_dir(),
                region=reg,
                update_local_state=not get_running_chrome_pids(exclude_iso=True),
            )
        # Прокси и страна пишутся всегда: у освободившегося имени папки могла остаться чужая метка
        self._set_profile_meta(
            new_row['dir'], color=color, note=note, home_country=home_country,
            proxy_url=clean_px, proxy_auth=auth_blob,
        )
        return new_row

    def add_account_dialog(self, initial_mode='signin'):
        next_dir = next_free_profile_dir(browser_user_data_dir())
        dlg = tk.Toplevel(self.root)
        dlg.title('Добавить Google-аккаунт (профиль или Сейф Chrome)')
        dlg.geometry('900x560')
        dlg.minsize(860, 540)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.grab_set()
        apply_oled_titlebar(dlg)

        # Кнопки — первыми снизу, чтобы длинный список проверок не вытеснил их за край окна
        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(side='bottom', fill='x', padx=16, pady=(8, 14))
        body = tk.Frame(dlg, bg=THEME['bg'])
        body.pack(fill='both', expand=True, padx=16, pady=(14, 0))
        body.grid_columnconfigure(0, weight=1, uniform='cols')
        body.grid_columnconfigure(1, weight=1, uniform='cols')
        body.grid_rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=THEME['bg'])
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 14))
        card = tk.Frame(body, bg=THEME['card'], highlightbackground=THEME['border'], highlightthickness=1)
        card.grid(row=0, column=1, sticky='nsew')

        # --- Левая колонка: сценарий и поля ---
        def add_label(text, pady=(0, 4)):
            tk.Label(
                left, text=text, bg=THEME['bg'], fg=THEME['fg'], font=('Segoe UI', 9), anchor='w',
            ).pack(fill='x', pady=pady)

        def add_entry(var, font=('Segoe UI', 10)):
            ent = tk.Entry(
                left, textvariable=var, bg=THEME['card'], fg='#ffffff', insertbackground='#ffffff',
                relief='flat', font=font, highlightbackground=THEME['border'],
                highlightcolor=THEME['accent'], highlightthickness=1,
            )
            ent.pack(fill='x', pady=(0, 10), ipady=5)
            return ent

        mode_var = tk.StringVar(value=initial_mode if initial_mode in ('signup', 'signin') else 'signin')
        for val, txt in (
            ('signup', 'Создать новый аккаунт под регион VPN (рекомендуется)'),
            ('signin', 'Войти в существующий Google-аккаунт'),
        ):
            tk.Radiobutton(
                left, text=txt, value=val, variable=mode_var, command=lambda: on_mode_changed(),
                bg=THEME['bg'], fg=THEME['fg'], selectcolor=THEME['card'],
                activebackground=THEME['bg'], activeforeground='#ffffff', font=('Segoe UI', 9, 'bold'),
            ).pack(anchor='w')

        add_label('Название профиля:', pady=(10, 4))
        name_var = tk.StringVar()
        name_ent = add_entry(name_var)
        add_label('Заметка (необязательно):')
        note_var = tk.StringVar()
        add_entry(note_var)
        add_label('Свой прокси (необязательно): socks5://логин:пароль@хост:порт')
        proxy_var = tk.StringVar()
        add_entry(proxy_var, font=(self.fonts['mono'], 9))

        add_label('Цвет метки:')
        sw_holder = tk.Frame(left, bg=THEME['bg'])
        sw_holder.pack(fill='x', pady=(0, 8))
        picked_color = self._build_color_swatch_picker(sw_holder, initial_color='green')

        vault_var = tk.BooleanVar()
        tk.Checkbutton(
            left, text='Изолированный Сейф (ничего общего с другими профилями)',
            variable=vault_var, command=lambda: refresh_card(),
            bg=THEME['bg'], fg='#38bdf8', selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#7dd3fc', font=('Segoe UI', 9, 'bold')
        ).pack(anchor='w')
        open_now_var = tk.BooleanVar(value=True)
        open_now_cb = tk.Checkbutton(
            left, variable=open_now_var, bg=THEME['bg'], fg=THEME['fg'], selectcolor=THEME['card'],
            activebackground=THEME['bg'], activeforeground='#ffffff', font=('Segoe UI', 9)
        )
        open_now_cb.pack(anchor='w')

        # --- Правая колонка: карточка готовности ---
        head_lbl = tk.Label(card, bg=THEME['card'], font=('Segoe UI', 11, 'bold'), anchor='w', justify='left', wraplength=380)
        head_lbl.pack(fill='x', padx=14, pady=(12, 0))
        region_lbl = tk.Label(card, bg=THEME['card'], fg=THEME['fg_sec'], font=('Segoe UI', 9), anchor='w')
        region_lbl.pack(fill='x', padx=14, pady=(2, 8))
        check_btn = OledButton(
            card, text='Проверить готовность', command=lambda: run_probe(), variant='secondary',
            height=30, padx=12, bg_parent=THEME['card'],
        )
        check_btn.pack(side='bottom', anchor='w', padx=14, pady=(6, 12))
        checks_box = tk.Frame(card, bg=THEME['card'])
        checks_box.pack(fill='both', expand=True, padx=14)

        # probe: результат последней проверки и поле прокси, для которого он получен
        ui = {'busy': False, 'auto_name': None, 'probe': None}

        def probe_is_current():
            probe = ui['probe']
            return bool(probe and probe['text'] == proxy_var.get().strip())

        def current_geo():
            """(состояние системной сети, гео прокси, прокси задан, прокси не ответил)."""
            if probe_is_current():
                probe = ui['probe']
                return self.ip_state, probe['geo'], probe['via_proxy'], probe['via_proxy'] and not probe['geo']
            return self.ip_state, None, bool(proxy_var.get().strip()), False

        def current_region():
            st, geo, via_proxy, _failed = current_geo()
            # Прокси без ответа: регион системной сети к нему не относится
            return self._resolve_target_region(st, proxy_geo=(geo or {}) if via_proxy else None)

        def current_readiness():
            st, geo, via_proxy, failed = current_geo()
            reg, is_fallback = current_region()
            return evaluate_registration_readiness(
                st, geo, None if is_fallback else reg,
                self._registration_options(bool(vault_var.get()), via_proxy, failed),
            )

        def refresh_card():
            ready = current_readiness()
            signup = mode_var.get() == 'signup'
            color = {'ready': THEME['good'], 'warn': THEME['warn'], 'block': THEME['bad']}[ready['level']]
            if ui['busy']:
                head_lbl.config(text='Проверяю IP, Google Terms и репутацию…', fg=THEME['fg_sec'])
            elif signup:
                head_lbl.config(text=ready['headline'], fg=color)
            else:
                head_lbl.config(text='Состояние сети (для справки)', fg=color)
            region_lbl.config(text=(
                '  ·  '.join(x for x in (ready['country_label'], ready['timezone']) if x)
                if ready['country'] else 'Страна ещё не определена'
            ))
            for w in checks_box.winfo_children():
                w.destroy()
            marks = {'ok': ('✓', THEME['good']), 'warn': ('⚠', THEME['warn']), 'block': ('✕', THEME['bad'])}
            for chk in ready['checks']:
                mark, fg = marks[chk['status']]
                tk.Label(
                    checks_box, text=f"{mark}  {chk['title']}", bg=THEME['card'], fg=fg,
                    font=('Segoe UI', 9, 'bold'), anchor='w', justify='left', wraplength=380,
                ).pack(fill='x', pady=(3, 0))
                if chk['detail'] and chk['status'] != 'ok':
                    tk.Label(
                        checks_box, text=chk['detail'], bg=THEME['card'], fg=THEME['fg_sec'],
                        font=('Segoe UI', 8), anchor='w', justify='left', wraplength=360,
                    ).pack(fill='x', padx=(18, 0))
            if signup:
                tk.Label(
                    checks_box, text='\n'.join(ready['advisories']), bg=THEME['card'], fg=THEME['muted'],
                    font=('Segoe UI', 8), anchor='w', justify='left', wraplength=380,
                ).pack(fill='x', pady=(8, 0))
            if signup:
                names = [p.get('name') for p in self.profiles]
                is_vault = bool(vault_var.get())
                cc = '' if ready['country'] in BLOCKED_AI_COUNTRIES else ready['country']
                auto = build_default_account_name(cc, next_account_number(names, cc, is_vault), is_vault)
            else:
                auto = f"Аккаунт {next_dir.replace('Profile ', '#')}"
            # Имя, которое пользователь правил руками, не трогаем
            if ui['auto_name'] is None or name_var.get() == ui['auto_name']:
                name_var.set(auto)
                ui['auto_name'] = auto

        def on_mode_changed():
            signup = mode_var.get() == 'signup'
            vault_var.set(signup)
            open_now_cb.config(text=(
                'Сразу открыть страницу регистрации Google' if signup else 'Сразу открыть страницу входа в Google'))
            refresh_card()

        def set_busy(busy):
            ui['busy'] = busy
            for b in (check_btn, create_btn):
                b.config(state='disabled' if busy else 'normal')

        def run_probe(on_ready=None):
            if ui['busy']:
                return
            text = proxy_var.get().strip()
            try:
                spec = self._resolve_entered_proxy(text)
            except ValueError as e:
                messagebox.showerror('Некорректный прокси', str(e), parent=dlg)
                return
            # curl не видит системный прокси Windows, а Chrome через него пойдёт — проверяем его явно
            sys_px = '' if spec else self._pinned_system_proxy()
            set_busy(True)
            refresh_card()

            def worker():
                st, geo, fwd = None, None, None
                try:
                    if spec and spec['username']:
                        # Временный форвардер: пароль не попадает в командную строку curl
                        fwd = LocalAuthProxyForwarder(
                            spec['scheme'], spec['host'], spec['port'], spec['username'], spec['password'])
                        fwd.start()
                        geo = check_registration_proxy(fwd.proxy_url)
                    elif spec or sys_px:
                        geo = check_registration_proxy(spec['base_url'] if spec else sys_px)
                    # Системная сеть нужна и при прокси: по ней видна утечка IPv6
                    st = check_ip_and_ai_services()
                except Exception:
                    pass  # пустой результат ниже трактуется как «не проверено» / «прокси не ответил»
                finally:
                    if fwd is not None:
                        fwd.stop()

                def done():
                    if st:
                        self._apply_ip_state(st)
                    try:
                        if not dlg.winfo_exists():
                            return
                        ui['probe'] = {
                            'text': text, 'geo': geo, 'via_proxy': bool(spec or sys_px),
                            'ok': bool(st or geo), 'ts': time.monotonic(),
                        }
                        set_busy(False)
                        refresh_card()
                    except tk.TclError:
                        return
                    if on_ready and probe_is_current():
                        on_ready()
                try:
                    self.root.after(0, done)
                except Exception:
                    pass
            threading.Thread(target=worker, daemon=True).start()

        def on_create():
            if ui['busy']:
                return
            needs_probe = mode_var.get() == 'signup' or bool(proxy_var.get().strip())
            probe_fresh = probe_is_current() and ui['probe']['ok'] and time.monotonic() - ui['probe']['ts'] < 60
            if needs_probe and not probe_fresh:
                run_probe(on_ready=create_now)
            else:
                create_now()

        def create_now():
            signup = mode_var.get() == 'signup'
            open_now = bool(open_now_var.get())
            is_vault = bool(vault_var.get())
            if signup and open_now:
                ready = current_readiness()
                # Без данных о сети регистрацию не открываем: проверка только что не удалась
                if not ready['can_launch'] or not ready['country']:
                    self._show_registration_blocked(ready, parent=dlg)
                    return
            try:
                spec = self._resolve_entered_proxy(proxy_var.get())
            except ValueError as e:
                messagebox.showerror('Некорректный прокси', str(e), parent=dlg)
                return
            if spec and not self._confirm_proxy_dns_leak(spec['base_url'], dlg):
                return
            reg, is_fallback = current_region()
            home_cc = '' if is_fallback or reg['country'] in BLOCKED_AI_COUNTRIES else reg['country']
            display_name = name_var.get().strip() or next_dir
            probe_geo = current_geo()[1]
            try:
                new_row = self._create_account_profile(
                    display_name, is_vault, reg, home_country=home_cc,
                    color=picked_color[0], note=note_var.get().strip(), proxy_spec=spec,
                )
            except Exception as e:
                messagebox.showerror('Ошибка создания профиля', str(e), parent=dlg)
                return
            self.reload_profiles(select_dir=new_row['dir'])
            dlg.destroy()

            if open_now and signup:
                self._launch_signup(new_row, probe_geo)
            elif open_now:
                self._open_url_in_profile(new_row, build_signup_url('signin'))
            else:
                kind_txt = 'изолированный Сейф' if is_vault else f"профиль {new_row['dir']}"
                messagebox.showinfo(
                    'Профиль создан',
                    f"Создан новый чистый {kind_txt} ({display_name}).\n"
                    f"Откройте его из списка, чтобы войти в Google-аккаунт."
                )

        create_btn = OledButton(bar, text='Создать профиль', command=on_create, variant='primary', height=32, padx=12)
        create_btn.pack(side='left')
        OledButton(
            bar, text='Отмена', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        proxy_var.trace_add('write', lambda *_: refresh_card())
        on_mode_changed()
        name_ent.focus_set()
        name_ent.select_range(0, tk.END)
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_create())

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
                    self._save_cfg()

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
            self._save_cfg()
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
            self._open_url_in_profile(row, u)

        OledButton(
            bar, text='Открыть в выбранном профиле', command=on_go, variant='primary', height=32, padx=12,
        ).pack(side='left')
        OledButton(
            bar, text='Отмена', command=dlg.destroy, variant='secondary', height=32, padx=12,
        ).pack(side='right')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        dlg.bind('<Return>', lambda _e: on_go())

    def _copy_meta_to_restored(self, restored):
        """Профиль вернулся под новым именем: без копии метки он открылся бы без своего прокси."""
        old, new = restored['original_key'], restored['restored_key']
        if old == new:
            return
        prefix = 'vault:' if restored.get('kind') == 'vault' else ''
        all_meta = self.cfg.setdefault('profile_meta', {})
        browser = restored.get('browser')
        entry = all_meta.get(profile_meta_key(prefix + old, browser))
        if isinstance(entry, dict):
            # Порт локального форвардера у каждого профиля свой
            all_meta[profile_meta_key(prefix + new, browser)] = {k: v for k, v in entry.items() if k != 'proxy_fwd_port'}
            self._save_cfg()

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
            as_new = os.path.exists(it.get('original_path') or '')
            if as_new and not messagebox.askyesno(
                'Место занято',
                f"Папка профиля «{it.get('name')}» уже занята другим профилем.\n\n"
                f"Восстановить как новый профиль? Метка и прокси скопируются, занятая папка не изменится.",
                parent=dlg,
            ):
                return
            try:
                restored = restore_trash_item(TRASH_DIR, it['id'], vaults_root=VAULTS_DIR, as_new=as_new)
                self._copy_meta_to_restored(restored)
                reload_trash()
                self.reload_profiles()
                where = f" как «{restored['restored_key']}»" if restored['restored_key'] != restored['original_key'] else ''
                messagebox.showinfo('Восстановлено', f"Профиль «{it.get('name')}» восстановлен{where}.", parent=dlg)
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

        # Кнопки и статус пакуются к низу ДО поля описания: иначе при масштабе Windows > 100%
        # поле с expand=True забирает всю высоту и «Скачать и установить» уходит за край окна.
        bar = tk.Frame(dlg, bg=THEME['bg'])
        bar.pack(side='bottom', fill='x', padx=16, pady=(0, 14))

        status_lbl = tk.Label(dlg, text='', bg=THEME['bg'], fg=THEME['warn'], font=('Segoe UI', 9), anchor='w')
        status_lbl.pack(side='bottom', fill='x', padx=16, pady=(0, 6))

        txt = tk.Text(
            dlg, bg=THEME['card'], fg=THEME['fg'], relief='flat', font=('Segoe UI', 9), height=8,
            wrap='word', padx=12, pady=10, highlightbackground=THEME['border'], highlightthickness=1
        )
        txt.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        notes = info.get('notes') or f"Релиз {info.get('tag', '')} готов к установке."
        txt.insert('1.0', notes)
        txt.config(state='disabled')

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

    def backup_selected_profile_dialog(self, row=None):
        target = row or self._selected_profile()
        if not target:
            messagebox.showinfo('Нет профиля', 'Выберите профиль или Сейф в списке.')
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Бэкап профиля — {target['dir']}")
        dlg.geometry('520x255')
        dlg.minsize(460, 235)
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
                 'Закладки, куки, пароли, настройки и метки сохраняются.\n'
                 'Входы и пароли восстановятся только на этом ПК у этого пользователя Windows.',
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
            source = {**target, 'browser': self._row_browser(target)}
            ud_dir = browser_user_data_dir()

            def show_result(res, err):
                if err is not None:
                    messagebox.showerror('Ошибка бэкапа', str(err))
                    return
                enc_note = f"\nЗашифровано (DPAPI): {res.get('files_encrypted', 0)} чувств. файлов" if res.get('encrypted') else '\nШифрование: выключено'
                body = (
                    f"Профиль «{target['name']}» сохранён в архив:\n{dest}\n\n"
                    f"Файлов: {res['files_added']} (пропущено кэшей/lock: {res['files_skipped']})"
                    f"{enc_note}\nРазмер: {res['size_mb']:.2f} МБ"
                )
                if res['complete'] and not res['login_key']:
                    self.event_log.record('backup', 'Бэкап без ключа шифрования: входы и пароли не восстановятся', level='warn')
                    messagebox.showwarning(
                        'Бэкап без входов и паролей',
                        'Ключ шифрования браузера не найден: после восстановления придётся войти в аккаунты заново.\n'
                        f'Закладки и настройки сохранены.\n\n{body}',
                    )
                elif res['complete']:
                    messagebox.showinfo('Бэкап создан', body)
                else:
                    # «Окно не молчит о плохом»: неполная копия — не зелёный «Успех»
                    samples = '\n'.join(f'  • {s}' for s in res.get('failed_samples') or [])
                    self.event_log.record(
                        'backup', f"Бэкап НЕПОЛНЫЙ: не прочитано файлов {res['files_failed']}", level='warn'
                    )
                    messagebox.showwarning(
                        'Бэкап НЕПОЛНЫЙ',
                        f"Не удалось прочитать файлов: {res['files_failed']} — скорее всего, их держит открытый Chrome.\n"
                        'Закройте этот профиль и сделайте бэкап ещё раз. Не удаляйте оригинал по этой копии.\n\n'
                        f"{samples}\n\n{body}",
                    )

            self._run_busy(
                f"Сохраняю профиль «{target['name']}»…",
                lambda: backup_profile_to_zip(
                    source, meta, dest, chrome_user_data_dir=ud_dir, app_version=APP_VERSION, encrypt=do_enc),
                show_result,
            )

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

        def show_result(restored, err):
            if err is not None:
                messagebox.showerror('Ошибка восстановления', str(err))
                return
            rm = restored.get('restored_meta') or {}
            if rm:
                self._set_profile_meta(
                    restored['dir'],
                    color=rm.get('color', 'none'),
                    note=rm.get('note', ''),
                    home_country=rm.get('home_country', ''),
                    proxy_url=rm.get('proxy_url', ''),  # без него Сейф открылся бы с реальным IP
                )
            self.reload_profiles(select_dir=restored['dir'])
            messagebox.showinfo(
                'Сейф восстановлен',
                f"Бэкап восстановлен как новый изолированный Сейф «{restored['name']}».\n"
                f"Извлечено файлов: {restored['files_extracted']}."
                + ('' if restored['login_key'] else
                   '\n\nВ архиве нет ключа шифрования: сохранённые входы и пароли не прочитаются, войдите в аккаунты заново.')
                + ('\n\nПрокси восстановлен. Если у него был пароль, введите его заново в окне «Метка».'
                   if rm.get('proxy_url') else ''),
            )

        self._run_busy('Восстанавливаю профиль из архива…', lambda: restore_profile_from_zip(src, VAULTS_DIR), show_result)

    def _sync_ui_from_cfg(self):
        """Переносит импортированные настройки в окно: иначе первый же клик записал бы поверх них старые."""
        cfg = self.cfg
        for var, key, default in (
            (self.kill_switch_var, 'kill_switch', True), (self.vpn_guard_var, 'vpn_guard', True),
            (self.geo_sync_var, 'sync_win_geoid', True), (self.glic_var, 'glic_enabled', True),
            (self.doh_var, 'chrome_doh', True), (self.speech_block_var, 'block_speech_api', True),
            (self.ai_guard_var, 'ai_guard_enabled', False), (self.mask_ip_var, 'mask_ip_ui', False),
            (self.capture_exclude_var, 'exclude_from_capture', False), (self.auto_update_var, 'auto_update_check', True),
        ):
            var.set(bool(cfg.get(key, default)))
        labels = self._code_to_region_label
        self.region_var.set(labels.get(cfg.get('region_mode'), labels['AUTO']))
        self.ai_guard.set_apps(cfg.get('ai_guard_apps'))
        self.ai_guard.set_enabled(bool(self.ai_guard_var.get()))
        set_capture_exclusion_default(bool(self.capture_exclude_var.get()))
        self._apply_capture_exclusion_all(bool(self.capture_exclude_var.get()), report=False)
        browser = cfg.get('browser_flavor')
        if find_browser_exe(browser):
            self.browser_var.set(set_active_browser(browser))
        self.seasonal_var.set(seasonal_theme_enabled(cfg))
        self._apply_seasonal_theme()
        self.reload_profiles()
        self._update_region_ui()
        self._refresh_protection_layers()
        if self.ip_state:
            self._apply_ip_state(self.ip_state)

    def _run_busy(self, text, work, on_done):
        """Долгая работа в фоне: окно Хаба не зависает. on_done(результат, ошибка) — в потоке окна."""
        dlg = tk.Toplevel(self.root)
        dlg.title('Подождите')
        dlg.geometry('420x90')
        dlg.resizable(False, False)
        dlg.configure(bg=THEME['bg'])
        dlg.transient(self.root)
        dlg.protocol('WM_DELETE_WINDOW', lambda: None)
        dlg.grab_set()
        apply_oled_titlebar(dlg)
        tk.Label(dlg, text=text, bg=THEME['bg'], fg=THEME['fg'], font=(self.fonts['ui'], 10)).pack(expand=True)

        def worker():
            res, err = None, None
            try:
                res = work()
            except Exception as e:
                err = e

            def finish():
                dlg.destroy()
                on_done(res, err)
            self.root.after(0, finish)
        threading.Thread(target=worker, daemon=True).start()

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
            proxies = changed_proxies(self.cfg, merged)
            if proxies:
                shown = '\n'.join(f"  • {k}: {was or 'без прокси'} → {now or 'без прокси'}" for k, was, now in proxies[:8])
                more = f'\n  … и ещё {len(proxies) - 8}' if len(proxies) > 8 else ''
                if not messagebox.askyesno(
                    'Импорт изменит прокси',
                    f'Файл меняет прокси профилей, то есть их внешний IP:\n{shown}{more}\n\n'
                    f'Пароли к новым прокси нужно будет ввести заново. Продолжить?',
                    default='no',
                ):
                    return
            self.cfg = merged
            self._save_cfg()
            self._sync_ui_from_cfg()
            messagebox.showinfo('Импорт завершён', 'Настройки, цветовые метки, заметки, привязки стран и прокси импортированы.')
        except Exception as e:
            messagebox.showerror('Ошибка импорта', str(e))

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

        sections = build_guide_sections()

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
