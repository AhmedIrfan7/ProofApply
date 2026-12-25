"""Compares the labels of two people for the same claims.

Run it with: python3 agree.py labels/held-out.first.json labels/held-out.second.json
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path


class AgreeError(Exception):
    """The two files cannot be compared."""


def read(path: Path) -> tuple[str, dict[str, str]]:
    """The set of claims, and the label of each claim."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return str(raw["split"]), {name: str(e["label"]) for name, e in raw["labels"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise AgreeError(f"{path} cannot be used: {error!r}") from error


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa: 1 is full agreement, 0 is no better than guessing.

    None if both people gave every claim the same label: then guessing would agree too.
    """
    total = len(pairs)
    first = Counter(a for a, _ in pairs)
    second = Counter(b for _, b in pairs)
    by_chance = sum(first[label] * second[label] for label in first) / total**2
    if by_chance == 1:
        return None
    return (sum(a == b for a, b in pairs) / total - by_chance) / (1 - by_chance)


def report(first: dict[str, str], second: dict[str, str]) -> Iterator[str]:
    shared = sorted(first.keys() & second.keys())
    if not shared:
        raise AgreeError("No claim has a label in both files.")
    pairs = [(first[name], second[name]) for name in shared]
    value = kappa(pairs)
    yield f"Claims that both people labelled: {len(shared)}"
    yield f"Same label: {sum(a == b for a, b in pairs)}"
    yield f"Cohen's kappa: {'cannot be worked out' if value is None else f'{value:.2f}'}"
    for name in shared:
        if first[name] != second[name]:
            yield f"  {name}: {first[name]} or {second[name]}"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    options = parser.parse_args()
    try:
        split, first = read(options.first)
        other, second = read(options.second)
        if split != other:
            raise AgreeError(f"The files are about different claims: {split} and {other}.")
        print("\n".join(report(first, second)))
    except AgreeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
