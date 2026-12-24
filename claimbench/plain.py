"""The simple way to check a claim: show an AI model the project and believe its answer.

This is what we compare the full verifier with. It gets the same instructions and up to
twice as much text, but no search, no removed comments and no rules after the answer.
"""

import json
from collections.abc import Iterator
from pathlib import PurePosixPath

from proofapply_verifier import Ask, Repo
from proofapply_verifier.files import CODE, is_test, own_files, suffix
from proofapply_verifier.redact import redact
from proofapply_verifier.verify import INSTRUCTIONS

MAX_TEXT = 36_000
_MAX_README = 6_000
_MAX_FILE = 6_000
_MAX_NAMES = 100


def check_plainly(repo: Repo, claim: str, ask: Ask) -> bool:
    """Whether the model says that the claim is true."""
    return says_yes(ask(INSTRUCTIONS, plain_message(repo, claim)))


def says_yes(reply: str) -> bool:
    try:
        data = json.loads(reply)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("answer") == "supported"


def plain_message(repo: Repo, claim: str) -> str:
    """The README, a list of files, and as much code as fits, with the claim at the end."""
    material = "\n\n".join(_parts(repo))[:MAX_TEXT]
    return f"Code:\n\n{material}\n\nClaim to check: {claim}"


def _parts(repo: Repo) -> Iterator[str]:
    files = own_files(repo.files())
    readme = [file for file in files if file.path.lower() == "readme.md"]
    code = [
        file
        for file in files
        if suffix(file.path) in CODE and 0 < file.size <= repo.limits.max_file_bytes
    ]
    # The main code is usually near the top of the folders, and tests say the least.
    code.sort(key=lambda file: (is_test(file.path), len(PurePosixPath(file.path).parts), file.path))
    yield "Files:\n" + "\n".join(file.path for file in code[:_MAX_NAMES])
    for file, content in repo.read(readme + code):
        text = content.decode("utf-8", "replace")
        if suffix(file.path) == ".ipynb":
            text = _notebook_code(text)
        limit = _MAX_README if file in readme else _MAX_FILE
        yield f"--- file {file.path}\n{redact(text)[:limit]}"


def _notebook_code(text: str) -> str:
    try:
        cells = json.loads(text)["cells"]
        return "\n\n".join("".join(cell["source"]) for cell in cells if cell["cell_type"] == "code")
    except (ValueError, KeyError, TypeError):
        return ""
