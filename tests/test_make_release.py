"""The Obok release is a directly installable calibre plugin."""
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile
from make_release import IGNORE_JUNK


def test_release_contains_only_obok_plugin_files(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = tmp_path / 'make_release.py'
    shutil.copyfile(root / script.name, script)
    source = tmp_path / 'Obok_plugin'
    shutil.copytree(root / source.name, source, ignore=IGNORE_JUNK)
    expected = {path.relative_to(source).as_posix() for path in source.rglob('*') if path.is_file()}
    junk = ('__pycache__/cached.pyc', 'obok/leftover.py.tmp', '.DS_Store')
    for name in junk:
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'junk')

    subprocess.run([sys.executable, str(script)], cwd=tmp_path, check=True)

    with ZipFile(tmp_path / 'Obok_plugin.zip') as archive:
        assert archive.testzip() is None
        names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        assert {'__init__.py', 'action.py', 'obok/obok.py', 'images/obok.png',
                'plugin-import-name-obok_dedrm.txt'} <= names
        assert names == expected
        for name in names:
            assert archive.read(name) == (source / name).read_bytes()
    assert all((source / name).is_file() for name in junk)
