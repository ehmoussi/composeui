"""The code examples and the navigation of the documentation follow the code of ComposeUI."""

from __future__ import annotations

import ast
import builtins
import difflib
import importlib
import importlib.util
import inspect
import io
import posixpath
import re
import shutil
import subprocess
import sys
import textwrap
import tokenize
import types
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pytest
from packaging.version import Version

import composeui
from composeui.core import registry, view
from composeui.core.registry import RendererType

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
#: where the README links to the site and to the other files of the repository
SITE_URL = "https://ehmoussi.github.io/composeui/"
REPOSITORY_URL = "https://github.com/ehmoussi/composeui/blob/main/"
GUIDES = {"user-guide": "Pages of this guide", "technical-guide": "Contents"}
#: the parts of the site whose first page lists their pages, without their sections
PARTS = ("widgets", "deploying")
#: the pages with Python examples
PAGES = [
    ROOT / "README.md",
    *sorted(DOCS.glob("*.md")),
    *(page for part in (*GUIDES, *PARTS) for page in sorted((DOCS / part).glob("*.md"))),
    DOCS / "_site" / "skills" / "composeui" / "SKILL.md",
]
#: the skill that users install for their agents
SKILL = DOCS / "_site" / "skills" / "composeui" / "SKILL.md"
#: a fenced Python block, also one indented in a list item
FENCE = re.compile(
    r"^(?P<indent> *)```python\n(?P<code>.*?)^(?P=indent)```$", re.MULTILINE | re.DOTALL
)
#: a script or a stylesheet of a page's example, which names its file in its first line
SCRIPT = re.compile(
    r"^```(?:javascript|css)\n(?P<code>/\* (?P<path>[\w./]+) \*/\n.*?)^```$",
    re.MULTILINE | re.DOTALL,
)


def _write_scripts(folder: Path) -> None:
    """Write the files that the pages' examples name in `folder`, beside the examples."""
    for page in PAGES:
        for match in SCRIPT.finditer(page.read_text(encoding="utf-8")):
            path = folder / match["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(match["code"], encoding="utf-8")


def _examples() -> Iterator[tuple[str, str]]:
    """Give each Python block of the pages, with its page and its line as an id."""
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        for match in FENCE.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            yield f"{page.relative_to(ROOT).as_posix()}:{line}", textwrap.dedent(match["code"])


def _undefined_names(code: str) -> set[str]:
    """Give the names that the code reads but never binds, in any of its scopes."""
    bound = set(dir(builtins)) | {"__file__"}
    read: set[str] = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Name):
            (read if isinstance(node.ctx, ast.Load) else bound).add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.alias):
            bound.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
    return read - bound


EXAMPLES = [pytest.param(code, id=example_id) for example_id, code in _examples()]
# a fragment reads names that the page defines elsewhere, or that stand for the app's own
COMPLETE_EXAMPLES = [
    pytest.param(code, id=example_id)
    for example_id, code in _examples()
    if not _undefined_names(code)
]


def _shown_result(comment: str) -> Optional[str]:
    """Give the Python literal that a comment shows as a result, alone or before a colon."""
    parts = comment.split(": ")
    for end in range(len(parts), 0, -1):
        text = ": ".join(parts[:end])
        try:
            value = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            continue
        return None if value is Ellipsis else text  # `# ...` leaves code out
    return None


def _shown_results(code: str) -> dict[int, str]:
    """Give the result that the comment of each line shows, by the line's number."""
    comments = (
        (token.start[0], _shown_result(token.string[1:].strip()))
        for token in tokenize.generate_tokens(io.StringIO(code).readline)
        if token.type == tokenize.COMMENT
    )
    return {line: result for line, result in comments if result is not None}


def _checking_results(code: str) -> ast.Module:
    """Give the code's tree, with a check of each result that a comment shows."""
    results = _shown_results(code)
    tree = ast.parse(code)
    # the comment of a line is the result of the last statement that ends on it
    last = {node.end_lineno: node for node in tree.body}
    body: list[ast.stmt] = []
    for node in tree.body:
        result = results.get(node.end_lineno or 0) if last[node.end_lineno] is node else None
        checks = None if result is None else _checks(node, result)
        if checks is None:
            body.append(node)
        else:
            body += checks
            del results[node.end_lineno or 0]
    assert not results, f"Results that no check reads, on the lines {sorted(results)}"
    tree.body = body
    return ast.fix_missing_locations(tree)


def _checks(node: ast.stmt, result: str) -> Optional[list[ast.stmt]]:
    """Give the statement and a check of the result that it shows, or None if it shows none."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
        if isinstance(target, ast.Name):
            return [node, _check(ast.Name(target.id, ast.Load()), result, node, printed=False)]
    elif isinstance(node, ast.Expr):
        value = node.value
        if (
            not isinstance(value, ast.Call)
            or not isinstance(value.func, ast.Name)
            or value.func.id != "print"
        ):
            return [_check(value, result, node, printed=False)]
        if len(value.args) == 1 and not value.keywords:
            argument = value.args[0]
            if not isinstance(argument, ast.Starred):
                return [_check(argument, result, node, printed=True)]
    return None


#: the name of `_check_result` in the example, which no example uses
CHECK_RESULT = "__check_result__"


def _check(value: ast.expr, result: str, line: ast.stmt, *, printed: bool) -> ast.stmt:
    """Give a call of `_check_result` on the value that a line shows, at that line."""
    arguments: list[ast.expr] = [value, ast.Constant(result), ast.Constant(printed)]
    call = ast.Call(ast.Name(CHECK_RESULT, ast.Load()), arguments, [])
    return ast.copy_location(ast.Expr(ast.copy_location(call, line)), line)


def _check_result(value: object, result: str, printed: bool) -> None:
    """Check that a value shows as the result in the comment of its line."""
    # print shows the text of a value, and a comment shows the repr of its literal
    shown = str(value) if printed else repr(value)
    expected = result if printed else repr(ast.literal_eval(result))
    assert shown == expected, f"{shown} is not {expected}"


#: the example apps too: users copy from them as from the guides
IMPORTING_EXAMPLES = [
    *EXAMPLES,
    *(
        pytest.param(path.read_text(encoding="utf-8"), id=path.relative_to(ROOT).as_posix())
        for path in sorted((ROOT / "src" / "examples").glob("**/*.py"))
    ),
]


def _is_public(module_name: str, name: str) -> bool:
    """Tell whether a module gives `name` to apps: in its `__all__`, if it has one."""
    module = pytest.importorskip(module_name)  # a backend's, without its extra
    public = getattr(module, "__all__", None)
    if module_name == "composeui.core.backend":  # internal names, for ComposeUI's backends
        return False
    return hasattr(module, name) if public is None else name in public


def _package_names(code: str, tree: ast.Module) -> set[str]:
    """Give the names that the code binds to the package: ``import composeui as cui``.

    A fragment that reads ``cui`` without importing it means the package too.
    """
    imported = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "composeui"
    }
    return imported | ({"cui"} & _undefined_names(code))


def _is_in_package(name: str) -> bool:
    """Tell whether ``composeui.<name>`` is a public name, a subpackage, or a module's own."""
    return (
        name in composeui.__all__
        or (name.startswith("__") and hasattr(composeui, name))  # such as `__file__`
        or importlib.util.find_spec(f"composeui.{name}") is not None
    )


@pytest.mark.parametrize("code", IMPORTING_EXAMPLES)
def test_each_name_that_an_example_imports_from_composeui_is_public(code: str) -> None:
    tree = ast.parse(code)
    packages = _package_names(code, tree)
    hidden = [
        *(
            f"{node.module}.{alias.name}"
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("composeui")
            for alias in node.names
            if not _is_public(node.module or "", alias.name)
        ),
        *(
            f"composeui.{node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in packages
            and not _is_in_package(node.attr)
        ),
    ]
    assert not hidden


def test_the_names_promised_to_the_author_of_a_widget_exist_and_the_guide_uses_no_other() -> None:
    pytest.importorskip("composeui.qtcore.qtrenderer")
    pytest.importorskip("composeui.textualcore.textualrenderer")
    pytest.importorskip("composeui.webcore.webrenderer")
    guide = (DOCS / "technical-guide" / "extending.md").read_text(encoding="utf-8")
    promised = _section(guide, "the-names-that-you-can-use")
    classes = {
        "Renderer": "composeui.core.renderer",
        "QtWidgetRenderer": "composeui.qtcore.qtrenderer",
        "TextualWidgetRenderer": "composeui.textualcore.textualrenderer",
        "WebRenderer": "composeui.webcore.webrenderer",
    }
    names: set[str] = set()
    for row in re.findall(r"^\| [^|]*`[^|]*\| [^|]*`.*\|$", promised, re.MULTILINE):
        source, listed = (re.findall(r"`([^`]+)`", cell) for cell in row.strip("|").split("|"))
        class_name = source[0].rpartition(".")[2]
        renderer = getattr(importlib.import_module(classes.pop(class_name)), class_name)
        # a field that `__init__` sets, or that a subclass gives, has no value on the class
        fields = re.findall(r"self\.(\w+)", inspect.getsource(renderer.__init__))
        known = {*dir(renderer), *renderer.__annotations__, *fields}
        # read by `getattr`, so that a renderer without it needs none
        assert set(listed) - known <= {"needs_opengl"}, class_name
        names.update(listed)
    assert classes == {}

    outside = guide[guide.index("## Give a view your own") : guide.index("## Add a backend")]
    used = set()
    for match in FENCE.finditer(outside):
        for node in ast.walk(ast.parse(textwrap.dedent(match["code"]))):
            if isinstance(node, ast.ImportFrom) and re.match(
                r"composeui\.(qt|textual|web)core", node.module or ""
            ):
                public = importlib.import_module(node.module or "").__all__
                imported = {name.name for name in node.names}
                assert imported <= set(public)
                assert all(f"{name}`" in promised for name in imported)
            if isinstance(node, ast.ClassDef) and "Renderer" in ast.dump(node.bases[0]):
                own = {name.id for name in ast.walk(node) if isinstance(name, ast.Name)}
                own |= {part.name for part in node.body if isinstance(part, ast.FunctionDef)}
                used |= {
                    part.attr
                    for part in ast.walk(node)
                    if isinstance(part, ast.Attribute)
                    and isinstance(part.value, ast.Name)
                    and part.value.id == "self"
                } - own
    assert "_connect" in used
    assert used <= names


@pytest.mark.parametrize("code", COMPLETE_EXAMPLES)
def test_each_complete_example_runs(
    code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # what the example imports apart from ComposeUI: an extra's, such as Matplotlib
    for node in ast.parse(code).body:
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            pytest.importorskip(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                pytest.importorskip(alias.name)
    monkeypatch.chdir(tmp_path)
    _write_scripts(tmp_path)
    # its scripts are in another folder at each run, which one key can't name twice
    given = {backend: dict(shown) for backend, shown in registry._given.items()}  # noqa: SLF001 (put back after the run)
    monkeypatch.setattr(registry, "_given", given)
    # an example runs outside an app, whatever app a test built before it in this process
    monkeypatch.setattr("composeui.core.application._Running.backend", None)
    tests = [
        node
        for node in ast.parse(code).body
        if (isinstance(node, ast.FunctionDef) and node.name.startswith("test_"))
        or (isinstance(node, ast.ClassDef) and node.name.startswith("Test"))
    ]
    if tests:
        # a test shows its results in its asserts, which pytest checks
        assert not _shown_results(code)
        # an example of a test runs as pytest runs it, with its fixtures
        example = tmp_path / "test_example.py"
        example.write_text(code, encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(example)]
        if importlib.util.find_spec("PySide6") is None:
            command += ["-p", "no:pytest-qt"]  # which refuses to start without Qt
        subprocess.run(command, check=True)  # noqa: S603 (a command the code builds, no user input)
    else:
        # not as `__main__`: an app's `run` would start its backend
        example = tmp_path / "example.py"
        example.write_text(code, encoding="utf-8")  # the lines that a failure shows
        # without the `__future__` imports of this module, as a copy of the example runs
        checked = compile(_checking_results(code), str(example), "exec", dont_inherit=True)
        # a module, as attrs reads the types of a view's fields in the module of the view
        module = types.ModuleType("doc_example")
        module.__file__ = str(example)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        setattr(module, CHECK_RESULT, _check_result)
        exec(checked, module.__dict__)  # noqa: S102 (the page's code, with its checks)
        for value in list(vars(module).values()):
            if (
                isinstance(value, type)
                and issubclass(value, view.MainView)
                and value.__module__ == module.__name__
                # one without a value of the app's, such as the owner that `run` gives
                and all(
                    parameter.default is not parameter.empty
                    for parameter in inspect.signature(value).parameters.values()
                )
            ):
                value()  # the values of its child views, and its `__attrs_post_init__`


def _anchor(heading: str) -> str:
    """Give the anchor of a heading, as MyST and GitHub make it."""
    return re.sub(r"[^\w\- ]", "", heading.replace("`", "").lower()).replace(" ", "-")


def test_each_example_that_defines_a_view_defines_every_name() -> None:
    # a reader copies such an example whole. These use the code of another example, as they say
    completed_elsewhere = [
        ("docs/user-guide/dashboards.md", {"Filters", "pl", "read_earthquakes"}),
        ("docs/user-guide/testing.md", {"SearchBar", "SearchMainView"}),
    ]
    undefined = [
        (place, _undefined_names(code))
        for place, code in _examples()
        # the technical guide shows parts of ComposeUI's own modules
        if "define_view" in code and not place.startswith("docs/technical-guide/")
    ]
    incomplete = [(place, names) for place, names in undefined if names]

    assert [(place.rpartition(":")[0], names) for place, names in incomplete] == (
        completed_elsewhere
    ), f"define these names in their example: {incomplete}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_the_docs_declare_each_child_view_with_child(page: Path) -> None:
    # `Factory(PipeForm)` or `field(factory=PipeForm)`. A class that is not a signal is a view
    # here: `Factory(list)` names a built-in type. Name another class that is no view with them.
    declared = r"\b(?:Factory\(|factory=)(?:\w+\.)*(?!Signal(?:NoArgs)?\b)[A-Z]\w*"
    assert re.findall(declared, page.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_the_docs_give_a_child_view_its_options_with_field(page: Path) -> None:
    # `attrs.field(default=child(Log), metadata={FILL: True})` where `field(Log, fill=True)` does
    text = page.read_text(encoding="utf-8")
    option = r"metadata=\{(?:cui\.)?(?:FILL|STRETCH|OMIT)\b"
    found = re.findall(rf"default=(?:cui\.)?child\((?:(?!\w: ).)*?\),\s*{option}", text, re.DOTALL)
    assert found == [], "write field(Log, fill=True), not attrs.field with metadata"


def test_the_guides_name_each_public_view() -> None:
    pages = [page for part in ("user-guide", *PARTS) for page in (DOCS / part).glob("*.md")]
    guide = "".join(page.read_text(encoding="utf-8") for page in pages)
    views = [
        name
        for name in view.__all__
        if isinstance(getattr(view, name), type)
        and issubclass(getattr(view, name), view.View)
        and getattr(view, name)._renderer_key is not None  # noqa: SLF001 (what the catalog reads)
    ]

    assert len(views) > 0
    assert [name for name in views if re.search(rf"\b{name}\b", guide) is None] == []


def _views_in(shown: view.View) -> Iterator[view.View]:
    yield shown
    for child in shown.children_views:
        yield from _views_in(child)


def test_each_view_of_the_widget_catalog_has_a_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("numpy")  # the mesh view's sample
    monkeypatch.syspath_prepend(str(DOCS))
    previews = importlib.import_module("widget_previews")
    failed = []
    # the views that `make widget-screenshots` takes, as `docs/screenshots.py` lists them
    for name in view.__all__:
        view_type = getattr(view, name)
        if not (isinstance(view_type, type) and issubclass(view_type, view.View)):
            continue
        key = getattr(view_type, "_field_renderer_key", None) or view_type._renderer_key  # noqa: SLF001 (what the screenshots read)
        if key is None:
            continue
        try:
            preview = previews.preview_factory(name)()
        except Exception as error:  # noqa: BLE001 (each view that fails, not the first)
            failed.append(f"{name}: {error!r}")
            continue
        # the screenshot shows the view, not a stand-in such as the gallery's label
        if not any(isinstance(shown, view_type) for shown in _views_in(preview)):
            failed.append(f"{name}: not in its preview")

    assert failed == []


def test_a_link_to_a_moved_page_names_its_new_address(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("sphinx")
    monkeypatch.syspath_prepend(str(DOCS / "_ext"))
    sitelinks = importlib.import_module("sitelinks")
    (old, new), *_ = importlib.import_module("movedpages").MOVED_PAGES.items()
    (tmp_path / "docs").mkdir()
    for name in sitelinks.OUTSIDE_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        f"[old]({SITE_URL}{old}.html#a)\n[new]({SITE_URL}{new}.html#a)\n"
        f"[stable]({SITE_URL}stable/{old}.html#a)\n",
        encoding="utf-8",
    )
    site = tmp_path / "site"
    (site / new).parent.mkdir(parents=True)
    (site / f"{new}.html").write_text('<h2 id="a">A</h2>', encoding="utf-8")
    (site / old).parent.mkdir(parents=True, exist_ok=True)
    (site / f"{old}.html").write_text('<p id="a">The page at the old address</p>', encoding="utf-8")

    assert sitelinks.broken_links(tmp_path, site) == [
        f"README.md:1: {old}.html#a: moved to {new}.html"
    ]


@pytest.mark.parametrize("part", PARTS)
def test_the_first_page_of_a_part_lists_its_pages(part: str) -> None:
    # `make docs` fails on a page outside every `toctree`, but not on one that this list lacks
    text = (DOCS / f"{part}.md").read_text(encoding="utf-8")
    listed = re.findall(rf"^- \[.+?\]\({part}/([\w-]+\.md)\)", text, re.MULTILINE)
    assert sorted(listed) == sorted(page.name for page in (DOCS / part).glob("*.md"))


def test_a_page_that_moved_sends_its_readers_to_the_new_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.syspath_prepend(str(DOCS / "_ext"))
    moved = importlib.import_module("movedpages")
    moved.write_moved_pages(tmp_path, SITE_URL)

    assert moved.MOVED_PAGES != {}
    for old, new in moved.MOVED_PAGES.items():
        assert not (DOCS / f"{old}.md").exists()  # the redirect would replace the page
        text = (tmp_path / f"{old}.html").read_text(encoding="utf-8")
        (target,) = re.findall(r'<a href="(.+?)\.html">', text)
        assert posixpath.normpath(posixpath.join(posixpath.dirname(old), target)) == new
        assert (DOCS / f"{new}.md").is_file()


def _section(text: str, anchor: str) -> str:
    """Give the lines of the section of `text` whose heading has `anchor`, to the next heading."""
    lines = []
    inside = in_code = False
    for line in text.splitlines():
        in_code ^= line.startswith("```")
        heading = re.match(r"#{1,3} (.+)", line)
        if heading and not in_code:
            inside = _anchor(heading[1]) == anchor
        if inside:
            lines.append(line)
    return "\n".join(lines)


def test_the_widget_catalog_links_each_view_to_a_section(monkeypatch: pytest.MonkeyPatch) -> None:
    # `make docs` fails on it too: this tells the author of a new view before CI builds the site
    monkeypatch.syspath_prepend(str(DOCS / "_ext"))
    guide = importlib.import_module("widgetguide")
    views = [
        name
        for name in view.__all__
        if isinstance(getattr(view, name), type)
        and issubclass(getattr(view, name), view.View)
        and (
            getattr(view, name)._renderer_key is not None  # noqa: SLF001 (what the catalog reads)
            or getattr(getattr(view, name), "_field_renderer_key", None) is not None
        )
    ]
    missing = []
    for name in views:
        page, _, section = guide.guide_section(name).partition("#")
        text = (DOCS / page).read_text(encoding="utf-8")
        if section:
            text = _section(text, section)
        # a form row without a section of its own is explained with its field
        named = name if name in guide._SECTIONS else name.removeprefix("Form")  # noqa: SLF001 (the views with a section of their own)
        if not re.search(rf"\b{named}\b", text):
            missing.append(f"{name}: {page}#{section}")

    assert len(views) > 0
    assert missing == []


@pytest.mark.parametrize(("guide", "heading"), GUIDES.items())
def test_each_guide_lists_its_pages_and_sections(guide: str, heading: str) -> None:
    index = (DOCS / f"{guide}.md").read_text(encoding="utf-8")
    contents = index.partition(f"\n## {heading}\n")[2].split("\n## ", 1)[0]
    listed = set(re.findall(rf"\]\({re.escape(guide)}/([\w-]+\.md)(?:#([\w-]+))?\)", contents))
    pages = list((DOCS / guide).glob("*.md"))
    sections = {
        (page.name, _anchor(section))
        for page in pages
        for section in re.findall(r"^#{2,3} (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE)
    }
    assert listed == sections | {(page.name, "") for page in pages}


def test_each_link_of_the_readme_to_the_project_has_a_target() -> None:
    # Sphinx checks the links of `docs/`, but not the README's. PyPI shows the README too, where
    # a relative link is broken: a page of `docs/` is linked on the site, another file on GitHub.
    # `make docs` checks the links to the site in the built pages (`docs/_ext/sitelinks.py`);
    # this checks those to a file on GitHub, whose anchors are GitHub's.
    links = re.findall(r"\]\(([^)\s]+)\)", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert [link for link in links if "://" not in link] == []
    missing = []
    for link in links:
        url, _, anchor = link.partition("#")
        if not url.startswith(REPOSITORY_URL):
            continue
        target = ROOT / url[len(REPOSITORY_URL) :]
        text = target.read_text(encoding="utf-8") if target.is_file() else ""
        anchors = {_anchor(heading) for heading in re.findall(r"^#{1,3} (.+)$", text, re.MULTILINE)}
        if not target.is_file() or (anchor and anchor not in anchors):
            missing.append(link)
    assert missing == []


def _guide_pages_by_item(section: str) -> list[list[str]]:
    """Give the pages of the site that each item of the section's lists links to."""
    items = re.split(r"^ *(?:\d+\.|-) ", section, flags=re.MULTILINE)
    links = [
        re.findall(r"\]\(((?:user-guide|widgets|deploying)/[\w-]+\.md(?:#[\w-]+)?)\)", item)
        for item in items
    ]
    # the README has a section of its own for the coding agents
    pages = [[page for page in item if page != "user-guide/coding-agents.md"] for item in links]
    return [item for item in pages if item]


def test_the_readme_and_the_home_page_lead_a_new_user_through_the_same_pages() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    next_steps = readme.partition("\n### Next steps\n")[2].partition("\n##")[0]
    home = (DOCS / "index.md").read_text(encoding="utf-8")
    start = home.partition("\n## Start here\n")[2].partition("\n## ")[0]

    in_readme = _guide_pages_by_item(next_steps.replace(SITE_URL, "").replace(".html", ".md"))
    assert in_readme != []
    assert in_readme == _guide_pages_by_item(start)


def _described_versions(version: str) -> set[str]:
    """Give the minor versions that the skill may describe, for the package's `version`."""
    package = Version(version)
    major, minor = package.release[:2]
    if not package.is_devrelease:
        return {f"{major}.{minor}"}
    # between two releases, the skill may describe the next one already
    return {f"{major}.{minor}", f"{major}.{minor + 1}", f"{major + 1}.0"}


def test_the_skill_names_the_version_of_composeui_it_describes() -> None:
    # an agent compares it with the installed version, to tell that its copy is old
    text = SKILL.read_text(encoding="utf-8")
    (described,) = re.findall(r'^  composeui-version: "(.+)"$', text, re.MULTILINE)
    assert described in _described_versions(composeui.__version__)
    assert f"for ComposeUI {described}." in text
    assert f"newer than {described} " in text


def test_each_public_module_has_its_page_in_the_api_reference() -> None:
    documented = {
        module
        for page in (DOCS / "api").glob("*.md")
        for module in re.findall(
            r"^\.\. automodule:: ([\w.]+)$", page.read_text(encoding="utf-8"), re.MULTILINE
        )
    }
    core = Path(composeui.__file__).parent / "core"
    public = {
        f"composeui.core.{path.stem}"
        for path in core.glob("*.py")
        # `backend` gathers internal names for ComposeUI's backends
        if not path.stem.startswith("_")
        and path.stem != "backend"
        and getattr(importlib.import_module(f"composeui.core.{path.stem}"), "__all__", None) != []
    }
    applications = {backend.value.applications for backend in RendererType}
    assert public | applications <= documented


def _sections(text: str) -> dict[str, str]:
    """Give the text of each `##` section of a page, by heading."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


EXAMPLES_GUIDE = DOCS / "examples-guide.md"
#: each app's path in `src/examples` without `.py`: a module, or a module of a theme's folder;
#: every module of a theme's folder is an app, with its own row in the examples guide, except the
#: parts of an app, such as the model that it computes with
APP_PARTS = {"earthquakes/analysis", "heatsink/solver", "heatsink/thermal"}
EXAMPLE_APPS = sorted(
    {
        path.relative_to(ROOT / "src" / "examples").with_suffix("").as_posix()
        for path in (ROOT / "src" / "examples").glob("**/*.py")
        if path.stem != "__init__"
    }
    - APP_PARTS
)


@pytest.mark.parametrize("example", EXAMPLE_APPS)
def test_each_example_has_its_row_section_and_screenshots_in_the_examples_guide(
    example: str,
) -> None:
    text = EXAMPLES_GUIDE.read_text(encoding="utf-8")
    link = f"[`{example}.py`](../src/examples/{example}.py)"
    code = (ROOT / "src" / "examples" / f"{example}.py").read_text(encoding="utf-8")
    module, stem = example.replace("/", "."), example.replace("/", "_")
    default = re.search(r"default_backend=(?:cui\.)?RendererType\.(\w+)", code)
    row = re.search(rf"^\| {re.escape(link)} \| ([\w ]+) \|", text, re.MULTILINE)
    backend = "web" if default is None else default[1].lower()
    assert row is not None, "its row in the overview"
    assert row[1].split()[0] == backend

    (section,) = [
        section for section in _sections(text).values() if section.lstrip().startswith(link)
    ]
    commands = re.findall(
        rf"^uv run (?:--extra [\w-]+ )*python -m examples\.{re.escape(module)}\b.*$",
        section,
        re.MULTILINE,
    )
    assert commands != []
    # A command without an extra follows the guide's shared installation instructions. The
    # backend's extra comes first, before one that the app needs, such as `report`.
    extras = {"web": "web", "qt": "pyside6", "textual": "tui"}
    for command in commands:
        extra = re.match(r"uv run --extra ([\w-]+) ", command)
        if extra is None:
            if "--backend" in command:
                assert command.partition("#")[2].strip().startswith(f"{backend};")
        else:
            selected = re.search(r"--backend (\w+)", command.partition("#")[0])
            assert extra[1] == extras[backend if selected is None else selected[1]]
    screenshots = re.findall(rf"\]\((images/{stem}-\w+\.png)\)", section)
    assert screenshots != []
    assert [image for image in screenshots if not (DOCS / image).is_file()] == []
    alone = re.findall(rf"^!\[.*\]\((images/{stem}-\w+\.png)\)", section, re.MULTILINE)
    assert alone == [], "put the screenshots side by side, in one table"


#: in the order of a table's columns
BACKENDS = ("web", "qt", "textual")


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_each_table_shows_the_backends_in_one_order(page: Path) -> None:
    headers = re.findall(r"^(\|.+\|)\n\|[ :|-]+\|$", page.read_text(encoding="utf-8"), re.MULTILINE)
    wrong = []
    for header in headers:
        # "A web page", "Desktop web" and "Web" name the web
        backends = [
            name[0].lower()
            for cell in header.split("|")
            if (name := re.search(r"\b(?:[Ww]eb|Qt|Textual)\b", cell))
        ]
        if backends != sorted(backends, key=BACKENDS.index):
            wrong.append(header)
    assert wrong == [], "the columns go in this order: the web, Qt, Textual"


#: the images that a page shows for some backends only, as the text beside them is about these
SHOWN_APART = {
    "widgets/InputView",  # the column "On the web" of a table of views
    "widgets/FormInputView",
    "widgets/MainView",  # the icon in the web's header
    "widgets/ThemeMenu",  # Textual has no such menu: its image is empty
}


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_each_screenshot_stands_beside_those_of_the_other_backends(page: Path) -> None:
    alone = []
    for line in page.read_text(encoding="utf-8").splitlines():
        shown = re.findall(r"\]\(([^)\s]*images/([^)\s]+)-(web|qt|textual)\.png)\)", line)
        for path, name, _backend in shown:
            others = {
                backend
                for backend in BACKENDS
                if (page.parent / path).with_name(f"{Path(name).name}-{backend}.png").is_file()
            }
            beside = [backend for _, other, backend in shown if other == name]
            if name not in SHOWN_APART and [b for b in BACKENDS if b in others] != beside:
                alone.append(path)
    assert alone == [], "show the web's, Qt's and Textual's screenshots in one row, in this order"


def test_the_examples_guide_lists_its_sections() -> None:
    text = EXAMPLES_GUIDE.read_text(encoding="utf-8")
    sections = _sections(text)
    listed = re.findall(r"^- \[(.+)\]\(#([\w-]+)\)$", sections["Contents"], re.MULTILINE)
    headings = [heading for heading in sections if heading != "Contents"]
    assert listed == [(heading, _anchor(heading)) for heading in headings]


#: the Markdown files of the repository: the documentation, and the files of its agents' skills
MARKDOWN = sorted(
    {
        *ROOT.glob("*.md"),
        *(path for path in DOCS.rglob("*.md") if "_build" not in path.parts),
        *(ROOT / ".agents" / "skills").glob("**/*.md"),
        *(ROOT / "benchmarks").glob("*.md"),
    }
)
#: what a line never breaks inside: inline code, a link, an HTML tag, an address
UNBROKEN = re.compile(r"`[^`]*`|!?\[[^\]]*\]\([^)]*\)|<[^>]+>|https?://\S+")
#: the start of a line that a wrap keeps: its indentation and its list marker
LINE_START = re.compile(r"^\s*(?:(?:[-*+]|\d+\.)\s+)?")


def _wrappable_lines(path: Path) -> Iterator[str]:
    """Give the lines of prose longer than 100 characters that a wrap would shorten."""
    lines = path.read_text(encoding="utf-8").splitlines()
    in_front_matter = lines[:1] == ["---"]
    in_code = False
    for number, line in enumerate(lines, 1):
        if in_front_matter:
            in_front_matter = number == 1 or line != "---"
            continue
        if line.lstrip().startswith("```"):
            in_code = not in_code
        if in_code or len(line) <= 100 or line.lstrip().startswith("|"):
            continue
        kept = [False] * len(line)
        for match in UNBROKEN.finditer(line):
            kept[match.start() : match.end()] = [True] * (match.end() - match.start())
        start = LINE_START.match(line)
        assert start is not None  # it matches any line, even with nothing
        breaks = [
            index for index in range(start.end(), 101) if line[index] == " " and not kept[index]
        ]
        # a long address alone on a line is as long as it was: the line can stay
        rest = line[breaks[-1] + 1 :] if breaks else ""
        if breaks and (len(rest) <= 100 or UNBROKEN.fullmatch(rest) is None):
            yield f"{path.relative_to(ROOT).as_posix()}:{number}"


def test_markdown_prose_wraps_at_100_characters() -> None:
    assert [line for path in MARKDOWN for line in _wrappable_lines(path)] == []


@pytest.mark.parametrize(
    "page",
    # the changelog repeats its headings in each release
    [page for page in MARKDOWN if page.name != "CHANGELOG.md"],
    ids=lambda page: page.relative_to(ROOT).as_posix(),
)
def test_each_heading_is_unique_in_its_page(page: Path) -> None:
    # a link to a heading has one target only while no other heading of the page has its anchor
    text = re.sub(
        r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL
    )
    anchors = [_anchor(heading) for heading in re.findall(r"^#{1,3} (.+)$", text, re.MULTILINE)]
    assert sorted({anchor for anchor in anchors if anchors.count(anchor) > 1}) == []


def test_the_docs_link_to_the_repository_s_files_by_relative_path() -> None:
    # Sphinx turns a relative link to a file outside `docs/` into a link to it on GitHub, at
    # the version built (`docs/conf.py`); a URL written by hand stays on `main`
    # `docs/_site/` is copied as it is, for readers off the site
    pages = [
        path for path in MARKDOWN if DOCS in path.parents and DOCS / "_site" not in path.parents
    ]
    assert [
        page.relative_to(ROOT).as_posix()
        for page in pages
        if re.search(
            r"github\.com/ehmoussi/composeui/(?:blob|tree)/", page.read_text(encoding="utf-8")
        )
    ] == []


#: the Makefile's targets that the lists of commands leave out: parts of `lint` and `all`
UNLISTED_TARGETS = {"format", "check_fix", "clean"}


#: the files of the agents' skills: `SKILL.md`, and the ones beside it
SKILL_FILES = sorted((ROOT / ".agents" / "skills").glob("**/*.md"))
#: each session of an agent reads `AGENTS.md` whole: a rule that few tasks need goes in a skill
AGENTS_MAX_LENGTH = 18_000
#: an agent that loads a skill reads its `SKILL.md` whole, and a file beside it only when needed
SKILL_MAX_LENGTH = 20_000


def _without_fences(page: Path) -> str:
    """Give a page's text without its blocks of code, whose lines are no heading and no link."""
    text = page.read_text(encoding="utf-8")
    return re.sub(r"^ *```.*?^ *```", "", text, flags=re.MULTILINE | re.DOTALL)


def test_agents_md_stays_short() -> None:
    assert len((ROOT / "AGENTS.md").read_text(encoding="utf-8")) <= AGENTS_MAX_LENGTH


def test_each_skill_stays_short() -> None:
    lengths = {
        path.parent.name: len(path.read_text(encoding="utf-8"))
        for path in SKILL_FILES
        if path.name == "SKILL.md"
    }
    long = {name: length for name, length in lengths.items() if length > SKILL_MAX_LENGTH}
    assert not long, "move a long table, or a part that few tasks need, to a file beside SKILL.md"


def test_agents_md_says_when_to_load_each_skill() -> None:
    # a skill that the table leaves out holds rules that an agent may never read
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    named = re.findall(r"\| `([\w-]+)` \|$", text, re.MULTILINE)
    assert sorted(named) == [path.parent.name for path in SKILL_FILES if path.name == "SKILL.md"]


def test_each_link_of_a_skill_has_a_target_and_each_of_its_files_a_link() -> None:
    # Sphinx checks the links of the site's pages only
    missing = []
    linked = set()
    for page in SKILL_FILES:
        text = re.sub(r"`[^`\n]*`", "", _without_fences(page))
        for file, anchor in re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)", text):
            target = (page.parent / file).resolve() if file else page
            linked.add(target)
            headings = (
                re.findall(r"^#{1,3} (.+)$", _without_fences(target), re.MULTILINE)
                if target.is_file()
                else []
            )
            if not target.is_file() or (anchor and anchor not in map(_anchor, headings)):
                missing.append(f"{page.relative_to(ROOT).as_posix()}: {file}#{anchor}")
    assert missing == []
    beside = {path.resolve() for path in SKILL_FILES if path.name != "SKILL.md"}
    assert beside <= linked


@pytest.mark.parametrize("page", ["AGENTS.md", "docs/technical-guide/development.md"])
def test_each_list_of_commands_names_each_target_of_the_makefile(page: str) -> None:
    # AGENTS.md and the technical guide keep a copy each: both follow the Makefile
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    targets = {
        target
        for line in re.findall(r"^\.PHONY: (.+)$", makefile, re.MULTILINE)
        for target in line.split()
    }
    commands = re.search(
        r"^## Commands\n\n```bash\n(.*?)^```",
        (ROOT / page).read_text(encoding="utf-8"),
        re.MULTILINE | re.DOTALL,
    )
    assert commands is not None
    listed = {
        target
        for names in re.findall(r"^make ([\w -]+?)\s+#", commands[1], re.MULTILINE)
        for target in names.split()
    }
    assert listed == targets - UNLISTED_TARGETS


#: Markdown in a docstring, which Sphinx reads as reStructuredText: a fence, a link, bold text
#: or a heading
DOCSTRING_MARKDOWN = re.compile(
    r"```|(?<!`)\[[^\]]+\]\([^)]+\)|\*\*[A-Za-z][^*]*\*\*|^#{1,6} ", re.MULTILINE
)


def test_the_docstrings_are_restructured_text() -> None:
    found = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                docstring = ast.get_docstring(node) or ""
                if DOCSTRING_MARKDOWN.search(docstring):
                    found.append(
                        f"{path.relative_to(ROOT).as_posix()}:{getattr(node, 'lineno', 1)}"
                    )
    assert found == []


def _released_lines(changelog: str) -> list[str]:
    """Get the lines of each version's section, without the links at the end, which change."""
    _, _, released = changelog.partition("## [Unreleased]")
    lines = released.splitlines()
    first = next(index for index, line in enumerate(lines) if line.startswith("## ["))
    return [line for line in lines[first:] if line != "" and not line.startswith("[")]


def test_a_change_leaves_the_released_sections_of_the_changelog_as_they_were() -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("the released changelog is in git")  # ty: ignore[too-many-positional-arguments]
    command = [git, "-C", str(ROOT)]

    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 (a command the code builds, no user input)
            [*command, *arguments], capture_output=True, encoding="utf-8", check=False
        )

    # the last release that this branch has, not one tagged since
    tag = run("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*")
    if tag.returncode != 0:
        pytest.skip("no tag here, as in an archive or a shallow clone")  # ty: ignore[too-many-positional-arguments]
    release = tag.stdout.strip()
    published = _released_lines(run("show", f"{release}:CHANGELOG.md").stdout)
    now = _released_lines((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    # a new version's section, not tagged yet, can come before them
    start = now.index(published[0]) if published[0] in now else 0
    changed = [
        line for line in difflib.ndiff(published, now[start:]) if line.startswith(("+ ", "- "))
    ]
    assert changed == [], f"{release} is released: write these lines under Unreleased"
