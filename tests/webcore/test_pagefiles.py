"""Tests of the scripts and the stylesheets that a package's web renderer adds to the page."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import json
from typing import TYPE_CHECKING

import attrs
from typing_extensions import override

import composeui as cui
from composeui.webcore._renderers.forms import WebGroupFormRenderer
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webapplication import WebApplication
from tests.turn import FILES, FOLDER, TurnRenderer, TurnView, install_turn_package
from tests.webcore.support import _Browser, _element, _widget_id

if TYPE_CHECKING:
    from pathlib import Path


@cui.define_view
class _TurnMainView(cui.MainView):
    left: TurnView = cui.child(TurnView, name="left")
    right: TurnView = cui.child(TurnView, name="right")


class _TurnApp(WebApplication[_TurnMainView]):
    def __init__(self, needs: cui.PageNeeds) -> None:
        super().__init__(build_main_view=_TurnMainView, settings=cui.WebSettings(page_needs=needs))
        self.main_views: list[_TurnMainView] = []

    @override
    def setup_session(self, main_view: _TurnMainView) -> None:
        self.main_views.append(main_view)


def _turn(
    folder: Path, needs: cui.PageNeeds, *, is_oob: bool = False
) -> tuple[dict[str, str | None], int]:
    """Get the root of the left widget as the app that agreed to `needs` sends it.

    Then its value, once the page posted 5. `is_oob` gets the root from an answer, not the page.
    """
    install_turn_package(folder)
    app = _TurnApp(needs)
    with _Browser(app.create_starlette_app()) as client:
        html = client.get("/").text
        (main_view,) = app.main_views
        widget_id = _widget_id(main_view.left.renderer)
        address = f"/_composeui/widget/{widget_id}"
        answer = client.post(address, data={"event": "turned", "value": "5"}).text
        return _element(answer if is_oob else html, widget_id).attributes, main_view.left.value


@pytest.mark.usefixtures("packages")
@pytest.mark.parametrize("is_oob", [False, True])
def test_a_package_s_renderer_names_its_files_to_the_page(tmp_path: Path, *, is_oob: bool) -> None:
    root, value = _turn(tmp_path, cui.PageNeeds(), is_oob=is_oob)

    files = json.loads(root["data-page-files"] or "")
    assert [name.rsplit("/", 1)[1] for name in files["scripts"]] == ["steps.js", "turn.js"]
    assert [name.rsplit("/", 1)[1] for name in files["stylesheets"]] == ["turn.css"]
    assert value == 5

    with _Browser(_TurnApp(cui.PageNeeds()).create_starlette_app()) as client:
        script = client.get(files["scripts"][1])
        assert script.content == (FOLDER / "turn.js").read_bytes()
        assert script.headers["content-type"].startswith("text/javascript")
        outside = files["scripts"][1].replace("turn.js", "%2e%2e/knob_files/knob.js")
        assert client.get(outside).status_code == 404
        assert client.get("/_composeui/widget-files/0123456789abcdef/turn.js").status_code == 404


@pytest.mark.usefixtures("packages")
def test_a_package_s_renderer_shows_once_the_app_agrees_to_what_its_scripts_need(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    needs = cui.PageNeeds(images_from=["https://images.example.org"])
    monkeypatch.setattr("composeui.webcore.pagefiles._REFUSED", set())
    monkeypatch.setattr(TurnRenderer, "page_files", attrs.evolve(FILES, needs=needs))

    root, value = _turn(tmp_path / "refused", cui.PageNeeds(workers=True))
    assert root["data-page-files"] == ""
    assert root["data-page-files-message"] == (
        "This widget can't be shown: the app doesn't allow what it needs."
    )
    assert value == 0  # the server takes nothing from a widget that the page doesn't show
    (message,) = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]  # not for each
    assert message.startswith("TurnView doesn't show")
    assert message.endswith(
        "page_needs=cui.PageNeeds(images_from=['https://images.example.org'], workers=True)"
    )

    root, value = _turn(tmp_path / "agreed", needs)
    assert "turn.js" in (root["data-page-files"] or "")
    assert value == 5


@cui.define_view
class _BoxView(cui.GroupFormView):
    press: cui.ButtonView = cui.child(cui.ButtonView, text="Press")


@cui.define_view
class _BoxMainView(cui.MainView):
    box: _BoxView = cui.child(_BoxView, title="Box")


@pytest.mark.parametrize("is_agreed", [False, True])
def test_a_button_in_a_widget_that_the_app_refuses_takes_no_click(
    monkeypatch: pytest.MonkeyPatch, *, is_agreed: bool
) -> None:
    needs = cui.PageNeeds(eval=True)
    # as a package's renderer that starts from the one of a group
    monkeypatch.setattr(
        WebGroupFormRenderer, "page_files", attrs.evolve(FILES, needs=needs), raising=False
    )
    clicks: list[str] = []
    main_view = _BoxMainView()
    main_view.box.press.clicked.connect(lambda: clicks.append("click"))
    app = WebApplication(
        build_main_view=lambda: main_view,
        settings=cui.WebSettings(page_needs=needs if is_agreed else cui.PageNeeds()),
    )
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        address = f"/_composeui/widget/{_widget_id(main_view.box.press.renderer)}"
        answer = client.post(address, data={"event": "click"})

    assert (answer.status_code, clicks) == ((200, ["click"]) if is_agreed else (400, []))


def test_a_renderer_names_only_files_of_its_folder() -> None:
    with pytest.raises(ValueError, match=r"'missing\.js' isn't a"):
        WebFiles(folder=FOLDER, scripts=("missing.js",))
