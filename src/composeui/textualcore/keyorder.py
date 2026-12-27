"""The user's keys, in the order they were typed: a workaround for a defect of Textual.

Textual hands a key to the focused widget at once, but runs its binding, such as Tab's, only
once the key has come back up to the app, behind the keys that already wait there. Typed while
the app is busy, Tab then "5" writes the "5" in the field that the user left
(https://github.com/Textualize/textual/issues/6605).

This module is all of the workaround. `test_textual_alone_still_mixes_the_keys_up`
(`tests/textualcore/test_keyorder.py`) fails once Textual keeps the order. Then delete this
module, its test module, the base `OrderedKeysApp` of `_ComposeUIApp`, and its paragraph in
`docs/technical-guide/architecture.md`.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Optional

from textual import events
from textual.app import App
from typing_extensions import override

if TYPE_CHECKING:
    from textual.dom import DOMNode
    from textual.timer import Timer

#: how often the app checks whether the key that others wait for has acted
_CHECK_SECONDS = 0.05
#: how many checks a key has to act before the next one goes. Checks, not a time: a callback
#: that keeps the app busy for long delays them too, and counts for one
_STUCK_CHECKS = 10


class OrderedKeysApp(App[None]):
    """An app that gives a key, a paste or a click only once the key or paste before it has acted.

    To know when, a marker follows the key: queued behind it in the focused widget, then in
    each of its parents, up to the app, as the key goes. It then makes the trip again, behind
    what the key posted, such as a button's press, until the focus and the screen stay.

    A key whose handler doesn't end, such as one that waits for the user, holds the next ones
    for `_STUCK_CHECKS` checks only: then they go.
    """

    def __init__(self) -> None:
        super().__init__()
        #: the key or paste that acts, which the next ones wait for
        self._acting: Optional[events.Event] = None
        self._waiting_events: deque[events.Event] = deque()
        #: runs while events wait: a widget's handler can wait for the user, and never end
        self._stuck_timer: Optional[Timer] = None
        self._checks = 0

    @override
    async def on_event(self, event: events.Event) -> None:
        # one forwarded comes back up from its widget: part of the key that acts
        is_users = isinstance(event, (events.InputEvent, events.Paste)) and not event.is_forwarded
        if not is_users:
            await super().on_event(event)
        elif self._acting is None:
            await self._give(event)
        else:
            self._waiting_events.append(event)
            if self._stuck_timer is None:
                self._stuck_timer = self.set_interval(_CHECK_SECONDS, self._check_stuck)

    async def _give(self, event: events.Event) -> bool:
        """Let Textual handle `event`, and return whether the next one waits for it.

        The next one doesn't wait for a mouse event, which moves the focus at once.
        """
        if not isinstance(event, (events.Key, events.Paste)):
            await super().on_event(event)
            return False
        self._acting = event
        self._checks = 0
        target = self.focused or self.screen
        await super().on_event(event)
        self._follow(event, target, None)
        return True

    def _follow(
        self, event: events.Event, node: Optional[DOMNode], start: Optional[DOMNode]
    ) -> None:
        """Queue the marker of `event` in `node`, then in its parents, then in the app.

        `start` is where this trip started, None on the key's own trip.
        """
        if node is None or node is self:
            self.call_later(self._end_trip, event, start)
        else:
            node.call_later(self._follow, event, node.parent, start)

    async def _end_trip(self, event: events.Event, start: Optional[DOMNode]) -> None:
        if event is not self._acting:
            return  # stuck for too long: another key acts already
        target = self.focused or self.screen
        if target is start:
            await self._give_next()
        else:
            # a screen that opens has no focus yet: a key given now would be lost
            self._follow(event, target, target)

    async def _give_next(self) -> None:
        self._acting = None
        while len(self._waiting_events) > 0:
            if await self._give(self._waiting_events.popleft()):
                break  # it gives the next one, once it has acted
        if len(self._waiting_events) == 0 and self._stuck_timer is not None:
            self._stuck_timer.stop()
            self._stuck_timer = None

    async def _check_stuck(self) -> None:
        """Give the next event once the key's handler has waited too long, e.g. for the user."""
        self._checks += 1
        if self._checks >= _STUCK_CHECKS:
            await self._give_next()
