from __future__ import annotations

from pathlib import Path

import pytest

from claims import load
from writers import (
    AGENT,
    HERE,
    JOBS,
    LABELS,
    ONE_CALL,
    Cost,
    Written,
    in_hidden_order,
    load_results,
    save,
    summary,
)


def _written(writer: str, label: str, claim: str = "Reads files.") -> Written:
    return Written("shop", "a" * 40, "AI Engineer", writer, claim, label)


def test_summary_counts_labels_and_costs_for_both_writers() -> None:
    claims = [_written(ONE_CALL, "right"), _written(ONE_CALL, "wrong"), _written(AGENT, "right")]
    costs = [
        Cost("shop", "AI Engineer", ONE_CALL, 10, 100, 20),
        Cost("bank", "AI Engineer", ONE_CALL, 20, 300, 40),
        Cost("shop", "AI Engineer", AGENT, 90, 900, 80),
    ]
    rows = [line.split() for line in summary(claims, costs).splitlines()]
    assert ["Fully", "right", "1", "1"] in rows
    assert ["Wrong", "1", "0"] in rows
    assert ["All", "2", "1"] in rows
    assert ["seconds", "15", "90", "per", "project"] in rows
    assert ["tokens", "in", "200", "900", "per", "project"] in rows


def test_results_survive_saving(tmp_path: Path) -> None:
    claims, costs = [_written(AGENT, "")], [Cost("shop", "AI Engineer", AGENT, 1, 2, 3)]
    save(tmp_path / "written.json", claims, costs)
    assert load_results(tmp_path / "written.json") == (claims, costs)


def test_order_for_labelling_does_not_follow_the_writer() -> None:
    claims = [_written(ONE_CALL, "", f"Reads {number} files.") for number in range(20)]
    claims += [_written(AGENT, "", f"Writes {number} files.") for number in range(20)]
    writers = [item.writer for item in in_hidden_order(claims)]
    assert writers[:20].count(ONE_CALL) not in (0, 20)
    assert in_hidden_order(claims) == in_hidden_order(claims[::-1])


@pytest.mark.skipif(not (HERE / "data" / "written.json").exists(), reason="no results yet")
def test_published_results_are_complete() -> None:
    claims, costs = load_results()
    projects = {
        project.id: project for project in load(HERE / "data" / "development.json").projects
    }
    for item in claims:
        assert item.commit == projects[item.project].commit
        assert item.job in JOBS
        assert item.writer in (ONE_CALL, AGENT)
        assert item.label in LABELS
        assert bool(item.why) == (item.label != "right"), item.claim
    assert {(cost.project, cost.job, cost.writer) for cost in costs} == {
        (item.project, item.job, item.writer) for item in claims
    }
