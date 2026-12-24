"""Many students in one database. Most of these tests try to get what is not theirs."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from conftest import LIMIT, POST, SARA, Script, judge
from fastapi.testclient import TestClient
from proofapply_verifier.chat import ChatError
from test_application import another, script

from proofapply.flow import collect
from proofapply.graph import Tools
from proofapply.hosted.accounts import Accounts, LimitError
from proofapply.hosted.database import Database, UnsafeDatabaseError, new_invites, set_up
from proofapply.hosted.github import GitHub, Visitor
from proofapply.hosted.scramble import Scramble
from proofapply.hosted.services import OwnKey
from proofapply.hosted.shelf import RESERVE, HostedShelf, Prices
from proofapply.hosted.web import Settings, create_hosted_app
from proofapply.search import Page
from proofapply.shelf import Work

OWNER = os.environ.get("PROOFAPPLY_TEST_DATABASE", "")
needs_postgres = pytest.mark.skipif(
    not OWNER and "CI" not in os.environ, reason="Set PROOFAPPLY_TEST_DATABASE to an empty Postgres"
)
SITE = "https://proofapply.test"
APP_KEY = "app-key"
SCRAMBLE = Scramble("a secret for tests that is long enough")
PRICES = Prices(1, 10, 1, 10)
TABLES = ("students", "applications", "checkpoints", "checkpoint_blobs", "checkpoint_writes")
NEW = {
    "post": POST,
    "profile": {"name": "Sara Khan", "email": "sara.khan@example.com"},
    "repositories": ["https://github.com/sara/demo"],
}


def visitor(number: int, login: str, *emails: str) -> Visitor:
    return Visitor(number, login, login.title(), emails, (f"https://github.com/{login}/demo",))


@pytest.fixture(scope="module")
def addresses() -> tuple[str, str]:
    """For the owner of the database, and for the app."""
    set_up(OWNER, "test")
    set_up(OWNER, "test")  # Running it again changes nothing.
    parts = urlsplit(OWNER)
    return OWNER, f"postgresql://proofapply_app:test@{parts.hostname}:{parts.port}{parts.path}"


@pytest.fixture
def owner(addresses: tuple[str, str]) -> Iterator[psycopg.Connection]:
    with psycopg.connect(addresses[0], autocommit=True) as connection:
        connection.execute(
            "TRUNCATE students, days, sessions, invites, applications, searches, checkpoints,"
            " checkpoint_blobs, checkpoint_writes"
        )
        connection.execute("UPDATE purse SET spent = 0, most = 10000000")
        yield connection


@pytest.fixture
def database(owner: psycopg.Connection, addresses: tuple[str, str]) -> Iterator[Database]:
    database = Database(addresses[1])
    database.open()
    yield database
    database.close()


class FakeGitHub:
    """Speaks like GitHub, and only gives a token to whoever started the sign-in."""

    def __init__(self) -> None:
        self.visitor = visitor(7, "sara", SARA)
        self.challenge = ""
        self.given_back: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                reply = fake.reply(self.command, self.path, body, dict(self.headers))
                self.send_response(200 if reply is not None else 404)
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

            do_GET = do_POST = do_DELETE = answer

            def log_message(self, *_: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, method: str, path: str, body: Any, headers: dict[str, str]) -> Any:
        if path == "/login/oauth/access_token":
            digest = hashlib.sha256(body["code_verifier"].encode()).digest()
            right = base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
            right = right and body["code"] == "right" and body["client_secret"] == APP_KEY
            return {"access_token": "token"} if right else {"error": "bad_verification_code"}
        if method == "DELETE":
            self.given_back.append(body["access_token"])
            return {}
        assert headers["Authorization"] == "Bearer token"
        who = self.visitor
        if path == "/user":
            return {"id": who.github_id, "login": who.login, "name": who.name}
        if path == "/user/emails":
            addresses = [{"email": email, "verified": True} for email in who.emails]
            return [*addresses, {"email": "not-mine@example.com", "verified": False}]
        if path.startswith(f"/users/{who.login}/repos"):
            shared = {"private": False, "size": 5}
            return [
                *({"html_url": address, **shared} for address in who.repositories),
                {"html_url": "https://github.com/sara/secret", "private": True, "size": 5},
                {"html_url": "javascript:alert(1)", **shared},
            ]
        return None


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    yield fake
    fake.server.shutdown()


class Counting:
    """A model that also says how many tokens it used."""

    def __init__(self, model: Any) -> None:
        self.model, self.tokens_in, self.tokens_out = model, 0, 0

    def __call__(self, *question: Any, **options: Any) -> Any:
        self.tokens_in += 1000
        self.tokens_out += 100
        return self.model(*question, **options)


Browser = Callable[[], TestClient]


@pytest.fixture
def make_app(
    database: Database, addresses: tuple[str, str], github: FakeGitHub, make_project
) -> Callable[..., Browser]:
    """An app whose AI model has prepared answers. Every call of the result is a new browser."""
    project = make_project()

    def look(job: Any, profile: Any, _: object, *rest: Any) -> Any:
        return collect(job, profile, [project], *rest)

    def make(model: Any = None, search: Any = None) -> Browser:
        settings = Settings(
            SITE,
            addresses[1],
            SCRAMBLE,
            GitHub("app-id", APP_KEY, github.url, github.url),
            lambda tell: Tools(
                Counting(model or Script()), Counting(judge), tell, collect=look, search=search
            ),
            PRICES,
        )
        app = create_hosted_app(settings)
        return lambda: TestClient(
            app, base_url=SITE, headers={"Origin": SITE}, follow_redirects=False
        )

    return make


def sign_in(client: TestClient, github: FakeGitHub, who: Visitor | None = None) -> TestClient:
    github.visitor = who or github.visitor
    there = client.get("/api/sign-in")
    question = parse_qs(urlsplit(there.headers["location"]).query)
    github.challenge = question["code_challenge"][0]
    back = client.get("/api/signed-in", params={"code": "right", "state": question["state"][0]})
    assert back.headers["location"] == "/"
    return client


def wait(client: TestClient, name: str) -> dict[str, Any]:
    for _ in range(300):
        view: dict[str, Any] = client.get(f"/api/applications/{name}").json()
        if view["status"] != "working":
            return view
        time.sleep(0.05)
    raise AssertionError("The work never ended")


def free(client: TestClient) -> int | None:
    left: int | None = client.get("/api/me").json()["free"]
    return left


def spent(owner: psycopg.Connection) -> int:
    row = owner.execute("SELECT spent FROM purse").fetchone()
    assert row
    return int(row[0])


pytestmark = needs_postgres


def test_a_student_makes_a_whole_application(make_app, github, owner, addresses) -> None:
    client = sign_in(make_app(script(LIMIT))(), github)
    assert client.get("/api/me").json() == {
        "hosted": True,
        "services": ["OpenAI", "Anthropic", "Google Gemini", "OpenRouter", "Groq"],
        "login": "sara",
        "name": "Sara",
        "emails": [SARA],
        "repositories": ["https://github.com/sara/demo"],
        "free": None,
    }
    assert github.given_back == ["token"]

    refused = client.post("/api/applications", json=NEW)
    assert refused.status_code == 403
    assert "no free applications left" in refused.json()["detail"]
    assert client.get("/api/applications").json() == []

    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    assert client.post("/api/invite", json={"code": "wrong"}).status_code == 403
    assert client.post("/api/invite", json={"code": f" {code.upper()} "}).status_code == 204
    assert free(client) == 3

    name = client.post("/api/applications", json=NEW).json()["id"]
    assert free(client) == 2  # Before any model has answered.
    assert wait(client, name)["status"] == "confirm needs"
    client.post(f"/api/applications/{name}/needs", json={"keep": ["N1"]})
    view = wait(client, name)
    assert [claim["text"] for claim in view["claims"]] == [LIMIT]
    client.post(
        f"/api/applications/{name}/claims", json={"claims": {"C1": True}, "keep_opening": True}
    )
    assert wait(client, name)["status"] == "ready"
    cv = client.get(f"/api/applications/{name}/files/cv.pdf")
    assert cv.content.startswith(b"%PDF")
    assert free(client) == 2
    # Only what was used is still taken: 1 cent for 1,000 tokens in and 100 out is 2,000.
    assert 0 < spent(owner) < 50_000
    assert spent(owner) % 2_000 == 0


def test_nobody_reaches_the_work_of_another_student(make_app, github, addresses) -> None:
    browser = make_app(script(LIMIT))
    sara = sign_in(browser(), github)
    code, other = new_invites(addresses[0], 2, SCRAMBLE.invite)
    sara.post("/api/invite", json={"code": code})
    name = sara.post("/api/applications", json=NEW).json()["id"]
    wait(sara, name)

    bilal = sign_in(browser(), github, visitor(8, "bilal", "bilal@example.com"))
    bilal.post("/api/invite", json={"code": other})
    place = f"/api/applications/{name}"
    assert bilal.get("/api/applications").json() == []
    assert bilal.get("/api/details").json() is None
    for answer in (
        bilal.get(place),
        bilal.get(f"{place}/files/cv.pdf"),
        bilal.post(f"{place}/needs", json={"keep": ["N1"]}),
        bilal.post(f"{place}/claims", json={"claims": {"C1": True}}),
        bilal.post(f"{place}/retry"),
        bilal.post(f"{place}/rewrite", json={"wish": ""}),
        bilal.post(f"{place}/stage", json={"stage": "offer"}),
        bilal.delete(place),
    ):
        assert answer.status_code == 404
    assert wait(sara, name)["status"] == "confirm needs"
    assert sara.get("/api/applications").json()[0]["stage"] == "draft"


def test_the_database_itself_hides_other_students(database, make_app, github, addresses) -> None:
    """Even if our own code asked for everything, it would not get it."""
    client = sign_in(make_app(script())(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    name = client.post("/api/applications", json=NEW).json()["id"]
    wait(client, name)
    sara, bilal = SCRAMBLE.student(7), SCRAMBLE.student(8)
    with database.lend(sara) as connection:
        for table in TABLES:
            assert connection.execute(f"SELECT * FROM {table}").fetchall(), table  # noqa: S608
    for who in (bilal, None):
        with database.lend(who) as connection:
            for table in TABLES:
                assert not connection.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608
                assert not connection.execute(f"DELETE FROM {table}").rowcount  # noqa: S608
    for change in (
        "INSERT INTO applications (id, student, stage, own_key) VALUES ('x', %s, 'draft', true)",
        "INSERT INTO students (id, login, name, emails, repositories)"
        " VALUES (%s, 'x', 'x', '{}', '{}')",
    ):
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"),
            database.lend(bilal) as connection,
        ):
            connection.execute(change, (sara,))


@pytest.mark.parametrize(
    "change",
    [
        "INSERT INTO invites (code) VALUES ('x')",
        "DELETE FROM invites",
        "UPDATE purse SET most = 999999999",
        "DELETE FROM purse",
        "ALTER TABLE students DISABLE ROW LEVEL SECURITY",
        "DROP POLICY own_rows ON students",
        "SELECT * FROM checkpoint_migrations",
    ],
)
def test_the_app_cannot_change_its_own_limits(database, change) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.lend() as connection:
        connection.execute(change)


def test_the_app_refuses_a_user_that_sees_everything(owner) -> None:
    with pytest.raises(UnsafeDatabaseError, match="proofapply_app"):
        Database(OWNER).open()


def test_many_clicks_at_once_get_no_more_than_three(database, owner, addresses) -> None:
    accounts = Accounts(database, SCRAMBLE)
    accounts.sign_in(visitor(7, "sara"))
    student = SCRAMBLE.student(7)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    accounts.use_invite(student, code)

    def click(number: int) -> bool:
        shelf = HostedShelf(database, student, PRICES, own_key=False)
        shelf.add(str(number))
        try:
            shelf.begin(str(number), Work.APPLICATION)
        except LimitError:
            return False
        return True

    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(click, range(12))) == 3
    assert accounts.student(student).free == 0
    assert spent(owner) == 3 * RESERVE


def test_one_code_is_for_one_student(database, addresses) -> None:
    accounts = Accounts(database, SCRAMBLE)
    first, second = new_invites(addresses[0], 2, SCRAMBLE.invite)
    for number, login in ((7, "sara"), (8, "bilal")):
        accounts.sign_in(visitor(number, login))
    sara, bilal = SCRAMBLE.student(7), SCRAMBLE.student(8)
    accounts.use_invite(sara, first)
    with pytest.raises(LimitError, match="used it already"):
        accounts.use_invite(bilal, first)
    with pytest.raises(LimitError, match="Each student gets one"):
        accounts.use_invite(sara, second)
    accounts.use_invite(bilal, second)


def test_there_are_never_more_than_40_codes(owner, addresses) -> None:
    codes = new_invites(addresses[0], 40, SCRAMBLE.invite)
    assert len(set(codes)) == 40
    with pytest.raises(ValueError, match="40 is the most"):
        new_invites(addresses[0], 1, SCRAMBLE.invite)
    stored = owner.execute("SELECT code FROM invites").fetchall()
    assert not {code.encode() for code in codes} & {bytes(row[0]) for row in stored}


def test_deleting_everything_leaves_only_the_used_applications(
    make_app, github, owner, addresses
) -> None:
    browser = make_app(script())
    client = sign_in(browser(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    wait(client, client.post("/api/applications", json=NEW).json()["id"])
    assert client.delete("/api/me").status_code == 204
    for table in (*TABLES, "sessions"):
        assert not owner.execute(f"SELECT * FROM {table}").fetchall(), table  # noqa: S608
    everything = str(owner.execute("SELECT * FROM invites").fetchall())
    assert "sara" not in everything
    assert client.get("/api/applications").status_code == 401

    # Coming back does not bring 3 new ones.
    assert free(sign_in(browser(), github)) == 2


def test_the_database_deletes_the_work_of_a_deleted_student(
    make_app, github, owner, addresses
) -> None:
    client = sign_in(make_app(script())(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    wait(client, client.post("/api/applications", json=NEW).json()["id"])
    assert owner.execute("SELECT * FROM checkpoints").fetchall()
    owner.execute("DELETE FROM students WHERE login = 'sara'")
    for table in (*TABLES, "sessions"):
        assert not owner.execute(f"SELECT * FROM {table}").fetchall(), table  # noqa: S608


def test_failures_give_the_application_back(make_app, github, owner, addresses) -> None:
    model = script(LIMIT)

    class Moody:
        broken = True

        def __call__(self, *question: Any, **options: Any) -> Any:
            if self.broken:
                raise ChatError("The model's server answered with error 500")
            return model(*question, **options)

    moody = Moody()
    client = sign_in(make_app(moody)(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    name = client.post("/api/applications", json=NEW).json()["id"]
    assert wait(client, name)["status"] == "failed"
    assert free(client) == 3
    assert spent(owner) == 2_000  # The question that failed was still paid for.

    moody.broken = False
    client.post(f"/api/applications/{name}/retry")
    assert wait(client, name)["status"] == "confirm needs"
    assert free(client) == 2


def test_each_free_application_has_two_rewrites(make_app, github, owner, addresses) -> None:
    model = script(LIMIT)

    class Moody:
        broken = False

        def __call__(self, *question: Any, **options: Any) -> Any:
            if self.broken:
                raise ChatError("The model's server answered with error 500")
            return model(*question, **options)

    moody = Moody()
    client = sign_in(make_app(moody)(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    name = client.post("/api/applications", json=NEW).json()["id"]
    place = f"/api/applications/{name}"
    wait(client, name)
    client.post(f"{place}/needs", json={"keep": ["N1"]})
    first = wait(client, name)
    assert first["rewrites_left"] == 2

    moody.broken = True
    client.post(f"{place}/rewrite", json={"wish": ""})
    failed = wait(client, name)
    assert "could not write another version" in failed["progress"]
    assert failed["draft"] == first["draft"]
    assert failed["rewrites_left"] == 2  # What did not work costs nothing.

    moody.broken = False
    for left, helped in ((1, "patients"), (0, "nurses")):
        model.answers.append(another(f"I am interested in how Acme Labs helps {helped}."))
        assert client.post(f"{place}/rewrite", json={"wish": "Shorter"}).status_code == 202
        view = wait(client, name)
        assert (view["status"], view["rewrites_left"]) == ("review claims", left)
        assert view["can_rewrite"] is (left > 0)
    refused = client.post(f"{place}/rewrite", json={"wish": ""})
    assert refused.status_code == 403
    assert "used both rewrites" in refused.json()["detail"]
    assert free(client) == 2
    reserved = owner.execute("SELECT reserved FROM applications").fetchall()
    assert [row[0] for row in reserved] == [0]


def test_the_database_refuses_a_third_rewrite(database, addresses) -> None:
    accounts = Accounts(database, SCRAMBLE)
    accounts.sign_in(visitor(7, "sara"))
    student = SCRAMBLE.student(7)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    accounts.use_invite(student, code)
    HostedShelf(database, student, PRICES, own_key=False).add("x")

    def click(_: int) -> bool:
        try:
            HostedShelf(database, student, PRICES, own_key=False).begin("x", Work.REWRITE)
        except LimitError:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(click, range(8))) == 2
    with (
        pytest.raises(psycopg.errors.CheckViolation),
        database.lend(student) as connection,
    ):
        connection.execute("UPDATE applications SET rewrites = 3")


def test_free_use_stops_when_the_money_is_used_up(make_app, github, owner, addresses) -> None:
    owner.execute("UPDATE purse SET spent = most - %s", (RESERVE - 1,))
    client = sign_in(make_app()(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    refused = client.post("/api/applications", json=NEW)
    assert refused.status_code == 403
    assert "money for free applications is used up" in refused.json()["detail"]
    assert free(client) == 3


def test_own_key_costs_nothing_and_is_never_saved(
    make_app, github, owner, monkeypatch, caplog
) -> None:
    key = "sk-the-students-own-key"
    seen: list[OwnKey] = []

    def models(self: OwnKey) -> tuple[Any, Any]:
        seen.append(self)
        return Counting(model), Counting(judge)

    model = script(LIMIT)
    monkeypatch.setattr(OwnKey, "models", models)
    client = sign_in(make_app()(), github)
    own = {"X-Own-Key": key, "X-Model": "gpt-6-luna", "X-Service": "OpenAI"}
    name = client.post("/api/applications", json=NEW, headers=own).json()["id"]
    assert wait(client, name)["status"] == "confirm needs"

    # We never go on with our key when the student started with theirs.
    needs = {"keep": ["N1"]}
    refused = client.post(f"/api/applications/{name}/needs", json=needs)
    assert "Enter it again" in refused.json()["detail"]
    client.post(f"/api/applications/{name}/needs", json=needs, headers=own)
    assert wait(client, name)["status"] == "review claims"

    assert seen[0].url == "https://api.openai.com/v1"
    assert key not in repr(seen) + caplog.text
    assert spent(owner) == 0
    for table in (*TABLES, "sessions", "invites", "searches"):
        rows = owner.execute(f"SELECT t::text FROM {table} t").fetchall()  # noqa: S608
        assert key not in str(rows)
        assert key.encode().hex() not in str(rows)


@pytest.mark.parametrize(
    ("headers", "message"),
    [
        ({"X-Service": "http://169.254.169.254"}, "Choose one of the AI services"),
        ({"X-Model": "a b"}, "name of a model"),
        ({"X-Own-Key": "short"}, "does not look like an API key"),
    ],
)
def test_strange_own_keys_are_refused(make_app, github, headers, message) -> None:
    client = sign_in(make_app()(), github)
    own = {"X-Own-Key": "sk-1234567890", "X-Model": "x", "X-Service": "OpenAI"} | headers
    refused = client.post("/api/applications", json=NEW, headers=own)
    assert refused.status_code == 422
    assert message in refused.json()["detail"]


def test_github_decides_whose_commits_count(make_app, github, addresses) -> None:
    """Bilal types Sara's addresses, but GitHub says that they are not his."""
    client = sign_in(make_app(script(LIMIT))(), github, visitor(8, "bilal", "b@example.com"))
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    lie = {"commit_emails": [SARA], "github_login": "sara"}
    new = NEW | {"profile": NEW["profile"] | lie}  # type: ignore[operator]
    name = client.post("/api/applications", json=new).json()["id"]
    wait(client, name)
    client.post(f"/api/applications/{name}/needs", json={"keep": ["N1"]})
    view = wait(client, name)
    assert view["status"] == "failed"
    assert "no commits by you" in view["progress"]


def test_sign_in_has_to_start_and_end_in_the_same_browser(make_app, github) -> None:
    browser = make_app()
    client = browser()
    question = parse_qs(urlsplit(client.get("/api/sign-in").headers["location"]).query)
    github.challenge = question["code_challenge"][0]
    answer = {"code": "right", "state": question["state"][0]}
    for other in (browser().get("/api/signed-in", params=answer), client.get("/api/signed-in")):
        assert other.headers["location"] == "/#sign-in-failed"
        assert "session" not in str(other.headers.get("set-cookie"))
    cookie = client.get("/api/signed-in", params=answer).headers["set-cookie"]
    assert re.search(r"__Host-session=[\w-]{43}; HttpOnly; Max-Age=604800; Path=/;", cookie)
    assert "SameSite=lax; Secure" in cookie


def test_wrong_code_from_github_signs_nobody_in(make_app, github) -> None:
    client = make_app()()
    question = parse_qs(urlsplit(client.get("/api/sign-in").headers["location"]).query)
    answer = client.get("/api/signed-in", params={"code": "no", "state": question["state"][0]})
    assert answer.headers["location"] == "/#sign-in-failed"
    assert client.get("/api/me").json()["login"] is None


def test_signing_out_ends_the_session_on_the_server(make_app, github, owner) -> None:
    client = sign_in(make_app()(), github)
    token = client.cookies["__Host-session"]
    assert token.encode().hex() not in str(owner.execute("SELECT * FROM sessions").fetchall())
    client.post("/api/sign-out")
    client.cookies.set("__Host-session", token, domain="proofapply.test")
    assert client.get("/api/applications").status_code == 401

    sign_in(client, github)
    owner.execute("UPDATE sessions SET expires = now()")
    assert client.get("/api/applications").status_code == 401


@pytest.mark.parametrize("origin", [None, "https://evil.test", "http://proofapply.test"])
def test_changes_only_come_from_our_own_pages(make_app, github, origin) -> None:
    client = sign_in(make_app()(), github)
    client.headers.pop("Origin")
    headers = {"Origin": origin} if origin else {}
    assert client.delete("/api/me", headers=headers).status_code == 403
    assert client.get("/api/me").json()["login"] == "sara"


def test_a_hidden_character_does_not_break_the_database(make_app, github, addresses) -> None:
    client = sign_in(make_app(script())(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    answer = client.post("/api/applications", json=NEW | {"post": f"\0{POST}"})
    assert answer.status_code == 201
    assert wait(client, answer.json()["id"])["status"] == "confirm needs"


def test_one_application_at_a_time(make_app, github, addresses) -> None:
    go = threading.Event()
    model = script(LIMIT)

    def slow(*question: Any, **options: Any) -> Any:
        go.wait(10)
        return model(*question, **options)

    client = sign_in(make_app(slow)(), github)
    (code,) = new_invites(addresses[0], 1, SCRAMBLE.invite)
    client.post("/api/invite", json={"code": code})
    name = client.post("/api/applications", json=NEW).json()["id"]
    second = client.post("/api/applications", json=NEW)
    assert second.status_code == 409
    assert "other application" in second.json()["detail"]
    assert free(client) == 2
    go.set()
    wait(client, name)


def test_a_day_has_a_limit(database, addresses) -> None:
    accounts = Accounts(database, SCRAMBLE)
    accounts.sign_in(visitor(7, "sara"))
    shelf = HostedShelf(database, SCRAMBLE.student(7), PRICES, own_key=True)
    shelf.begin_pictures(8)
    shelf.begin_pictures(16)
    with pytest.raises(LimitError, match="enough for one day"):
        shelf.begin_pictures(1)

    # A new account on the same day does not help.
    accounts.delete(SCRAMBLE.student(7))
    accounts.sign_in(visitor(7, "sara"))
    with pytest.raises(LimitError, match="enough for one day"):
        shelf.begin_pictures(1)
    for _ in range(20):
        shelf.begin("x", Work.APPLICATION)
    with pytest.raises(LimitError, match="enough for one day"):
        shelf.begin("x", Work.APPLICATION)
    with psycopg.connect(OWNER, autocommit=True) as connection:
        connection.execute("UPDATE days SET today = today - 1")
    shelf.begin("x", Work.APPLICATION)
    shelf.begin_pictures(24)


def test_searches_are_shared_but_do_not_say_who_asked(database, owner) -> None:
    asked = []

    def search(query: str) -> list[Page]:
        asked.append(query)
        return [Page(url="https://acme.test", title="Acme", text="Makes tools", date=None)]

    for number in (7, 8):
        shelf = HostedShelf(database, SCRAMBLE.student(number), PRICES, own_key=False)
        assert shelf.through(search)("Acme  LABS")[0].title == "Acme"
    assert asked == ["acme labs"]
    owner.execute("UPDATE searches SET saved = saved - interval '31 days'")
    shelf.through(search)("acme labs")
    assert len(asked) == 2
