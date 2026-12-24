from conftest import Script
from test_write import claim

from proofapply.job import Job, Need
from proofapply.needs import match_needs

JOB = Job(
    title="AI Engineer",
    company="Acme",
    needs=tuple(
        Need(id=f"N{n}", summary=f"Need {n}", quote="x", required=True, technologies=())
        for n in (1, 2)
    ),
)


def matches(**needs: list[str]) -> Script:
    return Script({"matches": [{"need": need, "claims": ids} for need, ids in needs.items()]})


def test_claims_get_the_needs_that_they_show() -> None:
    model = matches(N1=["C1", "C1", "C2"], N2=["C1"])
    found = match_needs(JOB, [claim("C1"), claim("C2")], model)
    assert [item.needs for item in found] == [("N1", "N2"), ("N1",)]
    assert "N2. Need 2" in model.messages[0]
    assert f"C2: {claim('C2').text}" in model.messages[0]


def test_only_claims_and_needs_that_exist_can_match() -> None:
    claims = [claim("C1"), claim("C2", passed=False)]
    found = match_needs(JOB, claims, matches(N1=["C2", "C7"], N9=["C1"]))
    assert found[0].needs == ()
    assert found[1] == claims[1]


def test_nothing_to_match_asks_nobody() -> None:
    model = Script()
    match_needs(JOB, [claim("C1", passed=False)], model)
    match_needs(JOB.model_copy(update={"needs": ()}), [claim("C1")], model)
    assert model.messages == []
