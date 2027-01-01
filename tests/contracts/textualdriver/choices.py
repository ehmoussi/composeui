"""The radio groups, drop-down lists, check lists and trees, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from rich.style import Style
from textual.widgets import (
    RadioButton,
    Select,
)
from textual.widgets._select import SelectCurrent, SelectOverlay
from textual.widgets.collapsible import CollapsibleTitle
from textual.widgets.selection_list import Selection

from composeui.textualcore.widgets.composechecklist import ComposeCheckList, ComposeMultiComboBox
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composeradioset import ComposeRadioSet
from composeui.textualcore.widgets.composetree import ComposeSearchTree, ComposeTree
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from textual.widgets.tree import TreeNode

    from composeui.core.view import ComboBoxView, View


class TextualChoices(TextualBase):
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

    async def _show_list(self, view: View) -> ComposeCheckList:
        """Get the list of `view`, opened first in a drop-down list."""
        assert self._pilot is not None
        field = _widget(view)
        if isinstance(field, ComposeMultiComboBox) and field.collapsed:
            await self._pilot.click(field.query_one(CollapsibleTitle))
            await self._pilot.pause()
        return _check_list(view)

    async def check_all(self, view: View) -> None:
        check_list = await self._show_list(view)
        await self._focus(check_list.check_all)
        await self._press("space")

    async def check(self, view: View, label: str) -> None:
        check_list = await self._show_list(view)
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
