"""A tree under a search field, which shows only the nodes that it finds."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtWidgets import QSizePolicy, QTreeWidget, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.qtcore.widgets.qcapped import capped_hint
from composeui.qtcore.widgets.qplaintext import plain_label
from composeui.qtcore.widgets.qsearchedit import QSearchEdit

if TYPE_CHECKING:
    from qtpy.QtCore import QSize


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
        # its own line, also under a cap: shown, it doesn't lift the box's most height
        self.no_match.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.tree = QTreeWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search)
        layout.addWidget(self.no_match)
        layout.addWidget(self.tree, 1)
        # the tree takes the focus given to the whole, e.g. by a label's buddy
        self.setFocusProxy(self.tree)

    @override
    def sizeHint(self) -> QSize:
        return capped_hint(self, super().sizeHint())
