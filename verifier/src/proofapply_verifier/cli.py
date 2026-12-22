"""Command line: ``proofapply-check <repository> <technology>``."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .authorship import Candidate, Role
from .check import TechnologyResult, check_technology
from .gitrepo import GitError, Repo
from .technologies import UnknownTechnologyError, find_technology, known_technologies


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proofapply-check",
        description="Check whether a repository really uses a technology.",
        epilog="Technologies: " + ", ".join(known_technologies()),
    )
    parser.add_argument("repository", help="a local folder or https://github.com/<owner>/<name>")
    parser.add_argument("technology", help='for example "LangGraph"')
    parser.add_argument("--rev", default="HEAD", help="commit, branch or tag (default: HEAD)")
    parser.add_argument(
        "--email", action="append", default=[], help="an address the candidate commits with"
    )
    parser.add_argument(
        "--github-login", help="also match GitHub's private addresses for this username"
    )
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    return parser


def _check(options: argparse.Namespace) -> TechnologyResult:
    find_technology(options.technology)  # Fail before downloading anything.
    candidate = None
    if options.email or options.github_login:
        candidate = Candidate(frozenset(options.email), options.github_login)
    if "://" not in options.repository:
        repo = Repo.open(options.repository, options.rev)
        return check_technology(repo, options.technology, candidate)
    # The copy is deleted as soon as the check ends, even if it fails.
    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder:
        repo = Repo.clone(options.repository, Path(folder) / "repo.git", options.rev)
        return check_technology(repo, options.technology, candidate)


def _printable(text: str) -> str:
    """File names come from strangers, so do not let them control the terminal."""
    return text.encode("unicode_escape").decode("ascii") if not text.isprintable() else text


def _describe(result: TechnologyResult) -> str:
    lines = [
        f"{result.technology}: {result.verdict.upper()} ({result.reason})",
        f"Commit: {result.commit}",
    ]
    if result.authorship is not None:
        who = result.authorship
        lines.append(f"Author: {who.role}")
        if who.role not in (Role.UNKNOWN, Role.NOT_FOUND):
            lines[-1] += (
                f" ({who.commits} of {who.total_commits} commits,"
                f" {who.lines} of {who.total_lines} evidence lines)"
            )
    if result.evidence:
        note = ", all in tests" if result.only_in_tests else ""
        lines.append(f"Evidence: {result.evidence_total} places{note}")
        for item in result.evidence[:5]:
            place = item.link or f"{_printable(item.path)}:{item.line}"
            if item.cell is not None:
                place = f"{item.link or _printable(item.path)} (cell {item.cell}, line {item.line})"
            lines.append(f"  {place}  {_printable(item.symbol)} ({item.kind})")
    if result.unread:
        shown = ", ".join(_printable(path) for path in result.unread[:5])
        lines.append(f"Not read: {len(result.unread)} files, such as {shown}")
    if not result.evidence:
        for mention in result.mentions[:5]:
            lines.append(f"  Mentioned in {_printable(mention.path)}:{mention.line}")
    return "\n".join(lines)


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    try:
        result = _check(options)
    except (GitError, UnknownTechnologyError) as error:
        print(f"Error: {_printable(str(error))}", file=sys.stderr)
        return 2
    if options.json:
        print(json.dumps(dataclasses.asdict(result), indent=2))
    else:
        print(_describe(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
