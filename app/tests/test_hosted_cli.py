"""The commands for whoever runs ProofApply for other people."""

import argparse
from pathlib import Path

import pytest

from proofapply import cli
from proofapply.cli import _models, _parser
from proofapply.hosted import cli as hosted
from proofapply.hosted.cli import settings

AI = "https://ai.test/v1"
ENVIRONMENT = {
    "PROOFAPPLY_ORIGIN": "https://proofapply.test",
    "PROOFAPPLY_SECRET": "a secret for tests that is long enough",
    "PROOFAPPLY_DATABASE": "postgresql://proofapply_app@localhost/x",
    "GITHUB_CLIENT_ID": "app-id",
    "GITHUB_CLIENT_SECRET": "app-key",
}


@pytest.fixture
def options() -> argparse.Namespace:
    words = "--model a --price 0.1 0.5 --judge-model b --judge-price 1 6 --memory-mb 900"
    return _parser().parse_args(["host", "--url", AI, *words.split()])


def make(options: argparse.Namespace, environment: dict[str, str]):
    return settings(options, lambda: _models(options), None, environment)


def test_settings_reach_the_website(options: argparse.Namespace) -> None:
    made = make(options, ENVIRONMENT)
    assert made.origin == "https://proofapply.test"
    tools = made.tools(print)
    assert (tools.ask.model, tools.judge.model) == ("a", "b")
    assert tools.ask.most_tokens == tools.judge.most_tokens == 12_000
    tools.ask.tokens_out, tools.judge.tokens_out = 1_000_000, 1_000_000
    assert made.prices.cost(tools) == 6_500_000
    assert tools.collect.keywords["bounds"].memory_bytes == 900 * 1024**2


@pytest.mark.parametrize("name", ENVIRONMENT)
def test_every_setting_is_needed(options: argparse.Namespace, name: str) -> None:
    with pytest.raises(ValueError, match=f"Set {name} first"):
        make(options, ENVIRONMENT | {name: " "})


def test_website_starts_while_the_model_is_away(monkeypatch: pytest.MonkeyPatch) -> None:
    """The container starts next to its model, and must not wait for it."""
    made: list[object] = []
    monkeypatch.setattr(hosted, "host", lambda _, models, __: made.append(models()[0].model))
    monkeypatch.setattr(cli, "_check_site", lambda _: None)
    words = "host --url http://127.0.0.1:9/v1 --model a --price 0 0"
    assert cli.main(words.split()) == 0
    assert made == ["a"]


def test_a_short_secret_is_refused(options: argparse.Namespace) -> None:
    with pytest.raises(ValueError, match="32"):
        make(options, ENVIRONMENT | {"PROOFAPPLY_SECRET": "short"})


def test_missing_settings_are_said_without_a_long_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "index.html").write_text("x")
    words = ["host", "--url", AI, "--model", "a", "--price", "1", "2", "--site", str(tmp_path)]
    assert cli.main(words) == 2
    assert capsys.readouterr().err.startswith("Error: Set PROOFAPPLY_")
