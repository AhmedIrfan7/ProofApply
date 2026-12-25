from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from conftest import APP, LIMIT, POST, Script, judge
from proofapply_verifier import Role
from pypdf import PdfReader

from proofapply import cli
from proofapply.application import Application, NotApprovedError
from proofapply.export import LINKEDIN_LIMIT, _cv, _one_page, email, export
from proofapply.flow import NoCommitsError, open_projects, prepare, rewrite
from proofapply.job import Need
from proofapply.ledger import Place, passages
from proofapply.profile import load_profile
from proofapply.write import DraftProject


def script(*claims: str) -> Script:
    ideas = [{"project": "sara/demo", "claim": text, "needs": ["N1"]} for text in claims]
    return Script(
        {
            "title": "Junior AI Engineer",
            "company": "Acme Labs",
            "needs": [
                {
                    "summary": "APIs",
                    "quote": "build APIs with FastAPI",
                    "required": True,
                    "technologies": ["FastAPI"],
                }
            ],
        },
        {
            "claims": [],
            "searches": [{"project": "sara/demo", "words": "limit"}],
            "finished": False,
        },
        {"claims": ideas, "searches": [], "finished": False},
        {"claims": [], "searches": [], "finished": True},
        {
            "projects": [{"project": "sara/demo", "claims": ["C1", "C2"]}],
            "skills": ["FastAPI"],
            "email_claims": ["C1"],
            "opening": "Agents that people can trust are worth building.",
        },
    )


def another(opening: str, *claims: str) -> dict[str, object]:
    """What a model answers when it is asked for another version."""
    chosen = list(claims or ("C1",))
    return {
        "projects": [{"project": "sara/demo", "claims": chosen}],
        "skills": ["FastAPI"],
        "email_claims": chosen[:1],
        "opening": opening,
    }


@pytest.fixture
def application(make_project, profile) -> Application:
    model = script(LIMIT, 'Raises an error with "too many requests" #link("x")[*y*].')
    return prepare(POST, profile, [make_project()], model, judge)


def text_of(pdf: bytes) -> str:
    return " ".join("".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages).split())


def approve_all(application: Application) -> Application:
    for name in application.draft.claim_ids:
        application = application.approve(name)
    return application.approve_opening()


def test_nothing_is_exported_without_approval(application: Application) -> None:
    assert [claim.id for claim in application.undecided] == ["C1", "C2"]
    with pytest.raises(NotApprovedError, match="C1, C2"):
        export(application)
    with pytest.raises(NotApprovedError, match="C2"):
        export(application.approve("C1"))
    claims_only = application.approve("C1").approve("C2")
    with pytest.raises(NotApprovedError, match="start of the email"):
        export(claims_only)
    assert (
        claims_only.waiting_opening in export(claims_only.approve_opening())["email.txt"].decode()
    )
    assert (
        claims_only.waiting_opening
        not in export(claims_only.without_opening())["email.txt"].decode()
    )


def test_approved_application_is_exported(application: Application) -> None:
    files = export(approve_all(application))
    cv = text_of(files["cv.pdf"])
    for text in ("Sara Khan", LIMIT, "FastAPI", "BS Computer Science", "github.com/sara/demo"):
        assert text in cv
    today = date.today()
    assert f"Demo {today:%b %Y} github.com/sara/demo FastAPI" in cv
    assert "Libraries and tools: FastAPI" in cv
    # Text from code or a model is never treated as layout.
    assert '#link("x")[*y*]' in cv
    report = text_of(files["evidence.pdf"])
    assert "MAX_REQUESTS = 10" in report
    assert "The applicant wrote this code" in report
    assert "We did not check them" in report
    email = files["email.txt"].decode()
    assert email.startswith("Subject: Application for Junior AI Engineer: Sara Khan\n")
    assert f"- Demo: {LIMIT}\nhttps://github.com/sara/demo/blob/" in email
    assert "My project Demo limits each user to 10 requests." in files["linkedin.txt"].decode()
    assert len(files["linkedin.txt"].decode()) <= LINKEDIN_LIMIT


def test_email_promises_links_only_if_there_are_some(application: Application) -> None:
    promise = "Each point links to the exact lines of code."
    done = approve_all(application)
    assert promise in email(done)
    claims = [
        claim.model_copy(
            update={"evidence": tuple(p.model_copy(update={"link": None}) for p in claim.evidence)}
        )
        for claim in done.claims
    ]
    assert promise not in email(done.model_copy(update={"claims": tuple(claims)}))


@pytest.mark.parametrize(("lines", "pages"), [(4, 1), (8, 1), (16, 2)])
def test_a_long_cv_gets_smaller_letters(application: Application, lines: int, pages: int) -> None:
    data = _cv(approve_all(application))
    (project,) = data["projects"]
    project["bullets"] = [f"{LIMIT} And again." for _ in range(lines)]
    cv = _one_page("cv.typ", data | {"projects": [project] * 4})
    assert len(PdfReader(BytesIO(cv)).pages) == pages


def test_rejected_claim_disappears_everywhere(application: Application) -> None:
    files = export(application.approve("C2").reject("C1").approve_opening())
    assert LIMIT not in text_of(files["cv.pdf"]) + text_of(files["evidence.pdf"])
    texts = files["email.txt"].decode() + files["linkedin.txt"].decode()
    assert LIMIT.lower() not in texts.lower()


def test_student_hears_what_the_application_does_not_show(make_project, profile) -> None:
    def need(number: int, *technologies: str) -> Need:
        name = f"N{number}"
        return Need(id=name, summary=name, quote="x", required=True, technologies=technologies)

    needs = (need(1), need(2, "redis", "Kafka"), need(3, "FAISS"), need(4))
    app = APP + "\n\nimport redis\n\nstore = redis.Redis()\n"
    application = prepare(POST, profile, [make_project(app__py=app)], script(LIMIT), judge)
    application = application.model_copy(
        update={"job": application.job.model_copy(update={"needs": needs})}
    )
    assert "Redis" in {skill.technology for skill in application.skills}
    assert [need.id for need in application.gaps] == ["N3", "N4"]
    assert [need.id for need in application.reject("C1").gaps] == ["N1", "N3", "N4"]


@pytest.mark.parametrize(
    ("summary", "shown"),
    [
        ("Strong programming skills in Python", True),
        ("Build and train machine learning models with Python and its frameworks", False),
    ],
)
def test_a_language_alone_shows_little(application: Application, summary: str, shown: bool) -> None:
    need = Need(id="N7", summary=summary, quote="x", required=True, technologies=("Python",))
    skill = application.skills[0].model_copy(update={"technology": "Python"})
    job = application.job.model_copy(update={"needs": (need,)})
    (answer,) = application.model_copy(update={"job": job, "skills": (skill,)}).answers
    assert answer.is_shown is shown


@pytest.mark.parametrize(
    ("quote", "missing"),
    [
        ("Bachelor's degree in Computer Science or a related field", False),
        ("BS/MS in Computer Science", False),
        ("Degree in Computer Science, AI or Data Science", False),
        ("Master's degree in Computer Science", True),
        ("MS in Computer Science", True),
        ("PhD in Computer Science", True),
        ("Bachelor's degree in Mechanical Engineering", True),
        ("Latency below 20 ms", True),
        ("Fluent in Urdu", False),
        ("Knowledge of Java", True),
    ],
)
def test_the_students_own_details_answer_a_need(
    application: Application, quote: str, missing: bool
) -> None:
    need = Need(id="N9", summary="Something", quote=quote, required=True, technologies=())
    profile = application.profile.model_copy(update={"other_skills": ("Urdu", "JavaScript")})
    job = application.job.model_copy(update={"needs": (need,)})
    application = application.model_copy(update={"job": job, "profile": profile})
    assert bool(application.gaps) is missing


def test_an_approval_is_only_for_what_was_shown(application: Application, tmp_path: Path) -> None:
    approved = approve_all(application)
    path = tmp_path / "application.json"
    approved.save(path)
    assert Application.load(path) == approved

    path.write_text(path.read_text().replace(LIMIT, "Limits each user to 99 requests."))
    with pytest.raises(NotApprovedError, match="C1"):
        export(Application.load(path))


def test_claims_that_did_not_pass_cannot_be_approved(make_project, profile) -> None:
    model = script("Limits each user to 50 requests.", LIMIT)
    application = prepare(POST, profile, [make_project()], model, judge)
    assert application.draft.claim_ids == ("C2",)
    with pytest.raises(NotApprovedError, match="did not pass"):
        application.approve("C1")


def test_another_version_uses_no_claim_that_was_turned_down(application: Application) -> None:
    before = application.approve("C1").reject("C2").approve_opening()
    opening = "I am interested in how Acme Labs serves its users."
    model = Script(another(opening, "C2", "C1"))
    after = rewrite(before, "Shorter, please", model)
    assert after.draft.claim_ids == ("C1",)
    assert after.undecided == ()  # Approved before, and nothing about it has changed.
    assert after.waiting_opening == opening
    with pytest.raises(NotApprovedError, match="start of the email"):
        export(after)
    (message,) = model.messages
    assert "too many requests" not in message
    assert "what the applicant wants: Shorter, please" in message
    assert f"Opening that was used already: {before.draft.opening}" in message


def test_the_same_opening_is_not_offered_again(application: Application) -> None:
    same = application.draft.opening.upper()
    refused = rewrite(application.without_opening(), "", Script(another(same), {"opening": same}))
    assert refused.draft.opening == ""
    # Without a new one, a sentence that the student approved is better than none.
    kept = rewrite(application.approve_opening(), "", Script(another(same), {"opening": same}))
    assert kept.draft.opening == application.draft.opening
    assert kept.waiting_opening == ""


def test_projects_without_your_commits_are_left_out(make_project, profile) -> None:
    mine, other = make_project(), make_project("bilal/other", email="bilal@example.com")
    application = prepare(POST, profile, [other, mine], script(LIMIT), judge)
    assert application.left_out == ("bilal/other",)
    assert application.draft.claim_ids == ("C1",)
    with pytest.raises(NoCommitsError, match="We found no commits by you"):
        prepare(POST, profile, [other], script(LIMIT), judge)


def test_contributor_is_named_as_one(make_project, profile) -> None:
    project = make_project(app__py=APP)
    application = approve_all(prepare(POST, profile, [project], script(LIMIT), judge))
    claims = tuple(
        claim.model_copy(update={"role": Role.CONTRIBUTED}) for claim in application.claims
    )
    application = approve_all(application.model_copy(update={"claims": claims}))
    files = export(application)
    assert "(Contributor)" in text_of(files["cv.pdf"])
    assert "I contributed to this" in files["email.txt"].decode()
    assert "which I contributed to" in files["linkedin.txt"].decode()


PROFILE = """
name = "Sara Khan"
email = "sara.khan@example.com"
links = ["https://github.com/sara"]
github_login = "sara"
"""


def test_profile_is_checked(tmp_path: Path) -> None:
    path = tmp_path / "me.toml"
    path.write_text(PROFILE)
    assert load_profile(path).github_login == "sara"
    for wrong in (
        PROFILE.replace("https://", "http://"),
        PROFILE.replace("github_login", "github_name"),
        PROFILE.replace('github_login = "sara"', ""),
    ):
        path.write_text(wrong)
        with pytest.raises(ValueError):
            load_profile(path)


@pytest.mark.parametrize("addresses", [[], [f"https://github.com/a/{n}" for n in range(9)]])
def test_number_of_projects_is_limited(addresses: list[str]) -> None:
    with pytest.raises(ValueError, match="Choose 1 to 8"), open_projects(addresses):
        pass


def test_review_and_export_from_the_command_line(
    application: Application, tmp_path: Path, monkeypatch, capsys
) -> None:
    application.save(tmp_path / "application.json")
    assert cli.main(["export", str(tmp_path)]) == 2
    assert "Approve or reject" in capsys.readouterr().err

    answers = iter(["y", "", "y"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert cli.main(["review", str(tmp_path)]) == 0
    assert "MAX_REQUESTS = 10" in capsys.readouterr().out
    assert cli.main(["export", str(tmp_path)]) == 0
    names = {path.name for path in tmp_path.iterdir() if path.is_file()}
    assert names >= {"cv.pdf", "email.txt", "evidence.pdf", "linkedin.txt"}


def test_student_can_add_a_checked_claim_that_was_left_out(application: Application) -> None:
    assert application.spare == ()
    short = application.model_copy(update={"draft": application.draft.without(["C2"])})
    assert [claim.id for claim in short.spare] == ["C2"]
    assert "C2" not in short.answers[0].claims

    added = short.add("C2")
    assert added.spare == ()
    assert [claim.id for claim in added.undecided] == ["C1"]  # Adding a claim approves it.
    assert added.draft.claim_ids == ("C1", "C2")
    assert added.draft.email_claims == ("C1", "C2")
    assert "too many requests" in text_of(export(approve_all(added))["cv.pdf"])

    # What the student has turned down does not come back.
    assert application.reject("C2").spare == ()
    # A project comes back with its claim, and the email has something to say.
    empty = application.model_copy(update={"draft": application.draft.without(["C1", "C2"])})
    again = empty.add("C2").draft
    assert again.projects == (DraftProject(project="sara/demo", claims=("C2",)),)
    assert again.email_claims == ("C2",)


def test_a_claim_that_failed_the_check_cannot_be_added(application: Application) -> None:
    failed = application.claim("C2").model_copy(update={"passed": False})
    claims = (application.claim("C1"), failed)
    changed = application.model_copy(
        update={"claims": claims, "draft": application.draft.without(["C2"])}
    )
    assert changed.spare == ()
    with pytest.raises(NotApprovedError):
        changed.add("C2")


def test_email_uses_other_claims_if_its_own_are_turned_down(application: Application) -> None:
    assert application.draft.email_claims == ("C1",)
    assert application.reject("C1").draft.email_claims == ("C2",)


def test_left_out_claims_can_be_added_from_the_command_line(
    application: Application, tmp_path: Path, monkeypatch, capsys
) -> None:
    draft = application.draft.without(["C2"])
    application.model_copy(update={"draft": draft}).save(tmp_path / "application.json")
    answers = iter(["y", "y", "y", "y"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert cli.main(["review", str(tmp_path)]) == 0
    assert "too many requests" in capsys.readouterr().out
    assert Application.load(tmp_path / "application.json").draft.claim_ids == ("C1", "C2")


def test_lines_that_follow_each_other_become_one_passage() -> None:
    web = "https://github.com/sara/demo/blob/abc/app.py#L"

    def place(line: int, text: str, path: str = "app.py", cell: int | None = None) -> Place:
        link = f"{web}{line}" if cell is None else "https://github.com/x.ipynb?plain=1#L9-L30"
        return Place(path=path, cell=cell, line=line, text=text, link=link)

    found = passages(
        [
            place(9, "        raise ValueError"),
            place(3, "app = FastAPI()"),
            place(8, "    if many:"),
            place(9, "        raise ValueError"),
            place(1, "import torch", "a.ipynb", 2),
            place(2, "x = 1", "a.ipynb", 2),
            place(2, "x = 1", "a.ipynb", 3),
        ]
    )
    assert [(item.where, item.text, item.link) for item in found] == [
        ("app.py, lines 8 to 9", "if many:\n    raise ValueError", f"{web}8-L9"),
        ("app.py, line 3", "app = FastAPI()", f"{web}3"),
        (
            "a.ipynb, cell 2, lines 1 to 2",
            "import torch\nx = 1",
            "https://github.com/x.ipynb?plain=1#L9-L30",
        ),
        ("a.ipynb, cell 3, line 2", "x = 1", "https://github.com/x.ipynb?plain=1#L9-L30"),
    ]
    unlinked = Place(path="a.py", cell=None, line=1, text="x", link=None)
    assert passages([unlinked])[0].link is None
