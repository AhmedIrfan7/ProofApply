import base64

import pytest
from conftest import Script

from proofapply.screenshot import MAX_PICTURE_BYTES, MAX_PICTURES, read_screenshots

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20
JPEG = b"\xff\xd8\xff" + b"x" * 20


def lines(*found: str) -> dict[str, object]:
    return {"lines": list(found)}


def test_parts_are_joined_at_the_words_that_both_have() -> None:
    model = Script(
        lines("AI Engineer at Acme", "*", "You will  build APIs with", "FastAPI and SQL", "Expe"),
        lines("APIs with FastAPI and SQL.", "---", "Experience with rate limiting", " ", "Apply"),
    )
    assert read_screenshots([PNG, JPEG], model).split("\n") == [
        "AI Engineer at Acme",
        "You will build APIs with",
        "FastAPI and SQL",
        "Experience with rate limiting",
        "Apply",
    ]
    assert model.messages == ["Picture 1 of 2", "Picture 2 of 2"]
    kinds = [picture.partition(",")[0] for picture in model.pictures]
    assert kinds == ["data:image/png;base64", "data:image/jpeg;base64"]
    assert base64.b64decode(model.pictures[0].partition(",")[2]) == PNG


def test_parts_without_common_words_follow_each_other() -> None:
    model = Script(lines("Benefits", "Python"), lines("Benefits", "Django"))
    assert read_screenshots([PNG, PNG], model) == "Benefits\nPython\nBenefits\nDjango"


@pytest.mark.parametrize(
    ("seen", "meant"),
    [
        ("Al Engineer at OpenAl", "AI Engineer at OpenAI"),
        (
            "Al/ML, GenAl, Al-powered apps and Al agents",
            "AI/ML, GenAI, AI-powered apps and AI agents",
        ),
        ("Bank Al Habib, Al-Futtaim, et al. and Alibaba", None),
    ],
)
def test_ai_is_not_read_as_a_name(seen: str, meant: str | None) -> None:
    assert read_screenshots([PNG], Script(lines(seen))) == (meant or seen)


@pytest.mark.parametrize(
    ("pictures", "problem"),
    [
        ([], "Choose 1 to 8 pictures"),
        ([PNG] * (MAX_PICTURES + 1), "Choose 1 to 8 pictures"),
        ([PNG, b"<svg onload='x()'/>"], "Only PNG and JPEG"),
        ([JPEG + b"x" * MAX_PICTURE_BYTES], "at most 3 MB"),
    ],
)
def test_bad_pictures_never_reach_the_model(pictures: list[bytes], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        read_screenshots(pictures, Script())


def test_picture_of_something_else() -> None:
    with pytest.raises(ValueError, match="could not find a job post"):
        read_screenshots([PNG], Script(lines()))
