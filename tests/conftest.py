"""Make the standalone Keybo modules importable in tests."""
import os
import sys


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYBO_DIR = os.path.join(REPO_ROOT, "src", "keybo")

for directory in (REPO_ROOT, KEYBO_DIR):
    if directory not in sys.path:
        sys.path.insert(0, directory)
