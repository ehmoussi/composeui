# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[web]>=0.7", "numpy>=1.22", "typing-extensions>=4.12"]
# ///
"""Every public view of ComposeUI, a page per family, each view above the code that makes it.

Run ``uv run gallery.py`` for the web. For Qt or Textual, add the backend's extra and
``--backend qt`` or ``--backend textual``, as the examples guide says. On a backend that doesn't
render a view, such as the map and the 3D view on Textual, its card shows only its code.

The window shows the views that belong to it: the menus, the toolbar, the ribbon, the sidebar
that lists the pages, the status bar with its zones, and the notification.
"""

from __future__ import annotations

import datetime as dt
import functools
import inspect
import math
import textwrap
from pathlib import Path
from typing import Any, Callable, Optional

import attrs
import numpy as np
from typing_extensions import override

import composeui as cui

DAY = dt.date(2026, 5, 14)
WINGS = {"North": "north", "South": "south"}
#: the options of each field: the Fields page shows the field, and the Forms page its form row
FIELDS: dict[str, dict[str, Any]] = {
    "InputView": {"text": "Meeting room"},
    "PasswordInputView": {"text": "north-wing"},
    "TextAreaView": {"text": "Windows face the courtyard.\nOpen weekdays from 9 to 5."},
    "ParsedInputView": {"parse": int, "format": str, "value": 12},
    "FloatInputView": {"value": 21.5, "unit": "°C"},
    "IntInputView": {"value": 12, "unit": "h"},
    "DateInputView": {"value": DAY},
    "DateRangeInputView": {"value": (DAY, dt.date(2026, 5, 18))},
    "FilePathInputView": {"text": "rooms.csv"},
    "SavePathInputView": {"text": "inspection.csv"},
    "FolderPathInputView": {"text": "reports"},
    "FileUploadView": {},
    "SliderView": {"value": 40},
    "FloatSliderView": {"value": 0.4},
    "RangeSliderView": {"value": (25, 75)},
    "FloatRangeSliderView": {"value": (0.2, 0.8)},
    "CheckBoxView": {"text": "Include archived rooms", "is_checked": True},
    "RadioGroupView": {"values": WINGS, "value": "north"},
    "ComboBoxView": {"values": WINGS, "value": "north"},
    "CheckListView": {"values": WINGS, "selected": ["north"]},
    "MultiComboBoxView": {"values": WINGS, "selected": ["north"]},
}


@attrs.frozen
class Sample:
    """A card of the gallery: the name of its view's class, what makes it, and that code."""

    name: str
    make: Callable[[], cui.View]
    code: str


def field_samples(prefix: str = "", **extra: Any) -> list[Sample]:
    """Get a sample of each field of `FIELDS`, or of its form row with the prefix ``Form``."""
    samples = []
    for name, options in FIELDS.items():
        cls, given = getattr(cui, prefix + name), {**extra, **options}
        code = ", ".join(f"{k}={v.__name__ if callable(v) else repr(v)}" for k, v in given.items())
        make = functools.partial(cls, **given)
        samples.append(Sample(cls.__name__, make, f"cui.{cls.__name__}({code})"))
    return samples


@cui.define_view
class SampleForm(cui.FormView):
    field: cui.FormRowView


@cui.define_view
class Card(cui.VerticalView):
    """A view in a frame titled with its class, and the code that makes it."""

    sample: cui.View = cui.child(cui.LabelView)
    open: cui.ButtonView = cui.child(cui.ButtonView, text="Open", is_visible=False)
    code: cui.TextEditorView = cui.child(cui.TextEditorView, language="python", is_read_only=True)


@cui.define_view
class Cards(cui.ListView[Sample]):
    @override
    def build_item(self, item: Sample) -> cui.View:
        sample = item.make()
        if isinstance(sample, cui.FormRowView):  # a form row shows in a form
            sample = SampleForm(field=sample)
        card = Card(frame=cui.Frame(title=item.name), sample=sample)
        # a height of its own: else it takes the page's spare height, which grows with each card
        card.code.text, card.code.height = item.code, 20 * (item.code.count("\n") + 2)
        card.code.is_visible, card.code.export_filename = bool(item.code), f"{item.name}.py"
        if isinstance(sample, cui.DialogView):
            card.open.is_visible = True
            card.open.clicked.connect(sample.open)
        return card


@cui.define_view
class Family(cui.PageView):
    """A page of the views of a family: each method named after a view makes one."""

    cards: Cards = cui.child(Cards)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.cards.items = self.samples()
        self.badge = str(len(self.cards.items))

    def samples(self) -> list[Sample]:
        return [
            Sample(
                name.title().replace("_", ""),
                getattr(self, name),
                textwrap.dedent(inspect.getsource(method)),
            )
            for name, method in vars(type(self)).items()
            if name.endswith(("_view", "_form", "_dialog"))
        ]


@cui.define_view
class SaveRow(cui.HorizontalView):
    """A save path and its button, which asks before it replaces a file."""

    file: cui.SavePathInputView = cui.child(cui.SavePathInputView, text="inspection.csv")
    save: cui.ButtonView = cui.child(cui.ButtonView, text="Save")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.save.clicked.connect(self._save)

    def _save(self, main_view: cui.MainView) -> None:
        main_view.write_file(self.file, lambda path: path.write_text("Room\n", encoding="utf-8"))


@cui.define_view
class Fields(Family):
    route = "fields"
    page_title = "Fields"

    @override
    def samples(self) -> list[Sample]:
        own = {sample.name: sample for sample in super().samples()}
        return [own.pop(s.name, s) for s in field_samples()] + list(own.values())

    def file_path_input_view(self) -> cui.FilePathInputView:
        field = cui.FilePathInputView(text="rooms.csv", has_reload=True)

        def read(main_view: cui.MainView) -> None:
            try:
                lines = field.path.read_text(encoding="utf-8").count("\n") if field.path else 0
            except (OSError, UnicodeDecodeError) as error:
                main_view.notify(f"Can't read {field.text}: {error}", cui.LogType.ERROR)
            else:
                main_view.status_bar.show_message(f"{field.text}: {lines} lines")

        field.reload_clicked.connect(read)
        return field

    def save_path_input_view(self) -> cui.HorizontalView:
        return SaveRow()

    def switch_view(self) -> cui.SwitchView:
        return cui.SwitchView(text="Include archived rooms", is_checked=True)

    def text_editor_view(self) -> cui.TextEditorView:
        code = "def capacity(rooms):\n    return sum(room.capacity for room in rooms)"
        return cui.TextEditorView(text=code, language="python", height=120)


@cui.define_view
class RoomForm(cui.GroupFormView):
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Room name", text="Meeting room")
    capacity: cui.FormIntInputView = cui.child(cui.FormIntInputView, label="Capacity", value=12)


@cui.define_view
class Forms(Family):
    route = "forms"
    page_title = "Forms"

    @override
    def samples(self) -> list[Sample]:
        return super().samples() + field_samples("Form", label="Room details")

    def form_view(self) -> cui.FormView:
        return SampleForm(field=cui.FormInputView(label="Room name", text="Meeting room"))

    def group_form_view(self) -> cui.GroupFormView:
        return RoomForm(title="Room details")


@cui.define_view
class More(cui.MenuButtonView):
    export: cui.ActionView = cui.child(cui.ActionView, text="Export")
    reset: cui.ActionView = cui.child(cui.ActionView, text="Reset")


@cui.define_view
class Buttons(Family):
    route = "buttons"
    page_title = "Buttons and links"

    def button_view(self) -> cui.ButtonView:
        return cui.ButtonView(text="Apply filters")

    def download_view(self) -> cui.DownloadView:
        report = b"Inspection saved"
        return cui.DownloadView(
            text="Download report", filename="report.txt", content=lambda: report
        )

    def menu_button_view(self) -> cui.MenuButtonView:
        return More(text="More")

    def link_view(self) -> cui.LinkView:
        return cui.LinkView(text="Charts", route="charts")

    def breadcrumb_view(self) -> cui.BreadcrumbView:
        return cui.BreadcrumbView(
            crumbs=(cui.Crumb("Fields", route="fields"), cui.Crumb("Buttons"))
        )


@cui.define_view
class Content(Family):
    route = "content"
    page_title = "Text and results"

    def label_view(self) -> cui.LabelView:
        return cui.LabelView(text="North wing", role=cui.TextRole.TITLE)

    def markdown_view(self) -> cui.MarkdownView:
        return cui.MarkdownView(text="## Inspection\n\n- Meeting room\n- Studio")

    def image_view(self) -> cui.ImageView:
        logo = Path(cui.__file__).parent / "images" / "composeui.svg"
        return cui.ImageView(image=logo, description="ComposeUI logo", height=96)

    def metric_view(self) -> cui.MetricView:
        return cui.MetricView(label="Rooms inspected", value="24", delta=3)

    def progress_bar_view(self) -> cui.ProgressBarView:
        return cui.ProgressBarView(value=65)

    def console_view(self) -> cui.ConsoleView:
        console = cui.ConsoleView()
        console.append("Checking rooms...\n3 rooms found\nInspection complete")
        return console

    def log_view(self) -> cui.LogView:
        return cui.LogView(log_message="Enter a room name", log_type=cui.LogType.ERROR)


@attrs.frozen
class Room:
    name: str
    capacity: int


ROOMS = [Room("Meeting room", 12), Room("Studio", 8), Room("Workshop", 20)]
COLUMNS = {"name": "Room", "capacity": "Capacity"}


@cui.define_view
class Tables(Family):
    route = "tables"
    page_title = "Tables"

    def table_view(self) -> cui.TableView:
        return cui.TableView(
            headers=["Room", "Capacity", "Wing", "Temperature"],
            rows=[["Meeting room", "12", "North", "Chart"], ["Studio", "8", "", "Chart"]],
            header_groups=[cui.HeaderGroup("Room", column=0, column_count=2)],
            row_headers=["1", "2"],
            cell_styles={(0, 2): cui.CellStyle(row_span=2)},  # North for both rooms
            cell_widgets={3: cui.CellWidget.link("charts")},  # to the Charts page
        )

    def record_table_view(self) -> cui.RecordTableView[Room]:
        columns = [cui.Column(key, text) for key, text in COLUMNS.items()]
        return cui.RecordTableView(columns=columns, records=ROOMS)

    def source_table_view(self) -> cui.SourceTableView:
        return cui.SourceTableView(source=cui.ListSource(Room, COLUMNS, ROOMS))

    def tree_view(self) -> cui.TreeView:
        north = cui.TreeNode("North wing", children=[cui.TreeNode("Studio"), cui.TreeNode("Hall")])
        return cui.TreeView(nodes=[north, cui.TreeNode("South wing")], expanded=[("North wing",)])


@cui.define_view
class Charts(Family):
    route = "charts"
    page_title = "Charts"

    def chart_view(self) -> cui.ChartView:
        hours = [9, 10, 11, 12, 13]
        series: list[cui.AnySeries] = [
            cui.Series.line("Studio", hours, [19, 20, 22, 21, 21], fill=True, fill_color="#dde6f5"),
            cui.Series.line("Hall", hours, [17, 18, math.nan, 20, 19], style=cui.LineStyle.DASHED),
            cui.Series.line("Heating", hours, [18, 18, 20, 20, 18], step=True),
            cui.Series.scatter("Readings", [9.5, 11.5, 12.5], [19.4, 21.8, 21.2], color="#cc6677"),
        ]
        return cui.ChartView(title="Room temperature", series=series, height=225)

    def pie_chart_view(self) -> cui.PieChartView:
        slices = [cui.Slice("Ground", 12), cui.Slice("First", 8)]
        return cui.PieChartView(title="Rooms by floor", slices=slices, hole=0.4, height=235)

    def heatmap_view(self) -> cui.HeatmapView:
        values = ((2, 6, 4), (5, 3, 8), (2, 4, 7))
        grid = cui.HeatmapGrid(values, ("Mon", "Tue", "Wed"), ("AM", "Noon", "PM"))
        return cui.HeatmapView(title="Occupancy", grid=grid, show_values=True, height=225)

    def color_legend_view(self) -> cui.ColorLegendView:
        return cui.ColorLegendView(title="Temperature (°C)", low=16, high=28)

    def color_scale_form(self) -> cui.ColorScaleForm:
        return cui.ColorScaleForm(initial=cui.ColorScale.sequential(bands=6))


@cui.define_view
class Graphics(Family):
    route = "graphics"
    page_title = "Maps, drawings and 3D"

    def map_view(self) -> cui.MapView:
        stations = [
            ("Gare du Nord", 48.881, 2.355, 12),
            ("Gare de Lyon", 48.844, 2.374, 4),
            ("Gare Montparnasse", 48.841, 2.320, 7),
            ("Gare Saint-Lazare", 48.876, 2.325, 9),
        ]
        points: list[cui.MapPoint] = [
            cui.MapMarker(latitude=y, longitude=x, value=bikes, radius=9, text=name)
            for name, y, x, bikes in stations
        ]
        return cui.MapView(
            title="Bikes at the stations",
            points=points,
            point_opacity=1,
            legend_title="Bikes",
            height=230,
        )

    def drawing_view(self) -> cui.DrawingView:
        room = cui.PolygonShape([(0, 0), (5, 0), (5, 3), (0, 3)], color="#4477aa")
        return cui.DrawingView(shapes=[room, cui.DimensionShape((0, 0), (5, 0), "5 m")], height=200)

    def mesh_view(self) -> cui.MeshView:
        x, y = np.meshgrid(np.linspace(0, 5, 11), np.linspace(0, 3, 7))
        points = np.column_stack([x.ravel(), y.ravel(), np.zeros(x.size)])
        n = np.arange(x.size).reshape(x.shape)  # the points' numbers, row by row
        quads = np.stack([n[:-1, :-1], n[:-1, 1:], n[1:, 1:], n[1:, :-1]], axis=-1).reshape(-1, 4)
        distance = cui.MeshField(np.hypot(x - 2.5, y - 1.5).ravel(), cui.FieldLocation.POINTS)
        floor = cui.Mesh(points, {cui.CellType.QUAD: quads}, fields={"Distance (m)": distance})
        about = "A floor of 5 m by 3 m, colored by the distance to its center."
        return cui.MeshView(
            title="Floor", mesh=floor, shown_field="Distance (m)", description=about, height=250
        )


@cui.define_view
class Column(cui.VerticalView):
    name: cui.LabelView = cui.child(cui.LabelView, text="North wing")
    inspect: cui.ButtonView = cui.child(cui.ButtonView, text="Inspect")


@cui.define_view
class Row(cui.HorizontalView):
    apply: cui.ButtonView = cui.child(cui.ButtonView, text="Apply")
    reset: cui.ButtonView = cui.child(
        cui.ButtonView, text="Reset", variant=cui.ButtonVariant.SECONDARY
    )


@cui.define_view
class Grid(cui.GridView):
    room: cui.LabelView = cui.grid_cell((0, 0), cui.LabelView, text="Room")
    name: cui.InputView = cui.grid_cell((0, 1), cui.InputView, text="Meeting room")
    capacity: cui.LabelView = cui.grid_cell((1, 0), cui.LabelView, text="Capacity")
    count: cui.IntInputView = cui.grid_cell((1, 1), cui.IntInputView, value=12)


@cui.define_view
class Panes(cui.SplitterView):
    rooms: Column = cui.child(Column, frame=cui.Frame(title="Rooms"))
    details: Column = cui.child(Column, frame=cui.Frame(title="Details"))


@cui.define_view
class Details(cui.ExpanderView):
    message: cui.LabelView = cui.child(cui.LabelView, text="Windows face the courtyard")


@cui.define_view
class Note(cui.TabPage):
    text: cui.LabelView = cui.child(cui.LabelView, text="North wing ready for inspection")


@cui.define_view
class Tabs(cui.TabView):
    overview: Note = cui.child(Note, title="Overview")
    results: Note = cui.child(Note, title="Results")


@cui.define_view
class RoomList(cui.ListView[Room]):
    @override
    def build_item(self, item: Room) -> cui.View:
        return cui.LabelView(text=f"{item.name}: {item.capacity} people")


@cui.define_view
class Layouts(Family):
    route = "layouts"
    page_title = "Layouts"

    @override
    def samples(self) -> list[Sample]:
        return [*super().samples(), Sample("TabPage", Tabs, inspect.getsource(Note))]

    def horizontal_view(self) -> cui.HorizontalView:
        return Row(frame=cui.Frame(title="Actions"))

    def vertical_view(self) -> cui.VerticalView:
        return Column(frame=cui.Frame(title="Room"))

    def grid_view(self) -> cui.GridView:
        return Grid(frame=cui.Frame(title="Room details"))

    def splitter_view(self) -> cui.SplitterView:
        return Panes()

    def expander_view(self) -> cui.ExpanderView:
        return Details(title="Room details", is_expanded=True)

    def tab_view(self) -> cui.TabView:
        return Tabs()

    def list_view(self) -> cui.ListView[Room]:
        rooms = RoomList()
        rooms.items = ROOMS
        return rooms


@cui.define_view
class Preview(cui.ContentDialogView[cui.LabelView]):
    preview: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Preview")


@cui.define_view
class PlanDialog(cui.BlankDialogView[cui.LabelView]):
    print_plan: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Print")
    close: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Close", closes=True)


@cui.define_view
class Dialogs(Family):
    route = "dialogs"
    page_title = "Dialogs"

    def dialog_view(self) -> cui.DialogView:
        return cui.DialogView(title="Inspection", text="Inspection saved.")

    def ok_cancel_dialog_view(self) -> cui.OkCancelDialogView:
        return cui.OkCancelDialogView(title="Inspection", text="Save the inspection?")

    def content_dialog_view(self) -> cui.ContentDialogView[cui.LabelView]:
        return cui.ContentDialogView(title="Rooms", content=cui.LabelView(text="3 rooms selected"))

    def dialog_button_view(self) -> cui.ContentDialogView[cui.LabelView]:
        return Preview(title="Rooms", content=cui.LabelView(text="3 rooms selected"))

    def form_dialog_view(self) -> cui.FormDialogView:
        form = SampleForm(field=cui.FormInputView(label="Room name", text="Meeting room"))
        return cui.FormDialogView(title="Edit room", form=form)

    def typed_form_dialog_view(self) -> cui.TypedFormDialogView[RoomForm]:
        return cui.TypedFormDialogView(title="Edit room", form=RoomForm())

    def blank_dialog_view(self) -> cui.BlankDialogView[cui.LabelView]:
        return PlanDialog(title="Floor plan", content=cui.LabelView(text="Ground floor: 12 rooms"))

    def progress_dialog_view(self) -> cui.ProgressDialogView:
        bar = cui.ProgressBarView(value=40)
        return cui.ProgressDialogView(title="Import", text="Reading rooms.csv", content=bar)

    def color_scale_dialog(self) -> cui.ColorScaleDialog:
        return cui.ColorScaleDialog()


@cui.define_view
class Messages(cui.Menu):
    notify: cui.ActionView = cui.child(cui.ActionView, text="Notify", shortcut="Ctrl+N")
    message: cui.ActionView = cui.child(cui.ActionView, text="Status message")


@cui.define_view
class Toolbar(cui.ToolBar):
    notify: cui.ActionView = cui.child(cui.ActionView, text="Notify")
    separator: cui.SeparatorAction = cui.child(cui.SeparatorAction)
    pick: cui.PickFileAction = cui.child(cui.PickFileAction, text="Pick a file")


@cui.define_view
class MessageGroup(cui.RibbonGroup):
    notify: cui.ActionView = cui.child(cui.ActionView, text="Notify")
    message: cui.ActionView = cui.child(cui.ActionView, text="Status message")


@cui.define_view
class ShowTab(cui.RibbonTab):
    messages: MessageGroup = cui.child(MessageGroup, title="Messages")


@cui.define_view
class Ribbon(cui.Ribbon):
    show: ShowTab = cui.child(ShowTab, title="Show")


@cui.define_view
class Zones(cui.StatusZones):
    state: cui.LabelView = cui.child(cui.LabelView, text="● Ready", role=cui.TextRole.SUCCESS)
    count: cui.LabelView = cui.child(cui.LabelView)


@cui.define_view
class Window(Family):
    """The views of the window itself: a card shows the code of the window's own, if any."""

    route = "window"
    page_title = "Window"

    @override
    def samples(self) -> list[Sample]:
        own: dict[str, Optional[type]] = {
            "MainView": Gallery, "Menu": Messages, "FileMenu": None, "LanguageMenu": None,
            "ThemeMenu": None, "ToolBar": Toolbar, "ActionView": Toolbar,
            "SeparatorAction": Toolbar, "PickFileAction": Toolbar, "Ribbon": Ribbon,
            "RibbonTab": ShowTab, "RibbonGroup": MessageGroup, "SidebarView": None,
            "Router": Families, "PageView": Family, "PageAction": None, "StatusBar": None,
            "StatusZones": Zones, "NotificationBar": None,
        }  # fmt: skip
        shown = functools.partial(cui.LabelView, text="Shown by the window")
        return [
            Sample(name, shown, inspect.getsource(cls) if cls else "") for name, cls in own.items()
        ]


@cui.define_view
class Families(cui.Router):
    navigation = cui.PageNavigation.SIDE_LIST

    fields: Fields = cui.child(Fields)
    forms: Forms = cui.child(Forms)
    buttons: Buttons = cui.child(Buttons)
    content: Content = cui.child(Content)
    tables: Tables = cui.child(Tables)
    charts: Charts = cui.child(Charts)
    graphics: Graphics = cui.child(Graphics)
    layouts: Layouts = cui.child(Layouts)
    dialogs: Dialogs = cui.child(Dialogs)
    window: Window = cui.child(Window)


@cui.define_view
class Gallery(cui.MainView):
    app_title = "Widget gallery"

    messages: Messages = cui.child(Messages, title="Messages")
    language_menu: cui.LanguageMenu = cui.child(cui.LanguageMenu)
    theme_menu: cui.ThemeMenu = cui.child(cui.ThemeMenu)
    toolbar: Toolbar = cui.child(Toolbar, title="Gallery")
    ribbon: Ribbon = cui.child(Ribbon)
    sidebar: cui.SidebarView = cui.child(cui.SidebarView, title="Families")
    families: Families = cui.child(Families)
    zones: Zones = cui.child(Zones)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        pages = [page for page in self.families.pages if isinstance(page, Family)]
        self.zones.count.text = f"{sum(len(page.cards.items) for page in pages)} views"
        group = self.ribbon.show.messages
        notify = functools.partial(self.notify, "A notification, above the page")
        message = functools.partial(self.status_bar.show_message, "A message in the status bar")
        for action in (self.messages.notify, self.toolbar.notify, group.notify):
            action.triggered.connect(notify)
        for action in (self.messages.message, group.message):
            action.triggered.connect(message)
        self.toolbar.pick.file_picked.connect(self._show_picked)

    def _show_picked(self, path: Path) -> None:
        self.status_bar.show_message(f"Picked {path}")

    @property
    @override
    def languages(self) -> list[str]:
        return ["en", "fr"]


def main() -> None:
    cui.run(Gallery)


if __name__ == "__main__":
    main()
