from __future__ import annotations

import pytest

from proofapply_verifier import (
    ClaimReason,
    Limits,
    Reason,
    Repo,
    Verdict,
    build_index,
    check_technology,
    verify_claim,
)
from proofapply_verifier.unused import leftovers, unused_files

PACKAGE = '{"dependencies": {"react": "19", "server-only": "1"}}'
WEBSITE = {
    "package.json": PACKAGE,
    "src/index.js": 'import { App } from "./App";\nrender(App);\n',
    "src/App.js": 'import { Menu } from "./Menu";\nexport const App = () => Menu;\n',
    "src/Menu.js": 'import React from "react";\nexport const Menu = React.memo(f);\n',
}


@pytest.mark.parametrize(
    "files",
    [
        {"src/Old.js": "export const Old = 1;\n"},
        {"src/Old.js": 'module.exports = require("./App");\n'},
        # Two leftovers that only load each other.
        {"src/a.js": 'export * from "./b";\n', "src/b.js": 'export * from "./a";\n'},
        # Types vanish when the program is built.
        {"src/Old.ts": "export const old = 1;\n", "src/x.js": 'import type { O } from "./Old";\n'},
        {"src/Old.js": "export const Old = 1;\n", "src/x.js": '// import { Old } from "./Old";\n'},
        # Named like a package, not like a file.
        {"src/react.js": "export const a = 1;\n"},
        {"src/image.jsx": "export default function Image() {}\n"},
    ],
)
def test_script_that_nothing_loads(files: dict[str, str]) -> None:
    expected = {path for path in files if path != "src/x.js"}
    assert unused_files({**WEBSITE, **files}) == expected


@pytest.mark.parametrize(
    "files",
    [
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'import { a } from "@/a";\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'const { a } = require("./a.js");\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'const a = lazy(() => import("./a"));\n'},
        {"src/a/index.ts": "export const a = 1;\n", "src/x.js": 'import * as a from "./a";\n'},
        {"src/a.ts": "export const a = 1;\n", "src/x.js": 'import { a } from "@app/a";\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'new Worker("./a.js");\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'open(join(folder, "a.js"));\n'},
        {"src/a.js": "export const a = 1;\n", "index.html": '<script src="/src/a.js"></script>'},
        {"src/a.js": "export const a = 1;\n", "Dockerfile": 'CMD ["node", "src/a.js"]\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": "for (f of files) require(f);\n"},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'load("./src/**/*.js");\n'},
        {"src/a.test.js": "export const a = 1;\n"},
        {"src/a.js": "document.title = 1;\n"},
        {"app/shop/page.tsx": "export default function Page() {}\n"},
        {"pages/shop.tsx": "export default function Page() {}\n"},
        {"src/routes/+page.ts": "export const load = 1;\n"},
        {"src/hooks.server.ts": "export const handle = 1;\n"},
        {"next.config.mjs": "export default {};\n"},
        {"src/a.js": "export const a = 1;\n", "tool.config.js": 'module.exports = ["./src/a"];\n'},
        {"src/a.js": "export const a = 1;\n", "src/x.js": 'import { a } from "@repo/ui/a";\n'},
        {"src/a.web.js": "export const a = 1;\n", "src/x.js": 'import { a } from "./a";\n'},
        {
            "src/a.js": "export const a = 1;\n",
            "src/x.jsx": 'f("image/*");\nconst b = import("./a");\n/* done */\n',
        },
        {
            "src/a.ts": "export const a = 1;\n",
            "src/x.ts": 'export type B = string\nimport { a } from "./a"\nimport c from "react"\n',
            "src/y.ts": 'import * as x from "./x";\nx.go();\n',
        },
        {"package.json": '{"dependencies": {"expo-router": "4"}}', "app/me.tsx": "export {};\n"},
        {"package.json": '{"dependencies": {"nuxt": "4"}}', "utils/a.ts": "export {};\n"},
        {"lib/package.json": '{"exports": "./a.js"}', "lib/a.js": "export const a = 1;\n"},
    ],
)
def test_script_that_may_be_used(files: dict[str, str]) -> None:
    assert unused_files({**WEBSITE, **files}) == frozenset()


PROGRAM = {
    "main.py": "from app.work import run\n\nrun()\n",
    "app/__init__.py": "",
    "app/work.py": "def run():\n    pass\n",
}


@pytest.mark.parametrize(
    "files",
    [
        {"app/old.py": "def old():\n    pass\n"},
        {"app/old.py": '"""About this."""\n\nimport os\n\nA = 1\n'},
        {"app/old.py": "from .older import a\n", "app/older.py": "a = 1\n"},
    ],
)
def test_program_that_nothing_loads(files: dict[str, str]) -> None:
    assert unused_files({**PROGRAM, **files}) == set(files)


@pytest.mark.parametrize(
    "files",
    [
        {"app/a.py": "a = 1\n", "app/x.py": "from . import a\n\nprint(a)\n"},
        {"app/a.py": "a = 1\n", "x.py": "import app.a\n\nprint(app.a)\n"},
        {"app/a.py": "a = 1\n", "x.py": 'run("app.a:a")\n'},
        {"app/a.py": "a = 1\n", "x.py": "import_module(name)\n"},
        {"app/a.py": "a = 1\n", "x.py": 'bot.load_extension(f"app.{name}")\n'},
        {"app/a.py": "a = 1\n", "x.py": 'st.Page("app/a.py")\n'},
        {"a.py": "a = 1\n", "x.py": 'uvicorn.run("a:app")\n'},
        {"app/a.py": "class Net: ...\n", "model.yaml": "_target_: app.a.Net\n"},
        {"app/a.py": "a = 1\n", "app/__init__.py": '__all__ = ["a"]\n'},
        {"app/a.py": "a = 1\n", "compose.yml": "command: uvicorn app.a:a\n"},
        {"app/a.py": "a = 1\n", "Procfile": "web: python -m app.a\n"},
        {"app/a.py": "a = 1\n", "look.ipynb": '{"cells": [{"source": ["from app import a"]}]}'},
        {"app/a.py": "a = 1\n", "look.ipynb": '{"cells": [{"source": ["%run app/a.py"]}]}'},
        {"app/a.py": 'if __name__ == "__main__":\n    print(1)\n'},
        {"app/a.py": "a = 1\n", "app/broken.py": "def (\n"},
        {"app/a.py": "a = 1\n", "x.py": "from django.db import models\n"},
        {"app/a.py": "a = 1\n", "pyproject.toml": "[build-system]\n"},
        {"tests/helpers.py": "a = 1\n"},
    ],
)
def test_program_that_may_be_used(files: dict[str, str]) -> None:
    assert unused_files({**PROGRAM, **files}) == frozenset()


def test_project_that_starts_in_a_way_we_do_not_know() -> None:
    files = {f"src/{name}.js": f"export const {name} = 1;\n" for name in "abcdef"}
    assert unused_files(files) == frozenset()


def test_file_that_is_too_long_may_load_any_other(make_repo) -> None:
    files = {**WEBSITE, "src/Old.js": "export const Old = 1;\n", "src/big.js": "go();\n" * 200}
    builder = make_repo(files)
    assert leftovers(builder.open()) == {"src/Old.js"}
    small = Repo.open(builder.folder, limits=Limits(max_file_bytes=1000))
    assert leftovers(small) == frozenset()


def test_leftover_does_not_prove_a_technology(make_repo) -> None:
    code = 'import { streamText } from "ai";\nexport const answer = () => streamText({});\n'
    files = {**WEBSITE, "src/answer.js": code}
    result = check_technology(make_repo(files).open(), "Vercel AI SDK")
    assert (result.verdict, result.reason) == (Verdict.REVIEW, Reason.LEFTOVER)
    assert result.evidence[0].unused and result.only_in_tests

    files["src/x.js"] = 'import { answer } from "./answer";\nanswer();\n'
    result = check_technology(make_repo(files).open(), "Vercel AI SDK")
    assert (result.verdict, result.reason) == (Verdict.VERIFIED, Reason.USED)


def test_leftover_does_not_prove_a_claim(make_repo) -> None:
    code = "export function sendMail(user) {\n  mailer.send(user.email, text);\n}\n"
    repo = make_repo({**WEBSITE, "src/mail.js": code}).open()
    index = build_index(repo)
    asked: list[str] = []

    def ask(_: str, message: str) -> str:
        asked.append(message)
        line = next(row for row in message.split("\n") if "mailer.send" in row)
        number, _, quote = line.partition("| ")
        return (
            f'{{"explanation": "a", "evidence": [{{"line": {number}, "quote": "{quote.strip()}"}}],'
            ' "answer": "supported"}'
        )

    result = verify_claim(repo, index, "Sends a mail to the user.", ask)
    assert (result.verdict, result.reason) == (Verdict.REVIEW, ClaimReason.LEFTOVER)
    assert "They never run" in asked[1]
    assert result.evidence[0].unused
