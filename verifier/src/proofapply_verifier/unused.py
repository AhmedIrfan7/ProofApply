"""Finds leftover files: code that no other file loads and that nothing can start.

Templates and AI tools leave such files behind. What they contain never runs, so it does not
show what the program does. We only name a file if we are sure, so every doubt counts as used.
"""

from __future__ import annotations

import ast
import json
import re
import warnings
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import lru_cache
from pathlib import PurePosixPath

from .files import CODE, JAVASCRIPT, NOTEBOOK, PYTHON, is_generated, is_test, own_files, suffix
from .gitrepo import Repo

# Not the start of a comment: "image/*", "src/**/*.js" and "https://".
_COMMENT = re.compile(r"(?<![\w\"'`*.])/\*.*?\*/|(?<![:\"'`\\])//[^\n]*", re.DOTALL)
_NAMED = r"""["'`]([^"'`\n$]+)["'`]"""
_LOADED = re.compile(
    rf"""\b(?:from|import|require|mock|resolve|URL|Worker|add|register)\b\s*\(?\s*{_NAMED}"""
)
# Types vanish when the program is built, so they load nothing.
_TYPES_ONLY = re.compile(
    r"\b(?:import|export)\s+type\s*(?:\{[^{}]*\}|\*(?:\s*as\s+\w+)?|\w+)\s*from\s*[\"'`][^\"'`\n]+[\"'`]"
)
# These load files whose names are only known when the program runs.
_LOADED_BY_RULE = re.compile(
    r"\b(?:require|import)\s*\(\s*(?![\s\"'])[^)]|\bimport\.meta\.glob|\brequire\.context\b"
    r"|[\"'`][^\"'`\n]*\*[^\"'`\n]*[.{](?:js|ts)\b"
)
_FINDS_SCRIPTS = {
    *("nuxt", "nuxt3", "unplugin-auto-import", "unplugin-vue-components", "unplugin-vue-router"),
    *("vite-plugin-pages", "@adonisjs/core", "@docusaurus/core", "@medusajs/medusa", "egg"),
    *("@redwoodjs/core", "sails", "@strapi/strapi", "umi", "@umijs/max"),
}
"""Packages that load every file in some folders."""
_FILE_NAME = re.compile(r"[\"'`/]([\w$.-]+\.(?:[cm]?[jt]s|[jt]sx|vue|svelte))[\"'`]")
_EXPORTS = re.compile(r"^\s*(?:export\b|module\.exports\b|exports\.)", re.MULTILINE)

# Files that a framework, a browser or a person starts by their name or folder.
_STARTS = re.compile(
    r"^(index|main|app|service-?worker|sw|cli|middleware|proxy|instrumentation|hooks|manage|run|wsgi"
    r"|asgi|conftest|noxfile|gunicorn|__init__|__main__)([._-].*)?$"
)
# The same, but a file deep inside the project that others load is only a part of them.
_MAY_START = re.compile(
    r"^(server|client|worker|setup|preload|background|content|popup|settings|config|tasks)"
    r"([._-].*)?$"
)
_DEEP = 3
_STARTS_FOLDERS = {
    *("__mocks__", "api", "commands", "cron", "cypress", "dags", "e2e", "emails", "events"),
    *("functions", "jobs", "lambdas", "layouts", "migrations", "netlify", "pages", "params"),
    *("plugins", "public", "routes", "seeders", "seeds", "static", "stories", "supabase"),
    *("tasks", "versions"),
}
_NEXT_FILES = re.compile(
    r"^(apple-icon|default|error|forbidden|global-error|icon|layout|loading|manifest|not-found"
    r"|opengraph-image|page|robots|root|route|sitemap|template|twitter-image|unauthorized)\.\w+$"
)
# Frameworks that find Python files by their folder or by a name in the settings.
_FINDS_FILES = re.compile(
    r"^\s*(?:import|from)\s+(?:django|airflow|scrapy|odoo|frappe|kedro|dagster)\b"
    r"|\bimport_module\s*\(\s*(?![\"'])|\b__import__\s*\(|\b(?:iter_modules|walk_packages)\s*\("
    r"|\bspec_from_file_location\s*\(|\bautodiscover_tasks\s*\(|\bSourceFileLoader\s*\("
    r"|\bload_extension\s*\(\s*(?![\"'])|\bfind_modules\s*\(",
    re.MULTILINE,
)
_SETTINGS = {
    *(".astro", ".bat", ".cfg", ".conf", ".ejs", ".erb", ".hbs", ".html", ".ini", ".json"),
    *(".mdx", ".php", ".ps1", ".pug", ".service", ".sh", ".toml", ".yaml", ".yml"),
}
_PLACE = re.compile(r"[\w@.-][\w@./:-]*")
_LOCAL = re.compile(r"(workspace|file|link|portal):")
_STARTED = re.compile(r"(?:\b(?:node|nodemon|tsx|ts-node|bun|run|python3?)|-m)\s+([\w./-]+)")
# "app.main:app", "app.tasks", "api:app" and "views/home.py".
_QUOTED_MODULE = re.compile(
    r"[\"']([A-Za-z_]\w*(?:\.\w+)+)(?::\w+)?[\"']|[\"'](\w+):\w+[\"']|[\"'/](\w+)\.py[\"']"
)
_NOTEBOOK_LOADS = re.compile(r"\b(?:import|from)\b[^\n]{1,300}|[\w/.-]+\.py\b")


@lru_cache(maxsize=16)
def leftovers(repo: Repo) -> frozenset[str]:
    """The files of a repository that nothing loads or starts."""
    files = [file for file in own_files(repo.files()) if not is_generated(file.path)]
    wanted = [
        file
        for file in files
        if suffix(file.path) in JAVASCRIPT | PYTHON | NOTEBOOK | _SETTINGS
        or "." not in PurePosixPath(file.path).name
    ]
    limits = repo.limits
    readable = [
        file
        for file in wanted
        if file.size
        <= (limits.max_notebook_bytes if suffix(file.path) in NOTEBOOK else limits.max_file_bytes)
    ]
    if any(suffix(file.path) in CODE for file in set(wanted) - set(readable)):
        return frozenset()  # It may load any of the others.
    texts = {file.path: content.decode("utf-8", "replace") for file, content in repo.read(readable)}
    return unused_files(texts)


def unused_files(texts: Mapping[str, str]) -> frozenset[str]:
    """``texts`` maps each file of the project to its text, including settings files."""
    packages, texts = _split_packages(texts)
    settings = {
        word
        for path, text in texts.items()
        if suffix(path) in _SETTINGS
        or "." not in PurePosixPath(path).name
        or ".config." in PurePosixPath(path).name
        for word in _files_named_in(text)
    }
    scripts = {path: text for path, text in texts.items() if suffix(path) in JAVASCRIPT}
    programs = {path: text for path, text in texts.items() if suffix(path) in PYTHON}
    return _if_few(_unused_scripts(scripts, texts, settings, packages), scripts) | _if_few(
        _unused_programs(programs, texts, settings), programs
    )


def _split_packages(texts: Mapping[str, str]) -> tuple[set[str], dict[str, str]]:
    """The npm packages that the project installs, and the texts without these lists."""
    packages: set[str] = set()
    own: set[str] = set()
    rest = dict(texts)
    for path, text in texts.items():
        if PurePosixPath(path).name != "package.json":
            continue
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            continue
        if not isinstance(data, dict):
            continue
        own.add(str(data.get("name")))
        for key in [key for key in data if key.lower().endswith("dependencies")]:
            listed = data.pop(key)
            if isinstance(listed, dict):
                # "workspace:*" and "file:../types" are folders of this project.
                packages |= {
                    name for name, version in listed.items() if not _LOCAL.match(str(version))
                }
        for key in ("overrides", "resolutions", "pnpm"):  # Versions of packages, not files.
            data.pop(key, None)
        rest[path] = json.dumps(data)
    return packages - own, rest


def _files_named_in(text: str) -> Iterator[str]:
    """Names of files that settings mention: src/worker.js, app.main:app, node worker."""
    for word in _PLACE.findall(text):
        word = word.partition(":")[0].rstrip("./")
        ending = suffix(word)
        if ending in JAVASCRIPT | PYTHON:
            yield word[: -len(ending)].rpartition("/")[2]
        elif "/" in word or "." in word:
            # In "src.models.net.Net" the file is the last part or the one before.
            yield from re.split(r"[/.]", word)[-2:]
    for word in _STARTED.findall(text):
        yield re.split(r"[/.]", word)[-1]


def _if_few(unused: frozenset[str], files: Mapping[str, str]) -> frozenset[str]:
    """If most of a project looks unused, we have not understood how it starts."""
    return unused if len(unused) * 2 < len(files) else frozenset()


def _unused_scripts(
    scripts: Mapping[str, str], texts: Mapping[str, str], settings: set[str], packages: set[str]
) -> frozenset[str]:
    code = {path: _COMMENT.sub(" ", text) for path, text in scripts.items()}
    if packages & _FINDS_SCRIPTS or any(
        _LOADED_BY_RULE.search(text)
        for path, text in code.items()
        if not is_test(path) and ".config." not in path
    ):
        return frozenset()
    libraries = _libraries(texts)
    endings = _by_ending(code)
    loads = {
        path: {
            found
            for plain in [_TYPES_ONLY.sub(" ", text)]
            for name in (*_LOADED.findall(plain), *_FILE_NAME.findall(plain))
            if not _is_package(name, packages)
            for found in _resolve(path, name, endings)
        }
        for path, text in code.items()
    }
    parts = set[str]().union(*loads.values())
    starts = {
        path
        for path, text in code.items()
        if _is_start(path, settings, parts)
        or not _EXPORTS.search(text)
        or any(folder in PurePosixPath(path).parents for folder in libraries)
        or _is_page(path, packages)
    }
    return frozenset(code) - _reach(starts, loads)


def _is_package(name: str, packages: set[str]) -> bool:
    return bool(packages.intersection((name, *map(str, PurePosixPath(name).parents))))


def _libraries(texts: Mapping[str, str]) -> set[PurePosixPath]:
    """Folders with a package for other programs, which may use every file in it."""
    return {
        PurePosixPath(path).parent
        for path, text in texts.items()
        if (
            PurePosixPath(path).name == "package.json"
            and re.search(r'"(exports|types|typings|module|bin|publishConfig)"\s*:', text)
        )
        or (PurePosixPath(path).name == "setup.py")
        or (
            PurePosixPath(path).name == "pyproject.toml"
            and re.search(r"^\[(build-system|project\.scripts|tool\.poetry)", text, re.MULTILINE)
        )
    }


def _is_page(path: str, packages: set[str]) -> bool:
    """Whether Next.js, Expo or a similar framework turns this file into a page."""
    parts = PurePosixPath(path)
    return "app" in parts.parts[:-1] and (
        "expo-router" in packages
        or _NEXT_FILES.match(parts.name) is not None
        or parts.name.startswith(("_", "(", "["))
    )


def _is_start(path: str, settings: set[str], parts: set[str]) -> bool:
    here = PurePosixPath(path)
    name = here.name.lower()
    return (
        is_test(path)
        or _STARTS.match(name) is not None
        or (_MAY_START.match(name) is not None and (path not in parts or len(here.parts) <= _DEEP))
        or ".config." in name
        or ".stories." in name
        or name.startswith((".", "+", "entry.", "_meta."))
        or name.endswith(".d.ts")
        or bool(_STARTS_FOLDERS.intersection(part.lower() for part in here.parts[:-1]))
        or here.stem in settings
    )


def _by_ending(paths: Iterable[str]) -> dict[str, list[str]]:
    """Files by the last part of the names that can load them."""
    found: defaultdict[str, list[str]] = defaultdict(list)
    for path in paths:
        for name in {parts[-1] for parts in _loading_names(path) if parts}:
            found[name].append(path)
    return found


@lru_cache(maxsize=50_000)
def _loading_names(path: str) -> list[tuple[str, ...]]:
    """What can stand in an import: a/b.ios.js loads as a/b.ios and a/b, a/index.js as a."""
    *folder, name = PurePosixPath(path).parts
    plain = name[: -len(suffix(path))]
    names = [(*folder, plain), (*folder, plain.partition(".")[0])]
    return [*names, tuple(folder)] if plain in ("index", "__init__") else names


def _resolve(path: str, name: str, endings: Mapping[str, list[str]]) -> list[str]:
    """Files that this import may mean. Too many are better than too few."""
    name = name.partition("?")[0]
    if suffix(name) in JAVASCRIPT:
        name = name[: -len(suffix(name))]
    parts = [part for part in name.split("/") if part not in ("", ".", "..", "@", "~", "#", "$")]
    if not parts:  # "." and ".." mean the index file of a folder.
        folder = PurePosixPath(path).parent
        folder = folder.parent if name.startswith("..") else folder
        same = {other for others in endings.values() for other in others}
        return [other for other in same if PurePosixPath(other).parent == folder]
    likely = endings.get(parts[-1], [])
    # The first part may be another name for a folder, as in "@app/lib/file".
    wanted = [parts] if name.startswith(".") or len(parts) < 2 else [parts, parts[1:]]
    return [other for other in likely if _fits(other, wanted)] or likely


def _fits(path: str, wanted: Sequence[Sequence[str]]) -> bool:
    return any(
        have[-len(parts) :] == tuple(parts) for have in _loading_names(path) for parts in wanted
    )


def _reach(starts: set[str], loads: Mapping[str, set[str]]) -> set[str]:
    reached: set[str] = set()
    waiting = list(starts)
    while waiting:
        path = waiting.pop()
        if path not in reached:
            reached.add(path)
            waiting += loads.get(path, ())
    return reached


# Python


def _unused_programs(
    programs: Mapping[str, str], texts: Mapping[str, str], settings: set[str]
) -> frozenset[str]:
    if any(_FINDS_FILES.search(text) for text in programs.values()):
        return frozenset()
    trees: dict[str, ast.Module] = {}
    for path, text in programs.items():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                trees[path] = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return frozenset()  # It may load any of the others.
    notebooks = {
        word
        for path, text in texts.items()
        if suffix(path) in NOTEBOOK
        for line in _NOTEBOOK_LOADS.findall(text)
        for word in re.findall(r"\w+", line)
    }
    libraries = _libraries(texts)
    endings = _by_ending(programs)
    loads = {
        path: {
            found for name in _modules(path, tree, programs[path]) for found in _find(name, endings)
        }
        for path, tree in trees.items()
    }
    parts = set[str]().union(*loads.values())
    starts = {
        path
        for path, tree in trees.items()
        if _is_start(path, settings, parts)
        or _does_something(tree)
        or any(folder in PurePosixPath(path).parents for folder in libraries)
        or notebooks.intersection(PurePosixPath(path).with_suffix("").parts[-2:])
    }
    return frozenset(programs) - _reach(starts, loads)


def _modules(path: str, tree: ast.Module, text: str) -> set[str]:
    names = {name for found in _QUOTED_MODULE.findall(text) for name in found}
    if PurePosixPath(path).name == "__init__.py":  # __all__ can name files of the folder.
        names |= set(re.findall(r"[\"'](\w+)[\"']", text))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            start = node.module or ""
            names |= {start, *(f"{start}.{alias.name}".strip(".") for alias in node.names)}
    # Loading "a.b.c" also runs a and a.b.
    return {
        ".".join(name.split(".")[:end])
        for name in names - {""}
        for end in range(1, name.count(".") + 2)
    }


def _find(name: str, endings: Mapping[str, list[str]]) -> list[str]:
    parts = name.split(".")
    return [path for path in endings.get(parts[-1], []) if _fits(path, [parts])]


def _does_something(tree: ast.Module) -> bool:
    """Whether running the file does more than defining things."""
    for number, node in enumerate(tree.body):
        if isinstance(node, ast.Expr):
            if number > 0 or not isinstance(node.value, ast.Constant):
                return True
        elif isinstance(node, ast.If | ast.For | ast.While | ast.With | ast.AsyncFor):
            return True
    return False
