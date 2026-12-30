"""Exercise the packaging step from the GitHub Actions workflow."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='session')
def package_step(tmp_path_factory):
    workflow = yaml.safe_load((ROOT / '.github/workflows/main.yml').read_text(encoding='utf-8'))
    [step] = [s for s in workflow['jobs']['package']['steps'] if s.get('id') == 'package_zip']
    assert step['shell'] == 'python'
    script = tmp_path_factory.mktemp('workflow') / 'package_zip.py'
    script.write_text(step['run'], encoding='utf-8')
    return script


@pytest.fixture
def checkout(tmp_path):
    shutil.copyfile(ROOT / 'LICENSE', tmp_path / 'LICENSE')
    shutil.copytree(ROOT / 'src', tmp_path / 'src', ignore=shutil.ignore_patterns(
        '__pycache__', '.pytest_cache', '.mypy_cache', '.DS_Store', 'Thumbs.db',
        '*.pyc', '*.pyo', '*.tmp', '*.orig', '*.rej', '*.swp',
    ))
    return tmp_path


def run_package(checkout, package_step, tag='', check=True):
    env = dict(os.environ, RELEASE_TAG=tag)
    return subprocess.run([sys.executable, str(package_step)], cwd=checkout, env=env, check=check)


def imported_version(import_path):
    # Start a fresh interpreter so the source and ZIP imports cannot share a cached module.
    code = (
        "import json, sys; sys.path.insert(0, sys.argv[1]); "
        "from keybo.version import VERSION, __version__; "
        "print(json.dumps([isinstance(VERSION, tuple), VERSION, __version__]))"
    )
    output = subprocess.check_output([sys.executable, '-I', '-B', '-c', code, str(import_path)])
    is_tuple, parts, version = json.loads(output)
    assert is_tuple and all(type(part) is int for part in parts)
    return tuple(parts), version


@pytest.mark.parametrize('tagged', [False, True], ids=['preview', 'release-tag'])
def test_release_contains_only_keybo_plugin_files(checkout, package_step, tagged):
    source = checkout / 'src'
    expected = {path.relative_to(source).as_posix(): path.read_bytes()
                for path in source.rglob('*') if path.is_file()}
    junk = ('__pycache__/cached.pyc', 'keybo/leftover.py.tmp', '.DS_Store')
    for name in junk:
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'junk')

    source_version = imported_version(source)
    run_package(checkout, package_step, 'release/v27.10.42' if tagged else '')

    artifact = checkout / 'Keybo.zip'
    with ZipFile(artifact) as archive:
        assert archive.testzip() is None
        names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        assert {'__init__.py', 'action.py', 'keybo/keybo.py', 'images/keybo.png', 'keybo_Help.htm'} <= names
        assert {name for name in names if name.startswith('plugin-import-name-')} == {'plugin-import-name-keybo.txt'}
        assert 'images/obok.png' not in names
        assert names == set(expected) | {'LICENSE'}
        assert archive.read('LICENSE') == (checkout / 'LICENSE').read_bytes()
        for name, data in expected.items():
            if not tagged or name != 'keybo/version.py':
                assert archive.read(name) == data
    assert imported_version(artifact) == (((27, 10, 42), '27.10.42') if tagged else source_version)
    after = {path.relative_to(source).as_posix(): path.read_bytes()
             for path in source.rglob('*') if path.is_file()}
    assert after == {**expected, **dict.fromkeys(junk, b'junk')}


@pytest.mark.parametrize('tag', ['', 'release/v27.10.42'], ids=['preview', 'release-tag'])
def test_source_timestamps_do_not_change_archive(checkout, package_step, tag):
    builds = []
    for timestamp in (946684800, 1577836800):  # January 1 in 2000 and 2020
        for path in (checkout / 'src').rglob('*'):
            os.utime(path, (timestamp, timestamp))
        run_package(checkout, package_step, tag)
        builds.append((checkout / 'Keybo.zip').read_bytes())
    assert builds[0] == builds[1]


@pytest.mark.parametrize('tag', ['v1.0.0', 'release/1.2.3', 'release/v1.2', 'release/v01.2.3',
                                 'release/v1.02.3', 'release/v1.2.03', 'release/v1.2.3-rc.1'])
def test_invalid_tag_preserves_existing_archive(checkout, package_step, tag):
    archive = checkout / 'Keybo.zip'
    archive.write_bytes(b'previous build')
    result = run_package(checkout, package_step, tag, check=False)
    assert result.returncode != 0
    assert archive.read_bytes() == b'previous build'
