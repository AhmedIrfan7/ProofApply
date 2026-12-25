import pytest

from proofapply_verifier.counts import counts


def rows(code: str) -> list[str]:
    return code.strip("\n").split("\n")


@pytest.mark.parametrize(
    ("code", "quoted", "found"),
    [
        ('A = "a"\nB = "b"\nC = "c"', {0, 1, 2}, {3}),
        ('graph.add_node("a", a)\ngraph.add_node("b", b)\ngraph.add_edge("a", "b")', {0, 1}, {2}),
        ('<option value="a">A</option>\n<option value="b">B</option>', {0, 1}, {2}),
        ("- a\n- b\n- c\n- d", {0, 1}, {4}),
        ('sizes = ["tiny", "base, small", "large"]', {0}, {3}),
        ('kind: Literal["a", "b"]', {0}, {2}),
        ("[\n  'a',\n  'b',\n  'c'\n]", {1, 2, 3}, {3}),
        # The arguments of a call are not a list of things.
        ("run(first, second, third)", {0}, set()),
        # One quoted line says nothing about its neighbours.
        ('A = "a"\nB = "b"', {0}, set()),
        ("x = 1\ny = 2", {0, 1}, set()),
    ],
)
def test_members_are_counted(code: str, quoted: set[int], found: set[int]) -> None:
    assert counts(rows(code), quoted) == found


def test_all_members_count_and_not_only_the_quoted_ones() -> None:
    assert counts(['A = "a"', 'B = "b"', "", 'C = "c"'], {0, 1}) == {3}


def test_members_over_several_lines() -> None:
    code = """
workflow = [
    Agent(
        name="a",
    ),
    Agent(
        name="b",
    ),
]
other = [
    Agent(name="c"),
]"""
    assert counts(rows(code), {1, 4}) == {2}
