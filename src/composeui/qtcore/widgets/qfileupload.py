from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core._views.files import dropped_files

if TYPE_CHECKING:
    from qtpy.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent

#: the drop area's frame, its border marked while files are dragged over it
_AREA_STYLE = (
    "#cuiDropArea { border: 2px dashed palette(mid); border-radius: 8px; }"
    ' #cuiDropArea[dragOver="true"] { border-color: palette(highlight); }'
)


class QFileUpload(QWidget):
    """A button picking a file, then the name of the file picked.

    The button only reports its clicks: the renderer opens the file dialog. As a drop area
    (`set_drop_area`), texts above them, it takes the local files and folders dropped on it
    that `dropped_files` keeps, and reports them (`files_dropped`).
    """

    #: the files dropped, a tuple of paths
    files_dropped = Signal(object)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        #: what a drop keeps, as the view says
        self.extensions: dict[str, tuple[str, ...]] = {}
        self.multiple = False
        #: the files of the drag over the area, if it takes them
        self._dragged: Optional[tuple[Path, ...]] = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.area = QFrame()
        self.area.setObjectName("cuiDropArea")
        outer.addWidget(self.area)
        self._area_layout = QVBoxLayout(self.area)
        self._area_layout.setContentsMargins(0, 0, 0, 0)
        self.drop_label = QLabel()
        self.hint_label = QLabel()
        for label in (self.drop_label, self.hint_label):
            # a user's text: a QLabel would read one that looks like HTML as HTML
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            label.hide()
            self._area_layout.addWidget(label)
        font = self.drop_label.font()
        font.setBold(True)
        self.drop_label.setFont(font)
        self.hint_label.setEnabled(False)  # shown muted
        self._row = QHBoxLayout()
        self._area_layout.addLayout(self._row)
        self.button = QPushButton()
        self._row.addWidget(self.button)
        self.name = QLabel()
        # a file's name is text: a QLabel would read one that looks like HTML as HTML
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self._row.addWidget(self.name, stretch=1)

    def set_drop_area(self, *, is_area: bool) -> None:
        """Make the widget a drop area, its texts above the button, or a button alone."""
        self.setAcceptDrops(is_area)
        self.area.setStyleSheet(_AREA_STYLE if is_area else "")
        margin = 16 if is_area else 0
        self._area_layout.setContentsMargins(margin, margin, margin, margin)
        self._row.setAlignment(Qt.AlignmentFlag.AlignCenter if is_area else Qt.AlignmentFlag(0))
        self._row.setStretchFactor(self.name, 0 if is_area else 1)
        self.drop_label.setVisible(is_area)
        self.hint_label.setVisible(is_area and self.hint_label.text() != "")

    def set_hint(self, text: str) -> None:
        """Show `text` below the area's text; nothing while empty."""
        self.hint_label.setText(text)
        self.hint_label.setVisible(self.acceptDrops() and text != "")

    def _mark_drag_over(self, *, over: bool) -> None:
        self.area.setProperty("dragOver", over)
        # a property's style applies once polished again
        self.area.style().unpolish(self.area)
        self.area.style().polish(self.area)

    @override
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        self._dragged = None
        if urls and all(url.isLocalFile() for url in urls):
            self._dragged = dropped_files(
                (Path(url.toLocalFile()) for url in urls),
                self.extensions,
                multiple=self.multiple,
            )
        if self._dragged is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._mark_drag_over(over=True)

    @override
    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._dragged = None
        self._mark_drag_over(over=False)
        super().dragLeaveEvent(event)

    @override
    def dropEvent(self, event: QDropEvent) -> None:
        dragged, self._dragged = self._dragged, None
        self._mark_drag_over(over=False)
        if dragged is None:  # pragma: no cover (Qt drops only a drag that entering took)
            return
        event.acceptProposedAction()
        self.files_dropped.emit(dragged)
