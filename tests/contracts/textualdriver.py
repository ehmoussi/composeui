"""The Textual driver: keys pressed through the headless pilot."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Literal, Optional, cast

from rich.style import Style
from rich.text import Text
from textual.geometry import Region
from textual.widgets import (
    Button,
    Checkbox,
    Input,
    Label,
    OptionList,
    ProgressBar,
    RadioButton,
    Select,
    TextArea,
)
from textual.widgets._select import SelectCurrent, SelectOverlay
from textual.widgets.collapsible import CollapsibleTitle
from textual.widgets.selection_list import Selection

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.textualcore._renderers.actions import TextualActionRenderer
from composeui.textualcore._renderers.dialogs import TextualFormDialogRenderer
from composeui.textualcore._renderers.navigation import (
    TextualMainRenderer,
    TextualRouterRenderer,
)
from composeui.textualcore.textualrenderer import ROW_INVALID_CLASS, TextualWidgetRenderer
from composeui.textualcore.widgets.composechecklist import ComposeCheckList, ComposeMultiComboBox
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composefiltertable import ComposeFilterChip, ComposeFilterTable
from composeui.textualcore.widgets.composelink import ComposeBreadcrumb, ComposeLink
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composeradioset import ComposeRadioSet
from composeui.textualcore.widgets.composerange import ComposeRangeSlider
from composeui.textualcore.widgets.composeslider import ComposeSlider
from composeui.textualcore.widgets.composesourcetable import ComposeDataFilterTable
from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar
from composeui.textualcore.widgets.composetable import ComposeRowEditor
from composeui.textualcore.widgets.composetexteditor import ComposeTextEditorBox
from composeui.textualcore.widgets.composetoolbar import (
    ComposeToolbar,
    ComposeToolbarButton,
    ComposeTrailSeparator,
)
from composeui.textualcore.widgets.composetree import ComposeSearchTree, ComposeTree
from tests.contracts.support import main_rows
from tests.textualcore.support import _widget

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from textual.pilot import Pilot
    from textual.widget import Widget
    from textual.widgets.tree import TreeNode

    from composeui.core.view import ComboBoxView, MainView, Router, TableMixin, View
    from composeui.textualcore.widgets.composeformdialog import ComposeFormDialog


class TextualDriver:
    def __init__(self) -> None:
        self._pilot: Optional[Pilot[Any]] = None
        self._main_view: Optional[MainView] = None

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        _add_reference_to_signals(main_view, None)  # as an app does
        main_view.render(RendererType.TEXTUAL)
        self._main_view = main_view
        assert isinstance(main_view.renderer, TextualMainRenderer)
        app = main_view.renderer.app
        assert app is not None
        async with app.run_test() as pilot:
            await pilot.pause()
            self._pilot = pilot
            yield

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        assert self._pilot is not None
        yield
        # a renderer can show the code's value after the screen's next refresh
        # (`call_after_refresh`), which its timer brings late on a slow machine: the wait's own
        # callback runs after the renderer's
        await self._pilot.pause()
        await self._pilot.app.screen.wait_for_refresh()
        await self._pilot.pause()

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        assert self._pilot is not None
        for _ in range(200):  # a slow runner takes longer: until it holds, 10 s at most
            if condition():
                return
            await self._pilot.pause(0.05)
        assert condition()

    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        box = _text_boxes(view)[part]
        await self._focus(box)
        keys = [{"\n": "enter", " ": "space"}.get(key, key) for key in text] or ["backspace"]
        # select all, then type over it
        await self._press("f7" if isinstance(box, TextArea) else "ctrl+shift+a", *keys)

    async def visit(self, view: View) -> None:
        await self._focus(_text_boxes(view)[0])

    async def enter(self, view: View) -> None:
        assert _text_boxes(view)[0].has_focus
        await self._press("enter")

    async def leave(self, view: View) -> None:
        # a text area's Tab too goes to the next field; a text editor's indents, Escape leaves
        # a read-only one's Tab leaves, as it types nothing
        box = _widget(view)
        is_indenting = isinstance(box, ComposeTextEditorBox) and not box.editor.read_only
        await self._press("escape" if is_indenting else "tab")
        assert not any(box.has_focus for box in _text_boxes(view))

    def shown_text(self, view: View, *, part: int = 0) -> str:
        box = _text_boxes(view)[part]
        return box.text if isinstance(box, TextArea) else box.value

    def edits(self, text: str) -> list[str]:
        return [text[:end] for end in range(1, len(text) + 1)]  # a report per key

    async def toggle(self, view: View) -> None:
        await self._focus(_checkbox(view))
        await self._press("space")

    def is_checked(self, view: View) -> bool:
        return _checkbox(view).value

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        await self._focus(_slider(view))
        await self._press("home" if end == "start" else "end")

    def slider_text(self, view: View) -> str:
        # as drawn, not `shown_text()`, which can follow the value while the label stays behind
        drawn = _slider(view).render()
        assert isinstance(drawn, Text)
        return drawn.plain.lstrip("\u2500\u2501\u25cf").strip()  # the track's ─━●, then the value

    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, ComposeStatusBar)
        return str(bar.message.render())

    def status_zones(self, view: MainView) -> list[str]:
        bar = _widget(view.status_bar)
        # no width: hidden, or in a group hidden
        zones = [zone for zone in bar.query("ComposeLabel, ProgressBar") if zone.region.width > 0]
        return [
            f"{zone.progress:.0f}" if isinstance(zone, ProgressBar) else str(zone.render())
            for zone in sorted(zones, key=lambda zone: zone.region.x)
        ]

    def log_text(self, view: View) -> str:
        return str(_widget(view).render())

    async def pick(self, view: View, label: str) -> None:
        field = _widget(view)
        if isinstance(field, Select):
            await self._open_list(field)
            overlay = field.query_one(SelectOverlay)
            prompts = [str(option.prompt) for option in overlay.options]
            await self._press("home", *["down"] * prompts.index(label), "enter")
        else:
            await self._focus(field)
            # by the arrow keys from the button pressed, where the set's cursor must be
            labels = [str(button.label) for button in field.query(RadioButton)]
            shown = self.chosen(view)
            assert shown is not None
            moves = labels.index(label) - labels.index(shown)
            await self._press(*["down" if moves > 0 else "up"] * abs(moves), "enter")

    def chosen(self, view: View) -> Optional[str]:
        field = _widget(view)
        if isinstance(field, Select):
            label = field.query_one(SelectCurrent).label
            return None if label is Select.NULL else str(label)
        assert isinstance(field, ComposeRadioSet)
        pressed = [button for button in field.query(RadioButton) if button.value]
        assert len(pressed) <= 1
        assert field.pressed_button is (pressed[0] if pressed else None)
        return str(pressed[0].label) if pressed else None

    async def search(self, view: View, text: str) -> None:
        field = _widget(view)
        if isinstance(field, ComposeSearchTree):
            await self._focus(field.search)
            # select all, then type over it, then Enter
            keys = [key if key != " " else "space" for key in text] or ["backspace"]
            await self._press("ctrl+shift+a", *keys, "enter")
            return
        if isinstance(field, ComposeComboBox):
            await self._open_list(field)
            # the list takes the keys: the search's own erased, then the text
            keys = [key if key != " " else "space" for key in text]
            await self._press(*["backspace"] * len(cast("ComboBoxView[Any]", view).search), *keys)
            return
        await self._focus(_check_list(view).search_input)
        # select all, then type over it
        await self._press(
            "ctrl+shift+a", *([key if key != " " else "space" for key in text] or ["backspace"])
        )

    async def check(self, view: View, label: str) -> None:
        assert self._pilot is not None
        field = _widget(view)
        if isinstance(field, ComposeMultiComboBox) and field.collapsed:
            await self._pilot.click(field.query_one(CollapsibleTitle))  # opens its list
            await self._pilot.pause()
        check_list = _check_list(view)
        if not check_list.is_vertical:  # its boxes side by side
            (box,) = [box for box in check_list.row_boxes if str(box.label) == label]
            await self._focus(box)
            await self._press("space")
            return
        choices = check_list.choices
        await self._focus(choices)
        labels = [str(option.prompt) for option in choices.options]
        await self._press("home", *["down"] * labels.index(label), "space")

    def checks(self, view: View) -> list[tuple[str, bool]]:
        check_list = _check_list(view)
        if not check_list.is_vertical:
            return [(str(box.label), box.value) for box in check_list.row_boxes]
        choices = check_list.choices
        rows = []
        for option in choices.options:
            assert isinstance(option, Selection)
            rows.append((str(option.prompt), option.value in choices.selected))
        return rows

    async def open_list(self, view: View) -> None:
        field = _widget(view)
        assert isinstance(field, ComposeComboBox)
        await self._open_list(field)

    def listed(self, view: View) -> list[str]:
        field = _widget(view)
        assert isinstance(field, ComposeComboBox)
        return [str(option.prompt) for option in field.query_one(SelectOverlay).options]

    def check_all_state(self, view: View) -> Optional[bool]:
        check_all = _check_list(view).check_all
        # the box's mark as drawn: a dash while partly checked
        return None if check_all.BUTTON_INNER == "-" else check_all.value

    async def select_node(self, view: View, labels: tuple[str, ...]) -> None:
        await self._to_node(view, labels)
        await self._press("enter")

    async def toggle_node(self, view: View, labels: tuple[str, ...]) -> None:
        await self._to_node(view, labels)
        await self._press("space")

    def selected_node(self, view: View) -> Optional[tuple[str, ...]]:
        tree = _tree(view)
        selected = []
        for line in range(tree.last_line + 1):
            node = tree.get_node_at_line(line)
            assert node is not None
            # marked as drawn: in bold
            label = tree.render_label(node, Style(), Style())
            if any(isinstance(span.style, Style) and span.style.bold for span in label.spans):
                selected.append(_labels(node))
        assert len(selected) <= 1
        return selected[0] if selected else None

    def expanded_nodes(self, view: View) -> list[tuple[str, ...]]:
        return [_labels(node) for node in _tree_nodes(_tree(view).root) if node.is_expanded]

    def shown_nodes(self, view: View) -> list[tuple[str, ...]]:
        tree = _tree(view)
        shown = [tree.get_node_at_line(line) for line in range(tree.last_line + 1)]
        return [_labels(node) for node in shown if node is not None]

    def tree_note(self, view: View) -> Optional[str]:
        note = _search_tree(view).no_match
        return str(note.render()) if note.display else None

    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        widget = _widget(view)
        if isinstance(widget, ComposeDataFilterTable):
            # a line of segments: the row's position, then each cell's, when one is colored
            segments = list(widget.table.render_line(position + 1))
            if len(segments) == 1 or segments[1 + column].style == segments[0].style:
                return None, None
            style = segments[1 + column].style
        else:
            assert isinstance(widget, ComposeFilterTable)
            cell = widget.table.get_row_at(position)[column]
            assert isinstance(cell, Text)
            if len(cell.spans) == 0:
                return None, None
            style = Style.parse(str(cell.spans[0].style))
        assert style is not None
        assert style.bgcolor is not None
        assert style.color is not None
        return style.bgcolor.get_truecolor().hex, style.color.get_truecolor().hex

    def row_texts(self, view: View, position: int) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, ComposeDataFilterTable)
        # as last drawn, under the headers' line
        lines = widget.table.render_lines(Region(0, 0, *widget.table.size))
        return lines[position + 1].text.split()

    def table_texts(self, view: View) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, (ComposeDataFilterTable, ComposeFilterTable))
        # the lines as last drawn, which Textual keeps until the widget asks to draw again
        lines = widget.table.render_lines(Region(0, 0, *widget.table.size))
        return [
            *(text for line in lines if (text := line.text.strip()) != ""),
            *(str(option.prompt) for option in widget.bar.column.query_one(SelectOverlay).options),
            *(
                str(chip.query(Button).first().label)
                for chip in widget.bar.query(ComposeFilterChip)
            ),
            str(widget.bar.count.render()),
        ]

    async def open_row_menu(self, view: View, position: int) -> None:
        assert self._pilot is not None
        table = cast("TableMixin", view)
        async with self.by_code():
            table.selected_rows = [table.shown_rows[position]]
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        await self._focus(widget.table)
        await self._press("shift+f10")

    def menu_entries(self, view: View) -> list[tuple[str, bool]]:
        assert self._pilot is not None
        popup = self._pilot.app.screen
        if not isinstance(popup, ComposeMenuPopup):
            return []
        options = popup.query_one(OptionList).options
        return [(str(option.prompt), not option.disabled) for option in options]

    async def pick_menu_entry(self, view: View, text: str) -> None:
        await self._pick_listed(text)

    async def _pick_listed(self, text: str) -> None:
        assert self._pilot is not None
        listed = self._pilot.app.screen.query_one(OptionList)
        (place,) = [i for i, option in enumerate(listed.options) if str(option.prompt) == text]
        for _ in listed.options:  # down from the first entry, past the disabled ones
            if listed.highlighted == place:
                break
            await self._press("down")
        assert listed.highlighted == place
        await self._press("enter")

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        assert self._pilot is not None
        widget = _widget(view)
        assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
        # the header's line, then a line per row; past the check marks' column
        await self._pilot.click(widget.table, offset=(6, position + 1), shift=extends)
        await self._pilot.pause()

    async def click_cell(self, view: View, position: int, column: int) -> None:
        assert self._pilot is not None
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        table = widget.table
        x = sum(each.get_render_width(table) for each in list(table.columns.values())[:column])
        # the header's line, then a line per row
        await self._pilot.click(table, offset=(x + 1, position + 1))
        await self._pilot.pause()

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        assert self._pilot is not None
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        # the row's cursor shown, by a click on its first cell, which edits nothing
        await self.click_cell(view, position, 0)
        await self._press("f2")  # the row's editor, a box per typed cell
        editor = self._pilot.app.screen
        assert isinstance(editor, ComposeRowEditor)
        await self._focus(editor.inputs[column])
        keys = [{" ": "space"}.get(key, key) for key in text]
        await self._press("ctrl+shift+a", *keys, "enter")

    async def click_link(self, view: View) -> None:
        link = _widget(view)
        assert isinstance(link, ComposeLink)
        # by key: `click_crumb` clicks with the mouse
        await self._focus(link)
        await self._press("enter")

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        breadcrumb = _widget(view)
        assert isinstance(breadcrumb, ComposeBreadcrumb)
        return [
            (str(part.render()), isinstance(part, ComposeLink))
            for part in breadcrumb.children
            if isinstance(part, ComposeLink)
            or (isinstance(part, Label) and not part.has_class("-separator"))
        ]

    def page_entries(self, router: Router) -> list[str]:
        renderer = router.renderer
        assert isinstance(renderer, TextualRouterRenderer)
        holder = renderer.entries
        assert holder is not None
        entries: list[str] = []
        for widget in holder.children:
            if not widget.display:
                continue
            if isinstance(widget, ComposeToolbarButton):
                current = "> " if widget.variant == "primary" else ""
                entries.append(current + " ".join(str(widget.label).split()))
            else:
                assert isinstance(widget, Label)
                entries.append(f"[{widget.render()}]")
        return entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        (page,) = [page for page in router.pages if page.title == title]
        renderer = page.action.renderer
        assert isinstance(renderer, TextualActionRenderer)
        assert renderer.button is not None
        # by key: a button can take a click only some time after the last
        await self._focus(renderer.button)
        await self._press("enter")

    def inner_rows(self) -> list[list[str]]:
        assert self._pilot is not None
        rows = [
            [
                ("> " if button.variant == "primary" else "") + " ".join(str(button.label).split())
                for button in bar.query(ComposeToolbarButton)
                if button.display
            ]
            for bar in self._pilot.app.query(ComposeToolbar)
            if bar.display
        ]
        return rows[main_rows(self._main_view) :]

    def step_separators(self) -> int:
        assert self._pilot is not None
        return sum(mark.display for mark in self._pilot.app.query(ComposeTrailSeparator))

    async def click_step(self, title: str) -> list[str]:
        assert self._pilot is not None
        trail = self._pilot.app.query(ComposeToolbar).last()
        (button,) = [
            button
            for button in trail.query(ComposeToolbarButton)
            if button.display and str(button.label).removesuffix(" ▾") == title
        ]
        # Textual ignores a press for 0.2 s after the last one of the same button
        await self.wait_until(lambda: not button.has_class("-active"))
        await self._focus(button)
        await self._press("enter")
        popup = self._pilot.app.screen
        if not isinstance(popup, ComposeMenuPopup):
            return []
        return [
            str(option.prompt).replace("✓", ">").strip().replace("  ", " ")
            + (" (off)" if option.disabled else "")
            for option in popup.query_one(OptionList).options
        ]

    async def pick_step_page(self, title: str) -> None:
        assert self._pilot is not None
        options = self._pilot.app.screen.query_one(OptionList).options
        (text,) = [str(option.prompt) for option in options if title in str(option.prompt)]
        await self._pick_listed(text)

    def dialog_buttons(self, view: View) -> list[str]:
        screen = _form_screen(view)
        buttons = (screen.reject_button, screen.accept_button)
        return [str(button.label) for button in buttons if button.display]

    async def press_escape(self, view: View) -> None:
        assert self._pilot is not None
        assert self._pilot.app.screen is _form_screen(view)
        await self._press("escape")

    async def click_crumb(self, view: View, text: str) -> None:
        assert self._pilot is not None
        breadcrumb = _widget(view)
        assert isinstance(breadcrumb, ComposeBreadcrumb)
        (link,) = [part for part in breadcrumb.query(ComposeLink) if str(part.render()) == text]
        await self._pilot.click(link)
        await self._pilot.pause()

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        if isinstance(renderer, TextualActionRenderer):
            widget: Optional[Widget] = renderer.button
        else:
            assert isinstance(renderer, TextualWidgetRenderer)
            widget = renderer.widget
        assert widget is not None
        return "" if widget.tooltip is None else str(widget.tooltip)

    def is_invalid(self, view: View) -> bool:
        # the class that the stylesheet draws the border of an error for
        return bool(_widget(view).has_class(ROW_INVALID_CLASS))

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label = renderer.get_renderer("label")
        assert isinstance(label, TextualWidgetRenderer)
        widget = label.widget
        assert isinstance(widget, Label)
        # its first line: the help, if any, is a hint under it
        return str(widget.render()).split("\n")[0] if widget.display else None

    async def _to_node(self, view: View, labels: tuple[str, ...]) -> None:
        """Move the tree's cursor onto the node down `labels`, by key."""
        tree = _tree(view)
        await self._focus(tree)
        (node,) = [node for node in _tree_nodes(tree.root) if _labels(node) == labels]
        assert node.line != -1  # shown
        moves = node.line - tree.cursor_line
        await self._press(*["down" if moves > 0 else "up"] * abs(moves))

    async def _open_list(self, field: Select[Any]) -> None:
        """Open the list of `field` by Enter, unless it's open: the list takes the focus."""
        if not field.expanded:
            await self._focus(field)
            await self._press("enter")

    async def _focus(self, widget: Widget) -> None:
        assert self._pilot is not None
        # `focus()` only asks the app to focus it later: a key could come first, and an input's
        # `Focus`, which selects all its text, after it. `set_focus` posts `Focus` now, and the
        # pause waits for the messages already posted to each widget.
        self._pilot.app.screen.set_focus(widget)
        await self._pilot.pause()

    async def _press(self, *keys: str) -> None:
        assert self._pilot is not None
        await self._pilot.press(*keys)
        # a key's `Changed` comes in a message handled after it
        await self._pilot.pause()


def _text_boxes(view: View) -> list[Input | TextArea]:
    """Find the boxes that the user types in, in order.

    The field, or its own: a date's, a file path's, a date range's two; a text editor's text.
    """
    field = _widget(view)
    if isinstance(field, (Input, TextArea)):
        return [field]
    if isinstance(field, ComposeTextEditorBox):  # not its search
        return [field.editor]
    boxes = [box for box in field.query("Input, TextArea") if isinstance(box, (Input, TextArea))]
    assert boxes
    return boxes


def _checkbox(view: View) -> Checkbox:
    checkbox = _widget(view)
    assert isinstance(checkbox, Checkbox)
    return checkbox


def _slider(view: View) -> ComposeSlider | ComposeRangeSlider:
    slider = _widget(view)
    assert isinstance(slider, (ComposeSlider, ComposeRangeSlider))
    return slider


def _check_list(view: View) -> ComposeCheckList:
    """Find the list of `view`'s boxes: the field, or a drop-down list's."""
    field = _widget(view)
    if isinstance(field, ComposeMultiComboBox):
        return field.check_list
    assert isinstance(field, ComposeCheckList)
    return field


def _tree(view: View) -> ComposeTree:
    return _search_tree(view).node_tree


def _search_tree(view: View) -> ComposeSearchTree:
    widget = _widget(view)
    assert isinstance(widget, ComposeSearchTree)
    return widget


def _tree_nodes(parent: TreeNode[Any]) -> list[TreeNode[Any]]:
    """Get the nodes under `parent`, depth first."""
    return [node for child in parent.children for node in (child, *_tree_nodes(child))]


def _labels(node: TreeNode[Any]) -> tuple[str, ...]:
    """Get the labels down to `node`, from its top-level node: the hidden root's left out."""
    parent = node.parent
    above = () if parent is None or parent.parent is None else _labels(parent)
    return (*above, str(node.label))


def _form_screen(view: View) -> ComposeFormDialog:
    renderer = view.renderer
    assert isinstance(renderer, TextualFormDialogRenderer)
    assert renderer.form_screen is not None
    return renderer.form_screen
