import json
from pathlib import Path

import pytest

from agree import AgreeError, kappa, main, read, report

YES, NO = "supported", "not_supported"


def test_kappa_takes_luck_into_account() -> None:
    assert kappa([(YES, YES), (NO, NO)]) == 1
    # They agree on half of the claims, as two people who guess would.
    assert kappa([(YES, YES), (YES, NO), (NO, YES), (NO, NO)]) == 0
    # A known example: 20 + 15 of 50 the same gives 0.4.
    pairs = [(YES, YES)] * 20 + [(YES, NO)] * 5 + [(NO, YES)] * 10 + [(NO, NO)] * 15
    assert kappa(pairs) == pytest.approx(0.4)
    assert kappa([(YES, YES)] * 3) is None


def test_the_report_only_uses_claims_that_both_labelled() -> None:
    lines = list(report({"CB-1": YES, "CB-2": NO, "CB-3": NO}, {"CB-1": YES, "CB-2": YES}))
    assert lines[:2] == ["Claims that both people labelled: 2", "Same label: 1"]
    assert lines[-1] == "  CB-2: not_supported or supported"
    with pytest.raises(AgreeError):
        list(report({"CB-1": YES}, {"CB-2": YES}))


def test_files_about_other_claims_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = []
    for split in ("development", "held-out"):
        path = tmp_path / f"{split}.json"
        labels = {"CB-001": {"label": YES, "note": ""}}
        path.write_text(json.dumps({"split": split, "labels": labels}), encoding="utf-8")
        paths.append(str(path))
    assert read(tmp_path / "held-out.json") == ("held-out", {"CB-001": YES})

    monkeypatch.setattr("sys.argv", ["agree.py", *paths])
    assert main() == 1
    assert "different claims" in capsys.readouterr().err
    monkeypatch.setattr("sys.argv", ["agree.py", paths[0], paths[0]])
    assert main() == 0
    assert "Same label: 1" in capsys.readouterr().out

    (tmp_path / "broken.json").write_text("[]", encoding="utf-8")
    with pytest.raises(AgreeError):
        read(tmp_path / "broken.json")
