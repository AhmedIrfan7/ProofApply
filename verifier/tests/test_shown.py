"""Words that are only shown to people never count as evidence."""

from __future__ import annotations

import json
import re

import pytest

from proofapply_verifier.comments import strip_comments


def seen(path: str, text: str) -> str:
    """What is left, with every gap as one space."""
    lines = strip_comments(path, text).lines
    assert len(lines) == len(text.split("\n"))
    return "\n".join(re.sub(r"(?<=\S) +", " ", line) for line in lines)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("<h1>7 agents check your paper</h1>", "<h1> </h1>"),
        ("<p>We don't store it. {count} agents</p>", "<p> {count} </p>"),
        ("<p>Hello {name}, 7 agents</p>", "<p> {name} </p>"),
        ("<b>Stage&nbsp;1 &amp; 2 (fast)</b>", "<b> </b>"),
        ("{rows > 0 && <List rows={rows} />}", "{rows > 0 && <List rows={rows} />}"),
        ("{rows > 0 ? <List /> : <None />}", "{rows > 0 ? <List /> : <None />}"),
        ('const [a, set] = useState<Row[]>([]); run<A>("x");', None),
        ("function f(a: Array<A>, b: Array<B>): Map<A, B> { return go(a) }", None),
        ("class Store extends Base<Row> implements Closable { close() {} }", None),
        ("if (a > b) { stop() } else if (b > limit) { go() }", None),
        ("for (let i = 9; i > low; i--) { go(i) }", None),
        ("let a: Array<A>\nlet b: Array<B>", None),
    ],
)
def test_words_on_a_page_are_hidden(line: str, expected: str | None) -> None:
    assert seen("page.tsx", line) == (line if expected is None else expected)


def test_words_of_a_page_can_go_over_several_lines() -> None:
    page = (
        '<p className="a">\n  Paste a job post and get\n  a ranked list.\n</p>\n<Rank by={score} />'
    )
    assert seen("page.jsx", page) == '<p className="a">\n\n\n</p>\n<Rank by={score} />'


def test_html_keeps_its_scripts() -> None:
    page = "<h1>Encrypts files</h1><script>if (a > b) { encrypt(file) }</script><i>All of them</i>"
    expected = "<h1> </h1><script>if (a > b) { encrypt(file) }</script><i> </i>"
    assert seen("page.html", page) == expected
    assert seen("Page.vue", page) == expected


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        (
            "a.ts",
            'x({ icon: A, label: "Explainable for each person" })',
            'x({ icon: A, label: " " })',
        ),
        ("a.ts", 'x({ title: "Export" })', 'x({ title: "Export" })'),
        ("a.ts", "say(\"the title: 'We encrypt every file'\")", None),
        ("a.yml", "description: Encrypts every file twice", "description:"),
        ("a.toml", 'description = "Encrypts every file twice"', 'description = " "'),
        ("a.json", '{"description": "Encrypts every file twice"}', '{"description": " "}'),
        ("a.py", 'st.markdown("**7 agents** run")', 'st.markdown(" ")'),
        ("a.py", 'left.markdown(f"{n} agents run")', 'left.markdown(f"{n} ")'),
        (
            "a.py",
            'add(Paragraph("7 agents run", styles["H1"]))',
            'add(Paragraph(" ", styles["H1"]))',
        ),
        ("a.py", 'report.add_heading("7 agents run", 1)', 'report.add_heading(" ", 1)'),
        ("a.py", 'st.write(data.get("score"), "7 agents")', 'st.write(data.get("score"), " ")'),
        ("a.py", 'st.button("Run 7 agents")', None),
        ("a.py", 'page.write("7 agents")', None),
        (
            "a.py",
            'FastAPI(title="A", description="Runs 7 agents")',
            'FastAPI(title="A", description=" ")',
        ),
        ("a.py", 'x(help=("Runs 7 " "agents"), other="7")', 'x(help=(" " " "), other="7")'),
        ("a.py", 'x(help=say("Runs 7"))', None),
    ],
)
def test_descriptions_are_hidden(path: str, text: str, expected: str | None) -> None:
    assert seen(path, text) == (text if expected is None else expected)


def test_notes_next_to_a_workflow_are_hidden() -> None:
    nodes = [
        {"type": "n8n-nodes-base.stickyNote", "parameters": {"content": "## Two stages\nof AI"}},
        {"type": "n8n-nodes-base.code", "notes": "Ranks them", "parameters": {"jsCode": "sort()"}},
        {"type": "chat", "messages": [{"role": "system", "content": "You rank people."}]},
    ]
    left = seen("flow.json", json.dumps({"nodes": nodes}, indent=1))
    assert "Two stages" not in left
    assert "Ranks them" not in left
    assert "sort()" in left
    assert "You rank people." in left


def test_lines_that_do_nothing() -> None:
    types = """\
interface Row extends Base {
  rank: number;
  tags: { name: string }[];
}
export type State =
  | "open"
  | "done"
const rank = sort(rows);
type Id = string;
save(rank);"""
    assert strip_comments("a.ts", types).text_lines == {1, 2, 3, 4, 5, 6, 7, 9}
    flow = """\
{
  "name": "Rank people",
  "type": "code",
  "links": [{ "node": "Rank people", "type": "main", "index": 0 }],
  "main": [
    [{ "node": "Rank people", "type": "main", "index": 0 }]
  ]
}"""
    assert strip_comments("a.json", flow).text_lines == {2, 6}
    page = 'st.markdown("**7**")\nst.write(rank)\nst.title("x"\n)\nwith left:\n    st.info("7")'
    assert strip_comments("a.py", page).text_lines == {1, 3, 6}


@pytest.mark.parametrize(
    ("path", "line", "idle"),
    [
        ("a.py", 'print("Sends 5 emails")', True),
        ("a.py", 'self.logger.info("Sends 5 emails")', True),
        ("a.py", 'print(f"Sends {send(5)} emails")', False),
        ("a.py", 'print("Sent", send(5))', False),
        ("a.py", 'raise ValueError("At most 5 emails")', False),
        ("a.ts", 'console.log("Sends 5 emails");', True),
        ("a.ts", 'mailer.log("Sends 5 emails");', False),
        ("a.go", 'fmt.Println("Sends 5 emails")', True),
        ("A.java", 'System.out.println("Sends 5 emails");', True),
    ],
)
def test_printed_messages_prove_nothing(path: str, line: str, idle: bool) -> None:
    assert (1 in strip_comments(path, f"{line}\nx = 1").text_lines) is idle


@pytest.mark.parametrize(
    ("path", "line", "idle"),
    [
        ("a.json", '  "claim": "Allows 60 requests per minute by default.",', True),
        ("a.json", '{"claim": "Allows 60 requests per minute by default.", "true": true}', True),
        ("a.json", '  "Encrypts every file twice before the upload",', True),
        ("a.json", '  "text": "=You sort people by\\nhow well they fit.",', True),
        ("a.json", '  "text": "=You sort these people by age: {{ $json.people }}",', False),
        ("a.json", '  "query": "SELECT name FROM people ORDER BY age",', False),
        ("a.json", '  "note": "Allows 60 requests per minute by default.", "limit": 60', False),
        ("a.json", '  "model": "gpt-4o mini",', False),
        ("a.yml", "note: Encrypts every file twice before the upload", True),
        ("a.yml", "  - Encrypts every file twice before the upload", True),
        ("a.toml", 'note = "Encrypts every file twice before the upload"', True),
        ("a.yml", "run: python manage.py migrate then load sample data", False),
        ("a.yml", "image: postgres:18", False),
        ("a.yml", "  - uvicorn app main server start --port 80", False),
    ],
)
def test_sentences_in_data_do_nothing(path: str, line: str, idle: bool) -> None:
    assert (strip_comments(path, line).text_lines == {1}) is idle
