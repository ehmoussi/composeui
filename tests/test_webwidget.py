"""Tests of the declaration of a widget that a script draws on the web (`WebWidget`)."""

from __future__ import annotations

from pathlib import Path

import attrs
import pytest

import composeui as cui
from composeui.core.registry import web_widget
from composeui.core.webwidget import joined_needs, missing_needs, needs_code


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Give a folder that holds a script, a stylesheet and a hidden script."""
    (tmp_path / "dial.js").write_text("export function mount() {}", encoding="utf-8")
    (tmp_path / "dial.css").write_text("", encoding="utf-8")
    (tmp_path / ".hidden.js").write_text("", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("script", ["missing.js", "dial.css", ".hidden.js", "../dial.js"])
def test_a_web_widget_needs_a_script_of_its_folder(folder: Path, script: str) -> None:
    with pytest.raises(ValueError, match=r"isn't a \.js or \.mjs file of the widget's folder"):
        cui.WebWidget(folder=folder, script=script)


def test_a_web_widget_needs_the_stylesheets_it_names(folder: Path) -> None:
    widget = cui.WebWidget(folder=folder, script="dial.js", stylesheets=("dial.css",))
    assert widget.stylesheets == ("dial.css",)
    with pytest.raises(ValueError, match=r"'dial\.js' isn't a \.css file"):
        cui.WebWidget(folder=folder, script="dial.js", stylesheets=("dial.js",))


def test_a_view_with_a_script_needs_a_renderer_key_with_a_dot(folder: Path) -> None:
    """A key without one is of a view of ComposeUI, whose renderer would show it instead."""
    widget = cui.WebWidget(folder=folder, script="dial.js")
    with pytest.raises(TypeError, match="web needs a renderer_key"):
        cui.define_view(web=widget)

    with pytest.raises(ValueError, match="'label' of a widget needs a dot"):

        @cui.define_view(renderer_key="label", web=widget)
        class _Dial(cui.View):
            pass


def test_an_editable_field_needs_its_signal_and_a_public_name(folder: Path) -> None:
    """Else the app would never know that the page changed it."""
    widget = cui.WebWidget(folder=folder, script="dial.js")

    with pytest.raises(TypeError, match="add the signal angle_changed"):

        @cui.define_view(renderer_key="tests_dial.silent", web=widget)
        class _Silent(cui.View):
            angle: int = attrs.field(default=0, metadata={cui.JS_TWO_WAY: True})

    with pytest.raises(TypeError, match="_angle is private"):

        @cui.define_view(renderer_key="tests_dial.private", web=widget)
        class _Private(cui.View):
            _angle: int = attrs.field(default=0, metadata={cui.JS_TWO_WAY: True})

    assert web_widget("tests_dial.silent") is None


def test_an_event_of_the_script_is_a_public_signal(folder: Path) -> None:
    widget = cui.WebWidget(folder=folder, script="dial.js")

    with pytest.raises(TypeError, match="turns is JS_EVENT, but isn't a signal"):

        @cui.define_view(renderer_key="tests_dial.no_signal", web=widget)
        class _NoSignal(cui.View):
            turns: int = attrs.field(default=0, metadata={cui.JS_EVENT: True})

    with pytest.raises(TypeError, match="_turned is private"):

        @cui.define_view(renderer_key="tests_dial.private_signal", web=widget)
        class _PrivateSignal(cui.View):
            _turned: cui.Signal[int] = attrs.field(
                factory=cui.Signal, metadata={cui.JS_EVENT: True}
            )


def test_the_same_view_defined_again_replaces_its_script_and_another_view_is_refused(
    folder: Path,
) -> None:
    """A reload defines the views again; two packages can't share a key."""
    (folder / "other.js").write_text("", encoding="utf-8")

    def define(script: str) -> cui.WebWidget:
        widget = cui.WebWidget(folder=folder, script=script)

        @cui.define_view(renderer_key="tests_dial.again", web=widget)
        class _Dial(cui.View):
            pass

        return widget

    define("dial.js")
    again = define("other.js")
    assert web_widget("tests_dial.again") == again

    with pytest.raises(ValueError, match="both give a web widget for the renderer key"):

        @cui.define_view(
            renderer_key="tests_dial.again", web=cui.WebWidget(folder=folder, script="dial.js")
        )
        class _Other(cui.View):
            pass


def test_a_web_widget_takes_a_folder_relative_to_where_the_app_starts(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(folder.parent)
    widget = cui.WebWidget(folder=Path(folder.name), script="dial.js")
    assert widget.folder == folder.resolve()


def test_a_site_is_an_address_without_a_path() -> None:
    needs = cui.PageNeeds(
        images_from=["https://Tiles.example.org/", "https://tiles.example.org"],
        fonts_from=["https://*.example.org", "http://10.0.0.7:8000", "https://*"],
        data_from=["wss://live.example.org"],
    )
    assert needs.images_from == ("https://tiles.example.org",)
    assert needs.fonts_from == ("https://*.example.org", "http://10.0.0.7:8000", "https://*")
    assert needs.data_from == ("wss://live.example.org",)


@pytest.mark.parametrize(
    "site",
    [
        "tiles.example.org",
        "https://example.org/tiles",
        "https://example.org; script-src *",
        "https://example.org 'unsafe-eval'",
        "https://example.org\n",
        "https://",
        "https://a.*.org",
        "https://example.org:\u0663",  # a digit that no header holds
        "https://my_host.org",  # the browser matches neither this name nor the next
        "http://[::1]:80",
        "wss://live.example.org",
        "data:",
        "*",
    ],
)
def test_what_isn_t_a_site_is_refused(site: str) -> None:
    """It would end the policy's directive, or open more than the app's developer reads."""
    with pytest.raises(ValueError, match="isn't a site"):
        cui.PageNeeds(images_from=[site])


def test_a_site_given_without_a_list_is_refused() -> None:
    with pytest.raises(TypeError, match=r"such as \['https://example\.org'\]"):
        cui.PageNeeds(images_from="https://example.org")


def test_a_text_doesn_t_open_the_page() -> None:
    """As a settings file or a variable gives it: any text, "False" too, would count as yes."""
    with pytest.raises(TypeError, match="'eval' must be"):
        cui.PageNeeds(eval="False")  # type: ignore[arg-type] # ty: ignore[invalid-argument-type]


def test_the_needs_that_an_app_didn_t_agree_to_and_the_code_that_agrees() -> None:
    agreed = cui.PageNeeds(images_from=["https://a.org"], webassembly=True, eval=True)
    needs = cui.PageNeeds(images_from=["https://b.org", "https://a.org"], webassembly=True)

    assert missing_needs(needs, agreed) == cui.PageNeeds(images_from=["https://b.org"])
    assert missing_needs(agreed, agreed) == cui.PageNeeds()
    code = needs_code(joined_needs(agreed, needs))
    assert code == (
        "cui.PageNeeds(images_from=['https://a.org', 'https://b.org'], webassembly=True, eval=True)"
    )


def test_a_cell_s_key_names_one_folder(
    folder: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The page asks for a cell's files by its key: another folder would give other files."""
    key = f"tests_webwidget.{folder.name}"  # no other run of the test in this process has it
    cell = cui.WebCell(key, folder=folder, script="dial.js")
    assert web_widget(key) is cell
    # made again, as a reload does
    again = cui.WebCell(key, folder=folder, script="dial.js")
    assert web_widget(key) is again

    other = tmp_path_factory.mktemp("other")
    (other / "dial.js").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="both give a web widget"):
        cui.WebCell(key, folder=other, script="dial.js")
    with pytest.raises(ValueError, match="needs a dot"):
        cui.WebCell("cell", folder=folder, script="dial.js")


def test_a_column_that_a_script_draws_has_no_other_widget(folder: Path) -> None:
    cell = cui.WebCell(f"tests_webwidget.{folder.name}", folder=folder, script="dial.js")
    with pytest.raises(ValueError, match="a script draws its cells"):
        cui.Column("history", "History", widget=cui.CellWidget(cui.CellKind.BUTTON), web=cell)
