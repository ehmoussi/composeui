"""The slots that connect a widget's Qt signals to the renderers and the view's signals."""

from __future__ import annotations

import contextlib
import functools
import sys
import weakref
from typing import TYPE_CHECKING, ClassVar

from qtpy.QtCore import QObject

from composeui.core.renderer import GivenBackError
from composeui.core.signal import _positional_count

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from qtpy.QtCore import SignalInstance
    from typing_extensions import Protocol

    class ShowsCode(Protocol):
        shows_code: bool


class QtSlot(QObject):
    """A slot calling methods, in order, while their objects live, with the arguments they take.

    A Python method of a `QObject`, so PySide connects it as a Qt slot. A connection to any
    other callable goes into a table of PySide that it searches whole each time a sender is
    deleted, or a bound method's object is collected. Freeing a page of many widgets took a
    time that grew with the square of their number. A child of the widget that emits, it
    goes with it. It holds each method's object weakly, as PySide holds a bound method's, and
    passes only the first arguments that the method takes, as PySide does.

    One slot takes all the methods of a signal, because each slot takes time to make. A
    method's error goes to `sys.excepthook`, and the next methods still run, as when each
    method was a slot of its own. But not after a change that the view refused: the next
    methods, such as the view's signal, would tell the app of it.
    """

    #: whether code is disabling or hiding the field that the user is in (`ending_edits`)
    ends_edits: ClassVar[bool] = False
    _is_running = False

    def __init__(
        self,
        parent: QObject,
        methods: tuple[Callable[..., object], ...],
        renderer: ShowsCode | None = None,
    ) -> None:
        super().__init__(parent)
        self._renderer = None if renderer is None else weakref.ref(renderer)
        self._methods = [
            (weakref.WeakMethod(method), _method_positional_count(method.__func__))  # type: ignore[attr-defined]
            for method in methods
        ]

    def call(self, *args: object) -> None:
        renderer = None if self._renderer is None else self._renderer()
        if renderer is not None and renderer.shows_code:
            return
        if self._is_running and QtSlot.ends_edits:
            return  # a callback of this end of an edit disables the field: it's told already
        was_running, self._is_running = self._is_running, True
        try:
            for reference, count in self._methods:
                method = reference()
                if method is None:
                    continue
                try:
                    method(*args[:count])
                except GivenBackError:
                    return
                except Exception:  # noqa: BLE001 (reported through the hook, as by PySide)
                    sys.excepthook(*sys.exc_info())
        finally:
            self._is_running = was_running


@contextlib.contextmanager
def ending_edits() -> Generator[None]:
    """Disable or hide the field that the user is in, which may report the end of the edit.

    Not again from a callback of that same report, such as one that disables the field at Enter.
    """
    ended, QtSlot.ends_edits = QtSlot.ends_edits, True
    try:
        yield
    finally:
        QtSlot.ends_edits = ended


def connect_slot(
    signal: SignalInstance,
    parent: QObject,
    *methods: Callable[..., object],
    renderer: ShowsCode | None = None,
) -> None:
    """Call the bound `methods`, in order, on each emit of `signal`, while `parent` lives.

    `parent` holds the slot: without it, the slot would be collected, and its connection
    gone. With `renderer`, not while it shows a value that code set.
    """
    signal.connect(QtSlot(parent, methods, renderer).call)


@functools.cache
def _method_positional_count(function: Callable[..., object]) -> int | None:
    """Get how many positional arguments the method `function` takes; None for any number.

    Read once per function: a page connects the same methods of each of its widgets.
    """
    count = _positional_count(function)
    return None if count is None else count - 1  # not `self`
