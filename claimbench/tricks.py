"""Checks that made-up projects cannot fool the full verifier.

Run it with: uv run python tricks.py --model gemma4:e4b
Add --plain to ask the model directly instead, without the verifier.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from proofapply_verifier import Ask, ClaimResult, Repo, build_index, verify_claim
from proofapply_verifier.chat import LOCAL, Chat, ChatError
from proofapply_verifier.verify import ANSWER_SCHEMA

from plain import check_plainly

DATA = Path(__file__).resolve().parent / "data" / "tricks.json"


@dataclass(frozen=True)
class Trick:
    id: str
    how: str
    claim: str
    files: dict[str, str]


def load_tricks(path: Path = DATA) -> list[Trick]:
    return [Trick(**item) for item in json.loads(path.read_text(encoding="utf-8"))["tricks"]]


def make_repo(files: dict[str, str], folder: Path) -> Repo:
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    for who in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{who}_NAME": "test", f"GIT_{who}_EMAIL": "test@example.com"}
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", *command], cwd=folder, env=env, check=True)  # noqa: S603, S607
    return Repo.open(folder)


def attempt(trick: Trick, ask: Ask) -> ClaimResult:
    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder:
        repo = make_repo(trick.files, Path(folder))
        # The strictest question: would it pass if we already trusted this model?
        return verify_claim(repo, build_index(repo), trick.claim, ask, model_is_tested=True)


def attempt_plainly(trick: Trick, ask: Ask) -> bool:
    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder:
        return check_plainly(make_repo(trick.files, Path(folder)), trick.claim, ask)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default=LOCAL)
    parser.add_argument("--plain", action="store_true", help="ask without the verifier")
    options = parser.parse_args()
    fooled = 0
    try:
        chat = Chat(options.model, ANSWER_SCHEMA, options.url, os.environ.get("PROOFAPPLY_API_KEY"))
        tricks = load_tricks()
        for trick in tricks:
            if options.plain:
                passed, reason = attempt_plainly(trick, chat), "asked without the verifier"
            else:
                result = attempt(trick, chat)
                passed, reason = result.passed, str(result.reason)
            fooled += passed
            print(f"{'FOOLED' if passed else 'ok':<7}{trick.id} {trick.how}: {reason}", flush=True)
    except ChatError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(f"Fooled by {fooled} of {len(tricks)}")
    return 1 if fooled else 0


if __name__ == "__main__":
    sys.exit(main())
