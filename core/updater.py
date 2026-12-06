"""Защищённый автообновлятор из GitHub Releases: SHA-256, защита от Zip-Slip / Zip-Bomb,
allowlist расширений, компиляция всех .py (включая core/*.py) и автооткат через backup_prev."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from core.constants import (
    APP_DIR,
    APP_VERSION,
    BACKUP_DIR,
    GITHUB_LATEST_RELEASE_API,
    GITHUB_REPO,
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


UPDATE_ALLOWED_URL_PREFIXES = (
    'https://github.com/',
    'https://objects.githubusercontent.com/',
    'https://release-assets.githubusercontent.com/',
)
_SHA256_HEX_RE = re.compile(r'^[0-9A-Fa-f]{64}$')


def validate_update_info(update_info):
    """Проверяет данные релиза перед скачиванием: только HTTPS-адрес GitHub и обязательный SHA-256.

    Без контрольной суммы обновление не применяется (fail-closed): обновлённый hub.py
    исполняется с правами пользователя, поэтому подмена архива = выполнение чужого кода."""
    info = update_info or {}
    zip_url = (info.get('zip_url') or '').strip()
    if not zip_url:
        raise RuntimeError('В релизе не найден ZIP-архив для обновления.')
    if not zip_url.startswith(UPDATE_ALLOWED_URL_PREFIXES):
        raise RuntimeError(f'Отклонён адрес загрузки обновления (разрешён только HTTPS GitHub): {zip_url}')
    sha = (info.get('expected_sha256') or '').strip()
    if not _SHA256_HEX_RE.match(sha):
        raise RuntimeError(
            'В релизе нет контрольной суммы SHA-256 архива — автообновление отменено из соображений '
            'безопасности. Скачайте релиз вручную со страницы GitHub.'
        )
    return zip_url, sha.upper()


def safe_asset_filename(name):
    """Имя файла ассета без каталогов и спецсимволов (защита от '..\\' в имени от API)."""
    base = os.path.basename((name or '').replace('\\', '/'))
    base = re.sub(r'[^A-Za-z0-9._-]', '_', base).strip('.')
    if not base.lower().endswith('.zip'):
        base = (base or 'update') + '.zip'
    return base[:120]


def download_and_apply_update(update_info, target_dir=APP_DIR):
    zip_url, expected_sha = validate_update_info(update_info)
    tmp_dir = tempfile.mkdtemp(prefix='cc_dl_')
    try:
        zip_path = os.path.join(tmp_dir, safe_asset_filename(update_info.get('zip_name')))
        res = subprocess.run(
            ['curl.exe', '-f', '-L', '-s', '--proto', '=https', '--proto-redir', '=https',
             '--max-time', '120', '--max-filesize', str(UPDATE_MAX_UNCOMPRESSED_BYTES), '-o', zip_path, zip_url],
            stderr=subprocess.PIPE,
            creationflags=0x08000000,
        )
        if res.returncode != 0 or not os.path.exists(zip_path) or os.path.getsize(zip_path) < 1024:
            raise RuntimeError('Не удалось скачать архив обновления с GitHub.')
        apply_update_from_zip(
            zip_path,
            target_dir=target_dir,
            expected_sha256=expected_sha,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

