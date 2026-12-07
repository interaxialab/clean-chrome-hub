"""Подпись релиза «Чистого хрома» ключом мейнтейнера (Ed25519). Только для мейнтейнера, в релиз не входит.

Порядок выпуска версии:
  1. Пуш тега vX.Y.Z -> GitHub Actions собирает релиз и публикует его ЧЕРНОВИКОМ
     (черновик не виден автообновлятору Хаба).
  2. python tools\\sign_release.py sign vX.Y.Z
     Скрипт скачивает файлы черновика, проверяет их SHA-256 и подпись происхождения
     сборки (собрано release.yml этого репозитория из того же коммита, что и ваш локальный тег),
     подписывает SHA256SUMS вашим закрытым ключом, прикладывает SHA256SUMS.sig и публикует релиз.

Один раз в начале:
  python tools\\sign_release.py keygen
  Создаёт закрытый ключ вне репозитория и печатает открытый ключ для
  UPDATE_SIGNING_PUBKEYS в core/constants.py. Сохраните копию закрытого ключа в надёжном
  месте (менеджер паролей, флешка): без него нельзя выпустить обновление, которое примут
  уже установленные Хабы.

Проверить опубликованный релиз так же, как это делает Хаб:
  python tools\\sign_release.py verify vX.Y.Z

Проверить уже скачанные файлы без сети и без gh (для пользователей):
  python tools\\sign_release.py verify-files <папка>
  В папке должны лежать SHA256SUMS, SHA256SUMS.sig и скачанные .exe / .zip релиза.

Нужны git и GitHub CLI (gh) с входом в аккаунт. Зависимостей Python нет."""

import argparse
import hashlib
import os
import secrets
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import ed25519  # noqa: E402
from core.constants import GITHUB_REPO, UPDATE_SIGNING_PUBKEYS  # noqa: E402
from core.updater import (  # noqa: E402
    UPDATE_SIG_ASSET,
    UPDATE_SUMS_ASSET,
    parse_sha256sums,
    verify_release_manifest,
    verify_sums_signature,
)

DEFAULT_KEY_PATH = os.environ.get('CLEANCHROME_SIGNING_KEY') or os.path.join(
    os.path.expanduser('~'), '.cleanchrome-signing', 'release_ed25519.key'
)
RELEASE_WORKFLOW = f'{GITHUB_REPO}/.github/workflows/release.yml'


class SignError(Exception):
    pass


def run(cmd, check=True):
    res = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and res.returncode != 0:
        raise SignError(f'Команда завершилась с ошибкой: {" ".join(cmd)}\n{(res.stderr or res.stdout).strip()}')
    return res


def load_seed(path):
    try:
        with open(path, 'r', encoding='ascii') as f:
            seed = bytes.fromhex(f.read().strip())
    except FileNotFoundError:
        raise SignError(f'Закрытый ключ не найден: {path}\nСоздайте его: python tools\\sign_release.py keygen') from None
    except (ValueError, UnicodeDecodeError):
        raise SignError(f'Файл ключа повреждён: {path}') from None
    if len(seed) != ed25519.SEED_BYTES:
        raise SignError(f'Файл ключа повреждён: {path}')
    return seed


def _is_inside(path, folder):
    """path лежит внутри folder (пути на разных дисках — не внутри, без ValueError)."""
    path = os.path.normcase(os.path.realpath(path))
    folder = os.path.normcase(os.path.realpath(folder))
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:
        return False


def cmd_keygen(args):
    path = os.path.abspath(args.key)
    if _is_inside(path, ROOT):
        raise SignError('Закрытый ключ нельзя хранить внутри папки репозитория.')
    if os.path.exists(path):
        raise SignError(f'Ключ уже существует, перезапись запрещена: {path}')
    seed = secrets.token_bytes(ed25519.SEED_BYTES)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'x', encoding='ascii') as f:
        f.write(seed.hex() + '\n')
    pub = ed25519.public_key_from_seed(seed).hex()
    print(f'Закрытый ключ сохранён: {path}')
    print('Сохраните его копию в надёжном месте и никому не передавайте.')
    print(f'Открытый ключ для UPDATE_SIGNING_PUBKEYS в core/constants.py:\n{pub}')


def _tag_commit_local(tag):
    return run(['git', '-C', ROOT, 'rev-parse', '--verify', f'{tag}^{{commit}}']).stdout.strip()


def _tag_commit_remote(tag):
    out = run(['git', '-C', ROOT, 'ls-remote', 'origin', f'refs/tags/{tag}', f'refs/tags/{tag}^{{}}']).stdout
    refs = {}
    for line in out.splitlines():
        if '\t' in line:
            sha, ref = line.split('\t', 1)
            refs[ref.strip()] = sha.strip()
    return refs.get(f'refs/tags/{tag}^{{}}') or refs.get(f'refs/tags/{tag}') or ''


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest().upper()


def _download(tag, dest, patterns):
    cmd = ['gh', 'release', 'download', tag, '-R', GITHUB_REPO, '-D', dest, '--clobber']
    for p in patterns:
        cmd += ['-p', p]
    run(cmd)


def cmd_sign(args):
    tag = args.tag
    ver = tag.lstrip('vV')
    seed = load_seed(args.key)
    pub = ed25519.public_key_from_seed(seed).hex()
    if pub not in [k.lower() for k in UPDATE_SIGNING_PUBKEYS]:
        raise SignError('Ваш закрытый ключ не соответствует ни одному ключу в UPDATE_SIGNING_PUBKEYS (core/constants.py).')

    local = _tag_commit_local(tag)
    remote = _tag_commit_remote(tag)
    if not remote:
        raise SignError(f'Тег {tag} не найден на GitHub.')
    if local != remote:
        raise SignError(f'Тег {tag} на GitHub ({remote[:12]}) не совпадает с локальным ({local[:12]}). Подпись отменена.')
    print(f'Тег {tag} -> коммит {local[:12]} (совпадает с локальным)')

    with tempfile.TemporaryDirectory(prefix='cc_sign_') as tmp:
        _download(tag, tmp, [UPDATE_SUMS_ASSET, '*.zip', '*.exe'])
        sums_path = os.path.join(tmp, UPDATE_SUMS_ASSET)
        with open(sums_path, 'rb') as f:
            sums_bytes = f.read()
        sums = parse_sha256sums(sums_bytes.decode('utf-8'))
        expected = {f'CleanChrome_v{ver}_Setup.zip', f'CleanChrome_v{ver}_Setup.exe'}
        if set(sums) != expected:
            raise SignError(f'SHA256SUMS содержит {sorted(sums)}, ожидалось {sorted(expected)}.')
        for name, sha in sums.items():
            path = os.path.join(tmp, name)
            if not os.path.exists(path):
                raise SignError(f'В релизе нет файла {name}.')
            if _sha256(path) != sha:
                raise SignError(f'SHA-256 файла {name} не совпадает с SHA256SUMS.')
            run([
                'gh', 'attestation', 'verify', path, '-R', GITHUB_REPO,
                '--source-digest', local,
                '--source-ref', f'refs/tags/{tag}',
                '--signer-workflow', RELEASE_WORKFLOW,
                '--deny-self-hosted-runners',
            ])
            print(f'{name}: SHA-256 и происхождение сборки подтверждены')

        sig = ed25519.sign(seed, sums_bytes)
        verify_release_manifest(sums_bytes, sig.hex().encode('ascii'), f'CleanChrome_v{ver}_Setup.zip',
                                current_version='0.0.0')
        sig_path = os.path.join(tmp, UPDATE_SIG_ASSET)
        with open(sig_path, 'w', encoding='ascii', newline='\n') as f:
            f.write(sig.hex() + '\n')
        run(['gh', 'release', 'upload', tag, sig_path, '--clobber', '-R', GITHUB_REPO])
        print(f'{UPDATE_SIG_ASSET} загружен в релиз {tag}')

    if args.no_publish:
        print('Релиз оставлен черновиком (--no-publish).')
        return
    run(['gh', 'release', 'edit', tag, '-R', GITHUB_REPO, '--draft=false', '--latest'])
    print(f'Релиз {tag} опубликован: https://github.com/{GITHUB_REPO}/releases/tag/{tag}')


def cmd_verify(args):
    tag = args.tag
    ver = tag.lstrip('vV')
    with tempfile.TemporaryDirectory(prefix='cc_verify_') as tmp:
        _download(tag, tmp, [UPDATE_SUMS_ASSET, UPDATE_SIG_ASSET])
        with open(os.path.join(tmp, UPDATE_SUMS_ASSET), 'rb') as f:
            sums_bytes = f.read()
        with open(os.path.join(tmp, UPDATE_SIG_ASSET), 'rb') as f:
            sig_bytes = f.read()
    sha = verify_release_manifest(sums_bytes, sig_bytes, f'CleanChrome_v{ver}_Setup.zip', current_version='0.0.0')
    print(f'Подпись {tag} верна. SHA-256 архива: {sha}')


def cmd_verify_files(args):
    folder = os.path.abspath(args.folder)
    try:
        with open(os.path.join(folder, UPDATE_SUMS_ASSET), 'rb') as f:
            sums_bytes = f.read()
        with open(os.path.join(folder, UPDATE_SIG_ASSET), 'rb') as f:
            sig_bytes = f.read()
    except FileNotFoundError as e:
        raise SignError(f'В папке нет файла {os.path.basename(e.filename)}: {folder}') from None
    sums = verify_sums_signature(sums_bytes, sig_bytes)
    print('Подпись SHA256SUMS верна (ключ разработчика «Чистого хрома»).')
    checked = 0
    for name, sha in sorted(sums.items()):
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            print(f'{name}: не скачан — пропущен')
            continue
        if _sha256(path) != sha:
            raise SignError(f'{name}: SHA-256 НЕ совпадает с подписанным списком — файл подменён или повреждён!')
        print(f'{name}: подлинный (SHA-256 совпадает с подписанным списком)')
        checked += 1
    if not checked:
        raise SignError('В папке нет ни одного файла релиза из SHA256SUMS.')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Подпись релиза «Чистого хрома» (Ed25519).')
    ap.add_argument('--key', default=DEFAULT_KEY_PATH, help=f'путь к закрытому ключу (по умолчанию {DEFAULT_KEY_PATH})')
    sub = ap.add_subparsers(dest='command', required=True)
    sub.add_parser('keygen', help='создать закрытый ключ (один раз)')
    p_sign = sub.add_parser('sign', help='проверить, подписать и опубликовать черновик релиза')
    p_sign.add_argument('tag')
    p_sign.add_argument('--no-publish', action='store_true', help='только подписать, оставить черновиком')
    p_verify = sub.add_parser('verify', help='проверить подпись опубликованного релиза')
    p_verify.add_argument('tag')
    p_files = sub.add_parser('verify-files', help='проверить скачанные файлы релиза в папке (без сети)')
    p_files.add_argument('folder')
    args = ap.parse_args(argv)
    try:
        commands = {'keygen': cmd_keygen, 'sign': cmd_sign, 'verify': cmd_verify, 'verify-files': cmd_verify_files}
        commands[args.command](args)
    except (SignError, RuntimeError) as e:
        print(f'Ошибка: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
