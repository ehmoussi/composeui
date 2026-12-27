# /// script
# requires-python = ">=3.12"
# dependencies = ["attrs", "numpy", "playwright==1.60.0"]
# ///
r"""Time the drawing after a value is typed, without Enter and without leaving the field.

`measure.py` presses Enter after each value. Here the time goes from the last character to the new
caption, at rest. None: the caption is still the old one after 3 seconds.

    uv run typed_input.py --apps apps/composeui apps/react --output typed.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import tempfile
from pathlib import Path

from acceptance import serve
from measure import arm, open_page, read
from playwright.sync_api import Error, sync_playwright

INPUTS = 15
LONGEST = 3


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--apps", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    results: dict[str, list[float | None]] = {}
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as logs:
        for folder in arguments.apps:
            browser = playwright.chromium.launch()
            times = results.setdefault(folder.name, [])
            with serve(folder.resolve(), Path(logs)) as server:
                app = open_page(browser, server.url)
                app.page.wait_for_timeout(1000)
                for number in range(INPUTS):
                    height = 21 + number
                    control = app.field("Fin height (mm)")
                    control.click()
                    control.press("ControlOrMeta+a")
                    control.press_sequentially(f"{height}"[0])
                    arm(app, "input", "typed", f"12 fins, gap 4 mm, height {height} mm")
                    control.press_sequentially(f"{height}"[1])
                    try:
                        times.append(read(app, "typed", LONGEST))
                    except Error:
                        times.append(None)
                        if times == [None] * 3:  # it waits for Enter: no need of more
                            break
                    app.page.wait_for_timeout(300)
            browser.close()
            seen = [found for found in times if found is not None]
            median = round(statistics.median(seen), 1) if seen else None
            print(folder.name, median, "ms,", len(seen), "of", len(times), "seen")  # noqa: T201
    arguments.output.write_text(json.dumps(results) + "\n")


if __name__ == "__main__":
    main()
