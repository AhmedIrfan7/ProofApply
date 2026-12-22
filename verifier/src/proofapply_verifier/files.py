"""Sorts the files of a repository by what they can tell us."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath

from .gitrepo import File

PYTHON = {".py", ".pyw"}
JAVASCRIPT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte"}
NOTEBOOK = {".ipynb"}
CODE = PYTHON | JAVASCRIPT | NOTEBOOK
TEXT = {".md", ".rst", ".txt"}
MANIFESTS = {"pyproject.toml", "setup.cfg", "pipfile", "package.json", "environment.yml"}

# Folders that are not the candidate's work. Installed packages use themselves, so
# counting them would "prove" everything the candidate ever installed. Jupyter fills
# .ipynb_checkpoints with old copies.
_IGNORED_FOLDERS = {
    ".ipynb_checkpoints",
    ".nox",
    ".tox",
    ".venv",
    "__pypackages__",
    "dist-packages",
    "node_modules",
    "site-packages",
    "venv",
}


def suffix(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


def own_files(files: Sequence[File]) -> list[File]:
    """Leave out installed packages, including virtual environments with unusual names."""
    environments = {
        str(PurePosixPath(file.path).parent)
        for file in files
        if PurePosixPath(file.path).name == "pyvenv.cfg"
    }

    def is_own(path: str) -> bool:
        parents = PurePosixPath(path).parents
        return not (
            _IGNORED_FOLDERS.intersection(part.lower() for part in PurePosixPath(path).parts[:-1])
            or any(str(parent) in environments for parent in parents)
        )

    return [file for file in files if is_own(file.path)]


def is_test(path: str) -> bool:
    parts = PurePosixPath(path.lower())
    name = parts.name
    return (
        bool({"test", "tests"}.intersection(parts.parts[:-1]))
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )
