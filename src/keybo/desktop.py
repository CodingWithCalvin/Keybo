"""Find the installed Kobo Desktop application without launching it."""
import os
from pathlib import Path
import sys


def _windows_executables():
    import winreg

    for variable in ('ProgramFiles(x86)', 'ProgramFiles', 'ProgramW6432'):
        if os.environ.get(variable):
            yield Path(os.environ[variable]) / 'Kobo' / 'Kobo.exe'
    if os.environ.get('LOCALAPPDATA'):
        yield Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Kobo' / 'Kobo.exe'

    uninstall_key = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Kobo'
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive, uninstall_key, 0, winreg.KEY_READ | view) as key:
                    directory, _ = winreg.QueryValueEx(key, 'InstallLocation')
                if directory:
                    yield Path(os.path.expandvars(directory.strip('"'))) / 'Kobo.exe'
            except OSError:
                continue


def desktop_app_installed(catalog_dir=None):
    """Check for the executable. A catalog can survive an uninstall."""
    if sys.platform == 'win32':
        return any(executable.is_file() for executable in _windows_executables())

    if sys.platform == 'darwin':
        executable = Path('Kobo.app/Contents/MacOS/Kobo')
        return any((directory / executable).is_file()
                   for directory in (Path('/Applications'), Path.home() / 'Applications'))

    if sys.platform.startswith('linux'):
        # A catalog under Users/<name> points back to its mounted Windows
        # volume or Wine drive, including custom Wine prefixes and bottles.
        drives = []
        if catalog_dir:
            for parent in Path(catalog_dir).parents:
                if parent.name.lower() == 'users':
                    drives.append(parent.parent)
                    break
        prefix = os.environ.get('WINEPREFIX') or Path.home() / '.wine'
        drives.append(Path(prefix) / 'drive_c')
        return any((drive / directory / 'Kobo' / 'Kobo.exe').is_file()
                   for drive in drives for directory in ('Program Files (x86)', 'Program Files'))

    return False
