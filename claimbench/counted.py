"""Checks claims with a number that is in the code but may count something else there.

Run it with: uv run python counted.py --model gemma4:e4b
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from proofapply_verifier import build_index, verify_claim
from proofapply_verifier.chat import LOCAL, Chat, ChatError
from proofapply_verifier.verify import ANSWER_SCHEMA

from claims import load
from evaluate import open_project

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Counted:
    id: str
    project: str
    claim: str
    true: bool


def load_counted(path: Path = HERE / "data" / "numbers.json") -> list[Counted]:
    return [Counted(**item) for item in json.loads(path.read_text(encoding="utf-8"))["claims"]]


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default=LOCAL)
    options = parser.parse_args()
    claims = load_counted()
    projects = load(HERE / "data" / "development.json").projects
    passed: dict[bool, list[bool]] = {True: [], False: []}
    try:
        ask = Chat(options.model, ANSWER_SCHEMA, options.url, os.environ.get("PROOFAPPLY_API_KEY"))
        for project in projects:
            own = [claim for claim in claims if claim.project == project.id]
            if not own:
                continue
            repo = open_project(project, HERE / ".copies")
            index = build_index(repo)
            for claim in own:
                result = verify_claim(repo, index, claim.claim, ask)
                passed[claim.true].append(result.passed)
                mark = "ok" if result.passed == claim.true else "WRONG"
                kind = "true" if claim.true else "false"
                print(f"{mark:<6}{kind:<6}{claim.claim} [{result.reason}]", flush=True)
    except ChatError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(f"False claims let through: {sum(passed[False])} of {len(passed[False])}")
    print(f"True claims passed: {sum(passed[True])} of {len(passed[True])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
