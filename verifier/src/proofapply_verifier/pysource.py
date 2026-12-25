"""Finds where a Python file really uses an imported package.

The file is parsed, never run. An import alone is not use: the imported name has to
appear in working code, and it has to be the import rather than a local variable
that happens to share its name.
"""

from __future__ import annotations

import ast
import re
import warnings
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

LONE_CARRIAGE_RETURN = re.compile(rb"\r(?!\n)")


class UnreadableSourceError(ValueError):
    """The file is not valid Python for this parser."""


class UseKind(StrEnum):
    CALL = "call"
    BASE_CLASS = "base class"
    DECORATOR = "decorator"
    REFERENCE = "reference"
    WRITTEN = "written in this file"
    ANNOTATION = "type annotation"

    @property
    def is_proof(self) -> bool:
        """A type annotation alone does not show that the package does any work."""
        return self is not UseKind.ANNOTATION


@dataclass(frozen=True)
class Use:
    line: int
    end_line: int
    kind: UseKind
    symbol: str


@dataclass(frozen=True)
class SourceReport:
    import_lines: tuple[int, ...]
    uses: tuple[Use, ...]
    has_star_import: bool


@dataclass
class _Scope:
    is_class: bool = False
    imports: dict[str, list[str]] = field(default_factory=dict)
    names: set[str] = field(default_factory=set)
    globals: set[str] = field(default_factory=set)


_Function = ast.FunctionDef | ast.AsyncFunctionDef
_Comprehension = ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp


def analyse(source: bytes | str, packages: Sequence[str]) -> SourceReport:
    """Report every import and use of ``packages`` in one program."""
    if isinstance(source, bytes) and LONE_CARRIAGE_RETURN.search(source):
        # Python counts these as line breaks and Git does not, so line numbers would lie.
        raise UnreadableSourceError("The file mixes line endings")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
        finder = _UseFinder(packages)
        finder.run(tree)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise UnreadableSourceError(str(error) or type(error).__name__) from error
    return SourceReport(
        tuple(sorted(finder.import_lines)), tuple(finder.uses), finder.has_star_import
    )


def imported_names(node: ast.Import | ast.ImportFrom) -> Iterable[tuple[str, str]]:
    """Pairs of (name in this file, real dotted path)."""
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.asname:
                yield alias.asname, alias.name
            else:
                top = alias.name.partition(".")[0]
                yield top, top
    elif node.level == 0 and node.module:
        for alias in node.names:
            if alias.name != "*":
                yield alias.asname or alias.name, f"{node.module}.{alias.name}"


def _is_type_checking(test: ast.expr) -> bool:
    name = test.attr if isinstance(test, ast.Attribute) else getattr(test, "id", None)
    return name == "TYPE_CHECKING"


def _is_never_true(test: ast.expr) -> bool:
    return isinstance(test, ast.Constant) and not test.value


def _switches_off(call: ast.Call) -> bool:
    """Whether this is a call such as ``tracing.configure(enabled=False)``."""
    return any(
        keyword.arg == "enabled"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False
        for keyword in call.keywords
    )


class _Bindings(ast.NodeVisitor):
    """Collects the names bound directly in one scope, without entering inner scopes."""

    def __init__(self, scope: _Scope) -> None:
        self.scope = scope

    def visit_Import(self, node: ast.Import) -> None:
        self._add_imports(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._add_imports(node)

    def _add_imports(self, node: ast.Import | ast.ImportFrom) -> None:
        for name, path in imported_names(node):
            self.scope.imports.setdefault(name, []).append(path)
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            self.scope.names.update(alias.asname or alias.name for alias in node.names)

    def visit_If(self, node: ast.If) -> None:
        # Imports that only exist for type checkers, or never run, prove nothing.
        if not (_is_type_checking(node.test) or _is_never_true(node.test)):
            for child in node.body:
                self.visit(child)
        for child in node.orelse:
            self.visit(child)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Store):
            self.scope.names.add(node.id)

    def visit_Global(self, node: ast.Global) -> None:
        self.scope.globals.update(node.names)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.scope.names.add(node.name)
        self.generic_visit(node)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name:
            self.scope.names.add(node.name)
        self.generic_visit(node)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self.scope.names.add(node.name)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.scope.names.add(node.rest)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.scope.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.scope.names.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope.names.add(node.name)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        pass

    def _skip_comprehension(self, node: ast.AST) -> None:
        # Only a walrus inside a comprehension binds a name outside it.
        for child in ast.walk(node):
            if isinstance(child, ast.NamedExpr):
                self.scope.names.add(child.target.id)

    visit_ListComp = _skip_comprehension
    visit_SetComp = _skip_comprehension
    visit_DictComp = _skip_comprehension
    visit_GeneratorExp = _skip_comprehension


class _UseFinder(ast.NodeVisitor):
    def __init__(self, packages: Sequence[str]) -> None:
        self.packages = tuple(packages)
        self.import_lines: set[int] = set()
        self.has_star_import = False
        self.uses: list[Use] = []
        self.scopes: list[_Scope] = []
        self.kind = UseKind.REFERENCE

    def run(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom) and self._imports_package(node):
                self.import_lines.add(node.lineno)
                self.has_star_import |= node.names[0].name == "*"
        self._enter(tree.body, _Scope())

    def _matches(self, path: str) -> bool:
        return any(path == name or path.startswith(f"{name}.") for name in self.packages)

    def _imports_package(self, node: ast.Import | ast.ImportFrom) -> bool:
        if isinstance(node, ast.Import):
            return any(self._matches(alias.name) for alias in node.names)
        if node.level or not node.module:
            return False
        return self._matches(node.module) or any(
            self._matches(f"{node.module}.{alias.name}") for alias in node.names
        )

    # Scopes

    def _enter(self, body: Iterable[ast.AST], scope: _Scope) -> None:
        body = list(body)
        bindings = _Bindings(scope)
        for node in body:
            bindings.visit(node)
        self.scopes.append(scope)
        for node in body:
            self._visit_as(node, UseKind.REFERENCE)
        self.scopes.pop()

    def _resolve(self, name: str) -> list[str]:
        """The import paths behind a name, or nothing if it is something else."""
        innermost = len(self.scopes) - 1
        for depth in range(innermost, -1, -1):
            scope = self.scopes[depth]
            if scope.is_class and depth != innermost:
                continue
            if name in scope.globals:
                return self.scopes[0].imports.get(name, [])
            if name in scope.imports:
                return scope.imports[name]
            if name in scope.names:
                return []
        return []

    def _visit_as(self, node: ast.AST | None, kind: UseKind) -> None:
        if node is None:
            return
        previous, self.kind = self.kind, kind
        self.visit(node)
        self.kind = previous

    def _record(self, node: ast.Name | ast.Attribute, chain: list[str]) -> None:
        for path in self._resolve(chain[0]):
            full = ".".join([path, *chain[1:]])
            if self._matches(full):
                end = node.end_lineno or node.lineno
                self.uses.append(Use(node.lineno, end, self.kind, full))
                return

    # Names

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self._record(node, [node.id])

    def visit_Attribute(self, node: ast.Attribute) -> None:
        chain = [node.attr]
        value = node.value
        while isinstance(value, ast.Attribute):
            chain.append(value.attr)
            value = value.value
        if isinstance(value, ast.Name):
            self._record(node, [value.id, *reversed(chain)])
        else:
            self.visit(value)

    def visit_Call(self, node: ast.Call) -> None:
        in_annotation = self.kind is UseKind.ANNOTATION
        inherited = self.kind in (UseKind.ANNOTATION, UseKind.DECORATOR)
        if not _switches_off(node):
            self._visit_as(node.func, self.kind if inherited else UseKind.CALL)
        inner = UseKind.ANNOTATION if in_annotation else UseKind.REFERENCE
        for child in (*node.args, *(keyword.value for keyword in node.keywords)):
            self._visit_as(child, inner)

    def visit_Expr(self, node: ast.Expr) -> None:
        # A bare name on its own line does nothing, so it proves nothing.
        if not isinstance(node.value, ast.Name | ast.Attribute):
            self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        self.visit(node.test)
        if not (_is_type_checking(node.test) or _is_never_true(node.test)):
            for child in node.body:
                self.visit(child)
        for child in node.orelse:
            self.visit(child)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._visit_as(node.annotation, UseKind.ANNOTATION)
        self._visit_as(node.value, UseKind.REFERENCE)

    # Nodes that open a new scope

    def _visit_function(self, node: _Function) -> None:
        for decorator in node.decorator_list:
            self._visit_as(decorator, UseKind.DECORATOR)
        self._visit_as(node.returns, UseKind.ANNOTATION)
        self._visit_arguments(node.args)
        self._enter(node.body, _Scope(names=_argument_names(node.args)))

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._visit_arguments(node.args)
        self._enter([node.body], _Scope(names=_argument_names(node.args)))

    def _visit_arguments(self, arguments: ast.arguments) -> None:
        for argument in _all_arguments(arguments):
            self._visit_as(argument.annotation, UseKind.ANNOTATION)
        for default in (*arguments.defaults, *arguments.kw_defaults):
            self._visit_as(default, UseKind.REFERENCE)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            self._visit_as(decorator, UseKind.DECORATOR)
        for base in (*node.bases, *(keyword.value for keyword in node.keywords)):
            self._visit_as(base, UseKind.BASE_CLASS)
        self._enter(node.body, _Scope(is_class=True))

    def _visit_comprehension(self, node: _Comprehension) -> None:
        # The first iterable is evaluated outside the comprehension's own scope.
        first, *rest = node.generators
        self._visit_as(first.iter, UseKind.REFERENCE)
        inner: list[ast.AST] = [first.target, *first.ifs, *rest]
        if isinstance(node, ast.DictComp):
            inner += [node.key, node.value]
        else:
            inner.append(node.elt)
        self._enter(inner, _Scope())

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node)

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node)

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node)


def _all_arguments(arguments: ast.arguments) -> list[ast.arg]:
    found = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    return found + [extra for extra in (arguments.vararg, arguments.kwarg) if extra]


def _argument_names(arguments: ast.arguments) -> set[str]:
    return {argument.arg for argument in _all_arguments(arguments)}
