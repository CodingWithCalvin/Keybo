#!/usr/bin/env python3
"""Build the installable Keybo.zip beside this script."""
import argparse
import runpy
import shutil
import tempfile
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


IGNORE_JUNK = shutil.ignore_patterns(
    '__pycache__', '.pytest_cache', '.mypy_cache', '.DS_Store', 'Thumbs.db',
    '*.pyc', '*.pyo', '*.tmp', '*.orig', '*.rej', '*.swp',
)


def make_release(tag=None):
    root = Path(__file__).resolve().parent
    source = root / 'src'
    version = runpy.run_path(str(source / 'obok' / 'version.py'))['__version__']
    expected_tag = 'v' + version
    if tag is not None and tag != expected_tag:
        raise ValueError('Expected release tag {}, got {!r}'.format(expected_tag, tag))
    with tempfile.TemporaryDirectory(dir=root) as work:
        staging = Path(work) / source.name
        shutil.copytree(source, staging, ignore=IGNORE_JUNK)
        shutil.copyfile(root / 'LICENSE', staging / 'LICENSE')
        archive = Path(work) / 'Keybo.zip'
        filenames = sorted(path.relative_to(staging).as_posix() for path in staging.rglob('*') if path.is_file())
        with ZipFile(archive, 'w') as output:
            for name in filenames:
                # Fix ZIP metadata, and store bytes directly so the host's
                # compression library cannot change the release checksum.
                entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3  # Unix mode bits on every platform
                entry.external_attr = 0o100644 << 16
                output.writestr(entry, (staging / name).read_bytes(), compress_type=ZIP_STORED)
        return archive.replace(root / archive.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', help='require a release tag matching the plugin version (vMAJOR.MINOR.PATCH)')
    args = parser.parse_args()
    try:
        print(make_release(args.tag))
    except ValueError as err:
        parser.error(str(err))
