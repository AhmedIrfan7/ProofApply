from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from proofapply_verifier import Repo

SARA = "sara@example.com"
BILAL = "bilal@example.com"


needs_odd_names = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows cannot have files with such names"
)


class RepoBuilder:
    """Makes small real Git repositories for the tests."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        self.run("init", "-q", "-b", "main")

    def run(self, *args: str, email: str = SARA, committer: str = "test@example.com") -> str:
        env = {
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": email.partition("@")[0],
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": committer,
        }
        done = subprocess.run(
            ["git", *args], cwd=self.folder, env=env, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, files: Mapping[str, str | bytes], *, email: str = SARA) -> str:
        for name, content in files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        self.run("add", "-A", "-f")
        self.run("commit", "-q", "-m", "change", email=email)
        return self.run("rev-parse", "HEAD")

    def open(self, rev: str = "HEAD") -> Repo:
        return Repo.open(self.folder, rev, web_url="https://github.com/sara/demo")

    def open_bare(self) -> Repo:
        """The way GitHub repositories are read: a copy without a working folder."""
        copy = self.folder.with_suffix(".git")
        self.run("clone", "-q", "--bare", str(self.folder), str(copy))
        return Repo.open(copy)


@pytest.fixture
def make_repo(tmp_path: Path) -> Callable[..., RepoBuilder]:
    count = 0

    def make(files: Mapping[str, str | bytes] | None = None) -> RepoBuilder:
        nonlocal count
        count += 1
        builder = RepoBuilder(tmp_path / f"repo{count}")
        if files:
            builder.commit(files)
        return builder

    return make
