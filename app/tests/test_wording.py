import pytest

from proofapply.wording import problem, without_praise, without_reasons


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        (
            "Limits agent execution to 15 iterations and 300 seconds for workflow stability.",
            "Limits agent execution to 15 iterations and 300 seconds.",
        ),
        (
            "Limits agent runs to 15 steps to ensure timely and controlled completion.",
            "Limits agent runs to 15 steps.",
        ),
        (
            "Routes agents back to research if validation fails, enabling iterative refinement.",
            "Routes agents back to research if validation fails.",
        ),
        (
            "Grounds answers of the model in documents, thereby improving accuracy, and speed.",
            "Grounds answers of the model in documents.",
        ),
        (
            "Checks every price against the price list, preventing LLM hallucination.",
            "Checks every price against the price list.",
        ),
        (
            "Keeps answers of the model in a cache to reduce costs.",
            "Keeps answers of the model in a cache.",
        ),
        (
            "Locks a row in the database to prevent double bookings.",
            "Locks a row in the database to prevent double bookings.",
        ),
        (
            "Saves every workflow event as JSON for detailed observability.",
            "Saves every workflow event as JSON.",
        ),
        (
            "Handles exceptions of outside services to maintain application stability.",
            "Handles exceptions of outside services.",
        ),
        ("Saves every message in Redis to maintain the history of a chat.", None),
        ("Compares three trained models for accuracy.", None),
        ("Scores answers of five different models for quality.", None),
        ("Improves images by removing noise from them.", None),
        ("Resizes photos to improve them.", None),
        ("Accepts files up to 20 MB, supporting PDF and CSV.", None),
        ("Lets users improve their texts and save them.", None),
        ("Checks quality for every file and stores the result.", None),
    ],
)
def test_reasons_at_the_end_are_cut(claim: str, expected: str | None) -> None:
    assert without_reasons(claim) == (expected or claim)


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("Runs complex workflows as a graph.", "Runs workflows as a graph."),
        ("Keeps chats with persistent state management.", "Keeps chats with state management."),
        ("Renders visually appealing pages with React.", "Renders pages with React."),
        ("Builds an advanced search over PDF files.", "Builds a search over PDF files."),
        ("Uses a sophisticated agent for research.", "Uses an agent for research."),
        ("Runs comprehensive, robust tests with pytest.", "Runs tests with pytest."),
        ("Efficiently processes PDF files.", "Processes PDF files."),
        ("Serves a fast and scalable API.", None),
        ("Multiplies complex numbers in C.", None),
        ("Stores documents in Qdrant.", None),
    ],
)
def test_praise_is_cut(claim: str, expected: str | None) -> None:
    assert without_praise(claim) == (expected or claim)


@pytest.mark.parametrize(
    ("claim", "is_empty"),
    [
        ("Implements utility functions to support core application logic and operations.", True),
        ("Utilizes configuration files to manage application settings and parameters.", True),
        ("Executes application logic using Python services.", True),
        ("Defines data structures for input and output of the transcription service.", True),
        ("Stores data in Redis.", False),
        ("Runs 4 tasks.", False),
        ("Checks its types with mypy.", False),
        ("Loads settings from TOML, YAML and JSON files.", False),
        ("Generates subtitle files from audio.", False),
    ],
)
def test_claims_that_fit_any_project_are_returned(make_project, claim: str, is_empty: bool) -> None:
    reason = problem(claim, make_project())
    assert (reason is not None and "fits any project" in reason) is is_empty
