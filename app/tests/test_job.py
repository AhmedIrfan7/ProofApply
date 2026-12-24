import pytest
from conftest import POST, Script

from proofapply.job import MAX_POST, read_job


def need(quote: str, *technologies: str, summary: str = "A need") -> dict[str, object]:
    return {
        "summary": summary,
        "quote": quote,
        "required": True,
        "technologies": list(technologies),
    }


def test_job_is_read() -> None:
    reply = {
        "title": "Junior AI Engineer",
        "company": "Acme Labs",
        "needs": [need("build  APIs with fastapi", "FastAPI"), need("agents with LangGraph")],
    }
    job = read_job(POST, Script(reply))
    assert (job.title, job.company) == ("Junior AI Engineer", "Acme Labs")
    assert [item.id for item in job.needs] == ["N1", "N2"]
    assert job.checkable_technologies == ("FastAPI",)


def test_words_that_are_not_in_the_post_are_dropped() -> None:
    reply = {
        "title": "Head of AI",
        "company": "Other Company",
        "needs": [
            need("10 years of Kafka", "Kafka"),
            need("agents with LangGraph", "LangGraph", "Kubernetes"),
            need("Agents with LangGraph."),
            need(" . "),
        ],
    }
    job = read_job(POST, Script(reply))
    assert (job.title, job.company) == ("", "")
    assert [item.technologies for item in job.needs] == [("LangGraph",)]


@pytest.mark.parametrize("post", ["", "  \n", "x" * (MAX_POST + 1)])
def test_post_length_is_limited(post: str) -> None:
    with pytest.raises(ValueError, match="A job post needs"):
        read_job(post, Script())
