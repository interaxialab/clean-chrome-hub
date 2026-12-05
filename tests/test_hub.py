import importlib.util
import json
import os
import shutil
import tempfile
import unittest
import zipfile

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUB_PATH = os.path.join(PROJECT_DIR, 'hub.py')

spec = importlib.util.spec_from_file_location('hub', HUB_PATH)
hub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hub)


class TestCleanChromeHub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_test_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _create_dummy_profile(self, base_dir, name='Profile 1'):
        pdir = os.path.join(base_dir, name)
        for d in ('Network', 'Cache', 'Code Cache', 'GPUCache', 'Service Worker', 'Local Storage', 'Session Storage', 'IndexedDB', 'WebStorage'):
            os.makedirs(os.path.join(pdir, d), exist_ok=True)
        for fp in (
            'Cookies',
            os.path.join('Network', 'Cookies'),
            os.path.join('Network', 'Trust Tokens'),
            os.path.join('Network', 'Device Bound Sessions'),
            os.path.join('Network', 'Network Persistent State'),
            os.path.join('Network', 'Reporting and NEL'),
            'DIPS',
            'Bookmarks',
            'Login Data',
            'History',
        ):
            with open(os.path.join(pdir, fp), 'w', encoding='utf-8') as f:
                f.write('test')
        return pdir

    def test_soft_clean_preserves_sessions_and_user_data(self):
        pdir = self._create_dummy_profile(self.tmp)
        removed, failed = hub.clean_profile_dir(pdir, mode='soft')
        self.assertEqual(failed, 0)
        self.assertGreater(removed, 0)

        for keep_file in (
            'Cookies',
            os.path.join('Network', 'Cookies'),
            os.path.join('Network', 'Trust Tokens'),
            os.path.join('Network', 'Device Bound Sessions'),
            'Bookmarks',
            'Login Data',
            'History',
        ):
            self.assertTrue(os.path.exists(os.path.join(pdir, keep_file)), f'{keep_file} должен сохраниться')
        for keep_dir in ('Local Storage', 'Session Storage', 'IndexedDB', 'WebStorage'):
            self.assertTrue(os.path.isdir(os.path.join(pdir, keep_dir)), f'{keep_dir} должна сохраниться')

        for gone_file in (os.path.join('Network', 'Network Persistent State'), os.path.join('Network', 'Reporting and NEL'), 'DIPS'):
            self.assertFalse(os.path.exists(os.path.join(pdir, gone_file)), f'{gone_file} должен быть удалён')
        for gone_dir in ('Cache', 'Code Cache', 'GPUCache', 'Service Worker'):
            self.assertFalse(os.path.isdir(os.path.join(pdir, gone_dir)), f'{gone_dir} должна быть удалена')

    def test_full_clean_removes_sessions_but_preserves_bookmarks_and_passwords(self):
        pdir = self._create_dummy_profile(self.tmp)
        removed, failed = hub.clean_profile_dir(pdir, mode='full')
        self.assertEqual(failed, 0)
        self.assertGreater(removed, 0)

        for gone_file in ('Cookies', os.path.join('Network', 'Cookies'), os.path.join('Network', 'Trust Tokens'), os.path.join('Network', 'Device Bound Sessions')):
            self.assertFalse(os.path.exists(os.path.join(pdir, gone_file)), f'{gone_file} должен быть удалён')
        for gone_dir in ('Local Storage', 'Session Storage', 'IndexedDB', 'WebStorage', 'Cache', 'Service Worker'):
            self.assertFalse(os.path.isdir(os.path.join(pdir, gone_dir)), f'{gone_dir} должна быть удалена')

        for keep_file in ('Bookmarks', 'Login Data', 'History'):
            self.assertTrue(os.path.exists(os.path.join(pdir, keep_file)), f'{keep_file} должен сохраниться')

    def test_patch_prefs_and_harden_user_data_default_jp(self):
        pdir = os.path.join(self.tmp, 'Profile 2')
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(self.tmp, 'Local State'), 'w', encoding='utf-8') as f:
            json.dump({'variations_country': 'ru', 'variations_geo_level1': 'RU-PRI'}, f)
        with open(os.path.join(pdir, 'Preferences'), 'w', encoding='utf-8') as f:
            json.dump({
                'countryid_at_install': 21077,
                'account_values': {'intl': {'selected_languages': 'ru-RU,ru'}},
                'default_search_provider_data': {'mirrored_template_url_data': {'send_x_geo_header': True}},
            }, f)

        hub.harden_user_data(None, user_data_dir=self.tmp, target_profile=None)

        with open(os.path.join(self.tmp, 'Local State'), encoding='utf-8') as f:
            ls = json.load(f)
        self.assertEqual(ls['variations_country'], 'jp')
        self.assertEqual(ls['variations_geo_level1'], '')
        self.assertEqual(ls['variations_safe_seed_locale'], 'en-US')

        with open(os.path.join(pdir, 'Preferences'), encoding='utf-8') as f:
            pr = json.load(f)
        self.assertEqual(pr['countryid_at_install'], 19024)
        self.assertEqual(pr['intl']['selected_languages'], 'en-US,ja-JP,ja,en')
        self.assertEqual(pr['account_values']['intl']['selected_languages'], 'en-US,ja-JP,ja,en')
        self.assertFalse(pr['default_search_provider_data']['mirrored_template_url_data']['send_x_geo_header'])

    def test_harden_user_data_dynamic_region_nl_and_us(self):
        pdir = os.path.join(self.tmp, 'Default')
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(self.tmp, 'Local State'), 'w', encoding='utf-8') as f:
            json.dump({'variations_country': 'ru'}, f)
        with open(os.path.join(pdir, 'Preferences'), 'w', encoding='utf-8') as f:
            json.dump({'countryid_at_install': 21077}, f)

        nl_reg = hub.build_region_config('NL', iana_tz='Europe/Amsterdam', city='Amsterdam')
        self.assertEqual(nl_reg['chrome_country_id'], 20044)
        self.assertEqual(nl_reg['accept_lang'], 'en-US,nl-NL,nl,en')
        self.assertEqual(nl_reg['win_tz'], 'W. Europe Standard Time')

        hub.harden_user_data(None, user_data_dir=self.tmp, target_profile='Default', region=nl_reg)

        with open(os.path.join(self.tmp, 'Local State'), encoding='utf-8') as f:
            ls = json.load(f)
        self.assertEqual(ls['variations_country'], 'nl')
        self.assertEqual(ls['variations_safe_seed_permanent_consistency_country'], 'nl')

        with open(os.path.join(pdir, 'Preferences'), encoding='utf-8') as f:
            pr = json.load(f)
        self.assertEqual(pr['countryid_at_install'], 20044)
        self.assertEqual(pr['intl']['accept_languages'], 'en-US,nl-NL,nl,en')

        us_reg = hub.build_region_config('US', iana_tz='America/Los_Angeles')
        self.assertEqual(us_reg['chrome_country_id'], 21843)
        self.assertEqual(us_reg['win_tz'], 'Pacific Standard Time')

    def test_country_code_to_chrome_id_formula(self):
        self.assertEqual(hub.country_code_to_chrome_id('JP'), 19024)
        self.assertEqual(hub.country_code_to_chrome_id('RU'), 21077)
        self.assertEqual(hub.country_code_to_chrome_id('US'), 21843)
        self.assertEqual(hub.country_code_to_chrome_id('DE'), 17477)
        self.assertEqual(hub.country_code_to_chrome_id('GB'), 18242)
        self.assertEqual(hub.country_code_to_chrome_id('mt'), (ord('M') << 8) | ord('T'))

    def test_resolve_windows_tz_fallbacks(self):
        valid = {'W. Europe Standard Time', 'Pacific Standard Time', 'Tokyo Standard Time', 'SE Asia Standard Time', 'UTC'}
        offsets = {420: 'SE Asia Standard Time', 0: 'UTC'}
        self.assertEqual(
            hub.resolve_windows_tz('Europe/Amsterdam', 'NL', 3600, valid_tz_ids=valid, offset_map=offsets),
            'W. Europe Standard Time'
        )
        self.assertEqual(
            hub.resolve_windows_tz('America/Los_Angeles', 'US', -28800, valid_tz_ids=valid, offset_map=offsets),
            'Pacific Standard Time'
        )
        self.assertEqual(
            hub.resolve_windows_tz('Unknown/Zone', 'XX', 25200, valid_tz_ids=valid, offset_map=offsets),
            'SE Asia Standard Time'
        )

    def test_google_terms_matches_country(self):
        self.assertTrue(hub._google_terms_matches_country('Japan', 'JP'))
        self.assertTrue(hub._google_terms_matches_country('United States', 'US'))
        self.assertTrue(hub._google_terms_matches_country('Netherlands', 'NL'))
        self.assertFalse(hub._google_terms_matches_country('Russia', 'NL'))
        self.assertFalse(hub._google_terms_matches_country('United States', 'JP'))
        self.assertFalse(hub._google_terms_matches_country('unknown', 'US'))

    def test_config_roundtrip_and_kill_event_consumption(self):
        cfg_path = os.path.join(self.tmp, 'cfg', 'config.json')
        cfg = hub.load_app_config(cfg_path)
        self.assertTrue(cfg['kill_switch'])
        self.assertEqual(cfg['region_mode'], 'AUTO')
        cfg['home_tz'] = 'Russian Standard Time'
        cfg['kill_switch'] = False
        hub.save_app_config(cfg, cfg_path)
        cfg2 = hub.load_app_config(cfg_path)
        self.assertEqual(cfg2['home_tz'], 'Russian Standard Time')
        self.assertFalse(cfg2['kill_switch'])

        ev_path = os.path.join(self.tmp, 'kill_event.json')
        with open(ev_path, 'w', encoding='utf-8') as f:
            json.dump({'reason': 'ip_changed', 'old_ip': '203.0.113.10', 'new_ip': '198.51.100.42'}, f)
        ev = hub.consume_kill_event(ev_path)
        self.assertEqual(ev['old_ip'], '203.0.113.10')
        self.assertEqual(ev['new_ip'], '198.51.100.42')
        self.assertFalse(os.path.exists(ev_path))
        self.assertIsNone(hub.consume_kill_event(ev_path))

    def test_watcher_source_compiles_cleanly(self):
        code = compile(hub.WATCHER_SOURCE, '<clean_chrome_watch>', 'exec')
        self.assertIsNotNone(code)

    def test_parse_cf_trace_and_challenge(self):
        tr = hub._parse_cf_trace('fl=123\nip=203.0.113.5\nloc=NL\ncolo=AMS\n')
        self.assertEqual(tr['loc'], 'NL')
        self.assertEqual(tr['colo'], 'AMS')
        self.assertTrue(hub._is_cf_challenge({'headers': {'cf-mitigated': 'challenge'}, 'body': ''}))
        self.assertTrue(hub._is_cf_challenge({'headers': {}, 'body': '<title>Just a moment...</title>'}))
        self.assertFalse(hub._is_cf_challenge({'headers': {}, 'body': '{"error":"unauthorized"}'}))

    def test_list_profile_dirs_sorting(self):
        for d in ('Profile 10', 'Profile 2', 'Default', 'System Profile', 'Profile 5'):
            os.makedirs(os.path.join(self.tmp, d), exist_ok=True)
        self.assertEqual(hub.list_profile_dirs(self.tmp), ['Default', 'Profile 2', 'Profile 5', 'Profile 10'])

    def test_create_new_profile_dir_and_load_profiles(self):
        os.makedirs(os.path.join(self.tmp, 'Default'), exist_ok=True)
        os.makedirs(os.path.join(self.tmp, 'Profile 3'), exist_ok=True)
        with open(os.path.join(self.tmp, 'Local State'), 'w', encoding='utf-8') as f:
            json.dump({
                'profile': {
                    'info_cache': {
                        'Default': {'name': 'Main', 'user_name': 'main@example.com'},
                        'Profile 5': {'name': 'CachedFive', 'user_name': 'five@example.com'},
                    }
                }
            }, f)

        # Следующий свободный номер должен учитывать и папки, и Local State (Profile 6)
        self.assertEqual(hub.next_free_profile_dir(self.tmp), 'Profile 6')

        de_reg = hub.build_region_config('DE', iana_tz='Europe/Berlin')
        created = hub.create_new_profile_dir('Рабочий DE', user_data_dir=self.tmp, region=de_reg, update_local_state=False)
        self.assertEqual(created['dir'], 'Profile 6')
        self.assertEqual(created['name'], 'Рабочий DE')

        pref_p = os.path.join(self.tmp, 'Profile 6', 'Preferences')
        self.assertTrue(os.path.exists(pref_p))
        with open(pref_p, encoding='utf-8') as f:
            pr = json.load(f)
        self.assertEqual(pr['profile']['name'], 'Рабочий DE')
        self.assertEqual(pr['countryid_at_install'], 17477)
        self.assertEqual(pr['intl']['accept_languages'], 'en-US,de-DE,de,en')

        # Даже без обновления Local State load_profiles должен подхватить Profile 6 с диска
        rows = hub.load_profiles(self.tmp)
        by_dir = {r['dir']: r for r in rows}
        self.assertIn('Profile 6', by_dir)
        self.assertEqual(by_dir['Profile 6']['name'], 'Рабочий DE')
        self.assertEqual(by_dir['Profile 6']['email'], '(без аккаунта)')

    def test_profile_meta_persistence_in_config(self):
        cfg_path = os.path.join(self.tmp, 'cfg', 'config.json')
        cfg = hub.load_app_config(cfg_path)
        self.assertEqual(cfg['profile_meta'], {})
        cfg['profile_meta']['Profile 6'] = {'color': 'purple', 'note': 'Gemini Pro'}
        hub.save_app_config(cfg, cfg_path)
        cfg2 = hub.load_app_config(cfg_path)
        self.assertEqual(cfg2['profile_meta']['Profile 6']['color'], 'purple')
        self.assertEqual(cfg2['profile_meta']['Profile 6']['note'], 'Gemini Pro')

    def test_version_icon_and_bat_crlf(self):
        self.assertEqual(hub.APP_VERSION, '1.4.0')
        with open(os.path.join(PROJECT_DIR, 'VERSION'), 'r', encoding='utf-8') as f:
            self.assertEqual(f.read().strip(), hub.APP_VERSION)
        icon_p = os.path.join(PROJECT_DIR, 'icon.ico')
        self.assertTrue(os.path.exists(icon_p))
        with open(icon_p, 'rb') as f:
            self.assertEqual(f.read(4), b'\x00\x00\x01\x00')
        for fn in os.listdir(PROJECT_DIR):
            if fn.lower().endswith('.bat'):
                with open(os.path.join(PROJECT_DIR, fn), 'rb') as bf:
                    raw = bf.read()
                for i, b in enumerate(raw):
                    if b == 10:
                        self.assertGreater(i, 0, f'Голый LF в начале {fn}')
                        self.assertEqual(raw[i - 1], 13, f'Голый LF без CR в {fn}')
        for ps_name in ('install.ps1', 'uninstall.ps1'):
            with open(os.path.join(PROJECT_DIR, 'installer', ps_name), 'rb') as pf:
                self.assertEqual(pf.read(3), b'\xef\xbb\xbf', f'{ps_name} должен быть в UTF-8 с BOM')

    def test_parse_semver_and_apply_update_from_zip(self):
        self.assertGreater(hub.parse_semver('v1.0.1'), hub.parse_semver('1.0.0'))
        self.assertGreater(hub.parse_semver('1.10.0'), hub.parse_semver('1.2.9'))
        self.assertEqual(hub.parse_semver('v1.0.1'), (1, 0, 1))

        zip_p = os.path.join(self.tmp, 'upd.zip')
        target = os.path.join(self.tmp, 'app_target')
        with zipfile.ZipFile(zip_p, 'w') as zf:
            zf.writestr('CleanChrome_v1.0.1/hub.py', "APP_VERSION = '1.0.1'\n")
            zf.writestr('CleanChrome_v1.0.1/VERSION', '1.0.1\n')
            zf.writestr('CleanChrome_v1.0.1/installer/install.ps1', '# ok\n')

        sha = hub._sha256_file(zip_p)
        with self.assertRaises(RuntimeError):
            hub.apply_update_from_zip(zip_p, target_dir=target, expected_sha256='0' * 64)

        self.assertTrue(hub.apply_update_from_zip(zip_p, target_dir=target, expected_sha256=sha))
        with open(os.path.join(target, 'VERSION'), 'r', encoding='utf-8') as f:
            self.assertEqual(f.read().strip(), '1.0.1')
        self.assertTrue(os.path.exists(os.path.join(target, 'installer', 'install.ps1')))

    def test_chrome_update_detection_and_dynamic_ua(self):
        fake_app = os.path.join(self.tmp, 'ChromeApp')
        os.makedirs(os.path.join(fake_app, '135.0.7049.84'), exist_ok=True)
        os.makedirs(os.path.join(fake_app, '136.0.7103.93'), exist_ok=True)
        fake_exe = os.path.join(fake_app, 'chrome.exe')
        with open(fake_exe, 'w', encoding='utf-8') as f:
            f.write('exe')

        self.assertEqual(hub.get_chrome_version(fake_exe, {}), '136.0.7103.93')
        self.assertIn('Chrome/136.0.0.0', hub.get_chrome_user_agent(fake_exe))
        self.assertFalse(hub.has_pending_chrome_update(fake_exe))

        with open(os.path.join(fake_app, 'new_chrome.exe'), 'w', encoding='utf-8') as f:
            f.write('new')
        self.assertTrue(hub.has_pending_chrome_update(fake_exe))

    def test_google_geo_currency_youtube_captcha_and_eea_parsers(self):
        self.assertEqual(hub._parse_google_terms_country('<div>Country version: <span>Japan</span></div>'), 'Japan')
        self.assertEqual(hub._parse_google_terms_country('Country version: Sweden\n'), 'Sweden')
        self.assertEqual(hub._parse_google_one_country('<body data-x="1" country="JP">'), 'JP')

        # AF_initData валюта должна побеждать статический JSON-LD priceCurrency=USD
        plans_jp = '{"priceCurrency": "USD"} ... ["JPY", 290000000] <span>¥290/mo</span>'
        self.assertEqual(hub._parse_google_one_currency(plans_jp), 'JPY')
        self.assertEqual(hub._parse_google_one_currency('["SGD", 2980000]'), 'SGD')
        self.assertEqual(hub._parse_google_one_currency('["SEK", 19000000]'), 'SEK')
        self.assertEqual(hub._parse_google_one_currency('<span>€1.99/mo</span>'), 'EUR')
        self.assertEqual(hub._parse_google_one_currency('<span>S$2.98/mo</span>'), 'SGD')

        self.assertEqual(hub._parse_youtube_gl('{"INNERTUBE_CONTEXT":{"client":{"GL":"SE"}}}'), 'SE')
        self.assertEqual(hub._parse_youtube_gl('no gl here'), 'unknown')

        lv_ok, lbl_ok, _ = hub._parse_google_search_captcha({'status': 200, 'locations': [], 'body': '<html>weather</html>', 'ttfb_ms': 180})
        self.assertEqual((lv_ok, lbl_ok), ('good', 'Без капчи'))
        lv_cap, lbl_cap, _ = hub._parse_google_search_captcha({'status': 302, 'locations': ['https://www.google.com/sorry/index?continue=...'], 'body': '', 'ttfb_ms': 95})
        self.assertEqual((lv_cap, lbl_cap), ('warn', 'Капча (/sorry/)'))

        lv_se, warn_se = hub._classify_google_region('Sweden', 'SE')
        self.assertEqual(lv_se, 'warn')
        self.assertIn('ЕЭЗ', warn_se)
        self.assertEqual(hub._classify_google_region('United Kingdom', 'GB')[0], 'warn')
        self.assertEqual(hub._classify_google_region('Switzerland', 'CH')[0], 'warn')
        self.assertEqual(hub._classify_google_region('Nigeria', 'NG')[0], 'warn')
        self.assertEqual(hub._classify_google_region('Russia', 'RU')[0], 'bad')
        self.assertEqual(hub._classify_google_region('Japan', 'JP'), ('good', ''))
        self.assertEqual(hub._classify_google_region('Singapore', 'SG'), ('good', ''))

    def test_hardened_updater_zip_slip_ext_core_and_rollback(self):
        target = os.path.join(self.tmp, 'app_safe')
        os.makedirs(os.path.join(target, 'core'), exist_ok=True)
        with open(os.path.join(target, 'hub.py'), 'w', encoding='utf-8') as f:
            f.write("APP_VERSION = '1.0.0'\n")
        with open(os.path.join(target, 'VERSION'), 'w', encoding='utf-8') as f:
            f.write('1.0.0\n')
        backup_dir = os.path.join(self.tmp, 'backup_prev')

        # 1. Zip-Slip должен отклоняться
        slip_zip = os.path.join(self.tmp, 'slip.zip')
        with zipfile.ZipFile(slip_zip, 'w') as zf:
            zf.writestr('CleanChrome_v1.1.0/hub.py', "APP_VERSION = '1.1.0'\n")
            zf.writestr('../evil.py', 'print(1)\n')
        with self.assertRaises(RuntimeError):
            hub.apply_update_from_zip(slip_zip, target_dir=target, backup_dir=backup_dir)

        # 2. Запрещённое расширение (.exe) должно отклоняться
        exe_zip = os.path.join(self.tmp, 'exe.zip')
        with zipfile.ZipFile(exe_zip, 'w') as zf:
            zf.writestr('CleanChrome_v1.1.0/hub.py', "APP_VERSION = '1.1.0'\n")
            zf.writestr('CleanChrome_v1.1.0/malware.exe', b'MZ')
        with self.assertRaises(RuntimeError):
            hub.apply_update_from_zip(exe_zip, target_dir=target, backup_dir=backup_dir)

        # 3. Битый синтаксис в core/*.py должен отклоняться до записи в target
        bad_py_zip = os.path.join(self.tmp, 'bad_py.zip')
        with zipfile.ZipFile(bad_py_zip, 'w') as zf:
            zf.writestr('CleanChrome_v1.1.0/hub.py', "APP_VERSION = '1.1.0'\n")
            zf.writestr('CleanChrome_v1.1.0/core/win_net.py', 'def broken(:\n')
        with self.assertRaises((RuntimeError, SyntaxError)):
            hub.apply_update_from_zip(bad_py_zip, target_dir=target, backup_dir=backup_dir)
        with open(os.path.join(target, 'VERSION'), 'r', encoding='utf-8') as f:
            self.assertEqual(f.read().strip(), '1.0.0')

        # 4. Валидный ZIP с core/*.py ставится и создаёт backup_prev
        good_zip = os.path.join(self.tmp, 'good.zip')
        with zipfile.ZipFile(good_zip, 'w') as zf:
            zf.writestr('CleanChrome_v1.1.0/hub.py', "APP_VERSION = '1.1.0'\n")
            zf.writestr('CleanChrome_v1.1.0/VERSION', '1.1.0\n')
            zf.writestr('CleanChrome_v1.1.0/core/__init__.py', '')
            zf.writestr('CleanChrome_v1.1.0/core/win_net.py', 'X = 1\n')
        self.assertTrue(hub.apply_update_from_zip(good_zip, target_dir=target, backup_dir=backup_dir))
        self.assertTrue(os.path.exists(os.path.join(target, 'core', 'win_net.py')))
        self.assertTrue(os.path.exists(os.path.join(backup_dir, 'hub.py')))

    def test_core_win_system_geoid_and_recovery_state(self):
        from core import win_system
        self.assertEqual(win_system.country_to_win_geoid('JP'), 122)
        self.assertEqual(win_system.country_to_win_geoid('US'), 244)
        self.assertEqual(win_system.country_to_win_geoid('NL'), 176)
        self.assertEqual(win_system.geoid_to_country(122), 'JP')
        self.assertIsNone(win_system.country_to_win_geoid('ZZ'))

        rec_p = os.path.join(self.tmp, 'state', 'timezone_recovery.json')
        self.assertTrue(win_system.write_recovery_state(rec_p, 'Vladivostok Standard Time', 'Tokyo Standard Time', 203, 122))
        self.assertTrue(os.path.exists(rec_p))
        # Если watcher жив — восстановление не должно трогать файл
        res_alive = win_system.recover_after_crash(rec_p, watcher_alive_fn=lambda: True)
        self.assertFalse(res_alive['recovered'])
        self.assertTrue(os.path.exists(rec_p))
        # Если watcher не жив и ОС не на target_tz — файл очищается без изменения ОС
        win_system.write_recovery_state(rec_p, 'SomeHomeTZ', 'ImpossibleFakeTargetTZ_XYZ', 203, 999999)
        res_idle = win_system.recover_after_crash(rec_p, watcher_alive_fn=lambda: False)
        self.assertFalse(res_idle['recovered'])
        self.assertFalse(os.path.exists(rec_p))

    def test_core_win_net_adapter_classification_and_gateway(self):
        from core import win_net
        self.assertTrue(win_net.is_vpn_adapter_info('tun2', 'tun2socks Tunnel', 53, ['198.18.0.1']))
        self.assertTrue(win_net.is_vpn_adapter_info('AmneziaWG', 'Wintun Userspace Tunnel', 53, ['10.8.1.2']))
        self.assertFalse(win_net.is_vpn_adapter_info('vEthernet (WSL)', 'Hyper-V Virtual Ethernet Adapter', 6, ['172.20.0.1']))
        self.assertFalse(win_net.is_vpn_adapter_info('Loopback', 'Software Loopback', 24, ['127.0.0.1']))
        self.assertFalse(win_net.is_vpn_adapter_info('tun0', 'Wintun Tunnel', 53, ['169.254.1.2']))
        # Шлюз обязан отклонять несуществующий адаптер (fail-closed)
        gw_bad = win_net.VPNGatewayServer(if_index=999999, adapter_name='TestDummy')
        with self.assertRaises(RuntimeError):
            gw_bad.start()
        self.assertFalse(gw_bad.is_running)

        # Если на ПК есть активный адаптер, проверяем чистый старт/стоп 127.0.0.1
        active_adapters = win_net.list_active_adapters()
        if active_adapters:
            gw_ok = win_net.VPNGatewayServer(
                if_index=active_adapters[0]['if_index'],
                adapter_name=active_adapters[0]['name'] or 'ActiveTest',
            )
            gw_ok.start()
            try:
                self.assertTrue(gw_ok.is_running)
                self.assertTrue(gw_ok.proxy_url.startswith('http://127.0.0.1:'))
            finally:
                gw_ok.stop()
            self.assertFalse(gw_ok.is_running)

    def test_core_ai_guard_protection_and_snapshot(self):
        from core import ai_guard
        self.assertEqual(ai_guard.sanitize_exe_name(r'C:\Apps\ChatGPT'), 'ChatGPT.exe')
        self.assertTrue(ai_guard.is_protected_process('explorer.exe'))
        self.assertTrue(ai_guard.is_protected_process('wireguard.exe'))
        self.assertTrue(ai_guard.is_protected_process('chrome.exe'))
        self.assertTrue(ai_guard.is_protected_process('python.exe'))
        self.assertFalse(ai_guard.is_protected_process('ChatGPT.exe'))
        self.assertFalse(ai_guard.is_protected_process('Antigravity.exe'))

        norm = ai_guard.normalize_guard_apps({'explorer.exe': True, 'MyAIApp': True, 'ChatGPT.exe': False})
        self.assertNotIn('explorer.exe', norm)
        self.assertTrue(norm['MyAIApp.exe'])
        self.assertFalse(norm['ChatGPT.exe'])

        procs = ai_guard.snapshot_processes()
        self.assertTrue(any(pid == os.getpid() for pid, _ in procs))

    def test_core_vault_and_trash_roundtrip(self):
        from core import vault_trash
        vaults_root = os.path.join(self.tmp, 'vaults')
        trash_root = os.path.join(self.tmp, 'trash')
        jp_reg = hub.build_region_config('JP')

        created = vault_trash.create_vault_profile(
            vaults_root, 'Сейф Gemini',
            patch_prefs_fn=hub.patch_prefs_dict,
            harden_fn=hub.harden_user_data,
            region=jp_reg, chrome_exe=None,
        )
        self.assertTrue(created['is_vault'])
        self.assertTrue(os.path.isdir(created['user_data_dir']))

        listed = vault_trash.list_vault_profiles(vaults_root)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]['name'], 'Сейф Gemini')
        self.assertEqual(listed[0]['vault_id'], created['vault_id'])

        # Перенос в Корзину и восстановление
        meta = vault_trash.move_profile_to_trash(
            trash_root, created['user_data_dir'], kind='vault',
            original_key=created['vault_id'], display_name=created['name'],
            email=created['email'], vaults_root=vaults_root,
        )
        self.assertFalse(os.path.exists(created['user_data_dir']))
        self.assertEqual(len(vault_trash.list_vault_profiles(vaults_root)), 0)
        items = vault_trash.list_trash_items(trash_root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['id'], meta['id'])

        restored = vault_trash.restore_trash_item(trash_root, meta['id'], vaults_root=vaults_root)
        self.assertEqual(restored['original_path'], created['user_data_dir'])
        self.assertTrue(os.path.isdir(created['user_data_dir']))
        self.assertEqual(len(vault_trash.list_vault_profiles(vaults_root)), 1)
        self.assertEqual(len(vault_trash.list_trash_items(trash_root)), 0)

        # CLI --open-url парсинг
        self.assertEqual(hub._parse_cli_open_url(['--open-url', 'https://chatgpt.com']), 'https://chatgpt.com')
        self.assertEqual(hub._parse_cli_open_url(['--open-url=https://claude.ai']), 'https://claude.ai')
        self.assertEqual(hub._parse_cli_open_url([]), '')

    def test_core_ui_oled_tokens_and_headless_widgets(self):
        from core import ui_oled
        self.assertEqual(ui_oled.OLED_TOKENS['bg'], '#000000')
        self.assertIn('accent', ui_oled.OLED_TOKENS)
        self.assertIn('green', ui_oled.OLED_TAG_COLORS)
        self.assertIn('primary', ui_oled.OledButton.VARIANTS)
        self.assertIn('emerald', ui_oled.OledButton.VARIANTS)

    def test_chrome_v130_hardening_and_privacy_audit(self):
        from core import privacy_shield
        jp_reg = hub.build_region_config('JP')
        args = hub.build_chrome_hardening_args(jp_reg, enable_glic=True, block_quic=True, block_speech_api=True)
        self.assertIn('--enforce-webrtc-ip-permission-check', args)
        self.assertIn('--disable-speech-api', args)
        self.assertIn('--disable-quic', args)
        self.assertNotIn('--enable-quic', args)
        disable_flags = [a for a in args if a.startswith('--disable-features=')]
        self.assertEqual(len(disable_flags), 1)
        self.assertIn('WinrtGeolocationImplementation', disable_flags[0])

        pdir = os.path.join(self.tmp, 'Default')
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(pdir, 'Preferences'), 'w', encoding='utf-8') as f:
            json.dump({
                'profile': {'content_settings': {'exceptions': {'geolocation': {'https://evil.test': {'setting': 1}}}}},
                'spellcheck': {'dictionaries': ['ru-RU']},
                'translate_blocked_languages': ['ru', 'en'],
            }, f)
        hub.harden_user_data(None, user_data_dir=self.tmp, target_profile='Default', region=jp_reg, doh_enabled=True)

        audit = privacy_shield.inspect_profile_privacy(self.tmp, profile_dir='Default', target_country='JP')
        self.assertEqual(audit['level'], 'good')
        self.assertTrue(audit['webrtc_full_lock'])
        self.assertTrue(audit['geo_blocked'])
        self.assertEqual(audit['geo_allow_count'], 0)
        self.assertTrue(audit['fonts_blocked'])
        self.assertTrue(audit['bt_blocked'])
        self.assertTrue(audit['doh_secure'])
        self.assertTrue(audit['bg_mode_off'])
        self.assertTrue(audit['dns_prefetch_off'])
        self.assertEqual(audit['issues'], [])

    def test_core_win_proc_and_single_instance(self):
        from core import win_proc
        cmd = win_proc.get_process_cmdline(os.getpid())
        self.assertTrue(bool(cmd))
        mutex_name = f'Local\\CleanChromeHub_TestMutex_{os.getpid()}'
        g1 = win_proc.SingleInstanceGuard(mutex_name)
        g2 = win_proc.SingleInstanceGuard(mutex_name)
        try:
            self.assertTrue(g1.acquire())
            self.assertFalse(g2.acquire())
            self.assertTrue(g2.already_running)
        finally:
            g2.release()
            g1.release()

        sig_p = os.path.join(self.tmp, 'ipc.json')
        self.assertTrue(win_proc.write_ipc_signal(sig_p, {'action': 'show', 'url': 'https://claude.ai'}))
        got = win_proc.consume_ipc_signal(sig_p)
        self.assertEqual(got['url'], 'https://claude.ai')
        self.assertFalse(os.path.exists(sig_p))
        self.assertEqual(hub._parse_cli_flags(['--startup', '--open-url', 'https://chatgpt.com']), {'open_url': 'https://chatgpt.com', 'startup': True})

    def test_core_backup_manager_settings_and_zip_roundtrip(self):
        from core import backup_manager, vault_trash
        cfg_src = {
            'kill_switch': True,
            'chrome_doh': True,
            'block_speech_api': True,
            'profile_meta': {'Profile 1': {'color': 'blue', 'note': 'JP Pro', 'home_country': 'JP'}},
        }
        js_p = os.path.join(self.tmp, 'export.json')
        backup_manager.export_settings_json(cfg_src, js_p, app_version='1.3.0')
        merged = backup_manager.import_settings_json(js_p, {'home_tz': 'UTC', 'profile_meta': {}}, merge=True)
        self.assertEqual(merged['home_tz'], 'UTC')
        self.assertEqual(merged['profile_meta']['Profile 1']['home_country'], 'JP')

        pdir = self._create_dummy_profile(self.tmp, name='Profile 4')
        zip_p = os.path.join(self.tmp, 'prof4.zip')
        res = backup_manager.backup_profile_to_zip(
            {'dir': 'Profile 4', 'name': 'TestAcc', 'email': 'acc@example.com'},
            {'color': 'green', 'note': 'Main', 'home_country': 'US'},
            zip_p, chrome_user_data_dir=self.tmp, app_version='1.3.0',
        )
        self.assertGreater(res['files_added'], 0)
        with zipfile.ZipFile(zip_p, 'r') as zf:
            names = zf.namelist()
            self.assertIn('profile_data/Default/Bookmarks', names)
            self.assertFalse(any('/Cache/' in n or '/Code Cache/' in n for n in names))

        vaults_root = os.path.join(self.tmp, 'restored_vaults')
        restored = backup_manager.restore_profile_from_zip(zip_p, vaults_root)
        self.assertTrue(restored['is_vault'])
        self.assertEqual(restored['restored_meta']['home_country'], 'US')
        self.assertTrue(os.path.exists(os.path.join(restored['user_data_dir'], 'Default', 'Bookmarks')))
        self.assertEqual(len(vault_trash.list_vault_profiles(vaults_root)), 1)

    def test_per_profile_proxy_and_event_log_anonymizer(self):
        from core import chrome_engine, event_log
        self.assertEqual(chrome_engine.normalize_proxy_url(''), '')
        self.assertEqual(chrome_engine.normalize_proxy_url('127.0.0.1:10808'), 'http://127.0.0.1:10808')
        self.assertEqual(chrome_engine.normalize_proxy_url('socks5://127.0.0.1:10808'), 'socks5://127.0.0.1:10808')
        with self.assertRaises(ValueError):
            chrome_engine.normalize_proxy_url('http://bad proxy/path')

        anon = event_log.anonymize_text(r'User C:\Users\Alice\Desktop logged in as alice@example.com')
        self.assertNotIn('alice@example.com', anon)
        self.assertNotIn('Alice', anon)
        self.assertIn('<email>', anon)
        self.assertIn(r'C:\Users\<USER>', anon)

        log_p = os.path.join(self.tmp, 'events.log')
        el = event_log.EventLog(log_p, max_entries=5)
        el.record('launch', 'Opened test@example.com', level='good')
        txt = el.format_text()
        self.assertIn('[launch]', txt)
        self.assertNotIn('test@example.com', txt)
        el.clear()
        self.assertEqual(el.read_recent(), [])

        # Проверяем наличие ключевых open-source файлов
        for fname in ('LICENSE', 'CONTRIBUTING.md', 'AGENTS.md', '.cursorrules'):
            self.assertTrue(os.path.exists(os.path.join(PROJECT_DIR, fname)), f'Отсутствует {fname}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
