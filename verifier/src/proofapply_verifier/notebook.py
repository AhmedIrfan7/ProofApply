"""Pulls Python code out of Jupyter notebooks without running them.

Only code cells count. Notes, saved outputs, shell commands and package installs are
not code that the candidate's project runs.
"""

from __future__ import annotations

import ast
import json
import re
import warnings
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field
from json.decoder import scanstring  # type: ignore[attr-defined]
from json.scanner import py_make_scanner  # type: ignore[attr-defined]
from typing import Any

# Cell commands that still run the rest of the cell as Python in the notebook.
_PYTHON_CELL_COMMANDS = {"capture", "prun", "time", "timeit"}
_WRITE_FILE = {"file", "writefile"}
_TEXT_CELLS = {"heading", "html", "markdown", "raw"}
_LINE_COMMAND = re.compile(r"(?P<indent>\s*)(?:[%!?]|[\w.]+\s*=\s*[%!]|[\w.]+\?{1,2}\s*$)")
_TIMED_LINE = re.compile(r"(?P<indent>\s*)%time\s+(?P<code>\S.*)")


class UnreadableNotebookError(ValueError):
    """The file is not a notebook we can understand."""


@dataclass(frozen=True)
class CodeLine:
    text: str
    cell: int | None
    """Position among all cells, counted from 1. None in an ordinary Python file."""
    line: int
    """Position inside the cell, or inside the file when there is no cell."""
    file_line: int


@dataclass
class Notebook:
    """``programs`` holds pieces of code that share names, the notebook itself first."""

    programs: list[list[CodeLine]] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    """Cells that may hold Python but could not be parsed."""
    notes: list[CodeLine] = field(default_factory=list)
    """Everything else that was written by hand, such as text cells and commands."""


class _LocatedText(str):
    """A string that remembers where in the file it starts."""

    position: int


def _scan_located(text: str, position: int, strict: bool = True) -> tuple[str, int]:
    value, end = scanstring(text, position, strict)
    located = _LocatedText(value)
    located.position = position
    return located, end


class _LocatingDecoder(json.JSONDecoder):
    """The standard JSON decoder, except that text values know their position."""

    def __init__(self) -> None:
        super().__init__()
        self.parse_string = _scan_located
        self.scan_once = py_make_scanner(self)


def read_notebook(content: bytes) -> Notebook:
    cells = _load_cells(content, _LocatingDecoder())
    text = content.decode("utf-8-sig")
    line_breaks = [match.start() for match in re.finditer("\n", text)]

    notebook = Notebook()
    main: list[CodeLine] = []
    notebook.programs.append(main)
    for number, cell in enumerate(cells, start=1):
        lines = [
            CodeLine(line, number, index, bisect_right(line_breaks, position) + 1)
            for index, (line, position) in enumerate(_source_lines(cell), start=1)
        ]
        if cell.get("cell_type") in _TEXT_CELLS:
            notebook.notes += lines
            continue
        if cell.get("cell_type") != "code":
            notebook.broken.append("\n".join(line.text for line in lines))
            continue
        command, _, argument = _cell_command(lines).partition(" ")
        if command in _WRITE_FILE and argument.strip().endswith(".py"):
            # The cell writes a Python file, so its code runs on its own.
            _add_code(notebook, [], lines[1:])
        elif command and command not in _PYTHON_CELL_COMMANDS:
            notebook.notes += lines
        else:
            _add_code(notebook, main, lines[1:] if command else lines)
    return notebook


def code_lines(content: bytes) -> Iterator[str]:
    """Every line in every code cell, tidied so that versions can be compared."""
    for cell in _load_cells(content, json.JSONDecoder()):
        if cell.get("cell_type") == "code":
            for line, _ in _source_lines(cell):
                timed = _TIMED_LINE.fullmatch(line)
                yield (timed["code"] if timed else line).strip()


def _load_cells(content: bytes, decoder: json.JSONDecoder) -> list[dict[str, Any]]:
    try:
        data = decoder.decode(content.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:
        raise UnreadableNotebookError("The notebook is not valid JSON") from error
    if not isinstance(data, dict) or not _is_python(data.get("metadata")):
        raise UnreadableNotebookError("Not a Python notebook")
    cells = data.get("cells")
    if cells is None:  # Notebooks before 2015 keep their cells inside worksheets.
        sheets = data.get("worksheets")
        if not isinstance(sheets, list):
            raise UnreadableNotebookError("The notebook has no cells")
        cells = [
            cell
            for sheet in sheets
            if isinstance(sheet, dict) and isinstance(sheet.get("cells"), list)
            for cell in sheet["cells"]
        ]
    if not isinstance(cells, list):
        raise UnreadableNotebookError("The notebook has no cells")
    return [cell for cell in cells if isinstance(cell, dict)]


def _is_python(metadata: object) -> bool:
    """Notebooks that do not name a language are Python in practice."""
    if not isinstance(metadata, dict):
        return True
    for section, key in (("language_info", "name"), ("kernelspec", "language")):
        details = metadata.get(section)
        if isinstance(details, dict) and isinstance(details.get(key), str):
            return "python" in details[key].lower()
    return True


def _source_lines(cell: dict[str, Any]) -> Iterator[tuple[str, int]]:
    """Lines of a cell with the position of the text that holds each one."""
    source = cell.get("source", cell.get("input"))
    parts = source if isinstance(source, list) else [source]
    pending, start = "", 0
    for part in parts:
        if not isinstance(part, str):
            continue
        position = getattr(part, "position", 0)
        first, *rest = part.replace("\r\n", "\n").split("\n")
        if not pending:
            start = position
        pending += first
        for piece in rest:
            yield pending, start
            pending, start = piece, position
    if pending:
        yield pending, start


def _cell_command(lines: list[CodeLine]) -> str:
    first = lines[0].text.strip() if lines else ""
    return first[2:].strip() if first.startswith("%%") else ""


def _add_code(notebook: Notebook, program: list[CodeLine], lines: list[CodeLine]) -> None:
    """Add a cell to a program, or set it aside if it is not valid Python.

    Notebooks often keep a broken cell or two. Those must not hide the others.
    """
    if not _parses(lines):
        commands = [line for line in lines if _LINE_COMMAND.match(line.text)]
        lines = [_without_command(line) for line in lines]
        if not _parses(lines):
            notebook.broken.append("\n".join(line.text for line in lines))
            return
        notebook.notes += commands
    if program is not notebook.programs[0]:
        notebook.programs.append(program)
    program += lines


def _without_command(line: CodeLine) -> CodeLine:
    """Swap a notebook command for a line that does nothing, keeping line numbers."""
    timed = _TIMED_LINE.fullmatch(line.text)
    command = _LINE_COMMAND.match(line.text)
    if timed:
        text = timed["indent"] + timed["code"]
    elif command:
        text = command["indent"] + "pass"
    else:
        return line
    return CodeLine(text, line.cell, line.line, line.file_line)


def _parses(lines: list[CodeLine]) -> bool:
    source = "\n".join(line.text for line in lines)
    if "\r" in source:
        return False  # Python counts this as a line break, so line numbers would lie.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return True
