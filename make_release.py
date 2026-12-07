#!/usr/bin/env python3
"""Build the installable Obok_plugin.zip beside this script."""
import shutil
import tempfile
from pathlib import Path


IGNORE_JUNK = shutil.ignore_patterns(
    '__pycache__', '.pytest_cache', '.mypy_cache', '.DS_Store', 'Thumbs.db',
    '*.pyc', '*.pyo', '*.tmp', '*.orig', '*.rej', '*.swp',
)


def make_release():
    root = Path(__file__).resolve().parent
    source = root / 'Obok_plugin'
    with tempfile.TemporaryDirectory(dir=root) as work:
        staging = Path(work) / source.name
        shutil.copytree(source, staging, ignore=IGNORE_JUNK)
        archive = Path(shutil.make_archive(str(staging), 'zip', root_dir=staging))
        return archive.replace(root / archive.name)


if __name__ == '__main__':
    print(make_release())
