# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow", "playwright==1.60.0", "scipy"]
# ///
r"""Check that an app does what `SPEC.md` says, in headless Chromium, as a user does.

Keep `page.py` beside this script. Then check an app that runs, or a folder whose `run.sh` starts
one:

    uv run --with playwright==1.60.0 playwright install chromium   # once
    uv run acceptance.py --url http://localhost:8000
    uv run acceptance.py --app my-app

It prints a line per check, writes `report.json` and images in `--output`, and exits with 1 when a
check fails. It finds the fields by their accessible name and their text, and looks at images of the
3D view: the pipe is the largest thing there that has not the color of the background.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from page import AppPage, CheckError, Report, Server, expect, serve, wait_until
from PIL import Image
from playwright.sync_api import Error, sync_playwright
from scipy import ndimage

if TYPE_CHECKING:
    from collections.abc import Callable

    from numpy.typing import NDArray
    from playwright.sync_api import Browser, FloatRect

    Pixels = NDArray[np.int16]
    Mask = NDArray[np.bool_]

MISES, AXIAL, MOVE = "Von Mises stress (MPa)", "Axial stress (MPa)", "Displacement (mm)"
LIMITS = {MISES: (0.0, 211.7), AXIAL: (-35.7, 164.3), MOVE: (0.0, 0.54)}
#: seconds for an image to follow a change, and for a size to load
FOLLOW, LOAD = 15.0, 60.0
#: seconds without a change after which an image is the last one, also when a server sends slowly
CALM = 1.2
#: seconds for the page to say that it loads: one, and what the test itself takes to see it
NOTICE = 1.5
#: the smallest 3D view, and the least share of it that the pipe covers
VIEW, SHARE = (800, 600), 0.06
#: two images are the same under this mean difference on the pipe, and with this share of pixels
#: that differ by more than `FAR`
MEAN, FAR, FEW = 2.0, 16, 0.01
#: the least number of pixels that lines over the pipe change
LINES = 300
#: how far the colors spread around their middle one, as shares of red and green: one color, several
ONE, SEVERAL = 0.09, 0.12
#: how far a pixel's color goes from the step 5 to the step 20, at the least, for each field. With
#: the scales of colors that people use, it is 0.13 and 0.08. A scale that follows each step gives
#: less for one of them: 0.075 for the first from 0 to its highest value, 0 for the other from its
#: lowest to its highest.
CHANGES = {MISES: 0.1, AXIAL: 0.04}
#: the share of the pipe's outline that two images have in common: the same outline, another one
SAME_OUTLINE, OTHER_OUTLINE = 0.97, 0.9
SHOWN = re.compile(
    r"Shown: (Small|Medium|Large), ([^,]+), step (\d+), ([-−]?[\d.]+) to ([-−]?[\d.]+)"
)
VALUE = re.compile(r"Value: ([-−]?\d[\d.]*)")
PLACES = ("img", "region", "group", "figure", "application")
GROUPS = ["first", "sizes", "sessions", "features"]


# --- The images ---------------------------------------------------------------------------------


def find_pipe(image: Pixels) -> Mask:
    """Get the pixels of the largest thing that differs from the background."""
    border = np.concatenate([image[6], image[-7], image[:, 6], image[:, -7]])
    colors, counts = np.unique(border, axis=0, return_counts=True)
    background = colors[counts.argmax()]
    differs = np.abs(image - background).max(axis=2) > 12  # noqa: PLR2004 (a compressed image)
    differs[:4] = differs[-4:] = differs[:, :4] = differs[:, -4:] = False
    labels, count = ndimage.label(ndimage.binary_opening(differs, iterations=2))
    if not count:
        return np.zeros(differs.shape, dtype=bool)
    sizes: NDArray[np.intp] = np.bincount(labels.ravel())
    sizes[0] = 0
    pipe: Mask = labels == sizes.argmax()
    return pipe


def are_same(one: Pixels, other: Pixels) -> bool:
    """Tell whether two images are the same, on the pixels of the pipe in one or the other."""
    if one.shape != other.shape:
        return False
    pipe = find_pipe(one) | find_pipe(other)
    difference = np.abs(one - other).max(axis=2)[pipe]
    return not difference.size or bool(difference.mean() < MEAN and (difference > FAR).mean() < FEW)


def get_tints(image: Pixels) -> NDArray[np.float64]:
    """Get the shares of red and green of the pipe's pixels: the light changes them little."""
    inside = ndimage.binary_erosion(find_pipe(image), iterations=3)
    pixels = image[inside].astype(np.float64)
    total = pixels.sum(axis=1)
    lit = total > min(90.0, float(np.median(total)) if len(total) else 0.0)
    expect(lit.any(), "the view shows no pipe")
    tints: NDArray[np.float64] = pixels[lit][:, :2] / total[lit, None]
    return tints


def compare_tints(one: Pixels, other: Pixels) -> float:
    """Tell how far the color of a pixel of the pipe goes from an image to the other."""
    pipe = ndimage.binary_erosion(find_pipe(one) & find_pipe(other), iterations=3)
    tints = []
    for image in (one, other):
        pixels = image[pipe].astype(np.float64)
        tints.append(pixels[:, :2] / np.maximum(pixels.sum(axis=1), 1)[:, None])
    return float(np.median(np.linalg.norm(tints[0] - tints[1], axis=1)))


def get_spread(image: Pixels) -> float:
    """Tell how far from the middle color the colors of the pipe go."""
    tints = get_tints(image)
    return float(np.quantile(np.linalg.norm(tints - np.median(tints, axis=0), axis=1), 0.95))


def share_outline(one: Pixels, other: Pixels) -> float:
    first, second = find_pipe(one), find_pipe(other)
    return int((first & second).sum()) / max(int((first | second).sum()), 1)


def get_box(image: Pixels) -> tuple[int, int, int, int]:
    """Get the left, top, right and bottom of the pipe."""
    rows, columns = np.nonzero(find_pipe(image))
    expect(len(rows), "the view shows no pipe")
    return int(columns.min()), int(rows.min()), int(columns.max()), int(rows.max())


# --- The page -----------------------------------------------------------------------------------


class PipePage(AppPage):
    """The page, with its 3D view."""

    def find_view(self) -> FloatRect | None:
        page = self.page
        places = [page.get_by_role(role, name="Pipe", exact=True) for role in PLACES]  # type: ignore[arg-type]
        places += [page.get_by_label("Pipe", exact=True), page.get_by_title("Pipe", exact=True)]
        boxes = [
            box for place in places for one in self.shown(place) if (box := one.bounding_box())
        ]
        return max(boxes, key=lambda box: box["width"] * box["height"], default=None)

    def view(self) -> FloatRect:
        box: FloatRect = wait_until(
            self.find_view, lambda: 'the page has no 3D view whose accessible name is "Pipe"', 10
        )
        return box

    def look(self) -> Pixels:
        """Get the image of the view, as it is now."""
        content = self.page.screenshot(clip=self.view())
        return np.asarray(Image.open(io.BytesIO(content)).convert("RGB")).astype(np.int16)

    def settle(self, unlike: Pixels | None = None, timeout: float = FOLLOW) -> Pixels:
        """Wait for an image that no longer changes, and that differs from `unlike`."""
        end = time.monotonic() + timeout
        before, since = self.look(), time.monotonic()
        while True:
            self.pause(0.2)
            now = self.look()
            if not are_same(now, before):
                before, since = now, time.monotonic()
            is_new = unlike is None or not are_same(now, unlike)
            if is_new and time.monotonic() - since >= CALM:
                return now
            if time.monotonic() > end:
                still = "stays the same" if not is_new else "does not stop changing"
                message = f"the image {still} for {timeout:.0f} seconds"
                raise CheckError(message)

    def wait_for_image(self, right: Pixels, what: str) -> None:
        """Wait for the image `right`, and check that it stays."""
        wait_until(lambda: are_same(self.look(), right), lambda: what, FOLLOW)
        self.pause(0.6)
        expect(are_same(self.look(), right), what)

    def wait_for_state(
        self, size: str, name: str, step: int, *, timeout: float = FOLLOW, low: float | None = None
    ) -> None:
        """Wait for the text "Shown"."""
        limits = LIMITS[name] if low is None else (low, LIMITS[name][1])

        def is_right() -> bool:
            if (found := self.read(SHOWN)) is None:
                return False
            ends = [float(end.replace("−", "-")) for end in found.groups()[3:]]
            right = np.allclose(ends, limits, atol=0.06, rtol=0)
            return found.groups()[:3] == (size, name, str(step)) and right

        def tell() -> str:
            found = self.read(SHOWN)
            right = f"Shown: {size}, {name}, step {step}, {limits[0]:.1f} to {limits[1]:.1f}"
            return f'the page shows "{found[0] if found else "no such text"}", not "{right}"'

        wait_until(is_right, tell, timeout)

    def set_step(self, step: int, size: str = "Small", name: str = MISES) -> None:
        self.fill("Step", step)
        self.wait_for_state(size, name, step)

    def drag(self, right: float, down: float) -> None:
        """Drag from the middle of the pipe."""
        box, (left, top, end, bottom) = self.view(), get_box(self.look())
        x, y = box["x"] + (left + end) / 2, box["y"] + (top + bottom) / 2
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        for part in range(1, 13):
            self.page.mouse.move(x + right * part / 12, y + down * part / 12)
            self.pause(0.02)
        self.page.mouse.up()

    def turn_wheel(self, amount: float) -> None:
        box = self.view()
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        for _ in range(4):
            self.page.mouse.wheel(0, amount / 4)
            self.pause(0.05)


# --- What every app does ------------------------------------------------------------------------


def check_first(open_page: Callable[[], PipePage], report: Report) -> None:
    app, first = open_page(), None
    with report.check("First image: the pipe shows whole, with several colors", app):
        box = app.view()
        size = f"{box['width']:.0f} × {box['height']:.0f}"
        is_large = box["width"] >= VIEW[0] - 1 and box["height"] >= VIEW[1] - 1
        expect(is_large, f"the 3D view is {size}, less than 800 × 600")
        is_inside = box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= 1440  # noqa: PLR2004 (the window)
        expect(is_inside and box["y"] + box["height"] <= 900, "the window does not show it whole")  # noqa: PLR2004 (the window)
        image = app.settle()
        Image.fromarray(image.astype(np.uint8)).save(report.output / "first.png")
        pipe = find_pipe(image)
        expect(pipe.mean() > SHARE, f"the pipe covers {pipe.mean():.0%} of the view")
        left, top, right, bottom = get_box(image)
        height, width = pipe.shape
        is_whole = min(left, top, width - 1 - right, height - 1 - bottom) > 5  # noqa: PLR2004 (the edge)
        expect(is_whole, "the pipe goes out of the view")
        expect(get_spread(image) > SEVERAL, f"the colors hardly change ({get_spread(image):.2f})")
        first = image
    if first is None:
        return
    with report.check("Step: one color at the step 0, and the same image back at 20", app):
        app.set_step(0)
        cold = app.settle(unlike=first)
        Image.fromarray(cold.astype(np.uint8)).save(report.output / "step-0.png")
        spread = get_spread(cold)
        expect(spread < ONE, f"the pipe has several colors at the step 0 ({spread:.2f})")
        app.set_step(20)
        app.wait_for_image(first, "the step 20 does not give its first image back")
    app.page.context.close()
    checks = (check_field, check_camera, check_quick)
    for check in (check_scale, *(partial(one, first=first) for one in checks)):
        app = open_page()  # one page at a time: another one that draws would slow it
        check(app, report)
        app.page.context.close()


def check_scale(app: PipePage, report: Report) -> None:
    with report.check("Scale: a color means the same value at each step", app):
        for name, least in CHANGES.items():
            if name != MISES:
                app.choose("Field", name)
            app.wait_for_state("Small", name, 20)
            last = app.settle()
            app.set_step(5, name=name)
            change = compare_tints(app.settle(unlike=last), last)
            told = f'the colors of "{name}" hardly change from the step 5 to 20 ({change:.3f})'
            expect(change > least, told)
            app.set_step(20, name=name)
            app.wait_for_image(last, "the step 20 does not give its image back")


def check_field(app: PipePage, report: Report, first: Pixels) -> None:
    with report.check("Field: each one changes the colors, not the outline", app):
        before = first
        for name in (AXIAL, MOVE, MISES):
            app.choose("Field", name)
            app.wait_for_state("Small", name, 20)
            now = app.settle(unlike=before)
            share = share_outline(now, first)
            expect(share > SAME_OUTLINE, f'"{name}" moves the pipe ({share:.0%} in common)')
            before = now
        expect(are_same(before, first), "the first field does not give its first image back")


def check_camera(app: PipePage, report: Report, first: Pixels) -> None:
    with report.check("Camera: a drag turns the pipe, the wheel zooms, and a step keeps it", app):
        app.drag(170, 60)
        turned = app.settle(unlike=first)
        Image.fromarray(turned.astype(np.uint8)).save(report.output / "turned.png")
        share = share_outline(turned, first)
        expect(share < OTHER_OUTLINE, f"a drag hardly turns the pipe ({share:.0%} in common)")
        app.turn_wheel(240)
        zoomed = app.settle(unlike=turned)
        ratio = find_pipe(zoomed).sum() / find_pipe(turned).sum()
        expect(abs(ratio - 1) > 0.08, "the wheel does not change the size of the pipe")  # noqa: PLR2004 (seen by a user)
        app.set_step(5)
        other = app.settle(unlike=zoomed)
        share = share_outline(other, zoomed)
        expect(share > SAME_OUTLINE, f"a new step moves the camera ({share:.0%} in common)")
        app.set_step(20)
        app.wait_for_image(zoomed, "a step and back does not give the same image")


def check_quick(app: PipePage, report: Report, first: Pixels) -> None:
    with report.check("Quick changes: the view ends on the last step", app):
        app.set_step(12)
        right = app.settle(unlike=first)
        app.set_step(2)
        app.settle(unlike=right)
        for step in range(3, 13):
            app.fill("Step", step, pause=0.05)
        app.wait_for_state("Small", MISES, 12)
        app.wait_for_image(right, "ten quick changes do not end on the image of the last one")


def check_sizes(app: PipePage, report: Report) -> None:
    app.settle()
    for size in ("Medium", "Large"):
        with report.check(f"Sizes: {size} shows, and a step asked meanwhile", app):
            before = app.look()
            asked = app.choose("Size", size, pause=0)
            notice, is_there = re.compile(rf"Loading {size}"), False
            while time.time() - asked < NOTICE and not is_there:
                shown = app.read(SHOWN)
                is_there = bool(app.read(notice)) or bool(shown and shown[1] == size)
                app.pause(0.03)
            app.fill("Step", 10)
            app.wait_for_state(size, MISES, 10, timeout=LOAD)
            report.say(f"      {size}: {time.time() - asked:.1f} s, by its text")
            ten = app.settle(unlike=before, timeout=LOAD)
            Image.fromarray(ten.astype(np.uint8)).save(report.output / f"{size.lower()}.png")
            expect(is_there, f'the page does not say "Loading {size}" within a second')
            app.set_step(20, size)
            twenty = app.settle(unlike=ten)
            app.set_step(10, size)
            app.wait_for_image(ten, "the step asked during the loading was not the one shown")
            app.set_step(20, size)
            app.wait_for_image(twenty, "the step 20 does not give the same image twice")


def check_sessions(open_page: Callable[[], PipePage], report: Report) -> None:
    with report.check("Two sessions: each has its step and its camera"):
        one, other = open_page(), open_page()
        first = other.settle()
        one.set_step(5)
        five = one.settle(unlike=first)
        one.drag(170, 60)
        turned = one.settle(unlike=five)
        other.pause(1)
        expect(are_same(other.look(), first), "a session changes the view of a page that waits")
        other.set_step(10)
        ten = other.settle(unlike=first)
        share = share_outline(ten, first)
        expect(share > SAME_OUTLINE, "a session turns the pipe of the other")
        expect(are_same(one.look(), turned), "a session changes the view of the other")
        third = open_page()
        expect(are_same(third.settle(), first), "a new page does not open with the first values")


# --- What an app does if its framework can ------------------------------------------------------


def check_edges(app: PipePage) -> None:
    first = app.settle()
    app.check("Edges", on=True)
    edges = app.settle(unlike=first)
    expect(share_outline(edges, first) > SAME_OUTLINE, '"Edges" moves the pipe')
    app.check("Edges", on=False)
    app.wait_for_image(first, '"Edges" off does not give the first image back')


def check_layers(app: PipePage) -> None:
    first = app.settle()
    area = find_pipe(first).sum()
    app.check("Outer layer", on=False)
    inner = app.settle(unlike=first)
    share = find_pipe(inner).sum() / area
    expect(0.6 < share < 0.97, f"without its outer layer, the pipe covers {share:.0%} of before")  # noqa: PLR2004 (70 mm out of 80)
    app.check("Outer layer", on=True)
    app.wait_for_image(first, '"Outer layer" on does not give the first image back')
    app.check("Inner layer", on=False)
    app.settle(unlike=first)
    app.check("Inner layer", on=True)
    app.wait_for_image(first, '"Inner layer" on does not give the first image back')


def look_along(app: PipePage) -> bool:
    """Look at the pipe from its end, when the app has the button for it."""
    if app.look_for_button("Front view") is None:
        return False
    first = app.settle()
    app.click("Front view")
    app.settle(unlike=first)
    return True


def check_deformation(app: PipePage) -> None:
    is_front = look_along(app)
    first = app.settle()
    _, top, _, bottom = get_box(first)
    app.fill("Deformation", 100)
    moved = app.settle(unlike=first)
    share = share_outline(moved, first)
    expect(share < OTHER_OUTLINE, f"the pipe hardly moves ({share:.0%} in common)")
    if is_front:  # the end z = 400 comes down by 53 mm, for a diameter of 160 mm
        down = (get_box(moved)[3] - bottom) / (bottom - top)
        expect(0.2 < down < 0.5, f"the end moves down by {down:.0%} of its height, not 33%")  # noqa: PLR2004
    app.fill("Deformation", 0)
    app.wait_for_image(first, "a deformation of 0 does not give the first image back")


def check_outline(app: PipePage) -> None:
    first = app.settle()
    app.fill("Deformation", 200)
    moved = app.settle(unlike=first)

    def count_new() -> int:
        """Count the pixels that change: thin lines change few of them."""
        return int((np.abs(app.look() - moved).max(axis=2) > FAR).sum())

    app.check("Undeformed shape", on=True)
    wait_until(lambda: count_new() > LINES, lambda: "it does not show", FOLLOW)
    app.check("Undeformed shape", on=False)
    wait_until(lambda: count_new() < LINES / 2, lambda: "it still shows once off", FOLLOW)


def check_cut(app: PipePage) -> None:
    is_front = look_along(app)
    first = app.settle()
    left, _, right, _ = get_box(first)
    app.check("Cut", on=True)
    cut = app.settle(unlike=first)
    share = find_pipe(cut).sum() / find_pipe(first).sum()
    expect(share < 0.97, f"the pipe covers {share:.0%} of before")  # noqa: PLR2004 (a user sees less)
    if is_front:
        now = [(end - left) / (right - left) for end in (get_box(cut)[0], get_box(cut)[2])]
        is_left = abs(now[0]) < 0.05 and abs(now[1] - 0.5) < 0.06  # noqa: PLR2004 (the left half)
        expect(is_left, f"seen from its end, {now[0]:.0%} to {now[1]:.0%} of the pipe is left")
    app.check("Cut", on=False)
    app.wait_for_image(first, '"Cut" off does not give the first image back')


def check_plane(app: PipePage) -> None:
    is_front = look_along(app)
    left, _, right, _ = get_box(app.settle())
    app.check("Cut", on=True)
    half = app.settle()
    app.fill("Cut position (mm)", 41)
    more = app.settle(unlike=half)
    if is_front:
        end = (get_box(more)[2] - left) / (right - left)
        expect(abs(end - 121 / 160) < 0.06, f"the cut is at {end:.0%} of the width, not 76%")  # noqa: PLR2004


def check_range(app: PipePage) -> None:
    app.set_step(0)
    cold = np.median(get_tints(app.settle()), axis=0)
    app.set_step(20)
    first = app.settle()
    app.fill("Low", 200)
    app.wait_for_state("Small", MISES, 20, low=200)
    narrow = app.settle(unlike=first)
    # the outer wall goes up to 176 MPa: it takes the color of the lowest value
    away = float(np.linalg.norm(np.median(get_tints(narrow), axis=0) - cold))
    expect(away < SEVERAL, "the values under the lowest limit do not have its color")
    app.fill("Low", 0)
    app.wait_for_image(first, "the first limits do not give the first image back")


def check_value(app: PipePage) -> None:
    app.choose("Field", AXIAL)
    app.wait_for_state("Small", AXIAL, 20)
    is_front = look_along(app)
    box, (left, top, right, bottom) = app.view(), get_box(app.settle())
    low, high = LIMITS[AXIAL]
    # in the middle of the wall, at the top then at the bottom of the end: 70 mm from the axis
    places = [(0.5, 1 / 16, 151.8), (0.5, 15 / 16, -23.2)] if is_front else [(0.5, 0.5, None)]
    for across, down, right_value in places:
        x = box["x"] + left + across * (right - left)
        y = box["y"] + top + down * (bottom - top)
        app.page.mouse.move(x - 3, y)
        app.page.mouse.move(x, y)
        app.pause(1)
        def is_right(right_value: float | None = right_value) -> bool:
            if (found := app.read(VALUE)) is None:
                return False
            value = float(found[1].replace("−", "-"))
            return low - 1 <= value <= high + 1 and (
                right_value is None or abs(value - right_value) < 12  # noqa: PLR2004 (5 mm away)
            )

        def tell(right_value: float | None = right_value) -> str:
            found = app.read(VALUE)
            return f'the page shows "{found[0] if found else "no value"}", not {right_value}'

        if not is_right():  # no value, or the one of the last click: this app needs a click
            app.page.mouse.click(x, y)
        wait_until(is_right, tell, 5)


def check_front(app: PipePage) -> None:
    app.drag(170, 60)
    first = app.settle()
    app.click("Front view")
    front = app.settle(unlike=first)
    left, top, right, bottom = get_box(front)
    ratio = (right - left) / (bottom - top)
    expect(0.95 < ratio < 1.05, f"the end is not round: {ratio:.2f} times wider than high")  # noqa: PLR2004


def check_file(app: PipePage, output: Path) -> None:
    app.settle()
    button = app.look_for_button("Save image")
    assert button is not None
    with app.page.expect_download() as download:
        button.click()
    file = output / "saved.png"
    download.value.save_as(file)
    try:
        with Image.open(file) as opened:
            kind, image = opened.format, np.asarray(opened.convert("RGB")).astype(np.int16)
    except OSError as error:
        message = f"the file is not an image: {error}"
        raise CheckError(message) from error
    expect(kind == "PNG", f"the file is a {kind}, not a PNG")
    expect(get_spread(image) > SEVERAL, "the image of the file does not show the colors")


def check_features(open_page: Callable[[], PipePage], report: Report) -> None:
    app = open_page()
    field, box, button = app.look_for_field, app.look_for_checkbox, app.look_for_button
    features: dict[str, tuple[bool, Callable[[PipePage], None]]] = {
        "Edges": (bool(box("Edges")), check_edges),
        "Layers": (bool(box("Inner layer") and box("Outer layer")), check_layers),
        "Deformation": (bool(field("Deformation")), check_deformation),
        "Undeformed shape": (bool(box("Undeformed shape")), check_outline),
        "Cut": (bool(box("Cut")), check_cut),
        "Cut position": (bool(field("Cut position (mm)")), check_plane),
        "Low and High": (bool(field("Low") and field("High")), check_range),
        "Value": (bool(app.read(re.compile("Value:"))), check_value),
        "Front view": (bool(button("Front view")), check_front),
        "Save image": (bool(button("Save image")), lambda app: check_file(app, report.output)),
    }
    app.page.context.close()
    for name, (is_there, check) in features.items():
        if not is_there:
            report.features[name] = "absent"
            report.say(f"none  Feature: {name}")
            continue
        before, app = report.failed, open_page()
        with report.check(f"Feature: {name}", app):
            check(app)
        report.features[name] = "wrong" if report.failed > before else "present"
        app.page.context.close()


# --- The run ------------------------------------------------------------------------------------


def check_app(url: str, report: Report, browser: Browser, only: list[str]) -> None:
    pages: list[PipePage] = []

    def open_page() -> PipePage:
        context = browser.new_context(
            viewport={"width": 1440, "height": 900}, accept_downloads=True, locale="en-US"
        )
        pages.append(PipePage(context, url))
        pages[-1].wait_for_state("Small", MISES, 20, timeout=LOAD)
        return pages[-1]

    try:
        if "first" in only:
            check_first(open_page, report)
        if "sizes" in only:
            app = open_page()
            check_sizes(app, report)
            app.page.context.close()
        if "sessions" in only:
            check_sessions(open_page, report)
            for app in pages[-2:]:
                app.page.context.close()
        if "features" in only:
            check_features(open_page, report)
    except (CheckError, Error) as error:  # a page that doesn't open
        report.add("Page: it opens with the first values", str(error).split("\nCall log")[0])
        with contextlib.suppress(Error):
            pages[-1].page.screenshot(path=report.output / "failed-page.png")
    for app in pages:
        report.outside |= app.outside
        report.errors += app.errors
    outside = ", ".join(sorted(report.outside))
    report.add("Network: only localhost", outside and f"the page asked for {outside}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--url", help="The address of an app that runs.")
    where.add_argument("--app", type=Path, help="The folder of an app, with its run.sh.")
    parser.add_argument("--output", type=Path, default=Path("acceptance"))
    parser.add_argument("--only", nargs="+", choices=GROUPS, default=GROUPS, help="Fewer checks.")
    arguments = parser.parse_args()
    arguments.output.mkdir(parents=True, exist_ok=True)
    report = Report(arguments.output)
    server = (
        contextlib.nullcontext(Server(arguments.url))
        if arguments.url
        else serve(arguments.app.resolve(), arguments.output.resolve())
    )
    try:
        with server as served, sync_playwright() as playwright:
            # no other host has an address: a page that needs one fails here as it does offline
            rules = "MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"
            browser = playwright.chromium.launch(args=[f"--host-resolver-rules={rules}"])
            check_app(served.url, report, browser, arguments.only)
            browser.close()
    except CheckError as error:
        report.add("Server: it starts", str(error))
    report.write()
    for problem in report.errors:
        report.say(f"note  JavaScript error: {problem}")
    report.say(f"{len(report.results) - report.failed} of {len(report.results)} checks pass")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
