"""Read-only access to a Git repository at one fixed commit.

Repositories are untrusted. We never check files out and never run anything from
them. Everything is read straight from Git's object store.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

GITHUB_URL = re.compile(
    r"https://github\.com/(?P<owner>[A-Za-z0-9][A-Za-z0-9-]*)/(?P<name>[A-Za-z0-9._-]+?)(?:\.git)?/?"
)
_REGULAR_FILE_MODES = {"100644", "100755"}
_READ_BATCH = 200


class GitError(RuntimeError):
    """Git failed, or the repository cannot be read."""


class TooLargeError(GitError):
    """Reading this would go past the size or time limits."""


@dataclass(frozen=True)
class Limits:
    """Upper bounds that keep a hostile or huge repository from using up the machine."""

    max_files: int = 20_000
    max_file_bytes: int = 500_000
    """People do not write longer files, but a trick file can make Python's parser use 700
    times its size in memory, or minutes of time."""
    max_notebook_bytes: int = 20_000_000
    """Notebooks are larger because they store their charts and images."""
    max_total_bytes: int = 200_000_000
    timeout_seconds: int = 120


@dataclass(frozen=True)
class File:
    path: str
    blob: str
    size: int


def _environment() -> dict[str, str]:
    """A clean environment, so user or system Git settings cannot change results."""
    keep = ("PATH", "SYSTEMROOT", "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        # Replacement objects can silently swap one commit for another.
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        # Treat paths as plain text, never as patterns.
        GIT_LITERAL_PATHSPECS="1",
        LC_ALL="C",
    )
    return env


def _run(args: Sequence[str], *, timeout: int, stdin: bytes | None = None) -> bytes:
    # No command here should run hooks or a file monitor. The first two settings make
    # sure that stays true if a later command would.
    command = [
        "git",
        "-c",
        f"core.hooksPath={os.devnull}",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.https.allow=always",
        *args,
    ]
    try:
        done = subprocess.run(  # noqa: S603 - fixed program, no shell
            command, input=stdin, capture_output=True, env=_environment(), timeout=timeout
        )
    except subprocess.TimeoutExpired as error:
        raise TooLargeError(f"Git took longer than {timeout} seconds") from error
    except OSError as error:
        raise GitError(f"Could not run Git: {error}") from error
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise GitError(message[-1] if message else f"Git failed with code {done.returncode}")
    return done.stdout


class Repo:
    """A Git repository pinned to one commit."""

    def __init__(self, git_dir: Path, commit: str, web_url: str | None, limits: Limits) -> None:
        self.git_dir = git_dir
        self.commit = commit
        self.web_url = web_url
        self.limits = limits
        self._files: tuple[File, ...] | None = None

    @classmethod
    def open(
        cls,
        path: Path | str,
        rev: str = "HEAD",
        *,
        web_url: str | None = None,
        limits: Limits | None = None,
    ) -> Repo:
        limits = limits or Limits()
        found = _run(
            ["-C", str(path), "rev-parse", "--absolute-git-dir"], timeout=limits.timeout_seconds
        )
        git_dir = Path(os.fsdecode(found.rstrip(b"\n")))
        commit = _run(
            [
                f"--git-dir={git_dir}",
                "rev-parse",
                "--verify",
                "--quiet",
                "--end-of-options",
                f"{rev}^{{commit}}",
            ],
            timeout=limits.timeout_seconds,
        )
        return cls(git_dir, commit.decode("ascii").strip(), web_url, limits)

    @classmethod
    def clone(
        cls, url: str, into: Path, rev: str = "HEAD", *, limits: Limits | None = None
    ) -> Repo:
        """Fetch a public GitHub repository without checking out any files."""
        limits = limits or Limits()
        match = GITHUB_URL.fullmatch(url)
        if match is None:
            raise GitError("Only https://github.com/<owner>/<name> addresses are supported")
        web_url = f"https://github.com/{match['owner']}/{match['name']}"
        options = ["--bare", "--single-branch", "--no-tags", "--quiet"]
        try:
            _run(
                ["clone", *options, "--", f"{web_url}.git", str(into)],
                timeout=limits.timeout_seconds,
            )
        except TooLargeError as error:
            raise TooLargeError(
                f"Could not copy {web_url} within {limits.timeout_seconds} seconds. The project"
                " is too large or the connection is too slow"
            ) from error
        return cls.open(into, rev, web_url=web_url, limits=limits)

    def git(self, *args: str, stdin: bytes | None = None) -> bytes:
        return _run(
            [f"--git-dir={self.git_dir}", *args],
            timeout=self.limits.timeout_seconds,
            stdin=stdin,
        )

    @property
    def is_shallow(self) -> bool:
        return self.git("rev-parse", "--is-shallow-repository").strip() == b"true"

    def files(self) -> tuple[File, ...]:
        """Regular files at the pinned commit. Links and submodules are left out."""
        if self._files is None:
            found: list[File] = []
            for entry in self.git("ls-tree", "-r", "-z", "--long", self.commit).split(b"\0"):
                if not entry:
                    continue
                details, _, raw_path = entry.partition(b"\t")
                mode, kind, blob, size = details.decode("ascii").split()
                if kind == "blob" and mode in _REGULAR_FILE_MODES:
                    path = raw_path.decode("utf-8", "surrogateescape")
                    found.append(File(path, blob, int(size)))
            if len(found) > self.limits.max_files:
                raise TooLargeError(f"The repository has more than {self.limits.max_files} files")
            self._files = tuple(found)
        return self._files

    def read(self, files: Sequence[File]) -> Iterator[tuple[File, bytes]]:
        """Yield file contents. Callers must leave out files above the size limits."""
        if sum(file.size for file in files) > self.limits.max_total_bytes:
            raise TooLargeError("The repository has too much code to read")
        for start in range(0, len(files), _READ_BATCH):
            batch = files[start : start + _READ_BATCH]
            wanted = "".join(f"{file.blob}\n" for file in batch).encode("ascii")
            output = self.git("cat-file", "--batch", stdin=wanted)
            position = 0
            for file in batch:
                end = output.index(b"\n", position)
                header = output[position:end].split()
                if len(header) != 3 or header[1] != b"blob":
                    raise GitError(f"Could not read {file.path!r}")
                size = int(header[2])
                yield file, output[end + 1 : end + 1 + size]
                position = end + 1 + size + 1

    def sizes(self, blobs: Sequence[str]) -> list[int]:
        wanted = "".join(f"{blob}\n" for blob in blobs).encode("ascii")
        rows = self.git("cat-file", "--batch-check", stdin=wanted).splitlines()
        try:
            return [int(row.split()[2]) for row in rows]
        except (IndexError, ValueError) as error:
            raise GitError("Some old versions of a file are missing") from error

    def link(self, path: str, line: int, end_line: int) -> str | None:
        """A permanent GitHub link, or None for a repository without a web address."""
        if self.web_url is None:
            return None
        quoted = quote(path.encode("utf-8", "surrogateescape"))
        lines = f"L{line}" if line == end_line else f"L{line}-L{end_line}"
        # GitHub draws these as pages without line numbers unless asked for the source.
        view = "?plain=1" if path.lower().endswith((".ipynb", ".md")) else ""
        return f"{self.web_url}/blob/{self.commit}/{quoted}{view}#{lines}"
