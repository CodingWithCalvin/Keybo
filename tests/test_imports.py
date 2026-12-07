"""Check imports and syntax of the Obok sources."""
import importlib
import warnings
from pathlib import Path

import pytest

from conftest import REPO_ROOT


@pytest.mark.parametrize("name", ["obok", "legacy_obok"])
def test_obok_module_imports(name):
    assert importlib.import_module(name) is not None


ROOT = Path(REPO_ROOT)
SOURCES = sorted((ROOT / "Obok_plugin").rglob("*.py")) + [ROOT / "make_release.py"]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_source_compiles_without_syntax_warnings(path):
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        warnings.simplefilter("error", DeprecationWarning)
        compile(path.read_bytes(), str(path), "exec")
