"""Защищённый автообновлятор из GitHub Releases: подпись Ed25519 списка SHA256SUMS, SHA-256 архива,
защита от отката версии, Zip-Slip / Zip-Bomb, allowlist расширений, компиляция всех .py
(включая core/*.py) и автооткат через backup_prev.

Цепочка доверия: мейнтейнер подписывает SHA256SUMS релиза закрытым ключом на своём ПК
(tools/sign_release.py); Хаб проверяет подпись открытым ключом из UPDATE_SIGNING_PUBKEYS,
берёт из подписанного списка SHA-256 архива и сверяет его со скачанным файлом. Поэтому
подменённый релиз не установится даже при взломе GitHub-аккаунта или CDN."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from core import ed25519
from core.constants import (
    APP_DIR,
    APP_VERSION,
    BACKUP_DIR,
    GITHUB_LATEST_RELEASE_API,
    GITHUB_REPO,
    UPDATE_SIGNING_PUBKEYS,
)
from core.ip_checker import _curl_request


# #24: пока Хаб работает в трее, релизы проверяются раз в 8 часов (тик таймера — 30 минут,
# поэтому после сна ПК проверка не теряется). Отключается в «Опции ▾».
UPDATE_CHECK_INTERVAL_S = 8 * 3600
UPDATE_TICK_MS = 30 * 60 * 1000


def update_check_due(enabled, last_check_ts, now_ts, interval_s=UPDATE_CHECK_INTERVAL_S):
    """Пора ли тихо проверить обновления: автопроверка включена и с прошлой проверки прошло >= interval_s."""
    if not enabled:
        return False
    if not last_check_ts or last_check_ts <= 0:
        return True
    return (now_ts - last_check_ts) >= interval_s


def parse_semver(ver_str):
    s = (ver_str or '').strip().lstrip('vV.')
    nums = [int(x) for x in re.findall(r'\d+', s)[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


UPDATE_SUMS_ASSET = 'SHA256SUMS'
UPDATE_SIG_ASSET = 'SHA256SUMS.sig'
UPDATE_MANIFEST_MAX_BYTES = 64 * 1024
_RELEASE_ZIP_RE = re.compile(r'^CleanChrome_v(\d+\.\d+\.\d+)_Setup\.zip$')
_SUMS_LINE_RE = re.compile(r'^([0-9A-Fa-f]{64}) [ *](\S.*)$')


def _asset_url(assets, name):
    for a in assets or []:
        if (a.get('name') or '') == name:
            return a.get('browser_download_url') or ''
    return ''


def check_github_update(current_version=APP_VERSION, api_url=GITHUB_LATEST_RELEASE_API):
    resp = _curl_request(
        api_url,
        headers={
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
        },
        timeout=8,
    )
    if resp['status'] != 200 or not resp['body'].strip().startswith('{'):
        err = resp.get('error') or f"HTTP {resp.get('status', 0)}"
        return {'ok': False, 'error': err, 'current_version': current_version}
    try:
        data = json.loads(resp['body'])
    except Exception as e:
        return {'ok': False, 'error': str(e), 'current_version': current_version}

    tag = (data.get('tag_name') or '').strip()
    latest_ver = tag.lstrip('vV')
    if not latest_ver:
        return {'ok': False, 'error': 'Не удалось определить версию релиза.', 'current_version': current_version}

    assets = data.get('assets') or []
    zip_asset = None
    for a in assets:
        name = (a.get('name') or '').lower()
        if name.endswith('.zip') and 'setup' in name:
            zip_asset = a
            break
    if not zip_asset:
        for a in assets:
            if (a.get('name') or '').lower().endswith('.zip'):
                zip_asset = a
                break

    zip_url = (zip_asset or {}).get('browser_download_url') or ''
    sums_url = _asset_url(assets, UPDATE_SUMS_ASSET)
    sig_url = _asset_url(assets, UPDATE_SIG_ASSET)
    zip_name = (zip_asset or {}).get('name') or ''
    digest = ((zip_asset or {}).get('digest') or '').strip()
    expected_sha256 = digest.split(':', 1)[1].strip().upper() if digest.lower().startswith('sha256:') else ''
    update_avail = parse_semver(latest_ver) > parse_semver(current_version)

    return {
        'ok': True,
        'update_available': update_avail,
        'current_version': current_version,
        'latest_version': latest_ver,
        'tag': tag,
        'zip_url': zip_url,
        'zip_name': zip_name,
        'expected_sha256': expected_sha256,
        'sums_url': sums_url,
        'sig_url': sig_url,
        'release_url': data.get('html_url') or f'https://github.com/{GITHUB_REPO}/releases/latest',
        'notes': (data.get('body') or '').strip(),
    }


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest().upper()


UPDATE_ALLOWED_EXTS = frozenset({'.py', '.ico', '.md', '.bat', '.ps1', '.json', ''})
UPDATE_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


def apply_update_from_zip(zip_path, target_dir=APP_DIR, expected_sha256='', backup_dir=BACKUP_DIR):
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f'Архив обновления не найден: {zip_path}')
    if expected_sha256:
        actual = _sha256_file(zip_path)
        if actual != expected_sha256.upper():
            raise RuntimeError(f'Ошибка SHA-256: ожидалось {expected_sha256}, получено {actual}')

    stage = tempfile.mkdtemp(prefix='cc_upd_')
    try:
        stage_real = os.path.realpath(stage)
        total_size = 0
        with zipfile.ZipFile(zip_path, 'r') as zf:
            for info in zf.infolist():
                norm_name = info.filename.replace('\\', '/')
                if norm_name.startswith('/') or '..' in norm_name.split('/'):
                    raise RuntimeError(f'Заблокирован Zip-Slip путь в архиве: {info.filename}')
                dest_real = os.path.realpath(os.path.join(stage_real, info.filename))
                if not (dest_real == stage_real or dest_real.startswith(stage_real + os.sep)):
                    raise RuntimeError(f'Заблокирован выход за пределы каталога: {info.filename}')
                total_size += max(0, info.file_size)
                if total_size > UPDATE_MAX_UNCOMPRESSED_BYTES:
                    raise RuntimeError('Превышен допустимый размер архива обновления (Zip-Bomb защита).')
                if not info.is_dir():
                    base = os.path.basename(norm_name)
                    _, ext = os.path.splitext(base.lower())
                    if ext not in UPDATE_ALLOWED_EXTS and base != 'VERSION':
                        raise RuntimeError(f'Запрещённый тип файла в архиве обновления: {base}')
            zf.extractall(stage_real)

        src_root = None
        for root_dir, _dirs, files in os.walk(stage_real):
            if 'hub.py' in files:
                src_root = root_dir
                break
        if not src_root:
            raise RuntimeError('В архиве обновления не найден hub.py')

        # Проверяем синтаксис ВСЕХ .py файлов до копирования
        py_files = []
        for rdir, _ds, fs in os.walk(src_root):
            for fn in fs:
                if fn.endswith('.py'):
                    fp = os.path.join(rdir, fn)
                    py_files.append(fp)
                    with open(fp, 'r', encoding='utf-8') as f:
                        compile(f.read(), fp, 'exec')

        rel_to_copy = []
        for base_rel in (
            'hub.py', 'icon.ico', 'README.md', 'VERSION',
            'Запустить_Хаб.bat', 'Установить.bat', 'Удалить.bat',
            os.path.join('installer', 'install.ps1'),
            os.path.join('installer', 'uninstall.ps1'),
        ):
            if os.path.exists(os.path.join(src_root, base_rel)):
                rel_to_copy.append(base_rel)
        core_src = os.path.join(src_root, 'core')
        if os.path.isdir(core_src):
            for fn in sorted(os.listdir(core_src)):
                if fn.endswith('.py'):
                    rel_to_copy.append(os.path.join('core', fn))

        os.makedirs(target_dir, exist_ok=True)
        # Бэкап перед обновлением с откатом при ошибке
        backed_up = []
        if backup_dir:
            shutil.rmtree(backup_dir, ignore_errors=True)
            os.makedirs(backup_dir, exist_ok=True)
            for rel in rel_to_copy:
                cur_fp = os.path.join(target_dir, rel)
                if os.path.exists(cur_fp):
                    bk_fp = os.path.join(backup_dir, rel)
                    os.makedirs(os.path.dirname(bk_fp), exist_ok=True)
                    shutil.copy2(cur_fp, bk_fp)
                    backed_up.append(rel)

        created = []
        try:
            for rel in rel_to_copy:
                sp = os.path.join(src_root, rel)
                dp = os.path.join(target_dir, rel)
                existed = os.path.exists(dp)
                os.makedirs(os.path.dirname(dp), exist_ok=True)
                shutil.copy2(sp, dp)
                if not existed:
                    created.append(rel)
        except Exception:
            if backup_dir:
                for rel in backed_up:
                    bk_fp = os.path.join(backup_dir, rel)
                    if os.path.exists(bk_fp):
                        shutil.copy2(bk_fp, os.path.join(target_dir, rel))
            # Новые модули из недокаченного обновления удаляем, чтобы откат был полным
            for rel in created:
                try:
                    os.remove(os.path.join(target_dir, rel))
                except OSError:
                    pass
            raise
        return True
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def parse_sha256sums(text):
    """Разбирает файл в формате sha256sum: {имя файла: SHA-256 в верхнем регистре}."""
    sums = {}
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _SUMS_LINE_RE.match(line)
        if not m:
            raise RuntimeError(f'Некорректная строка в SHA256SUMS: {line[:80]}')
        name = m.group(2).strip()
        if name in sums:
            raise RuntimeError(f'Файл указан в SHA256SUMS дважды: {name}')
        sums[name] = m.group(1).upper()
    return sums


def decode_signature(sig_bytes):
    """SHA256SUMS.sig — подпись Ed25519 в hex (128 символов)."""
    try:
        text = bytes(sig_bytes or b'').decode('ascii').strip()
        sig = bytes.fromhex(text)
    except (UnicodeDecodeError, ValueError):
        sig = b''
    if len(sig) != ed25519.SIGNATURE_BYTES:
        raise RuntimeError('Файл подписи обновления повреждён.')
    return sig


def trusted_update_keys(pubkeys=None):
    keys = []
    for k in (UPDATE_SIGNING_PUBKEYS if pubkeys is None else pubkeys):
        try:
            kb = bytes.fromhex((k or '').strip())
        except ValueError:
            continue
        if len(kb) == ed25519.PUBLIC_KEY_BYTES:
            keys.append(kb)
    return keys


def verify_sums_signature(sums_bytes, sig_bytes, pubkeys=None):
    """Проверяет подпись SHA256SUMS ключами из сборки и возвращает {имя файла: SHA-256}.

    Fail-closed: без ключа, без подписи или с неверной подписью — RuntimeError."""
    keys = trusted_update_keys(pubkeys)
    if not keys:
        raise RuntimeError(
            'В этой сборке не задан ключ проверки подписи обновлений — автообновление отключено. '
            'Скачайте релиз вручную со страницы GitHub.'
        )
    sums_bytes = bytes(sums_bytes or b'')
    if not sums_bytes or len(sums_bytes) > UPDATE_MANIFEST_MAX_BYTES:
        raise RuntimeError('Файл SHA256SUMS релиза пуст или слишком большой.')
    sig = decode_signature(sig_bytes)
    if not any(ed25519.verify(k, sums_bytes, sig) for k in keys):
        raise RuntimeError(
            'Подпись обновления не прошла проверку — файлы релиза могли быть подменены. '
            'Обновление отменено.'
        )
    try:
        return parse_sha256sums(sums_bytes.decode('utf-8'))
    except UnicodeDecodeError:
        raise RuntimeError('Файл SHA256SUMS релиза повреждён.') from None


def verify_release_manifest(sums_bytes, sig_bytes, zip_name, current_version=APP_VERSION, pubkeys=None):
    """Проверяет подпись SHA256SUMS и возвращает SHA-256 архива zip_name из подписанного списка.

    Fail-closed: без ключа, без подписи, с неверной подписью, без архива в списке или с версией
    не новее текущей (защита от отката на старый подписанный релиз) — исключение RuntimeError."""
    sums = verify_sums_signature(sums_bytes, sig_bytes, pubkeys)
    m = _RELEASE_ZIP_RE.match(zip_name or '')
    if not m or zip_name not in sums:
        raise RuntimeError(f'Архив {zip_name or "(без имени)"} не указан в подписанном списке SHA256SUMS.')
    if parse_semver(m.group(1)) <= parse_semver(current_version):
        raise RuntimeError(
            f'Подписанный архив v{m.group(1)} не новее установленной версии v{current_version} — '
            'обновление отменено (защита от отката).'
        )
    return sums[zip_name]


UPDATE_ALLOWED_URL_PREFIXES = (
    'https://github.com/',
    'https://objects.githubusercontent.com/',
    'https://release-assets.githubusercontent.com/',
)
_SHA256_HEX_RE = re.compile(r'^[0-9A-Fa-f]{64}$')


def _check_github_url(url, what):
    if not url.startswith(UPDATE_ALLOWED_URL_PREFIXES):
        raise RuntimeError(f'Отклонён адрес загрузки {what} (разрешён только HTTPS GitHub): {url}')
    return url


def validate_update_info(update_info):
    """Проверяет данные релиза перед скачиванием: HTTPS-адреса GitHub, подписанный SHA256SUMS.

    Возвращает (zip_url, sums_url, sig_url, api_sha256). Без файлов подписи обновление не
    применяется (fail-closed): обновлённый hub.py исполняется с правами пользователя, поэтому
    подмена архива = выполнение чужого кода. api_sha256 (digest от GitHub) — дополнительная
    сверка; главный источник SHA-256 — подписанный список."""
    info = update_info or {}
    zip_url = (info.get('zip_url') or '').strip()
    if not zip_url:
        raise RuntimeError('В релизе не найден ZIP-архив для обновления.')
    _check_github_url(zip_url, 'обновления')
    sums_url = (info.get('sums_url') or '').strip()
    sig_url = (info.get('sig_url') or '').strip()
    if not sums_url or not sig_url:
        raise RuntimeError(
            'Релиз не подписан (нет SHA256SUMS или SHA256SUMS.sig) — автообновление отменено из '
            'соображений безопасности. Скачайте релиз вручную со страницы GitHub.'
        )
    _check_github_url(sums_url, 'SHA256SUMS')
    _check_github_url(sig_url, 'подписи')
    api_sha = (info.get('expected_sha256') or '').strip()
    if api_sha and not _SHA256_HEX_RE.match(api_sha):
        raise RuntimeError('GitHub вернул некорректную контрольную сумму архива.')
    return zip_url, sums_url, sig_url, api_sha.upper()


def safe_asset_filename(name):
    """Имя файла ассета без каталогов и спецсимволов (защита от '..\\' в имени от API)."""
    base = os.path.basename((name or '').replace('\\', '/'))
    base = re.sub(r'[^A-Za-z0-9._-]', '_', base).strip('.')
    if not base.lower().endswith('.zip'):
        base = (base or 'update') + '.zip'
    return base[:120]


def _curl_download(url, path, max_bytes, max_time=120):
    res = subprocess.run(
        ['curl.exe', '-f', '-L', '-s', '--proto', '=https', '--proto-redir', '=https',
         '--max-time', str(max_time), '--max-filesize', str(max_bytes), '-o', path, url],
        stderr=subprocess.PIPE,
        creationflags=0x08000000,
    )
    return res.returncode == 0 and os.path.exists(path)


def _read_small(path, max_bytes):
    with open(path, 'rb') as f:
        return f.read(max_bytes + 1)


def download_and_apply_update(update_info, target_dir=APP_DIR, current_version=APP_VERSION):
    zip_url, sums_url, sig_url, api_sha = validate_update_info(update_info)
    zip_name = (update_info.get('zip_name') or '').strip()
    tmp_dir = tempfile.mkdtemp(prefix='cc_dl_')
    try:
        sums_path = os.path.join(tmp_dir, UPDATE_SUMS_ASSET)
        sig_path = os.path.join(tmp_dir, UPDATE_SIG_ASSET)
        for url, path in ((sums_url, sums_path), (sig_url, sig_path)):
            if not _curl_download(url, path, UPDATE_MANIFEST_MAX_BYTES, max_time=30):
                raise RuntimeError('Не удалось скачать подпись релиза с GitHub.')
        expected_sha = verify_release_manifest(
            _read_small(sums_path, UPDATE_MANIFEST_MAX_BYTES),
            _read_small(sig_path, UPDATE_MANIFEST_MAX_BYTES),
            zip_name,
            current_version=current_version,
        )
        if api_sha and api_sha != expected_sha:
            raise RuntimeError('SHA-256 архива в подписанном списке и на GitHub не совпадают — обновление отменено.')

        zip_path = os.path.join(tmp_dir, safe_asset_filename(zip_name))
        if not _curl_download(zip_url, zip_path, UPDATE_MAX_UNCOMPRESSED_BYTES) or os.path.getsize(zip_path) < 1024:
            raise RuntimeError('Не удалось скачать архив обновления с GitHub.')
        apply_update_from_zip(
            zip_path,
            target_dir=target_dir,
            expected_sha256=expected_sha,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

