"""The key of a chart's widget that saves its image: a file dialog, then a signal."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any

from textual.widget import Widget
from textual_fspicker import FileSave, Filters
from textual_fspicker.path_filters import Filter
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.signal import Signal

if TYPE_CHECKING:
    from pathlib import Path

#: the key saving the chart's image
SAVE_IMAGE_KEY = "s"
#: the formats the save dialog offers, the vector ones first, by its filters' names
_IMAGE_FILTERS = {"PDF": "pdf", "SVG": "svg", "PNG": "png"}


def _has_suffix(path: Path, suffix: str) -> bool:
    return path.suffix.lower() == suffix


class ImageSaving(Widget):
    """A chart's widget whose key `s` asks where to save its image, with the `report` extra.

    `image_path_chosen` emits the path chosen, with an image's suffix.
    """

    can_focus = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.image_name = "chart.pdf"
        self.image_path_chosen: Signal[Path] = Signal()
        self.set_save_image_text("Save Image")

    def set_save_image_text(self, text: str) -> None:
        """Describe the key saving the chart's image, e.g. in the app's footer."""
        self._bindings.key_to_bindings.pop(SAVE_IMAGE_KEY, None)
        self._bindings.bind(SAVE_IMAGE_KEY, "save_image", text)
        self.refresh_bindings()

    @override
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "save_image":
            return chartimage.is_available()  # matplotlib draws the image
        # Textual asks a widget about its own bindings only
        return super().check_action(action, parameters)  # pragma: no cover

    def action_save_image(self) -> None:
        filters = Filters(
            *(
                Filter(name, functools.partial(_has_suffix, suffix=f".{suffix}"))
                for name, suffix in _IMAGE_FILTERS.items()
            )
        )
        dialog = FileSave(filters=filters, default_file=self.image_name)
        self.app.push_screen(dialog, self._image_path_chosen)

    def _image_path_chosen(self, path: Path | None) -> None:
        if path is None:
            return
        if path.suffix.lstrip(".").lower() not in chartimage.FORMATS:
            path = path.with_name(f"{path.name}.pdf")
        self.image_path_chosen.emit(path)
