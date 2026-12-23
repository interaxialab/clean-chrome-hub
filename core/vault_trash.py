import ctypes
import json
import os
import re
import shutil
import sys
import time
import uuid

from core.browsers import normalize_browser_key

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
TRASH_RETENTION_DAYS = 30
TRASH_QUOTA_BYTES = 10 * 1024 * 1024 * 1024  # 10 GiB


def is_symlink_or_junction(path):
    if not path:
        return False
    if os.path.islink(path):
        return True
    if sys.platform == 'win32':
        try:
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != 0xFFFFFFFF and (attrs & FILE_ATTRIBUTE_REPARSE_POINT):
                return True
        except Exception:
            pass
    return False


def dir_size_bytes(path):
    total = 0
    if not os.path.isdir(path):
        return 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not is_symlink_or_junction(os.path.join(root, d))]
        for fn in files:
            fp = os.path.join(root, fn)
            if is_symlink_or_junction(fp):
                continue
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def _vault_index_path(vaults_root):
    return os.path.join(vaults_root, 'vaults.json')


def load_vault_index(vaults_root):
    idx_path = _vault_index_path(vaults_root)
    if not os.path.exists(idx_path):
        return {}
    try:
        with open(idx_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_vault_index(vaults_root, index_dict):
    os.makedirs(vaults_root, exist_ok=True)
    idx_path = _vault_index_path(vaults_root)
    tmp = idx_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(index_dict, f, ensure_ascii=False, indent=2)
    os.replace(tmp, idx_path)


def create_vault_profile(vaults_root, display_name, patch_prefs_fn, harden_fn=None, region=None, chrome_exe=None, browser='chrome'):
    """Создаёт полностью изолированный Сейф-профиль с отдельным --user-data-dir."""
    os.makedirs(vaults_root, exist_ok=True)
    clean_name = (display_name or '').strip() or 'Сейф'
    vid = 'vault_' + uuid.uuid4().hex[:8]
    vdir = os.path.join(vaults_root, vid)
    def_dir = os.path.join(vdir, 'Default')
    os.makedirs(def_dir, exist_ok=True)

    prefs = {'profile': {'name': clean_name}}
    patch_prefs_fn(prefs, region=region)
    with open(os.path.join(def_dir, 'Preferences'), 'w', encoding='utf-8') as f:
        json.dump(prefs, f, ensure_ascii=False)

    if harden_fn:
        harden_fn(chrome_exe, user_data_dir=vdir, target_profile='Default', region=region)

    idx = load_vault_index(vaults_root)
    idx[vid] = {
        'id': vid,
        'name': clean_name,
        'created_ts': time.time(),
        'browser': browser or 'chrome',  # V15-8: Сейф открывается тем браузером, в котором создан
    }
    save_vault_index(vaults_root, idx)
    return {
        'dir': f'vault:{vid}',
        'vault_id': vid,
        'user_data_dir': vdir,
        'profile_dir': 'Default',
        'email': '(Сейф — без аккаунта)',
        'name': clean_name,
        'is_vault': True,
        'browser': browser or 'chrome',
    }


def list_vault_profiles(vaults_root):
    if not os.path.isdir(vaults_root):
        return []
    idx = load_vault_index(vaults_root)
    rows = []
    seen = set()
    for entry in sorted(os.listdir(vaults_root)):
        if not entry.startswith('vault_'):
            continue
        vdir = os.path.join(vaults_root, entry)
        if not os.path.isdir(vdir) or is_symlink_or_junction(vdir):
            continue
        seen.add(entry)
        meta = idx.get(entry) or {}
        name = (meta.get('name') or entry).strip()
        email = ''
        ls_p = os.path.join(vdir, 'Local State')
        if os.path.exists(ls_p):
            try:
                with open(ls_p, 'r', encoding='utf-8') as f:
                    ls = json.load(f)
                info = ls.get('profile', {}).get('info_cache', {}).get('Default', {})
                email = (info.get('user_name') or '').strip()
                if not meta.get('name'):
                    name = (info.get('gaia_name') or info.get('name') or name).strip()
            except Exception:
                pass
        pref_p = os.path.join(vdir, 'Default', 'Preferences')
        if not email and os.path.exists(pref_p):
            try:
                with open(pref_p, 'r', encoding='utf-8') as f:
                    pr = json.load(f)
                accts = pr.get('account_info') or []
                if accts:
                    email = ', '.join(a.get('email', '') for a in accts if a.get('email'))
            except Exception:
                pass
        rows.append({
            'dir': f'vault:{entry}',
            'vault_id': entry,
            'user_data_dir': vdir,
            'profile_dir': 'Default',
            'email': email or '(Сейф — без аккаунта)',
            'name': name,
            'is_vault': True,
            'browser': normalize_browser_key(meta.get('browser')),
        })
    return rows


def move_profile_to_trash(
    trash_root,
    source_path,
    kind,
    original_key,
    display_name,
    email='',
    vaults_root=None,
    quota_bytes=TRASH_QUOTA_BYTES,
    browser=None,
):
    """Безопасно переносит профиль или Сейф в обратимую Корзину (30 дней, отказ на симлинки/junction)."""
    if not source_path or not os.path.isdir(source_path):
        raise FileNotFoundError(f'Папка профиля не найдена: {source_path}')
    if is_symlink_or_junction(source_path):
        raise ValueError('Отклонено: папка является симлинком или NTFS junction.')

    # Проверяем, нет ли симлинков на первом уровне
    for sub in os.listdir(source_path):
        if is_symlink_or_junction(os.path.join(source_path, sub)):
            raise ValueError(f'Отклонено: внутри обнаружен симлинк/junction ({sub}).')

    os.makedirs(trash_root, exist_ok=True)
    purge_expired_trash(trash_root)

    src_size = dir_size_bytes(source_path)
    cur_trash_size = dir_size_bytes(trash_root)
    if cur_trash_size + src_size > quota_bytes:
        raise RuntimeError(
            f'Превышена квота Корзины ({quota_bytes // (1024**3)} ГиБ). '
            f'Очистите старые элементы в Корзине и повторите.'
        )

    item_id = f"{int(time.time())}_{uuid.uuid4().hex[:6]}"
    item_dir = os.path.join(trash_root, item_id)
    os.makedirs(item_dir, exist_ok=True)
    payload_dir = os.path.join(item_dir, 'data')

    shutil.move(source_path, payload_dir)

    now = time.time()
    meta = {
        'id': item_id,
        'kind': kind,  # 'vault' или 'chrome_profile'
        'original_key': original_key,
        'original_path': source_path,
        'name': display_name or original_key,
        'email': email or '',
        'size_bytes': src_size,
        'deleted_ts': now,
        'expires_ts': now + TRASH_RETENTION_DAYS * 86400,
        'browser': normalize_browser_key(browser),
    }
    with open(os.path.join(item_dir, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    if kind == 'vault' and vaults_root:
        idx = load_vault_index(vaults_root)
        idx.pop(original_key, None)
        save_vault_index(vaults_root, idx)

    return meta


def list_trash_items(trash_root):
    if not os.path.isdir(trash_root):
        return []
    items = []
    now = time.time()
    for name in sorted(os.listdir(trash_root), reverse=True):
        idir = os.path.join(trash_root, name)
        mp = os.path.join(idir, 'meta.json')
        if not os.path.isdir(idir) or not os.path.exists(mp):
            continue
        try:
            with open(mp, 'r', encoding='utf-8') as f:
                meta = json.load(f)
            if isinstance(meta, dict):
                rem_days = max(0, int((meta.get('expires_ts', now) - now) / 86400) + 1)
                meta['days_left'] = rem_days
                meta['trash_dir'] = idir
                items.append(meta)
        except Exception:
            pass
    return items


_TRASH_ID_RE = re.compile(r'^\d{1,12}_[0-9a-f]{6}$')


def _trash_item_dir(trash_root, item_id):
    """Путь элемента Корзины только по валидному id (никаких '..\\' и абсолютных путей)."""
    if not isinstance(item_id, str) or not _TRASH_ID_RE.match(item_id):
        raise ValueError(f'Некорректный идентификатор элемента Корзины: {item_id!r}')
    return os.path.join(trash_root, item_id)


def _free_restore_path(original_path, kind):
    """Свободный путь рядом с исходным, если тот уже занят новой папкой."""
    base = os.path.dirname(original_path)
    if kind == 'vault':
        while True:
            path = os.path.join(base, 'vault_' + uuid.uuid4().hex[:8])
            if not os.path.exists(path):
                return path
    names = set(os.listdir(base))
    try:
        with open(os.path.join(base, 'Local State'), 'r', encoding='utf-8') as f:
            names.update(json.load(f).get('profile', {}).get('info_cache', {}))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    nums = [int(m.group(1)) for m in (re.match(r'^Profile (\d+)$', n) for n in names) if m]
    return os.path.join(base, f'Profile {max(nums, default=0) + 1}')


def restore_trash_item(trash_root, item_id, vaults_root=None, as_new=False):
    """Возвращает профиль на место; as_new=True — под новым именем, если исходный путь занят.

    В ответе restored_key — итоговое имя папки (совпадает с original_key, если путь был свободен)."""
    idir = _trash_item_dir(trash_root, item_id)
    mp = os.path.join(idir, 'meta.json')
    data_dir = os.path.join(idir, 'data')
    if not os.path.exists(mp) or not os.path.isdir(data_dir):
        raise FileNotFoundError('Запись в Корзине повреждена или отсутствует.')
    if is_symlink_or_junction(idir) or is_symlink_or_junction(data_dir):
        raise ValueError('Отклонено: элемент Корзины является симлинком/junction.')

    with open(mp, 'r', encoding='utf-8') as f:
        meta = json.load(f)

    dst = meta['original_path']
    if os.path.exists(dst):
        if not as_new:
            raise FileExistsError(f'Целевой путь уже занят: {dst}')
        dst = _free_restore_path(dst, meta.get('kind'))
    meta['restored_key'] = os.path.basename(dst)

    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(data_dir, dst)

    if meta.get('kind') == 'vault' and vaults_root:
        idx = load_vault_index(vaults_root)
        vid = meta['restored_key']
        idx[vid] = {
            'id': vid, 'name': meta.get('name', vid), 'created_ts': time.time(),
            'browser': normalize_browser_key(meta.get('browser')),
        }
        save_vault_index(vaults_root, idx)

    shutil.rmtree(idir, ignore_errors=True)
    return meta


def delete_trash_item_permanently(trash_root, item_id):
    try:
        idir = _trash_item_dir(trash_root, item_id)
    except ValueError:
        return False
    if os.path.isdir(idir) and not is_symlink_or_junction(idir):
        shutil.rmtree(idir, ignore_errors=True)
        return True
    return False


def purge_expired_trash(trash_root, now_ts=None):
    if not os.path.isdir(trash_root):
        return 0
    now = now_ts if now_ts is not None else time.time()
    removed = 0
    for item in list_trash_items(trash_root):
        if item.get('expires_ts', now + 1) <= now:
            if delete_trash_item_permanently(trash_root, item['id']):
                removed += 1
    return removed
