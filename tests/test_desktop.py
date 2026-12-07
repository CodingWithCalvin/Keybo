from contextlib import nullcontext
import sys
from types import SimpleNamespace

import pytest

import desktop


def make_executable(path):
    path.parent.mkdir(parents=True)
    path.touch()


@pytest.mark.parametrize("program_files", ["Program Files", "Program Files (x86)"])
def test_wine_install_must_exist_beside_the_catalog(tmp_path, monkeypatch, program_files):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("WINEPREFIX", str(tmp_path / "unrelated-prefix"))
    drive = tmp_path / "bottle" / "drive_c"
    catalog = drive / "users/reader/AppData/Local/Kobo/Kobo Desktop Edition"
    catalog.mkdir(parents=True)
    (catalog / "Kobo.sqlite").touch()
    assert not desktop.desktop_app_installed(catalog)
    make_executable(drive / program_files / "Kobo/Kobo.exe")
    assert desktop.desktop_app_installed(catalog)
    monkeypatch.setenv("WINEPREFIX", str(drive.parent))
    assert desktop.desktop_app_installed(tmp_path / "custom-catalog")


def test_macos_per_user_application(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(desktop.Path, "home", classmethod(lambda cls: tmp_path))
    make_executable(tmp_path / "Applications/Kobo.app/Contents/MacOS/Kobo")
    assert desktop.desktop_app_installed()


@pytest.mark.parametrize("hive,view", [(1, 32), (2, 64)])
def test_windows_custom_installation_must_contain_executable(tmp_path, monkeypatch, hive, view):
    install_dir = tmp_path / "custom"

    def open_key(actual_hive, name, reserved, access):
        if actual_hive == hive and access == (128 | view) and name.endswith(r"\Uninstall\Kobo"):
            return nullcontext("installed")
        raise FileNotFoundError

    registry = SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2,
                               KEY_READ=128, KEY_WOW64_32KEY=32, KEY_WOW64_64KEY=64,
                               OpenKey=open_key, QueryValueEx=lambda key, name: (str(install_dir), 1))
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(sys, "platform", "win32")
    for name in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path))

    assert not desktop.desktop_app_installed(tmp_path)
    make_executable(install_dir / "Kobo.exe")
    assert desktop.desktop_app_installed(tmp_path)
