"""The widget gallery: a card for each public view, on each backend."""

from __future__ import annotations

import datetime
import functools
import importlib
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("numpy")  # the mesh view's sample

import composeui as cui
from composeui.core import view as view_module
from examples import gallery
from examples.gallery import Card, Family, Gallery, SaveRow

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from pytestqt.qtbot import QtBot


def _public_views() -> set[str]:
    """Get the names of the public views that a backend renders, as the widget catalog does."""
    return {
        name
        for name in view_module.__all__
        if isinstance(view := getattr(view_module, name), type)
        and issubclass(view, cui.View)
        # what the catalog reads
        and (getattr(view, "_field_renderer_key", None) or view._renderer_key)  # noqa: SLF001
    }


def _families(main_view: Gallery) -> list[Family]:
    pages = [page for page in main_view.families.pages if isinstance(page, Family)]
    assert len(pages) == len(main_view.families.pages)
    return pages


def _cards(page: Family) -> list[Card]:
    cards = [card for card in page.cards.item_views if isinstance(card, Card)]
    assert len(cards) == len(page.cards.items)
    return cards


def _card(main_view: Gallery, name: str) -> Card:
    return next(
        card
        for page in _families(main_view)
        for card, sample in zip(_cards(page), page.cards.items)
        if sample.name == name
    )


def _views_in(view: cui.View) -> Iterator[cui.View]:
    yield view
    for child in view.children_views:
        yield from _views_in(child)


@pytest.fixture
def main_view() -> Gallery:
    main_view = cui.Application(build_main_view=Gallery).main_view
    main_view.status_bar.timeout = 0
    return main_view


def test_each_public_view_has_a_card_that_shows_it(main_view: Gallery) -> None:
    names = [sample.name for page in _families(main_view) for sample in page.cards.items]
    assert sorted(names) == sorted(_public_views())  # each once
    assert main_view.zones.count.text == f"{len(names)} views"
    # the window's page shows only a label: the window holds its views, outside the pages
    window = [
        main_view,
        *(child for child in main_view.children_views if child is not main_view.families),
    ]
    for page in _families(main_view):
        assert page.badge == str(len(page.cards.items))
        for card, sample in zip(_cards(page), page.cards.items):
            holders = window if isinstance(page, gallery.Window) else [card.sample]
            shown = [view for holder in holders for view in _views_in(holder)]
            assert any(
                type(view).__name__ == sample.name or isinstance(view, getattr(cui, sample.name))
                for view in shown
            ), sample.name
            assert card.code.text == sample.code
            assert card.code.is_visible is bool(sample.code)


def test_the_code_of_a_field_s_card_makes_the_field() -> None:
    samples = [*gallery.field_samples(), *gallery.field_samples("Form", label="Room")]
    options = [*gallery.FIELDS.values(), *({**o, "label": "Room"} for o in gallery.FIELDS.values())]
    for sample, given in zip(samples, options):
        # the names that the shown code uses
        made = eval(sample.code, {"cui": cui, "datetime": datetime, "int": int, "str": str})  # noqa: S307
        assert type(made) is type(sample.make())
        assert {key: getattr(made, key) for key in given} == given, sample.name
    assert len(samples) == len(options)


def test_a_dialog_s_card_opens_it_and_another_card_has_no_open_button(main_view: Gallery) -> None:
    card = _card(main_view, "OkCancelDialogView")
    assert isinstance(card.sample, cui.DialogView)
    assert not card.sample.is_visible
    card.open.clicked.emit()
    assert card.sample.is_visible
    assert not _card(main_view, "ButtonView").open.is_visible


def test_save_writes_a_new_file_and_asks_before_it_replaces_one(
    main_view: Gallery, tmp_path: Path
) -> None:
    row = _card(main_view, "SavePathInputView").sample
    assert isinstance(row, SaveRow)
    file = tmp_path / "inspection.csv"
    row.file.text = str(file)
    row.save.clicked.emit()
    assert file.read_text(encoding="utf-8") == "Room\n"
    file.write_text("kept", encoding="utf-8")
    row.save.clicked.emit()
    assert main_view.replace_file.is_visible
    main_view.replace_file.reject()
    assert file.read_text(encoding="utf-8") == "kept"
    row.save.clicked.emit()
    main_view.replace_file.accept()
    assert file.read_text(encoding="utf-8") == "Room\n"


def test_the_reload_button_reads_the_file_again_or_says_why_it_can_t(
    main_view: Gallery, tmp_path: Path
) -> None:
    field = _card(main_view, "FilePathInputView").sample
    assert isinstance(field, cui.FilePathInputView)
    file = tmp_path / "rooms.csv"
    file.write_text("Room\nStudio\n", encoding="utf-8")
    field.text = str(file)
    field.reload_clicked.emit()
    assert main_view.status_bar.message == f"{file}: 2 lines"
    file.write_text("Room\nStudio\nHall\n", encoding="utf-8")
    field.reload_clicked.emit()
    assert main_view.status_bar.message == f"{file}: 3 lines"
    file.unlink()
    field.reload_clicked.emit()
    assert main_view.notification.message.startswith(f"Can't read {file}: ")


def test_the_window_s_actions_show_a_notification_or_a_message(
    main_view: Gallery, tmp_path: Path
) -> None:
    group = main_view.ribbon.show.messages
    for action in (main_view.messages.notify, main_view.toolbar.notify, group.notify):
        main_view.notification.message = ""
        action.triggered.emit()
        assert main_view.notification.message == "A notification, above the page"
    for action in (main_view.messages.message, group.message):
        main_view.status_bar.message = ""
        action.triggered.emit()
        assert main_view.status_bar.message == "A message in the status bar"
    main_view.toolbar.pick.file_picked.emit(tmp_path)
    assert main_view.status_bar.message == f"Picked {tmp_path}"


def _absent(renderer_type: cui.RendererType) -> set[str]:
    """Get the views that `renderer_type` doesn't render: their cards stay empty there."""
    keys = importlib.import_module(renderer_type.value.renderers).RENDERERS
    return {
        name
        for name in _public_views()
        if (getattr(cls := getattr(cui, name), "_field_renderer_key", None) or cls._renderer_key)
        not in keys
    }


def test_each_page_shows_its_cards_on_the_web(main_view: Gallery) -> None:
    pytest.importorskip("starlette")
    from starlette.testclient import TestClient  # noqa: PLC0415 (the web extra's)

    from composeui.webcore.webapplication import WebApplication  # noqa: PLC0415 (as above)
    from tests.webcore.support import LOCAL_SERVER  # noqa: PLC0415 (as above)

    app = WebApplication(build_main_view=Gallery)
    with TestClient(
        app.create_starlette_app(), base_url=LOCAL_SERVER, headers={"Sec-Fetch-Site": "same-origin"}
    ) as client:
        for page in _families(main_view):
            response = client.get(f"/{page.route}")
            assert response.status_code == 200
            for sample in page.cards.items:
                assert f">{sample.name}<" in response.text  # its frame
                # its code, in an editor that names it
                assert not sample.code or f"{sample.name}.py" in response.text, sample.name
    assert _absent(cui.RendererType.WEB) == set()


def test_each_page_shows_its_cards_on_qt(qtbot: QtBot) -> None:
    pytest.importorskip("qtpy")
    from composeui.qtcore.qtapplication import QtApplication  # noqa: PLC0415 (the pyside6 extra's)
    from composeui.qtcore.qtrenderer import QtWidgetRenderer  # noqa: PLC0415 (as above)

    main_view = QtApplication(build_main_view=Gallery).main_view
    main_view.render(cui.RendererType.QT)
    assert isinstance(main_view.renderer, QtWidgetRenderer)
    qtbot.addWidget(main_view.renderer.qt_object)
    absent = _absent(cui.RendererType.QT)
    for page in _families(main_view):
        main_view.families.navigate(page.route)
        for card, sample in zip(_cards(page), page.cards.items):
            assert card.renderer is not None
            assert (card.sample.renderer is None) is (sample.name in absent), sample.name


@pytest.mark.asyncio
async def test_each_page_shows_its_cards_on_textual(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("textual")
    from textual.pilot import Pilot  # noqa: PLC0415 (the tui extra's)

    from composeui.textualcore.textualapplication import (  # noqa: PLC0415 (the tui extra's)
        TextualApplication,
    )
    from tests.textualcore.support import (  # noqa: PLC0415 (as above)
        _app_of,
        _wait_until,
        _widget,
    )

    main_view = TextualApplication(build_main_view=Gallery).main_view
    absent = _absent(cui.RendererType.TEXTUAL)
    assert absent == {"MapView", "MeshView"}
    # Textual mounts the views of all the pages at the start, more than 1,600 widgets: a busy
    # machine takes longer than the 30 s that the pilot gives it, and `run_test` has no option
    wait_for_screen = functools.partialmethod(
        Pilot._wait_for_screen,  # noqa: SLF001 (the only way to change its limit)
        timeout=240.0,  # a start that hangs still fails
    )
    monkeypatch.setattr(Pilot, "_wait_for_screen", wait_for_screen)
    async with _app_of(main_view).run_test(size=(120, 40)) as pilot:
        pages = _families(main_view)
        for page in pages:
            main_view.families.navigate(page.route)
            cards = _cards(page)

            def shown(page: Family = page) -> bool:
                # the page's first card on the screen, the other pages' hidden
                return all(
                    (_widget(_cards(other)[0]).region.area > 0) is (other is page)
                    for other in pages
                )

            await _wait_until(pilot, shown)
            for card, sample in zip(cards, page.cards.items):
                assert (card.sample.renderer is None) is (sample.name in absent), sample.name
