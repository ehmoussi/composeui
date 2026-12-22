"""The translation of a whole app on Qt: its form in French, its language menu and studies."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

pytest.importorskip("PySide6")
from composeui.qtcore.qtapplication import QtApplication
from tests.pipeform import EdgeType, Material, PipeMainView

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def app() -> QtApplication[PipeMainView]:
    """Create app."""
    return QtApplication(build_main_view=PipeMainView)


def test_the_pipe_form_in_french(app: QtApplication[PipeMainView]) -> None:
    view = app.main_view
    view.status_bar.timeout = 0
    pipe_form = view.pages.inputs.pipe_form
    pipe_form.incident_pipe.radius.value = 80.0
    pipe_form.validate()

    view.set_language("fr")

    assert pipe_form.main_pipe.title == "Conduite principale"
    assert pipe_form.name.log_message == "Un nom est obligatoire"
    assert pipe_form.log_view.log_message == (
        "- Le rayon incident ne peut pas dépasser le rayon principal : (80.0 > 50.0)"
    )
    assert list(pipe_form.edge_type.values) == ["Normale", "Chanfrein", "Congé"]
    assert view.pages.results.summary.headers == ["Conduite", "Rayon", "Largeur", "Demi-longueur"]
    assert [row[0] for row in view.pages.results.summary.rows] == [
        "Conduite principale",
        "Conduite incidente",
    ]
    pipe_form.edge_type.value = EdgeType.Fillet
    pipe_form.edge_type.value_changed.emit(EdgeType.Fillet)
    assert view.status_bar.message == "Type d'arête changé : Congé"


def test_a_study_saved_in_french_opens_in_english(tmp_path: Path) -> None:
    french = PipeMainView()
    french.set_language("fr")
    french.pages.inputs.pipe_form.edge_type.value = EdgeType.Chamfer
    french.pages.inputs.pipe_form.material.value = Material.Copper
    filepath = tmp_path / "study.pipe"
    french.save_state(filepath)

    english = PipeMainView()
    english.load_state(filepath)

    pipe_form = english.pages.inputs.pipe_form
    assert pipe_form.edge_type.value is EdgeType.Chamfer
    assert pipe_form.material.value is Material.Copper
    assert pipe_form.main_pipe.title == "Main Pipe"


def test_the_language_menu_switches_the_language_and_checks_it(
    app: QtApplication[PipeMainView],
) -> None:
    view = app.main_view
    menu = view.language_menu
    assert (menu.action("en").is_checked, menu.action("fr").is_checked) == (True, False)

    menu.action("fr").triggered.emit()

    assert view.language == "fr"
    assert menu.title == "Langue"
    assert view.pages.inputs.pipe_form.main_pipe.title == "Conduite principale"
    # a language is named in itself, whatever the app's
    assert (menu.action("en").text, menu.action("fr").text) == ("English", "Français")
    assert (menu.action("en").is_checked, menu.action("fr").is_checked) == (False, True)

    menu.action("fr").triggered.emit()  # the checked language again: still checked
    assert (menu.action("en").is_checked, menu.action("fr").is_checked) == (False, True)

    menu.action("en").triggered.emit()
    assert view.pages.inputs.pipe_form.main_pipe.title == "Main Pipe"
    assert (menu.action("en").is_checked, menu.action("fr").is_checked) == (True, False)


def test_a_regional_language_checks_its_base_language() -> None:
    view = PipeMainView()

    view.set_language("fr-CA")

    assert view.language_menu.action("fr").is_checked is True
    assert view.language_menu.action("en").is_checked is False


def test_the_language_is_not_study_data(tmp_path: Path) -> None:
    french = PipeMainView()
    french.language_menu.action("fr").triggered.emit()
    filepath = tmp_path / "study.pipe"
    french.save_state(filepath)

    english = PipeMainView()
    english.load_state(filepath)

    assert english.language_menu.action("en").is_checked is True
    assert english.language_menu.action("fr").is_checked is False
