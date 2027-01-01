from __future__ import annotations

import time
from typing import TYPE_CHECKING, ClassVar, Final

from rich.style import Style
from rich.text import Text
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Static, Tree
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.core.view import NodeMark
from composeui.textualcore.widgets.composesearchinput import CLEAR, ComposeSearchInput

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from textual.app import ComposeResult
    from textual.widget import Widget
    from textual.widgets.tree import TreeNode as TextualTreeNode

    from composeui.core.view import TreeFound, TreeNode, TreePath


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
    their widget's signals while refreshing it. A search's `TreeFound` leaves out the nodes
    it doesn't find, as Textual hides none, and expands those above the ones it finds: a
    collapse expands them again, unreported.
    """

    COMPONENT_CLASSES: ClassVar[set[str]] = {*Tree.COMPONENT_CLASSES, "tree--selected"}

    DEFAULT_CSS = """
    ComposeTree {
        height: auto;
        max-height: 20;
        & > .tree--selected {
            background: $foreground 15%;
            text-style: bold;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__("")
        self.show_root = False
        self.auto_expand = False
        self.selected_path: TreePath | None = None
        #: the nodes that the search expands, whatever the view's `expanded` says
        self._opened: frozenset[TreePath] = frozenset()
        self._marks: dict[TreePath, NodeMark] = {}
        self._running_marks: list[TextualTreeNode[TreePath]] = []
        self.selected: Signal[TreePath] = Signal()
        self.toggled: Signal[TreePath, bool] = Signal()

    def set_nodes(
        self,
        nodes: Iterable[TreeNode],
        expanded: Iterable[TreePath],
        selected: TreePath | None,
        found: TreeFound | None,
    ) -> None:
        self.clear()
        self.selected_path = selected
        self._marks = {}
        self._running_marks = []
        self._opened = frozenset() if found is None else found.opened
        is_expanded = {*expanded, *self._opened}

        def add(
            parent: TextualTreeNode[TreePath], nodes: Iterable[TreeNode], path: TreePath
        ) -> None:
            for node in nodes:
                node_path = (*path, node.key)
                if found is not None and node_path not in found.shown:
                    continue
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
        is_expanded = {*expanded, *self._opened}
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

    def move_cursor_to_selected(self) -> None:
        """Move the cursor to the selected node, if the tree shows it."""
        for line in range(self.last_line + 1):
            node = self.get_node_at_line(line)
            if node is not None and node.data == self.selected_path:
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
        if event.node.data is not None and self._holds(event.node):
            self.toggled.emit(event.node.data, True)  # noqa: FBT003 (the signal's argument)

    def on_tree_node_collapsed(self, event: Tree.NodeCollapsed[TreePath]) -> None:
        if not self._holds(event.node):
            return
        if event.node.data in self._opened:
            # the search shows what it finds
            with self.prevent(Tree.NodeExpanded):
                event.node.expand()
            return
        if event.node.data is not None:  # pragma: no branch
            self.toggled.emit(event.node.data, False)  # noqa: FBT003 (the signal's argument)

    def _holds(self, node: TextualTreeNode[TreePath]) -> bool:
        """Whether the tree still shows `node`, not others built since its message was sent.

        A toggle of a node gone, such as one before the app emptied the search, says nothing
        of the nodes shown now.
        """
        while node.parent is not None:
            node = node.parent
        return node is self.root

    def _branch_nodes(self) -> Iterator[TextualTreeNode[TreePath]]:
        """Get the nodes under the root, depth first."""
        nodes = list(reversed(self.root.children))
        while len(nodes) > 0:
            node = nodes.pop()
            yield node
            nodes.extend(reversed(node.children))


class ComposeSearchTree(Vertical):
    """A `ComposeTree` under a search field and its clear button, hidden until asked.

    A line under the search says when it finds no node.
    """

    DEFAULT_CSS = """
    ComposeSearchTree {
        height: auto;
        & > Horizontal {
            height: auto;
            display: none;
            & > ComposeSearchInput {
                width: 1fr;
            }
            & > Button {
                min-width: 1;
            }
        }
        &.-has-search > Horizontal {
            display: block;
        }
        & > Static {
            color: $text-muted;
        }
        &.-own-width {
            & > Horizontal {
                width: 24;
            }
            & > Static, & > ComposeTree {
                width: auto;
            }
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.search = ComposeSearchInput()
        self.clear_search = Button(CLEAR, compact=True)
        self.clear_search.display = False
        self.no_match = Static("", markup=False)
        self.no_match.display = False
        self.node_tree = ComposeTree()
        self._found: TreeFound | None = None

    @override
    def compose(self) -> ComposeResult:
        with Horizontal():
            yield self.search
            yield self.clear_search
        yield self.no_match
        yield self.node_tree

    def on_mount(self) -> None:
        # without a share of its row, as wide as its nodes: Textual gives the whole row to a
        # widget of automatic width whose children fill it
        width = self.styles.width
        self.set_class(width is not None and width.is_auto, "-own-width")

    def set_has_search(self, *, has_search: bool) -> None:
        self.set_class(has_search, "-has-search")

    def set_search(self, text: str) -> None:
        self.search.set_search(text)
        self.clear_search.display = text != ""

    def show_nodes(
        self,
        nodes: Iterable[TreeNode],
        expanded: Iterable[TreePath],
        selected: TreePath | None,
        found: TreeFound | None,
    ) -> None:
        """Show `nodes`, or those that the search finds, and a line if it finds none."""
        self._found = found
        self.node_tree.set_nodes(nodes, expanded, selected, found)
        self.no_match.display = found is not None and len(found.shown) == 0

    def show_found(
        self,
        nodes: Iterable[TreeNode],
        expanded: Iterable[TreePath],
        selected: TreePath | None,
        found: TreeFound | None,
    ) -> None:
        """Show what a search finds in the nodes shown, unless the tree shows it already."""
        if found != self._found:
            self.show_nodes(nodes, expanded, selected, found)
            # built again, the tree keeps its cursor's line, now another node's
            self.node_tree.move_cursor_to_selected()

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        # the field's text now, not the message's: the app may have set another since
        self.clear_search.display = self.search.value != ""

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.search.value = ""  # searches at once, as the value is empty
        self.search.focus()
