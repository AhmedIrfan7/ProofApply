"""Measures the checker and the code search on the labelled claims.

Run it with: uv run python evaluate.py
"""

import argparse
import json
import re
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from proofapply_verifier import Index, Piece, Repo, Verdict, build_index, check_technology
from proofapply_verifier.technologies import known_technologies

from claims import Claim, Project, load

HERE = Path(__file__).resolve().parent
DEPTHS = (1, 3, 5, 10)


@dataclass(frozen=True)
class Row:
    claim: Claim
    supported: bool
    verdict: Verdict | None
    """What the checker said, or None if it does not know the technology."""
    rank: int | None
    """Position of the first search result that overlaps the linked code."""


def open_project(project: Project, folder: Path) -> Repo:
    """Reuse the copy in ``folder``, or download it the first time."""
    path = folder / f"{project.repository.replace('/', '--')}.git"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        Repo.clone(f"https://github.com/{project.repository}", path)
    return Repo.open(path, project.commit)


def named_technologies(text: str) -> Iterator[str]:
    for name in known_technologies():
        word = name.removesuffix(" SDK").removesuffix(" client")
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE):
            yield name


def check(repo: Repo, claim: Claim) -> Verdict | None:
    """Verified only if every technology that the claim names is verified."""
    if claim.type != "technology":
        return None
    verdicts = [check_technology(repo, name).verdict for name in named_technologies(claim.text)]
    if not verdicts:
        return None
    return next((v for v in verdicts if v is not Verdict.VERIFIED), Verdict.VERIFIED)


def shows(piece: Piece, claim: Claim) -> bool:
    return any(
        piece.path == place.path and piece.line <= place.last and place.first <= piece.end_line
        for place in claim.look_at
    )


def find(index: Index, claim: Claim) -> int | None:
    hits = index.search(claim.text, limit=max(DEPTHS))
    return next((n for n, hit in enumerate(hits, start=1) if shows(hit.piece, claim)), None)


def measure(project: Project, claims: list[Claim], supported: set[str], folder: Path) -> list[Row]:
    repo = open_project(project, folder)
    index = build_index(repo)
    return [
        Row(claim, claim.id in supported, check(repo, claim), find(index, claim))
        for claim in claims
    ]


def report(rows: list[Row]) -> Iterator[str]:
    checked = [row for row in rows if row.verdict is not None]
    true = [row for row in checked if row.supported]
    false = [row for row in checked if not row.supported]
    let_through = sum(row.verdict is Verdict.VERIFIED for row in false)
    blocked = sum(row.verdict is not Verdict.VERIFIED for row in true)
    yield f"Technology checker (covers {len(checked)} of {len(rows)} claims)"
    yield f"  False claims let through:   {let_through} of {len(false)}"
    yield f"  True claims not verified:   {blocked} of {len(true)}"
    yield ""
    yield "Code search: how often the linked code is in the first 1, 3, 5 and 10 results"
    searched = [row for row in rows if row.supported and row.claim.type != "role"]
    for kind in ("technology", "feature", "number", "all"):
        some = [row for row in searched if kind in ("all", row.claim.type)]
        counts = [
            sum(row.rank is not None and row.rank <= depth for row in some) for depth in DEPTHS
        ]
        yield f"  {kind:<11}" + "".join(f"{count:>5}" for count in counts) + f"   of {len(some)}"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--labels", type=Path, default=HERE / "labels" / "development.ai.json")
    parser.add_argument("--copies", type=Path, default=HERE / ".copies", help="where projects go")
    parser.add_argument("--show-missed", action="store_true")
    options = parser.parse_args()

    dataset = load(HERE / "data" / "development.json")
    labels = json.loads(options.labels.read_text(encoding="utf-8"))["labels"]
    supported = {name for name, entry in labels.items() if entry["label"] == "supported"}

    def run(project: Project) -> list[Row]:
        mine = [
            claim for claim in dataset.claims if claim.project == project and claim.id in labels
        ]
        return measure(project, mine, supported, options.copies)

    with ThreadPoolExecutor(4) as pool:
        rows = [row for some in pool.map(run, dataset.projects) for row in some]
    print(f"Labels: {options.labels.name}")
    print("\n".join(report(rows)))
    if options.show_missed:
        for row in rows:
            if row.supported and row.claim.look_at and (row.rank is None or row.rank > 5):
                print(f"  {row.claim.id} rank {row.rank}: {row.claim.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
