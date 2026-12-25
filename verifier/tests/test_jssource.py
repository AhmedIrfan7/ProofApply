from __future__ import annotations

import pytest

from proofapply_verifier.jssource import analyse_script

REACT = 'import { useState } from "react";\n'


def look(code: str, path: str = "a.tsx") -> str:
    report = analyse_script(path, code, ("react", "express"))
    if report.uses:
        return ", ".join(f"{use.symbol} {use.kind}" for use in report.uses)
    return "unclear" if report.is_unclear else "unused" if report.has_unused_import else "nothing"


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (REACT + "useState(1);", "react.useState call"),
        (REACT + "useState<string | null>(null);", "react.useState call"),
        ('import { useState as s } from "react";\ns(1);', "react.useState call"),
        ('import React from "react";\nReact.memo(a);', "react call"),
        ('import * as R from "react";\nclass A extends R.Component {}', "react base class"),
        ('import R, { memo } from "react";\nmemo(a);', "react.memo call"),
        ('import {\n  memo, // a note\n} from "react";\nmemo(a);', "react.memo call"),
        ('import { Suspense } from "react";\na = <Suspense>b</Suspense>;', "react.Suspense call"),
        ('const { memo } = require("react");\nmemo(a);', "react.memo call"),
        ('const app = require("express")();\napp.get("/");', "express call"),
        ('import { memo } from "react/web";\nmemo(a);', "react/web.memo call"),
    ],
)
def test_clear_uses(code: str, expected: str) -> None:
    assert look(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (REACT, "unused"),
        ('import type { FC } from "react";\nconst a: FC = b;', "unused"),
        ('import { type FC } from "react";\nconst a: FC = b;', "unused"),
        (REACT + "// useState(1)", "unused"),
        ('// import { memo } from "react";\nmemo(a);', "nothing"),
        ('import { memo } from "reactive";\nmemo(a);', "nothing"),
        ('import { memo } from "./react";\nmemo(a);', "nothing"),
        ('const a = "react";', "nothing"),
    ],
)
def test_no_use(code: str, expected: str) -> None:
    assert look(code) == expected


@pytest.mark.parametrize(
    "code",
    [
        'import "react";',
        'export * from "react";',
        'import { FC } from "react";\nconst a: FC<string> = b;',
        REACT + "function f(useState) { useState(1); }",
        REACT + "const f = (useState) => useState(1);",
        REACT + "const useState = 1;",
        REACT + "const a = `${useState(1)}`;",
        "const code = `" + REACT + "useState(1)`;",
    ],
)
def test_never_guesses(code: str) -> None:
    assert look(code) == "unclear"


def test_a_name_passed_on_counts_only_without_types() -> None:
    code = 'import express from "express";\nstart(express);'
    assert look(code, "a.js") == "express reference"
    assert look(code, "a.ts") == "unclear"


def test_package_that_is_loaded_only_when_it_is_needed() -> None:
    code = 'const L = (await import("leaflet")).default;\nconst map = L.map(node);\n'
    [use] = analyse_script("Map.jsx", code, ["leaflet"]).uses
    assert (use.line, use.symbol) == (2, "leaflet")
