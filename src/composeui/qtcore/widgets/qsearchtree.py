"""A tree under a search field, which shows only the nodes that it finds."""

from __future__ import annotations

from qtpy.QtWidgets import QTreeWidget, QVBoxLayout, QWidget

from composeui.qtcore.widgets.qplaintext import plain_label
from composeui.qtcore.widgets.qsearchedit import QSearchEdit


class QSearchTree(QWidget):
    """A `QTreeWidget` under a `QSearchEdit`, hidden until asked, and a line for no match.

    The renderer hides the items that the search doesn't find, and shows `no_match` when it
    finds none.
    """

    def __init__(self) -> None:
        super().__init__()
        self.search = QSearchEdit()
        self.search.setHidden(True)
        self.no_match = plain_label()
        self.no_match.setHidden(True)
        self.tree = QTreeWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search)
        layout.addWidget(self.no_match)
        layout.addWidget(self.tree, 1)
        # the tree takes the focus given to the whole, e.g. by a label's buddy
        self.setFocusProxy(self.tree)
