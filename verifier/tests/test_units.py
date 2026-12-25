from __future__ import annotations

import pytest

from proofapply_verifier.units import counts_something_else


@pytest.mark.parametrize(
    ("claim", "before", "wrong"),
    [
        ("Executes agent tasks up to 15 times", ["max_iterations="], True),
        ("Runs 15 agents", ["    maxSteps: "], True),
        ("Lets an agent take up to 15 steps", ["max_iterations: int = "], False),
        ("Limits an agent to 15 tool calls", ["MAX_STEPS = "], False),
        ("Stops the loop after 15 rounds", ["while steps < "], False),
        ("Sends up to 30 requests", ["httpx.get(url, timeout="], True),
        ("Waits up to 30 seconds for an answer", ["httpx.get(url, timeout="], False),
        ("Gives up after 30s", ["timeout="], False),
        ("Uses a time limit of 30 for an answer", ['"timeout": '], False),
        ("Runs a job 30 times", ["timeout="], True),
        ("Runs three agents for each question", ["RetryPolicy(max_attempts="], True),
        ("Calls a service up to three times", ["RetryPolicy(max_attempts="], False),
        ("Retries a failed call up to three times", ["RetryPolicy(max_attempts="], True),
        ("Retries a failed call up to three times", ["@retry(stop=stop_after_attempt("], True),
        ("Retries a failed call with up to three attempts", ["max_attempts="], False),
        ("Tries a call up to three times", ["@retry(stop=stop_after_attempt("], False),
        ("Repeats a failed call three times", ["max_retries="], False),
        ("Gives up on a page after 30 seconds", ["stop=stop_after_delay("], False),
        ("Gives up on a page after 30 tries", ["stop=stop_after_delay("], True),
        ("Answers with at most 900 words", ["max_tokens="], False),
        ("Answers at most 900 questions", ["max_tokens="], True),
        ("Reads files of up to 900 pages", ["MAX_CHARS = "], True),
        # The name says nothing that we understand, or belongs to another number.
        ("Searches the web five times", ["max_results="], False),
        ("Shows two results", ["run(steps=4, k="], False),
        ("Shows two results", ["steps(4, "], False),
        ("Shows 5 results", ["return "], False),
        ("Shows 5 results", [], False),
        # One line settles nothing if another one may show the claim.
        ("Runs 5 agents", ["max_steps=", "AGENTS = "], False),
        ("Runs 5 agents", ["max_steps=", "timeout="], True),
    ],
)
def test_names_give_away_what_a_number_counts(claim: str, before: list[str], wrong: bool) -> None:
    assert counts_something_else(claim, before) is wrong
