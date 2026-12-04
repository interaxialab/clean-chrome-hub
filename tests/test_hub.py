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
        self.assertEqual(hub.APP_VERSION, '1.0.6')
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
