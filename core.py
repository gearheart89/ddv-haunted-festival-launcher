"""Standalone launcher policy and Windows discovery. No save-file access."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import date, datetime, timedelta
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess
import sys

VERSION = '1.0.0'
APP_ID = '1401590'
CUTOFF = date(2026, 12, 10)
EXPECTED_BUILD = 'releases_1.26ex-v1.26.2-6-g77de7caf1acf-incremental-22'
EXPECTED_ASSEMBLY = 'a574a3c41b2911f6031070d05f933f562e4b3efdb881ac3c774384a0effee653'
FESTIVAL = {'festival': 'HauntedFloatingFestival2026', 'scene': 1540000195,
            'originalEnd': '1793491140', 'legacyEnd': '4070908800',
            'start': '1791331200', 'teasing': '1790726400'}


class Refused(RuntimeError):
    pass


def resource(name):
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / name


def check_date(today=None):
    if (today or date.today()) > CUTOFF:
        raise Refused('This Festival patch expired after December 10, 2026. Later use is untested and is not supported. No changes were made.')


def festival_end_seconds(tz=None):
    """Exclusive end: local midnight immediately after the last allowed day.

    With no tz argument, timestamp() uses the computer's local time zone for
    that date, matching the launcher's local-calendar expiry policy.
    """
    next_day = CUTOFF + timedelta(days=1)
    return str(int(datetime(next_day.year, next_day.month, next_day.day, tzinfo=tz).timestamp()))


def load_manifest():
    manifest = json.loads(resource('manifest.json').read_text(encoding='utf-8'))
    if manifest.get('build') != EXPECTED_BUILD or manifest['hashes'].get('GameAssembly.dll') != EXPECTED_ASSEMBLY:
        raise Refused('The launcher compatibility manifest is invalid. No changes were made.')
    return manifest


def contained(root, relative, *, resolve_links=True):
    relative = Path(relative)
    if relative.anchor or any(part == '..' or ':' in part for part in relative.parts):
        raise Refused('Invalid compatibility manifest path. No changes were made.')
    # Inventory entries are read-only size checks from the bundled manifest;
    # avoid resolving the same 20,000 directory prefixes individually.
    if not resolve_links:
        return root / relative
    root = root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise Refused('Invalid compatibility manifest path. No changes were made.')
    return path


def validate_installation(root, manifest=None, progress=lambda _: None, cancelled=lambda: False):
    check_date()
    root = Path(root).resolve()
    manifest = manifest or load_manifest()
    try:
        build = (root / 'FullVersion.txt').read_text(encoding='utf-8-sig').strip()
    except OSError as exc:
        raise Refused('The selected folder is not a readable DDV installation. No changes were made.') from exc
    if build != EXPECTED_BUILD:
        raise Refused('This Festival patch was built for a different version of Disney Dreamlight Valley. '
                      'Other versions are untested and must not be used. No changes were made.\n\n'
                      f'Required: {EXPECTED_BUILD}\nFound: {build}')
    for relative, expected in manifest['hashes'].items():
        if cancelled():
            return None
        progress(f'Checking {Path(relative).name}')
        try:
            with contained(root, relative).open('rb') as stream:
                actual = file_digest(stream, 'sha256').hexdigest()
        except OSError as exc:
            raise Refused(f'A required game file is missing or unreadable: {relative}\nNo changes were made.') from exc
        if actual != expected:
            raise Refused(f'A required game file differs from the tested build: {relative}\n'
                          'Modified, damaged, or different builds are not supported. No changes were made.')
    progress('Checking installed asset files')
    for relative, size in manifest['assetInventory'].items():
        if cancelled():
            return None
        try:
            if contained(root, relative, resolve_links=False).stat().st_size != size:
                raise OSError('size differs')
        except OSError as exc:
            raise Refused(f'A required installed asset is missing or incomplete: {relative}\nNo changes were made.') from exc
    check_date()
    return root


def process_path(pid):
    if sys.platform != 'win32':
        raise Refused('This launcher supports Windows only.')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        raise Refused('DDV is running, but Windows did not allow its installation path to be checked. '
                      'Run the game and launcher with the same permissions. No changes were made.')
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(buffer))
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            raise Refused('Cannot verify the running DDV executable. No changes were made.')
        return Path(buffer.value)
    finally:
        kernel.CloseHandle(handle)


def game_process(device):
    processes = [p for p in device.enumerate_processes() if p.name.lower() == 'ddv.exe']
    if len(processes) > 1:
        raise Refused('More than one DDV process is running. Close the extra instance before using this launcher. No changes were made.')
    return processes[0] if processes else None


def steam_executable():
    import winreg
    for hive, key, value in [(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamExe'),
                             (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')]:
        try:
            with winreg.OpenKey(hive, key) as handle:
                candidate = Path(winreg.QueryValueEx(handle, value)[0])
            if value == 'InstallPath':
                candidate /= 'steam.exe'
            if candidate.is_file():
                return candidate
        except OSError:
            pass
    return None


def find_installation(steam):
    if not steam:
        return None
    libraries = [steam.parent]
    try:
        vdf = (steam.parent / 'steamapps/libraryfolders.vdf').read_text(encoding='utf-8')
        libraries.extend(Path(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s*"([^"]+)"', vdf))
    except OSError:
        pass
    for library in libraries:
        try:
            text = (library / f'steamapps/appmanifest_{APP_ID}.acf').read_text(encoding='utf-8')
            match = re.search(r'"installdir"\s*"([^"]+)"', text)
            if match:
                candidate = library / 'steamapps/common' / match[1]
                if (candidate / 'ddv.exe').is_file():
                    return candidate
        except OSError:
            pass
    return None


def launch_game(steam, root):
    check_date()
    if steam:
        subprocess.Popen([str(steam), '-applaunch', APP_ID], cwd=str(steam.parent))
    else:
        subprocess.Popen([str(root / 'ddv.exe')], cwd=str(root))


def script_source(module_path):
    settings = {**FESTIVAL, 'extendedEnd': festival_end_seconds(),
                'modulePath': str(Path(module_path).resolve())}
    well = resource('well_fix.js').read_text(encoding='utf-8')
    patch = resource('patch.js').read_text(encoding='utf-8').replace('__SETTINGS__', json.dumps(settings))
    return well + '\n' + patch
