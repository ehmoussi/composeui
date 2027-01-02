"""A package outside ComposeUI adds a backend of its own, which `run` starts."""

from __future__ import annotations

import copy
import importlib
import os
import pickle
import sys
from typing import TYPE_CHECKING

import pytest

from composeui.core.application import BACKEND_VARIABLE, _Running, run
from composeui.core.model import Model
from composeui.core.registry import (
    Backend,
    RendererType,
    create_renderer,
    forget_views_of,
    has_renderer,
)
from composeui.core.theme import Theme
from composeui.core.view import LabelView, MainView, View, child, define_view
from tests.packages import install_package

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("packages")

#: a backend that prints the labels of the app, and its main view's title
_PAPER = """
from composeui.core.application import Application, ModelApplication
from composeui.core.registry import Backend, RendererType
from composeui.core.renderer import Renderer

PAPER = RendererType("PAPER", Backend("fake_paper", "fake_paper"))


class LabelRenderer(Renderer):
    def render(self):
        self._rendered_object = [self._view.text]


class MainRenderer(Renderer):
    def render(self):
        shown = [view.renderer for view in self._view.children_views if view.renderer is not None]
        self._rendered_object = [line for renderer in shown for line in renderer._rendered_object]


class _Prints:
    backend = PAPER

    def __init__(self, *, theme=None, **options):
        super().__init__(**options)
        self.theme = theme

    def run(self):
        super().run()
        self.render(PAPER)
        print(type(self).__name__, self.main_view.renderer._rendered_object, self.theme)


class PaperApplication(_Prints, Application):
    pass


class PaperModelApplication(_Prints, ModelApplication):
    pass


RENDERERS = {"main": MainRenderer, "label": LabelRenderer}
APPLICATION, MODEL_APPLICATION = PaperApplication, PaperModelApplication
"""

#: a package of widgets that shows its view on that backend too
_STAMPS = """
from fake_paper import LabelRenderer


class StampRenderer(LabelRenderer):
    def render(self):
        self._rendered_object = ["stamp"]


RENDERERS = {"fake_stamps.stamp": StampRenderer}
"""

#: an app's own renderer for that backend, without a package
_SEAL = """
from fake_paper import LabelRenderer


class SealRenderer(LabelRenderer):
    def render(self):
        self._rendered_object = ["seal"]
"""


@define_view(renderer_key="fake_stamps.stamp", qt="fake_stamps.qt:QtStamp")
class _StampView(View):
    """A view that gives a class of its own for Qt only."""


@define_view
class _LetterMainView(MainView):
    extension = ".letter"

    text: LabelView = child(LabelView, text="Dear Ada")
    stamp: _StampView = child(_StampView)


@define_view(renderer_key="fake_app.seal", others={"paper": "fake_seal:SealRenderer"})
class _SealView(View):
    """A view that gives a class of its own for that backend only."""


@define_view
class _SealedMainView(MainView):
    seal: _SealView = child(_SealView)


def _install(
    folder: Path, entry_point: str = "paper = fake_paper:PAPER", name: str = "fake-paper"
) -> None:
    modules = {"fake_paper": _PAPER}
    install_package(folder, name, entry_point, modules, group="composeui.backends")
    sys.path.insert(0, str(folder))


def _set_command_line(monkeypatch: pytest.MonkeyPatch, *arguments: str, variable: str = "") -> None:
    monkeypatch.setattr("sys.argv", ["letter", *arguments])
    monkeypatch.setenv(BACKEND_VARIABLE, variable)
    monkeypatch.setattr(_Running, "backend", None)  # given back after the test
    # a `run` that takes the default by mistake fails, rather than serve the app without end
    monkeypatch.setitem(sys.modules, "composeui.webcore.webapplication", None)


@pytest.mark.parametrize(
    ("arguments", "variable"), [(["--backend", "paper"], "web"), ([], "paper")]
)
def test_run_starts_the_backend_that_a_package_adds(
    arguments: list[str],
    variable: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install(tmp_path)
    install_package(tmp_path, "fake-stamps", "paper = fake_stamps:RENDERERS", {})
    (tmp_path / "fake_stamps.py").write_text(_STAMPS)
    _set_command_line(monkeypatch, *arguments, variable=variable)

    run(_LetterMainView, theme=Theme(radius_box="0"))

    printed = capsys.readouterr().out
    assert printed.startswith("PaperApplication ['Dear Ada', 'stamp'] Theme(")
    # for a process that the app starts again
    assert os.environ[BACKEND_VARIABLE] == "paper"


def test_an_app_takes_as_its_default_a_backend_that_no_package_declares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "fake_paper.py").write_text(_PAPER)
    monkeypatch.syspath_prepend(tmp_path)
    paper = importlib.import_module("fake_paper").PAPER

    for arguments in ([], ["--backend", "paper"]):
        _set_command_line(monkeypatch, *arguments)
        run(_LetterMainView, build_model=Model, default_backend=paper)

    # without a renderer for the stamp, the backend leaves it out
    assert capsys.readouterr().out == "PaperModelApplication ['Dear Ada'] None\n" * 2
    _set_command_line(monkeypatch, "--backend", "gone")
    with pytest.raises(SystemExit):
        run(_LetterMainView, default_backend=paper)
    assert "(choose from 'qt', 'textual', 'web', 'paper')" in capsys.readouterr().err


def test_an_app_gives_its_own_class_for_the_backend_of_a_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _install(tmp_path)
    (tmp_path / "fake_seal.py").write_text(_SEAL)
    _set_command_line(monkeypatch, "--backend", "paper")

    run(_SealedMainView)

    assert capsys.readouterr().out == "PaperApplication ['seal'] None\n"


@pytest.mark.parametrize(
    ("base", "name", "warning"),
    [
        (
            View,
            "papper",
            "for _Typo ({key}). It names one for papper: no installed package adds it.",
        ),
        (LabelView, "papper", "for _Typo ({key}). It names one for papper: no installed package"),
        (View, "ink", "for _Typo ({key}).\n"),
        (LabelView, "ink", None),  # shown as a label on purpose: its class is for another backend
    ],
)
def test_the_log_gives_the_wrong_name_of_a_backend(
    base: type[View],
    name: str,
    warning: str | None,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _install(tmp_path)
    install_package(tmp_path, "fake-ink", "ink = fake_ink:INK", {}, group="composeui.backends")
    paper = importlib.import_module("fake_paper").PAPER
    key = f"fake_typo.{base.__name__}_{name}"
    typo = define_view(renderer_key=key, others={name: "fake_seal:SealRenderer"})(
        type("_Typo", (base,), {})
    )

    shown = [create_renderer(paper, key, typo()) for _ in range(2)]  # the log says it once
    assert [renderer is not None for renderer in shown] == [base is LabelView] * 2
    if warning is None:
        assert caplog.text == ""
    else:
        assert (
            caplog.text.count(f"The paper backend has no renderer {warning.format(key=key)}") == 1
        )


def test_a_reload_that_fails_takes_back_the_classes_given_for_the_backend_of_a_package(
    tmp_path: Path,
) -> None:
    _install(tmp_path)
    (tmp_path / "fake_seal.py").write_text(_SEAL)
    paper = importlib.import_module("fake_paper").PAPER
    card = RendererType("CARD", paper.value)  # no view names it before the new code

    take_back = forget_views_of({__name__})
    assert not has_renderer(paper, "fake_app.seal")
    define_view(renderer_key="fake_app.new", others={"card": "fake_seal:SealRenderer"})(
        type("_NewView", (View,), {})
    )
    assert has_renderer(card, "fake_app.new")
    take_back()

    assert has_renderer(paper, "fake_app.seal")
    assert not has_renderer(card, "fake_app.new")


@pytest.mark.parametrize("name", ["papers", ""])
def test_run_names_the_backends_of_the_packages_for_an_unknown_one(
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install(tmp_path)
    _set_command_line(monkeypatch, "--backend", name)

    with pytest.raises(SystemExit) as stopped:
        run(_LetterMainView)

    assert stopped.value.code == 2
    message = f"invalid choice: {name!r} (choose from 'qt', 'textual', 'web', 'paper')"
    assert message in capsys.readouterr().err


def test_run_names_what_the_backend_of_a_package_lacks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lacking = Backend("fake_gone", "fake_gone", packages=("sys", "fake_toolkit"))
    _set_command_line(monkeypatch)

    with pytest.raises(SystemExit):
        run(_LetterMainView, default_backend=RendererType("GONE", lacking))

    assert capsys.readouterr().err.endswith("the gone backend needs fake_toolkit\n")


def test_a_package_can_t_replace_a_backend_of_composeui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _install(tmp_path, "web = fake_paper:PAPER")
    (tmp_path / "fake_paper.py").write_text("raise RuntimeError('loaded')")
    _set_command_line(monkeypatch, "--backend", "web")

    # the web's own import error, not the one of the package
    with pytest.raises((SystemExit, ImportError)):
        run(_LetterMainView, default_backend=RendererType.TEXTUAL)

    _set_command_line(monkeypatch, "--backend", "gone")
    with pytest.raises(SystemExit):
        run(_LetterMainView)
    assert "(choose from 'qt', 'textual', 'web')" in capsys.readouterr().err


def test_a_copy_of_a_backend_is_the_backend(tmp_path: Path) -> None:
    """An app compares it with ``is``, also in a job that runs in another process."""
    _install(tmp_path)
    for backend in (*RendererType, importlib.import_module("fake_paper").PAPER):
        assert copy.copy(backend) is backend
        assert copy.deepcopy([backend])[0] is backend
        assert pickle.loads(pickle.dumps(backend)) is backend  # noqa: S301 (made here)
    undeclared = RendererType("INK", Backend("fake_ink", "fake_ink"))
    assert pickle.loads(pickle.dumps(undeclared)).value == undeclared.value  # noqa: S301 (made here)


@pytest.mark.parametrize(
    ("entry_point", "error"),
    [
        ("ink = fake_paper:PAPER", r"fake-paper adds the backend 'ink' with RendererType\.PAPER"),
        ("paper = fake_paper:RENDERERS", "fake-paper adds the backend 'paper' with {'main'"),
    ],
)
def test_an_entry_point_gives_the_backend_of_its_name(
    entry_point: str, error: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(tmp_path, entry_point)
    _set_command_line(monkeypatch, "--backend", entry_point.split(" ", maxsplit=1)[0])

    with pytest.raises(ValueError, match=error):
        run(_LetterMainView)


def test_two_distributions_can_t_add_the_same_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(tmp_path)
    _install(tmp_path, name="fake-paper-fork")
    _set_command_line(monkeypatch, "--backend", "paper")

    with pytest.raises(ValueError, match="both add the backend 'paper'"):
        run(_LetterMainView)
