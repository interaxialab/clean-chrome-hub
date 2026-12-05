import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(PROJECT_DIR, 'dist')
HUB_PATH = os.path.join(PROJECT_DIR, 'hub.py')
VERSION_PATH = os.path.join(PROJECT_DIR, 'VERSION')

CORE_FILES = (
    os.path.join('core', '__init__.py'),
    os.path.join('core', 'win_system.py'),
    os.path.join('core', 'win_net.py'),
    os.path.join('core', 'win_proc.py'),
    os.path.join('core', 'ai_guard.py'),
    os.path.join('core', 'vault_trash.py'),
    os.path.join('core', 'privacy_shield.py'),
    os.path.join('core', 'backup_manager.py'),
    os.path.join('core', 'ui_oled.py'),
)

ZIP_RELEASE_FILES = (
    'hub.py',
    *CORE_FILES,
    'icon.ico',
    'README.md',
    'VERSION',
    'Запустить_Хаб.bat',
    'Установить.bat',
    'Удалить.bat',
    os.path.join('installer', 'install.ps1'),
    os.path.join('installer', 'uninstall.ps1'),
)


def read_version():
    spec = importlib.util.spec_from_file_location('hub_ver', HUB_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ver = getattr(mod, 'APP_VERSION', '').strip()
    if not ver:
        raise RuntimeError('APP_VERSION не найден в hub.py')
    if os.path.exists(VERSION_PATH):
        with open(VERSION_PATH, 'r', encoding='utf-8') as vf:
            file_ver = vf.read().strip()
        if file_ver != ver:
            raise RuntimeError(f'Несовпадение версий: hub.py={ver}, VERSION={file_ver}')
    return ver


def verify_bat_crlf():
    for fn in os.listdir(PROJECT_DIR):
        if fn.lower().endswith('.bat'):
            fp = os.path.join(PROJECT_DIR, fn)
            with open(fp, 'rb') as bf:
                raw = bf.read()
            for i, b in enumerate(raw):
                if b == 10 and (i == 0 or raw[i - 1] != 13):
                    raise RuntimeError(f'Найден голый LF (без CR) в {fn}!')


def run_checks():
    print('[1/4] Проверка синтаксиса, CRLF и автотестов...')
    verify_bat_crlf()
    py_files = [HUB_PATH] + [os.path.join(PROJECT_DIR, cf) for cf in CORE_FILES]
    subprocess.run([sys.executable, '-m', 'py_compile'] + py_files, check=True)
    subprocess.run([sys.executable, os.path.join(PROJECT_DIR, 'tests', 'test_hub.py')], check=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest().upper()


def build_zip(version):
    os.makedirs(DIST_DIR, exist_ok=True)
    zip_name = f'CleanChrome_v{version}_Setup.zip'
    zip_path = os.path.join(DIST_DIR, zip_name)
    root_folder = f'CleanChrome_v{version}'
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in ZIP_RELEASE_FILES:
            src = os.path.join(PROJECT_DIR, rel)
            if not os.path.exists(src):
                raise FileNotFoundError(f'Не найден файл релиза: {src}')
            arcname = os.path.join(root_folder, rel).replace('\\', '/')
            zf.write(src, arcname)
    return zip_path


def build_iexpress_exe(version):
    iexpress = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'iexpress.exe')
    if not os.path.exists(iexpress):
        print('  [пропуск] iexpress.exe не найден, пропускаю сборку .exe')
        return None

    os.makedirs(DIST_DIR, exist_ok=True)
    exe_name = f'CleanChrome_v{version}_Setup.exe'
    exe_path = os.path.join(DIST_DIR, exe_name)
    if os.path.exists(exe_path):
        os.remove(exe_path)

    # Используем строго ASCII-путь для staging и output, чтобы iexpress.exe корректно собрал пакет при кириллице в имени пользователя
    base_tmp = tempfile.gettempdir()
    try:
        base_tmp.encode('ascii')
    except UnicodeEncodeError:
        import ctypes
        buf = ctypes.create_unicode_buffer(512)
        if ctypes.windll.kernel32.GetShortPathNameW(base_tmp, buf, 512) and buf.value:
            base_tmp = buf.value
        else:
            base_tmp = os.path.join(os.environ.get('PUBLIC', r'C:\Users\Public'), 'Temp')
            os.makedirs(base_tmp, exist_ok=True)
    stage = tempfile.mkdtemp(prefix='cc_build_', dir=base_tmp)
    try:
        src_dir = os.path.join(stage, 'src')
        os.makedirs(src_dir, exist_ok=True)
        tmp_exe = os.path.join(stage, exe_name)

        setup_cmd = (
            '@echo off\r\n'
            'chcp 65001 >nul\r\n'
            'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -SourceDir "%~dp0"\r\n'
            'if errorlevel 1 pause\r\n'
        )
        with open(os.path.join(src_dir, 'setup.cmd'), 'wb') as f:
            f.write(setup_cmd.encode('utf-8'))

        file_map = [
            ('hub.py', 'hub.py'),
            (os.path.join('core', '__init__.py'), 'core___init__.py'),
            (os.path.join('core', 'win_system.py'), 'core_win_system.py'),
            (os.path.join('core', 'win_net.py'), 'core_win_net.py'),
            (os.path.join('core', 'win_proc.py'), 'core_win_proc.py'),
            (os.path.join('core', 'ai_guard.py'), 'core_ai_guard.py'),
            (os.path.join('core', 'vault_trash.py'), 'core_vault_trash.py'),
            (os.path.join('core', 'privacy_shield.py'), 'core_privacy_shield.py'),
            (os.path.join('core', 'backup_manager.py'), 'core_backup_manager.py'),
            (os.path.join('core', 'ui_oled.py'), 'core_ui_oled.py'),
            ('icon.ico', 'icon.ico'),
            ('README.md', 'README.md'),
            ('VERSION', 'VERSION'),
            ('Запустить_Хаб.bat', 'run_hub.bat'),
            ('Удалить.bat', 'uninstall_hub.bat'),
            (os.path.join('installer', 'install.ps1'), 'install.ps1'),
            (os.path.join('installer', 'uninstall.ps1'), 'uninstall.ps1'),
        ]
        packed_names = ['setup.cmd']
        for src_rel, dst_name in file_map:
            shutil.copy2(os.path.join(PROJECT_DIR, src_rel), os.path.join(src_dir, dst_name))
            packed_names.append(dst_name)

        file_defs = '\r\n'.join(f'FILE{i}="{name}"' for i, name in enumerate(packed_names))
        file_refs = '\r\n'.join(f'%FILE{i}%=' for i in range(len(packed_names)))

        sed_content = (
            '[Version]\r\n'
            'Class=IEXPRESS\r\n'
            'SEDVersion=3\r\n'
            '[Options]\r\n'
            'PackagePurpose=InstallApp\r\n'
            'ShowInstallProgramWindow=0\r\n'
            'HideExtractAnimation=1\r\n'
            'UseLongFileName=1\r\n'
            'InsideCompressed=0\r\n'
            'CAB_FixedSize=0\r\n'
            'CAB_ResvCodeSigning=0\r\n'
            'RebootMode=N\r\n'
            'InstallPrompt=%InstallPrompt%\r\n'
            'DisplayLicense=%DisplayLicense%\r\n'
            'FinishMessage=%FinishMessage%\r\n'
            'TargetName=%TargetName%\r\n'
            'FriendlyName=%FriendlyName%\r\n'
            'AppLaunched=%AppLaunched%\r\n'
            'PostInstallCmd=%PostInstallCmd%\r\n'
            'AdminQuietInstCmd=%AdminQuietInstCmd%\r\n'
            'UserQuietInstCmd=%UserQuietInstCmd%\r\n'
            'SourceFiles=SourceFiles\r\n'
            '[Strings]\r\n'
            'InstallPrompt=\r\n'
            'DisplayLicense=\r\n'
            'FinishMessage=\r\n'
            f'TargetName={tmp_exe}\r\n'
            f'FriendlyName=Clean Chrome Hub v.{version} Setup\r\n'
            'AppLaunched=cmd.exe /c setup.cmd\r\n'
            'PostInstallCmd=<None>\r\n'
            'AdminQuietInstCmd=\r\n'
            'UserQuietInstCmd=\r\n'
            f'{file_defs}\r\n'
            '[SourceFiles]\r\n'
            f'SourceFiles0={src_dir}\\\r\n'
            '[SourceFiles0]\r\n'
            f'{file_refs}\r\n'
        )
        sed_path = os.path.join(stage, 'package.sed')
        with open(sed_path, 'wb') as f:
            f.write(sed_content.encode('ascii'))

        res = subprocess.run([iexpress, '/N', '/Q', sed_path], capture_output=True, text=True)
        if res.returncode != 0 or not os.path.exists(tmp_exe):
            raise RuntimeError(f'iexpress.exe вернул код {res.returncode}: {res.stdout} {res.stderr}')

        shutil.copy2(tmp_exe, exe_path)
        return exe_path
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def main():
    ver = read_version()
    print(f'=== Сборка релиза «Чистый хром» v.{ver} ===')
    run_checks()

    print('[2/4] Сборка ZIP-установщика...')
    zip_path = build_zip(ver)
    print(f'  OK: {zip_path} ({os.path.getsize(zip_path):,} байт)')

    print('[3/4] Сборка однофайлового EXE-установщика (iexpress)...')
    exe_path = build_iexpress_exe(ver)
    if exe_path:
        print(f'  OK: {exe_path} ({os.path.getsize(exe_path):,} байт)')

    print('[4/4] Контрольные суммы SHA-256:')
    for p in (zip_path, exe_path):
        if p and os.path.exists(p):
            print(f'  {os.path.basename(p)}: {sha256_file(p)}')

    print(f'\nРелиз v.{ver} готов в папке: {DIST_DIR}')


if __name__ == '__main__':
    main()
