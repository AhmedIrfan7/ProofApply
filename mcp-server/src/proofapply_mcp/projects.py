"""The projects that the person chose when they started the server.

An AI tool can only name one of these. It can never make the server read another folder.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from pathlib import Path
from threading import Lock
from types import TracebackType
from typing import Self

from proofapply_verifier import GitError, Index, Repo, build_index


class UnknownProjectError(Exception):
    """The AI tool asked for a project that the person did not choose."""


class Projects:
    def __init__(self, addresses: Iterable[str]) -> None:
        self._folder = tempfile.TemporaryDirectory(prefix="proofapply-")
        self._addresses: dict[str, str] = {}
        self._indexes: dict[str, Index] = {}
        self._lock = Lock()
        for address in addresses:
            name = _name(address)
            if name in self._addresses:
                raise ValueError(f"Two projects have the name {name}")
            self._addresses[name] = address

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._folder.cleanup()

    @property
    def names(self) -> list[str]:
        return list(self._addresses)

    def open(self, name: str) -> tuple[Repo, Index]:
        """The newest commit of a folder on this computer, or the copy from GitHub."""
        if name not in self._addresses:
            raise UnknownProjectError(f"Unknown project. Choose one of: {', '.join(self.names)}")
        with self._lock:  # Tools can run at the same time.
            repo = self._open(name)
            if name not in self._indexes or self._indexes[name].commit != repo.commit:
                self._indexes[name] = build_index(repo)
            return repo, self._indexes[name]

    def _open(self, name: str) -> Repo:
        address = self._addresses[name]
        if "://" not in address:
            return Repo.open(address)
        copy = Path(self._folder.name) / f"{name.replace('/', '--')}.git"
        if copy.exists():
            return Repo.open(copy, web_url=address.removesuffix(".git"))
        return Repo.clone(address, copy)


def _name(address: str) -> str:
    if "://" not in address:
        name = Path(address).resolve().name
        if not name:
            raise GitError("The main folder of a computer is not a project")
        return name
    return "/".join(address.removesuffix("/").removesuffix(".git").split("/")[-2:])
