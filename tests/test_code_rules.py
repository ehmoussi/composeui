"""The rules of AGENTS.md about the code that a script can check, so that no review has to."""

from __future__ import annotations

import ast
import hashlib
import importlib
import re
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

import pytest

from composeui.core import backend as core_backend

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "src"
BACKENDS = ("qtcore", "textualcore", "webcore")
#: the base renderer of each backend, which names no renderer of a family at run time
BASE_RENDERERS = {
    "qtcore": "qtrenderer.py",
    "textualcore": "textualrenderer.py",
    "webcore": "webrenderer.py",
}
#: a lint exemption, and what follows it on its line
NOQA = re.compile(r"#\s*noqa\b(?::\s*[A-Z0-9, ]+)?(?P<rest>.*)$")


def _python_files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.rglob("*.py") if "_build" not in path.parts)


def _module_name(path: Path) -> list[str]:
    parts = list(path.relative_to(SOURCE).with_suffix("").parts)
    return parts[:-1] if parts[-1] == "__init__" else parts


def _is_type_checking(node: ast.stmt) -> bool:
    return isinstance(node, ast.If) and ast.unparse(node.test) in {
        "TYPE_CHECKING",
        "typing.TYPE_CHECKING",
    }


def _imports(path: Path, *, at_run_time: bool = False) -> set[str]:
    """Give the modules that `path` imports, and each name taken from one as `module.name`."""
    package = _module_name(path)
    if path.name != "__init__.py":
        package = package[:-1]
    modules: set[str] = set()
    pending: list[ast.AST] = [ast.parse(path.read_text(encoding="utf-8"))]
    while pending:
        node = pending.pop()
        if at_run_time and isinstance(node, ast.stmt) and _is_type_checking(node):
            continue
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join([*base, *([node.module] if node.module else [])])
            modules.add(module)
            modules.update(f"{module}.{alias.name}" for alias in node.names)
        pending.extend(ast.iter_child_nodes(node))
    return modules


def _where(path: Path, node: ast.expr | ast.stmt) -> str:
    return f"{path.relative_to(ROOT).as_posix()}:{node.lineno}"


def _unexplained_noqa(path: Path) -> Iterator[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines):
        match = NOQA.search(line)
        if match is None or match["rest"].lstrip().startswith("("):
            continue
        # or explained by the comment above it, or above the lines of exemptions it ends
        above = number - 1
        while (
            above >= 0 and NOQA.search(lines[above]) and not lines[above].lstrip().startswith("#")
        ):
            above -= 1
        if above < 0 or not lines[above].lstrip().startswith("#"):
            yield f"{path.relative_to(ROOT).as_posix()}:{number + 1}"


def test_each_lint_exemption_says_why() -> None:
    # a reason in parentheses after the codes, or a comment on the line above
    paths = [*_python_files(SOURCE), *_python_files(ROOT / "tests"), *_python_files(ROOT / "docs")]
    assert [where for path in paths for where in _unexplained_noqa(path)] == []


def test_the_views_import_the_modules_that_define_what_they_use() -> None:
    # `core/view.py` exports the views: importing it from a family makes a cycle
    views = _python_files(SOURCE / "composeui" / "core" / "_views")
    assert len(views) > 0
    assert [path.name for path in views if "composeui.core.view" in _imports(path)] == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_family_of_renderers_imports_another_directly_not_through_the_key_map(
    backend: str,
) -> None:
    key_map = f"composeui.{backend}.renderers"
    families = _python_files(SOURCE / "composeui" / backend / "_renderers")
    assert len(families) > 0
    assert [path.name for path in families if key_map in _imports(path)] == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_backend_s_base_renderer_imports_no_family_at_run_time(backend: str) -> None:
    # a hook with a default, not an `isinstance` check, treats a renderer apart
    path = SOURCE / "composeui" / backend / BASE_RENDERERS[backend]
    families = f"composeui.{backend}._renderers"
    imported = _imports(path, at_run_time=True)
    assert [module for module in imported if module.startswith(families)] == []


#: the Qt renderers of a widget that a page has few of, which may connect a lambda
FEW_PER_PAGE = {"QtSourceTableRenderer", "QtTreeRenderer"}


def test_a_qt_renderer_connects_a_lambda_only_to_a_widget_a_page_has_few_of() -> None:
    # PySide searches its whole table of such connections each time a sender is deleted:
    # `_connect` and `_relay` make a `QtSlot` instead
    wrong: list[str] = []
    for path in _python_files(SOURCE / "composeui" / "qtcore" / "_renderers"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for renderer in tree.body:
            if isinstance(renderer, ast.ClassDef) and renderer.name in FEW_PER_PAGE:
                continue
            wrong.extend(
                _where(path, call)
                for call in ast.walk(renderer)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "connect"
                and any(isinstance(argument, ast.Lambda) for argument in call.args)
            )
    assert wrong == []


#: the functions of the browser tests that may sleep: they wait for a server or a check,
#: with a deadline, where no event tells them. `_poll_slowly` is a server that takes long
BROWSER_SLEEPS = {"_serve", "_eventually", "_poll_slowly"}


def test_the_browser_tests_wait_on_events_and_find_elements_as_a_user_does() -> None:
    path = ROOT / "tests" / "test_browser.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    wrong: list[str] = []
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(function):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            name = ast.unparse(node.func)
            if node.func.attr == "wait_for_timeout" or (
                name == "time.sleep" and function.name not in BROWSER_SLEEPS
            ):
                wrong.append(f"{_where(path, node)} {name}")
    # an element's `cui-<number>` id comes from the order its views render in, which the app
    # changes: a test reads it from the view
    wrong.extend(
        f"{_where(path, node)} {node.value!r}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.search(r"#cui-|(?<![\w-])cui-\d", node.value)
    )
    assert wrong == []


#: the factors of a growth test: 4 for work that grows with its size, 16 for work that must not
GROWTH_FACTORS = {4, 16}


def _growth_test_call(node: ast.AST) -> ast.Call | None:
    """Get the call of `node` if it asserts `growth(...) < <number>` at a factor of 4 or 16."""
    if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
        return None
    call, ops, limits = node.test.left, node.test.ops, node.test.comparators
    if (
        not isinstance(call, ast.Call)
        or ast.unparse(call.func) != "growth"
        or [type(op) for op in ops] != [ast.Lt]
        or not isinstance(limits[0], ast.Constant)
        or not isinstance(limits[0].value, (int, float))
    ):
        return None
    factors = [keyword.value for keyword in call.keywords if keyword.arg == "factor"]
    if all(
        isinstance(factor, ast.Constant) and factor.value in GROWTH_FACTORS for factor in factors
    ):
        return call
    return None


def test_a_growth_test_asserts_its_ratio_below_a_number_at_a_factor_of_4_or_16() -> None:
    # the limit in sight, at a factor whose ratios the `performance` skill gives ("Test")
    wrong: list[str] = []
    for path in _python_files(ROOT / "tests"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = (_growth_test_call(node) for node in ast.walk(tree))
        tested = {id(call) for call in calls if call is not None}
        wrong.extend(
            f"{_where(path, node)} {ast.unparse(node)}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and ast.unparse(node.func) == "growth"
            and id(node) not in tested
        )
    assert wrong == []


def test_a_route_answers_a_page_with_its_report_of_the_answers_it_lost() -> None:
    # a route that called `answering` itself would number its answer, and leave out what the page
    # lost, which the page would take as brought
    routes = SOURCE / "composeui" / "webcore" / "routes.py"
    calls = [
        function.name
        for function in ast.walk(ast.parse(routes.read_text(encoding="utf-8")))
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "answering"
    ]
    assert calls == ["_answering"]


#: the methods of `WebSession` that look up the widget that a request names: `_acting` refuses
#: one that its page doesn't let act, disabled or hidden; `_widget` only reads
WIDGET_LOOKUPS = {"_acting", "_widget"}


def _widget_lookups(tree: ast.AST) -> Iterator[tuple[str, ast.expr]]:
    """Give each lookup by key in a `renderers` mapping, with the function that holds it."""
    pending: list[tuple[str, ast.AST]] = [("", tree)]
    while pending:
        function, node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        is_lookup = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and ast.unparse(node.func.value).endswith("renderers")
        ) or (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Load)
            and ast.unparse(node.value).endswith("renderers")
        )
        if is_lookup:
            assert isinstance(node, ast.expr)
            yield function, node
        pending.extend((function, child) for child in ast.iter_child_nodes(node))


def test_a_request_finds_its_widget_only_through_the_lookups_that_check_it() -> None:
    # a post that names a widget acts only if its page lets it: a lookup of its own would
    # skip the check, as Open and Save once did for a disabled action
    webcore = SOURCE / "composeui" / "webcore"
    wrong = [
        f"{_where(path, node)} in {function or 'the module'}"
        for path in (webcore / "session.py", webcore / "routes.py")
        for function, node in _widget_lookups(ast.parse(path.read_text(encoding="utf-8")))
        if path.name != "session.py" or function not in WIDGET_LOOKUPS
    ]
    assert wrong == []


def _uses(folder: Path, *names: str) -> list[str]:
    """Give the places of `folder` that write one of the dotted `names`, or import from it."""
    return [
        _where(path, node)
        for path in _python_files(folder)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if (isinstance(node, ast.Attribute) and ast.unparse(node) in names)
        or (
            isinstance(node, ast.ImportFrom)
            and any(f"{node.module}.{alias.name}" in names for alias in node.names)
        )
    ]


def test_the_web_reads_json_with_the_reader_that_refuses_a_deep_one() -> None:
    # a page's post can nest thousands of lists, which `json` reads until the stack overflows
    assert _uses(SOURCE / "composeui" / "webcore", "json.loads", "json.load") == []


def test_qt_never_reads_the_order_of_tab() -> None:
    # PySide then takes each widget for a child of the one before it, the window too, and the app
    # can crash once one of them goes: `put_in_tab_order` sets the order without reading it
    readers = re.compile(r"\.(?:next|previous)InFocusChain\(")
    wrong = [
        path.relative_to(ROOT).as_posix()
        for path in _python_files(SOURCE / "composeui" / "qtcore")
        if readers.search(path.read_text(encoding="utf-8"))
    ]
    assert wrong == []


def test_mypy_runs_in_a_test_s_process_through_run_mypy_only() -> None:
    # it leaves Python's recursion limit high: a later test overflowed the stack on Windows
    wrong = [
        path.relative_to(ROOT).as_posix()
        for path in _python_files(ROOT / "tests")
        if path.name != "typechecking.py"
        and re.search(r"\bmypy(?:\.| import )api\b", path.read_text(encoding="utf-8"))
        and path != Path(__file__)
    ]
    assert wrong == []


def _imports_package(node: ast.AST, package: str) -> bool:
    if isinstance(node, ast.Import):
        return any(name.name.split(".")[0] == package for name in node.names)
    return isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == package


def test_a_test_imports_httpx_before_python_3_11_and_httpx2_from_there_on() -> None:
    # each Python version has one of the two: mypy on 3.9 finds `httpx`, and on 3.11 it doesn't
    wrong: list[str] = []
    for path in _python_files(ROOT / "tests"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        choices = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.If) and ast.unparse(node.test) == "sys.version_info >= (3, 11)"
        ]
        allowed = {
            "httpx2": [node for choice in choices for node in choice.body],
            "httpx": [node for choice in choices for node in choice.orelse],
        }
        wrong += [
            _where(path, node)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for package, places in allowed.items()
            if _imports_package(node, package) and node not in places
        ]
    assert wrong == []


def test_no_request_of_the_page_replaces_one_under_way() -> None:
    # the server handled the one dropped: what its answer holds would never show
    wrong = [
        f"{path.relative_to(SOURCE).as_posix()}: {value}"
        for path in sorted((SOURCE / "composeui" / "webcore").rglob("*.py"))
        for value in re.findall(r'hx-sync="([^"]*)"', path.read_text(encoding="utf-8"))
        if not value.endswith(":queue last")  # which drops only those not sent yet
    ]
    assert wrong == []


def _unseen_writes(tree: ast.Module) -> Iterator[ast.AST]:
    """Give the writes of a public field that no hook sees.

    ``object.__setattr__(view, "name", ...)``, or an item of a ``__dict__`` set. Not the item of
    a ``__dict__`` held in a variable: `set_value` writes so.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "object.__setattr__":
            name = node.args[1]
            if not (
                isinstance(name, ast.Constant)
                and isinstance(name.value, str)
                and (name.value.startswith("_") or name.value == "renderer")
            ):
                yield node
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Attribute) and node.value.attr == "__dict__":
                yield node


def test_a_view_s_field_is_set_where_watch_writes_hears_it() -> None:
    # a write that skips it leaves a saved study with unsaved changes after a callback that
    # isn't the user's: `set_value` sets a field without its hooks
    allowed = {
        "composeui/core/reactivity.py": 1,  # the reader of a field that a method reads
        "composeui/core/_views/base.py": 1,  # `View.__attrs_post_init__`, as the view is made
        "composeui/webcore/rendertarget.py": 1,  # the widget's number, no field
        # a session's copy of a frozen attrs class of shared data, not a view, and its hash
        "composeui/core/shared.py": 2,
    }
    found = {
        path.relative_to(SOURCE).as_posix(): count
        for path in _python_files(SOURCE / "composeui")
        if (count := len(list(_unseen_writes(ast.parse(path.read_text(encoding="utf-8"))))))
    }
    assert found == allowed


def _makefile_targets() -> set[str]:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    return {
        target
        for line in re.findall(r"^\.PHONY: (.+)$", text, re.MULTILINE)
        for target in line.split()
    }


def test_scenes_js_alone_calls_three_js_by_the_names_that_its_bundle_has() -> None:
    """`THREE` is any to `make js-check`: a name missing from the bundle fails in the browser."""
    static = SOURCE / "composeui" / "webcore" / "static"
    bundle = (ROOT / "js" / "three.js").read_text(encoding="utf-8")
    (names,) = re.findall(r"export \{([^}]*)\}", bundle)
    exported = {name.strip() for name in names.split(",")}
    used = {
        path.name: set(re.findall(r"\bTHREE\.(\w+)", path.read_text(encoding="utf-8")))
        for path in static.glob("*.js")
        if not path.name.endswith(".min.js")
    }
    assert used.pop("scenes.js") == exported, "js/three.js names what scenes.js uses, no more"
    assert [name for name, calls in used.items() if calls] == [], "only scenes.js calls three.js"


def test_the_bundle_of_three_js_is_the_one_that_both_build_files_check() -> None:
    bundle = SOURCE / "composeui" / "webcore" / "static" / "three.min.js"
    # git can write its lines' ends as Windows does
    digest = hashlib.sha256(bundle.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for name, line in (
        ("Makefile", f"THREE_BUNDLE_SHA256 := {digest}"),
        ("make.ps1", f"$ThreeBundleSha256 = '{digest}'"),
    ):
        assert line in (ROOT / name).read_text(encoding="utf-8"), name


def test_make_ps1_has_the_makefile_s_targets_and_translated_apps() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    script = (ROOT / "make.ps1").read_text(encoding="utf-8")
    validate_set = re.search(r"\[ValidateSet\(([^)]*)\)\]", script)
    actions = re.search(r"^\$actions = @\{(.*?)^\}", script, re.MULTILINE | re.DOTALL)
    assert validate_set is not None
    assert actions is not None
    assert set(re.findall(r"'([\w-]+)'", validate_set[1])) == _makefile_targets()
    assert set(re.findall(r"^\s*'([\w-]+)'\s*=", actions[1], re.MULTILINE)) == _makefile_targets()

    translated = re.search(
        r"^TRANSLATED_MAIN_VIEWS := (.*?)\n\n", makefile, re.MULTILINE | re.DOTALL
    )
    script_translated = re.search(
        r"^\$TranslatedMainViews = @\((.*?)\)", script, re.MULTILINE | re.DOTALL
    )
    assert translated is not None
    assert script_translated is not None
    assert translated[1].replace("\\", " ").split() == re.findall(
        r"'([^']+)'", script_translated[1]
    )


def _top_level(path: Path) -> list[str]:
    """Give what the module defines or runs at its top, apart from its docstring and imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    kept: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) or _is_type_checking(node):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # the docstring
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            kept.append(ast.unparse(target))
        else:
            kept.append(ast.unparse(node).split("\n")[0])
    return kept


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_backend_s_renderers_module_only_maps_the_keys(backend: str) -> None:
    # its renderers live in `_renderers/`, a module per family
    assert _top_level(SOURCE / "composeui" / backend / "renderers.py") == ["RENDERERS"]


def test_the_view_module_only_exports_the_views_and_sets_up_the_shapes_last() -> None:
    # the views live in `_views/`, a module per family
    assert _top_level(SOURCE / "composeui" / "core" / "view.py") == [
        "__all__",
        "configure_tagged_union(Shape, CONVERTER)",
    ]


#: the test modules of a backend named after no module of it, with what they cover
OTHER_TEST_MODULES = {
    "qtcore": {
        "plaintext": "the `&` of the texts of several families (`widgets/qplaintext.py`)",
    },
    "webcore": {
        "address": "the web side of `core/_views/address.py`",
        "reload": "the web side of `core/reload.py`",
        "security": "the defenses of `headers.py`, `origin.py` and `limits.py`",
    },
}
#: the families of renderers tested elsewhere, with where
FAMILIES_TESTED_ELSEWHERE = {
    "textualcore": {"graphics": "its drawing in tests/test_drawing.py, with the other backends'"},
}


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_backend_s_tests_have_a_module_per_family_of_renderers(backend: str) -> None:
    # a test module per family of `_renderers/`, or named after another module of the backend,
    # its prefix (`qt`, `textual`, `web`) left out: `test_renderer.py` for `webrenderer.py`
    package = SOURCE / "composeui" / backend
    prefix = backend.removesuffix("core")
    families = {path.stem for path in (package / "_renderers").glob("*.py")} - {"__init__"}
    modules = {path.stem.removeprefix(prefix) for path in package.glob("*.py")}
    tests = {
        path.stem.removeprefix("test_") for path in (ROOT / "tests" / backend).glob("test_*.py")
    }
    assert tests - families - modules == set(OTHER_TEST_MODULES.get(backend, {}))
    assert families - tests == set(FAMILIES_TESTED_ELSEWHERE.get(backend, {}))


#: the page's own scripts: those that `make js-check` checks, unlike the libraries beside them
PAGE_SCRIPTS = sorted(
    (ROOT / "js" / path).resolve()
    for path in re.findall(
        r'"(\.\./src/[^"]+\.js)"', (ROOT / "js" / "tsconfig.json").read_text(encoding="utf-8")
    )
)


@pytest.mark.parametrize("script", PAGE_SCRIPTS, ids=lambda script: script.name)
def test_a_page_script_keeps_its_names_in_a_closure_and_shares_only_compose_ui(
    script: Path,
) -> None:
    # classic scripts share the page's global names: one closure each, `window.ComposeUI` for
    # what another script calls
    code = re.sub(r"/\*.*?\*/", "", script.read_text(encoding="utf-8"), flags=re.DOTALL).strip()
    # the lines at the left edge: the closure's first and last, the rest is indented in it
    assert re.findall(r"^\S.*$", code, re.MULTILINE) == ["(function () {", "})();"]
    assert set(re.findall(r"\bwindow\.(\w+)\s*(?:\.\w+\s*)*=(?!=)", code)) <= {"ComposeUI"}


#: the direct calls of `fetch`: the page's own function, and the map's images from another site
DIRECT_FETCHES = {"page.js": 1, "maps.js": 1}


@pytest.mark.parametrize("script", PAGE_SCRIPTS, ids=lambda script: script.name)
def test_a_page_script_asks_the_server_with_the_page_s_own_fetch(script: Path) -> None:
    calls = re.findall(r"(?<![\w.])(?:window\.)?fetch\(", script.read_text(encoding="utf-8"))
    assert len(calls) == DIRECT_FETCHES.get(script.name, 0), (
        f"{script.name} calls `fetch` itself: call `window.ComposeUI.fetch`, which reloads a page"
        " of an older version and names the page's tab"
    )


def _local_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Give the names that `function` binds: its parameters and what it assigns."""
    arguments = function.args
    every_argument = [
        *arguments.posonlyargs,
        *arguments.args,
        *arguments.kwonlyargs,
        *([arguments.vararg] if arguments.vararg else []),
        *([arguments.kwarg] if arguments.kwarg else []),
    ]
    names = {argument.arg for argument in every_argument}
    for node in ast.walk(function):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names - {function.name}


def _views_in_functions(path: Path) -> Iterator[tuple[ast.ClassDef, set[str]]]:
    """Give each view that a function of `path` defines, with the names of its functions."""
    pending: list[tuple[ast.AST, set[str]]] = [(ast.parse(path.read_text(encoding="utf-8")), set())]
    while pending:
        node, local = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            local = local | _local_names(node)
        elif (
            isinstance(node, ast.ClassDef)
            and local
            and any("define_view" in ast.unparse(decorator) for decorator in node.decorator_list)
        ):
            yield node, local
        pending.extend((child, local) for child in ast.iter_child_nodes(node))


def test_a_view_is_defined_in_a_function_only_for_a_value_of_the_function() -> None:
    # `attrs` resolves a view's field types from its module's names: a view defined in a
    # function, e.g. to take a test's `tmp_path`, names in its fields only the module's
    paths = [*_python_files(SOURCE), *_python_files(ROOT / "tests"), *_python_files(ROOT / "docs")]
    wrong: list[str] = []
    for path in paths:
        for view, local in _views_in_functions(path):
            # its decorators too: a script's folder is an argument of `define_view`
            read = {
                node.id
                for statement in [*view.body, *view.decorator_list]
                for node in ast.walk(statement)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
            }
            typed = {
                node.id
                for statement in view.body
                if isinstance(statement, ast.AnnAssign)
                for node in ast.walk(statement.annotation)
                if isinstance(node, ast.Name)
            }
            if not read & local:
                wrong.append(f"{_where(path, view)} {view.name} needs nothing of its function")
            wrong.extend(
                f"{_where(path, view)} {view.name} types a field with {name}"
                for name in sorted(typed & local)
            )
    assert wrong == []


def _is_driver_block(node: ast.AST, method: str) -> bool:
    """Tell whether `node` is an `async with driver.<method>(...)`."""
    return isinstance(node, ast.AsyncWith) and any(
        isinstance(item.context_expr, ast.Call)
        and ast.unparse(item.context_expr.func) == f"driver.{method}"
        for item in node.items
    )


def _changes_by_code(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Give each statement of `body` that changes a view as code, outside `by_code()`.

    What else a contract test does in an open view: wait on the driver (`await`), check
    (`assert`), or keep a value in a local name.
    """
    for node in body:
        if _is_driver_block(node, "by_code"):
            continue
        if isinstance(node, (ast.AsyncWith, ast.With, ast.If, ast.For, ast.AsyncFor)):
            yield from _changes_by_code([*node.body, *getattr(node, "orelse", [])])
        elif not (
            isinstance(node, ast.Assert)
            or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Await))
            or (
                isinstance(node, ast.Assign)
                and all(isinstance(target, ast.Name) for target in node.targets)
            )
        ):
            yield node


def test_a_contract_test_changes_a_view_by_code_in_by_code_only() -> None:
    # a widget can report a change by code late, in a message: `by_code()` handles it
    # before the test reads the reports, so a wrongly reported change can't come after them
    wrong = [
        f"{_where(path, change)} {ast.unparse(change)}"
        for path in sorted((ROOT / "tests" / "contracts").glob("test_*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.AsyncWith) and _is_driver_block(node, "open")
        for change in _changes_by_code(node.body)
    ]
    assert wrong == []


#: the tables of an enum of `composeui.core`'s values, by module and enum, that a function
#: with `assert_never` should replace: when you convert one, remove it here
ENUM_TABLES_LEFT = {
    ("composeui/core/_views/choices.py", "NodeMark"): 1,
    ("composeui/core/_views/meshes.py", "CellType"): 3,
    ("composeui/core/_views/tables.py", "ColumnKind"): 1,
    ("composeui/core/_views/tables.py", "FilterOperator"): 2,
    ("composeui/core/_views/tables.py", "FilterProblem"): 1,
    ("composeui/core/sqlitemodel.py", "FilterOperator"): 3,
    ("composeui/qtcore/_renderers/containers.py", "Align"): 1,
    ("composeui/qtcore/_renderers/content.py", "LogType"): 4,
    ("composeui/qtcore/widgets/qdrawing.py", "LineWeight"): 1,
    ("composeui/qtcore/widgets/qdrawing.py", "TextAnchor"): 1,
    ("composeui/qtcore/widgets/qmarkicon.py", "NodeMark"): 1,
    ("composeui/qtcore/widgets/qtextrole.py", "TextRole"): 2,
    ("composeui/qtcore/widgets/qtexttable.py", "Tone"): 1,
    ("composeui/textualcore/_renderers/containers.py", "Align"): 1,
    ("composeui/textualcore/_renderers/content.py", "LogType"): 2,
    ("composeui/textualcore/_renderers/controls.py", "ButtonVariant"): 1,
    ("composeui/textualcore/widgets/composedrawing.py", "TextAnchor"): 1,
    ("composeui/textualcore/widgets/composetable.py", "Tone"): 1,
    ("composeui/textualcore/widgets/composetree.py", "NodeMark"): 1,
    ("composeui/webcore/_renderers/containers.py", "Align"): 4,
    ("composeui/webcore/_renderers/content.py", "TextRole"): 1,
    ("composeui/webcore/_renderers/controls.py", "ButtonVariant"): 1,
    ("composeui/webcore/_renderers/graphics.py", "LineWeight"): 1,
    ("composeui/webcore/_renderers/graphics.py", "TextAnchor"): 1,
    ("composeui/webcore/_renderers/navigation.py", "PageWidth"): 1,
    ("composeui/webcore/_renderers/tables.py", "Tone"): 1,
    ("composeui/webcore/webrenderer.py", "NodeMark"): 1,
}


#: the module's groups of an enum's values, by module and name, that a function with
#: `assert_never` should replace: when you convert one, remove it here
ENUM_GROUPS_LEFT = {
    ("composeui/core/dataframesource.py", "_TEXT_OPERATORS"),
    ("composeui/qtcore/widgets/qtextrole.py", "_MUTED_ROLES"),
    ("composeui/qtcore/widgets/qtexttable.py", "_DRAWN_KINDS"),
    ("composeui/textualcore/widgets/composetable.py", "_PATH_KINDS"),
}
#: the module's sequences of an enum's values whose order is what they say, which a function
#: can't replace: the order to parse a filter's comparisons in, the longer before their prefixes
ENUM_ORDERS = {("composeui/core/_views/tables.py", "_COMPARISONS")}


def _core_enums() -> set[str]:
    return {
        node.name
        for path in _python_files(SOURCE / "composeui" / "core")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ClassDef)
        and any(ast.unparse(base) in {"enum.Enum", "Enum"} for base in node.bases)
    }


def _enum_of_key(key: ast.expr | None, enums: set[str]) -> str | None:
    if isinstance(key, ast.Attribute) and isinstance(key.value, ast.Name):
        return key.value.id if key.value.id in enums else None
    return None


def _group_of_values(node: ast.stmt, enums: set[str]) -> str | None:
    """Give the name of a module's tuple, list or set of an enum's values, such as a kind's."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target, value = node.targets[0], node.value
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        target, value = node.target, node.value
    else:
        return None
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "frozenset" and value.args:
        value = value.args[0]
    if not isinstance(target, ast.Name) or not isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        return None
    of_enum = value.elts and all(_enum_of_key(element, enums) for element in value.elts)
    return target.id if of_enum else None


def test_a_decision_on_a_core_enum_is_a_function_that_names_each_value() -> None:
    # mypy doesn't check that a `dict` has every key: a value added to the enum raises
    # `KeyError` at run time, and a group leaves it out without a word, where `assert_never`
    # fails mypy in each module that misses it
    enums = _core_enums()
    assert {"Align", "ButtonVariant", "LogType"} <= enums
    tables: dict[tuple[str, str], int] = {}
    groups: set[tuple[str, str]] = set()
    for path in _python_files(SOURCE / "composeui"):
        module = ast.parse(path.read_text(encoding="utf-8"))
        where = path.relative_to(SOURCE).as_posix()
        for node in ast.walk(module):
            if isinstance(node, ast.Dict) and node.keys:
                keyed_by = {_enum_of_key(key, enums) for key in node.keys}
                for enum in sorted(name for name in keyed_by if name is not None):
                    tables[where, enum] = tables.get((where, enum), 0) + 1
        groups.update(
            (where, name)
            for name in (_group_of_values(node, enums) for node in module.body)
            if name is not None
        )
    assert tables == ENUM_TABLES_LEFT
    assert groups >= ENUM_ORDERS
    assert groups - ENUM_ORDERS == ENUM_GROUPS_LEFT


#: the names of the public module `chartimage` that every backend reads from the module itself, as
#: the tests replace them there
SHARED_BY_MODULE = {"chartimage.image_name", "chartimage.is_available"}
#: the other internal names that a backend takes from a module of the core, by module. Those that
#: every backend needs are in `core/backend.py`.
INTERNAL_NAMES_LEFT = {
    "_chartarea": ["area_outlines", "line_parts", "turns_back"],
    "_consolelines": ["ConsoleLines", "ConsoleViewLike"],
    "_files": ["folder_file", "hold_scratch", "partial_path", "scratch_directory"],
    "_json": ["UnsavableStateError", "plain_number", "read_json", "write_json"],
    "_selectedids": ["compact_ids"],
    "_sharedwrites": ["SHARED_WRITES"],
    "_stylesheets": ["COMMENT", "IMPORT", "SCHEME", "URL"],
    "_toolicons": ["HIDE_ICON", "SHOW_ICON", "TOOL_ICONS"],
    "_turns": ["EndlessWaitError", "waiting_for_page"],
    "_userchanges": [
        "ChoicesChanges",
        "ChoicesViewLike",
        "TableChanges",
        "TableViewLike",
        "take_filter",
        "take_viewport",
        "text_change",
    ],
    "_views.actions": [
        "ExitAppAction",
        "NewAction",
        "OpenFileAction",
        "SaveAction",
        "SaveAsAction",
        "THEME_TEXT",
        "scheme_text",
    ],
    "_views.base": [
        "abandon_edit",
        "is_edited",
        "is_refusing",
        "is_unread",
        "made_signals",
        "main_view_of",
        "may_fill",
        "view_fields",
    ],
    "_views.charts": ["GridLabel"],
    "_views.choices": ["walk_tree"],
    "_views.containers": ["aligned_offset"],
    "_views.content": [
        "TextSearch",
        "matches_text",
        "shown_badge",
        "shown_index",
        "shown_last_line",
        "shown_lines_after",
    ],
    "_views.controls": ["move_handle", "pressed_handle"],
    "_views.dialogs": ["dialogs_in"],
    "_views.files": [
        "DOWNLOAD_CHUNK_SIZE",
        "DownloadCanceledError",
        "DownloadSink",
        "MAX_DROP_ENTRIES",
        "PathInputMixin",
        "_publish",
        "dropped_files",
        "save_download",
    ],
    "_views.graphics": [
        "DrawingPlacement",
        "MAP_POINT_COLOR",
        "MAP_POINT_RADIUS",
        "area_marks",
        "map_marks",
        "selected_indexes",
    ],
    "_views.inputs": ["HIGHLIGHT_COLORS", "ISO_DATE_FORMAT", "MAX_HIGHLIGHT_SIZE"],
    "_views.main": ["LOG_OUT_TEXT", "session_views"],
    "_views.mapareas": ["MapHexagon", "MapOutline", "area_at", "mercator_y", "outlines_differ"],
    "_views.mapbackground": ["country_polygons"],
    "_views.meshes": [
        "FieldColoring",
        "FieldColorings",
        "MESH_AMBIENT",
        "MESH_AXIS_COLORS",
        "MESH_BAND_ENTRIES",
        "MESH_DRAG_DISTANCE",
        "MESH_EDGE_COLOR",
        "MESH_HOVER_GAP",
        "MESH_LIGHT_POSITION",
        "MESH_LINE_REACH",
        "MESH_LINE_SLANT",
        "MESH_LINE_WIDTH",
        "MESH_OTHER_GREY",
        "MESH_OTHER_OPACITY",
        "MESH_REST_DELAY",
        "MESH_SAME_DEPTH",
        "MESH_VIEW_ANGLE",
        "MeshDisplacements",
        "MeshFit",
        "MeshHoverText",
        "MeshMove",
        "MeshSpot",
        "PartFaces",
        "cells_outside",
        "corner_numbers",
        "first_values",
        "has_point",
        "has_same_cells",
        "mesh_faces",
        "mesh_fit",
        "mesh_pick",
        "mesh_surfaces",
        "mesh_table",
        "position_inputs",
    ],
    "_views.navigation": [
        "NavigationHistory",
        "ROUTE_PATH_PATTERN",
        "TAB_QUERY",
        "address_of",
        "shown_routers",
        "shown_rows",
    ],
    "_views.tables": [
        "FILTER_PATTERNS_VARIABLE",
        "filter_chips",
        "filterable_headers",
        "reports_click",
        "shown_positions",
    ],
    "application": [
        "_ConnectDecorator",
        "_ConnectModelDecorator",
        "_add_reference_to_signals",
        "check_writable",
        "logs_in_file",
        "take_allowed_hosts",
    ],
    "autosave": ["Autosave"],
    "chartcolors": ["OVERLAID_OPACITY", "SERIES_COLORS", "is_dashed", "slice_color"],
    "chartimage": ["FORMATS", "MEDIA_TYPES", "chart_image_bytes"],
    "client": ["building_for_browser"],
    "jobs": [
        "TURNS",
        "current_job",
        "owned_by",
        "starting_study",
        "stop_running_processes",
    ],
    "model": ["DATABASE_VERSION_MESSAGE"],
    "reactivity": ["batch"],
    "registry": ["has_renderer", "needs_opengl", "web_widget", "web_widget_key"],
    "renderer": ["USE_FIELDS"],
    "signal": ["_positional_count"],
    "sqlitemodel": ["wait_for_closed_writes"],
    "study": [
        "UNSAVABLE_MESSAGE",
        "has_data",
        "noting_opened",
        "open_named_study",
        "unpacked_size",
    ],
    "theme": [
        "DEFAULT_FONT",
        "MIN_CONTRAST",
        "colors_of",
        "contrast",
        "font_families",
        "hex_color",
        "shapes_of",
    ],
    "translation": ["CATALOGS_DIR", "Translate", "no_translation"],
    "webwidget": [
        "NO_NEEDS",
        "WIDGET_SUFFIXES",
        "_names",
        "_resolved",
        "check_files",
        "joined_needs",
        "missing_needs",
        "needs_code",
    ],
}


def _internal_names(path: Path) -> Iterator[tuple[str, str]]:
    """Give each name out of an `__all__` that `path` takes from a module of the core."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    taken: list[tuple[str, str]] = []
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        # these forms reach every name of the core: a backend names the module it imports from
        if isinstance(node, ast.Import):
            taken.extend((alias.name, "*") for alias in node.names if "composeui" in alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module == "composeui":
            taken.extend(("composeui", a.name) for a in node.names if a.name != "__version__")
        elif isinstance(node, ast.ImportFrom) and f"{node.module}.".startswith("composeui.core."):
            for name in node.names:
                given = getattr(importlib.import_module(node.module or ""), name.name, None)
                if isinstance(given, ModuleType):
                    modules[name.asname or name.name] = given.__name__
                else:
                    taken.append((node.module or "", name.name))
    taken.extend(
        (modules[node.value.id], node.attr)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and modules.get(node.value.id, "").startswith("composeui.core")
    )
    for module, attribute in taken:
        if module == "composeui" or attribute not in getattr(
            importlib.import_module(module), "__all__", ()
        ):
            yield module.replace("composeui.core.", ""), attribute


def test_a_backend_takes_the_internal_names_of_the_core_from_its_backend_module() -> None:
    users: dict[str, set[str]] = {}
    for backend in BACKENDS:
        for path in _python_files(SOURCE / "composeui" / backend):
            for module, name in _internal_names(path):
                users.setdefault(f"{module}.{name}", set()).add(backend)
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module == "composeui.core.backend":
                    for alias in node.names:
                        users.setdefault(f"backend.{alias.name}", set()).add(backend)
    gathered = {f"backend.{name}" for name in core_backend.__all__}
    left = {f"{module}.{name}" for module, names in INTERNAL_NAMES_LEFT.items() for name in names}
    shared = {name for name, backends in users.items() if backends == set(BACKENDS)}

    new = sorted(users.keys() - gathered - left - SHARED_BY_MODULE)
    assert not new, f"use public names, or list these if two backends share a rule: {new}"
    gone = sorted(left - users.keys())
    assert not gone, f"no backend takes them any more, remove them from the list: {gone}"
    spread = sorted(shared & left)
    assert not spread, f"every backend takes them now, move them to `core/backend.py`: {spread}"
    unshared = sorted((gathered | SHARED_BY_MODULE) - shared)
    assert not unshared, f"not every backend takes them, they are not shared: {unshared}"
