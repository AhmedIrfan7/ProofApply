"""Checks technical claims against real code at a fixed commit."""

from .authorship import Authorship, Candidate, Role
from .check import Reason, TechnologyResult, Verdict, check_technology
from .gitrepo import GitError, Limits, Repo
from .index import Hit, Index, Piece, PieceKind, build_index
from .technologies import UnknownTechnologyError

__all__ = [
    "Authorship",
    "Candidate",
    "GitError",
    "Hit",
    "Index",
    "Limits",
    "Piece",
    "PieceKind",
    "Reason",
    "Repo",
    "Role",
    "TechnologyResult",
    "UnknownTechnologyError",
    "Verdict",
    "build_index",
    "check_technology",
]
