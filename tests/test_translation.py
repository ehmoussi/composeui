"""Tests for translating views from JSON catalogs."""

from __future__ import annotations

import copy
import enum
import json
from typing import TYPE_CHECKING, Any, Optional

import attrs
import pytest
from attrs import Factory
from hypothesis import given
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core import translation as translation_module
from composeui.core._views.meshes import MeshHoverText, MeshSpot
from composeui.core.application import _add_reference_to_signals
from composeui.core.translation import (
    CATALOGS_DIR,
    T,
    TranslatedText,
    join_text,
    load_catalog,
    no_translation,
    translate_again,
    translator,
)
from composeui.core.translationcheck import shown_texts
from composeui.core.view import (
    Axis,
    BreadcrumbView,
    ButtonView,
    CellType,
    CellWidget,
    ChartView,
    Column,
    Crumb,
    FormComboBoxView,
    FormInputView,
    FormLabel,
    GroupFormView,
    LabelView,
    LanguageMenu,
    MainView,
    Mesh,
    MeshView,
    PageView,
    RecordTableView,
    Router,
    TableView,
    child,
    define_view,
)
from tests.translated import Size, TranslatedMainView

if TYPE_CHECKING:
    from pathlib import Path


def test_a_regional_language_falls_back_on_its_base_language(tmp_path: Path) -> None:
    (tmp_path / "fr.json").write_text('{"Name": "Nom"}', encoding="utf-8")
    (tmp_path / "fr-CA.json").write_text('{"Size": "Grandeur"}', encoding="utf-8")

    assert load_catalog(tmp_path, "fr_BE") == {"Name": "Nom"}
    assert load_catalog(tmp_path, "fr_CA") == {"Size": "Grandeur"}
    assert load_catalog(tmp_path, "de") == {}


def test_the_first_catalog_wins_and_untranslated_text_shows_as_written(tmp_path: Path) -> None:
    app, library = tmp_path / "app", tmp_path / "library"
    app.mkdir()
    library.mkdir()
    (app / "fr.json").write_text('{"Save": "Sauvegarder"}', encoding="utf-8")
    (library / "fr.json").write_text('{"Save": "Enregistrer", "Open": "Ouvrir"}')

    translate = translator("fr", [app, library])

    assert [translate(text) for text in ("Save", "Open", "Exit")] == [
        "Sauvegarder",
        "Ouvrir",
        "Exit",
    ]


def test_text_translated_as_empty_is_still_to_translate(tmp_path: Path) -> None:
    app, library = tmp_path / "app", tmp_path / "library"
    app.mkdir()
    library.mkdir()
    (app / "fr.json").write_text('{"Save": "", "Name": ""}', encoding="utf-8")
    (library / "fr.json").write_text('{"Save": "Enregistrer"}', encoding="utf-8")

    translate = translator("fr", [app, library])

    assert [translate(text) for text in ("Save", "Name")] == ["Enregistrer", "Name"]


def test_a_catalog_not_mapping_text_to_text_is_refused(tmp_path: Path) -> None:
    (tmp_path / "fr.json").write_text('{"Size": 3}', encoding="utf-8")

    with pytest.raises(ValueError, match=r"fr\.json"):
        load_catalog(tmp_path, "fr")


def test_set_language_translates_every_view() -> None:
    view = TranslatedMainView()
    shape = view.shape

    assert view.language == "en"  # the source language, until set

    view.set_language("fr")

    assert view.language == "fr"
    assert shape.title == "Forme"
    assert shape.name.label == "Nom"
    assert shape.size.label == "Taille de la forme"  # the parent's text, not the row's
    assert view.confirm_remove.accept_text == "Supprimer"
    # ComposeUI's own text, from its catalog unless the app's translates it
    assert view.file_menu.title == "Fichier"
    assert view.file_menu.open_file.text == "Ouvrir"
    assert view.file_menu.save.text == "Sauvegarder"
    assert view.confirm_remove.reject_text == "Annuler"


def test_text_the_app_set_outside_retranslate_is_left_alone() -> None:
    view = TranslatedMainView()

    view.set_language("fr")

    assert view.confirm_discard.accept_text == "Discard"


def test_a_choice_keeps_its_value_when_its_labels_change() -> None:
    main_view = TranslatedMainView()
    size = main_view.shape.size
    seen: list[object] = []
    size.value_changed.connect(seen.append)

    main_view.set_language("fr")

    assert size.values == {"Petite": Size.SMALL, "Grande": Size.LARGE}
    assert size.value is Size.LARGE
    assert seen == []


def test_a_message_on_show_follows_the_language() -> None:
    view = TranslatedMainView()
    name = view.shape.name
    assert name.log_message == "A name is mandatory"

    view.set_language("fr")
    assert name.log_message == "Un nom est obligatoire"

    name.text = "Disc"
    name.run_validator()
    view.set_language("en")  # no catalog: as written in the code
    assert name.log_message == ""
    assert name.label == "Name"
    assert view.file_menu.title == "File"


def test_new_keeps_the_language() -> None:
    view = TranslatedMainView()
    _add_reference_to_signals(view, None)
    view.set_language("fr")
    view.shape.name.text = "Disc"
    view.shape.name.run_validator()

    view.file_menu.new.triggered.emit()

    assert view.shape.name.text == ""
    assert view.shape.name.log_message == "Un nom est obligatoire"
    assert view.shape.size.values == {"Petite": Size.SMALL, "Grande": Size.LARGE}
    assert view.file_menu.title == "Fichier"
    assert view.confirm_remove.accept_text == "Supprimer"


class Color(enum.Enum):
    RED = "Red"
    BLUE = "Blue"


@define_view
class ColorRowView(FormComboBoxView[Color]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = self.tr("Color")
        self.values = {self.tr(color.value): color for color in Color}
        self.value = Color.BLUE


@define_view
class PaletteView(GroupFormView):
    color: ColorRowView = Factory(ColorRowView)
    colors: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Palette")
        self.colors.headers = [self.tr("Colors")]
        rows: list[list[str]] = [[self.tr(color.value)] for color in Color]
        self.colors.rows = [*rows, ["#00ff00"]]


def _palette_main_view(directory: Path) -> Any:
    """Build a main view setting its text with `tr` where it's built: no `retranslate`."""
    (directory / "fr.json").write_text(
        json.dumps(
            {
                "Palette": "Palette de couleurs",
                "Color": "Couleur",
                "Red": "Rouge",
                "Blue": "Bleu",
                "Colors": "Couleurs",
                "Picked {color}": "{color} choisie",
                "Untitled": "Sans titre",
            }
        ),
        encoding="utf-8",
    )

    @define_view
    class PaletteMainView(MainView):
        app_title = T("Untitled")
        extension = ".palette"
        translations_dir = directory

        palette: PaletteView = Factory(PaletteView)

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            self.palette.color.value_changed.connect(self.show_color)

        def show_color(self, color: Optional[Color]) -> None:
            if color is not None:
                message = self.tr("Picked {color}").format(color=self.tr(color.value))
                self.status_bar.show_message(message)

    main_view = PaletteMainView()
    main_view.status_bar.timeout = 0
    return main_view


def test_text_set_with_tr_where_the_view_is_built_follows_the_language(
    tmp_path: Path,
) -> None:
    main_view = _palette_main_view(tmp_path)
    palette = main_view.palette

    main_view.set_language("fr")

    assert palette.title == "Palette de couleurs"
    assert palette.color.label == "Couleur"
    assert palette.color.values == {"Rouge": Color.RED, "Bleu": Color.BLUE}
    assert palette.color.value is Color.BLUE
    assert palette.colors.headers == ["Couleurs"]
    assert palette.colors.rows == [["Rouge"], ["Bleu"], ["#00ff00"]]
    # set once by the app, but a language translates it
    assert main_view.title == "Sans titre"

    main_view.set_language("en")

    assert palette.title == "Palette"
    assert palette.colors.rows == [["Red"], ["Blue"], ["#00ff00"]]


def test_formatted_text_follows_the_language_with_its_arguments(tmp_path: Path) -> None:
    main_view = _palette_main_view(tmp_path)
    main_view.show_color(Color.RED)
    assert main_view.status_bar.message == "Picked Red"

    main_view.set_language("fr")
    assert main_view.status_bar.message == "Rouge choisie"

    main_view.set_language("en")
    assert main_view.status_bar.message == "Picked Red"


#: French, for text as written: its arguments by name, in another order, or by position
_FRENCH = {
    "Room": "Pièce",
    "Kitchen": "Cuisine",
    "{n} rooms": "{n} pièces",
    "{a} and {b}": "{b} et {a}",
    "{} of {}": "{} de {}",
    " or ": " ou ",
}

#: the separators of joined text: one translated, one no one translates
_SEPARATORS = (" or ", " · ")

#: text as a tree: a word, a number, or a text formatted or joined with the texts under it
_Text = Any


def _texts() -> st.SearchStrategy[_Text]:
    leaves = st.sampled_from(["Room", "Kitchen", "plain"]) | st.integers(0, 9)
    return st.recursive(
        leaves,
        lambda inner: st.one_of(
            st.tuples(st.just("{n} rooms"), st.lists(inner, min_size=1, max_size=1)),
            st.tuples(
                st.sampled_from(["{a} and {b}", "{} of {}"]),
                st.lists(inner, min_size=2, max_size=2),
            ),
            st.tuples(st.sampled_from(_SEPARATORS), st.lists(inner, max_size=3)),
        ),
        max_leaves=6,
    )


def _as_written(text: _Text) -> Any:
    """Build `text` as an app does: `T` and its `format`, "plain" a str no one translates."""
    if isinstance(text, int):
        return text
    if isinstance(text, str):
        return text if text == "plain" else T(text)
    source, under = text
    values = [_as_written(value) for value in under]
    if source in _SEPARATORS:
        separator = T(source) if source == " or " else source
        return join_text(separator, [str(v) if isinstance(v, int) else v for v in values])
    if source == "{n} rooms":
        return T(source).format(n=values[0])
    return (
        T(source).format(*values)
        if source == "{} of {}"
        else T(source).format(a=values[0], b=values[1])
    )


def _built_in(text: _Text, translate: Any) -> Any:
    """Build `text` straight in the language `translate` translates into; a number as is."""
    if isinstance(text, int):
        return text
    if isinstance(text, str):
        return text if text == "plain" else translate(text)
    source, under = text
    values = [str(_built_in(value, translate)) for value in under]
    if source in _SEPARATORS:
        return (translate(source) if source == " or " else source).join(values)
    if source == "{n} rooms":
        return translate(source).format(n=values[0])
    if source == "{} of {}":
        return translate(source).format(*values)
    return translate(source).format(a=values[0], b=values[1])


@given(st.lists(_texts(), max_size=3), st.sampled_from([list, tuple, dict]))
def test_text_translated_again_is_the_text_built_in_that_language(
    texts: list[_Text], kind: type
) -> None:
    looked_up: set[str] = set()

    def french(text: str) -> str:
        looked_up.add(text)
        return _FRENCH.get(text, text)

    def shown(value: Any) -> Any:
        return value if isinstance(value, int) else str(value)

    written = [_as_written(text) for text in texts]
    # a dict's keys are text too, e.g. a choice's labels
    held: Any = dict(zip([T("Room"), *written], written)) if kind is dict else kind(written)
    for translate in (french, no_translation, french):  # into French, back, then again
        held = translate_again(held, translate)
        expected = [_built_in(text, translate) for text in texts]
        if kind is dict:
            keys = [_built_in("Room", translate), *expected]
            assert {shown(k): shown(v) for k, v in held.items()} == dict(zip(keys, expected))
        else:
            assert [shown(value) for value in held] == expected
        assert type(held) is kind  # a tuple stays a tuple
    # only text as written: a catalog never needs a joined text
    assert looked_up <= _FRENCH.keys()


def test_text_made_from_a_translation_stays_in_its_language(tmp_path: Path) -> None:
    main_view = _palette_main_view(tmp_path)
    label = main_view.palette.color
    label.label = label.tr("Color") + ":"

    main_view.set_language("fr")

    assert label.label == "Color:"


def test_a_copied_translation_remembers_its_text() -> None:
    text = TranslatedText("Rouge {n}", "Red {n}").format(n=TranslatedText("un", "one"))
    joined = join_text(" · ", [text, TranslatedText("Bleu", "Blue")])

    for original, shown, written in (
        (text, "Rouge un", "Red one"),
        (joined, "Rouge un · Bleu", "Red one · Blue"),
    ):
        for copied in (copy.copy(original), copy.deepcopy(original)):
            assert copied == shown
            assert copied.translated(no_translation) == written


def test_formatting_a_joined_text_fails_rather_than_losing_the_language() -> None:
    joined = join_text(" · ", [T("{n} rooms")])

    with pytest.raises(TypeError, match="format the parts"):
        joined.format(n=2)


def test_new_keeps_the_language_of_text_set_where_the_view_is_built(tmp_path: Path) -> None:
    main_view = _palette_main_view(tmp_path)
    _add_reference_to_signals(main_view, None)
    main_view.set_language("fr")

    main_view.file_menu.new.triggered.emit()

    assert main_view.palette.title == "Palette de couleurs"
    assert main_view.palette.color.values == {"Rouge": Color.RED, "Bleu": Color.BLUE}


@define_view
class GalleryPage(PageView):
    route = "gallery"
    page_title = T("Gallery")
    page_section = T("Analysis")

    shapes: TableView = child(TableView, headers=[T("Shape"), "#"])
    draw: ButtonView = child(ButtonView, text=T("Draw"))


@define_view
class GalleryRouter(Router):
    gallery: GalleryPage = Factory(GalleryPage)


def test_text_declared_in_the_class_bodies_follows_the_language(tmp_path: Path) -> None:
    catalog = {
        "Shapes": "Formes",
        "Shape": "Forme",
        "Draw": "Dessiner",
        "Gallery": "Galerie",
        "Analysis": "Analyse",
    }
    (tmp_path / "fr.json").write_text(json.dumps(catalog), encoding="utf-8")

    @define_view
    class GalleryMainView(MainView):
        app_title = T("Shapes")
        extension = ".shapes"
        translations_dir = tmp_path

        router: GalleryRouter = Factory(GalleryRouter)

    main_view = GalleryMainView()
    _add_reference_to_signals(main_view, None)
    page = main_view.router.gallery

    main_view.set_language("fr")

    assert (main_view.title, page.title, page.section) == ("Formes", "Galerie", "Analyse")
    assert (page.shapes.headers, page.draw.text) == (["Forme", "#"], "Dessiner")
    # a new study's views start in the language too
    main_view.file_menu.new.triggered.emit()
    assert (page.shapes.headers, page.draw.text) == (["Forme", "#"], "Dessiner")
    main_view.set_language("en")
    assert (main_view.title, page.title, page.section, page.draw.text) == (
        "Shapes",
        "Gallery",
        "Analysis",
        "Draw",
    )


@attrs.define
class Run:
    name: str


@define_view
class RetryMainView(MainView):
    extension = ".retry"

    tasks: TableView = child(
        TableView, headers=[T("Task")], cell_widgets={0: CellWidget.button(T("Retry"))}
    )
    runs: RecordTableView[Run] = child(
        RecordTableView[Run],
        columns=[Column("name", T("Run"), widget=CellWidget.button(T("Retry")))],
    )


def test_a_cell_button_s_text_follows_the_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "fr.json").write_text(json.dumps({"Retry": "Relancer"}), encoding="utf-8")
    monkeypatch.setattr(RetryMainView, "translations_dir", tmp_path)
    main_view = RetryMainView()

    main_view.set_language("fr")

    assert main_view.tasks.cell_widgets[0].text == "Relancer"
    assert main_view.runs.cell_widgets[0].text == "Relancer"
    main_view.runs.columns = list(main_view.runs.columns)  # built again from the columns
    assert main_view.runs.cell_widgets[0].text == "Relancer"
    main_view.set_language("en")
    assert main_view.tasks.cell_widgets[0].text == "Retry"


@define_view
class MeshMainView(MainView):
    extension = ".mesh"

    size: FormInputView = child(
        FormInputView, label=FormLabel(T("Mesh size"), help=T("The length of an edge"))
    )
    # text the app didn't mark: left as it is
    solver: FormInputView = child(
        FormInputView, label=FormLabel("Solveur", help="Le solveur", help_button_text="Aide")
    )


def test_a_row_s_label_and_its_help_follow_the_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = {"Mesh size": "Taille de maille", "The length of an edge": "La longueur d'une arête"}
    (tmp_path / "fr.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(MeshMainView, "translations_dir", tmp_path)
    main_view = MeshMainView()
    solver_label = main_view.solver.label

    main_view.set_language("fr")

    assert main_view.solver.label is solver_label  # not set again: its renderer not refreshed

    # the "?" button's name from ComposeUI's own catalog
    assert main_view.size.label == FormLabel(
        "Taille de maille", help="La longueur d'une arête", help_button_text="Aide"
    )
    # a label that code gives once the language is set: its "?" button too
    main_view.size.label = FormLabel(main_view.size.tr("Mesh size"), help="")
    assert main_view.size.label.help_button_text == "Aide"
    main_view.set_language("en")
    assert main_view.size.label == FormLabel("Mesh size", help="")


@define_view
class CountMainView(MainView):
    extension = ".count"

    count: LabelView = child(LabelView, text=T("{count} rooms").format(count=1_200_000))
    note: LabelView = child(LabelView, text=T("Click on a room"))


@pytest.mark.parametrize(
    "translation",
    [
        "{nombre} pièces",
        "{count pièces",
        "{} pièces",
        "{count:c} pièces",
        "{count.x} pièces",
        "{count[0]} pièces",
    ],
)
def test_a_translation_that_cannot_be_formatted_shows_the_text_of_the_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    translation: str,
) -> None:
    monkeypatch.setattr(translation_module, "_LOGGED", set())  # whatever other tests logged
    french = {"{count} rooms": translation, "Click on a room": "Cliquez sur une pièce"}
    german = {"{count} rooms": "{count} Zimmer"}
    for language, catalog in {"fr": french, "de": german}.items():
        (tmp_path / f"{language}.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(CountMainView, "translations_dir", tmp_path)
    main_view = CountMainView()
    main_view.set_language("fr")
    assert main_view.count.text == "1200000 rooms"  # as in the code
    assert main_view.note.text == "Cliquez sur une pièce"
    assert len(caplog.records) == 1
    assert translation in caplog.text
    # a text that the app writes in this language, too
    assert main_view.tr("{count} rooms").format(count=1_200_000) == "1200000 rooms"
    assert len(caplog.records) == 1  # once, also for a table that shows it in each row
    # in the app's log file on Textual, not over the app (`logs_in_file`)
    assert {record.name for record in caplog.records} == {"COMPOSEUI"}
    main_view.set_language("de")
    assert main_view.count.text == "1200000 Zimmer"


def test_a_text_formatted_twice_follows_the_language() -> None:
    def french(text: str) -> str:
        return {"{what}: {{number}}": "{what} : n° {{number}}", "Pipe": "Tuyau"}.get(text, text)

    text = T("{what}: {{number}}").format(what=T("Pipe")).format(number=3)
    assert text == "Pipe: 3"
    translated = text.translated(french)
    assert translated == "Tuyau : n° 3"
    assert translated.translated(no_translation) == "Pipe: 3"
    # a mistake of the code, which no translation made
    with pytest.raises(KeyError, match="b"):
        T("{a}").format(a="{b}").format(a=5)


def test_a_mistake_in_a_translation_shows_the_code_s_text_alone_and_is_logged_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(translation_module, "_LOGGED", set())
    french = {"{what} of {name}: {{n}}": "{what} de {name} : {{numéro}}", "Size": "Taille"}
    texts = [
        T("{what} of {name}: {{n}}").format(what=T("Size"), name=name).format(n=3)
        for name in ("a", "b", "c")
    ]
    shown = [text.translated(lambda text: french.get(text, text)) for text in texts]
    assert shown == ["Size of a: 3", "Size of b: 3", "Size of c: 3"]  # nothing in French
    assert len(caplog.records) == 1
    assert "'{what} of {name}: {{n}}'" in caplog.text
    # a second value that the app gives once the text is in the language
    text = T("{what} of {name}: {{n}}").format(what=T("Size"), name="a")
    assert text.translated(lambda text: french.get(text, text)).format(n=3) == "Size of a: 3"
    text = T("{n} in {what}").format(n=3, what=T("Size"))
    french["{n} in {what}"] = "{n} dans {quoi}"
    assert text.translated(lambda text: french.get(text, text)) == "3 in Size"


@define_view
class AgainMainView(MainView):
    extension = ".again"

    rooms: LabelView = child(LabelView)


def test_tr_translates_a_formatted_or_joined_text_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogs = {
        "fr": {"{n} rooms": "{n} pièces", "Rooms": "Pièces"},
        "de": {"{n} rooms": "{n} Zimmer", "Rooms": "Zimmer"},
    }
    for language, catalog in catalogs.items():
        (tmp_path / f"{language}.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(AgainMainView, "translations_dir", tmp_path)
    main_view = AgainMainView()
    text: str = T("{n} rooms").format(n=3)
    for language, shown in (("fr", "3 pièces"), ("de", "3 Zimmer"), ("en", "3 rooms")):
        main_view.set_language(language)
        text = main_view.tr(text)  # also one in another language, such as in `retranslate`
        assert text == shown
    main_view.set_language("fr")
    main_view.rooms.text = main_view.tr(join_text(" · ", [T("Rooms"), text]))
    assert main_view.rooms.text == "Pièces · 3 pièces"
    main_view.set_language("de")
    assert main_view.rooms.text == "Zimmer · 3 Zimmer"
    # what the translation check asks a catalog for: not "3 rooms", nor "A: {n}"
    main_view.rooms.text = main_view.tr(T("{what}: {{n}}").format(what="A").format(n=text))
    shown_ones = shown_texts(main_view)
    assert {"{what}: {{n}}", "{n} rooms"} <= shown_ones
    assert not {"3 rooms", "A: {n}"} & shown_ones


@define_view
class CellsMainView(MainView):
    extension = ".cells"

    mesh: MeshView = child(MeshView)
    note: LabelView = child(LabelView, text=T("Click on a cell"))


def test_a_mistake_in_the_translation_of_a_text_at_the_mouse_stops_no_change_of_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    mesh = Mesh([(0, 0, 0), (1, 0, 0)], {CellType.LINE: [[0, 1]]})
    catalogs = {
        "fr": {
            "Cell: {number}": "Maille : {numéro}",
            "Point: {number}": "Nœud : {number}",
            "Click on a cell": "Cliquez sur une maille",
            "{what}: {{number}}": "{what} : {{numéro}}",
            "No. {number}": "Une maille",
        },
        "de": {"Cell: {number}": "Zelle: {number}"},
    }
    for language, catalog in catalogs.items():
        (tmp_path / f"{language}.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(CellsMainView, "translations_dir", tmp_path)
    main_view = CellsMainView()

    def text() -> str:
        texts = main_view.mesh.hover_texts
        return MeshHoverText(mesh, None, None, "", texts).at(MeshSpot(0, 0, 1))

    main_view.set_language("fr")
    assert text() == "Cell: 0\nNœud : 1"  # the mistake's as in the code
    assert main_view.note.text == "Cliquez sur une maille"
    assert "Maille : {numéro}" in caplog.text
    main_view.set_language("de")
    assert text() == "Zelle: 0\nPoint: 1"

    # a text with a value of the code's: kept in the text as in the code
    cell = main_view.tr("{what}: {{number}}").format(what="Element")
    main_view.mesh.hover_texts = {"cell": cell}
    main_view.set_language("fr")
    assert text() == "Element: 0"

    # a translation that leaves the number out
    main_view.mesh.hover_texts = {"cell": main_view.tr("No. {number}")}
    assert text() == "No. 0"
    assert "Une maille" in caplog.text


@pytest.mark.parametrize("language", [path.stem for path in CATALOGS_DIR.glob("*.json")])
def test_composeui_s_translations_of_the_text_at_the_mouse_can_be_written(
    language: str, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = CellsMainView()
    main_view.set_language(language)
    assert main_view.mesh.hover_texts != MeshView().hover_texts
    assert caplog.text == ""


@define_view
class RunsMainView(MainView):
    extension = ".runs"

    runs: RecordTableView[Run] = child(
        RecordTableView[Run],
        columns=[Column("name", T("Run"), text=lambda name: T("Run {name}").format(name=name))],
    )


def test_a_column_s_text_follows_the_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "fr.json").write_text(json.dumps({"Run {name}": "Calcul {name}"}), encoding="utf-8")
    monkeypatch.setattr(RunsMainView, "translations_dir", tmp_path)
    main_view = RunsMainView()
    main_view.runs.records = [Run("a")]

    main_view.set_language("fr")

    assert main_view.runs.rows == [["Calcul a"]]
    main_view.runs.records = [Run("b")]
    assert main_view.runs.rows == [["Calcul b"]]


@define_view
class RadiiMainView(MainView):
    chart: ChartView = child(ChartView, x=Axis(T("Radius"), unit="mm"))


def test_an_axis_translates_its_title_and_keeps_its_unit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "fr.json").write_text(json.dumps({"Radius": "Rayon"}), encoding="utf-8")
    monkeypatch.setattr(RadiiMainView, "translations_dir", tmp_path)
    main_view = RadiiMainView()

    main_view.set_language("fr")

    assert main_view.chart.x.label == "Rayon (mm)"
    main_view.set_language("en")
    assert main_view.chart.x.label == "Radius (mm)"


@define_view
class TrailMainView(MainView):
    trail: BreadcrumbView = child(
        BreadcrumbView, crumbs=(Crumb(T("Runs"), route="runs"), Crumb("resu.med"))
    )


def test_a_breadcrumb_s_crumbs_and_name_follow_the_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "fr.json").write_text(json.dumps({"Runs": "Calculs"}), encoding="utf-8")
    monkeypatch.setattr(TrailMainView, "translations_dir", tmp_path)
    main_view = TrailMainView()

    main_view.set_language("fr")
    trail = main_view.trail
    assert [crumb.text for crumb in trail.crumbs] == ["Calculs", "resu.med"]
    assert trail.crumbs[0].route == "runs"
    assert trail.label == "Fil d'Ariane"  # ComposeUI's own text
    main_view.set_language("en")
    assert [crumb.text for crumb in trail.crumbs] == ["Runs", "resu.med"]


def test_the_language_menu_offers_the_catalogs_languages(tmp_path: Path) -> None:
    for language in ("fr", "fr-CA", "eo"):
        (tmp_path / f"{language}.json").write_text("{}", encoding="utf-8")

    @define_view
    class LanguagesMainView(MainView):
        translations_dir = tmp_path

        language_menu: LanguageMenu = Factory(LanguageMenu)

    main_view = LanguagesMainView()
    _add_reference_to_signals(main_view, None)
    menu = main_view.language_menu

    # the source's first; a language with no name of its own is named by its code
    assert [action.text for action in menu.actions] == [
        "English",
        "eo",
        "Français",
        "Français (CA)",
    ]
    # "e" and "f" each start two languages: no shortcut picks one
    assert [action.shortcut for action in menu.actions] == [None] * 4
    assert "language_menu" not in main_view.state_data()  # how the app shows, not a study
    main_view.set_language("fr-CA")  # its own catalog: checked rather than French
    assert [action.is_checked for action in menu.actions] == [False, False, False, True]
    # a new study keeps the language, and the menu still switches it
    main_view.file_menu.new.triggered.emit()
    menu.action("fr").triggered.emit()
    assert main_view.language == "fr"
    assert [action.is_checked for action in menu.actions] == [False, False, True, False]
