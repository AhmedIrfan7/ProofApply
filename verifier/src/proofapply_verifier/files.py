"""Sorts the files of a repository by what they can tell us."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from .gitrepo import File

PYTHON = {".py", ".pyw"}
JAVASCRIPT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte"}
NOTEBOOK = {".ipynb"}
# Languages with braces and // comments. We search and quote them, but do not trace imports.
C_LIKE = {
    *(".c", ".cc", ".cpp", ".cs", ".cxx", ".dart", ".go", ".h", ".hpp", ".java"),
    *(".kt", ".kts", ".php", ".rs", ".scala", ".swift"),
}
OTHER_CODE = {".asm", ".rb"}
CODE = PYTHON | JAVASCRIPT | NOTEBOOK | C_LIKE | OTHER_CODE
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


# Written by tools and full of package names, so they would drown the real matches.
_GENERATED = {"package-lock.json", "pnpm-lock.yaml", "npm-shrinkwrap.json"}
# Libraries that people copy into a project by hand.
_COPIED = re.compile(r"\.min\.\w+$|^(bootstrap|jquery|popper|font-?awesome)\b.*\.(js|css|scss)$")


def is_generated(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name in _GENERATED or _COPIED.search(name) is not None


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
        bool({"test", "tests", "__tests__"}.intersection(parts.parts[:-1]))
        or re.search(r"\.(test|spec)\.\w+$", name) is not None
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )
