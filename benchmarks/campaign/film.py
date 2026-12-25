"""The frames that a page draws, and the gestures sent without waiting, for `measure.py`.

It comes from the measures of the meshes (`benchmarks/mesh/measure.py`).
"""

from __future__ import annotations

import base64
import contextlib
import io
import itertools
import json
import threading
import time
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Self

    from numpy.typing import NDArray
    from page import AppPage

    Pixels = NDArray[np.uint8]
    #: left, top, right, and bottom
    Box = tuple[int, int, int, int]
    Point = tuple[float, float]

#: a pixel changed when a color did by more than this, out of 255, and how many can in a picture
#: that stays the same
CHANGED, FEW = 24, 4
#: seconds to wait for a picture that a gesture must still bring
LATEST = 30.0
#: the keys that are not a letter: their code
KEYS = {"ArrowDown": 40, "ArrowUp": 38, "ArrowLeft": 37, "ArrowRight": 39}
CTRL = 2


class Tools:
    """A connection to the page's developer tools, which waits for no answer.

    Playwright waits for the page after each gesture, and a page that draws would slow the hand.
    """

    def __init__(self, app: AppPage, port: int) -> None:
        session = app.page.context.new_cdp_session(app.page)
        target = session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
        session.detach()
        self.frames: list[tuple[float, str]] = []
        self._socket = connect(f"ws://127.0.0.1:{port}/devtools/page/{target}", max_size=None)
        self._number = itertools.count(1)
        threading.Thread(target=self._listen, daemon=True).start()
        # each connection that ends gives the page its whole processor back: slow it here
        if slow := getattr(app, "slow", 0):
            self.send("Emulation.setCPUThrottlingRate", rate=slow)

    def send(self, method: str, **parameters: Any) -> None:
        message = {"id": next(self._number), "method": method, "params": parameters}
        self._socket.send(json.dumps(message))

    def _listen(self) -> None:
        with contextlib.suppress(ConnectionClosed):
            for text in self._socket:
                message = json.loads(text)
                if message.get("method") == "Page.screencastFrame":
                    frame = message["params"]
                    self.frames.append((frame["metadata"]["timestamp"], frame["data"]))
                    self.send("Page.screencastFrameAck", sessionId=frame["sessionId"])

    def move(self, place: Point, *, held: bool = False) -> None:
        button = {"button": "left", "buttons": 1} if held else {"button": "none"}
        self._mouse("mouseMoved", place, **button)

    def press(self, place: Point) -> None:
        self._mouse("mousePressed", place, button="left", buttons=1, clickCount=1)

    def release(self, place: Point) -> None:
        self._mouse("mouseReleased", place, button="left", buttons=0, clickCount=1)

    def click(self, place: Point) -> None:
        self.press(place)
        self.release(place)

    def _mouse(self, kind: str, place: Point, **more: Any) -> None:
        self.send("Input.dispatchMouseEvent", type=kind, x=place[0], y=place[1], **more)

    def key(self, name: str, *, ctrl: bool = False) -> None:
        """Press and release a key: an arrow, or a letter."""
        if name in KEYS:
            both: dict[str, Any] = {"code": name, "windowsVirtualKeyCode": KEYS[name]}
        else:
            both = {"code": f"Key{name.upper()}", "windowsVirtualKeyCode": ord(name.upper())}
        both |= {"key": name, "modifiers": CTRL if ctrl else 0}
        text = {"text": name} if name not in KEYS and not ctrl else {}
        self.send(
            "Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **both, **text
        )
        self.send("Input.dispatchKeyEvent", type="keyUp", **both)

    def close(self) -> None:
        self._socket.close()


class Film:
    """The frames that the page draws, with their times.

    The screencast compresses each block of 8 pixels alone: what does not change keeps its pixels.
    """

    def __init__(self, app: AppPage, port: int) -> None:
        self.app, self.tools = app, Tools(app, port)
        self.tools.send("Page.startScreencast", format="jpeg", quality=90)

    def __enter__(self) -> Self:
        self.app.pause(0.3)  # the first frame is the page before the gesture
        return self

    def __exit__(self, *_: object) -> None:
        self.tools.close()

    def pictures(self, boxes: list[Box], since: int = 0) -> list[tuple[float, list[Pixels]]]:
        """Get the time of each frame and what it has in each box."""
        return [(moment, cut(data, boxes)) for moment, data in self.tools.frames[since:]]

    def wait_for_calm(self, boxes: list[Box], calm: float, most: float = 30.0) -> bool:
        """Wait until nothing changes in the boxes for `calm` seconds."""
        begin = since = time.monotonic()
        count = len(self.tools.frames)
        before = cut(self.tools.frames[-1][1], boxes) if count else None
        while time.monotonic() - since < calm:
            if time.monotonic() - begin > most:
                return False
            self.app.pause(0.05)
            if len(self.tools.frames) == count:
                continue
            count = len(self.tools.frames)
            now = cut(self.tools.frames[-1][1], boxes)
            if before is None or not all(map(is_same, before, now)):
                before, since = now, time.monotonic()
        return True

    def wait_for_final(
        self,
        boxes: list[Box],
        calm: float,
        is_done: Callable[[list[tuple[float, list[Pixels]]]], bool],
    ) -> list[tuple[float, list[Pixels]]] | None:
        """Get the pictures of the film, once they are final."""
        end = time.monotonic() + LATEST
        # a second answer can come after a first calm
        while self.wait_for_calm(boxes, 3 * calm):
            pictures = self.pictures(boxes)
            if is_done(pictures):
                return pictures
            if time.monotonic() > end:
                break
        return None


def cut(data: str, boxes: list[Box]) -> list[Pixels]:
    frame = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
    return [np.asarray(frame.crop(box)) for box in boxes]


def is_same(one: Pixels, other: Pixels) -> bool:
    if np.array_equal(one, other):
        return True
    changes = np.abs(one.astype(np.int16) - other).max(axis=2) > CHANGED
    return int(changes.sum()) <= FEW


def time_final(
    pictures: list[tuple[float, list[Pixels]]], start: float, index: int
) -> float | None:
    """Get the milliseconds from `start` to the first frame that holds the final picture of a box.

    It is None when the box shows its final picture from the first frame on: nothing changed.
    """
    final = pictures[-1][1][index]
    first = len(pictures) - 1
    while first > 0 and is_same(pictures[first - 1][1][index], final):
        first -= 1
    return None if first == 0 else (pictures[first][0] - start) * 1000


def find_shown(pictures: list[tuple[float, list[Pixels]]], known: list[Pixels]) -> NDArray[np.intp]:
    """Get, for each frame and each box, the number of the known picture that is the nearest.

    `known` has the pictures of a box in the order of the drag. When several are the same, such as
    those of a histogram, the last one counts.
    """
    shown = []
    for index, references in enumerate(known):
        frames = np.stack([boxes[index] for _, boxes in pictures])
        distances = find_distances(frames, references)
        nearest = np.argmin(distances, axis=1)
        # a chart that is blank or half drawn looks like none of them: the picture before stays
        is_none = distances.min(axis=1) > distances_between(references) / 4
        for frame in range(1, len(nearest)):
            if is_none[frame]:
                nearest[frame] = nearest[frame - 1]
        last = np.arange(len(references))
        for number in range(len(references) - 2, -1, -1):
            if np.array_equal(references[number], references[number + 1]):
                last[number] = last[number + 1]
        shown.append(last[nearest])
    return np.stack(shown, axis=1)


def distances_between(references: Pixels) -> float:
    """Get the squared distance of the first known picture to the last one."""
    return float(find_distances(references[:1], references)[0, -1])


def find_distances(frames: Pixels, known: Pixels) -> NDArray[np.float32]:
    """Get the squared distance of each frame to each known picture, over the pixels that vary."""
    varies = (known != known[0]).any(axis=(0, 3))
    references = known[:, varies].reshape(len(known), -1).astype(np.float32)
    middle = references.mean(axis=0)
    references -= middle
    others = frames[:, varies].reshape(len(frames), -1).astype(np.float32) - middle
    squares = (references**2).sum(axis=1) + (others**2).sum(axis=1, keepdims=True)
    result: NDArray[np.float32] = squares - 2 * others @ references.T
    return result


def has_changed(pictures: list[tuple[float, list[Pixels]]], count: int) -> bool:
    """Tell whether each of the first `count` boxes shows something else than before the gesture."""
    first, last = pictures[0][1], pictures[-1][1]
    return not any(map(is_same, first[:count], last[:count]))


def film(  # noqa: PLR0913 (what a gesture needs)
    app: AppPage,
    port: int,
    boxes: list[Box],
    act: Callable[[Tools], float | None],
    wait: Callable[[], object],
    calm: float,
    is_done: Callable[[list[tuple[float, list[Pixels]]]], bool] | None = None,
) -> list[float | None]:
    """Do `act`, and give the milliseconds to the final picture of each box.

    The time starts with `act`, or at the time that it gives. `wait` looks at the texts of the page,
    once the gesture had time to end, but a chart can come after them: the pictures are final once
    `is_done` says so, by default when all the boxes changed, and nothing changes any more. When
    they never are, the times are None: the gesture fails.
    """
    with Film(app, port) as camera:
        start = time.time()
        start = act(camera.tools) or start
        app.pause(0.5)
        wait()
        pictures = camera.wait_for_final(
            boxes, calm, is_done or (lambda pictures: has_changed(pictures, len(boxes)))
        )
    if pictures is None:
        return [None] * len(boxes)
    return [time_final(pictures, start, index) for index in range(len(boxes))]
