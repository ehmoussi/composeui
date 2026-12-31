"""What `import composeui` gives an app, and what it loads."""

from __future__ import annotations

import importlib
import pkgutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

import composeui
import composeui.core
from tests.typechecking import REJECTED, check_rejected_lines

if TYPE_CHECKING:
    from pathlib import Path

#: the public modules of `composeui.core` whose names `composeui` leaves out, and why
_LEFT_OUT = {
    "backend": "the internal names that ComposeUI's backends share",
    "registry": "the backends' registry: `composeui` gives its `RendererType` alone",
    "reload": "the reloading of `composeui run --reload`, which no app calls",
    "renderer": "the base of renderers, for a package that adds a backend's renderers",
    "translationcheck": "the command that checks an app's catalogs",
}
#: each public module of `composeui.core` with public names
_MODULES = [
    module.name
    for module in pkgutil.iter_modules(composeui.core.__path__)
    if not module.name.startswith("_")
    and getattr(importlib.import_module(f"composeui.core.{module.name}"), "__all__", [])
]


def test_the_left_out_modules_are_public_modules_of_the_core() -> None:
    assert set(_LEFT_OUT) <= set(_MODULES)


@pytest.mark.parametrize("name", sorted(set(_MODULES) - set(_LEFT_OUT)))
def test_composeui_gives_each_public_name_of_a_module_that_apps_use(name: str) -> None:
    """A module added to the core needs its line in `composeui`, or in `_LEFT_OUT`."""
    module = importlib.import_module(f"composeui.core.{name}")
    missing = [n for n in module.__all__ if n not in composeui.__all__]
    # two modules that give one name must give the same object: `composeui` has one
    other = [n for n in module.__all__ if getattr(composeui, n, None) is not getattr(module, n)]
    assert (missing, other) == ([], [])


def test_importing_composeui_imports_neither_narwhals_nor_urllib_request() -> None:
    """Narwhals takes about 85 ms to import, urllib.request 10 ms: an app that uses them pays."""
    code = (
        "import sys\n"
        "import composeui\n"
        "loaded = [m for m in ('narwhals', 'urllib.request') if m in sys.modules]\n"
        "assert not loaded, f'importing composeui imported {loaded}'\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 (a command the code builds, no user input)


def test_a_type_checker_reads_the_names_of_composeui_with_their_types(tmp_path: Path) -> None:
    """The names are imported, not looked up at run time: a type checker sees each one."""
    source = f"""\
from __future__ import annotations

import composeui as cui


@cui.define_view
class OrderView(cui.VerticalView):
    count: cui.IntInputView = cui.child(cui.IntInputView)


view = OrderView()
view.count.value = 3
view.count.value = "3"  {REJECTED}
cui.IntInputVeiw()  {REJECTED}
"""
    check_rejected_lines(tmp_path, source)
