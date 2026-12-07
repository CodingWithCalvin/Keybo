"""Make the build script and the standalone Obok modules importable in tests."""
import os
import sys


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OBOK_DIR = os.path.join(REPO_ROOT, "Obok_plugin", "obok")

for directory in (REPO_ROOT, OBOK_DIR):
    if directory not in sys.path:
        sys.path.insert(0, directory)
