"""Measures the checker and the code search on the labelled claims.

Run it with: uv run python evaluate.py
"""

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from proofapply_verifier import (
    Ask,
    ClaimResult,
    Index,
    Piece,
    Repo,
    Verdict,
    build_index,
    check_technology,
    verify_claim,
)
from proofapply_verifier.chat import LOCAL, Chat, ChatError
from proofapply_verifier.technologies import technologies_in
from proofapply_verifier.verify import ANSWER_SCHEMA

from claims import Claim, Project, load
from plain import check_plainly, says_yes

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
    result: ClaimResult | None = None
    """What the full verifier said, if a model was given."""
    model_agreed: bool = False
    """Whether the model alone would have passed it, before the fixed rules."""
    plain: bool | None = None
    """What the same model says without our search and rules."""


@dataclass
class SavedAnswers:
    """Asks a model each question once, so that changing a rule costs nothing."""

    path: Path
    chat: Chat
    answers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.path.exists():
            self.answers = json.loads(self.path.read_text(encoding="utf-8"))

    def __call__(self, instructions: str, message: str) -> str:
        asked = [self.chat.model, self.chat.url, instructions, message]
        question = json.dumps([*asked, self.chat.effort] if self.chat.effort else asked)
        name = hashlib.sha256(question.encode()).hexdigest()
        if name not in self.answers:
            self.answers[name] = self.chat(instructions, message)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.answers), encoding="utf-8")
        return self.answers[name]


def open_project(project: Project, folder: Path) -> Repo:
    """Reuse the copy in ``folder``, or download it the first time."""
    path = folder / f"{project.repository.replace('/', '--')}.git"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        Repo.clone(f"https://github.com/{project.repository}", path)
    return Repo.open(path, project.commit)


def check(repo: Repo, claim: Claim) -> Verdict | None:
    """Verified only if every technology that the claim names is verified."""
    if claim.type != "technology":
        return None
    verdicts = [check_technology(repo, name).verdict for name in technologies_in(claim.text)]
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


def judge(repo: Repo, index: Index, claim: Claim, ask: Ask) -> tuple[ClaimResult, bool]:
    """What the full verifier says, and whether the model alone would have said yes."""
    replies: list[str] = []

    def listen(instructions: str, message: str) -> str:
        replies.append(ask(instructions, message))
        return replies[-1]

    tools = technologies_in(claim.text)  # As the app does it.
    result = verify_claim(repo, index, claim.text, listen, technologies=tools)
    if not replies:
        # A fixed rule answered first. Ask anyway, to see what the model would have said.
        verify_claim(repo, index, claim.text, listen)
    return result, any(says_yes(reply) for reply in replies)


def measure(
    project: Project,
    claims: list[Claim],
    supported: set[str],
    folder: Path,
    ask: Ask | None = None,
    compare: bool = False,
) -> list[Row]:
    repo = open_project(project, folder)
    index = build_index(repo)
    rows = []
    for claim in claims:
        result, agreed, plain = None, False, None
        if ask and claim.type != "role":
            result, agreed = judge(repo, index, claim, ask)
            plain = check_plainly(repo, claim.text, ask) if compare else None
        rank = find(index, claim)
        supports = claim.id in supported
        rows.append(Row(claim, supports, check(repo, claim), rank, result, agreed, plain))
    return rows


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


def report_verifier(rows: list[Row]) -> Iterator[str]:
    judged = [(row, row.result) for row in rows if row.result is not None]
    yield ""
    yield f"Full verifier (covers {len(judged)} of {len(rows)} claims)"
    for kind in ("technology", "feature", "number", "all"):
        some = [(row, result) for row, result in judged if kind in ("all", row.claim.type)]
        false = [result.passed for row, result in some if not row.supported]
        true = [result.passed for row, result in some if row.supported]
        yield (
            f"  {kind:<11}false claims let through {sum(false)} of {len(false)},"
            f" true claims passed {sum(true)} of {len(true)}"
        )
    for supported, title in ((False, "false"), (True, "true")):
        yield f"  Why {title} claims ended where they did"
        reasons = Counter(
            f"{result.verdict}: {result.reason}"
            for row, result in judged
            if row.supported is supported
        )
        for reason, count in reasons.most_common():
            yield f"    {count:>3}  {reason}"


def report_comparison(rows: list[Row]) -> Iterator[str]:
    judged = [row for row in rows if row.result is not None]
    ways = {
        "One plain question": [bool(row.plain) for row in judged],
        "With our code search": [row.model_agreed for row in judged],
        "With search and rules": [bool(row.result and row.result.passed) for row in judged],
    }
    yield ""
    yield "The same model, asked in three ways"
    for name, passed in ways.items():
        pairs = list(zip(judged, passed, strict=True))
        false = [yes for row, yes in pairs if not row.supported]
        true = [yes for row, yes in pairs if row.supported]
        yield (
            f"  {name:<23}false claims let through {sum(false):>2} of {len(false)},"
            f" true claims passed {sum(true)} of {len(true)}"
        )


def read_labels(path: Path) -> tuple[str, dict[str, bool]]:
    """The name of the set, and for each claim whether the code supports it.

    Claims that the person was unsure about are left out.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    answers = {name: entry["label"] for name, entry in raw["labels"].items()}
    return raw["split"], {
        name: label == "supported" for name, label in answers.items() if label != "unsure"
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--labels", type=Path, default=HERE / "labels" / "development.ai.json")
    parser.add_argument("--copies", type=Path, default=HERE / ".copies", help="where projects go")
    parser.add_argument("--show-missed", action="store_true")
    parser.add_argument("--model", help="also run the full verifier, for example gemma4:e4b")
    parser.add_argument("--url", default=LOCAL, help="where the model runs")
    parser.add_argument("--effort", help="how long the model may think, such as none or low")
    parser.add_argument(
        "--compare", action="store_true", help="also ask the model without our search and rules"
    )
    options = parser.parse_args()

    split, labels = read_labels(options.labels)
    dataset = load(HERE / "data" / f"{split}.json")
    supported = {name for name, yes in labels.items() if yes}

    ask = None
    if options.model:
        name = re.sub(r"[^\w.-]", "-", options.model)
        key = os.environ.get("PROOFAPPLY_API_KEY")
        chat = Chat(options.model, ANSWER_SCHEMA, options.url, key, effort=options.effort)
        ask = SavedAnswers(HERE / ".answers" / f"{name}.json", chat)

    def run(project: Project) -> list[Row]:
        mine = [
            claim for claim in dataset.claims if claim.project == project and claim.id in labels
        ]
        return measure(project, mine, supported, options.copies, ask, options.compare)

    try:
        with ThreadPoolExecutor(1 if ask else 4) as pool:
            rows = [row for some in pool.map(run, dataset.projects) for row in some]
    except ChatError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(f"Labels: {options.labels.name}")
    print("\n".join(report(rows)))
    if ask:
        print("\n".join(report_verifier(rows)))
        if options.compare:
            print("\n".join(report_comparison(rows)))
        for row in rows:
            if row.result and row.result.passed != row.supported:
                kind = "Missed" if row.supported else "LET THROUGH"
                print(f"  {kind} {row.claim.id}: {row.claim.text} [{row.result.reason}]")
        print(f"New tokens: {ask.chat.tokens_in} in, {ask.chat.tokens_out} out")
    if options.show_missed:
        for row in rows:
            if row.supported and row.claim.look_at and (row.rank is None or row.rank > 5):
                print(f"  {row.claim.id} rank {row.rank}: {row.claim.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
