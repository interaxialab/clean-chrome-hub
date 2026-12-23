"""Запуск профилей, Сейфов и изолированной сессии, watcher, очистка профилей.

Вынесено из hub.py (V15-1) без изменения кода методов; имена берутся из core.hub_env."""
from core.hub_env import *  # noqa: F401,F403


class HubLaunchMixin:
    def _open_url_in_profile(self, row, url):
        """Открывает url в профиле/Сейфе обычным защищённым запуском со свежей проверкой IP."""
        px, is_custom = self._resolve_profile_proxy_for_check(row)
        self._prepare_fresh_ip_then(
            lambda st, cur_ip, proxy_geo: self._do_launch_selected(row, st, cur_ip, start_url=url, proxy_geo=proxy_geo),
            proxy=px, is_custom_proxy=is_custom,
        )

    def _registration_options(self, is_vault, has_proxy=False, proxy_failed=False):
        """Флаги для evaluate_registration_readiness; VPN Guard без TUN-адаптера не защищает."""
        return {
            'is_vault': is_vault,
            'kill_switch': bool(self.kill_switch_var.get()),
            'doh': bool(self.doh_var.get()),
            'geo_sync': bool(self.geo_sync_var.get()),
            'speech_block': bool(self.speech_block_var.get()),
            'vpn_guard': bool(self.vpn_guard_var.get() and self.active_vpn_adapter),
            'has_custom_proxy': has_proxy,
            'proxy_failed': proxy_failed,
        }

    def _show_registration_blocked(self, ready, parent=None):
        reasons = [c for c in ready['checks'] if c['status'] == 'block'] or ready['checks'][:1]
        lines = '\n'.join(f"• {c['title']}. {c['detail']}" for c in reasons)
        messagebox.showwarning(
            'Регистрация остановлена',
            f"Сейчас регистрировать аккаунт нельзя:\n\n{lines}\n\n"
            f"Включите или смените VPN либо укажите зарубежный прокси и повторите проверку.",
            parent=parent or self.root,
        )

    def _launch_signup(self, row, probe_geo=None):
        """REG-2: страница регистрации Google; готовность ещё раз проверяется прямо перед запуском."""
        px, is_custom = self._resolve_profile_proxy_for_check(row)

        def on_fresh(st, cur_ip, proxy_geo):
            geo = proxy_geo
            if geo and probe_geo and geo.get('ip') == probe_geo.get('ip'):
                geo = {**probe_geo, **geo}  # Google Terms и репутация того же IP уже проверены в диалоге
            reg, is_fallback = self._resolve_target_region(st, proxy_geo=(geo or {}) if is_custom else None)
            if not is_custom:
                self._ensure_vpn_gateway()
            opts = self._registration_options(bool(row.get('is_vault')), is_custom, is_custom and not geo)
            # Перед запуском важен не адаптер, а реально поднятый шлюз
            opts['vpn_guard'] = bool(opts['vpn_guard'] and self.vpn_gateway and self.vpn_gateway.is_running)
            ready = evaluate_registration_readiness(st, geo, None if is_fallback else reg, opts)
            if not ready['can_launch'] or not ready['country']:
                self.event_log.record('account', 'Регистрация остановлена проверкой готовности', level='warn')
                self._show_registration_blocked(ready)
                return
            if self._do_launch_selected(row, st, cur_ip, start_url=build_signup_url('signup'), proxy_geo=proxy_geo):
                self.event_log.record(
                    'account', f"Открыта регистрация Google (регион={ready['country']}, IP={ready['ip_type']})", level='good')
                self._tray_notify(
                    'Регистрация Google-аккаунта',
                    'После регистрации проверьте регион: ПКМ по профилю → Проверить регион аккаунта (Google Terms).')

        self._prepare_fresh_ip_then(on_fresh, proxy=px, is_custom_proxy=is_custom)

    def _confirm_no_kill_switch(self, cur_ip):
        """True — можно запускать: исходный IP известен, Kill-Switch выключен или пользователь согласился без него."""
        if not self.kill_switch_var.get() or is_ipv4(cur_ip):
            return True
        ok = messagebox.askyesno(
            'Kill-Switch не сможет следить',
            'Не удалось определить внешний IP, поэтому Kill-Switch не заметит обрыв VPN и не закроет браузер.\n\n'
            'Проверьте VPN или прокси и повторите запуск. Открыть без Kill-Switch?',
            default='no',
        )
        if ok:
            self.event_log.record('launch', 'Запуск без Kill-Switch: внешний IP не определён', level='warn')
        return ok

    def _confirm_shared_timezone(self, reg, skip_lock='', skip_token=''):
        """Пояс Windows общий: предупреждает, если запуск сменит его уже открытым браузерам."""
        others = browsers_with_other_timezone(reg['win_tz'], skip_lock=skip_lock, skip_token=skip_token)
        if not others:
            return True
        names = {r.get('vault_id'): r['name'] for r in self.profiles if r.get('vault_id')}
        lines = '\n'.join(
            f"  • {names.get(m.get('token')) or ('Чистая сессия' if m.get('mode') == 'pid' else 'Обычный браузер')}"
            f" — {m.get('region') or '?'}, {m['target_tz']}" for m in others
        )
        return messagebox.askyesno(
            'Часовой пояс сменится у всех',
            f"Часовой пояс в Windows один на все программы. Уже открыты:\n{lines}\n\n"
            f"После запуска их пояс станет «{reg['win_tz']}» и перестанет совпадать с их страной: "
            f"сайты могут это заметить.\n\nВсё равно открыть?",
            default='no',
        )

    def _do_launch_selected(
        self, row, st, cur_ip, start_url=None, proxy_geo=None, no_ip_confirmed=False, tz_confirmed=False,
    ):
        """Запуск профиля; True — браузер запущен или перезапускается, None — запуск отменён.

        no_ip_confirmed — пользователь уже согласился открыть профиль без известного IP,
        tz_confirmed — и сменить общий часовой пояс другим открытым браузерам."""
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
        if custom_proxy and active_proxy_geo is None and not no_ip_confirmed:
            ks_note = ' Kill-Switch следить не сможет.' if self.kill_switch_var.get() else ''
            if not messagebox.askyesno(
                'Прокси профиля не отвечает',
                f'Прокси профиля не отвечает, регион определить нельзя.{ks_note} Открыть всё равно?',
                default='no',
            ):
                return
            no_ip_confirmed = True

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
        active_meta = None if is_vault else read_lock_info(lock_all_path())
        # В уже открытый Хабом Chrome профиль добавляется под его watcher — свой исходный IP не нужен
        joins_running = bool(active_meta) and not launch_conflict(active_meta, effective_proxy, reg['country'])
        if not joins_running and not no_ip_confirmed and not self._confirm_no_kill_switch(cur_ip):
            return
        if not joins_running and not tz_confirmed and not self._confirm_shared_timezone(
            reg,
            skip_lock='' if is_vault else lock_all_path(),
            skip_token=(row.get('vault_id') or row['dir']) if is_vault else '',
        ):
            return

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
                return True
            return self._finish_launch_vault(
                row, reg, chrome_exe, args, cur_ip, vault_token, effective_proxy, expected_country=expected_country) or None

        if active_meta:
            active_ip = active_meta.get('expected_ip') or ''
            # При другом прокси другой IP ожидаем: этот случай разбирает launch_conflict ниже
            if (self.kill_switch_var.get() and active_ip and cur_ip and cur_ip != active_ip
                    and not proxy_conflict(active_meta, effective_proxy)):
                still_same_ip = []

                def confirm_and_kill():
                    # Один узел мог ответить с другого маршрута: закрываем Chrome, только если старый IP не видит никто
                    if any(a[0] == active_ip for a in probe_ip_sources(timeout=2, proxy=effective_proxy)):
                        still_same_ip.append(True)
                    else:
                        kill_all_chrome_processes()

                def on_ip_checked():
                    if still_same_ip:
                        self._do_launch_selected(
                            row, st, active_ip, start_url=start_url, proxy_geo=proxy_geo, no_ip_confirmed=no_ip_confirmed)
                        return
                    self.restore_home_tz()
                    messagebox.showwarning(
                        'IP изменился',
                        f'IP сменился ({active_ip} → {cur_ip}).\n'
                        f'Предыдущий Chrome закрыт для защиты. Нажмите «Открыть профиль» ещё раз для запуска под новым регионом.'
                    )
                self._run_kill_async(confirm_and_kill, on_ip_checked)
                return
            conflict_reason = launch_conflict(active_meta, effective_proxy, reg['country'])
            if not conflict_reason:
                subprocess.Popen([chrome_exe] + args)
                return True
            # Chrome уже открыт Хабом с ДРУГИМ прокси или регионом: новые флаги будут проигнорированы,
            # и профиль молча унаследует чужой прокси/язык/гео. Только полный перезапуск.
            if not self._confirm_proxy_restart(row, active_meta, effective_proxy, reg['country'], reason=conflict_reason):
                return
            def after_conflict_kill():
                self._set_launch_buttons_state(False)
                self._relaunch_when_lock_free(
                    lock_all_path(), lambda: self._do_launch_selected(
                        row, st, cur_ip, start_url=start_url, proxy_geo=active_proxy_geo,
                        no_ip_confirmed=True, tz_confirmed=True)
                )
            self._run_kill_async(lambda: kill_pids(get_running_chrome_pids(exclude_iso=True)), after_conflict_kill)
            return True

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
            return True

        return self._finish_launch_regular(
            reg, chrome_exe, args, cur_ip, effective_proxy, expected_country=expected_country) or None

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
            'expected_ip': expected_ip if is_ipv4(expected_ip) else '',
            'expected_country': exp_cc,
            'poll_interval': 2.0,
            'kill_event_path': KILL_EVENT_PATH,
            'ks_state_path': kill_switch_state_path(my_lock),
            'my_lock': my_lock,
            'peer_locks': peer_locks,
        }
        with open(job_path, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        pyw = sys.executable.replace('python.exe', 'pythonw.exe')
        if not os.path.exists(pyw):
            pyw = sys.executable
        subprocess.Popen([pyw, WATCH_PY, job_path])

    def _prepare_fresh_ip_then(self, callback, proxy='', is_custom_proxy=False):
        if self._launching:
            return
        self._launching = True
        self._set_launch_buttons_state(False)
        px = (proxy or '').strip()
        snap_ip_state = self.ip_state

        def check():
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
            return need_full, fresh_st, effective_ip, proxy_geo

        def worker():
            res, err = None, None
            try:
                res = check()
            except Exception as e:
                err = e

            def finish():
                self._launching = False
                self._set_launch_buttons_state(True)
                if err is not None:
                    raise err  # покажет _on_ui_error; кнопки запуска уже снова работают
                need_full, fresh_st, effective_ip, proxy_geo = res
                if need_full and fresh_st:
                    self._apply_ip_state(fresh_st)
                callback(fresh_st, effective_ip, proxy_geo)

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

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

    def _do_launch_isolated(self, st, cur_ip, proxy_geo=None):
        # Системный прокси (v2rayN / Clash без TUN) закрепляем и в Chrome, и в Kill-Switch, как в обычном запуске:
        # curl в watcher его сам не видит, получил бы реальный IP и сразу закрыл бы все окна браузера
        sys_proxy = self._pinned_system_proxy()
        active_proxy_geo = proxy_geo if sys_proxy else None
        if not self._confirm_ip_if_bad(st, proxy_geo=active_proxy_geo):
            return
        chrome_exe = find_chrome()
        if not chrome_exe:
            messagebox.showerror('Ошибка', f'{browser_name()} не найден на этом компьютере.')
            return

        if not self._confirm_no_kill_switch(cur_ip):
            return
        reg, _ = self._resolve_target_region(st, proxy_geo=active_proxy_geo)
        if not self._confirm_shared_timezone(reg):
            return
        gw = None if sys_proxy else self._ensure_vpn_gateway()
        effective_proxy = sys_proxy or (gw.proxy_url if (gw and gw.is_running) else '')
        use_proxy = bool(effective_proxy)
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
            args.extend(build_proxy_launch_args(effective_proxy))
        args.append('https://one.google.com/about/google-ai-plans/')
        self._start_browser(
            'pid', reg, chrome_exe, ISO_DIR, 'Default', args, cur_ip, clean_dir=ISO_DIR, token='AI_Isolated_Session',
            proxy=effective_proxy, expected_country=(active_proxy_geo or {}).get('country') or '',
        )

    def _start_browser(
        self, mode, reg, chrome_exe, user_data_dir, target_profile, args, cur_ip,
        clean_dir='', token='', proxy='', expected_country='',
    ):
        """Готовит профиль, меняет пояс и запускает браузер. При сбое говорит об этом и возвращает пояс."""
        try:
            # До смены пояса: повреждённый Local State не должен оставить Windows с чужим поясом
            harden_user_data(
                chrome_exe, user_data_dir, target_profile=target_profile, region=reg, doh_enabled=bool(self.doh_var.get()))
        except (OSError, ValueError, AttributeError, TypeError) as e:
            self._report_launch_failure(
                f'Не удалось подготовить настройки браузера: файл «Local State» повреждён или занят.\n{type(e).__name__}: {e}\n\n'
                f'Закройте все окна браузера и повторите. Папка:\n{user_data_dir}')
            return False
        orig_tz, orig_geo, target_geo = self._apply_region_os_state(reg)
        try:
            self._spawn_watcher(
                mode, orig_tz, reg, chrome_exe, clean_dir, args, cur_ip,
                orig_geoid=orig_geo, target_geoid=target_geo, watch_dir_token=token,
                proxy=proxy, expected_country=expected_country,
            )
        except OSError as e:
            if not any_watcher_alive():
                self.restore_home_tz()
            self._report_launch_failure(f'Не удалось запустить слежение и браузер:\n{e}')
            return False
        self.root.after(1000, self.refresh_tz_label)
        self._refresh_protection_layers()
        return True

    def _report_launch_failure(self, text):
        self.event_log.record('launch', 'Браузер не открыт: ' + text.split('\n')[0], level='bad')
        messagebox.showerror('Браузер не открыт', text)

    def clean_selected(self, mode='full'):
        doh = bool(self.doh_var.get())  # сброс не должен включать DoH, который пользователь отключил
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
                    harden_user_data(chrome_exe, row['user_data_dir'], target_profile='Default', region=reg, doh_enabled=doh)
                else:
                    pdir = os.path.join(browser_user_data_dir(), row['dir'])
                    removed, failed = clean_profile_dir(pdir, mode=mode)
                    chrome_exe = find_chrome()
                    harden_user_data(chrome_exe, browser_user_data_dir(), target_profile=row['dir'], region=reg, doh_enabled=doh)
                res = (True, removed, failed, '')
            except Exception as e:
                res = (False, 0, 0, str(e))
            self.root.after(0, lambda: self._on_clean_one_done(row, mode, reg, res))

        threading.Thread(target=worker, daemon=True).start()

    def clean_all_profiles(self, mode='full'):
        doh = bool(self.doh_var.get())  # сброс не должен включать DoH, который пользователь отключил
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
                harden_user_data(chrome_exe, browser_user_data_dir(), target_profile=None, region=reg, doh_enabled=doh)
                if has_iso:
                    r, f = clean_profile_dir(os.path.join(ISO_DIR, 'Default'), mode=mode)
                    total_removed += r
                    total_failed += f
                    harden_user_data(chrome_exe, ISO_DIR, target_profile='Default', region=reg, doh_enabled=doh)
                result = (True, cleaned_count, has_iso, total_removed, total_failed, '')
            except Exception as e:
                result = (False, 0, False, 0, 0, str(e))
            self.root.after(0, lambda: self._on_clean_all_done(mode, reg, result))

        threading.Thread(target=worker, daemon=True).start()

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

    def _finish_launch_vault(self, row, reg, chrome_exe, args, cur_ip, vault_token, effective_proxy, expected_country=''):
        return self._start_browser(
            'pid', reg, chrome_exe, row['user_data_dir'], 'Default', args, cur_ip,
            token=vault_token, proxy=effective_proxy, expected_country=expected_country,
        )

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
