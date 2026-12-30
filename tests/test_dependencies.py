"""Every declared dependency must be imported, and every import declared.

A dependency nothing imports is supply chain for nothing: it ships in every
install, carries its own vulnerabilities and has to be patched, while the package
would behave the same without it. The reverse - an import that no dependency
declares - works only by accident on the machine where it was written.

The test reads the declarations from ``pyproject.toml`` with a small parser
because ``tomllib`` arrives in Python 3.11 and this package supports 3.10.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src"
PYPROJECT = ROOT / "pyproject.toml"

# Distributions whose import name is not their package name. A new one belongs
# here, beside the reason, rather than in the parser.
IMPORT_NAMES = {
    "sentry-sdk": "sentry_sdk",
    "typing-extensions": "typing_extensions",
}


def _runtime_dependencies() -> list[str]:
    """The ``[project] dependencies`` list, without markers or version pins."""
    text = PYPROJECT.read_text(encoding="utf-8")
    block = re.search(r"^dependencies = \[(.*?)^\]", text, re.MULTILINE | re.DOTALL)
    assert block is not None, "pyproject.toml has no dependencies block"
    names = []
    for line in block.group(1).splitlines():
        entry = line.strip().strip(",").strip('"').strip("'")
        if not entry:
            continue
        name = re.split(r"[<>=!~\[; ]", entry, maxsplit=1)[0]
        names.append(name)
    return names


def _imported_modules() -> set[str]:
    """Every top-level module the package imports, third-party or not."""
    modules: set[str] = set()
    for path in SOURCE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules.add(node.module.split(".")[0])
    return modules


def test_every_declared_dependency_is_imported() -> None:
    imported = _imported_modules()
    unused = [
        name
        for name in _runtime_dependencies()
        if IMPORT_NAMES.get(name, name.replace("-", "_")) not in imported
    ]
    assert not unused, "declared but never imported: " + ", ".join(sorted(unused))


def test_every_third_party_import_is_declared() -> None:
    declared = {IMPORT_NAMES.get(name, name.replace("-", "_")) for name in _runtime_dependencies()}
    local = {"specima"}
    standard = set(_stdlib_modules())
    imported = _imported_modules()
    undeclared = sorted(imported - declared - local - standard)
    assert not undeclared, "imported but not declared: " + ", ".join(undeclared)


def _stdlib_modules() -> frozenset[str]:
    """The standard library's top-level module names for this interpreter."""
    return frozenset(getattr(sys, "stdlib_module_names", ()))
