from __future__ import annotations

import hashlib
import json

import pytest
from conftest import BILAL, SARA

from proofapply_verifier import (
    Candidate,
    GitError,
    Limits,
    Reason,
    Repo,
    UnknownTechnologyError,
    Verdict,
    check_technologies,
    check_technology,
)
from proofapply_verifier.technologies import (
    find_technology,
    known_technologies,
    technologies_in,
)

USES_LANGGRAPH = "from langgraph.graph import StateGraph\n\ngraph = StateGraph(dict)\n"


def test_real_use_is_verified_with_a_permanent_link(make_repo) -> None:
    builder = make_repo({"app/main graph.py": USES_LANGGRAPH})
    commit = builder.run("rev-parse", "HEAD")
    result = check_technology(builder.open(), "langgraph")

    assert (result.verdict, result.reason) == (Verdict.VERIFIED, Reason.USED)
    assert result.commit == commit
    (item,) = result.evidence
    assert (item.path, item.line) == ("app/main graph.py", 3)
    assert item.link == f"https://github.com/sara/demo/blob/{commit}/app/main%20graph.py#L3"
    assert item.fingerprint == hashlib.sha256(b"graph = StateGraph(dict)").hexdigest()


def test_readme_and_dependency_list_are_not_proof(make_repo) -> None:
    builder = make_repo(
        {
            "README.md": "# Demo\nA 7-agent system built with LangGraph.\n",
            "requirements.txt": "langgraph==1.3.5\n",
            "main.py": '"""Orchestrated by LangGraph."""\nprint("hello")\n',
        }
    )
    result = check_technology(builder.open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNSUPPORTED, Reason.MENTIONED)
    assert [(place.path, place.line) for place in result.mentions] == [
        ("README.md", 2),
        ("requirements.txt", 1),
    ]


def test_unused_import_is_not_proof(make_repo) -> None:
    builder = make_repo({"main.py": "import langgraph\n"})
    result = check_technology(builder.open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNSUPPORTED, Reason.NOT_USED)


def test_star_import_cannot_be_traced(make_repo) -> None:
    builder = make_repo({"main.py": "from langgraph.graph import *\nStateGraph(dict)\n"})
    result = check_technology(builder.open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.STAR_IMPORT)


def test_part_of_a_package_reached_through_its_parent(make_repo) -> None:
    builder = make_repo({"main.py": "import tensorflow as tf\nmodel = tf.keras.Sequential()\n"})
    result = check_technology(builder.open(), "Keras")
    assert result.evidence[0].symbol == "tensorflow.keras.Sequential"
    builder = make_repo({"main.py": "import tensorflow as tf\nx = tf.constant(1)\n"})
    assert check_technology(builder.open(), "Keras").reason is Reason.NOT_FOUND


def test_nothing_found(make_repo) -> None:
    result = check_technology(make_repo({"main.py": "x = 1\n"}).open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNSUPPORTED, Reason.NOT_FOUND)


@pytest.mark.parametrize(
    "path",
    [
        ".venv/lib/python3.12/site-packages/langgraph/graph.py",
        "backend/venv/x.py",
        "node_modules/tool/x.py",
    ],
)
def test_committed_installed_packages_do_not_count(make_repo, path: str) -> None:
    result = check_technology(make_repo({path: USES_LANGGRAPH}).open(), "LangGraph")
    assert result.verdict is Verdict.UNSUPPORTED


def test_oddly_named_virtual_environment_does_not_count(make_repo) -> None:
    builder = make_repo({"myenv/pyvenv.cfg": "home = /usr\n", "myenv/lib/x.py": USES_LANGGRAPH})
    assert check_technology(builder.open(), "LangGraph").verdict is Verdict.UNSUPPORTED


def test_links_to_other_files_are_not_followed(make_repo) -> None:
    builder = make_repo({"main.py": "x = 1\n"})
    (builder.folder / "link.py").symlink_to("/etc/passwd")
    builder.run("add", "-A")
    builder.run("commit", "-q", "-m", "link")
    assert [file.path for file in builder.open().files()] == ["main.py"]


def test_local_file_with_the_package_name_is_not_proof(make_repo) -> None:
    fake = {"langgraph.py": "def go(): ...\n", "main.py": "import langgraph\nlanggraph.go()\n"}
    result = check_technology(make_repo(fake).open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.SAME_NAME)


def test_wrapper_named_after_the_package_is_fine(make_repo) -> None:
    wrapper = {"services/openai.py": "from openai import OpenAI\nclient = OpenAI()\n"}
    assert check_technology(make_repo(wrapper).open(), "OpenAI SDK").verdict is Verdict.VERIFIED


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("broken.py", "from langgraph.graph import StateGraph\nprint 'python 2'\n"),
        ("notes.ipynb", json.dumps({"cells": [{"source": ["import langgraph\n"]}]})),
    ],
)
def test_never_says_unsupported_about_files_it_could_not_read(
    make_repo, path: str, content: str
) -> None:
    result = check_technology(make_repo({path: content}).open(), "LangGraph")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.UNREAD_FILES)
    assert result.unread == (path,)


def test_unrelated_unread_files_do_not_block_an_answer(make_repo) -> None:
    files = {
        "web/app.ts": 'import x from "react";\nconst name = "@langchain/langgraph";\n',
        "old.py": "print 'python 2'\n",
    }
    assert check_technology(make_repo(files).open(), "LangGraph").verdict is Verdict.UNSUPPORTED


def test_oversized_code_is_reported(make_repo) -> None:
    builder = make_repo({"big.py": USES_LANGGRAPH + "#" * 500})
    repo = Repo.open(builder.folder, limits=Limits(max_file_bytes=100))
    result = check_technology(repo, "LangGraph")
    assert (result.verdict, result.unread) == (Verdict.UNCHECKED, ("big.py",))


def test_too_many_files_is_an_error(make_repo) -> None:
    builder = make_repo({f"{number}.py": "" for number in range(4)})
    with pytest.raises(GitError):
        check_technology(Repo.open(builder.folder, limits=Limits(max_files=3)), "LangGraph")


def test_result_belongs_to_the_pinned_commit(make_repo) -> None:
    builder = make_repo({"main.py": USES_LANGGRAPH})
    old = builder.run("rev-parse", "HEAD")
    builder.commit({"main.py": "x = 1\n"})
    assert check_technology(builder.open(old), "LangGraph").verdict is Verdict.VERIFIED
    assert check_technology(builder.open(), "LangGraph").verdict is Verdict.UNSUPPORTED


def test_uncommitted_changes_are_ignored(make_repo) -> None:
    builder = make_repo({"main.py": "x = 1\n"})
    (builder.folder / "main.py").write_text(USES_LANGGRAPH)
    assert check_technology(builder.open(), "LangGraph").verdict is Verdict.UNSUPPORTED


def test_tools_that_run_without_an_import_are_not_ruled_out(make_repo) -> None:
    files = {"test_x.py": "import pytest\n\ndef test_x():\n    assert True\n"}
    result = check_technology(make_repo(files).open(), "pytest")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.RUNS_WITHOUT_IMPORT)
    assert check_technology(make_repo({"x.py": "x = 1\n"}).open(), "pytest").reason is (
        Reason.NOT_FOUND
    )


def test_use_only_in_tests_is_flagged(make_repo) -> None:
    result = check_technology(make_repo({"tests/test_x.py": USES_LANGGRAPH}).open(), "LangGraph")
    assert result.only_in_tests


def test_unknown_technology_is_an_error_not_a_guess(make_repo) -> None:
    with pytest.raises(UnknownTechnologyError):
        check_technology(make_repo({"main.py": "x = 1\n"}).open(), "Quantum Blockchain")


@pytest.mark.parametrize(
    ("technology", "code"),
    [
        ("FAISS", "from langchain_community.vectorstores import FAISS\nFAISS.load_local('x', e)\n"),
        ("FAISS", "from langchain.vectorstores.faiss import FAISS\nFAISS.from_texts([], e)\n"),
        ("Chroma", "from langchain_chroma import Chroma\nstore = Chroma()\n"),
        ("Pinecone", "from langchain_pinecone import PineconeVectorStore as P\nstore = P()\n"),
    ],
)
def test_vector_stores_used_through_langchain_count(make_repo, technology: str, code: str) -> None:
    result = check_technology(make_repo({"store.py": code}).open(), technology)
    assert (result.verdict, result.reason) == (Verdict.VERIFIED, Reason.USED)
    assert result.evidence[0].line == 2


@pytest.mark.parametrize(
    "code",
    [
        "from langchain_community.vectorstores import Qdrant\nstore = Qdrant()\n",
        "from langchain_community.vectorstores import FAISS\n",
        "from langchain_community.chat_models import ChatOllama\nmodel = ChatOllama()\n",
    ],
)
def test_other_langchain_code_does_not_prove_faiss(make_repo, code: str) -> None:
    result = check_technology(make_repo({"store.py": code}).open(), "FAISS")
    assert result.verdict is Verdict.UNSUPPORTED


def test_wrapper_in_an_unreadable_notebook_is_not_ruled_out(make_repo) -> None:
    broken = '{"cells": ["from langchain_community.vectorstores import FAISS"'
    result = check_technology(make_repo({"store.ipynb": broken}).open(), "FAISS")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.UNREAD_FILES)


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Talks to models with OpenAI's SDK.", ("OpenAI SDK",)),
        ("Counts requests in Redis.", ("Redis client",)),
        ("Uses LangGraph and langchain.", ("LangGraph", "LangChain")),
        # Often names something else, or works behind another package.
        ("Shows how things react, and stores files in PostgreSQL.", ()),
        ("Uses Kafka.", ()),
        ("Creates embeddings with OpenAI.", ()),
    ],
)
def test_technologies_named_in_a_claim(text: str, names: tuple[str, ...]) -> None:
    assert technologies_in(text) == names


LANGGRAPH_JS = 'import { StateGraph } from "@langchain/langgraph";\n'


@pytest.mark.parametrize(
    ("path", "code", "verdict", "reason"),
    [
        ("a.ts", LANGGRAPH_JS + "new StateGraph(X);\n", Verdict.VERIFIED, Reason.USED),
        ("a.ts", LANGGRAPH_JS, Verdict.UNSUPPORTED, Reason.NOT_USED),
        ("a.ts", LANGGRAPH_JS + "export { StateGraph };\n", Verdict.UNCHECKED, Reason.UNCLEAR),
        ("a.js", "await import('@langchain/langgraph/web');\n", Verdict.UNCHECKED, Reason.UNCLEAR),
        ("a.ts", "// " + LANGGRAPH_JS, Verdict.UNSUPPORTED, Reason.NOT_FOUND),
    ],
)
def test_javascript(make_repo, path: str, code: str, verdict: Verdict, reason: Reason) -> None:
    result = check_technology(make_repo({path: code}).open(), "LangGraph")
    assert (result.verdict, result.reason) == (verdict, reason)


def test_use_in_javascript_has_a_link_to_the_line(make_repo) -> None:
    code = LANGGRAPH_JS + "\nconst graph = new StateGraph(State);\n"
    [item] = check_technology(make_repo({"web/a.ts": code}).open(), "LangGraph").evidence
    assert (item.line, item.kind, item.symbol) == (3, "call", "@langchain/langgraph.StateGraph")
    assert item.link and item.link.endswith("/web/a.ts#L3")


ROWS = "int total = 1;\n" * 15


@pytest.mark.parametrize(
    ("technology", "path", "text"),
    [
        ("Kotlin", "app/Main.kt", "val total = 1\n" * 15),
        ("C++", "src/main.cpp", ROWS),
        (
            "cpp",
            "Game.h",
            "class Game {\npublic:\n  std::string a;\n  std::string b;\nprivate:\n};\n",
        ),
        ("C#", "Player.cs", ROWS),
        ("Unity", "Player.cs", "public class Player : MonoBehaviour {}\n"),
        ("JS", "a.jsx", "go();\n" * 15),
        ("Docker", "api/Dockerfile", "FROM python:3.13\nCOPY . .\nCMD run\n"),
        ("Docker Compose", "compose.yaml", "services:\n  db:\n    image: a\n    ports: [1]\n"),
        (
            "GitHub Actions",
            ".github/workflows/a.yml",
            "jobs:\n a:\n  runs-on: x\n  steps:\n  - run: y\n",
        ),
        ("Kubernetes", "k8s/a.yaml", "apiVersion: v1\nkind: Service\n"),
        ("Terraform", "main.tf", 'resource "a" "b" {\n}\nresource "a" "c" {\n}\n'),
        ("SQL", "db/a.sql", "CREATE TABLE a (\n);\nCREATE TABLE b (\n);\nselect 1;\n"),
        ("pgvector", "db/a.sql", "create table a (b vector(384));\n"),
        ("n8n", "flow.json", '"type": "n8n-nodes-base.webhook",\n' * 3),
        ("Tauri", "src/main.rs", "fn main() {\n    tauri::Builder::default();\n}\n"),
        ("MySQL", "src/main/resources/application.yml", "spring:\n  url: jdbc:mysql://db/shop\n"),
        ("Oracle", "db.properties", "db.url=jdbc:oracle:thin:@localhost:1521/XEPDB1\n"),
        ("SQL Server", "Db.java", 'String url = "jdbc:sqlserver://db;encrypt=true";\n'),
        ("MySQL", "conn.php", '<?php\n$conn = new mysqli("localhost", "a", "", "b");\n'),
        ("PostgreSQL", "schema.prisma", 'datasource db {\n  provider = "postgresql"\n}\n'),
        ("PostgreSQL", "a.py", 'engine = create_engine("postgresql+asyncpg://user@db/shop")\n'),
        ("PostgreSQL", "a.go", 'db, err := sql.Open("pgx", address)\n'),
        ("SQL Server", "Program.cs", "options.UseSqlServer(address);\n"),
        ("SQLite", "store.rs", "pub fn open(db: &rusqlite::Connection) {}\n"),
        ("SQLite", "Db.kt", "class Db(c: Context) : SQLiteOpenHelper(c, NAME, null, 1) {}\n"),
        ("Firebase", "Push.kt", "class Push : FirebaseMessagingService() {}\n"),
        ("SFML", "Menu.h", "Menu(RenderWindow& w);\nshow(RenderWindow& w);\nRenderWindow* a;\n"),
        ("WebRTC", "Call.jsx", "const pc = new RTCPeerConnection(servers);\n"),
        ("Spring Security", "A.java", "@EnableWebSecurity\npublic class A {}\n"),
        ("Spring Data JPA", "A.java", "interface A extends JpaRepository<B, Long> {}\n"),
        ("Room", "A.kt", "@Dao\ninterface UserDao\n"),
        ("Volley", "A.kt", "val queue = Volley.newRequestQueue(this)\n"),
        ("JavaFX", "A.java", "public void start(Stage stage) {}\n"),
        (
            "Python",
            "a.ipynb",
            json.dumps(
                {"nbformat": 4, "cells": [{"cell_type": "code", "source": ["x = 1\n"] * 15}]}
            ),
        ),
    ],
)
def test_languages_and_tools_without_an_import(
    make_repo, technology: str, path: str, text: str
) -> None:
    result = check_technology(make_repo({path: text}).open(), technology)
    assert (result.verdict, result.evidence[0].kind) == (Verdict.VERIFIED, "written in this file")


@pytest.mark.parametrize(
    ("technology", "path", "text"),
    [
        ("Kotlin", "Main.kt", "// val total = 1\n" * 15),
        ("Kotlin", "Main.kt", "val total = 1\n"),
        ("C", "main.cpp", ROWS),
        ("Java", "a.js", ROWS),
        ("JavaScript", "static/jquery-3.7.1.js", ROWS),
        ("JavaScript", "app.min.js", ROWS),
        ("JavaScript", "node_modules/a/index.js", ROWS),
        ("JavaScript", "next.config.js", ROWS),
        ("CSS", "static/bootstrap.css", "a { b: c; }\n" * 30),
        ("Docker", "README.md", "FROM a\nCOPY b\nCMD c\n"),
        ("Docker", "Dockerfile", "# FROM a\n# COPY b\n# CMD c\n"),
        ("Kubernetes", "a.yaml", "# kind: Service\n"),
        ("Firebase", "Push.kt", "import com.google.firebase.FirebaseApp\n" * 3),
        ("React", "a.tsx", 'import type { FC } from "react";\nconst a: FC = b;\n'),
        ("MySQL", "application.yml", "spring:\n  # url: jdbc:mysql://db/shop\n"),
        ("MySQL", "Db.java", '// String url = "jdbc:mysql://db/shop";\n'),
        ("PostgreSQL", "a.py", 'url = url.replace("postgres://", "")\n'),
        ("SQLite", "store.rs", "use rusqlite::Connection;\n"),
        ("SQLite", "Db.kt", "import android.database.sqlite.SQLiteDatabase\n"),
        ("Room", "User.java", "@Entity\npublic class User {}\n"),
        ("JavaFX", "App.kt", "class App : Application()\n"),
        ("JavaFX", "App.java", "public class App extends Application {}\n"),
    ],
)
def test_what_does_not_prove_a_language_or_tool(
    make_repo, technology: str, path: str, text: str
) -> None:
    result = check_technology(make_repo({path: text}).open(), technology)
    assert result.verdict is Verdict.UNSUPPORTED


def test_who_wrote_a_language(make_repo) -> None:
    builder = make_repo({"a.kt": "val a = 1\n" * 15})
    builder.commit({"b.py": "a = 1\n"}, email=BILAL)
    results = {
        who: check_technology(builder.open(), "Kotlin", Candidate(frozenset({who})))
        for who in (SARA, BILAL)
    }
    assert results[SARA].verdict is Verdict.VERIFIED
    assert results[BILAL].reason is Reason.OTHER_AUTHOR


def test_many_technologies_at_once_give_the_same_answers(make_repo) -> None:
    files = {"a.py": USES_LANGGRAPH, "b.ts": LANGGRAPH_JS, "main.py": "import flask\n"}
    repo = make_repo(files).open()
    names = known_technologies()
    assert check_technologies(repo, names) == [check_technology(repo, name) for name in names]


def test_every_name_means_one_technology() -> None:
    for name in known_technologies():
        assert find_technology(name).name == name
        assert all(find_technology(other).name == name for other in find_technology(name).aliases)
