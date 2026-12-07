"""The Keybo release is a directly installable calibre plugin."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from runpy import run_path
from zipfile import ZipFile

import pytest

from make_release import IGNORE_JUNK


@pytest.fixture
def checkout(tmp_path):
    root = Path(__file__).resolve().parents[1]
    shutil.copyfile(root / 'make_release.py', tmp_path / 'make_release.py')
    shutil.copyfile(root / 'LICENSE', tmp_path / 'LICENSE')
    shutil.copytree(root / 'src', tmp_path / 'src', ignore=IGNORE_JUNK)
    return tmp_path


@pytest.mark.parametrize('tagged', [False, True], ids=['local-build', 'release-tag'])
def test_release_contains_only_keybo_plugin_files(checkout, tagged):
    source = checkout / 'src'
    expected = {path.relative_to(source).as_posix() for path in source.rglob('*') if path.is_file()}
    junk = ('__pycache__/cached.pyc', 'obok/leftover.py.tmp', '.DS_Store')
    for name in junk:
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'junk')

    args = [sys.executable, 'make_release.py']
    if tagged:
        version = run_path(str(source / 'obok' / 'version.py'))['VERSION']
        args.extend(['--tag', 'v' + '.'.join(map(str, version))])
    subprocess.run(args, cwd=checkout, check=True)

    with ZipFile(checkout / 'Keybo.zip') as archive:
        assert archive.testzip() is None
        names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        assert {'__init__.py', 'action.py', 'obok/obok.py', 'images/keybo.png', 'keybo_Help.htm'} <= names
        assert {name for name in names if name.startswith('plugin-import-name-')} == {'plugin-import-name-keybo.txt'}
        assert 'images/obok.png' not in names
        assert names == expected | {'LICENSE'}
        assert archive.read('LICENSE') == (checkout / 'LICENSE').read_bytes()
        for name in expected:
            assert archive.read(name) == (source / name).read_bytes()
    assert all((source / name).is_file() for name in junk)


def test_source_timestamps_do_not_change_archive(checkout):
    builds = []
    for timestamp in (946684800, 1577836800):  # January 1 in 2000 and 2020
        for path in (checkout / 'src').rglob('*'):
            os.utime(path, (timestamp, timestamp))
        subprocess.run([sys.executable, 'make_release.py'], cwd=checkout, check=True)
        builds.append((checkout / 'Keybo.zip').read_bytes())
    assert builds[0] == builds[1]


@pytest.mark.parametrize('tag', ['', '1.2.3', 'v01.2.3', 'v1.2.3-rc.1', 'v99999.0.0'])
def test_invalid_or_mismatched_tag_preserves_existing_archive(checkout, tag):
    archive = checkout / 'Keybo.zip'
    archive.write_bytes(b'previous build')
    result = subprocess.run([sys.executable, 'make_release.py', '--tag', tag], cwd=checkout)
    assert result.returncode != 0
    assert archive.read_bytes() == b'previous build'
