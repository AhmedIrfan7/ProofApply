"""Checks technical claims against real code at a fixed commit."""

from .authorship import (
    Authorship,
    Candidate,
    Role,
    commit_period,
    git_commits,
    has_commits,
)
from .check import Reason, TechnologyResult, Verdict, check_technologies, check_technology
from .gitrepo import GitError, Limits, Repo
from .index import Hit, Index, Piece, PieceKind, build_index
from .technologies import UnknownTechnologyError
from .verify import Ask, ClaimReason, ClaimResult, Proof, show_code, verify_claim

__all__ = [
    "Ask",
    "Authorship",
    "Candidate",
    "ClaimReason",
    "ClaimResult",
    "GitError",
    "Hit",
    "Index",
    "Limits",
    "Piece",
    "PieceKind",
    "Proof",
    "Reason",
    "Repo",
    "Role",
    "TechnologyResult",
    "UnknownTechnologyError",
    "Verdict",
    "build_index",
    "check_technologies",
    "check_technology",
    "commit_period",
    "git_commits",
    "has_commits",
    "show_code",
    "verify_claim",
]
