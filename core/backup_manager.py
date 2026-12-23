"""1-клик экспорт/импорт настроек (.json) и компактный бэкап/перенос профилей и Сейфов (.zip)
с пропуском тяжёлых кэшей и защитой от Zip-Slip."""

import ctypes
import json
import os
import shutil
import sys
import time
import uuid
import zipfile
from ctypes import wintypes

from core.browsers import normalize_browser_key
from core.chrome_engine import sanitize_app_config
from core.constants import APP_VERSION
from core.vault_trash import is_symlink_or_junction, load_vault_index, save_vault_index

BACKUP_META_FILENAME = 'hub_backup_meta.json'
DPAPI_SUFFIX = '.dpapi'
CRYPTPROTECT_UI_FORBIDDEN = 0x01

SENSITIVE_BACKUP_PATHS = frozenset({
    'cookies',
    'login data',
    'login data for account',
    'web data',
    'network/cookies',
})


if sys.platform == 'win32':
    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ('cbData', wintypes.DWORD),
            ('pbData', ctypes.POINTER(ctypes.c_ubyte)),
        ]


def _init_dpapi():
    if sys.platform != 'win32':
        return None, None
    c32 = ctypes.WinDLL('crypt32', use_last_error=True)
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    p_blob = ctypes.POINTER(_DATA_BLOB)
    c32.CryptProtectData.argtypes = [
        p_blob, wintypes.LPCWSTR, p_blob, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, p_blob,
    ]
    c32.CryptProtectData.restype = wintypes.BOOL
    c32.CryptUnprotectData.argtypes = [
        p_blob, ctypes.c_void_p, p_blob, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, p_blob,
    ]
    c32.CryptUnprotectData.restype = wintypes.BOOL
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.LocalFree.restype = ctypes.c_void_p
    return c32, k32


_CRYPT32, _DPAPI_K32 = _init_dpapi()


def dpapi_protect(data):
    """Шифрует байты через Windows DPAPI (ключ привязан к текущему пользователю Windows)."""
    raw = bytes(data)
    if sys.platform != 'win32' or _CRYPT32 is None or _DPAPI_K32 is None:
        raise RuntimeError('DPAPI-шифрование доступно только в Windows.')
    buf = (ctypes.c_ubyte * max(1, len(raw))).from_buffer_copy(raw if raw else b'\x00')
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    ok = _CRYPT32.CryptProtectData(
        ctypes.byref(in_blob), None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise RuntimeError(f'Ошибка DPAPI CryptProtectData (код {err}).')
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            _DPAPI_K32.LocalFree(out_blob.pbData)


def dpapi_unprotect(data):
    """Расшифровывает байты DPAPI, зашифрованные текущим пользователем Windows."""
    raw = bytes(data)
    if sys.platform != 'win32' or _CRYPT32 is None or _DPAPI_K32 is None:
        raise RuntimeError('DPAPI-расшифровка доступна только в Windows.')
    if not raw:
        raise RuntimeError('Пустые зашифрованные данные DPAPI.')
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    ok = _CRYPT32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob),
    )
    if not ok:
        raise RuntimeError(
            'Не удалось расшифровать защищённый файл бэкапа (DPAPI): '
            'бэкап сделан другим пользователем Windows или архив повреждён.'
        )
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            _DPAPI_K32.LocalFree(out_blob.pbData)


def _is_sensitive_backup_rel(rel_inside_profile_data):
    norm = (rel_inside_profile_data or '').replace('\\', '/').lstrip('/').lower()
    if norm in SENSITIVE_BACKUP_PATHS:
        return True
    parts = norm.split('/', 1)
    if len(parts) == 2 and parts[1] in SENSITIVE_BACKUP_PATHS:
        return True
    return False

SKIP_DIR_NAMES = frozenset({
    'cache', 'code cache', 'gpucache', 'grshadercache', 'shadercache',
    'dawngraphitecache', 'dawnwebgpucache', 'crashpad', 'browsermetrics',
    'component_crx_cache', 'extensions_crx_cache', 'optimization_guide_model_store',
    'safebrowsing', 'cachestorage',
})
SKIP_FILE_SUFFIXES = ('.tmp', '.lock', 'lockfile')
# Защита от Zip-Bomb при восстановлении: суммарный объём распаковки и степень сжатия
RESTORE_MAX_UNCOMPRESSED_BYTES = 8 * 1024 * 1024 * 1024  # 8 GiB
RESTORE_MAX_RATIO = 200

PORTABLE_CONFIG_KEYS = (
    'home_tz', 'home_geoid', 'sync_win_geoid', 'kill_switch', 'vpn_guard',
    'ai_guard_enabled', 'ai_guard_apps', 'region_mode', 'glic_enabled',
    'chrome_doh', 'block_speech_api', 'seasonal_theme', 'mask_ip_ui', 'browser_flavor',
    'exclude_from_capture', 'auto_update_check',
)


def strip_proxy_secrets(profile_meta):
    """V15-2: копия profile_meta без зашифрованных паролей прокси (для переносимых файлов)."""
    out = {}
    for k, v in (profile_meta or {}).items():
        if isinstance(v, dict):
            v = {mk: mv for mk, mv in v.items() if mk not in ('proxy_auth_dpapi', 'proxy_fwd_port')}
        out[k] = v
    return out


def export_settings_json(cfg, dest_path, app_version=APP_VERSION):
    cfg_out = dict(cfg or {})
    if isinstance(cfg_out.get('profile_meta'), dict):
        # Пароль прокси привязан к пользователю Windows (DPAPI) — в переносимый .json не кладём
        cfg_out['profile_meta'] = strip_proxy_secrets(cfg_out['profile_meta'])
    payload = {
        'format': 'clean_chrome_hub_config_v1',
        'exported_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'app_version': app_version,
        'config': cfg_out,
    }
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    tmp = dest_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, dest_path)
    return dest_path


def import_settings_json(src_path, current_cfg, merge=True):
    with open(src_path, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError('Файл не является корректным JSON-объектом настроек.')
    imported = raw.get('config') if raw.get('format') == 'clean_chrome_hub_config_v1' else raw
    if not isinstance(imported, dict):
        raise ValueError('В файле отсутствуют данные настроек.')

    result = dict(current_cfg) if merge else {}
    for k in PORTABLE_CONFIG_KEYS:
        if k in imported:
            result[k] = imported[k]

    if isinstance(imported.get('profile_meta'), dict):
        pm = dict(result.get('profile_meta') or {}) if merge else {}
        for pkey, pval in imported['profile_meta'].items():
            if isinstance(pval, dict):
                entry = dict(pval)
                cur = pm.get(pkey)
                if isinstance(cur, dict) and cur.get('proxy_url') and cur['proxy_url'] == entry.get('proxy_url'):
                    # Пароль в файл не выгружается: для того же прокси оставляем сохранённый на этом ПК
                    for secret in ('proxy_auth_dpapi', 'proxy_fwd_port'):
                        if secret in cur:
                            entry.setdefault(secret, cur[secret])
                pm[pkey] = entry
        result['profile_meta'] = pm

    # Импортированный файл — внешние данные: приводим типы ("false" -> False, мусорный GeoID -> None)
    return sanitize_app_config(result, current_cfg)


def changed_proxies(old_cfg, new_cfg):
    """[(ключ профиля, было, стало)] — у каких профилей импорт меняет прокси."""
    old, new = (old_cfg.get('profile_meta') or {}), (new_cfg.get('profile_meta') or {})
    out = []
    for key in sorted(set(old) | set(new)):
        was = (old.get(key) or {}).get('proxy_url') or ''
        now = (new.get(key) or {}).get('proxy_url') or ''
        if was != now:
            out.append((key, was, now))
    return out


BACKUP_FAILED_SAMPLES_MAX = 10


def is_path_inside(path, folder):
    """True, если path лежит внутри folder (или совпадает с ней) — с учётом регистра и симлинков Windows."""
    try:
        p = os.path.normcase(os.path.realpath(path))
        f = os.path.normcase(os.path.realpath(folder))
        return os.path.commonpath([p, f]) == f
    except ValueError:
        return False  # разные диски


def read_login_key(user_data_dir):
    """Раздел os_crypt из Local State — ключ, которым браузер шифрует куки и пароли; {} если его нет.

    Сам ключ уже защищён DPAPI: он читается только на этом ПК под этим пользователем Windows."""
    try:
        with open(os.path.join(user_data_dir, 'Local State'), 'r', encoding='utf-8') as f:
            os_crypt = json.load(f).get('os_crypt')
    except (OSError, ValueError, AttributeError):
        return {}
    return os_crypt if isinstance(os_crypt, dict) and os_crypt.get('encrypted_key') else {}


def backup_profile_to_zip(profile_row, profile_meta, dest_zip, chrome_user_data_dir='', app_version=APP_VERSION, encrypt=True):
    """Архивирует обычный профиль Chrome или Сейф в компактный .zip без тяжёлых кэшей.
    При encrypt=True чувствительные файлы (Cookies, Login Data, Web Data) шифруются через DPAPI."""
    is_vault = bool(profile_row.get('is_vault'))
    if is_vault:
        src_dir = profile_row.get('user_data_dir') or ''
        base_ud = src_dir
    else:
        base_ud = profile_row.get('user_data_dir') or chrome_user_data_dir
        src_dir = os.path.join(base_ud, profile_row['dir'])

    if not src_dir or not os.path.isdir(src_dir):
        raise FileNotFoundError(f'Папка профиля не найдена: {src_dir}')
    if is_path_inside(dest_zip, src_dir):
        # Архив внутри архивируемой папки попал бы сам в себя и рос бы во время упаковки
        raise ValueError('Нельзя сохранять бэкап внутрь папки самого профиля — выберите другую папку.')

    login_key = read_login_key(base_ud)
    do_encrypt = bool(encrypt) and (sys.platform == 'win32')
    meta_payload = {
        'format': 'clean_chrome_profile_backup_v1',
        'app_version': app_version,
        'backed_up_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'source_dir': profile_row['dir'],
        'display_name': profile_row.get('name') or profile_row['dir'],
        'email': profile_row.get('email') or '',
        'was_vault': is_vault,
        'browser': normalize_browser_key(profile_row.get('browser')),
        'encrypted': do_encrypt,
        'profile_meta': strip_proxy_secrets({'_': profile_meta or {}})['_'] if isinstance(profile_meta, dict) else {},
    }

    os.makedirs(os.path.dirname(os.path.abspath(dest_zip)), exist_ok=True)
    tmp_zip = dest_zip + '.tmp'
    files_added = 0
    files_skipped = 0
    files_failed = 0
    failed_samples = []
    files_encrypted = 0

    try:
        with zipfile.ZipFile(tmp_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr(BACKUP_META_FILENAME, json.dumps(meta_payload, ensure_ascii=False, indent=2))
            if login_key and not is_vault:
                # Local State общий для всех профилей браузера: берём только ключ, без чужих имён и почт
                zf.writestr('profile_data/Local State', json.dumps({'os_crypt': login_key}))
                files_added += 1
            for root_d, dirnames, filenames in os.walk(src_dir):
                # Не уходим по NTFS junction / симлинкам за пределы профиля
                dirnames[:] = [
                    d for d in dirnames
                    if d.lower() not in SKIP_DIR_NAMES and not is_symlink_or_junction(os.path.join(root_d, d))
                ]
                for fn in filenames:
                    fn_l = fn.lower()
                    full_p = os.path.join(root_d, fn)
                    if any(fn_l.endswith(suf) for suf in SKIP_FILE_SUFFIXES) or is_symlink_or_junction(full_p):
                        files_skipped += 1
                        continue
                    rel_p = os.path.relpath(full_p, src_dir)
                    arc_rel = rel_p if is_vault else os.path.join('Default', rel_p)
                    arc_name = os.path.join('profile_data', arc_rel).replace('\\', '/')
                    try:
                        if do_encrypt and _is_sensitive_backup_rel(arc_rel):
                            with open(full_p, 'rb') as sf:
                                raw_bytes = sf.read()
                            enc_bytes = dpapi_protect(raw_bytes)
                            zf.writestr(arc_name + DPAPI_SUFFIX, enc_bytes)
                            files_encrypted += 1
                        else:
                            zf.write(full_p, arc_name)
                        files_added += 1
                    except OSError as e:
                        # Файл занят Chrome или нечитаем — копия НЕполная, об этом надо сказать прямо
                        files_failed += 1
                        if len(failed_samples) < BACKUP_FAILED_SAMPLES_MAX:
                            failed_samples.append(f'{arc_rel} ({type(e).__name__})')
        os.replace(tmp_zip, dest_zip)
    except Exception:
        if os.path.exists(tmp_zip):
            try:
                os.remove(tmp_zip)
            except OSError:
                pass
        raise

    return {
        'files_added': files_added,
        'files_skipped': files_skipped,
        'files_failed': files_failed,
        'failed_samples': failed_samples,
        'complete': files_failed == 0,
        'files_encrypted': files_encrypted,
        'login_key': bool(login_key),
        'encrypted': do_encrypt,
        'size_mb': os.path.getsize(dest_zip) / (1024 * 1024),
    }


def restore_profile_from_zip(zip_path, vaults_root):
    """Безопасно восстанавливает .zip-бэкап профиля как новый изолированный Сейф (с защитой Zip-Slip)."""
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f'Архив не найден: {zip_path}')

    os.makedirs(vaults_root, exist_ok=True)
    vid = 'vault_' + uuid.uuid4().hex[:8]
    dest_dir = os.path.join(vaults_root, vid)
    os.makedirs(dest_dir, exist_ok=True)
    dest_real = os.path.realpath(dest_dir)

    meta = {}
    extracted = 0
    try:
        try:
            zf_ctx = zipfile.ZipFile(zip_path, 'r')
        except zipfile.BadZipFile:
            raise RuntimeError('Архив повреждён или это не ZIP-файл — восстановление невозможно.') from None
        with zf_ctx as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise RuntimeError(f'Архив повреждён: ошибка контрольной суммы в файле {bad_member}.')
            names = zf.namelist()
            if BACKUP_META_FILENAME in names:
                try:
                    meta = json.loads(zf.read(BACKUP_META_FILENAME).decode('utf-8', 'ignore'))
                except Exception:
                    meta = {}

            has_prefix = any(n.startswith('profile_data/') or n.startswith('profile_data\\') for n in names)
            total_declared = 0
            for info in zf.infolist():
                total_declared += max(0, info.file_size)
                if info.file_size > 1024 * 1024 and info.compress_size > 0 \
                        and info.file_size / info.compress_size > RESTORE_MAX_RATIO:
                    raise RuntimeError(f'Подозрительно высокая степень сжатия (Zip-Bomb): {info.filename}')
            if total_declared > RESTORE_MAX_UNCOMPRESSED_BYTES:
                raise RuntimeError('Архив слишком велик для восстановления (Zip-Bomb защита, лимит 8 ГиБ).')
            for info in zf.infolist():
                if info.is_dir():
                    continue
                n = info.filename.replace('\\', '/')
                if n == BACKUP_META_FILENAME:
                    continue
                if has_prefix:
                    if not n.startswith('profile_data/'):
                        continue
                    rel = n[len('profile_data/'):]
                else:
                    rel = n
                if not rel or rel.startswith('/') or '..' in rel.split('/'):
                    continue
                is_dpapi = rel.lower().endswith(DPAPI_SUFFIX)
                out_rel = rel[:-len(DPAPI_SUFFIX)] if is_dpapi else rel
                if not out_rel or out_rel.startswith('/') or '..' in out_rel.split('/'):
                    continue
                target_path = os.path.realpath(os.path.join(dest_real, out_rel))
                if os.path.commonpath([dest_real, target_path]) != dest_real:
                    continue
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                if is_dpapi:
                    with zf.open(info, 'r') as src_f:
                        enc_data = src_f.read()
                    plain_data = dpapi_unprotect(enc_data)
                    with open(target_path, 'wb') as out_f:
                        out_f.write(plain_data)
                else:
                    with zf.open(info, 'r') as src_f, open(target_path, 'wb') as out_f:
                        shutil.copyfileobj(src_f, out_f)
                extracted += 1
    except Exception:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise

    if extracted == 0:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise RuntimeError('В архиве не найдено файлов профиля Chrome.')

    display_name = (meta.get('display_name') or vid).strip()
    idx = load_vault_index(vaults_root)
    browser = normalize_browser_key(meta.get('browser'))
    idx[vid] = {'id': vid, 'name': display_name, 'created_ts': time.time(), 'browser': browser}
    save_vault_index(vaults_root, idx)

    return {
        'dir': f'vault:{vid}',
        'vault_id': vid,
        'user_data_dir': dest_dir,
        'profile_dir': 'Default',
        'name': display_name,
        'email': meta.get('email') or '(Сейф из бэкапа)',
        'is_vault': True,
        'browser': browser,
        'login_key': bool(read_login_key(dest_dir)),
        'restored_meta': dict(meta.get('profile_meta') or {}),
        'files_extracted': extracted,
    }
