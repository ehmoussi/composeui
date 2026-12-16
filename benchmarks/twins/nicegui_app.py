"""The frameworks benchmark's app on NiceGUI: the same pages, rows and Apply as ComposeUI's.

The pages are `ui.sub_pages`: a link shows another page without loading the document again.

    python nicegui_app.py PORT
"""

from __future__ import annotations

import sys
from typing import Callable

from nicegui import ui

PAGES = 20
ROWS = 10


def row(index: int) -> None:
    with ui.row().classes("items-center"):
        label = ui.label("Field")
        ui.input()
        ui.number(step=1)
        ui.checkbox("On")
        ui.button("Apply", on_click=lambda: label.set_text(f"Applied {index}"))


def page(number: int) -> Callable[[], None]:
    def build() -> None:
        ui.label(f"Content {number}")
        for index in range(ROWS):
            row(index)

    return build


def root() -> None:
    with ui.row():
        for number in range(PAGES):
            ui.link(f"Page {number}", f"/p{number}")
    ui.sub_pages({"/": page(0), **{f"/p{number}": page(number) for number in range(PAGES)}})


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        root,
        host="127.0.0.1",
        port=int(sys.argv[1]),
        reload=False,
        show=False,
        show_welcome_message=False,
    )
