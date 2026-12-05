from __future__ import annotations

import time
from typing import TYPE_CHECKING, ClassVar, Final

from rich.style import Style
from rich.text import Text
from textual.widgets import Tree
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.core.view import NodeMark

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from textual.widget import Widget
    from textual.widgets.tree import TreeNode as TextualTreeNode

    from composeui.core.view import TreeNode, TreePath


#: a `NodeMark` after its node's label: its glyph and color, as a log's are colored
MARKS: Final = {
    NodeMark.DONE: ("✓", Style(color="green")),
    NodeMark.WARNING: ("!", Style(color="orange1", bold=True)),
    NodeMark.ERROR: ("✗", Style(color="red")),
    # turning in a tree while the app animates (see `mark_glyph`)
    NodeMark.RUNNING: ("◌", Style(color="dodger_blue1")),
    NodeMark.QUEUED: ("◷", Style(color="grey50")),
}
#: the turns of a running mark, while the app animates
_SPINNER: Final = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
#: how long a running mark shows each turn, in seconds
TURN_SECONDS: Final = 0.1


def mark_glyph(mark: NodeMark, *, turns: bool) -> tuple[str, Style]:
    """Get the glyph and the color of `mark`: a running one turning if `turns`."""
    glyph, color = MARKS[mark]
    if mark is NodeMark.RUNNING and turns:
        glyph = _SPINNER[int(time.monotonic() / TURN_SECONDS) % len(_SPINNER)]
    return glyph, color


def follow_running_marks(widget: Widget, *, is_running: bool) -> None:
    """Turn a widget's running marks while it has some, by its `auto_refresh`.

    Only once mounted, and while the app animates fully (`App.animation_level`, which the
    ``TEXTUAL_ANIMATIONS`` environment variable sets): otherwise a running mark stands still.
    """
    turns = is_running and widget.is_mounted and widget.app.animation_level == "full"
    # started again if running: a refilled widget draws its marks' turn anyway
    widget.auto_refresh = TURN_SECONDS if turns else None


class ComposeTree(Tree["TreePath"]):
    """A `Tree` of a `TreeView`'s nodes, its root hidden, each node's data its path.

    A node's label is bold or underlined as the node says, its mark after it; a terminal
    shows no icon.

    Enter or a click selects the node under the cursor, its label marked
    (`tree--selected`), as the cursor moves on its own. Space or a click on its arrow
    expands or collapses it. `selected` and `toggled` report the user's moves only:
    `set_nodes`, `set_expanded` and `set_selected` keep quiet, as Qt's renderers block
    their widget's signals while refreshing it.
    """

    COMPONENT_CLASSES: ClassVar[set[str]] = {*Tree.COMPONENT_CLASSES, "tree--selected"}

    DEFAULT_CSS = """
    ComposeTree {
        height: auto;
        max-height: 20;
        & > .tree--selected {
            color: $accent;
            text-style: bold;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__("")
        self.show_root = False
        self.auto_expand = False
        self.selected_path: TreePath | None = None
        self._marks: dict[TreePath, NodeMark] = {}
        self._running_marks: list[TextualTreeNode[TreePath]] = []
        self.selected: Signal[TreePath] = Signal()
        self.toggled: Signal[TreePath, bool] = Signal()

    def set_nodes(
        self, nodes: Iterable[TreeNode], expanded: Iterable[TreePath], selected: TreePath | None
    ) -> None:
        self.clear()
        self.selected_path = selected
        self._marks = {}
        self._running_marks = []
        is_expanded = set(expanded)

        def add(
            parent: TextualTreeNode[TreePath], nodes: Iterable[TreeNode], path: TreePath
        ) -> None:
            for node in nodes:
                node_path = (*path, node.key)
                if node.mark is not None:
                    self._marks[node_path] = node.mark
                # a `Text`, not markup: the label is the app's data
                label = Text(
                    node.label,
                    Style(bold=node.is_bold or None, underline=node.is_underlined or None),
                )
                if len(node.children) == 0:
                    item = parent.add_leaf(label, node_path)
                else:
                    item = parent.add(label, node_path, expand=node_path in is_expanded)
                    add(item, node.children, node_path)
                if node.mark is NodeMark.RUNNING:
                    self._running_marks.append(item)

        add(self.root, nodes, ())
        follow_running_marks(self, is_running=len(self._running_marks) > 0)

    @override
    def on_mount(self) -> None:
        follow_running_marks(self, is_running=len(self._running_marks) > 0)

    @override
    def automatic_refresh(self) -> None:
        for node in self._running_marks:
            node.refresh()  # its label, the mark turned

    def set_expanded(self, expanded: Iterable[TreePath]) -> None:
        is_expanded = set(expanded)
        with self.prevent(Tree.NodeExpanded, Tree.NodeCollapsed):
            for node in self._branch_nodes():
                if node.allow_expand and node.is_expanded != (node.data in is_expanded):
                    node.toggle()

    def set_selected(self, selected: TreePath | None) -> None:
        self.selected_path = selected
        for node in self._branch_nodes():
            node.refresh()  # its label, marked or not
            if node.data == selected:
                self.move_cursor(node)

    @override
    def render_label(
        self, node: TextualTreeNode[TreePath], base_style: Style, style: Style
    ) -> Text:
        if node.data is not None and node.data == self.selected_path:
            style += self.get_component_rich_style("tree--selected", partial=True)
        label = super().render_label(node, base_style, style)
        mark = None if node.data is None else self._marks.get(node.data)
        if mark is not None:  # in its own color, the selected label's left out
            glyph, color = mark_glyph(mark, turns=self.auto_refresh is not None)
            label.append(f" {glyph}", base_style + color)
        return label

    def on_tree_node_selected(self, event: Tree.NodeSelected[TreePath]) -> None:
        path = event.node.data
        if path is None or path == self.selected_path:
            return
        self.set_selected(path)
        self.selected.emit(path)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[TreePath]) -> None:
        # the hidden root's data is None: no event from it, as only the code expands it
        if event.node.data is not None:  # pragma: no branch
            self.toggled.emit(event.node.data, True)  # noqa: FBT003 (the signal's argument)

    def on_tree_node_collapsed(self, event: Tree.NodeCollapsed[TreePath]) -> None:
        if event.node.data is not None:  # pragma: no branch
            self.toggled.emit(event.node.data, False)  # noqa: FBT003 (the signal's argument)

    def _branch_nodes(self) -> Iterator[TextualTreeNode[TreePath]]:
        """Get the nodes under the root, depth first."""
        nodes = list(reversed(self.root.children))
        while len(nodes) > 0:
            node = nodes.pop()
            yield node
            nodes.extend(reversed(node.children))
