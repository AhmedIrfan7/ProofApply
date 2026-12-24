"""Commands: ``proofapply-check``, ``proofapply-find`` and ``proofapply-verify``."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from .authorship import Authorship, Candidate, Role
from .chat import LOCAL, Chat, ChatError
from .check import TechnologyResult, check_technology
from .gitrepo import GitError, Repo
from .index import Hit, build_index
from .technologies import UnknownTechnologyError, find_technology, known_technologies
from .verify import ANSWER_SCHEMA, ClaimResult, verify_claim


def _parser(name: str, description: str, epilog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=name, description=description, epilog=epilog)
    parser.add_argument("repository", help="a local folder or https://github.com/<owner>/<name>")
    parser.add_argument("--rev", default="HEAD", help="commit, branch or tag (default: HEAD)")
    return parser


def _add_person(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--email", action="append", default=[], help="an address the candidate commits with"
    )
    parser.add_argument(
        "--github-login", help="also match GitHub's private addresses for this username"
    )


def _person(options: argparse.Namespace) -> Candidate | None:
    if options.email or options.github_login:
        return Candidate(frozenset(options.email), options.github_login)
    return None


@contextmanager
def _opened(address: str, rev: str) -> Iterator[Repo]:
    if "://" not in address:
        yield Repo.open(address, rev)
        return
    # The copy is deleted as soon as the work ends, even if it fails.
    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder:
        yield Repo.clone(address, Path(folder) / "repo.git", rev)


def _check(options: argparse.Namespace) -> TechnologyResult:
    find_technology(options.technology)  # Fail before downloading anything.
    with _opened(options.repository, options.rev) as repo:
        return check_technology(repo, options.technology, _person(options))


def _printable(text: str) -> str:
    """File names come from strangers, so do not let them control the terminal."""
    return text.encode("unicode_escape").decode("ascii") if not text.isprintable() else text


def _describe_author(who: Authorship) -> str:
    if who.role in (Role.UNKNOWN, Role.NOT_FOUND):
        return f"Author: {who.role}"
    return (
        f"Author: {who.role} ({who.commits} of {who.total_commits} commits,"
        f" {who.lines} of {who.total_lines} evidence lines)"
    )


def _describe(result: TechnologyResult) -> str:
    lines = [
        f"{result.technology}: {result.verdict.upper()} ({result.reason})",
        f"Commit: {result.commit}",
    ]
    if result.authorship:
        lines.append(_describe_author(result.authorship))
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
    parser = _parser(
        "proofapply-check",
        "Check whether a repository really uses a technology.",
        "Technologies: " + ", ".join(known_technologies()),
    )
    parser.add_argument("technology", help='for example "LangGraph"')
    _add_person(parser)
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    options = parser.parse_args(arguments)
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


def _describe_hit(number: int, hit: Hit) -> str:
    piece = hit.piece
    place = f"{_printable(piece.path)}, "
    if piece.cell is not None:
        place += f"cell {piece.cell}, "
    place += f"lines {piece.line}-{piece.end_line}"
    if piece.name:
        place += f"  {_printable(piece.name)}"
    return f"{number}. {place}" + (f"\n   {piece.link}" if piece.link else "")


def find(arguments: Sequence[str] | None = None) -> int:
    parser = _parser("proofapply-find", "Find the code that a claim may be about.")
    parser.add_argument("claim", help='for example "Retries failed requests"')
    parser.add_argument("--limit", type=int, default=5, help="how many places to show")
    parser.add_argument("--docs", action="store_true", help="also search READMEs and other text")
    options = parser.parse_args(arguments)
    try:
        with _opened(options.repository, options.rev) as repo:
            index = build_index(repo)
    except GitError as error:
        print(f"Error: {_printable(str(error))}", file=sys.stderr)
        return 2
    hits = index.search(options.claim, limit=max(options.limit, 1), include_docs=options.docs)
    print(f"Commit: {index.commit}")
    print("\n".join(_describe_hit(*item) for item in enumerate(hits, start=1)) or "Nothing found.")
    if index.unread:
        shown = ", ".join(_printable(path) for path in index.unread[:5])
        print(f"Not read: {len(index.unread)} files, such as {shown}")
    return 0


def _describe_claim(result: ClaimResult) -> str:
    detail = f": {result.detail}" if result.detail else ""
    lines = [f"{result.verdict.upper()} ({result.reason}{detail})", f"Commit: {result.commit}"]
    if result.authorship:
        lines.append(_describe_author(result.authorship))
    for proof in result.evidence:
        place = proof.link or f"{_printable(proof.path)}:{proof.line}"
        lines += [f"  {place}", f"    {_printable(proof.text.strip())}"]
    if result.explanation:
        lines.append(f"The AI model said: {_printable(result.explanation)}")
    return "\n".join(lines)


def verify(arguments: Sequence[str] | None = None) -> int:
    parser = _parser(
        "proofapply-verify",
        "Check a claim with an AI model and fixed rules.",
        "For a paid service, put its key in the PROOFAPPLY_API_KEY environment variable."
        " Parts of the code are then sent to that service.",
    )
    parser.add_argument("claim", help='for example "Retries failed requests"')
    parser.add_argument("--model", required=True, help='for example "gemma4:e4b"')
    parser.add_argument("--url", default=LOCAL, help="default: Ollama on this computer")
    parser.add_argument(
        "--uses", action="append", default=[], help="a technology that the claim names"
    )
    _add_person(parser)
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    options = parser.parse_args(arguments)
    try:
        for name in options.uses:
            find_technology(name)
        chat = Chat(options.model, ANSWER_SCHEMA, options.url, os.environ.get("PROOFAPPLY_API_KEY"))
        with _opened(options.repository, options.rev) as repo:
            result = verify_claim(
                repo,
                build_index(repo),
                options.claim,
                chat,
                technologies=options.uses,
                candidate=_person(options),
            )
    except (ChatError, GitError, UnknownTechnologyError, ValueError) as error:
        print(f"Error: {_printable(str(error))}", file=sys.stderr)
        return 2
    if options.json:
        print(json.dumps(dataclasses.asdict(result), indent=2))
    else:
        print(_describe_claim(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
