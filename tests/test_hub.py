import gc
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
import zipfile

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUB_PATH = os.path.join(PROJECT_DIR, 'hub.py')
# V15-1: код окна Хаба разделён на hub.py и миксины в core/
HUB_UI_PATHS = [HUB_PATH] + [
    os.path.join(PROJECT_DIR, 'core', n) for n in ('ui_dialogs.py', 'ui_hub_main.py', 'hub_launch.py')
]


def read_hub_ui_sources():
    out = []
    for p in HUB_UI_PATHS:
        with open(p, 'r', encoding='utf-8') as f:
            out.append(f.read())
    return (chr(10) * 2).join(out)

spec = importlib.util.spec_from_file_location('hub', HUB_PATH)
hub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hub)


class HubTestCase(unittest.TestCase):
    """База тестов: закрытое окно Tk держат циклы ссылок, и сборщик мусора мог удалить его в потоке
    следующего теста — процесс падал с Tcl_AsyncDelete. Собираем мусор в главном потоке после каждого теста."""

    def run(self, result=None):
        try:
            return super().run(result)
        finally:
            gc.collect()


class TestCleanChromeHub(HubTestCase):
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
        self.assertEqual(hub.APP_VERSION, '1.9.0')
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
            hub.apply_update_from_zip(zip_p, target_dir=target, expected_sha256='0' * 64,
                                      backup_dir=os.path.join(self.tmp, 'bk'))

        # backup_dir — только во временной папке: значение по умолчанию (BACKUP_DIR) — настоящий
        # бэкап установленного Хаба в %LOCALAPPDATA%, тест не должен его стирать.
        self.assertTrue(hub.apply_update_from_zip(
            zip_p, target_dir=target, expected_sha256=sha, backup_dir=os.path.join(self.tmp, 'bk')))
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
        self.assertEqual(hub._parse_cli_flags(['--startup', '--open-url', 'https://chatgpt.com']), {'open_url': 'https://chatgpt.com', 'profile': '', 'startup': True})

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

        self._create_dummy_profile(self.tmp, name='Profile 4')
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


class TestAuditFixesV141(HubTestCase):
    """Регрессионные тесты на исправления аудита (прокси, lock-файлы, шлюз, апдейтер, Корзина, Win32)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_audit_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- per-profile прокси
    def test_proxy_normalization_is_strict(self):
        from core import chrome_engine as ce
        self.assertEqual(ce.normalize_proxy_url('socks5h://127.0.0.1:1080'), 'socks5://127.0.0.1:1080')
        self.assertEqual(ce.normalize_proxy_url('HTTP://Proxy.Local:8080/'), 'http://Proxy.Local:8080')
        self.assertEqual(ce.normalize_proxy_url('socks5://[::1]:1080'), 'socks5://[::1]:1080')
        for bad in (
            'http://user:pass@127.0.0.1:8080',   # Chrome игнорирует логин/пароль
            'http://127.0.0.1:8080;https=direct', # инъекция правил прокси
            'http://a,b:1',
            'socks5://127.0.0.1',                 # без порта
            'http://127.0.0.1:70000',             # порт вне диапазона
            'ftp://127.0.0.1:21',
        ):
            with self.assertRaises(ValueError, msg=bad):
                ce.normalize_proxy_url(bad)

    def test_proxy_conflict_detection(self):
        from core import chrome_engine as ce
        self.assertFalse(ce.proxy_conflict(None, 'socks5://127.0.0.1:1080'))
        self.assertFalse(ce.proxy_conflict({'proxy': 'socks5://127.0.0.1:1080'}, 'SOCKS5://127.0.0.1:1080'))
        self.assertTrue(ce.proxy_conflict({'proxy': ''}, 'socks5://127.0.0.1:1080'))
        self.assertTrue(ce.proxy_conflict({'proxy': 'http://127.0.0.1:5000'}, ''))
        # lock старой версии без поля proxy -> конфликт (fail-closed)
        self.assertTrue(ce.proxy_conflict({'pid': 1}, ''))
        self.assertIn("'proxy': job.get('proxy', '')", ce.WATCHER_SOURCE)

    # --- lock-файлы watcher
    def _load_watcher_helpers(self):
        from core import chrome_engine as ce
        src = ce.WATCHER_SOURCE.split('job_path = sys.argv[1]')[0]
        ns = {}
        exec(compile(src, 'watcher_helpers', 'exec'), ns)
        return ns

    def test_pid_locks_are_unique_and_peer_glob_excludes_self(self):
        import subprocess
        import sys
        from core import chrome_engine as ce
        a = ce.make_pid_lock_path('vault_ab12cd34', temp_dir=self.tmp)
        b = ce.make_pid_lock_path('vault_ab12cd34', temp_dir=self.tmp)
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.basename(a).startswith(ce.PID_LOCK_PREFIX))
        evil = ce.make_pid_lock_path('..\\..\\x y', temp_dir=self.tmp)
        self.assertEqual(os.path.dirname(evil), self.tmp)

        dead = subprocess.Popen([sys.executable, '-c', 'pass'])
        dead.wait()
        with open(a, 'w', encoding='utf-8') as f:
            lock_meta = {'proxy': ''}
            lock_meta['token'] = os.path.basename(a)[len(ce.PID_LOCK_PREFIX):].rsplit('_', 1)[0]
            f.write(f"{os.getpid()}\n{json.dumps(lock_meta)}\n")
        with open(b, 'w', encoding='utf-8') as f:
            f.write(f'{dead.pid}\n')
        active = ce.read_active_pid_locks(temp_dir=self.tmp)
        self.assertEqual([m['lock_path'] for m in active], [a])
        self.assertEqual(active[0]['token'], 'vault_ab12cd34')

        helpers = self._load_watcher_helpers()
        pattern = ce.pid_lock_glob(self.tmp)
        # Свой lock не считается «соседом»: иначе пояс не вернулся бы никогда
        self.assertFalse(helpers['peer_lock_alive']([pattern], exclude=a))
        # Живой lock другого Сейфа блокирует преждевременный возврат родного пояса
        self.assertTrue(helpers['peer_lock_alive']([pattern], exclude=b))

    # --- конфигурация
    def test_config_sanitization_of_types(self):
        from core import backup_manager, chrome_engine as ce
        cfg_p = os.path.join(self.tmp, 'config.json')
        with open(cfg_p, 'w', encoding='utf-8') as f:
            json.dump({
                'kill_switch': 'false', 'vpn_guard': 0, 'chrome_doh': 'yes',
                'home_geoid': 'abc', 'home_tz': 'Tokyo Standard Time"; calc', 'region_mode': 'jp',
                'profile_meta': {'Profile 1': {'color': 'blue'}, 'Profile 2': 'junk'},
                'ai_guard_apps': ['not', 'a', 'dict'],
            }, f)
        cfg = ce.load_app_config(cfg_p)
        self.assertIs(cfg['kill_switch'], False)
        self.assertIs(cfg['vpn_guard'], False)
        self.assertIs(cfg['chrome_doh'], True)
        self.assertIsNone(cfg['home_geoid'])
        self.assertEqual(cfg['home_tz'], '')
        self.assertEqual(cfg['region_mode'], 'JP')
        self.assertEqual(list(cfg['profile_meta']), ['Profile 1'])
        self.assertIn('ChatGPT.exe', cfg['ai_guard_apps'])

        imp_p = os.path.join(self.tmp, 'import.json')
        with open(imp_p, 'w', encoding='utf-8') as f:
            json.dump({'kill_switch': 'false', 'home_geoid': '122', 'region_mode': 'nonsense'}, f)
        merged = backup_manager.import_settings_json(imp_p, ce.load_app_config(os.path.join(self.tmp, 'none.json')))
        self.assertIs(merged['kill_switch'], False)
        self.assertEqual(merged['home_geoid'], 122)
        self.assertEqual(merged['region_mode'], 'AUTO')

    def test_create_profile_writes_local_state_atomically(self):
        from core import chrome_engine as ce
        ud = os.path.join(self.tmp, 'User Data')
        os.makedirs(ud)
        with open(os.path.join(ud, 'Local State'), 'w', encoding='utf-8') as f:
            json.dump({'profile': {'info_cache': {'Default': {'name': 'Main'}}}}, f)
        ce.create_new_profile_dir('Новый', user_data_dir=ud)
        with open(os.path.join(ud, 'Local State'), 'r', encoding='utf-8') as f:
            ls = json.load(f)
        self.assertEqual(set(ls['profile']['info_cache']), {'Default', 'Profile 1'})
        self.assertFalse(os.path.exists(os.path.join(ud, 'Local State.tmp')))

    # --- VPN-шлюз
    def test_gateway_forward_head_forces_connection_close(self):
        from core import win_net
        head = (
            b'GET http://a.example/x HTTP/1.1\r\nHost: a.example\r\nProxy-Connection: keep-alive\r\n'
            b'Connection: keep-alive\r\nKeep-Alive: timeout=5\r\nCookie: sid=1'
        )
        out = win_net.build_forward_request_head(head, 'GET', '/x', 'HTTP/1.1')
        self.assertTrue(out.startswith(b'GET /x HTTP/1.1\r\n'))
        self.assertTrue(out.endswith(b'\r\n\r\n'))
        low = out.lower()
        self.assertEqual(low.count(b'connection:'), 1)
        self.assertIn(b'Connection: close\r\n', out)
        self.assertNotIn(b'keep-alive', low)
        self.assertIn(b'Host: a.example', out)
        self.assertIn(b'Cookie: sid=1', out)

    def test_gateway_port_is_exclusive_and_stops_cleanly(self):
        import socket
        import sys
        from core import win_net
        adapters = win_net.list_active_adapters()
        if sys.platform != 'win32' or not adapters:
            self.skipTest('Нет активного сетевого адаптера Windows')
        gw = win_net.VPNGatewayServer(if_index=adapters[0]['if_index'], adapter_name='ExclTest')
        gw.start()
        try:
            hijack = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                hijack.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with self.assertRaises(OSError):
                    hijack.bind(('127.0.0.1', gw.port))
            finally:
                hijack.close()
        finally:
            gw.stop()
        gw._accept_thread.join(3)
        self.assertFalse(gw._accept_thread.is_alive())

    # --- апдейтер
    def test_updater_requires_sha256_and_https_github(self):
        from core import updater
        good = {'zip_url': 'https://github.com/o/r/releases/download/v1/CleanChrome_Setup.zip',
                'sums_url': 'https://github.com/o/r/releases/download/v1/SHA256SUMS',
                'sig_url': 'https://github.com/o/r/releases/download/v1/SHA256SUMS.sig',
                'expected_sha256': 'a' * 64}
        self.assertEqual(updater.validate_update_info(good)[3], 'A' * 64)
        for bad in (
            dict(good, sig_url=''),
            dict(good, expected_sha256='xyz'),
            dict(good, zip_url='http://github.com/o/r/x.zip'),
            dict(good, zip_url='https://evil.example/x.zip'),
            dict(good, zip_url=''),
        ):
            with self.assertRaises(RuntimeError):
                updater.validate_update_info(bad)
        self.assertEqual(updater.safe_asset_filename('..\\..\\evil.bat'), 'evil.bat.zip')
        self.assertEqual(updater.safe_asset_filename('CleanChrome_v1.4.1_Setup.zip'), 'CleanChrome_v1.4.1_Setup.zip')

    def test_updater_rollback_removes_newly_created_files(self):
        from unittest import mock
        from core import updater
        zp = os.path.join(self.tmp, 'upd.zip')
        with zipfile.ZipFile(zp, 'w') as zf:
            zf.writestr('pkg/hub.py', 'print(1)\n')
            zf.writestr('pkg/core/zz_new_module.py', 'X = 1\n')
        target = os.path.join(self.tmp, 'app')
        real_copy = shutil.copy2
        calls = {'n': 0}

        def flaky_copy(src, dst, *a, **kw):
            calls['n'] += 1
            if calls['n'] == 2:
                raise OSError('disk full (test)')
            return real_copy(src, dst, *a, **kw)

        with mock.patch.object(updater.shutil, 'copy2', side_effect=flaky_copy):
            with self.assertRaises(OSError):
                updater.apply_update_from_zip(zp, target_dir=target, backup_dir=os.path.join(self.tmp, 'bk'))
        self.assertFalse(os.path.exists(os.path.join(target, 'hub.py')))
        self.assertFalse(os.path.exists(os.path.join(target, 'core', 'zz_new_module.py')))

    # --- Корзина и бэкапы
    def test_trash_rejects_path_traversal_ids(self):
        from core import vault_trash
        trash = os.path.join(self.tmp, 'trash')
        victim = os.path.join(self.tmp, 'victim')
        os.makedirs(trash)
        os.makedirs(victim)
        for bad in ('..\\victim', '../victim', victim, '', None):
            with self.assertRaises(ValueError):
                vault_trash.restore_trash_item(trash, bad)
            self.assertFalse(vault_trash.delete_trash_item_permanently(trash, bad))
        self.assertTrue(os.path.isdir(victim))

    def test_restore_zip_rejects_zip_bomb(self):
        from core import backup_manager
        zp = os.path.join(self.tmp, 'bomb.zip')
        with zipfile.ZipFile(zp, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('profile_data/Default/Bookmarks', b'\0' * (4 * 1024 * 1024))
        vaults = os.path.join(self.tmp, 'vaults')
        with self.assertRaises(RuntimeError):
            backup_manager.restore_profile_from_zip(zp, vaults)
        self.assertEqual([d for d in os.listdir(vaults) if d.startswith('vault_')], [])

    # --- журнал событий и фоновые потоки
    def test_event_log_is_thread_safe(self):
        import threading
        from core import event_log
        el = event_log.EventLog(os.path.join(self.tmp, 'events.log'), max_entries=500)

        def worker(n):
            for i in range(15):
                el.record('t', f'{n}-{i}')

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(el.read_recent(1000)), 90)

    def test_ai_guard_thread_survives_exceptions(self):
        import time
        from unittest import mock
        from core import ai_guard
        calls = {'n': 0}

        def flaky_snapshot():
            calls['n'] += 1
            if calls['n'] in (2, 3):
                raise OSError('snapshot failed (test)')
            return []  # никаких реальных процессов: тест ничего не завершает

        with mock.patch.object(ai_guard, 'snapshot_processes', side_effect=flaky_snapshot):
            g = ai_guard.AIAppGuard(is_vpn_safe_fn=lambda: False, poll_interval=0.01)
            g.set_enabled(True)
            g.start()
            try:
                deadline = time.time() + 3
                while calls['n'] < 6 and time.time() < deadline:
                    time.sleep(0.02)
            finally:
                g.stop()
                g._thread.join(2)
        self.assertGreaterEqual(calls['n'], 6)

    def test_win32_modules_do_not_mutate_global_windll(self):
        import ctypes
        import sys
        if sys.platform != 'win32':
            self.skipTest('Только Windows')
        from core import ai_guard, privacy_shield, win_proc
        ai_guard.snapshot_processes()
        g = win_proc.SingleInstanceGuard(f'Local\\CleanChromeHub_TestMutex2_{os.getpid()}')
        try:
            self.assertTrue(g.acquire())
        finally:
            g.release()
        privacy_shield.get_service_state('lfsvc')  # read-only опрос
        k32 = ctypes.windll.kernel32
        self.assertIs(k32.CreateToolhelp32Snapshot.restype, ctypes.c_int)
        self.assertIsNone(k32.CreateMutexW.argtypes)
        self.assertIsNone(ctypes.windll.advapi32.OpenSCManagerW.argtypes)

    def test_tray_icon_stops_and_releases_thread(self):
        import sys
        import time
        if sys.platform != 'win32':
            self.skipTest('Только Windows')
        from core import win_system
        tray = win_system.Win32TrayIcon(None, 'CleanChrome test', lambda: [], None)
        self.assertTrue(tray.start())
        deadline = time.time() + 3
        while not tray._hwnd and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(tray._hwnd)
        tray.stop()
        tray._thread.join(3)
        self.assertFalse(tray._thread.is_alive())
        self.assertIsNone(tray._hwnd)

    # --- UI
    def test_modal_dialogs_use_oled_buttons(self):
        src = read_hub_ui_sources()
        # Единственный допустимый tk.Button — цветные свотчи меток (динамический bg)
        self.assertEqual(src.count('tk.Button('), 1)


class TestP2Hardening(HubTestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_p2_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- P2-1: DoH DNS через туннель (fail-closed, без системного getaddrinfo)
    def test_p2_1_doh_parser_cache_literal_and_fail_closed(self):
        import socket
        import struct
        from unittest import mock
        from core import win_net

        win_net.clear_doh_cache()

        # 1. Парсер A-записи из заранее собранного DNS wire-format ответа
        tid = 0x1234
        qname = b'\x07example\x03com\x00'
        header = struct.pack('!HHHHHH', tid, 0x8180, 1, 2, 0, 0)
        question = qname + struct.pack('!HH', 1, 1)
        # Первый ответ — CNAME (пропускается), второй — A (93.184.216.34, TTL=120)
        ans_cname = b'\xc0\x0c' + struct.pack('!HHIH', 5, 1, 60, 2) + b'\xc0\x0c'
        ans_a = b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 120, 4) + socket.inet_aton('93.184.216.34')
        wire_resp = header + question + ans_cname + ans_a

        ips, ttl = win_net.parse_dns_a_records(wire_resp, expected_tid=tid)
        self.assertEqual(ips, ['93.184.216.34'])
        self.assertEqual(ttl, 120)
        self.assertEqual(win_net.parse_dns_a_records(wire_resp, expected_tid=0x9999), ([], 0))

        # 2. IPv4-литерал возвращается напрямую без DoH-запроса
        with mock.patch.object(win_net, '_doh_post_via_interface') as m_post:
            self.assertEqual(win_net.resolve_via_doh('1.2.3.4', if_index=7), ['1.2.3.4'])
            m_post.assert_not_called()

        # 3. TTL-кэш: повторный вызов не ходит в сеть
        def fake_post(_doh_ip, wire_q, _if_idx, timeout=4):
            q_tid = struct.unpack('!H', wire_q[:2])[0]
            h = struct.pack('!HHHHHH', q_tid, 0x8180, 1, 1, 0, 0)
            q = b'\x07example\x03com\x00' + struct.pack('!HH', 1, 1)
            a = b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 180, 4) + socket.inet_aton('93.184.216.34')
            return h + q + a

        with mock.patch.object(win_net, '_doh_post_via_interface', side_effect=fake_post) as m_post:
            self.assertEqual(win_net.resolve_via_doh('example.com', if_index=7), ['93.184.216.34'])
            self.assertEqual(win_net.resolve_via_doh('example.com', if_index=7), ['93.184.216.34'])
            self.assertEqual(m_post.call_count, 1)

        # 4. При сбое DoH — fail-closed, socket.getaddrinfo НЕ вызывается
        win_net.clear_doh_cache()
        gw = win_net.VPNGatewayServer(if_index=7, adapter_name='TestTUN')
        with mock.patch.object(win_net, 'is_adapter_up', return_value=True), \
             mock.patch.object(win_net, '_doh_post_via_interface', side_effect=OSError('doh down')), \
             mock.patch.object(socket, 'getaddrinfo', side_effect=AssertionError('getaddrinfo must not be called!')):
            with self.assertRaises(ConnectionError):
                gw._connect_via_vpn('blocked.example', 443)

    # --- P2-2: постоянный порт VPN-шлюза + sanitize gateway_port
    def test_p2_2_gateway_persistent_port_and_config_sanitization(self):
        from core import chrome_engine, win_net

        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': 49152})['gateway_port'], 49152)
        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': '50123'})['gateway_port'], 50123)
        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': 80})['gateway_port'], 0)
        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': 70000})['gateway_port'], 0)
        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': True})['gateway_port'], 0)
        self.assertEqual(chrome_engine.sanitize_app_config({'gateway_port': 'abc'})['gateway_port'], 0)

        adapters = win_net.list_active_adapters()
        if not adapters:
            self.skipTest('Нет активного адаптера для старта шлюза')
        if_idx = adapters[0]['if_index']
        gw1 = win_net.VPNGatewayServer(if_index=if_idx, adapter_name='Persist1')
        p1 = gw1.start()
        gw1.stop()
        if gw1._accept_thread:
            gw1._accept_thread.join(2)

        gw2 = win_net.VPNGatewayServer(if_index=if_idx, adapter_name='Persist2')
        try:
            p2 = gw2.start(preferred_port=p1)
            self.assertEqual(p2, p1)
            # Если порт уже занят, новый шлюз обязан откатиться на случайный свободный порт
            gw3 = win_net.VPNGatewayServer(if_index=if_idx, adapter_name='PersistFallback')
            try:
                p3 = gw3.start(preferred_port=p1)
                self.assertNotEqual(p3, p1)
                self.assertGreaterEqual(p3, 1024)
            finally:
                gw3.stop()
        finally:
            gw2.stop()

    # --- P2-3: DPAPI шифрование ZIP-бэкапов профиля
    def test_p2_3_dpapi_backup_encryption_and_restore(self):
        import sys
        if sys.platform != 'win32':
            self.skipTest('DPAPI доступен только в Windows')
        from core import backup_manager

        secret_cookie = b'SUPER_SECRET_SESSION_COOKIE_1234567890'
        secret_login = b'SQLITE_LOGIN_DATA_SECRET_TOKEN_XYZ'

        enc = backup_manager.dpapi_protect(secret_cookie)
        self.assertNotIn(secret_cookie, enc)
        self.assertEqual(backup_manager.dpapi_unprotect(enc), secret_cookie)
        self.assertEqual(backup_manager.dpapi_unprotect(backup_manager.dpapi_protect(b'')), b'')
        with self.assertRaises(RuntimeError) as ctx:
            backup_manager.dpapi_unprotect(b'corrupted_dpapi_blob')
        self.assertIn('другим пользователем Windows', str(ctx.exception))

        # Создаём профиль с чувствительными файлами и делаем зашифрованный бэкап
        pdir = os.path.join(self.tmp, 'Profile 9')
        os.makedirs(os.path.join(pdir, 'Network'), exist_ok=True)
        with open(os.path.join(pdir, 'Cookies'), 'wb') as f:
            f.write(secret_cookie)
        with open(os.path.join(pdir, 'Network', 'Cookies'), 'wb') as f:
            f.write(secret_cookie)
        with open(os.path.join(pdir, 'Login Data'), 'wb') as f:
            f.write(secret_login)
        with open(os.path.join(pdir, 'Bookmarks'), 'wb') as f:
            f.write(b'{"roots":{}}')

        zip_p = os.path.join(self.tmp, 'enc_backup.zip')
        res = backup_manager.backup_profile_to_zip(
            {'dir': 'Profile 9', 'name': 'SecProf', 'email': 'sec@example.com'},
            {'color': 'blue', 'note': 'DPAPI'},
            zip_p, chrome_user_data_dir=self.tmp, encrypt=True,
        )
        self.assertTrue(res['encrypted'])
        self.assertEqual(res['files_encrypted'], 3)

        with zipfile.ZipFile(zip_p, 'r') as zf:
            names = zf.namelist()
            meta = json.loads(zf.read(backup_manager.BACKUP_META_FILENAME).decode('utf-8'))
            self.assertTrue(meta['encrypted'])
            self.assertIn('profile_data/Default/Cookies.dpapi', names)
            self.assertIn('profile_data/Default/Network/Cookies.dpapi', names)
            self.assertIn('profile_data/Default/Login Data.dpapi', names)
            self.assertNotIn('profile_data/Default/Cookies', names)
            self.assertNotIn(secret_cookie, zf.read('profile_data/Default/Cookies.dpapi'))
            self.assertNotIn(secret_login, zf.read('profile_data/Default/Login Data.dpapi'))

        # Прозрачное восстановление расшифровывает файлы на исходные имена
        vaults_root = os.path.join(self.tmp, 'restored_enc')
        restored = backup_manager.restore_profile_from_zip(zip_p, vaults_root)
        def_dir = os.path.join(restored['user_data_dir'], 'Default')
        with open(os.path.join(def_dir, 'Cookies'), 'rb') as f:
            self.assertEqual(f.read(), secret_cookie)
        with open(os.path.join(def_dir, 'Network', 'Cookies'), 'rb') as f:
            self.assertEqual(f.read(), secret_cookie)
        with open(os.path.join(def_dir, 'Login Data'), 'rb') as f:
            self.assertEqual(f.read(), secret_login)
        self.assertFalse(os.path.exists(os.path.join(def_dir, 'Cookies.dpapi')))

    # --- P2-4: сбор состояния пояса/watcher'ов вне GUI-потока
    def test_p2_4_collect_tz_status_snapshot_pure_function(self):
        from unittest import mock
        from core import chrome_engine

        # 1. Спокойное состояние без watcher'ов — родной пояс выводится автоматически
        with mock.patch.object(chrome_engine, 'get_current_tz', return_value='Russian Standard Time'), \
             mock.patch.object(chrome_engine, 'read_lock_info', return_value=None), \
             mock.patch.object(chrome_engine, 'read_active_pid_locks', return_value=[]), \
             mock.patch.object(chrome_engine, 'lock_alive', return_value=False), \
             mock.patch.object(chrome_engine, 'has_pending_chrome_update', return_value=False):
            snap = chrome_engine.collect_tz_status_snapshot(home_tz='')
        self.assertEqual(snap['tz'], 'Russian Standard Time')
        self.assertEqual(snap['inferred_home_tz'], 'Russian Standard Time')
        self.assertFalse(snap['watcher_alive'])
        self.assertIn('Пояс ОС: Russian Standard Time', snap['label_text'])

        # 2. Активен основной Chrome с Kill-Switch и изолированный Сейф
        with mock.patch.object(chrome_engine, 'get_current_tz', return_value='Tokyo Standard Time'), \
             mock.patch.object(chrome_engine, 'read_lock_info', return_value={'kill_switch': True, 'expected_ip': '198.51.100.1'}), \
             mock.patch.object(chrome_engine, 'read_active_pid_locks', return_value=[{'kill_switch': True, 'expected_ip': '198.51.100.2'}]), \
             mock.patch.object(chrome_engine, 'lock_alive', return_value=False), \
             mock.patch.object(chrome_engine, 'has_pending_chrome_update', return_value=True):
            snap2 = chrome_engine.collect_tz_status_snapshot(home_tz='Vladivostok Standard Time')
        self.assertTrue(snap2['watcher_alive'])
        self.assertEqual(snap2['inferred_home_tz'], '')
        self.assertTrue(snap2['pending_chrome_update'])
        self.assertIn('Kill-Switch: 198.51.100.1', snap2['label_text'])
        self.assertIn('Инкогнито KS: 198.51.100.2', snap2['label_text'])

    # --- P2-5: клавиатура (Tab/Focus/Enter/Space) для OledButton
    def test_p2_5_oled_button_keyboard_focus_and_activation(self):
        import tkinter as tk
        from core import ui_oled

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        try:
            try:
                root.attributes('-alpha', 0.0)
            except tk.TclError:
                pass
            root.geometry('120x60+-32000+-32000')
            hits = []
            btn = ui_oled.OledButton(root, text='OK', command=lambda: hits.append('hit'), variant='primary')
            btn.pack()
            self.assertEqual(str(btn.cget('takefocus')), '1')

            root.deiconify()
            root.update()
            btn.focus_force()
            root.update()
            self.assertTrue(btn._focused)

            btn.event_generate('<Return>')
            root.update()
            btn.event_generate('<space>')
            root.update()
            self.assertEqual(len(hits), 2)

            btn.config(state='disabled')
            self.assertEqual(str(btn.cget('takefocus')), '0')
            self.assertFalse(btn._focused)
            btn.event_generate('<Return>')
            btn.event_generate('<space>')
            root.update()
            self.assertEqual(len(hits), 2)
        finally:
            root.destroy()

    # --- P2-6: quick_check_ip и watcher с прокси профиля
    def test_p2_6_quick_check_ip_proxy_flags(self):
        from unittest import mock
        from core import ip_checker, chrome_engine

        trace_resp = b'fl=1\nip=198.51.100.77\nloc=DE\n'

        # 1) HTTP proxy -> -x
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=trace_resp) as m_co:
            ip, loc = ip_checker.quick_check_ip(timeout=3, proxy='http://127.0.0.1:7890')
        self.assertEqual((ip, loc), ('198.51.100.77', 'DE'))
        cmd = m_co.call_args[0][0]
        self.assertIn('-x', cmd)
        self.assertEqual(cmd[cmd.index('-x') + 1], 'http://127.0.0.1:7890')
        self.assertNotIn('--socks5-hostname', cmd)

        # 2) SOCKS5 proxy -> --socks5-hostname host:port
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=trace_resp) as m_co:
            ip2, loc2 = ip_checker.quick_check_ip(timeout=3, proxy='socks5://127.0.0.1:10808')
        self.assertEqual((ip2, loc2), ('198.51.100.77', 'DE'))
        cmd2 = m_co.call_args[0][0]
        self.assertIn('--socks5-hostname', cmd2)
        self.assertEqual(cmd2[cmd2.index('--socks5-hostname') + 1], '127.0.0.1:10808')
        self.assertNotIn('-x', cmd2)

        # 3) Пустой прокси -> без -x и --socks5-hostname
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=trace_resp) as m_co:
            ip3, _ = ip_checker.quick_check_ip(timeout=2, proxy='')
        self.assertEqual(ip3, '198.51.100.77')
        cmd3 = m_co.call_args[0][0]
        self.assertNotIn('-x', cmd3)
        self.assertNotIn('--socks5-hostname', cmd3)

        # 4) WATCHER_SOURCE проверяет IP через прокси профиля
        compile(chrome_engine.WATCHER_SOURCE, 'watcher.py', 'exec')
        self.assertIn('probe_first_ip(timeout=2, proxy=proxy)', chrome_engine.WATCHER_SOURCE)
        self.assertIn('--socks5-hostname', chrome_engine.WATCHER_SOURCE)

    # --- P2-7: предупреждение о локальном DNS для socks4://
    def test_p2_7_socks4_dns_leak_warning(self):
        from core import chrome_engine as ce

        self.assertEqual(ce.normalize_proxy_url('socks4://127.0.0.1:1080'), 'socks4://127.0.0.1:1080')
        warn = ce.proxy_dns_leak_warning('socks4://127.0.0.1:1080')
        self.assertTrue(bool(warn))
        self.assertIn('DNS', warn)
        self.assertTrue(bool(ce.proxy_dns_leak_warning('SOCKS4://127.0.0.1:1080')))
        for safe_url in ('', None, 'socks5://127.0.0.1:10808', 'http://127.0.0.1:7890', 'https://127.0.0.1:8443'):
            self.assertEqual(ce.proxy_dns_leak_warning(safe_url), '')

    # --- P2-8: сверка региона и прокси в уже открытом Chrome
    def test_p2_8_launch_conflict_proxy_and_region(self):
        from core import chrome_engine as ce

        # Пустой meta -> нет конфликта
        self.assertEqual(ce.launch_conflict(None, 'socks5://127.0.0.1:1080', 'JP'), '')
        self.assertEqual(ce.launch_conflict({}, 'socks5://127.0.0.1:1080', 'JP'), '')

        # Совпадение и прокси, и региона -> ''
        self.assertEqual(
            ce.launch_conflict({'proxy': 'socks5://127.0.0.1:1080', 'region': 'JP'}, 'SOCKS5://127.0.0.1:1080', 'jp'),
            '',
        )
        self.assertEqual(ce.launch_conflict({'proxy': '', 'region': 'NL'}, '', 'NL'), '')

        # Конфликт прокси (в т.ч. приоритетнее региона и fail-closed без поля proxy)
        self.assertEqual(
            ce.launch_conflict({'proxy': '', 'region': 'JP'}, 'socks5://127.0.0.1:1080', 'JP'),
            'proxy',
        )
        self.assertEqual(
            ce.launch_conflict({'proxy': 'http://127.0.0.1:7890', 'region': 'JP'}, 'socks5://127.0.0.1:1080', 'DE'),
            'proxy',
        )
        self.assertEqual(ce.launch_conflict({'pid': 123, 'region': 'JP'}, '', 'JP'), 'proxy')

        # Конфликт региона (другой регион или lock старой версии без поля region -> fail-closed)
        self.assertEqual(ce.launch_conflict({'proxy': '', 'region': 'JP'}, '', 'DE'), 'region')
        self.assertEqual(ce.launch_conflict({'proxy': ''}, '', 'JP'), 'region')
        self.assertEqual(ce.launch_conflict({'proxy': '', 'region': ''}, '', 'US'), 'region')

        # WATCHER_SOURCE пишет region в lock_meta и компилируется
        compile(ce.WATCHER_SOURCE, 'watcher.py', 'exec')
        self.assertIn("'region':", ce.WATCHER_SOURCE)

    def test_p2_review_thread_safety_and_enter_bindings(self):
        import inspect
        src = inspect.getsource(hub.HubApp._on_vpn_tunnel_dropped)
        body_before_handle = src.split('def handle():', 1)[0]
        # Фоновый поток шлюза не должен читать Tk-переменные
        self.assertNotIn('kill_switch_var', body_before_handle)
        self.assertIn('_kill_switch_on', body_before_handle)
        # Enter не запускает установку обновления, не копирует отчёт и не дёргает сеть в инфо-окнах
        self.assertNotIn('<Return>', inspect.getsource(hub.HubApp._show_update_dialog))
        self.assertNotIn('on_copy_anon()', inspect.getsource(hub.HubApp.show_event_log_dialog).split("'<Return>'", 1)[1])
        self.assertNotIn('refresh_ip_async', inspect.getsource(hub.HubApp.show_ip_details).split("'<Return>'", 1)[1])

    # --- R1: гео и выбор региона для профиля со своим прокси
    def test_r1_proxy_geo_and_launch_region_resolution(self):
        from unittest import mock
        from core import chrome_engine as ce, constants, ip_checker

        # 1. check_proxy_geo с socks5:// разбирает trace + ipinfo.io и передаёт --socks5-hostname
        trace_jp = b'fl=1\nip=203.0.113.55\nloc=JP\n'
        ipinfo_jp = b'{"ip":"203.0.113.55","country":"JP","city":"Tokyo","timezone":"Asia/Tokyo"}'
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_jp, ipinfo_jp]) as m_co:
            geo = ip_checker.check_proxy_geo('socks5://127.0.0.1:10808', timeout=4)
        self.assertIsNotNone(geo)
        self.assertEqual(geo['ip'], '203.0.113.55')
        self.assertEqual(geo['country'], 'JP')
        self.assertEqual(geo['iana_tz'], 'Asia/Tokyo')
        self.assertEqual(geo['city'], 'Tokyo')
        self.assertIsNone(geo['utc_offset'])
        cmd_trace = m_co.call_args_list[0][0][0]
        cmd_info = m_co.call_args_list[1][0][0]
        self.assertIn('--socks5-hostname', cmd_trace)
        self.assertEqual(cmd_trace[cmd_trace.index('--socks5-hostname') + 1], '127.0.0.1:10808')
        self.assertIn('--socks5-hostname', cmd_info)

        # 2. check_proxy_geo с http:// передаёт -x и работает даже если ipinfo упал
        trace_de = b'ip=198.51.100.88\nloc=DE\n'
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_de, OSError('timeout')]) as m_co:
            geo2 = ip_checker.check_proxy_geo('http://127.0.0.1:7890', timeout=3)
        self.assertIsNotNone(geo2)
        self.assertEqual(geo2['ip'], '198.51.100.88')
        self.assertEqual(geo2['country'], 'DE')
        cmd_http = m_co.call_args_list[0][0][0]
        self.assertIn('-x', cmd_http)
        self.assertEqual(cmd_http[cmd_http.index('-x') + 1], 'http://127.0.0.1:7890')

        # 3. Мусорный ответ, исключение или пустой прокси -> None
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=b'not a trace'):
            self.assertIsNone(ip_checker.check_proxy_geo('socks5://127.0.0.1:10808'))
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=OSError('refused')):
            self.assertIsNone(ip_checker.check_proxy_geo('socks5://127.0.0.1:10808'))
        self.assertIsNone(ip_checker.check_proxy_geo(''))

        # 4. Чистая функция resolve_launch_region
        sys_nl = {'ipinfo_country': 'NL', 'iana_tz': 'Europe/Amsterdam', 'utc_offset': 3600, 'city': 'Amsterdam'}
        px_jp = {'ip': '203.0.113.55', 'country': 'JP', 'iana_tz': 'Asia/Tokyo', 'utc_offset': 32400, 'city': 'Tokyo'}
        px_ru = {'ip': '198.51.100.1', 'country': 'RU', 'iana_tz': 'Europe/Moscow', 'utc_offset': 10800, 'city': 'Moscow'}

        reg_jp, fb_jp = ce.resolve_launch_region('AUTO', ip_state=sys_nl, proxy_geo=px_jp)
        self.assertEqual(reg_jp['country'], 'JP')
        self.assertEqual(reg_jp['city'], 'Tokyo')
        self.assertFalse(fb_jp)

        reg_us, fb_us = ce.resolve_launch_region('US', ip_state=sys_nl, proxy_geo=px_jp)
        self.assertEqual(reg_us['country'], 'US')
        self.assertFalse(fb_us)

        reg_ru, fb_ru = ce.resolve_launch_region('AUTO', ip_state=sys_nl, proxy_geo=px_ru)
        self.assertEqual(reg_ru['country'], constants.DEFAULT_SAFE_COUNTRY)
        self.assertTrue(fb_ru)

        reg_nl, fb_nl = ce.resolve_launch_region('AUTO', ip_state=sys_nl, proxy_geo=None)
        self.assertEqual(reg_nl['country'], 'NL')
        self.assertFalse(fb_nl)

    # --- R2: постоянное TLS keep-alive соединение к DoH (DoHSession и пул)
    def test_r2_doh_keepalive_session_and_pool(self):
        import socket
        import struct
        import time
        from unittest import mock
        from core import win_net

        def _make_dns_reply(tid, ip_str):
            h = struct.pack('!HHHHHH', tid, 0x8180, 1, 1, 0, 0)
            q = b'\x04test\x07example\x00' + struct.pack('!HH', 1, 1)
            a = b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 120, 4) + socket.inet_aton(ip_str)
            return h + q + a

        class FakeRawSock:
            def __init__(self):
                self.connected_to = None
                self.closed = False
                self.sockopts = []
                self.timeout = None

            def settimeout(self, t):
                self.timeout = t

            def setsockopt(self, lvl, opt, val):
                self.sockopts.append((lvl, opt, val))

            def connect(self, addr):
                self.connected_to = addr

            def close(self):
                self.closed = True

        class FakeTLSSock:
            def __init__(self, raw, script):
                self.raw = raw
                self.script = list(script)
                self.sent = []
                self.closed = False
                self.timeout = None

            def settimeout(self, t):
                self.timeout = t

            def sendall(self, data):
                self.sent.append(data)

            def recv(self, _n):
                if not self.script:
                    raise AssertionError('DoHSession waited for EOF instead of using Content-Length/chunked!')
                item = self.script.pop(0)
                if callable(item):
                    item = item(self.sent[-1])
                if isinstance(item, BaseException):
                    raise item
                return item

            def close(self):
                self.closed = True
                self.raw.close()

        win_net.clear_doh_cache()
        win_net.close_doh_sessions()
        try:
            # 1. Два запроса подряд через resolve_via_doh используют одно соединение (connect = 1)
            #    и читают Content-Length без ожидания EOF
            created_raw = []
            created_tls = []
            ip_plan = ['93.184.216.34', '198.51.100.42']

            def _reply_for_last(raw_http):
                wire_q = raw_http.split(b'\r\n\r\n', 1)[1]
                tid = struct.unpack('!H', wire_q[:2])[0]
                body = _make_dns_reply(tid, ip_plan.pop(0))
                return (
                    f'HTTP/1.1 200 OK\r\nContent-Type: application/dns-message\r\n'
                    f'Content-Length: {len(body)}\r\nConnection: keep-alive\r\n\r\n'
                ).encode('ascii') + body

            def _make_raw(*_a, **_kw):
                s = FakeRawSock()
                created_raw.append(s)
                return s

            def _wrap_reuse(raw, server_hostname=None):
                self.assertEqual(server_hostname, 'cloudflare-dns.com')
                t = FakeTLSSock(raw, [_reply_for_last, _reply_for_last])
                created_tls.append(t)
                return t

            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                 mock.patch.object(win_net.socket, 'socket', side_effect=_make_raw), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', side_effect=_wrap_reuse):
                r1 = win_net.resolve_via_doh('one.example', if_index=7)
                r2 = win_net.resolve_via_doh('two.example', if_index=7)
            self.assertEqual(r1, ['93.184.216.34'])
            self.assertEqual(r2, ['198.51.100.42'])
            self.assertEqual(len(created_raw), 1)
            self.assertEqual(created_raw[0].connected_to, ('1.1.1.1', 443))
            self.assertFalse(created_tls[0].closed)

            # close_doh_sessions() закрывает все сокеты пула
            win_net.close_doh_sessions()
            self.assertTrue(created_tls[0].closed)
            self.assertTrue(created_raw[0].closed)
            self.assertEqual(len(win_net._DOH_SESSIONS), 0)

            # 2. Chunked-ответ разбирается без ожидания EOF
            chunk_body = b'DNS_CHUNKED_PAYLOAD_OK'
            p1, p2 = chunk_body[:10], chunk_body[10:]
            chunked_http = (
                b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'
                + f'{len(p1):x}\r\n'.encode('ascii') + p1 + b'\r\n'
                + f'{len(p2):x}\r\n'.encode('ascii') + p2 + b'\r\n'
                + b'0\r\n\r\n'
            )
            sess_ch = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            raw_ch = FakeRawSock()
            tls_ch = FakeTLSSock(raw_ch, [chunked_http[:28], chunked_http[28:]])
            try:
                with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                     mock.patch.object(win_net.socket, 'socket', return_value=raw_ch), \
                     mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', return_value=tls_ch):
                    got = sess_ch.post(b'\x00\x01query')
                self.assertEqual(got, chunk_body)
            finally:
                sess_ch.close()
            self.assertTrue(tls_ch.closed)

            # 3. Тело > 64 КиБ -> ошибка (и Content-Length, и chunked) + сокет закрывается
            raw_big1 = FakeRawSock()
            tls_big1 = FakeTLSSock(raw_big1, [b'HTTP/1.1 200 OK\r\nContent-Length: 70000\r\n\r\n'])
            sess_big = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                 mock.patch.object(win_net.socket, 'socket', return_value=raw_big1), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', return_value=tls_big1):
                with self.assertRaises(ValueError):
                    sess_big.post(b'\x00\x01q')
            self.assertTrue(tls_big1.closed)

            raw_big2 = FakeRawSock()
            tls_big2 = FakeTLSSock(raw_big2, [b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n10001\r\n'])
            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                 mock.patch.object(win_net.socket, 'socket', return_value=raw_big2), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', return_value=tls_big2):
                with self.assertRaises(ValueError):
                    sess_big.post(b'\x00\x01q')
            self.assertTrue(tls_big2.closed)

            # 4. Обрыв после первого запроса -> 1 переподключ, второй запрос успешен
            reconn_raws = []
            reconn_tls = []
            scripts = [
                [b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nONE', b''],  # 2-й запрос получает EOF
                [b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nTWO'],       # переподключ успешен
            ]

            def _make_raw2(*_a, **_kw):
                s = FakeRawSock()
                reconn_raws.append(s)
                return s

            def _wrap2(raw, server_hostname=None):
                t = FakeTLSSock(raw, scripts.pop(0))
                reconn_tls.append(t)
                return t

            sess_rc = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            try:
                with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                     mock.patch.object(win_net.socket, 'socket', side_effect=_make_raw2), \
                     mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', side_effect=_wrap2):
                    self.assertEqual(sess_rc.post(b'q1'), b'ONE')
                    self.assertEqual(sess_rc.post(b'q2'), b'TWO')
                self.assertEqual(len(reconn_raws), 2)
                self.assertTrue(reconn_tls[0].closed)
                self.assertFalse(reconn_tls[1].closed)

                # 5. Простой > 30 с (lazy-проверка) -> закрытие и переподключение
                raw_idle = FakeRawSock()
                tls_idle = FakeTLSSock(raw_idle, [b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nFRESH'])
                sess_rc._last_used = time.monotonic() - 35.0
                with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                     mock.patch.object(win_net.socket, 'socket', return_value=raw_idle), \
                     mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', return_value=tls_idle):
                    self.assertEqual(sess_rc.post(b'q3'), b'FRESH')
                self.assertTrue(reconn_tls[1].closed)
            finally:
                sess_rc.close()
            self.assertTrue(tls_idle.closed)
        finally:
            win_net.clear_doh_cache()
            win_net.close_doh_sessions()

    # --- D1: пул DoH-сессий (2 на сервер) и повтор только на старом соединении
    def test_d1_doh_pool_no_head_of_line_blocking(self):
        import socket
        import time
        from unittest import mock
        from core import win_net

        class FakeRaw:
            def __init__(self, counter):
                self.counter = counter
                self.closed = False

            def settimeout(self, _t):
                pass

            def setsockopt(self, *_a):
                pass

            def connect(self, _addr):
                self.counter['connect'] += 1

            def close(self):
                self.closed = True

        class FakeTLS:
            def __init__(self, raw, script, counter):
                self.raw = raw
                self.script = list(script)
                self.counter = counter
                self.closed = False

            def settimeout(self, _t):
                pass

            def sendall(self, _data):
                self.counter['sendall'] += 1

            def recv(self, _n):
                item = self.script.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

            def close(self):
                self.closed = True
                self.raw.close()

        win_net.clear_doh_cache()
        win_net.close_doh_sessions()
        try:
            # 1. Свежее соединение получает socket.timeout -> ровно 1 попытка (без повтора)
            cnt1 = {'connect': 0, 'sendall': 0}
            raw1 = FakeRaw(cnt1)
            tls1 = FakeTLS(raw1, [socket.timeout('timed out')], cnt1)
            sess1 = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                 mock.patch.object(win_net.socket, 'socket', return_value=raw1), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', return_value=tls1):
                with self.assertRaises(socket.timeout):
                    sess1.post(b'\x00\x01q', timeout=0.5)
            self.assertEqual(cnt1['connect'], 1)
            self.assertEqual(cnt1['sendall'], 1)
            self.assertTrue(tls1.closed)

            # 2. Протухшее keep-alive соединение -> вторая попытка срабатывает и возвращает ответ
            cnt2 = {'connect': 0, 'sendall': 0}
            scripts2 = [
                [b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK', ConnectionResetError('peer closed')],
                [b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nOK2'],
            ]
            tls_list2 = []

            def _mk_raw2(*_a, **_kw):
                return FakeRaw(cnt2)

            def _mk_tls2(raw, server_hostname=None):
                t = FakeTLS(raw, scripts2.pop(0), cnt2)
                tls_list2.append(t)
                return t

            sess2 = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            try:
                with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                     mock.patch.object(win_net.socket, 'socket', side_effect=_mk_raw2), \
                     mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', side_effect=_mk_tls2):
                    self.assertEqual(sess2.post(b'q1'), b'OK')
                    self.assertEqual(sess2.post(b'q2'), b'OK2')
                self.assertEqual(cnt2['connect'], 2)
                self.assertEqual(cnt2['sendall'], 3)
                self.assertTrue(tls_list2[0].closed)
            finally:
                sess2.close()
            self.assertTrue(tls_list2[1].closed)

            # 3. Первая сессия занята -> запрос лениво создаёт вторую и не ждёт;
            #    обе заняты -> ConnectionError('DoH session busy') за <= timeout
            cnt3 = {'connect': 0, 'sendall': 0}
            created_tls3 = []

            def _mk_raw3(*_a, **_kw):
                return FakeRaw(cnt3)

            def _mk_tls3(raw, server_hostname=None):
                t = FakeTLS(raw, [b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nRES'], cnt3)
                created_tls3.append(t)
                return t

            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7), \
                 mock.patch.object(win_net.socket, 'socket', side_effect=_mk_raw3), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', side_effect=_mk_tls3):
                # Прогреваем 1-ю сессию на if_index=7
                self.assertEqual(win_net._doh_post_via_interface('1.1.1.1', b'q1', 7, timeout=0.5), b'RES')
                pool7 = win_net._DOH_SESSIONS[(7, '1.1.1.1')]
                self.assertEqual(len(pool7), 1)

                # Занимаем 1-ю сессию -> запрос идёт во 2-ю без ожидания
                pool7[0]._lock.acquire()
                try:
                    t0 = time.monotonic()
                    self.assertEqual(win_net._doh_post_via_interface('1.1.1.1', b'q2', 7, timeout=0.5), b'RES')
                    self.assertLess(time.monotonic() - t0, 0.25)
                    self.assertEqual(len(pool7), 2)

                    # Занимаем и 2-ю сессию -> ConnectionError не позже timeout
                    pool7[1]._lock.acquire()
                    try:
                        t1 = time.monotonic()
                        with self.assertRaises(ConnectionError) as ctx:
                            win_net._doh_post_via_interface('1.1.1.1', b'q3', 7, timeout=0.15)
                        elapsed = time.monotonic() - t1
                        self.assertIn('busy', str(ctx.exception).lower())
                        self.assertLess(elapsed, 0.8)
                    finally:
                        win_net._release_doh_session(pool7[1])
                finally:
                    win_net._release_doh_session(pool7[0])

            # 4. close_doh_sessions(if_index=7) закрывает обе сессии if_index=7, не трогая if_index=9
            with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=9), \
                 mock.patch.object(win_net.socket, 'socket', side_effect=_mk_raw3), \
                 mock.patch.object(win_net._DOH_SSL_CTX, 'wrap_socket', side_effect=_mk_tls3):
                self.assertEqual(win_net._doh_post_via_interface('1.1.1.1', b'q9', 9, timeout=0.5), b'RES')

            self.assertEqual(len(created_tls3), 3)
            win_net.close_doh_sessions(if_index=7)
            self.assertTrue(created_tls3[0].closed)
            self.assertTrue(created_tls3[1].closed)
            self.assertFalse(created_tls3[2].closed)
            self.assertNotIn((7, '1.1.1.1'), win_net._DOH_SESSIONS)
            self.assertIn((9, '1.1.1.1'), win_net._DOH_SESSIONS)

            win_net.close_doh_sessions()
            self.assertTrue(created_tls3[2].closed)
            self.assertEqual(len(win_net._DOH_SESSIONS), 0)
        finally:
            win_net.clear_doh_cache()
            win_net.close_doh_sessions()

    # --- D2: fallback utc_offset в check_proxy_geo через ip-api (только при неизвестной зоне и стране)
    def test_d1_closed_doh_session_never_reconnects(self):
        from unittest import mock
        from core import win_net

        with mock.patch.object(win_net, 'get_best_interface_for_ip', return_value=7),                 mock.patch.object(win_net.socket, 'socket') as sock_ctor:
            # Закрыта, пока свободна
            idle = win_net.DoHSession(if_index=7, server_ip='1.1.1.1')
            idle.close()
            with self.assertRaises(ConnectionError):
                idle.post(b'q', timeout=0.2)

            # Закрыта, пока другой поток держит её (ветка close() без блокировки)
            busy = win_net.DoHSession(if_index=7, server_ip='1.0.0.1')
            busy._lock.acquire()
            try:
                busy.close()
            finally:
                busy._lock.release()
            with self.assertRaises(ConnectionError):
                busy.post(b'q', timeout=0.2)

            sock_ctor.assert_not_called()

    def test_d2_proxy_geo_offset_fallback(self):
        from unittest import mock
        from core import chrome_engine as ce, ip_checker

        # 1. Зона и страна известны -> ровно 2 вызова (trace + ipinfo), ip-api НЕ вызывается
        trace_jp = b'ip=203.0.113.10\nloc=JP\n'
        ipinfo_jp = b'{"ip":"203.0.113.10","country":"JP","city":"Tokyo","timezone":"Asia/Tokyo"}'
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_jp, ipinfo_jp]) as m_co:
            geo_jp = ip_checker.check_proxy_geo('socks5://127.0.0.1:10808', timeout=3)
        self.assertIsNotNone(geo_jp)
        self.assertEqual(m_co.call_count, 2)
        for call in m_co.call_args_list:
            cmd = call[0][0]
            self.assertIn('--socks5-hostname', cmd)
            self.assertNotIn('ip-api.com', ' '.join(cmd))

        # 2. Неизвестная зона и страна -> 3-й вызов к ip-api через тот же прокси;
        #    resolve_launch_region подбирает Windows-зону по utc_offset
        trace_uy = b'ip=203.0.113.77\nloc=UY\n'
        ipinfo_uy = b'{"ip":"203.0.113.77","country":"UY","city":"Montevideo","timezone":""}'
        ipapi_uy = b'{"status":"success","countryCode":"UY","timezone":"America/Montevideo","offset":-10800}'
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_uy, ipinfo_uy, ipapi_uy]) as m_co:
            geo_uy = ip_checker.check_proxy_geo('http://127.0.0.1:7890', timeout=3)
        self.assertIsNotNone(geo_uy)
        self.assertEqual(m_co.call_count, 3)
        self.assertEqual(geo_uy['country'], 'UY')
        self.assertEqual(geo_uy['utc_offset'], -10800)
        self.assertEqual(geo_uy['iana_tz'], 'America/Montevideo')
        for call in m_co.call_args_list:
            cmd = call[0][0]
            self.assertIn('-x', cmd)
            self.assertEqual(cmd[cmd.index('-x') + 1], 'http://127.0.0.1:7890')
        self.assertIn('ip-api.com', m_co.call_args_list[2][0][0][-1])

        fake_tzs = ({'Montevideo Standard Time', 'UTC'}, {-180: 'Montevideo Standard Time', 0: 'UTC'})
        with mock.patch.object(ce, 'list_windows_timezones', return_value=fake_tzs):
            reg_uy, fb_uy = ce.resolve_launch_region('AUTO', ip_state=None, proxy_geo=geo_uy)
        self.assertFalse(fb_uy)
        self.assertEqual(reg_uy['country'], 'UY')
        self.assertEqual(reg_uy['win_tz'], 'Montevideo Standard Time')

        # 3. ip-api вернул мусор или упал -> результат не None, utc_offset is None
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_uy, ipinfo_uy, b'<html>err</html>']) as m_co:
            geo_bad = ip_checker.check_proxy_geo('socks5://127.0.0.1:10808', timeout=3)
        self.assertIsNotNone(geo_bad)
        self.assertIsNone(geo_bad['utc_offset'])
        self.assertEqual(m_co.call_count, 3)
        for call in m_co.call_args_list:
            self.assertIn('--socks5-hostname', call[0][0])

        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=[trace_uy, ipinfo_uy, OSError('timeout')]) as m_co:
            geo_err = ip_checker.check_proxy_geo('socks5://127.0.0.1:10808', timeout=3)
        self.assertIsNotNone(geo_err)
        self.assertIsNone(geo_err['utc_offset'])
        self.assertEqual(m_co.call_count, 3)

    # --- E1: пул DoH ждёт освобождения ЛЮБОЙ сессии через Condition
    def test_e1_release_wakes_waiter_of_the_right_server(self):
        import threading
        import time
        from core import win_net

        key_a = (7, '1.1.1.1')
        key_b = (7, '1.0.0.1')
        win_net.close_doh_sessions()
        try:
            held_a = [win_net._acquire_doh_session(*key_a, timeout=0.2) for _ in range(2)]
            held_b = [win_net._acquire_doh_session(*key_b, timeout=0.2) for _ in range(2)]
            got = {}

            def wait_for(key, name):
                t0 = time.monotonic()
                try:
                    sess = win_net._acquire_doh_session(*key, timeout=2.0)
                    got[name] = time.monotonic() - t0
                    win_net._release_doh_session(sess)
                except ConnectionError:
                    got[name] = None

            # Первым ждёт сервер B, чтобы notify() достался именно ему
            tb = threading.Thread(target=wait_for, args=(key_b, 'b'), daemon=True)
            tb.start()
            time.sleep(0.1)
            ta = threading.Thread(target=wait_for, args=(key_a, 'a'), daemon=True)
            ta.start()
            time.sleep(0.1)

            win_net._release_doh_session(held_a[1])
            ta.join(timeout=3)
            self.assertIsNotNone(got.get('a'))
            self.assertLess(got['a'], 0.8)

            for sess in held_b:
                win_net._release_doh_session(sess)
            tb.join(timeout=3)
            win_net._release_doh_session(held_a[0])
        finally:
            win_net.close_doh_sessions()

    def test_e1_doh_pool_waits_for_any_free_session(self):
        import threading
        import time
        from unittest import mock
        from core import win_net

        win_net.clear_doh_cache()
        win_net.close_doh_sessions()
        try:
            with mock.patch.object(win_net.DoHSession, '_post_locked', return_value=b'OK'):
                # 1. Обе сессии заняты; освобождается ВТОРАЯ -> ожидающий поток получает именно вторую < 0.5 с
                s1 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                s2 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                self.assertIsNot(s1, s2)
                res1 = {'sess': None, 'err': None, 'dt': None}

                def waiter1():
                    t0 = time.monotonic()
                    try:
                        res1['sess'] = win_net._acquire_doh_session(7, '1.1.1.1', timeout=2.0)
                    except Exception as e:
                        res1['err'] = e
                    finally:
                        res1['dt'] = time.monotonic() - t0

                th1 = threading.Thread(target=waiter1, daemon=True)
                th1.start()
                time.sleep(0.05)
                win_net._release_doh_session(s2)
                th1.join(timeout=1.5)
                self.assertFalse(th1.is_alive())
                self.assertIsNone(res1['err'])
                self.assertIs(res1['sess'], s2)
                self.assertLess(res1['dt'], 0.5)
                self.assertTrue(s1._lock.locked())
                win_net._release_doh_session(res1['sess'])
                win_net._release_doh_session(s1)

                # 2. Обе заняты и никто не отпускает -> ConnectionError('DoH session busy') за ~timeout
                s1 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                s2 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                try:
                    t0 = time.monotonic()
                    with self.assertRaises(ConnectionError) as ctx:
                        win_net._acquire_doh_session(7, '1.1.1.1', timeout=0.2)
                    dt = time.monotonic() - t0
                    self.assertIn('busy', str(ctx.exception).lower())
                    self.assertLess(dt, 1.0)
                    self.assertGreaterEqual(dt, 0.15)
                finally:
                    win_net._release_doh_session(s2)
                    win_net._release_doh_session(s1)

                # 3. Обе заняты, поток ждёт; close_doh_sessions() будит его раньше timeout без закрытой сессии
                s1 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                s2 = win_net._acquire_doh_session(7, '1.1.1.1', timeout=1.0)
                res3 = {'sess': None, 'err': None, 'dt': None}

                def waiter3():
                    t0 = time.monotonic()
                    try:
                        res3['sess'] = win_net._acquire_doh_session(7, '1.1.1.1', timeout=2.0)
                    except Exception as e:
                        res3['err'] = e
                    finally:
                        res3['dt'] = time.monotonic() - t0

                th3 = threading.Thread(target=waiter3, daemon=True)
                th3.start()
                time.sleep(0.05)
                win_net.close_doh_sessions()
                th3.join(timeout=1.5)
                try:
                    self.assertFalse(th3.is_alive())
                    self.assertLess(res3['dt'], 0.8)
                    if res3['sess'] is not None:
                        self.assertFalse(res3['sess']._closed)
                        self.assertIsNot(res3['sess'], s1)
                        self.assertIsNot(res3['sess'], s2)
                        win_net._release_doh_session(res3['sess'])
                    else:
                        self.assertIsInstance(res3['err'], ConnectionError)
                    self.assertTrue(s1._closed)
                    self.assertTrue(s2._closed)
                finally:
                    win_net._release_doh_session(s2)
                    win_net._release_doh_session(s1)
        finally:
            win_net.clear_doh_cache()
            win_net.close_doh_sessions()

    def test_ip_diagnostics_heuristic_consensus_warp_and_mask(self):
        from unittest import mock
        from core import chrome_engine as ce, ip_checker

        # 1. Эвристика по названию провайдера/ASN (на случай HTTP 429 у API чистоты)
        self.assertEqual(
            ip_checker.detect_provider_heuristic('AS24940 Hetzner Online GmbH'),
            {'hosting_hint': True, 'vpn_hint': False},
        )
        self.assertEqual(
            ip_checker.detect_provider_heuristic('AS14061 DigitalOcean, LLC'),
            {'hosting_hint': True, 'vpn_hint': False},
        )
        self.assertEqual(
            ip_checker.detect_provider_heuristic('Mullvad VPN AB'),
            {'hosting_hint': False, 'vpn_hint': True},
        )
        self.assertEqual(
            ip_checker.detect_provider_heuristic('AS4713 NTT Communications'),
            {'hosting_hint': False, 'vpn_hint': False},
        )
        self.assertEqual(
            ip_checker.detect_provider_heuristic('?'),
            {'hosting_hint': False, 'vpn_hint': False},
        )

        # 2. Консенсус по стране (majority vote >=2) и детектор расхождения гео-баз
        cons = ip_checker.analyze_geo_consensus({
            'ipinfo': {'country': 'DE', 'tz': 'Europe/Berlin'},
            'ipquery': {'country': 'NL', 'tz': 'Europe/Amsterdam'},
            'ip-api': {'country': 'NL', 'tz': 'Europe/Amsterdam'},
            'cloudflare': {'country': 'NL', 'tz': ''},
        })
        self.assertEqual(cons['country'], 'NL')
        self.assertTrue(cons['country_mismatch'])
        self.assertTrue(cons['tz_mismatch'])
        self.assertTrue(cons['mismatch'])
        self.assertIn('ipinfo=DE', cons['mismatch_summary'])
        self.assertIn('ip-api=NL', cons['mismatch_summary'])

        unanimous = ip_checker.analyze_geo_consensus({
            'ipinfo': {'country': 'JP', 'tz': 'Asia/Tokyo'},
            'ip-api': {'country': 'JP', 'tz': 'Asia/Tokyo'},
            'cloudflare': {'country': 'JP', 'tz': ''},
        })
        self.assertEqual(unanimous['country'], 'JP')
        self.assertFalse(unanimous['mismatch'])
        self.assertEqual(unanimous['mismatch_summary'], '')

        empty = ip_checker.analyze_geo_consensus({})
        self.assertEqual(empty['country'], '?')
        self.assertFalse(empty['mismatch'])

        # 3. Статус Cloudflare WARP из /cdn-cgi/trace
        self.assertEqual(ip_checker.parse_cf_warp({'warp': 'on'}), (True, 'on'))
        self.assertEqual(ip_checker.parse_cf_warp({'warp': 'plus'}), (True, 'plus'))
        self.assertEqual(ip_checker.parse_cf_warp({'warp': 'off'}), (False, 'off'))
        self.assertEqual(ip_checker.parse_cf_warp({}), (False, ''))

        # 4. Маскировка IP для скриншотов и санитизация mask_ip_ui в конфиге
        self.assertEqual(ip_checker.mask_ip_address('203.0.113.45'), '203.0.*.*')
        self.assertEqual(ip_checker.mask_ip_address('2001:db8:85a3::8a2e'), '2001:db8:*:*')
        self.assertEqual(ip_checker.mask_ip_address('?'), '?')
        self.assertEqual(ip_checker.mask_ip_address(''), '')
        self.assertIs(ce.sanitize_app_config({'mask_ip_ui': 'true'})['mask_ip_ui'], True)
        self.assertIs(ce.sanitize_app_config({'mask_ip_ui': 'false'})['mask_ip_ui'], False)

        # 5. Интеграция в check_ip_and_ai_services (моки _curl_request, 0 сетевых вызовов):
        #    proxycheck и ipquery в 429 -> эвристика Hetzner срабатывает (VPS*, clean_level='warn'),
        #    консенсус выбирает NL, geo_mismatch=True, cf_warp=True
        def _fake_curl(url, *_a, **_kw):
            base = {'status': 200, 'headers': {}, 'locations': [], 'body': '', 'ttfb_ms': 40, 'error': ''}
            if 'ipinfo.io' in url:
                return dict(base, body='{"ip":"203.0.113.45","country":"DE","city":"Frankfurt","org":"AS24940 Hetzner Online GmbH","timezone":"Europe/Berlin"}')
            if 'ipquery.io' in url:
                return dict(base, status=429, body='rate limited')
            if 'ip-api.com' in url:
                return dict(base, body='{"status":"success","countryCode":"NL","city":"Amsterdam","timezone":"Europe/Amsterdam","offset":3600,"hosting":false,"proxy":false,"mobile":false}')
            if '1.1.1.1/cdn-cgi/trace' in url:
                return dict(base, body='ip=203.0.113.45\nloc=NL\nwarp=on\n')
            if 'proxycheck.io' in url:
                return dict(base, status=429, body='rate limited')
            if 'policies.google.com' in url:
                return dict(base, body='Country version: Netherlands')
            if 'one.google.com' in url:
                return dict(base, body='country="NL" ["EUR", 1999]')
            if 'youtube.com' in url:
                return dict(base, body='"GL":"NL"')
            if '/cdn-cgi/trace' in url:
                return dict(base, body='ip=203.0.113.45\nloc=NL\ncolo=AMS\n')
            return base

        with mock.patch.object(ip_checker, '_curl_request', side_effect=_fake_curl):
            st = ip_checker.check_ip_and_ai_services()
        self.assertEqual(st['ipinfo_country'], 'NL')
        self.assertTrue(st['geo_mismatch'])
        self.assertIn('ipinfo=DE', st['geo_mismatch_summary'])
        self.assertTrue(st['cf_warp'])
        self.assertEqual(st['cf_warp_raw'], 'on')
        self.assertTrue(st['hosting_hint'])
        self.assertEqual(st['ip_short_type'], 'VPS*')
        self.assertEqual(st['clean_level'], 'warn')
        self.assertIn('Hosting*', st['flags'])
        self.assertIn('WARP', st['flags'])



    def test_ip_diagnostics_review_fixes(self):
        from unittest import mock
        from core import ip_checker

        # Синонимы одного пояса в разных базах — не расхождение; разные страны — расхождение стран
        same = ip_checker.analyze_geo_consensus({
            'ipinfo': {'country': 'UA', 'tz': 'Europe/Kyiv'},
            'ip-api': {'country': 'UA', 'tz': 'Europe/Kiev'},
        })
        self.assertFalse(same['tz_mismatch'])
        self.assertFalse(same['mismatch'])
        tz_only = ip_checker.analyze_geo_consensus({
            'ipinfo': {'country': 'US', 'tz': 'America/New_York'},
            'ip-api': {'country': 'US', 'tz': 'America/Chicago'},
        })
        self.assertTrue(tz_only['tz_mismatch'])
        self.assertFalse(tz_only['country_mismatch'])

        # proxycheck.io ответил (residential): эвристика по слову «cloud» в названии ISP не перекрывает API
        def _fake_curl(url, *_a, **_kw):
            base = {'status': 200, 'headers': {}, 'locations': [], 'body': '', 'ttfb_ms': 40, 'error': ''}
            if 'ipinfo.io' in url:
                return dict(base, body='{"ip":"198.51.100.7","country":"NL","city":"Utrecht","org":"AS64500 Example Cloud Fiber BV","timezone":"Europe/Amsterdam"}')
            if 'ipquery.io' in url:
                return dict(base, status=429, body='rate limited')
            if 'ip-api.com' in url:
                return dict(base, body='{"status":"success","countryCode":"NL","timezone":"Europe/Amsterdam","hosting":false,"proxy":false,"mobile":false}')
            if 'proxycheck.io' in url:
                return dict(base, body='{"status":"ok","198.51.100.7":{"proxy":"no","type":"Residential","risk":0}}')
            if '/cdn-cgi/trace' in url:
                return dict(base, body='ip=198.51.100.7' + chr(10) + 'loc=NL' + chr(10))
            return base

        with mock.patch.object(ip_checker, '_curl_request', side_effect=_fake_curl):
            st = ip_checker.check_ip_and_ai_services()
        self.assertFalse(st['hosting_hint'])
        self.assertFalse(st['vpn_hint'])
        self.assertNotIn('Hosting*', st['flags'])
        self.assertFalse(st['geo_country_mismatch'])


class TestV15ProxyPack(HubTestCase):
    """v1.5: L1 (закрепление системного прокси Windows), L3 (запрет локального DNS при прокси)."""

    def test_l1_system_proxy_parsing_and_pinning(self):
        from unittest import mock
        from core import chrome_engine as ce
        import hub

        P = ce.parse_windows_proxy_settings
        self.assertEqual(P({'enable': 1, 'server': '127.0.0.1:10808'}), 'http://127.0.0.1:10808')
        self.assertEqual(P({'enable': 1, 'server': 'http://127.0.0.1:12334'}), 'http://127.0.0.1:12334')
        self.assertEqual(P({'enable': 1, 'server': 'http=127.0.0.1:7890;https=127.0.0.1:7891'}), 'http://127.0.0.1:7891')
        self.assertEqual(P({'enable': 1, 'server': 'http=127.0.0.1:7890'}), 'http://127.0.0.1:7890')
        self.assertEqual(P({'enable': 1, 'server': 'socks=127.0.0.1:1080'}), 'socks5://127.0.0.1:1080')
        self.assertEqual(P({'enable': 0, 'server': '127.0.0.1:10808'}), '')
        self.assertEqual(P({'enable': 1, 'server': '127.0.0.1:10808', 'autoconfig': 'http://127.0.0.1/pac'}), '')
        self.assertEqual(P({'enable': 1, 'server': ''}), '')
        self.assertEqual(P({'enable': 1, 'server': 'ftp=127.0.0.1:21'}), '')
        self.assertEqual(P({'enable': 1, 'server': 'user:pw@127.0.0.1:8080'}), '')  # Chrome не умеет логин в URL
        self.assertEqual(P(None), '')

        app = hub.HubApp.__new__(hub.HubApp)
        app.vpn_guard_var = mock.Mock(get=lambda: True)
        app.vpn_gateway = None
        raw = {'enable': 1, 'server': '127.0.0.1:10808', 'autoconfig': ''}
        with mock.patch.object(hub, 'read_windows_system_proxy', return_value=raw), \
                mock.patch.object(hub, 'get_best_vpn_adapter', return_value=None):
            self.assertEqual(app._pinned_system_proxy(), 'http://127.0.0.1:10808')
            self.assertEqual(app._resolve_profile_proxy_for_check(None), ('http://127.0.0.1:10808', True))
        # TUN-адаптер есть и VPN Guard включён — шлюз приоритетнее системного прокси
        with mock.patch.object(hub, 'read_windows_system_proxy', return_value=raw), \
                mock.patch.object(hub, 'get_best_vpn_adapter', return_value={'if_index': 5}):
            self.assertEqual(app._pinned_system_proxy(), '')
        # Сбой чтения не ломает запуск
        with mock.patch.object(hub, 'read_windows_system_proxy', side_effect=OSError('x')), \
                mock.patch.object(hub, 'get_best_vpn_adapter', return_value=None):
            self.assertEqual(app._pinned_system_proxy(), '')

        from core import win_net
        r = win_net.read_windows_system_proxy.__doc__ or ''
        self.assertIn('ЧТЕНИЕ', r)  # только чтение HKCU, без записи

    def test_l3_host_resolver_rules_with_proxy(self):
        from core import chrome_engine as ce

        a = ce.build_proxy_launch_args('http://127.0.0.1:8080')
        self.assertIn('--proxy-server=http://127.0.0.1:8080', a)
        self.assertIn('--proxy-bypass-list=<-loopback>', a)
        self.assertIn('--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE localhost , EXCLUDE 127.0.0.1', a)
        # Хост прокси всегда в EXCLUDE (иначе Chrome теряет сеть)
        r = ce.host_resolver_rules_for_proxy('socks5://proxy.example.net:1080')
        self.assertIn('EXCLUDE proxy.example.net', r)
        self.assertTrue(r.startswith('MAP * ~NOTFOUND'))
        self.assertEqual(ce.host_resolver_rules_for_proxy('socks4://127.0.0.1:1080'), '')  # SOCKS4 резолвит локально
        self.assertEqual(ce.host_resolver_rules_for_proxy('http://[::1]:8080'), '')
        self.assertEqual(ce.host_resolver_rules_for_proxy('garbage'), '')
        self.assertEqual(ce.build_proxy_launch_args(''), [])
        s4 = ce.build_proxy_launch_args('socks4://127.0.0.1:1080')
        self.assertFalse(any(x.startswith('--host-resolver-rules') for x in s4))

        src = read_hub_ui_sources()
        # Все запуски Chrome с прокси идут через единый построитель флагов
        self.assertNotIn("f'--proxy-server=", src)
        self.assertEqual(src.count('build_proxy_launch_args('), 2)


class TestV16HubSplit(HubTestCase):
    """V15-1: hub.py разделён на миксины; поведение и реэкспорты сохранены."""

    def test_v15_1_hub_modular_dialogs_and_guide(self):
        import builtins
        import importlib
        import symtable
        from core.guide_content import build_guide_sections
        from core.hub_launch import HubLaunchMixin
        from core.ui_dialogs import HubDialogsMixin
        from core.ui_hub_main import HubMainUIMixin

        with open(HUB_PATH, 'r', encoding='utf-8') as f:
            self.assertLess(len(f.read().splitlines()), 1800)
        for mixin in (HubLaunchMixin, HubDialogsMixin, HubMainUIMixin):
            self.assertTrue(issubclass(hub.HubApp, mixin))
        for name in ('show_guide', 'edit_profile_meta_dialog', '_build_ui', '_do_launch_selected', 'clean_selected'):
            self.assertTrue(callable(getattr(hub.HubApp, name)), name)

        sections = build_guide_sections()
        self.assertGreaterEqual(len(sections), 5)
        for title, parts in sections:
            self.assertTrue(title)
            self.assertTrue(parts)

        # Реэкспорт для обратной совместимости (включая имена с подчёркиванием)
        for name in ('_parse_cf_trace', 'harden_user_data', 'load_app_config', 'THEME', 'messagebox', 'apply_oled_titlebar'):
            self.assertTrue(hasattr(hub, name), name)

        # Каждое глобальное имя в вынесенных модулях действительно существует (NameError при открытии окна)
        missing = {}
        for modname in ('core.ui_dialogs', 'core.ui_hub_main', 'core.hub_launch', 'core.guide_content', 'core.hub_env'):
            mod = importlib.import_module(modname)
            with open(mod.__file__, encoding='utf-8') as f:
                table = symtable.symtable(f.read(), mod.__file__, 'exec')

            def walk(t):
                for sym in t.get_symbols():
                    if sym.is_referenced() and (sym.is_global() or t.get_type() == 'module'):
                        n = sym.get_name()
                        if not hasattr(mod, n) and not hasattr(builtins, n):
                            missing.setdefault(modname, set()).add(n)
                for ch in t.get_children():
                    walk(ch)
            walk(table)
        self.assertEqual(missing, {})


class TestV161UpdateDialog(HubTestCase):
    """v1.6.1: кнопка «Скачать и установить» не уходит за край окна обновления."""

    def test_update_dialog_buttons_packed_before_notes(self):
        import types
        import tkinter as tk
        from unittest import mock
        from core import ui_dialogs

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        created = []

        class HiddenToplevel(tk.Toplevel):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self.withdraw()  # до первого цикла событий: окно не появляется на экране
                created.append(self)

            def grab_set(self):
                pass

        try:
            fake = types.SimpleNamespace(root=root, exit_app=lambda: None)
            info = {'latest_version': '9.9.9', 'tag': 'v9.9.9', 'notes': 'строка' + chr(10) * 200}
            with mock.patch.object(tk, 'Toplevel', HiddenToplevel),                     mock.patch.object(ui_dialogs, 'apply_oled_titlebar', lambda _w: None):
                ui_dialogs.HubDialogsMixin._show_update_dialog(fake, info)
            self.assertEqual(len(created), 1)
            dlg = created[0]
            dlg.update_idletasks()
            slaves = dlg.pack_slaves()
            texts = [w for w in slaves if isinstance(w, tk.Text)]
            self.assertEqual(len(texts), 1)
            bars = [w for w in slaves if isinstance(w, tk.Frame) and w.winfo_children()]
            self.assertTrue(bars)
            bar = bars[0]
            # панель с кнопками упакована к низу раньше поля описания — поле не может её вытеснить
            self.assertEqual(bar.pack_info()['side'], 'bottom')
            self.assertLess(slaves.index(bar), slaves.index(texts[0]))
            # длинное описание не раздувает окно: всё помещается в стартовые 440 px
            self.assertLessEqual(dlg.winfo_reqheight(), 440)
            dlg.destroy()
        finally:
            root.update()
            root.destroy()


class TestV16AuthProxy(HubTestCase):
    """V15-2: прокси с логином/паролем — разбор, DPAPI, экспорт без пароля, анонимизация, форвардер."""

    def test_v15_2_proxy_spec_dpapi_storage_and_anonymizer(self):
        import sys
        import tempfile
        import shutil
        from unittest import mock
        from core import chrome_engine as ce
        from core.event_log import anonymize_text
        from core import backup_manager

        sp = ce.parse_proxy_spec('socks5://us%40er:p%3Ass@203.0.113.5:1080')
        self.assertEqual((sp['username'], sp['password'], sp['base_url']), ('us@er', 'p:ss', 'socks5://203.0.113.5:1080'))
        self.assertEqual(ce.parse_proxy_spec('proxy.example.net:8080')['base_url'], 'http://proxy.example.net:8080')
        self.assertIsNone(ce.parse_proxy_spec('  '))
        for bad in ('socks4://u:p@1.1.1.1:1080', 'http://u:p@1.1.1.1:80;x', 'http://u p@1.1.1.1:80',
                    'http://:p@1.1.1.1:80', 'http://nopass@1.1.1.1:80', 'http://u:p@1.1.1.1:99999',
                    'http://u:p@host,evil:80', 'http://u%0a:p@1.1.1.1:80'):
            with self.assertRaises(ValueError, msg=bad):
                ce.parse_proxy_spec(bad)
        # Старый строгий нормализатор не изменился: логин в URL по-прежнему отклоняется
        with self.assertRaises(ValueError):
            ce.normalize_proxy_url('http://u:p@1.1.1.1:80')

        red = anonymize_text('ошибка socks5://alice:S3cr3t@10.0.0.1:1080 и http://bob:x@proxy.example.net:80')
        self.assertNotIn('S3cr3t', red)
        self.assertNotIn('alice', red)
        self.assertIn('socks5://***:***@10.0.0.1:1080', red)

        meta = {'Profile 1': {'color': 'none', 'note': '', 'proxy_url': 'http://1.1.1.1:80',
                              'proxy_auth_dpapi': 'SECRETBLOB', 'proxy_fwd_port': 40000}}
        tmp = tempfile.mkdtemp()
        try:
            dst = os.path.join(tmp, 'cfg.json')
            backup_manager.export_settings_json({'profile_meta': meta}, dst)
            with open(dst, encoding='utf-8') as f:
                raw = f.read()
            self.assertNotIn('SECRETBLOB', raw)
            self.assertNotIn('proxy_fwd_port', raw)
            self.assertIn('http://1.1.1.1:80', raw)
            self.assertEqual(meta['Profile 1']['proxy_auth_dpapi'], 'SECRETBLOB')  # исходный конфиг не тронут
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        if sys.platform == 'win32':
            from core.auth_proxy import encrypt_proxy_auth, decrypt_proxy_auth
            blob = encrypt_proxy_auth('alice', 'пароль:1')
            self.assertNotIn('alice', blob)
            self.assertEqual(decrypt_proxy_auth(blob), ('alice', 'пароль:1'))
            self.assertIsNone(decrypt_proxy_auth('bm90LWRwYXBp'))

        # Хаб: пароль хранится только в DPAPI, в поле — заглушка, заглушка сохраняет старый пароль
        import hub
        H = hub.HubApp
        shown = H._proxy_display_text('socks5://1.2.3.4:1080', ('al@ce', 'pw'))
        self.assertNotIn(':pw@', shown)
        self.assertIn(H._PROXY_PW_PLACEHOLDER, shown)
        self.assertEqual(H._resolve_entered_proxy(shown, ('al@ce', 'pw'))['password'], 'pw')
        with self.assertRaises(ValueError):
            H._resolve_entered_proxy(shown.replace('al%40ce', 'other'), ('al@ce', 'pw'))
        app = H.__new__(H)
        app.cfg = {'profile_meta': {}}
        with mock.patch.object(hub, 'save_app_config'), mock.patch.object(H, 'refresh_list'):
            app._set_profile_meta('Profile 2', proxy_url='http://1.1.1.1:80', proxy_auth='BLOB')
            self.assertEqual(app.cfg['profile_meta']['Profile 2']['proxy_auth_dpapi'], 'BLOB')
            app._set_profile_meta('Profile 2', proxy_url='')
            self.assertNotIn('Profile 2', app.cfg['profile_meta'])  # без прокси пароль не хранится

    def test_v15_2_local_auth_forwarder_http_and_socks5(self):
        import base64
        import socket
        import struct
        import threading
        from core.auth_proxy import LocalAuthProxyForwarder

        seen = {}

        def serve(handler):
            srv = socket.socket()
            srv.bind(('127.0.0.1', 0))
            srv.listen(8)

            def loop():
                while True:
                    try:
                        c, _ = srv.accept()
                    except OSError:
                        return
                    try:
                        c.settimeout(5)
                        handler(c)
                    except Exception as e:
                        seen.setdefault('errors', []).append(repr(e))
                    finally:
                        c.close()
            threading.Thread(target=loop, daemon=True).start()
            return srv

        def read_head(c):
            buf = b''
            while b'\r\n\r\n' not in buf:
                d = c.recv(4096)
                if not d:
                    break
                buf += d
            return buf.decode('latin-1')

        good_auth = 'Basic ' + base64.b64encode(b'alice:s3cret').decode()

        def http_upstream(c):
            head = read_head(c)
            seen.setdefault('http', []).append(head)
            if 'Proxy-Authorization: ' + good_auth not in head:
                c.sendall(b'HTTP/1.1 407 Proxy Authentication Required\r\nContent-Length: 0\r\n\r\n')
                return
            if head.startswith('CONNECT '):
                c.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
                c.sendall(b'TUNNEL:' + c.recv(100))
            else:
                c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok')

        def recv_n(c, n):
            b = b''
            while len(b) < n:
                d = c.recv(n - len(b))
                if not d:
                    raise ConnectionError('eof')
                b += d
            return b

        def socks_upstream(c):
            ver, n = recv_n(c, 2)
            methods = recv_n(c, n)
            c.sendall(b'\x05\x02' if 2 in methods else b'\x05\xff')
            _v, ul = recv_n(c, 2)
            u = recv_n(c, ul)
            pl = recv_n(c, 1)[0]
            pw = recv_n(c, pl)
            ok = (u, pw) == (b'bob', b'pa:ss')
            c.sendall(b'\x01' + (b'\x00' if ok else b'\x01'))
            if not ok:
                return
            _v, _cmd, _r, atyp = recv_n(c, 4)
            seen['socks_atyp'] = atyp
            if atyp == 3:
                ln = recv_n(c, 1)[0]
                seen['socks_host'] = recv_n(c, ln).decode()
            port = struct.unpack('>H', recv_n(c, 2))[0]
            seen['socks_port'] = port
            c.sendall(b'\x05\x00\x00\x01' + bytes(4) + b'\x00\x00')
            data = c.recv(4096)
            seen['socks_payload'] = data
            c.sendall(b'SOCKS:' + data[:20])

        def talk(port, payload, extra=b''):
            cl = socket.create_connection(('127.0.0.1', port), timeout=5)
            try:
                cl.sendall(payload)
                out = b''
                if extra:
                    resp = b''
                    while b'\r\n\r\n' not in resp:
                        resp += cl.recv(4096)
                    out = resp
                    cl.sendall(extra)
                while True:
                    d = cl.recv(4096)
                    if not d:
                        break
                    out += d
                return out
            finally:
                cl.close()

        up_http = serve(http_upstream)
        up_socks = serve(socks_upstream)
        fwds = []
        try:
            hp = up_http.getsockname()[1]
            f1 = LocalAuthProxyForwarder('http', '127.0.0.1', hp, 'alice', 's3cret')
            fwds.append(f1)
            f1.start()
            self.assertTrue(f1.proxy_url.startswith('http://127.0.0.1:'))
            out = talk(f1.port, b'CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n', extra=b'hello')
            self.assertIn(b'200', out.split(b'\r\n')[0])
            self.assertIn(b'TUNNEL:hello', out)
            out = talk(f1.port, b'GET http://example.com/x HTTP/1.1\r\nHost: example.com\r\nProxy-Authorization: Basic Zm9vOmJhcg==\r\nConnection: keep-alive\r\n\r\n')
            self.assertTrue(out.endswith(b'ok'))
            last = seen['http'][-1]
            self.assertEqual(last.count('Proxy-Authorization'), 1)  # чужой заголовок клиента удалён
            self.assertIn('Connection: close', last)

            f2 = LocalAuthProxyForwarder('http', '127.0.0.1', hp, 'alice', 'wrong')
            fwds.append(f2)
            f2.start()
            out = talk(f2.port, b'CONNECT example.com:443 HTTP/1.1\r\n\r\n')
            self.assertTrue(out.startswith(b'HTTP/1.1 502'))  # fail-closed

            sp = up_socks.getsockname()[1]
            f3 = LocalAuthProxyForwarder('socks5', '127.0.0.1', sp, 'bob', 'pa:ss')
            fwds.append(f3)
            f3.start()
            out = talk(f3.port, b'CONNECT gemini.google.com:443 HTTP/1.1\r\n\r\n', extra=b'ping')
            self.assertIn(b'SOCKS:ping', out)
            self.assertEqual(seen['socks_atyp'], 3)  # имя, а не IP: DNS на стороне прокси
            self.assertEqual(seen['socks_host'], 'gemini.google.com')
            self.assertEqual(seen['socks_port'], 443)
            out = talk(f3.port, b'GET http://example.org/a?b=1 HTTP/1.1\r\nHost: example.org\r\nProxy-Authorization: Basic eA==\r\n\r\n')
            self.assertTrue(seen['socks_payload'].startswith(b'GET /a?b=1 HTTP/1.1'))
            self.assertNotIn(b'Proxy-Authorization', seen['socks_payload'])  # сайт не видит заголовки прокси

            f4 = LocalAuthProxyForwarder('socks5', '127.0.0.1', sp, 'bob', 'bad')
            fwds.append(f4)
            f4.start()
            out = talk(f4.port, b'CONNECT example.com:443 HTTP/1.1\r\n\r\n')
            self.assertTrue(out.startswith(b'HTTP/1.1 502'))

            # Предпочтительный порт переиспользуется после перезапуска
            port = f1.port
            f1.stop()
            f5 = LocalAuthProxyForwarder('http', '127.0.0.1', hp, 'alice', 's3cret')
            fwds.append(f5)
            self.assertEqual(f5.start(preferred_port=port), port)
            self.assertFalse(f1.is_running)
            with self.assertRaises(ValueError):
                LocalAuthProxyForwarder('socks4', '127.0.0.1', 1, 'a', 'b')
        finally:
            for f in fwds:
                f.stop()
            up_http.close()
            up_socks.close()
        self.assertNotIn('errors', seen, seen.get('errors'))


class TestV16BrowserFlavors(HubTestCase):
    """V15-8: Chrome / Edge / Brave — конфиг, пути, имя процесса для Kill-Switch, Сейфы и метки."""

    def tearDown(self):
        from core import browsers
        browsers.set_active_browser('chrome')

    def test_v15_8_browser_flavors_config_and_watcher_exe(self):
        import tempfile
        import shutil
        from unittest import mock
        from core import browsers
        from core import chrome_engine as ce

        self.assertEqual(browsers.normalize_browser_key('EDGE'), 'edge')
        self.assertEqual(browsers.normalize_browser_key('chromium'), 'chrome')  # не поддерживается (chrome.exe)
        self.assertEqual(browsers.normalize_browser_key(None), 'chrome')
        cfg = ce.sanitize_app_config({'browser_flavor': 'brave'})
        self.assertEqual(cfg['browser_flavor'], 'brave')
        self.assertEqual(ce.sanitize_app_config({'browser_flavor': 'x; rm'})['browser_flavor'], 'chrome')
        self.assertEqual(ce.sanitize_app_config({})['browser_flavor'], 'chrome')
        from core.backup_manager import PORTABLE_CONFIG_KEYS
        self.assertIn('browser_flavor', PORTABLE_CONFIG_KEYS)

        # Lock основного окна: у Chrome прежний путь, у Edge/Brave — свои
        from core.constants import LOCK_ALL
        self.assertEqual(browsers.lock_all_path('chrome'), LOCK_ALL)
        self.assertEqual(len(set(browsers.all_lock_paths())), 3)

        tmp = tempfile.mkdtemp()
        try:
            pf = os.path.join(tmp, 'PF')
            lad = os.path.join(tmp, 'LAD')
            brave_exe = os.path.join(lad, 'BraveSoftware', 'Brave-Browser', 'Application', 'brave.exe')
            os.makedirs(os.path.dirname(brave_exe))
            open(brave_exe, 'w').close()
            env = {'ProgramFiles': pf, 'ProgramW6432': pf, 'ProgramFiles(x86)': pf, 'LOCALAPPDATA': lad}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(browsers.find_browser_exe('brave'), brave_exe)
                self.assertIsNone(browsers.find_browser_exe('edge'))
                ud = browsers.browser_user_data_dir('brave')
                self.assertTrue(ud.endswith(os.path.join('BraveSoftware', 'Brave-Browser', 'User Data')))
                # Профили ищутся в User Data Brave
                prof = os.path.join(ud, 'Profile 1')
                os.makedirs(prof)
                with open(os.path.join(prof, 'Preferences'), 'w', encoding='utf-8') as f:
                    f.write('{"profile": {"name": "Brave 1"}}')
                rows = ce.load_profiles(ud)
                self.assertEqual([r['dir'] for r in rows], ['Profile 1'])

            # Kill-Switch закрывает процессы именно активного браузера
            browsers.set_active_browser('edge')
            with mock.patch.object(ce.subprocess, 'run') as run:
                ce.kill_all_chrome_processes()
            self.assertIn('msedge.exe', run.call_args[0][0])
            with mock.patch.object(ce, 'get_chrome_pids', return_value=[]) as gp:
                ce.get_running_chrome_pids(exclude_iso=True)
            self.assertEqual(gp.call_args[1]['exe_name'], 'msedge.exe')
        finally:
            browsers.set_active_browser('chrome')
            shutil.rmtree(tmp, ignore_errors=True)

        # Watcher берёт имя процесса из пути exe и отбрасывает мусор
        src = ce.WATCHER_SOURCE
        compile(src, 'watcher', 'exec')
        lines = src.splitlines()
        i = next(n for n, ln in enumerate(lines) if ln.startswith('BROWSER_EXE = os.path.basename'))
        snippet = chr(10).join(lines[i:i + 3])
        for exe, want in (('C:/X/msedge.exe', 'msedge.exe'), ('C:/X/Brave.EXE', 'brave.exe'),
                          ("C:/X/a' or 1=1.exe", 'chrome.exe'), ('', 'chrome.exe')):
            ns = {'os': os, 're': __import__('re'), 'chrome_exe': exe}
            exec(snippet, ns)
            self.assertEqual(ns['BROWSER_EXE'], want, exe)
        self.assertNotIn("'/IM', 'chrome.exe'", src)

    def test_v15_8_vault_remembers_browser_and_meta_namespaced(self):
        import tempfile
        import shutil
        from unittest import mock
        from core import browsers
        from core import vault_trash
        import hub

        tmp = tempfile.mkdtemp()
        try:
            row = vault_trash.create_vault_profile(tmp, 'Edge Vault', patch_prefs_fn=lambda p, region=None: p, browser='edge')
            self.assertEqual(row['browser'], 'edge')
            listed = vault_trash.list_vault_profiles(tmp)
            self.assertEqual(listed[0]['browser'], 'edge')
            legacy = vault_trash.load_vault_index(tmp)
            for v in legacy.values():
                v.pop('browser', None)
            vault_trash.save_vault_index(tmp, legacy)
            self.assertEqual(vault_trash.list_vault_profiles(tmp)[0]['browser'], 'chrome')  # старые Сейфы — Chrome
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        app = hub.HubApp.__new__(hub.HubApp)
        app.cfg = {'profile_meta': {'Profile 1': {'color': 'red', 'note': 'chrome'}}}
        browsers.set_active_browser('edge')
        try:
            self.assertEqual(app._get_profile_meta('Profile 1')['note'], '')  # метка Chrome не «прилипает» к Edge
            with mock.patch.object(hub, 'save_app_config'), mock.patch.object(hub.HubApp, 'refresh_list'):
                app._set_profile_meta('Profile 1', note='edge')
                app._set_profile_meta('vault:vault_abcd1234', note='v')
            self.assertEqual(app.cfg['profile_meta']['edge:Profile 1']['note'], 'edge')
            self.assertEqual(app.cfg['profile_meta']['Profile 1']['note'], 'chrome')
            self.assertIn('vault:vault_abcd1234', app.cfg['profile_meta'])
            self.assertEqual(app._row_browser({'is_vault': True, 'browser': 'brave'}), 'brave')
            self.assertEqual(app._row_browser({'dir': 'Profile 1'}), 'edge')
            self.assertEqual(app._row_exe_name({'is_vault': True}), 'chrome.exe')
        finally:
            browsers.set_active_browser('chrome')


class TestV15ProfileShortcuts(HubTestCase):
    """v1.5: V15-5 — ярлыки профилей на Рабочем столе и ключ --profile (CLI + IPC)."""

    def test_v15_5_ipc_profile_signal_and_shortcut_sanitization(self):
        import sys
        import tempfile
        import shutil
        from unittest import mock
        from core import win_system
        from core.win_proc import consume_ipc_signal, write_ipc_signal
        import hub

        ok = win_system.is_valid_profile_key
        for k in ('Default', 'Profile 1', 'Profile 123', 'vault:vault_1a2b3c4d'):
            self.assertTrue(ok(k), k)
        for k in ('', None, 'Profile', 'Profile 1; calc', '..\\x', 'vault:../x', 'vault:vault_XYZ', 'System Profile',
                  'Default"', 'Profile 1 --x', 'a' * 100):
            self.assertFalse(ok(k), k)

        self.assertEqual(hub._parse_cli_flags(['--profile', 'Profile 2'])['profile'], 'Profile 2')
        self.assertEqual(hub._parse_cli_flags(['--profile=vault:vault_abcd1234'])['profile'], 'vault:vault_abcd1234')
        self.assertEqual(hub._parse_cli_flags(['--profile', '"; rm -rf'])['profile'], '')
        self.assertEqual(hub._parse_cli_flags([])['profile'], '')

        name = win_system.sanitize_shortcut_name('Чистый хром — a<b>:c"d/e\\f|g?h*i.  ')
        for ch in '<>:"/\\|?*':
            self.assertNotIn(ch, name)
        self.assertFalse(name.endswith('.'))
        self.assertEqual(win_system.sanitize_shortcut_name('...'), 'Профиль')
        self.assertLessEqual(len(win_system.sanitize_shortcut_name('x' * 300)), 80)

        tmp = tempfile.mkdtemp()
        try:
            sig = os.path.join(tmp, 'sig.json')
            self.assertTrue(write_ipc_signal(sig, {'action': 'show', 'url': '', 'profile': 'Profile 3'}))
            self.assertEqual(consume_ipc_signal(sig)['profile'], 'Profile 3')
            self.assertFalse(os.path.exists(sig))

            hub_py = os.path.join(tmp, 'hub.py')
            spec = win_system.build_profile_shortcut_spec('Profile 3', 'user@example.com', hub_py, 'C:\\Py\\pythonw.exe', desktop_dir=tmp)
            self.assertEqual(spec['CC_ARGS'], f'"{os.path.abspath(hub_py)}" --profile "Profile 3"')
            self.assertTrue(spec['CC_LNK_NAME'].endswith('.lnk'))
            self.assertEqual(spec['CC_LNK_DIR'], tmp)
            with self.assertRaises(ValueError):
                win_system.build_profile_shortcut_spec('Profile 3" & calc', 't', hub_py, 'p')

            # Пути — только через env, в тексте команды PowerShell их нет
            fake = mock.Mock(returncode=0, stdout=b'', stderr=b'')
            with mock.patch.object(win_system.subprocess, 'run', return_value=fake) as run, \
                    mock.patch.object(win_system.sys, 'platform', 'win32'):
                win_system.create_profile_desktop_shortcut(spec)
            cmd = run.call_args[0][0]
            env = run.call_args[1]['env']
            self.assertNotIn('Profile 3', ' '.join(cmd))
            self.assertNotIn(tmp, ' '.join(cmd))
            self.assertEqual(env['CC_ARGS'], spec['CC_ARGS'])

            # Реальное создание .lnk только во временной папке (не Рабочий стол)
            if sys.platform == 'win32':
                path = win_system.create_profile_desktop_shortcut(spec)
                self.assertTrue(path, win_system._LAST_SHORTCUT_ERROR[0])
                self.assertTrue(os.path.exists(path))
                self.assertEqual(os.path.dirname(os.path.abspath(path)).lower(), os.path.abspath(tmp).lower())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestV15UxPack(HubTestCase):
    """v1.5: V15-4 (уведомления трея, быстрый запуск), V15-7 (закреплённые профили), V15-3 (проверка прокси)."""

    def test_v15_4_tray_notify_clips_and_fails_closed(self):
        import ctypes
        from unittest import mock
        from core import win_system

        self.assertEqual(win_system.clip_tray_text('abc', 63), 'abc')
        long_t = win_system.clip_tray_text('x' * 300, 255)
        self.assertEqual(len(long_t), 255)
        self.assertTrue(long_t.endswith('…'))
        self.assertEqual(win_system.clip_tray_text(None, 10), '')

        tray = win_system.Win32TrayIcon(None, 't', lambda: [], None)
        self.assertFalse(tray.notify('T', 'M'))  # трей не запущен — без исключений

        # Запущенный трей: проверяем структуру вызова без реального всплывающего окна
        captured = {}

        def _fake_notify(msg, nid_ref):
            nid = ctypes.cast(nid_ref, ctypes.POINTER(win_system.NOTIFYICONDATAW)).contents
            captured.update(msg=msg, flags=nid.uFlags, title=nid.szInfoTitle, info=nid.szInfo, lvl=nid.dwInfoFlags)
            return 1

        shell = mock.Mock()
        shell.Shell_NotifyIconW.side_effect = _fake_notify
        tray._running = True
        tray._hwnd = 1
        tray._apis = (mock.Mock(), mock.Mock(), shell)
        with mock.patch.object(win_system.ctypes, 'byref', side_effect=lambda o: ctypes.pointer(o)):
            self.assertTrue(tray.notify('Заголовок' * 20, 'Текст', 'bad'))
        self.assertEqual(captured['msg'], win_system.NIM_MODIFY)
        self.assertEqual(captured['flags'], win_system.NIF_INFO)
        self.assertLessEqual(len(captured['title']), 63)
        self.assertEqual(captured['info'], 'Текст')
        self.assertEqual(captured['lvl'], win_system.NIIF_ERROR)

    def test_v15_7_pinned_meta_sort_and_tray_menu(self):
        from unittest import mock
        import hub

        app = hub.HubApp.__new__(hub.HubApp)
        app.cfg = {'profile_meta': {'Profile 2': {'color': 'none', 'note': '', 'pinned': True},
                                    'Profile 3': {'color': 'none', 'note': '', 'pinned': 'yes'}}}
        app.profiles = [{'dir': d, 'email': f'{d}@x', 'name': d} for d in ('Default', 'Profile 1', 'Profile 2', 'Profile 3')]
        self.assertTrue(app._get_profile_meta('Profile 2')['pinned'])
        self.assertFalse(app._get_profile_meta('Profile 3')['pinned'])  # только строгий True
        self.assertFalse(app._get_profile_meta('Default')['pinned'])

        with mock.patch.object(hub, 'save_app_config'), mock.patch.object(hub.HubApp, 'refresh_list'):
            app._set_profile_meta('Profile 1', pinned=True)
            self.assertEqual(app.cfg['profile_meta']['Profile 1'], {'color': 'none', 'note': '', 'pinned': True})
            app._set_profile_meta('Profile 1', pinned=False)
            self.assertNotIn('Profile 1', app.cfg['profile_meta'])  # пустая мета удаляется
            app._set_profile_meta('Profile 2', note='work')
            self.assertTrue(app.cfg['profile_meta']['Profile 2']['pinned'])  # прочие поля pin не сбрасывают

        self.assertEqual([r['dir'] for r in app._pinned_profiles()], ['Profile 2'])

        # Сортировка списка: закреплённые наверху, порядок остальных сохранён
        app._search_has_placeholder = True
        app.search_var = mock.Mock()
        app.color_filter = 'all'
        app.ip_state = {}
        app.listbox = mock.Mock()
        app._selected_profile = lambda: None
        app.refresh_list()
        self.assertEqual([r['dir'] for r in app.filtered], ['Profile 2', 'Default', 'Profile 1', 'Profile 3'])

        # Меню трея: пункт быстрого запуска закреплённого профиля
        app.ai_guard = mock.Mock(enabled=False)
        app.root = mock.Mock()
        labels = [it[0] for it in app._tray_menu_items() if it]
        self.assertIn('▶  Profile 2@x', labels)

        # Экспорт -> импорт настроек сохраняет pinned
        import tempfile
        import shutil
        from core import backup_manager
        tmp = tempfile.mkdtemp()
        try:
            dst = os.path.join(tmp, 'cfg.json')
            backup_manager.export_settings_json({'profile_meta': {'Profile 5': {'color': 'red', 'note': '', 'pinned': True}}}, dst)
            res = backup_manager.import_settings_json(dst, {'profile_meta': {}}, merge=True)
            self.assertTrue(res['profile_meta']['Profile 5']['pinned'])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_v15_3_proxy_probe_summary(self):
        from core import ip_checker

        txt, lvl = ip_checker.summarize_proxy_probe(None, 120)
        self.assertEqual(lvl, 'bad')
        txt, lvl = ip_checker.summarize_proxy_probe({'ip': '203.0.113.7', 'country': 'JP', 'city': 'Tokyo'}, 812.4)
        self.assertEqual(lvl, 'good')
        self.assertIn('203.0.113.7', txt)
        self.assertIn('JP', txt)
        self.assertIn('812 мс', txt)
        txt, lvl = ip_checker.summarize_proxy_probe({'ip': '203.0.113.7', 'country': 'JP'}, 50, mask=True)
        self.assertNotIn('203.0.113.7', txt)
        txt, lvl = ip_checker.summarize_proxy_probe({'ip': '203.0.113.7', 'country': 'RU'}, 50)
        self.assertEqual(lvl, 'bad')
        txt, lvl = ip_checker.summarize_proxy_probe({'ip': '203.0.113.7', 'country': ''}, None)
        self.assertEqual(lvl, 'warn')
        self.assertNotIn('мс', txt)


class TestV15SecurityPack(HubTestCase):
    """v1.5: L5 (шлюз без частных адресов), L7 (Privacy Sandbox, Shared Dictionary), L2 (утечка IPv6), V15-9 (release.yml)."""

    def test_l5_gateway_blocks_private_linklocal_cgnat_and_loopback_ips(self):
        from unittest import mock
        from core import win_net

        for ip in ('10.0.0.1', '172.16.5.5', '192.168.1.1', '127.0.0.1', '169.254.1.1',
                   '100.64.0.1', '0.0.0.0', '224.0.0.1', '255.255.255.255', '::1', 'fe80::1',
                   '::ffff:192.168.1.1', '', 'not-an-ip'):
            self.assertFalse(win_net.is_public_unicast_ip(ip), ip)
        for ip in ('1.1.1.1', '8.8.8.8', '2606:4700:4700::1111'):
            self.assertTrue(win_net.is_public_unicast_ip(ip), ip)

        gw = win_net.VPNGatewayServer.__new__(win_net.VPNGatewayServer)
        gw.if_index = 7
        gw._tunnel_alive = True
        with mock.patch.object(win_net, 'is_adapter_up', return_value=True), \
                mock.patch.object(win_net, 'resolve_via_doh', return_value=['192.168.1.1']), \
                mock.patch.object(win_net.socket, 'socket') as sock_ctor:
            with self.assertRaises(ConnectionError):
                gw._connect_via_vpn('rebind.example', 80)
            sock_ctor.assert_not_called()

    def test_l7_privacy_sandbox_prefs_and_shared_dictionary_soft_clean(self):
        import tempfile
        import shutil
        from core import chrome_engine as ce
        from core.constants import PROFILE_SOFT_DIRS, PROFILE_TRACE_DIRS

        p = ce.patch_prefs_dict({}, region=ce.build_region_config('JP'))
        ps = p['privacy_sandbox']
        self.assertFalse(ps['apis_enabled_v2'])
        self.assertFalse(ps['m1']['topics_enabled'])
        self.assertFalse(ps['m1']['fledge_enabled'])
        self.assertFalse(ps['m1']['ad_measurement_enabled'])
        self.assertIn('Shared Dictionary', PROFILE_SOFT_DIRS)
        self.assertIn('Shared Dictionary', PROFILE_TRACE_DIRS)

        tmp = tempfile.mkdtemp()
        try:
            sd = os.path.join(tmp, 'Shared Dictionary')
            os.makedirs(sd)
            with open(os.path.join(sd, 'db'), 'w') as f:
                f.write('x')
            with open(os.path.join(tmp, 'Bookmarks'), 'w') as f:
                f.write('{}')
            ce.clean_profile_dir(tmp, mode='soft')
            self.assertFalse(os.path.exists(sd))
            self.assertTrue(os.path.exists(os.path.join(tmp, 'Bookmarks')))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_l2_dual_stack_ipv6_leak_detection(self):
        from unittest import mock
        from core import ip_checker

        a = ip_checker.analyze_ipv6_exposure({'ip': '2001:db8::5', 'loc': 'RU'}, 'NL')
        self.assertTrue(a['exposed'])
        self.assertTrue(a['leak'])
        same = ip_checker.analyze_ipv6_exposure({'ip': '2001:db8::5', 'loc': 'NL'}, 'NL')
        self.assertFalse(same['leak'])
        other = ip_checker.analyze_ipv6_exposure({'ip': '2001:db8::5', 'loc': 'DE'}, 'NL')
        self.assertTrue(other['leak'])
        none = ip_checker.analyze_ipv6_exposure({}, 'NL')
        self.assertFalse(none['exposed'])
        self.assertFalse(none['leak'])
        v4_only = ip_checker.analyze_ipv6_exposure({'ip': '198.51.100.9', 'loc': 'RU'}, 'NL')
        self.assertFalse(v4_only['exposed'])

        def _fake_curl(url, *_a, **_kw):
            base = {'status': 200, 'headers': {}, 'locations': [], 'body': '', 'ttfb_ms': 40, 'error': ''}
            if url == ip_checker.IPV6_TRACE_URL:
                return dict(base, body='ip=2001:db8::5' + chr(10) + 'loc=RU' + chr(10))
            if 'ipinfo.io' in url:
                return dict(base, body='{"ip":"198.51.100.7","country":"NL","city":"Amsterdam","org":"AS64500 Example","timezone":"Europe/Amsterdam"}')
            if 'proxycheck.io' in url:
                return dict(base, body='{"status":"ok","198.51.100.7":{"proxy":"no","type":"Residential","risk":0}}')
            if 'policies.google.com' in url:
                return dict(base, body='Country version: Netherlands')
            if '/cdn-cgi/trace' in url:
                return dict(base, body='ip=198.51.100.7' + chr(10) + 'loc=NL' + chr(10))
            return base

        with mock.patch.object(ip_checker, '_curl_request', side_effect=_fake_curl):
            st = ip_checker.check_ip_and_ai_services()
        self.assertTrue(st['ipv6_exposed'])
        self.assertTrue(st['ipv6_leak'])
        self.assertEqual(st['ipv6_country'], 'RU')
        self.assertFalse(st['ok'])

    def test_v15_9_release_workflow_matches_updater(self):
        from core import updater

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        wf_path = os.path.join(root, '.github', 'workflows', 'release.yml')
        with open(wf_path, encoding='utf-8') as f:
            wf = f.read()
        self.assertIn("tags: ['v*']", wf)
        self.assertIn('APP_VERSION', wf)
        self.assertIn('VERSION', wf)
        self.assertIn('build_release.py', wf)
        self.assertIn('ResourceWarning', wf)
        self.assertIn('CleanChrome_v$($env:VER)_Setup.zip', wf)
        # Автообновлятор выбирает именно этот ассет и берёт SHA-256 из digest GitHub
        assets = [
            {'name': 'CleanChrome_v9.9.9_Setup.exe', 'browser_download_url': 'https://github.com/x/y/releases/download/v9.9.9/CleanChrome_v9.9.9_Setup.exe', 'digest': 'sha256:' + 'b' * 64},
            {'name': 'CleanChrome_v9.9.9_Setup.zip', 'browser_download_url': 'https://github.com/x/y/releases/download/v9.9.9/CleanChrome_v9.9.9_Setup.zip', 'digest': 'sha256:' + 'a' * 64},
        ]
        payload = {'tag_name': 'v9.9.9', 'assets': assets, 'html_url': 'https://github.com/x/y/releases/tag/v9.9.9', 'body': ''}
        import json as _json
        from unittest import mock
        with mock.patch.object(updater, '_curl_request', return_value={'status': 200, 'body': _json.dumps(payload)}):
            info = updater.check_github_update(current_version='1.0.0')
        self.assertTrue(info['update_available'])
        self.assertEqual(info['zip_name'], 'CleanChrome_v9.9.9_Setup.zip')
        self.assertEqual(info['expected_sha256'], 'A' * 64)
        with self.assertRaises(RuntimeError):  # без SHA256SUMS.sig автообновление не ставит релиз
            updater.validate_update_info(info)


class TestVisualsAndSeasonalTheme(HubTestCase):
    """v1.5: «Кольцо защиты» + «Пульс сети» и новогодняя тема (снег) — без реального Chrome/реестра."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_test_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- даты: тема активна до 1 марта 2027 и выключена с этого дня
    def test_seasonal_theme_date_cutoff(self):
        import datetime
        from core import constants, ui_seasonal

        self.assertEqual(constants.SEASONAL_THEME_END_DATE, datetime.date(2027, 3, 1))
        avail = ui_seasonal.seasonal_theme_available
        self.assertTrue(avail(datetime.date(2026, 12, 6)))
        self.assertTrue(avail(datetime.date(2027, 2, 28)))
        self.assertTrue(avail(datetime.datetime(2027, 2, 28, 23, 59, 59)))
        self.assertFalse(avail(datetime.date(2027, 3, 1)))
        self.assertFalse(avail(datetime.datetime(2027, 3, 1, 0, 0, 1)))
        self.assertFalse(avail(datetime.date(2028, 1, 1)))

        enabled = ui_seasonal.seasonal_theme_enabled
        before, after = datetime.date(2027, 1, 15), datetime.date(2027, 3, 1)
        self.assertTrue(enabled({}, before))                      # по умолчанию ВКЛ
        self.assertTrue(enabled({'seasonal_theme': True}, before))
        self.assertFalse(enabled({'seasonal_theme': False}, before))  # пользователь выключил
        self.assertFalse(enabled({'seasonal_theme': True}, after))    # дата истекла
        self.assertFalse(enabled(None, after))

    # --- переключатель сохраняется в config.json через sanitize_app_config
    def test_seasonal_toggle_persisted_and_sanitized(self):
        from core import backup_manager, chrome_engine as ce

        cfg_path = os.path.join(self.tmp, 'config.json')
        self.assertTrue(ce.load_app_config(cfg_path)['seasonal_theme'])
        self.assertFalse(ce.sanitize_app_config({'seasonal_theme': 'false'})['seasonal_theme'])
        self.assertTrue(ce.sanitize_app_config({'seasonal_theme': '1'})['seasonal_theme'])
        self.assertTrue(ce.sanitize_app_config({'seasonal_theme': 'мусор'}, {'seasonal_theme': True})['seasonal_theme'])

        cfg = ce.load_app_config(cfg_path)
        cfg['seasonal_theme'] = False
        ce.save_app_config(cfg, cfg_path)
        self.assertFalse(ce.load_app_config(cfg_path)['seasonal_theme'])
        with open(cfg_path, 'w', encoding='utf-8') as f:
            json.dump({'seasonal_theme': 'false'}, f)
        self.assertIs(ce.load_app_config(cfg_path)['seasonal_theme'], False)
        self.assertIn('seasonal_theme', backup_manager.PORTABLE_CONFIG_KEYS)

    # --- снег копится местами на уступах и не превышает предел
    def test_snowfield_accumulates_on_ledges(self):
        import random
        from core import ui_seasonal

        fld = ui_seasonal.SnowField(400, 300, max_flakes=120, rng=random.Random(42), max_pile=9.0)
        fld.set_ledges([('card', 20, 380, 120), ('btn', 40, 200, 260)])
        self.assertEqual(fld.total_snow, 0)
        for _ in range(3000):
            fld.step(0.05)
        self.assertGreater(fld.ledges['card'].total, 0)
        for led in fld.ledges.values():
            for i, h in enumerate(led.heights):
                self.assertLessEqual(h, led.cap(i) + 1e-9)
                self.assertLessEqual(h, 9.0 + 1e-9)
            self.assertGreater(max(led.stick) - min(led.stick), 0.2)  # «местами», не ровным слоем
            for clump in led.clumps():
                self.assertGreaterEqual(len(clump), 8)
                self.assertEqual((clump[1], clump[-1]), (led.y, led.y))  # шапка стоит на краю уступа
            pts = led.outline()
            if pts:
                self.assertEqual(pts[1], led.y)
                self.assertTrue(all(pts[k] <= led.y for k in range(1, len(pts), 2)))

        # Уступ на месте — снег сохраняется; уступ сдвинулся (раскладка) — новый пустой
        card = fld.ledges['card']
        fld.set_ledges([('card', 20, 380, 120)])
        self.assertIs(fld.ledges['card'], card)
        self.assertNotIn('btn', fld.ledges)
        fld.set_ledges([('card', 20, 380, 150)])
        self.assertEqual(fld.ledges['card'].total, 0)

    # --- снег смахивается курсором и разлетается хлопьями
    def test_snowfield_sweep_removes_snow(self):
        import random
        from core import ui_seasonal

        fld = ui_seasonal.SnowField(400, 300, max_flakes=0, rng=random.Random(1))
        fld.set_ledges([('card', 0, 400, 100)])
        led = fld.ledges['card']
        for x in range(0, 400, 4):
            for _ in range(30):
                fld.deposit('card', x, 1.0)
        before = led.total
        self.assertGreater(before, 0)

        self.assertEqual(fld.sweep(200, 20, 600, 0), 0)  # далеко над сугробом — не трогаем
        self.assertEqual(fld.sweep(200, 200, 600, 0), 0)  # ниже уступа — не трогаем
        removed = fld.sweep(200, 97, 600, 0, radius=26)
        self.assertGreater(removed, 0)
        self.assertAlmostEqual(led.total, before - removed, places=6)
        self.assertLess(led.height_at(200), 0.5)
        self.assertGreater(led.height_at(20), 0.5)  # снег вдали от курсора остался
        self.assertTrue(fld.puffs)
        self.assertGreater(sum(p[2] for p in fld.puffs), 0)  # летят по направлению взмаха
        for x in range(0, 420, 10):
            fld.sweep(x, 97, 800, 0)
        self.assertLess(led.total, 1.0)
        for _ in range(60):
            fld.step(0.05)
        self.assertEqual(fld.puffs, [])  # хлопья улетели/упали и исчезли
        self.assertFalse(fld.deposit('nope', 10))
        self.assertFalse(fld.deposit('card', 999))

    # --- графика статуса: кольцо защиты и пульс сети (чистая логика)
    def test_status_visuals_logic(self):
        from core import ui_oled

        good, total, color = ui_oled.shield_ring_summary(['good'] * 5)
        self.assertEqual((good, total, color), (5, 5, ui_oled.RING_LEVEL_COLORS['good']))
        self.assertEqual(ui_oled.shield_ring_summary(['good', 'off', 'good', 'warn', 'good'])[:2], (3, 5))
        self.assertEqual(ui_oled.shield_ring_summary(['good', 'bad'])[2], ui_oled.RING_LEVEL_COLORS['bad'])
        self.assertEqual(ui_oled.mix_hex('#000000', '#ffffff', 0.5), '#808080')
        self.assertEqual(ui_oled.mix_hex('#38bdf8', '#000000', 0), '#38bdf8')
        self.assertEqual(ui_oled.profile_monogram('СЕЙФ · Тесты'), 'Т')
        self.assertEqual(ui_oled.profile_monogram('user@example.com'), 'U')
        self.assertEqual(ui_oled.profile_monogram(''), '•')

        hist = ui_oled.LatencyHistory(maxlen=5)
        self.assertIn('ожидание', hist.caption())
        for ms, ip in ((40, '198.51.100.1'), (None, ''), (55, '198.51.100.1'), (38, '198.51.100.2'), (42, '198.51.100.2'), (41, '198.51.100.2')):
            hist.add(ms, ip)
        self.assertEqual(len(hist.values), 5)
        self.assertEqual(hist.last, 41)
        self.assertEqual(hist.failures, 1)
        self.assertEqual(hist.ip_changes, 1)
        self.assertIn('41 мс', hist.caption())

        pts, fails = ui_oled.sparkline_points([10, None, 30, 20], 100, 40, pad=4)
        self.assertEqual(len(pts), 4)
        self.assertIsNone(pts[1])
        self.assertEqual(len(fails), 1)
        self.assertEqual(pts[0], (4, 36))   # минимум — внизу
        self.assertEqual(pts[2][1], 4)      # максимум — вверху
        self.assertEqual(ui_oled.sparkline_points([], 100, 40), ([], []))

    # --- Tk-виджеты создаются/обновляются/уничтожаются без утечек after-таймеров
    def test_status_widgets_and_snow_overlay_tk(self):
        import sys
        import tkinter as tk
        from core import ui_oled, ui_seasonal

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        try:
            fonts = {'ui': 'Segoe UI', 'display': 'Segoe UI', 'mono': 'Consolas'}
            ring = ui_oled.ShieldRing(root, fonts, size=64)
            ring.pack()
            ring.set_layers(['good', 'good', 'off', 'warn', 'good'])
            ring.set_center('DE', '#f8fafc')
            self.assertEqual(ring.summary[:2], (3, 5))
            spark = ui_oled.LatencySparkline(root, fonts)
            spark.pack()
            hist = ui_oled.LatencyHistory()
            for ms in (30, 40, None, 35):
                hist.add(ms)
            spark.set_history(hist)
            self.assertIsNotNone(spark._dot_id)
            pill = ui_oled.OledDotPill(root, text='Claude')
            w0 = int(pill['width'])
            pill.set_state(meta='180мс')
            self.assertGreater(int(pill['width']), w0)
            canvas = tk.Canvas(root, width=16, height=16)
            self.assertEqual(len(ui_seasonal.draw_snowflake(canvas, 8, 8, 6, '#38bdf8')), 18)

            overlay = ui_seasonal.SnowOverlay(root, ledge_provider=lambda: [('ring', ring)])
            started = overlay.start()
            self.assertEqual(started, sys.platform == 'win32')
            root.update()
            if started:
                self.assertTrue(overlay.running)
                self.assertIsNotNone(overlay.win)
                self.assertEqual(str(overlay.win.attributes('-transparentcolor')), ui_seasonal.SNOW_KEY_COLOR)  # Tk 9 возвращает Tcl-объект цвета
                overlay._tick()  # окно спрятано (withdrawn) — оверлей на паузе и скрыт
                self.assertFalse(overlay._visible)
            overlay.stop()
            self.assertFalse(overlay.running)
            self.assertIsNone(overlay.win)
            ring.destroy()
            spark.destroy()
            root.update()
        finally:
            root.destroy()


    # --- ревью PR #5: склонение подписи пульса
    def test_pulse_caption_russian_plurals(self):
        from core import ui_oled

        forms = ('сбой', 'сбоя', 'сбоев')
        for n, want in ((1, 'сбой'), (2, 'сбоя'), (4, 'сбоя'), (5, 'сбоев'), (11, 'сбоев'), (12, 'сбоев'),
                        (14, 'сбоев'), (21, 'сбой'), (22, 'сбоя'), (25, 'сбоев'), (0, 'сбоев'), (111, 'сбоев')):
            self.assertEqual(ui_oled.ru_plural(n, forms), want, n)
        hist = ui_oled.LatencyHistory(maxlen=20)
        for i in range(20):
            hist.add(None if i in (3, 9) else 48, '198.51.100.1' if i < 10 else '198.51.100.2')
        self.assertEqual(hist.caption(), 'RTT 48 мс · 20 проверок · 2 сбоя · 1 смена IP')
        hist2 = ui_oled.LatencyHistory()
        hist2.add(None)
        self.assertEqual(hist2.caption(), 'RTT нет ответа · 1 проверка · 1 сбой · 0 смен IP')

    # --- ревью PR #5: кадр снега не перекрашивает снежинки (CPU) — без реального окна
    def test_snow_render_skips_unchanged_fill(self):
        import random
        from core import ui_seasonal

        class FakeTk:
            def __init__(self):
                self.calls = []

            def call(self, *args):
                self.calls.append(args[1])

        class FakeCanvas:
            _w = '.fake'

            def __init__(self):
                self.tk = FakeTk()
                self.created = 0

            def create_oval(self, *a, **k):
                self.created += 1
                return self.created

            def create_polygon(self, *a, **k):
                self.created += 1
                return self.created

            def coords(self, *a):
                pass

            def delete(self, *a):
                pass

        ov = ui_seasonal.SnowOverlay.__new__(ui_seasonal.SnowOverlay)
        ov._flake_items, ov._flake_dim, ov._puff_items, ov._puff_shown, ov._pile_items = [], [], [], 0, {}
        ov.canvas = FakeCanvas()
        ov.field = ui_seasonal.SnowField(300, 200, max_flakes=40, rng=random.Random(5))
        ov._render()
        first = ov.canvas.created
        self.assertEqual(first, 40)
        ov.canvas.tk.calls.clear()
        ov._render()
        self.assertEqual(ov.canvas.tk.calls.count('itemconfigure'), 0)
        self.assertEqual(ov.canvas.tk.calls.count('coords'), 40)  # 1 вызов Tcl на снежинку
        self.assertEqual(ov.canvas.created, first)
        ov.field.flakes[0][5] = not ov.field.flakes[0][5]  # снежинка пересоздана в другом «слое»
        ov.canvas.tk.calls.clear()
        ov._render()
        self.assertEqual(ov.canvas.tk.calls.count('itemconfigure'), 1)
        ov.field.puffs = [[10, 10, 0, 0, 1.0], [20, 10, 0, 0, 1.0]]
        ov._render()
        ov.field.puffs = []
        ov.canvas.tk.calls.clear()
        ov._render()
        self.assertEqual(ov.canvas.tk.calls.count('coords'), 40 + 2)  # погасшие хлопья спрятаны один раз
        ov.canvas.tk.calls.clear()
        ov._render()
        self.assertEqual(ov.canvas.tk.calls.count('coords'), 40)

    # --- ревью PR #5: stop() снимает только свой bind_all('<Motion>')
    def test_snow_overlay_stop_unbinds_own_motion_handler(self):
        import tkinter as tk
        from core import ui_seasonal

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        try:
            foreign = root.bind_all('<Motion>', lambda _e: None, add='+')
            ov = ui_seasonal.SnowOverlay(root)
            ov._create_window = lambda: None  # без видимых окон
            ov._schedule = lambda _ms: None
            real_platform = ui_seasonal.sys.platform
            ui_seasonal.sys.platform = 'win32'
            try:
                self.assertTrue(ov.start())
            finally:
                ui_seasonal.sys.platform = real_platform
            own = ov._motion_funcid
            self.assertTrue(own)
            script = root.tk.call('bind', 'all', '<Motion>')
            self.assertIn(own, str(script))
            self.assertIn(foreign, str(script))
            ov.stop()
            script = str(root.tk.call('bind', 'all', '<Motion>'))
            self.assertNotIn(own, script)
            self.assertIn(foreign, script)  # чужой обработчик остался
            self.assertIsNone(ov._motion_funcid)
            ov.stop()  # повторный stop безопасен
        finally:
            root.update()
            root.destroy()

    # --- ревью PR #5: главная строка статуса (страна · IP · провайдер) помещается при 880 и 980
    def test_status_hero_line_fits_window_widths(self):
        import types
        import tkinter as tk
        from tkinter import font as tkfont
        import hub
        from core import ui_oled

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        try:
            fonts = ui_oled.resolve_fonts(root)
            fake = types.SimpleNamespace(fonts=fonts, **{
                k: (lambda: None) for k in (
                    'show_leak_audit_dialog', 'show_vpn_guard_dialog',
                    'open_external_link_dialog', 'show_trash_dialog',
                )
            })
            card = tk.Frame(root, padx=16, pady=12, highlightthickness=1)
            card.pack(fill='x', padx=18)
            hub.HubApp._build_status_hero(fake, card)
            fake.trash_btn.config(text='Корзина (12)', variant='danger')  # самая широкая кнопка
            line = 'NL — Netherlands (Amsterdam)  ·  203.0.113.255  ·  Hetzner Online GmbH'
            fake.vpn_lbl.config(text=line)
            root.update_idletasks()
            need = tkfont.Font(root=root, font=fake.vpn_lbl.cget('font')).measure(line)
            fixed = 2 * 18 + 2 * 1 + 2 * 16 + fake.shield_ring.winfo_reqwidth() + 14 + fake.status_right_col.winfo_reqwidth() + 10
            for width in (880, 980):
                self.assertGreaterEqual(width - fixed, need, f'строка статуса обрезается при ширине {width}')
            self.assertIsNot(fake.pulse_spark.master, fake.vpn_lbl.master)  # спарклайн не в строке текста
            hist = ui_oled.LatencyHistory()
            for i in range(20):
                hist.add(None if i % 7 == 0 else 1234, f'198.51.100.{i}')
            cap = tkfont.Font(root=root, font=(fonts['ui'], 7)).measure(hist.caption())
            self.assertLessEqual(cap, fake.pulse_spark._sw - 4)
        finally:
            root.update()  # отработать отложенный ttk::ThemeChanged до destroy
            root.destroy()


    # --- Пульс сети = RTT (запрос → первый байт после TLS), а не время всей проверки (мок curl, без сети)
    def test_quick_check_ip_timed_rtt(self):
        from unittest import mock
        from core import ip_checker

        trace = 'fl=1\nip=203.0.113.24\nloc=JP\nwarp=off\n'
        mk = ip_checker._TIMING_MARKER

        def out(body, timing):
            return (body + mk + timing).encode('utf-8')

        # 1) Маркер разобран и отрезан до парсинга trace: rtt = starttransfer − appconnect
        #    (TCP connect через TUN ≈ 0.7 мс — локальный, в RTT не участвует)
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=out(trace, '0.139000|0.181000|0.181200')) as m:
            ip, loc, rtt, total = ip_checker.quick_check_ip_timed(timeout=2)
        self.assertEqual((ip, loc, rtt, total), ('203.0.113.24', 'JP', 42, 181))
        cmd = m.call_args[0][0]
        self.assertIn('-w', cmd)
        self.assertIn('%{time_appconnect}|%{time_starttransfer}', cmd[cmd.index('-w') + 1])
        self.assertEqual(cmd[-1], 'https://1.1.1.1/cdn-cgi/trace')

        # 2) Десятичная запятая (локали curl)
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=out(trace, '0,150000|0,191000|0,200000')):
            self.assertEqual(ip_checker.quick_check_ip_timed()[2:], (41, 200))

        # 3) Нет/нулевой тайминг → rtt None, IP при этом определён
        for timing in ('', '0.000000|0.000000|0.000000', 'x|y|z', '0.03|0.02|0.1'):
            with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=out(trace, timing)):
                ip, loc, rtt, _ = ip_checker.quick_check_ip_timed()
            self.assertEqual((ip, loc, rtt), ('203.0.113.24', 'JP', None), timing)
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=trace.encode()):
            self.assertEqual(ip_checker.quick_check_ip_timed(), ('203.0.113.24', 'JP', None, None))

        # 4) Запасной URL: 1.1.1.1 падает, ipinfo пуст, узел Amazon отвечает
        seq = [OSError('fail'), out('', '0.010|0.020|0.050'), out('198.51.100.7\n', '0.050|0.080|0.090')]
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=seq) as m:
            self.assertEqual(ip_checker.quick_check_ip_timed(), ('198.51.100.7', '', 30, 90))
        self.assertEqual(m.call_count, 3)
        self.assertEqual(m.call_args[0][0][-1], 'https://checkip.amazonaws.com')
        with mock.patch.object(ip_checker.subprocess, 'check_output', side_effect=OSError('offline')):
            self.assertEqual(ip_checker.quick_check_ip_timed(), (None, '', None, None))

        # 5) quick_check_ip не изменилась: без -w, тот же результат (ip, loc)
        with mock.patch.object(ip_checker.subprocess, 'check_output', return_value=trace.encode()) as m:
            self.assertEqual(ip_checker.quick_check_ip(timeout=2), ('203.0.113.24', 'JP'))
        self.assertNotIn('-w', m.call_args[0][0])

        # 6) IP есть, тайминга нет — точка не ставится, но смена IP учитывается
        from core import ui_oled
        hist = ui_oled.LatencyHistory()
        hist.add(42, '203.0.113.24')
        hist.note_ip('203.0.113.25')
        self.assertEqual(hist.values, [42])
        self.assertEqual(hist.caption(), 'RTT 42 мс · 1 проверка · 1 смена IP')


class TestV17InboxPack(HubTestCase):
    """v1.7: проверенные идеи из Issues #23, #24, #26, #27 (без реального реестра, экрана и сети)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cch_v17_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_profile(self, name='Profile 7'):
        pdir = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(pdir, 'Cache'), exist_ok=True)
        for fn, data in (('Bookmarks', b'{}'), ('Preferences', b'{"a":1}'), ('History', b'h' * 64)):
            with open(os.path.join(pdir, fn), 'wb') as f:
                f.write(data)
        return pdir

    def test_23_capture_exclusion_success_failure_and_private_user32(self):
        import ctypes
        from unittest import mock
        from core import win_system

        u32 = mock.Mock()
        u32.SetWindowDisplayAffinity.return_value = 1
        self.assertEqual(win_system.set_window_capture_exclusion(0x1234, True, user32=u32), (True, 0))
        u32.SetWindowDisplayAffinity.assert_called_with(0x1234, 0x11)
        self.assertEqual(win_system.set_window_capture_exclusion(0x1234, False, user32=u32), (True, 0))
        u32.SetWindowDisplayAffinity.assert_called_with(0x1234, win_system.WDA_NONE)

        # Старая Windows: API отказывает — без исключения, с кодом ошибки
        u32.SetWindowDisplayAffinity.return_value = 0
        with mock.patch.object(win_system.ctypes, 'get_last_error', return_value=87):
            self.assertEqual(win_system.set_window_capture_exclusion(0x1234, True, user32=u32), (False, 87))
        u32.SetWindowDisplayAffinity.side_effect = OSError('no api')
        self.assertEqual(win_system.set_window_capture_exclusion(0x1234, True, user32=u32), (False, 0))
        self.assertEqual(win_system.set_window_capture_exclusion(0, True, user32=u32), (False, 0))

        if os.name == 'nt':
            self.assertIsNotNone(win_system._display_user32())
            # Глобальный ctypes.windll.user32 не мутирован приватным экземпляром
            self.assertIsNot(win_system._display_user32(), ctypes.windll.user32)
            self.assertIsNone(ctypes.windll.user32.SetWindowDisplayAffinity.argtypes)

    def test_23_24_config_persistence_and_portable_export(self):
        from core import backup_manager, chrome_engine

        cfg_p = os.path.join(self.tmp, 'config.json')
        defaults = chrome_engine.load_app_config(cfg_p)
        self.assertFalse(defaults['exclude_from_capture'])
        self.assertTrue(defaults['auto_update_check'])

        with open(cfg_p, 'w', encoding='utf-8') as f:
            json.dump({'exclude_from_capture': 'true', 'auto_update_check': 'false'}, f)
        cfg = chrome_engine.load_app_config(cfg_p)
        self.assertIs(cfg['exclude_from_capture'], True)
        self.assertIs(cfg['auto_update_check'], False)

        js_p = os.path.join(self.tmp, 'export.json')
        backup_manager.export_settings_json(cfg, js_p)
        merged = backup_manager.import_settings_json(js_p, {'profile_meta': {}}, merge=True)
        self.assertIs(merged['exclude_from_capture'], True)
        self.assertIs(merged['auto_update_check'], False)

    def test_26_dialog_centered_on_parent_monitor_and_clamped(self):
        from core.win_system import centered_dialog_position as pos
        # Обычный случай: точно по центру главного окна
        self.assertEqual(pos((100, 100, 1000, 800), (400, 200)), (400, 400))
        # Главное окно у правого нижнего края — диалог не уезжает за экран и под панель задач
        self.assertEqual(pos((1500, 900, 600, 300), (540, 480), (0, 0, 1920, 1040)), (1380, 560))
        # Второй монитор слева (отрицательные координаты)
        self.assertEqual(pos((-1900, 10, 600, 400), (540, 480), (-1920, 0, 0, 1040)), (-1870, 0))
        # Диалог больше рабочей области — левый верхний угол остаётся видимым
        self.assertEqual(pos((0, 0, 800, 600), (2000, 1200), (0, 0, 1920, 1040)), (0, 0))

    def test_24_update_check_every_8_hours_and_toggle(self):
        from core import updater
        self.assertEqual(updater.UPDATE_CHECK_INTERVAL_S, 8 * 3600)
        self.assertTrue(updater.update_check_due(True, 0.0, 50.0))
        self.assertFalse(updater.update_check_due(True, 1000.0, 1000.0 + 7.9 * 3600))
        self.assertTrue(updater.update_check_due(True, 1000.0, 1000.0 + 8 * 3600))
        self.assertFalse(updater.update_check_due(False, 0.0, 10 ** 9))
        self.assertLess(updater.UPDATE_TICK_MS, updater.UPDATE_CHECK_INTERVAL_S * 1000)

        src = read_hub_ui_sources()
        self.assertIn('Проверять обновления раз в 8 часов', src)
        self.assertIn('Скрывать окна Хаба от записи экрана', src)
        self.assertIn('_periodic_update_tick', src)

    def test_24_backup_reports_unreadable_files_as_incomplete(self):
        from unittest import mock
        from core import backup_manager

        self._make_profile()
        real_write = zipfile.ZipFile.write

        def flaky_write(zf_self, filename, arcname=None, *a, **kw):
            if os.path.basename(filename) == 'History':
                raise PermissionError(13, 'locked by Chrome')
            return real_write(zf_self, filename, arcname, *a, **kw)

        zip_p = os.path.join(self.tmp, 'out', 'b.zip')
        with mock.patch.object(zipfile.ZipFile, 'write', flaky_write):
            res = backup_manager.backup_profile_to_zip(
                {'dir': 'Profile 7', 'name': 'T'}, {}, zip_p, chrome_user_data_dir=self.tmp, encrypt=False,
            )
        self.assertFalse(res['complete'])
        self.assertEqual(res['files_failed'], 1)
        self.assertEqual(len(res['failed_samples']), 1)
        self.assertIn('History', res['failed_samples'][0])
        self.assertNotIn(self.tmp, res['failed_samples'][0])  # без абсолютных путей пользователя

        ok = backup_manager.backup_profile_to_zip(
            {'dir': 'Profile 7', 'name': 'T'}, {}, zip_p, chrome_user_data_dir=self.tmp, encrypt=False,
        )
        self.assertTrue(ok['complete'])
        self.assertEqual(ok['files_failed'], 0)

    def test_24_backup_refuses_to_write_into_own_profile(self):
        from core import backup_manager
        pdir = self._make_profile()
        dest = os.path.join(pdir, 'sub', 'self.zip')
        with self.assertRaises(ValueError):
            backup_manager.backup_profile_to_zip(
                {'dir': 'Profile 7', 'name': 'T'}, {}, dest, chrome_user_data_dir=self.tmp, encrypt=False,
            )
        self.assertFalse(os.path.exists(dest))
        self.assertFalse(os.path.exists(dest + '.tmp'))
        self.assertTrue(backup_manager.is_path_inside(os.path.join(pdir, 'a.zip'), pdir))
        self.assertFalse(backup_manager.is_path_inside(os.path.join(self.tmp, 'a.zip'), pdir))
        self.assertFalse(backup_manager.is_path_inside(pdir + '_other', pdir))

    def test_24_restore_corrupt_archive_gives_clear_error(self):
        from core import backup_manager
        vaults = os.path.join(self.tmp, 'vaults')

        junk = os.path.join(self.tmp, 'junk.zip')
        with open(junk, 'wb') as f:
            f.write(b'not a zip at all')
        with self.assertRaises(RuntimeError) as cm:
            backup_manager.restore_profile_from_zip(junk, vaults)
        self.assertIn('повреждён', str(cm.exception))

        crc_bad = os.path.join(self.tmp, 'crc.zip')
        with zipfile.ZipFile(crc_bad, 'w', compression=zipfile.ZIP_STORED) as zf:
            zf.writestr('profile_data/Default/Bookmarks', b'A' * 200)
        with open(crc_bad, 'r+b') as f:
            data = f.read()
            pos = data.index(b'A' * 200)
            f.seek(pos)
            f.write(b'B')
        with self.assertRaises(RuntimeError) as cm:
            backup_manager.restore_profile_from_zip(crc_bad, vaults)
        self.assertIn('повреждён', str(cm.exception))
        # Ни одного недоделанного Сейфа не осталось
        self.assertEqual([d for d in os.listdir(vaults) if d.startswith('vault_')], [])

    def test_27_doh_failed_server_goes_to_cooldown_but_not_dropped(self):
        from unittest import mock
        from core import win_net

        win_net._DOH_SERVER_COOLDOWN.clear()
        self.addCleanup(win_net._DOH_SERVER_COOLDOWN.clear)
        self.addCleanup(win_net.clear_doh_cache)
        self.assertEqual(win_net.doh_server_order(('a', 'b')), ['a', 'b'])
        win_net.mark_doh_server_failed('a', now=100.0, cooldown_s=60)
        self.assertEqual(win_net.doh_server_order(('a', 'b'), now=120.0), ['b', 'a'])
        self.assertEqual(win_net.doh_server_order(('a', 'b'), now=161.0), ['a', 'b'])
        win_net.mark_doh_server_ok('a')
        self.assertEqual(win_net.doh_server_order(('a', 'b'), now=120.0), ['a', 'b'])
        win_net._DOH_SERVER_COOLDOWN.clear()

        primary, backup = win_net._DOH_SERVERS[0], win_net._DOH_SERVERS[1]
        calls = []

        def fake_post(doh_ip, wire, if_index, timeout=4):
            calls.append(doh_ip)
            if doh_ip == primary:
                raise ConnectionError('timeout')
            return b'resp'

        with mock.patch.object(win_net, '_doh_post_via_interface', side_effect=fake_post), \
                mock.patch.object(win_net, 'parse_dns_a_records', return_value=(['93.184.216.34'], 60)):
            win_net.clear_doh_cache()
            self.assertEqual(win_net.resolve_via_doh('one.example', 7), ['93.184.216.34'])
            self.assertEqual(calls, [primary, backup])
            calls.clear()
            # Следующий домен не ждёт таймаут упавшего сервера
            self.assertEqual(win_net.resolve_via_doh('two.example', 7), ['93.184.216.34'])
            self.assertEqual(calls, [backup])

        # Fail-closed: все серверы упали — ошибка, а не системный DNS
        with mock.patch.object(win_net, '_doh_post_via_interface', side_effect=ConnectionError('down')), \
                mock.patch.object(win_net.socket, 'getaddrinfo') as gai:
            win_net.clear_doh_cache()
            with self.assertRaises(ConnectionError):
                win_net.resolve_via_doh('three.example', 7)
            gai.assert_not_called()

    def test_23_24_docs_limits_section_and_sha256sums(self):
        from core.guide_content import build_guide_sections
        titles = [t for t, _ in build_guide_sections()]
        self.assertTrue(any('НЕ делает' in t for t in titles))
        with open(os.path.join(PROJECT_DIR, 'README.md'), encoding='utf-8') as f:
            readme = f.read()
        self.assertIn('## Чего «Чистый хром» НЕ делает', readme)
        with open(os.path.join(PROJECT_DIR, '.github', 'workflows', 'release.yml'), encoding='utf-8') as f:
            rel = f.read()
        self.assertIn('SHA256SUMS', rel)
        self.assertEqual(rel.count('dist\\SHA256SUMS --'), 2)  # и при создании, и при обновлении релиза


class TestV18SignedUpdates(HubTestCase):
    """v1.8: подпись обновлений Ed25519 (SHA256SUMS + SHA256SUMS.sig) — без сети, реестра и реальных путей."""

    # RFC 8032, раздел 7.1, тесты 1 и 2
    RFC_VECTORS = (
        ('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60',
         'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a', '',
         'e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b'),
        ('4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb',
         '3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c', '72',
         '92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00'),
    )
    SEED = bytes(range(32))

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cch_v18_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _signed(self, version='9.9.9', seed=None, extra=''):
        from core import ed25519
        seed = seed or self.SEED
        sums = (f'{"b" * 64}  CleanChrome_v{version}_Setup.exe\n'
                f'{"a" * 64}  CleanChrome_v{version}_Setup.zip\n{extra}').encode('utf-8')
        sig = ed25519.sign(seed, sums).hex().encode('ascii') + b'\n'
        pub = ed25519.public_key_from_seed(self.SEED).hex()
        return sums, sig, (pub,)

    def test_ed25519_rfc8032_vectors_and_tampering(self):
        from core import ed25519
        for sk, pk, msg, sig in self.RFC_VECTORS:
            sk, pk, msg, sig = (bytes.fromhex(x) for x in (sk, pk, msg, sig))
            self.assertEqual(ed25519.public_key_from_seed(sk), pk)
            self.assertEqual(ed25519.sign(sk, msg), sig)
            self.assertTrue(ed25519.verify(pk, msg, sig))
            self.assertFalse(ed25519.verify(pk, msg + b'!', sig))
            bad = bytearray(sig)
            bad[5] ^= 1
            self.assertFalse(ed25519.verify(pk, msg, bytes(bad)))
            # неканоническое s + q отклоняется
            s_big = int.from_bytes(sig[32:], 'little') + ed25519._Q
            if s_big < 2 ** 256:
                self.assertFalse(ed25519.verify(pk, msg, sig[:32] + s_big.to_bytes(32, 'little')))
        self.assertFalse(ed25519.verify(b'\x00' * 31, b'', b'\x00' * 64))
        self.assertFalse(ed25519.verify(b'\x00' * 32, b'', b'\x00' * 63))
        self.assertFalse(ed25519.verify(None, b'', None))
        with self.assertRaises(ValueError):
            ed25519.sign(b'short', b'')

    def test_signed_manifest_accepts_only_valid_newer_release(self):
        from core import updater
        sums, sig, keys = self._signed()
        zip_name = 'CleanChrome_v9.9.9_Setup.zip'
        self.assertEqual(updater.verify_release_manifest(sums, sig, zip_name, '1.7.0', keys), 'A' * 64)
        other_sums, other_sig, _ = self._signed(seed=bytes(range(1, 33)))
        bad_sig = bytearray(sig)
        bad_sig[0:2] = b'00' if sig[0:2] != b'00' else b'11'
        cases = (
            (sums, sig, zip_name, '1.7.0', ()),                              # нет ключа в сборке
            (sums, bytes(bad_sig), zip_name, '1.7.0', keys),                 # подпись испорчена
            (sums + b'\n', sig, zip_name, '1.7.0', keys),                     # список изменён после подписи
            (other_sums, other_sig, zip_name, '1.7.0', keys),                 # подписан чужим ключом
            (sums, b'not-hex', zip_name, '1.7.0', keys),                      # битый файл подписи
            (sums, b'', zip_name, '1.7.0', keys),                             # подписи нет
            (sums, sig, 'CleanChrome_v9.9.8_Setup.zip', '1.7.0', keys),       # архива нет в списке
            (sums, sig, 'evil.zip', '1.7.0', keys),                           # чужое имя
            (sums, sig, zip_name, '9.9.9', keys),                             # не новее (откат)
            (sums, sig, zip_name, '10.0.0', keys),                            # старее установленной
        )
        for args in cases:
            with self.assertRaises(RuntimeError, msg=repr(args[2:4])):
                updater.verify_release_manifest(*args)
        dup_sums, dup_sig, _ = self._signed(extra=f'{"c" * 64}  CleanChrome_v9.9.9_Setup.zip\n')
        with self.assertRaises(RuntimeError):
            updater.verify_release_manifest(dup_sums, dup_sig, zip_name, '1.7.0', keys)
        # ключ из сборки — валидный 32-байтный ключ Ed25519
        self.assertTrue(updater.trusted_update_keys())
        self.assertEqual(updater.trusted_update_keys(('zz', 'ab' * 31, '')), [])

    def test_update_info_requires_signature_assets_and_github_https(self):
        from core import updater
        base = 'https://github.com/o/r/releases/download/v9.9.9/'
        good = {'zip_url': base + 'CleanChrome_v9.9.9_Setup.zip', 'zip_name': 'CleanChrome_v9.9.9_Setup.zip',
                'sums_url': base + 'SHA256SUMS', 'sig_url': base + 'SHA256SUMS.sig', 'expected_sha256': 'a' * 64}
        self.assertEqual(updater.validate_update_info(good)[3], 'A' * 64)
        self.assertEqual(updater.validate_update_info(dict(good, expected_sha256=''))[3], '')
        for bad in (
            dict(good, sums_url=''),
            dict(good, sig_url=''),
            dict(good, sig_url='https://evil.example/SHA256SUMS.sig'),
            dict(good, sums_url='http://github.com/o/r/SHA256SUMS'),
            dict(good, expected_sha256='xyz'),
        ):
            with self.assertRaises(RuntimeError):
                updater.validate_update_info(bad)

    def test_download_verifies_signature_before_zip_and_passes_signed_sha(self):
        from unittest import mock
        from core import updater
        sums, sig, keys = self._signed()
        base = 'https://github.com/o/r/releases/download/v9.9.9/'
        info = {'zip_url': base + 'CleanChrome_v9.9.9_Setup.zip', 'zip_name': 'CleanChrome_v9.9.9_Setup.zip',
                'sums_url': base + 'SHA256SUMS', 'sig_url': base + 'SHA256SUMS.sig', 'expected_sha256': 'a' * 64}
        served = {info['sums_url']: sums, info['sig_url']: sig, info['zip_url']: b'Z' * 2048}
        fetched = []

        def fake_download(url, path, max_bytes, max_time=120):
            fetched.append(url)
            with open(path, 'wb') as f:
                f.write(served[url])
            return True

        with mock.patch.object(updater, '_curl_download', side_effect=fake_download), \
                mock.patch.object(updater, 'UPDATE_SIGNING_PUBKEYS', keys), \
                mock.patch.object(updater, 'apply_update_from_zip', return_value=True) as apply_mock:
            updater.download_and_apply_update(info, target_dir=os.path.join(self.tmp, 'app'), current_version='1.7.0')
            self.assertEqual(apply_mock.call_args.kwargs['expected_sha256'], 'A' * 64)
            self.assertEqual(fetched[-1], info['zip_url'])  # архив качается только после проверки подписи

            fetched.clear()
            served[info['sig_url']] = self._signed(seed=bytes(range(1, 33)))[1]
            apply_mock.reset_mock()
            with self.assertRaises(RuntimeError):
                updater.download_and_apply_update(info, target_dir=os.path.join(self.tmp, 'app'), current_version='1.7.0')
            self.assertNotIn(info['zip_url'], fetched)
            apply_mock.assert_not_called()

            served[info['sig_url']] = sig
            with self.assertRaises(RuntimeError):  # digest GitHub расходится с подписанным списком
                updater.download_and_apply_update(dict(info, expected_sha256='c' * 64),
                                                  target_dir=os.path.join(self.tmp, 'app'), current_version='1.7.0')
            apply_mock.assert_not_called()

    def test_github_release_parsing_and_draft_release_workflow(self):
        import json as _json
        from unittest import mock
        from core import updater
        base = 'https://github.com/x/y/releases/download/v9.9.9/'
        assets = [{'name': n, 'browser_download_url': base + n}
                  for n in ('CleanChrome_v9.9.9_Setup.exe', 'CleanChrome_v9.9.9_Setup.zip', 'SHA256SUMS', 'SHA256SUMS.sig')]
        payload = {'tag_name': 'v9.9.9', 'assets': assets, 'html_url': base, 'body': ''}
        with mock.patch.object(updater, '_curl_request', return_value={'status': 200, 'body': _json.dumps(payload)}):
            info = updater.check_github_update(current_version='1.0.0')
        self.assertEqual(info['sums_url'], base + 'SHA256SUMS')
        self.assertEqual(info['sig_url'], base + 'SHA256SUMS.sig')
        with open(os.path.join(PROJECT_DIR, '.github', 'workflows', 'release.yml'), encoding='utf-8') as f:
            rel = f.read()
        self.assertIn('--draft', rel)
        self.assertNotIn('--latest', rel)  # публикует только sign_release.py после подписи
        self.assertIn('delete-asset', rel)
        # скрипт подписи и закрытые ключи не попадают в релиз
        spec_b = importlib.util.spec_from_file_location('build_release_t', os.path.join(PROJECT_DIR, 'build_release.py'))
        br = importlib.util.module_from_spec(spec_b)
        spec_b.loader.exec_module(br)
        shipped = br.get_zip_release_files()
        self.assertIn(os.path.join('core', 'ed25519.py'), shipped)
        self.assertFalse(any('sign_release' in s or s.endswith('.key') for s in shipped))

    def test_sign_release_keygen_writes_outside_repo_and_never_overwrites(self):
        import contextlib
        import io as _io
        spec_s = importlib.util.spec_from_file_location('sign_release_t', os.path.join(PROJECT_DIR, 'tools', 'sign_release.py'))
        sr = importlib.util.module_from_spec(spec_s)
        spec_s.loader.exec_module(sr)
        key_path = os.path.join(self.tmp, 'k', 'release.key')
        out = _io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sr.main(['--key', key_path, 'keygen']), 0)
        seed = sr.load_seed(key_path)
        from core import ed25519
        self.assertIn(ed25519.public_key_from_seed(seed).hex(), out.getvalue())
        with contextlib.redirect_stderr(_io.StringIO()):
            self.assertEqual(sr.main(['--key', key_path, 'keygen']), 1)  # перезапись запрещена
            self.assertEqual(sr.main(['--key', os.path.join(PROJECT_DIR, 'x.key'), 'keygen']), 1)
        self.assertFalse(os.path.exists(os.path.join(PROJECT_DIR, 'x.key')))
        self.assertEqual(sr.load_seed(key_path), seed)
        # ключ на другом диске, чем репозиторий (как в CI): не «внутри», без ValueError
        drive = 'Q:' if not PROJECT_DIR.upper().startswith('Q:') else 'R:'
        self.assertFalse(sr._is_inside(drive + os.sep + os.path.join('keys', 'release.key'), PROJECT_DIR))
        self.assertTrue(sr._is_inside(os.path.join(PROJECT_DIR, 'a', 'b.key'), PROJECT_DIR))


class TestV181KeyRecoveryAndManualCheck(HubTestCase):
    """v1.8.1: резервный ключ подписи и офлайн-проверка скачанных файлов (только временные папки)."""

    SEED = bytes(range(32))

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cch_v181_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _load_sign_release(self):
        spec_s = importlib.util.spec_from_file_location('sign_release_t2', os.path.join(PROJECT_DIR, 'tools', 'sign_release.py'))
        sr = importlib.util.module_from_spec(spec_s)
        spec_s.loader.exec_module(sr)
        return sr

    def test_build_trusts_two_distinct_keys(self):
        from core import updater
        from core.constants import UPDATE_SIGNING_PUBKEYS
        keys = updater.trusted_update_keys()
        self.assertEqual(len(keys), 2)
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual(len(UPDATE_SIGNING_PUBKEYS), 2)

    def test_any_trusted_key_is_enough(self):
        from core import ed25519, updater
        backup_seed = bytes(range(1, 33))
        keys = (ed25519.public_key_from_seed(self.SEED).hex(), ed25519.public_key_from_seed(backup_seed).hex())
        sums = f'{"a" * 64}  CleanChrome_v9.9.9_Setup.zip\n'.encode()
        for seed in (self.SEED, backup_seed):
            sig = ed25519.sign(seed, sums).hex().encode()
            self.assertEqual(updater.verify_sums_signature(sums, sig, keys), {'CleanChrome_v9.9.9_Setup.zip': 'A' * 64})
        stranger = ed25519.sign(bytes(range(2, 34)), sums).hex().encode()
        with self.assertRaises(RuntimeError):
            updater.verify_sums_signature(sums, stranger, keys)

    def test_verify_files_accepts_genuine_and_rejects_tampered(self):
        import contextlib
        import io as _io
        from unittest import mock
        from core import ed25519, updater
        sr = self._load_sign_release()
        exe = os.path.join(self.tmp, 'CleanChrome_v9.9.9_Setup.exe')
        with open(exe, 'wb') as f:
            f.write(b'MZ' + b'x' * 100)
        sums = (f'{sr._sha256(exe).lower()}  CleanChrome_v9.9.9_Setup.exe\n'
                f'{"a" * 64}  CleanChrome_v9.9.9_Setup.zip\n').encode()
        with open(os.path.join(self.tmp, 'SHA256SUMS'), 'wb') as f:
            f.write(sums)
        with open(os.path.join(self.tmp, 'SHA256SUMS.sig'), 'wb') as f:
            f.write(ed25519.sign(self.SEED, sums).hex().encode() + b'\n')
        keys = (ed25519.public_key_from_seed(self.SEED).hex(),)
        out, err = _io.StringIO(), _io.StringIO()
        with mock.patch.object(updater, 'UPDATE_SIGNING_PUBKEYS', keys), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(sr.main(['verify-files', self.tmp]), 0)  # zip не скачан — пропущен
            with open(exe, 'ab') as f:
                f.write(b'evil')
            self.assertEqual(sr.main(['verify-files', self.tmp]), 1)  # подменённый exe
            os.remove(os.path.join(self.tmp, 'SHA256SUMS.sig'))
            self.assertEqual(sr.main(['verify-files', self.tmp]), 1)  # нет подписи
        self.assertIn('подлинный', out.getvalue())
        self.assertIn('НЕ совпадает', err.getvalue())
        with contextlib.redirect_stderr(_io.StringIO()):  # настоящие ключи сборки не примут чужую подпись
            with open(os.path.join(self.tmp, 'SHA256SUMS.sig'), 'wb') as f:
                f.write(ed25519.sign(self.SEED, sums).hex().encode())
            self.assertEqual(sr.main(['verify-files', self.tmp]), 1)

    def test_docs_explain_manual_verification(self):
        with open(os.path.join(PROJECT_DIR, 'README.md'), encoding='utf-8') as f:
            readme = f.read()
        self.assertIn('verify-files', readme)
        self.assertIn('gh attestation verify', readme)
        with open(os.path.join(PROJECT_DIR, '.github', 'workflows', 'release.yml'), encoding='utf-8') as f:
            rel = f.read()
        self.assertIn('Проверка подлинности', rel)
        self.assertIn('verify-files', rel)


class TestRegAccountWizard(HubTestCase):
    """REG-1…REG-5: создание Google-аккаунта под регион VPN (без сети, реестра и настоящих профилей)."""

    ALL_ON = {'is_vault': True, 'kill_switch': True, 'doh': True, 'geo_sync': True, 'speech_block': True}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_reg_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _state(cc='JP', **over):
        st = {
            'ip': '203.0.113.10', 'ipinfo_country': cc, 'iana_tz': 'Asia/Tokyo', 'g_terms': 'Japan', 'g_terms_code': 'JP',
            'clean_level': 'good', 'flags': ['Residential'], 'pc_type': 'Residential', 'org': 'AS64500 Example ISP',
            'ipv6_leak': False,
        }
        st.update(over)
        return st

    @staticmethod
    def _by_key(res):
        return {c['key']: c for c in res['checks']}

    def test_reg1_readiness_block_warn_ready(self):
        ev = hub.evaluate_registration_readiness
        on = self.ALL_ON

        res = ev(self._state(), options=on)
        self.assertEqual((res['level'], res['can_launch'], res['ip_type']), ('ready', True, 'residential'))
        self.assertEqual((res['country'], res['timezone']), ('JP', 'Asia/Tokyo'))

        # Страна в блоке, не определена или Google видит РФ
        for st in (
            self._state('RU'), self._state('?'), self._state(''),
            self._state(g_terms='Russian Federation', g_terms_code=''),
            self._state(g_terms='Russia', g_terms_code='RU'),
        ):
            res = ev(st, options=on)
            self.assertEqual((res['level'], res['can_launch']), ('block', False), st)

        self.assertEqual(ev(self._state('RU'), options=on)['country_label'], 'RU — Россия')
        self.assertEqual(ev(self._state('ZZ'), options=on)['country_label'], 'ZZ')

        # Расхождение Google Terms с IP и неизвестный Terms — предупреждение
        self.assertEqual(self._by_key(ev(self._state(g_terms='Germany', g_terms_code='DE'), options=on))['google_terms']['status'], 'warn')
        self.assertEqual(self._by_key(ev(self._state(g_terms='unknown', g_terms_code='?'), options=on))['google_terms']['status'], 'warn')

        # IPv6 мимо VPN: блок, пока трафик браузера не закрыт шлюзом или прокси
        leak = self._state(ipv6_leak=True)
        self.assertEqual(ev(leak, options=on)['level'], 'block')
        self.assertEqual(ev(leak, options={**on, 'vpn_guard': True})['level'], 'warn')

        # Датацентр: можно, но с честным предупреждением
        res = ev(self._state(clean_level='warn', flags=['Datacenter/Hosting']), options=on)
        self.assertEqual((res['level'], res['can_launch'], res['ip_type']), ('warn', True, 'datacenter'))
        self.assertIn('SMS', self._by_key(res)['ip_reputation']['detail'])
        self.assertIn('+7', self._by_key(res)['ip_reputation']['detail'])

        # Данных ещё нет; обычный профиль; выключенный слой; ручной регион не совпал с IP
        self.assertEqual(ev(None, options=on)['level'], 'warn')
        self.assertEqual(self._by_key(ev(self._state(), options={**on, 'is_vault': False}))['isolation']['status'], 'warn')
        self.assertIn('DoH', self._by_key(ev(self._state(), options={**on, 'doh': False}))['hardening']['detail'])
        self.assertEqual(
            self._by_key(ev(self._state(), target_region={'country': 'US'}, options=on))['exit_country']['status'], 'warn')

    def test_reg1_proxy_replaces_system_network(self):
        ev = hub.evaluate_registration_readiness
        on = {**self.ALL_ON, 'has_custom_proxy': True}
        ru = self._state('RU', g_terms='Russia', g_terms_code='RU')
        nl = {'ip': '198.51.100.7', 'country': 'NL', 'iana_tz': 'Europe/Amsterdam', 'org': 'AS64501 Example ISP',
              'g_terms': 'Netherlands', 'g_terms_code': 'NL', 'flags': [], 'clean_level': 'good'}
        res = ev(ru, nl, options=on)
        self.assertEqual((res['level'], res['country'], res['timezone']), ('ready', 'NL', 'Europe/Amsterdam'))
        # И наоборот: хорошая системная сеть не прикрывает плохой прокси
        self.assertEqual(ev(self._state(), {**nl, 'country': 'RU'}, options=on)['level'], 'block')
        self.assertEqual(ev(self._state(), {**nl, 'g_terms': 'Russia', 'g_terms_code': 'RU'}, options=on)['level'], 'block')
        # Прокси не проверен / не ответил — системная страна не подставляется
        res = ev(self._state(), None, options=on)
        self.assertEqual((res['level'], res['country']), ('warn', ''))
        self.assertEqual(ev(self._state(), None, options={**on, 'proxy_failed': True})['level'], 'block')
        # Репутация неизвестна — «резидентский» не обещаем
        self.assertEqual(ev(ru, {'ip': '198.51.100.7', 'country': 'NL'}, options=on)['ip_type'], 'unknown')

    def test_reg2_signup_urls_and_default_name(self):
        self.assertEqual(hub.build_signup_url(), hub.GOOGLE_SIGNUP_URL)
        self.assertEqual(hub.build_signup_url('signup', 'ja'), 'https://accounts.google.com/signup?hl=ja')
        self.assertEqual(hub.build_signup_url('signin'), hub.GOOGLE_SIGNIN_URL)
        self.assertEqual(hub.build_signup_url('verify_terms'), hub.GOOGLE_TERMS_VERIFY_URL)
        self.assertEqual(hub.build_signup_url('country_form'), hub.GOOGLE_COUNTRY_FORM_URL)
        for bad in ('en&continue=https://evil.example', '', None, 'ru'):
            self.assertEqual(hub.build_signup_url('signup', bad), hub.GOOGLE_SIGNUP_URL)
        with self.assertRaises(ValueError):
            hub.build_signup_url('other')

        name = hub.build_default_account_name
        self.assertEqual(name('jp', 1), 'Google JP #1')
        self.assertEqual(name('JP', 2, is_vault=False), 'Аккаунт JP #2')
        self.assertEqual(name('JP'), 'Аккаунт JP')
        for bad in ('', None, '?', 'XX', '../', 'JPN'):
            self.assertEqual(name(bad, 1), 'Google VPN #1')
        num = hub.next_account_number
        self.assertEqual(num([], 'JP'), 1)
        self.assertEqual(num(['Google JP #1', 'Google JP #4', 'Google US #9', 'Google JP #x', None], 'JP'), 5)

    def test_reg2_registration_proxy_check(self):
        from unittest import mock
        from core import ip_checker
        geo = {'ip': '198.51.100.7', 'country': 'NL', 'iana_tz': 'Europe/Amsterdam', 'utc_offset': None, 'city': '', 'org': ''}
        seen = []

        def fake_curl(url, *a):
            seen.append(a[-1])
            if 'policies.google.com' in url:
                return {'body': 'Country version:</b> <a>Netherlands</a>'}
            return {'body': json.dumps({'risk': {'is_datacenter': True, 'risk_score': 5}})}
        with mock.patch.object(ip_checker, 'check_proxy_geo', side_effect=lambda *a, **k: dict(geo)), \
                mock.patch.object(ip_checker, '_curl_request', side_effect=fake_curl):
            res = ip_checker.check_registration_proxy('http://127.0.0.1:18080')
        self.assertEqual(seen, ['http://127.0.0.1:18080'] * 2)  # оба запроса — только через прокси
        self.assertEqual((res['g_terms_code'], res['clean_level'], res['flags']), ('NL', 'warn', ['Datacenter/Hosting']))
        with mock.patch.object(ip_checker, 'check_proxy_geo', side_effect=lambda *a, **k: dict(geo)), \
                mock.patch.object(ip_checker, '_curl_request', return_value={'body': '[]'}):
            res = ip_checker.check_registration_proxy('http://127.0.0.1:18080')
        self.assertEqual((res['g_terms'], res['clean_level']), ('unknown', None))
        with mock.patch.object(ip_checker, 'check_proxy_geo', return_value=None):
            self.assertIsNone(ip_checker.check_registration_proxy('http://127.0.0.1:18080'))

    def test_reg3_vault_creation_persists_home_country_and_dpapi_proxy(self):
        from unittest import mock
        from core import ui_dialogs
        app = hub.HubApp.__new__(hub.HubApp)
        app.cfg = {}
        app.refresh_list = lambda select_dir=None: None
        vaults = os.path.join(self.tmp, 'vaults')
        reg = hub.build_region_config('JP')
        spec = hub.parse_proxy_spec('http://reguser:S3cret-Pw@198.51.100.10:8080')
        with mock.patch.object(ui_dialogs, 'VAULTS_DIR', vaults), \
                mock.patch.object(ui_dialogs, 'find_chrome', return_value=None), \
                mock.patch.object(hub, 'save_app_config'):
            row = app._create_account_profile('Google JP #1', True, reg, home_country='JP', note='n', proxy_spec=spec)
            # Сбой DPAPI не оставляет недоделанный Сейф
            with mock.patch.object(ui_dialogs, 'encrypt_proxy_auth', side_effect=OSError('x')):
                with self.assertRaises(RuntimeError):
                    app._create_account_profile('Google JP #2', True, reg, proxy_spec=spec)
        self.assertEqual(len([d for d in os.listdir(vaults) if d.startswith('vault_')]), 1)

        with open(os.path.join(row['user_data_dir'], 'Default', 'Preferences'), encoding='utf-8') as f:
            prefs = json.load(f)
        self.assertEqual(prefs['countryid_at_install'], hub.country_code_to_chrome_id('JP'))
        self.assertEqual(prefs['intl']['accept_languages'], reg['accept_lang'])

        meta = app._get_profile_meta(row['dir'])
        self.assertEqual((meta['home_country'], meta['proxy_url']), ('JP', 'http://198.51.100.10:8080'))
        self.assertEqual(hub.decrypt_proxy_auth(meta['proxy_auth_dpapi']), ('reguser', 'S3cret-Pw'))
        exported = os.path.join(self.tmp, 'export.json')
        hub.export_settings_json(app.cfg, exported)
        with open(exported, encoding='utf-8') as f:
            exp_text = f.read()
        for text in (json.dumps(app.cfg), exp_text):
            self.assertNotIn('S3cret-Pw', text)
            self.assertNotIn('reguser', text)
        self.assertNotIn('proxy_auth_dpapi', exp_text)

    def _signup_app(self, st, proxy_geo=None, proxy=''):
        from unittest import mock
        app = hub.HubApp.__new__(hub.HubApp)
        for n in ('kill_switch_var', 'doh_var', 'geo_sync_var', 'speech_block_var', 'vpn_guard_var'):
            setattr(app, n, mock.Mock(get=lambda: True))
        app.active_vpn_adapter = {'if_index': 5}
        app.vpn_gateway = None
        app.ip_state = None
        app.root = None
        app.event_log = mock.Mock()
        app._tray_notify = mock.Mock()
        app._ensure_vpn_gateway = mock.Mock()
        app._selected_region_mode = lambda: 'AUTO'
        app._resolve_profile_proxy_for_check = lambda row: (proxy, bool(proxy))
        app._prepare_fresh_ip_then = lambda cb, proxy='', is_custom_proxy=False: cb(st, '203.0.113.10', proxy_geo)
        app._do_launch_selected = mock.Mock(return_value=True)
        return app

    def test_reg2_signup_launch_is_fail_closed(self):
        from unittest import mock
        from core import hub_launch
        row = {'dir': 'vault:x', 'is_vault': True}
        px = 'http://127.0.0.1:18080'
        good = self._signup_app(self._state())
        good._launch_signup(row)
        self.assertEqual(good._do_launch_selected.call_args.kwargs['start_url'], hub.GOOGLE_SIGNUP_URL)
        good._tray_notify.assert_called_once()

        cancelled = self._signup_app(self._state())
        cancelled._do_launch_selected.return_value = None
        cancelled._launch_signup(row)
        cancelled._tray_notify.assert_not_called()

        nl = {'ip': '198.51.100.7', 'country': 'NL'}
        blocked = (
            (self._signup_app(self._state('RU')), None),
            (self._signup_app(None), None),
            # VPN Guard включён, но шлюз не поднялся — IPv6 реально не перекрыт
            (self._signup_app(self._state(ipv6_leak=True)), None),
            (self._signup_app(self._state(), None, px), None),  # прокси перестал отвечать
            (self._signup_app(self._state(), nl, px), {**nl, 'g_terms': 'Russia', 'g_terms_code': 'RU'}),
        )
        for app, probe in blocked:
            with mock.patch.object(hub_launch.messagebox, 'showwarning') as warn:
                app._launch_signup(row, probe)
            warn.assert_called_once()
            app._do_launch_selected.assert_not_called()

    def test_reg2_dialog_signup_flow_tk(self):
        """Настоящий диалог: режимы, имя, Сейф по умолчанию, блокировка и создание через проверку."""
        import time
        import tkinter as tk
        from unittest import mock
        from core import ui_dialogs
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk дисплей недоступен в этом окружении')
        root.withdraw()
        try:
            app = self._signup_app(None)
            app.root = root
            app.fonts = {'ui': 'Segoe UI', 'display': 'Segoe UI', 'mono': 'Consolas'}
            app.profiles = [{'name': 'Google JP #1', 'dir': 'vault:a'}]
            app.reload_profiles = mock.Mock()
            app._pinned_system_proxy = lambda: ''
            app._apply_ip_state = lambda st: setattr(app, 'ip_state', st)
            app._create_account_profile = mock.Mock(return_value={'dir': 'vault:b', 'is_vault': True})
            app._launch_signup = mock.Mock()
            app._show_registration_blocked = mock.Mock()
            app._open_url_in_profile = mock.Mock()

            # root.after из чужого потока требует mainloop — в тесте выполняем проверку сразу
            class SyncThread:
                def __init__(self, target, daemon=None):
                    self.start = target

            def walk(w):
                yield w
                for c in w.winfo_children():
                    yield from walk(c)

            def texts():
                return [str(w.cget('text')) for w in walk(root) if isinstance(w, tk.Label)]

            def click(label):
                btn = next(w for w in walk(root) if isinstance(w, ui_dialogs.OledButton) and w._text == label)
                btn._command()

            def wait(cond):
                end = time.monotonic() + 5
                while not cond() and time.monotonic() < end:
                    root.update()
                    time.sleep(0.01)
                self.assertTrue(cond())

            with mock.patch.object(ui_dialogs, 'next_free_profile_dir', return_value='Profile 7'), \
                    mock.patch.object(ui_dialogs, 'check_ip_and_ai_services') as m_ip, \
                    mock.patch.object(ui_dialogs, 'messagebox'), \
                    mock.patch.object(ui_dialogs, 'threading', mock.Mock(Thread=SyncThread)), \
                    mock.patch.object(tk.Toplevel, 'grab_set'):
                m_ip.return_value = self._state('RU', g_terms='Russia', g_terms_code='RU')
                app.add_account_dialog(initial_mode='signup')
                root.update()
                click('Создать профиль')
                wait(lambda: app._show_registration_blocked.called)
                app._create_account_profile.assert_not_called()
                self.assertIn('Регистрация заблокирована', texts())

                m_ip.return_value = self._state()
                click('Проверить готовность')
                wait(lambda: 'Готово к регистрации под JP' in texts())
                click('Создать профиль')
                wait(lambda: app._launch_signup.called)
                args, kwargs = app._create_account_profile.call_args
                self.assertEqual(args[:2], ('Google JP #2', True))
                self.assertEqual(kwargs['home_country'], 'JP')

                # Вызов без аргументов работает как раньше: вход, обычный профиль, без ожидания сети
                m_ip.reset_mock()
                app.add_account_dialog()
                root.update()
                click('Создать профиль')
                args, kwargs = app._create_account_profile.call_args
                self.assertEqual(args[:2], ('Аккаунт #7', False))
                self.assertEqual(app._open_url_in_profile.call_args[0][1], hub.GOOGLE_SIGNIN_URL)
                m_ip.assert_not_called()
        finally:
            root.destroy()

    def test_reg3_reg4_menus_guide_and_agents_map(self):
        src = read_hub_ui_sources()
        for label in ('Создать новый Google-аккаунт под регион VPN...', 'Проверить регион аккаунта (Google Terms)',
                      'Сменить регион аккаунта (форма Google)...'):
            self.assertIn(label, src)
        from core.guide_content import build_guide_sections
        self.assertTrue(any('под регион VPN' in title for title, _ in build_guide_sections()))
        with open(os.path.join(PROJECT_DIR, 'AGENTS.md'), encoding='utf-8') as f:
            agents = f.read()
        self.assertIn('account_wizard.py', agents)
        self.assertLess(len(agents), 12000)


class TestKillSwitchReliability(HubTestCase):
    """Kill-Switch проверяется на поведении: без сети, без настоящих процессов браузера и без смены пояса ОС."""

    IP = '203.0.113.5'
    OTHER = '198.51.100.9'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_ks_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _monitor(self, first, confirm=(), **kw):
        """first — ответы обычной проверки по очереди (последний повторяется), confirm — ответ всех узлов."""
        from core import kill_switch as ks
        seq = list(first)

        def probe_first():
            ans = seq.pop(0) if len(seq) > 1 else seq[0]
            if isinstance(ans, Exception):
                raise ans
            return ans
        return ks.KillSwitchMonitor(self.IP, probe_first, lambda: list(confirm), **kw)

    def test_sources_are_ipv4_only_and_from_independent_networks(self):
        from core import chrome_engine, ip_checker, kill_switch as ks
        urls = [u for u, _ in ks.QUICK_IP_URLS]
        self.assertTrue(any('1.1.1.1' in u for u in urls))
        self.assertTrue(any('amazonaws.com' in u for u in urls))
        self.assertTrue(any('ipinfo.io' in u for u in urls))
        self.assertIs(ip_checker.QUICK_IP_URLS, ks.QUICK_IP_URLS)  # Хаб и watcher сверяют один и тот же IP
        for bad in ('', None, '2001:db8::1', '999.1.1.1', '1.2.3', '<html>'):
            self.assertFalse(ks.is_ipv4(bad), bad)
        self.assertEqual(ks.parse_ip_answer('fl=1\nip=203.0.113.5\nloc=us\n', True), (self.IP, 'US'))
        self.assertEqual(ks.parse_ip_answer('ip=2001:db8::1\nloc=US\n', True), (None, ''))
        self.assertEqual(ks.parse_ip_answer('2001:db8::1\n', False), (None, ''))
        # Модуль встраивается в watcher и не должен зависеть от core/
        self.assertNotIn('__KILL_SWITCH_MODULE__', chrome_engine.WATCHER_SOURCE)
        self.assertNotRegex(chrome_engine.WATCHER_SOURCE, r'(?m)^(?:from|import) core')

    def test_blocked_primary_source_falls_back_to_other_networks(self):
        from unittest import mock
        from core import kill_switch as ks

        def curl(cmd, **_kw):
            if 'amazonaws' in cmd[-1]:
                return b'198.51.100.9\n'
            raise OSError('blocked')
        with mock.patch.object(ks.subprocess, 'check_output', side_effect=curl) as m:
            self.assertEqual(ks.probe_first_ip(proxy='socks5://127.0.0.1:1080'), (self.OTHER, ''))
        for call in m.call_args_list:
            self.assertIn('--socks5-hostname', call.args[0])

    def test_silence_is_reported_as_blind_and_recovers(self):
        now = [100.0]
        states = []
        mon = self._monitor([(None, '')], on_state=lambda s: states.append(s), clock=lambda: now[0])
        for _ in range(3):
            self.assertEqual(mon.step()[0], 'unknown')
            now[0] += 2
        self.assertEqual(states, [])  # короткий сбой сети — не повод для тревоги
        now[0] += 10
        mon.step()
        mon.step()
        self.assertEqual(states, ['blind'])
        mon.probe_first = lambda: (self.IP, 'US')
        self.assertEqual(mon.step()[0], 'ok')
        self.assertEqual(states, ['blind', 'watching'])

    def test_state_is_retried_until_written(self):
        now = [0.0]
        results = [False, True]
        calls = []

        def on_state(state):
            calls.append(state)
            return results.pop(0)
        mon = self._monitor([(None, '')], on_state=on_state, clock=lambda: now[0])
        for _ in range(6):
            mon.step()
            now[0] += 5
        self.assertEqual(calls, ['blind', 'blind'])

    def test_ip_change_needs_confirmation(self):
        # Один узел ответил с другого маршрута, но исходный IP ещё виден — VPN жив
        alive = self._monitor([(self.OTHER, 'RU')], confirm=[(self.OTHER, ''), (self.IP, 'US')])
        self.assertEqual([alive.step()[0] for _ in range(5)], ['ok'] * 5)
        # Исходный IP не видит никто — закрываем с первой же проверки
        dropped = self._monitor([(self.OTHER, 'RU')], confirm=[(self.OTHER, 'RU')])
        self.assertEqual(dropped.step(), ('kill', self.OTHER, 'RU'))
        # Подтвердить некому: второе расхождение закрывает Chrome (fail-closed)
        silent = self._monitor([(self.OTHER, 'RU')])
        self.assertEqual([silent.step()[0] for _ in range(2)], ['unknown', 'kill'])

    def test_probe_exception_does_not_stop_watching(self):
        import threading
        from core import kill_switch as ks
        kills = []
        mon = self._monitor([RuntimeError('boom'), (self.IP, 'US'), (self.OTHER, 'RU')], confirm=[(self.OTHER, 'RU')])
        ks.run_kill_switch(mon, threading.Event(), 0.001, lambda ip, loc: kills.append((ip, loc)), retry_interval=0.001)
        self.assertEqual(kills, [(self.OTHER, 'RU')])

        # Chrome закрыли сами, пока шла проверка — срабатывания быть не должно
        stop = threading.Event()
        mon = self._monitor([(self.OTHER, 'RU')])
        mon.probe_all = lambda: stop.set() or [(self.OTHER, 'RU')]
        ks.run_kill_switch(mon, stop, 0.001, lambda *a: kills.append(a))
        self.assertEqual(len(kills), 1)

    def _run_watcher_part(self, expected_ip, curl):
        """Исполняет настоящий код watcher до запуска браузера; curl и taskkill подменены."""
        import subprocess
        import sys
        import time
        from unittest import mock
        from core import chrome_engine as ce
        lock = os.path.join(self.tmp, 'w.pid')
        job = {
            'mode': 'all', 'orig_tz': '', 'chrome_exe': 'C:/none/cc_test_browser.exe', 'kill_switch': True,
            'expected_ip': expected_ip, 'poll_interval': 0.01, 'my_lock': lock, 'expected_country': 'US',
            'kill_event_path': os.path.join(self.tmp, 'ev.json'), 'ks_state_path': ce.kill_switch_state_path(lock),
        }
        job_path = os.path.join(self.tmp, 'job.json')
        with open(job_path, 'w', encoding='utf-8') as f:
            json.dump(job, f)
        head, sep, _tail = ce.WATCHER_SOURCE.partition('proc = None\ntry:\n    proc = subprocess.Popen')
        self.assertTrue(sep)
        ns = {}
        with mock.patch.object(subprocess, 'check_output', side_effect=curl) as m_curl, \
             mock.patch.object(subprocess, 'run') as m_run, \
             mock.patch.object(sys, 'argv', ['watch.py', job_path]):
            exec(compile(head, 'watcher', 'exec'), ns)
            ns['stop_event'].wait(3 if expected_ip else 0.1)
            ns['stop_event'].set()
            time.sleep(0.05)
        return m_curl, m_run, job

    def test_watcher_code_closes_browser_and_writes_event(self):
        def curl(cmd, **_kw):
            return b'ip=198.51.100.9\nloc=RU\n' if 'trace' in cmd[-1] else b'198.51.100.9\n'
        _c, m_run, job = self._run_watcher_part(self.IP, curl)
        self.assertEqual([c.args[0] for c in m_run.call_args_list], [['taskkill', '/F', '/IM', 'cc_test_browser.exe', '/T']])
        ev = hub.consume_kill_event(job['kill_event_path'])
        self.assertEqual((ev['old_ip'], ev['new_ip'], ev['new_country']), (self.IP, self.OTHER, 'RU'))

    def test_watcher_without_baseline_is_shown_as_unarmed(self):
        from core import chrome_engine as ce
        m_curl, m_run, job = self._run_watcher_part('', AssertionError)
        m_curl.assert_not_called()
        m_run.assert_not_called()
        self.assertEqual(ce.read_kill_switch_state([job['my_lock']]), 'unarmed')

    def test_runtime_state_reports_the_worst_browser(self):
        from core import chrome_engine as ce, kill_switch as ks
        a, b = os.path.join(self.tmp, 'a.pid'), os.path.join(self.tmp, 'b.pid')

        def lock(path, **meta):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(f"{os.getpid()}\n{json.dumps({'kill_switch': True, 'expected_ip': self.IP, **meta})}\n")
        self.assertEqual(ce.read_kill_switch_state([a, b]), 'idle')
        lock(a)
        self.assertEqual(ce.read_kill_switch_state([a, b]), 'watching')
        lock(b, kill_switch=False)
        self.assertEqual(ce.read_kill_switch_state([a, b]), 'unarmed')
        self.assertTrue(ks.write_state_file(ce.kill_switch_state_path(a), 'blind'))
        self.assertEqual(ce.read_kill_switch_state([a, b]), 'blind')
        # Файл состояния не должен считаться lock-файлом другого watcher
        import fnmatch
        lp = ce.make_pid_lock_path('vault_ab12cd34', temp_dir=self.tmp)
        self.assertFalse(fnmatch.fnmatch(ce.kill_switch_state_path(lp), ce.pid_lock_glob(self.tmp)))

    def test_hub_warns_once_when_blind_and_clears_banner(self):
        from unittest import mock
        app = mock.Mock()
        app._ks_state = 'watching'
        app._KS_BLIND_TEXT = hub.HubApp._KS_BLIND_TEXT
        app.alert_lbl.cget.return_value = hub.HubApp._KS_BLIND_TEXT
        with mock.patch.object(hub, 'read_kill_switch_state', side_effect=['blind', 'blind', 'watching']):
            for _ in range(3):
                hub.HubApp._sync_kill_switch_state(app)
        app._show_alert_banner.assert_called_once()
        app._tray_notify.assert_called_once()
        app._hide_alert_banner.assert_called_once()

    def _launch_app(self, sys_proxy='', kill_switch=True):
        from unittest import mock
        app = hub.HubApp.__new__(hub.HubApp)
        for name in ('kill_switch_var', 'doh_var', 'speech_block_var', 'glic_var'):
            setattr(app, name, mock.Mock(get=mock.Mock(return_value=True)))
        app.kill_switch_var.get.return_value = kill_switch
        app.root = mock.Mock()
        app.event_log = mock.Mock()
        app._pinned_system_proxy = lambda: sys_proxy
        app._ensure_vpn_gateway = mock.Mock(return_value=None)
        app._confirm_ip_if_bad = mock.Mock(return_value=True)
        app._confirm_bound_country = lambda *a: True
        app._get_profile_meta = lambda *a: {}
        app._profile_proxy_endpoint = lambda *a: ''
        app._selected_region_mode = lambda: 'AUTO'
        app.ip_state = None
        app._apply_region_os_state = mock.Mock(return_value=('X', 1, 2))
        app._spawn_watcher = mock.Mock()
        app._finish_launch_regular = mock.Mock()
        app._run_kill_async = lambda kill_fn, on_done: (kill_fn(), on_done())
        app.restore_home_tz = mock.Mock()
        app.refresh_tz_label = app._refresh_protection_layers = lambda *a: None
        app._confirm_shared_timezone = mock.Mock(return_value=True)  # без настоящих lock-файлов
        return app

    def test_isolated_session_pins_system_proxy_everywhere(self):
        from unittest import mock
        from core import hub_launch
        px = 'http://127.0.0.1:10808'
        geo = {'ip': self.IP, 'country': 'NL', 'iana_tz': 'Europe/Amsterdam', 'utc_offset': None, 'city': ''}
        app = self._launch_app(sys_proxy=px)
        with mock.patch.object(hub_launch, 'find_chrome', return_value='chrome.exe'), \
             mock.patch.object(hub_launch, 'harden_user_data'):
            app._do_launch_isolated({'ok': True, 'ipinfo_country': 'RU'}, self.IP, proxy_geo=geo)
        args, kwargs = app._spawn_watcher.call_args
        self.assertIn(f'--proxy-server={px}', args[5])
        self.assertEqual(args[6], self.IP)
        self.assertEqual((kwargs['proxy'], kwargs['expected_country']), (px, 'NL'))
        self.assertEqual(args[2]['country'], 'NL')  # регион берём по прокси, а не по системной сети
        app._ensure_vpn_gateway.assert_not_called()

    def test_launch_without_known_ip_asks_first(self):
        from unittest import mock
        from core import hub_launch
        row = {'dir': 'Profile 1', 'name': 'Test', 'email': ''}
        st = {'ok': True, 'ipinfo_country': 'NL'}
        with mock.patch.object(hub_launch, 'find_chrome', return_value='chrome.exe'), \
             mock.patch.object(hub_launch, 'harden_user_data'), \
             mock.patch.object(hub_launch, 'read_lock_info', return_value=None), \
             mock.patch.object(hub_launch, 'get_running_chrome_pids', return_value=[]), \
             mock.patch.object(hub_launch.messagebox, 'askyesno', return_value=False) as ask:
            app = self._launch_app()
            self.assertIsNone(app._do_launch_selected(row, st, ''))
            app._do_launch_isolated(st, None)
            self.assertEqual(ask.call_count, 2)
            app._apply_region_os_state.assert_not_called()  # отказ не должен оставить чужой пояс
            app._finish_launch_regular.assert_not_called()
            app._spawn_watcher.assert_not_called()
            # IP известен или Kill-Switch выключен — лишних вопросов нет
            self.assertTrue(app._do_launch_selected(row, st, self.IP))
            self.assertTrue(self._launch_app(kill_switch=False)._do_launch_selected(row, st, ''))
            self.assertEqual(ask.call_count, 2)

    def test_open_chrome_is_not_closed_by_a_single_odd_answer(self):
        from unittest import mock
        from core import hub_launch
        row = {'dir': 'Profile 1', 'name': 'Test', 'email': ''}
        st = {'ok': True, 'ipinfo_country': 'NL'}
        meta = {'expected_ip': self.IP, 'proxy': '', 'region': 'NL', 'kill_switch': True}
        for answers, closed in (([(self.OTHER, ''), (self.IP, '')], False), ([(self.OTHER, '')], True)):
            app = self._launch_app()
            with mock.patch.object(hub_launch, 'find_chrome', return_value='chrome.exe'), \
                 mock.patch.object(hub_launch, 'read_lock_info', return_value=meta), \
                 mock.patch.object(hub_launch, 'probe_ip_sources', return_value=answers), \
                 mock.patch.object(hub_launch, 'kill_all_chrome_processes') as kill, \
                 mock.patch.object(hub_launch.subprocess, 'Popen') as popen, \
                 mock.patch.object(hub_launch.messagebox, 'showwarning'):
                app._do_launch_selected(row, st, self.OTHER)
            self.assertEqual((kill.called, popen.called), (closed, not closed))

    def test_protection_row_fits_minimum_window_width(self):
        import tkinter as tk
        from core import ui_oled
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk недоступен')
        try:
            root.withdraw()
            total = 60  # подпись «ЗАЩИТА»
            for text in ('VPN Guard · прокси', 'Kill-Switch · нет связи', 'AI Guard · выкл', 'Регион ОС · выкл', 'WebRTC · Пояс · Язык'):
                total += ui_oled.OledDotPill(root, text=text, height=25, font=('Segoe UI', 8, 'bold'), padx=9).winfo_reqwidth() + 6
            self.assertLessEqual(total, 880 - 2 * 18 - 2 * 17)
        finally:
            root.update()
            root.destroy()


class TestDataLossProtection(HubTestCase):
    """Бэкап, Корзина, общий часовой пояс и config.json: данные не теряются молча."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_data_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _write(self, data, *parts):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def _read(self, *parts):
        with open(os.path.join(self.tmp, *parts), encoding='utf-8') as f:
            return json.load(f)

    # --- п. 5: ключ шифрования в бэкапе
    def test_regular_profile_backup_keeps_login_key_without_other_profiles(self):
        from core import backup_manager, vault_trash
        self._write('{}', 'ud', 'Profile 1', 'Preferences')
        crypt = {'encrypted_key': 'S0VZ', 'app_bound_encrypted_key': 'QUJF'}
        self._write({
            'os_crypt': crypt,
            'profile': {'info_cache': {'Profile 2': {'user_name': 'neighbour@example.com'}}},
        }, 'ud', 'Local State')
        zp = os.path.join(self.tmp, 'b.zip')
        row = {'dir': 'Profile 1', 'name': 'T', 'browser': 'edge'}
        res = backup_manager.backup_profile_to_zip(row, {}, zp, chrome_user_data_dir=os.path.join(self.tmp, 'ud'))
        self.assertTrue(res['login_key'])
        with zipfile.ZipFile(zp) as zf:
            self.assertEqual(json.loads(zf.read('profile_data/Local State')), {'os_crypt': crypt})
            self.assertFalse(any(b'neighbour' in zf.read(n) for n in zf.namelist()))

        vaults = os.path.join(self.tmp, 'vaults')
        restored = backup_manager.restore_profile_from_zip(zp, vaults)
        self.assertTrue(restored['login_key'])
        self.assertEqual(backup_manager.read_login_key(restored['user_data_dir']), crypt)
        # Ключ Edge подходит только Edge: Сейф должен открываться тем же браузером
        self.assertEqual(vault_trash.list_vault_profiles(vaults)[0]['browser'], 'edge')

    def test_backup_without_login_key_is_reported(self):
        from core import backup_manager
        self._write('{}', 'ud', 'Profile 1', 'Preferences')
        zp = os.path.join(self.tmp, 'b.zip')
        for local_state in (None, 'не json', '[]', '{"os_crypt": {}}'):
            if local_state is not None:
                self._write(local_state, 'ud', 'Local State')
            res = backup_manager.backup_profile_to_zip(
                {'dir': 'Profile 1', 'name': 'T'}, {}, zp, chrome_user_data_dir=os.path.join(self.tmp, 'ud'))
            self.assertFalse(res['login_key'], local_state)
        self.assertFalse(backup_manager.restore_profile_from_zip(zp, os.path.join(self.tmp, 'v'))['login_key'])

    # --- п. 6: Корзина
    def _trash_profile(self):
        from core import vault_trash
        ud, trash = os.path.join(self.tmp, 'ud'), os.path.join(self.tmp, 'trash')
        self._write('{"mine": 1}', 'ud', 'Profile 3', 'Preferences')
        self._write({'profile': {'info_cache': {'Profile 3': {'name': 'A'}, 'Profile 6': {'name': 'B'}}}}, 'ud', 'Local State')
        meta = vault_trash.move_profile_to_trash(
            trash, os.path.join(ud, 'Profile 3'), kind='chrome_profile', original_key='Profile 3', display_name='A')
        return ud, trash, meta['id']

    def test_trashed_profile_is_not_listed(self):
        ud, _trash, _id = self._trash_profile()
        self.assertEqual(hub.load_profiles(ud), [])

    def test_restore_from_trash_when_path_is_taken(self):
        from core import vault_trash
        ud, trash, item = self._trash_profile()
        self._write('{"other": 1}', 'ud', 'Profile 3', 'Preferences')
        with self.assertRaises(FileExistsError):
            vault_trash.restore_trash_item(trash, item)
        self.assertEqual(len(vault_trash.list_trash_items(trash)), 1)  # отказ не теряет данные
        res = vault_trash.restore_trash_item(trash, item, as_new=True)
        # Номер 6 занят в Local State, хотя папки нет
        self.assertEqual((res['original_key'], res['restored_key']), ('Profile 3', 'Profile 7'))
        self.assertEqual(self._read('ud', 'Profile 7', 'Preferences'), {'mine': 1})
        self.assertEqual(self._read('ud', 'Profile 3', 'Preferences'), {'other': 1})
        self.assertEqual(vault_trash.list_trash_items(trash), [])

    def test_vault_restore_when_path_is_taken_gets_new_id(self):
        from core import vault_trash
        vaults, trash = os.path.join(self.tmp, 'vaults'), os.path.join(self.tmp, 'trash')
        self._write('{}', 'vaults', 'vault_aaaaaaaa', 'Default', 'Preferences')
        meta = vault_trash.move_profile_to_trash(
            trash, os.path.join(vaults, 'vault_aaaaaaaa'), kind='vault', original_key='vault_aaaaaaaa',
            display_name='A', vaults_root=vaults)
        self._write('{}', 'vaults', 'vault_aaaaaaaa', 'Default', 'Preferences')
        res = vault_trash.restore_trash_item(trash, meta['id'], vaults_root=vaults, as_new=True)
        self.assertNotEqual(res['restored_key'], 'vault_aaaaaaaa')
        rows = {r['vault_id']: r['name'] for r in vault_trash.list_vault_profiles(vaults)}
        self.assertEqual(rows[res['restored_key']], 'A')

    def test_restored_profile_keeps_its_proxy(self):
        from unittest import mock
        app = hub.HubApp.__new__(hub.HubApp)
        px = 'http://127.0.0.1:18080'
        app.cfg = {'profile_meta': {
            'Profile 3': {'proxy_url': px, 'proxy_auth_dpapi': 'x', 'proxy_fwd_port': 5000},
            'vault:vault_a': {'proxy_url': px},
        }}
        with mock.patch.object(hub, 'save_app_config', return_value=True):
            app._copy_meta_to_restored(
                {'kind': 'chrome_profile', 'original_key': 'Profile 3', 'restored_key': 'Profile 7', 'browser': 'chrome'})
            app._copy_meta_to_restored(
                {'kind': 'vault', 'original_key': 'vault_a', 'restored_key': 'vault_b', 'browser': 'edge'})
        self.assertEqual(app.cfg['profile_meta']['Profile 7'], {'proxy_url': px, 'proxy_auth_dpapi': 'x'})
        self.assertEqual(app.cfg['profile_meta']['vault:vault_b'], {'proxy_url': px})

    # --- п. 7: общий часовой пояс
    def test_launch_warns_when_other_browser_loses_its_timezone(self):
        from unittest import mock
        from core import chrome_engine as ce, hub_launch
        jp = {'token': 'vault_a', 'mode': 'pid', 'region': 'JP', 'target_tz': 'Tokyo Standard Time'}
        main = {'token': '', 'mode': 'all', 'region': 'JP', 'target_tz': 'Tokyo Standard Time'}
        app = hub.HubApp.__new__(hub.HubApp)
        app.profiles = [{'dir': 'Profile 1', 'name': 'P'}, {'dir': 'vault:vault_a', 'vault_id': 'vault_a', 'name': 'Мой Сейф'}]
        with mock.patch.object(ce, 'read_active_pid_locks', return_value=[jp, {'pid': 1}]), \
             mock.patch.object(ce, 'read_lock_info', side_effect=lambda p: main if p == ce.all_lock_paths()[0] else None), \
             mock.patch.object(hub_launch.messagebox, 'askyesno', return_value=False) as ask:
            self.assertFalse(app._confirm_shared_timezone({'win_tz': 'Pacific Standard Time'}))
            self.assertIn('Мой Сейф', ask.call_args.args[1])
            self.assertIn('Обычный браузер', ask.call_args.args[1])
            self.assertTrue(app._confirm_shared_timezone({'win_tz': 'Tokyo Standard Time'}))
            # Перезапуск самого себя — не конфликт
            self.assertEqual(
                ce.browsers_with_other_timezone('UTC', skip_lock=ce.all_lock_paths()[0], skip_token='vault_a'), [])
            self.assertEqual(ask.call_count, 1)

    def test_declined_timezone_change_cancels_launch(self):
        from unittest import mock
        from core import hub_launch
        app = TestKillSwitchReliability._launch_app(self)
        app._confirm_shared_timezone.return_value = False
        st = {'ok': True, 'ipinfo_country': 'NL'}
        with mock.patch.object(hub_launch, 'find_chrome', return_value='chrome.exe'), \
             mock.patch.object(hub_launch, 'harden_user_data'), \
             mock.patch.object(hub_launch, 'read_lock_info', return_value=None), \
             mock.patch.object(hub_launch, 'get_running_chrome_pids', return_value=[]):
            app._do_launch_selected({'dir': 'Profile 1', 'name': 'T', 'email': ''}, st, '203.0.113.5')
            app._do_launch_isolated(st, '203.0.113.5')
        app._apply_region_os_state.assert_not_called()
        app._spawn_watcher.assert_not_called()
        app._finish_launch_regular.assert_not_called()

    # --- п. 8: config.json
    def test_corrupt_config_is_restored_from_backup(self):
        path = os.path.join(self.tmp, 'config.json')
        cfg = hub.load_app_config(path)
        for note in ('старое', 'новое'):
            cfg['profile_meta'] = {'Profile 1': {'note': note}}
            self.assertTrue(hub.save_app_config(cfg, path))
        self.assertEqual(self._read('config.json.bak')['profile_meta']['Profile 1']['note'], 'старое')

        for broken in ('', '\x00' * 50, '{"kill_switch": tr', '[]'):
            self._write(broken, 'config.json')
            report = {}
            got = hub.load_app_config(path, report=report)
            self.assertEqual(report['problem'], 'restored', repr(broken))
            self.assertEqual(got['profile_meta']['Profile 1']['note'], 'старое')
        # Сохранение поверх битого файла не портит исправную копию
        self.assertTrue(hub.save_app_config(got, path))
        self.assertEqual(self._read('config.json.bak')['profile_meta']['Profile 1']['note'], 'старое')
        report = {}
        hub.load_app_config(path, report=report)
        self.assertEqual(report['problem'], '')

    def test_corrupt_config_without_backup_is_kept_aside(self):
        path = self._write('{"profile_meta": {"Profile 1"', 'config.json')
        report = {}
        self.assertTrue(hub.load_app_config(path, report=report)['kill_switch'])
        self.assertEqual(report['problem'], 'reset')
        with open(path + '.corrupt', encoding='utf-8') as f:
            self.assertIn('Profile 1', f.read())

    def test_failed_save_is_reported_once(self):
        from unittest import mock
        blocker = self._write('x', 'file')
        self.assertFalse(hub.save_app_config({}, os.path.join(blocker, 'config.json')))
        app = hub.HubApp.__new__(hub.HubApp)
        app.cfg, app.root, app.event_log = {}, mock.Mock(), mock.Mock()
        with mock.patch.object(hub, 'save_app_config', side_effect=[False, False, True, False]):
            self.assertEqual([app._save_cfg() for _ in range(4)], [False, False, True, False])
        self.assertEqual(app.root.after.call_count, 2)


class TestAuditFixes(HubTestCase):
    """Остальные замечания аудита: отчёт, AI Guard, закрытие Хаба, сбои запуска, импорт, удаление."""

    A, B = '203.0.113.5', '198.51.100.9'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='clean_chrome_audit_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _app(self, **attrs):
        from unittest import mock
        app = hub.HubApp.__new__(hub.HubApp)
        app.root = mock.Mock()
        app.root.after = lambda _ms, fn, *a: fn(*a)
        app.event_log = mock.Mock()
        app.ip_state = None
        app.vpn_gateway = None
        for k, v in attrs.items():
            setattr(app, k, v)
        return app

    # --- п. 9
    def test_support_report_never_contains_ip(self):
        from core import event_log
        rep = event_log.build_anonymous_support_report(
            '1.9.0', '136.0.7103.114',
            'IP:203.0.113.5, IPv6 2001:db8::1 (fe80::1)\nпрокси http://198.51.100.9:8080 через 127.0.0.1:5000',
            '2026-12-23 04:19:38  [i] смена 203.0.113.5 -> 198.51.100.9.')
        for ip in ('203.0.113.5', '198.51.100.9', '2001:db8', 'fe80'):
            self.assertNotIn(ip, rep)
        for keep in ('136.0.7103.114', '04:19:38', '127.0.0.1:5000', '<IP>:8080'):
            self.assertIn(keep, rep)

    # --- п. 10
    def test_ai_guard_does_not_trust_outdated_ip(self):
        from unittest import mock
        app = self._app(ip_state={'ip': self.A, 'ipinfo_country': 'NL'})
        with mock.patch.object(hub, 'get_best_vpn_adapter', return_value=None) as adapter:
            self.assertTrue(app._is_vpn_safe_for_ai_guard())  # роутерный VPN: адаптера нет и не было
            app._ip_misses = 1
            self.assertFalse(app._is_vpn_safe_for_ai_guard())
            app._ip_misses, app._ip_had_adapter = 0, True  # туннель, при котором узнали IP, пропал
            self.assertFalse(app._is_vpn_safe_for_ai_guard())
            adapter.return_value = {'name': 'tun'}
            self.assertTrue(app._is_vpn_safe_for_ai_guard())
            app.ip_state = {'ip': self.A, 'ipinfo_country': 'RU'}
            self.assertFalse(app._is_vpn_safe_for_ai_guard())

    # --- п. 11
    def test_closing_window_keeps_hub_alive_for_password_proxy(self):
        import types
        from unittest import mock
        app = self._app(ai_guard=types.SimpleNamespace(enabled=False), hide_to_tray=mock.Mock(),
                        exit_app=mock.Mock(), _tray_notify=mock.Mock(),
                        _auth_forwarders={'p': (types.SimpleNamespace(is_running=True), 'sig')})
        with mock.patch.object(hub, 'any_watcher_alive', return_value=True) as alive, \
             mock.patch.object(hub.messagebox, 'askyesno', return_value=False) as ask:
            app._on_close_window()
            app._exit_from_tray()
            app.exit_app.assert_not_called()
            app.hide_to_tray.assert_called_once()
            alive.return_value = False  # браузер закрыт — держать Хаб незачем
            app._on_close_window()
            app._exit_from_tray()
            self.assertEqual((app.exit_app.call_count, ask.call_count), (2, 1))

    # --- п. 12
    def test_corrupt_local_state_is_reported_before_timezone_change(self):
        from unittest import mock
        from core import hub_launch
        ud = os.path.join(self.tmp, 'ud')
        os.makedirs(ud)
        app = self._app(doh_var=mock.Mock(), _apply_region_os_state=mock.Mock(return_value=('X', 1, 2)),
                        _spawn_watcher=mock.Mock(), restore_home_tz=mock.Mock(),
                        refresh_tz_label=lambda: None, _refresh_protection_layers=lambda: None)
        reg = hub.build_region_config('NL')
        for broken in ('{"a": ', '[]', ''):
            with open(os.path.join(ud, 'Local State'), 'w', encoding='utf-8') as f:
                f.write(broken)
            with mock.patch.object(hub_launch.messagebox, 'showerror') as err:
                self.assertFalse(app._start_browser('all', reg, None, ud, 'Default', [], self.A))
            err.assert_called_once()
        app._apply_region_os_state.assert_not_called()

        os.remove(os.path.join(ud, 'Local State'))
        self.assertTrue(app._start_browser('all', reg, None, ud, 'Default', [], self.A))
        app._spawn_watcher.side_effect = OSError('disk full')
        with mock.patch.object(hub_launch.messagebox, 'showerror') as err, \
             mock.patch.object(hub_launch, 'any_watcher_alive', return_value=False):
            self.assertFalse(app._start_browser('all', reg, None, ud, 'Default', [], self.A))
        err.assert_called_once()
        app.restore_home_tz.assert_called_once()

    def test_unhandled_ui_error_is_logged_and_shown_once(self):
        import sys
        from unittest import mock
        app = self._app()
        with mock.patch.object(hub.messagebox, 'showerror') as err:
            for _ in range(3):
                try:
                    raise RuntimeError('boom')
                except RuntimeError:
                    app._on_ui_error(*sys.exc_info())
        err.assert_called_once()
        self.assertIn('RuntimeError: boom (test_hub.py:', app.event_log.record.call_args.args[1])

    def test_failed_ip_check_does_not_block_next_launch(self):
        import threading
        from unittest import mock
        from core import hub_launch
        done, errors = threading.Event(), []

        def after(_ms, fn):
            try:
                fn()
            except Exception as e:
                errors.append(str(e))
            done.set()
        app = self._app(_launching=False, _set_launch_buttons_state=mock.Mock())
        app.root.after = after
        with mock.patch.object(hub_launch, 'quick_check_ip', side_effect=RuntimeError('boom')):
            app._prepare_fresh_ip_then(self.fail)
            self.assertTrue(done.wait(5))
        self.assertEqual(errors, ['boom'])
        self.assertFalse(app._launching)
        app._set_launch_buttons_state.assert_called_with(True)

    # --- п. 13
    def test_import_keeps_proxy_password_and_lists_proxy_changes(self):
        from core import backup_manager as bm
        px = 'http://127.0.0.1:18080'
        cur = {'profile_meta': {
            'Profile 1': {'proxy_url': px, 'proxy_auth_dpapi': 'secret', 'proxy_fwd_port': 5000},
            'Profile 2': {'proxy_url': px, 'proxy_auth_dpapi': 'secret'},
        }}
        path = os.path.join(self.tmp, 's.json')
        bm.export_settings_json(cur, path)
        with open(path, encoding='utf-8') as f:
            self.assertNotIn('secret', f.read())
        same = bm.import_settings_json(path, cur)
        self.assertEqual(same['profile_meta'], cur['profile_meta'])
        self.assertEqual(bm.changed_proxies(cur, same), [])

        bm.export_settings_json({'profile_meta': {'Profile 2': {'proxy_url': 'http://127.0.0.1:9999'}}}, path)
        got = bm.import_settings_json(path, cur)
        self.assertNotIn('proxy_auth_dpapi', got['profile_meta']['Profile 2'])  # пароль от другого прокси не подходит
        self.assertEqual(bm.changed_proxies(cur, got), [('Profile 2', px, 'http://127.0.0.1:9999')])

    def test_import_updates_window_so_old_values_do_not_come_back(self):
        from unittest import mock
        from core import ui_dialogs

        class Var:
            def __init__(self): self.v = None
            def set(self, v): self.v = v
            def get(self): return self.v
        names = ('kill_switch_var', 'vpn_guard_var', 'geo_sync_var', 'glic_var', 'doh_var', 'speech_block_var', 'ai_guard_var',
                 'mask_ip_var', 'capture_exclude_var', 'auto_update_var', 'region_var', 'browser_var', 'seasonal_var')
        app = self._app(**{n: Var() for n in names}, ai_guard=mock.Mock(), cfg=hub.sanitize_app_config({
            'region_mode': 'NL', 'ai_guard_enabled': True, 'mask_ip_ui': True, 'kill_switch': True,
            'auto_update_check': False, 'exclude_from_capture': False, 'browser_flavor': 'chrome'}))
        app._code_to_region_label = {'AUTO': 'Авто', 'NL': 'NL — Нидерланды'}
        app._label_to_region_code = {v: k for k, v in app._code_to_region_label.items()}
        for name in ('_apply_capture_exclusion_all', '_apply_seasonal_theme', 'reload_profiles',
                     '_update_region_ui', '_refresh_protection_layers'):
            setattr(app, name, mock.Mock())
        with mock.patch.object(ui_dialogs, 'set_capture_exclusion_default'), \
             mock.patch.object(ui_dialogs, 'find_browser_exe', return_value=''):
            app._sync_ui_from_cfg()
        before = dict(app.cfg)
        with mock.patch.object(hub, 'save_app_config', return_value=True):
            app._on_prefs_changed()  # любой следующий клик в окне
        self.assertEqual({k: app.cfg[k] for k in before}, before)
        app.ai_guard.set_enabled.assert_called_once_with(True)

    # --- п. 14
    def test_split_routing_does_not_trigger_full_check_every_tick(self):
        from unittest import mock
        app = self._app(ip_state={'ip': self.A})

        def full_check(ipinfo_ip):
            def refresh(on_done):
                st = {'ip': ipinfo_ip}
                app._note_new_ip_state(st)
                app.ip_state = st
                on_done(st)
            return refresh
        with mock.patch.object(hub, 'get_best_vpn_adapter', return_value=None):
            app.refresh_ip_async = full_check(self.A)
            self.assertFalse(app._is_known_ip(self.B))
            app._refresh_after_ip_change(self.B)
            self.assertTrue(app._is_known_ip(self.B))  # два выхода одной сети — больше не проверяем
            self.assertFalse(app._is_known_ip('192.0.2.7'))
            app.refresh_ip_async = full_check('192.0.2.7')
            app._refresh_after_ip_change('192.0.2.7')
            self.assertFalse(app._is_known_ip(self.B))  # VPN сменился: старый адрес снова подозрителен
            app._ip_aliases = {self.B: hub.time.monotonic() - app._IP_ALIAS_TTL_S - 1}
            self.assertFalse(app._is_known_ip(self.B))

    # --- п. 15
    def test_uninstaller_keeps_vaults_visible_and_removes_only_own_shortcuts(self):
        import subprocess
        import sys
        from core import win_system
        if sys.platform != 'win32':
            self.skipTest('Windows only')
        base = os.path.join(self.tmp, 'CleanChromeHub')
        app_dir, desk = os.path.join(base, 'app'), os.path.join(self.tmp, 'desk')
        for d in (app_dir, desk, os.path.join(base, 'vaults', 'vault_aaaaaaaa')):
            os.makedirs(d)
        for title, folder in (('Мой', app_dir), ('Портативный', os.path.join(self.tmp, 'other'))):
            spec = win_system.build_profile_shortcut_spec(
                'Profile 1', title, os.path.join(folder, 'hub.py'), sys.executable, desktop_dir=desk)
            self.assertTrue(win_system.create_profile_desktop_shortcut(spec), win_system._LAST_SHORTCUT_ERROR)
        r = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
             os.path.join(PROJECT_DIR, 'installer', 'uninstall.ps1'),
             '-InstallDir', app_dir, '-DesktopDir', desk, '-Silent', '-SkipSystemHooks'],
            env={**os.environ, 'LOCALAPPDATA': self.tmp}, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60, creationflags=0x08000000)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(desk), ['Чистый хром — Портативный.lnk'])
        self.assertTrue(os.path.isdir(os.path.join(base, 'vaults', 'vault_aaaaaaaa')))
        self.assertIn('vaults', r.stdout.decode('utf-8', 'ignore'))

    def test_search_trace_is_added_after_window_is_built(self):
        # Подсказка в поиске пишется при сборке окна: раньше это давало скрытую ошибку при каждом старте
        with open(HUB_PATH, encoding='utf-8') as f:
            src = f.read()
        self.assertGreater(src.index("search_var.trace_add('write'"), src.index('        self._build_ui()'))

    # --- мелочи
    def test_small_findings(self):
        import ast
        import re
        from core import win_system
        self.assertEqual(win_system.country_to_win_geoid('EE'), 70)
        self.assertEqual(win_system.geoid_to_country(70), 'EE')
        with open(os.path.join(PROJECT_DIR, 'core', 'hub_launch.py'), encoding='utf-8') as f:
            tree = ast.parse(f.read())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'harden_user_data']
        self.assertEqual(len(calls), 5)
        for call in calls:
            self.assertIn('doh_enabled', [k.arg for k in call.keywords])  # сброс не включает DoH обратно
        wf = os.path.join(PROJECT_DIR, '.github', 'workflows')
        for name in os.listdir(wf):
            with open(os.path.join(wf, name), encoding='utf-8') as f:
                for ref in re.findall(r'uses:\s*\S+@(\S+)', f.read()):
                    self.assertRegex(ref, r'^[0-9a-f]{40}$', name)

    def test_long_work_runs_outside_window_thread(self):
        import threading
        import time
        import tkinter as tk
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk недоступен')
        try:
            root.withdraw()
            app = self._app(root=root, fonts={'ui': 'Segoe UI'})
            got = []

            def bad():
                raise OSError('нет места')
            for work in (threading.get_ident, bad):
                app._run_busy('Работаю…', work, lambda res, err: got.append((res, err)))
            end = time.time() + 5

            def poll():
                if len(got) == 2 or time.time() > end:
                    root.quit()
                else:
                    root.after(10, poll)
            poll()
            root.mainloop()  # как в Хабе: ответ из фонового потока принимает работающий цикл окна
            ok = next(r for r, e in got if e is None)
            self.assertNotEqual(ok, threading.get_ident())
            self.assertEqual([str(e) for _r, e in got if e], ['нет места'])
        finally:
            root.update()
            root.destroy()


class TestSuiteSafety(HubTestCase):
    """Тесты не должны трогать настоящие данные пользователя (AGENTS.md)."""

    def test_update_calls_in_tests_always_use_temp_backup_dir(self):
        # apply_update_from_zip по умолчанию стирает и перезаписывает настоящий бэкап
        # %LOCALAPPDATA%\CleanChromeHub\backup_prev — в тестах backup_dir обязателен.
        import ast
        with open(os.path.abspath(__file__), encoding='utf-8') as f:
            tree = ast.parse(f.read())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and getattr(n.func, 'attr', getattr(n.func, 'id', '')) == 'apply_update_from_zip']
        self.assertGreater(len(calls), 3)
        for call in calls:
            self.assertIn('backup_dir', [k.arg for k in call.keywords],
                          f'Строка {call.lineno}: apply_update_from_zip без backup_dir')

if __name__ == '__main__':
    unittest.main(verbosity=2)
