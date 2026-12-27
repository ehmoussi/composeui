# /// script
# requires-python = ">=3.12"
# dependencies = ["attrs", "numpy", "playwright==1.60.0"]
# ///
r"""Record the memory of an app's server each second: ten pages open, ten studies, then no page.

uv run memory_over_time.py --app apps/composeui --output memory-composeui.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import threading
import time
from pathlib import Path

from acceptance import serve
from measure import USERS, memory, open_page, show_results, start_study
from playwright.sync_api import sync_playwright

#: seconds: before the studies, after them, and once the pages are closed
BEFORE, AFTER, CLOSED = 10, 20, 60


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    samples: list[tuple[float, float, str]] = []
    phase, is_over = "pages", threading.Event()
    logs = arguments.output.with_suffix("").resolve()
    logs.mkdir(parents=True, exist_ok=True)
    with serve(arguments.app.resolve(), logs) as server, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        apps = [open_page(browser, server.url) for _ in range(USERS)]
        begin = time.monotonic()

        def sample() -> None:
            while not is_over.wait(1):
                now, current = time.monotonic() - begin, phase
                samples.append((round(now, 1), round(memory(server.pid), 1), current))

        thread = threading.Thread(target=sample)
        thread.start()
        try:
            time.sleep(BEFORE)
            phase = "studies"
            for app in apps:
                start_study(app)
                show_results(app)
            for app in apps:
                app.wait_for_status("Finished", 200)
            phase = "finished"
            time.sleep(AFTER)
            for app in apps:
                app.page.context.close()
            phase = "closed"
            time.sleep(CLOSED)
        finally:
            is_over.set()
            thread.join()
        browser.close()
    summary = {
        name: round(statistics.mean(mib for _, mib, current in samples if current == name), 1)
        for name in ("pages", "studies", "finished", "closed")
    }
    content = {"mean_mib": summary, "samples": samples}
    arguments.output.write_text(json.dumps(content) + "\n")
    print(arguments.app.name, summary, "studies:", sum(s[2] == "studies" for s in samples), "s")  # noqa: T201


if __name__ == "__main__":
    main()
