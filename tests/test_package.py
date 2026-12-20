"""What importing ComposeUI loads."""

from __future__ import annotations

import subprocess
import sys


def test_the_frame_helpers_do_not_import_narwhals() -> None:
    """Narwhals takes about 85 ms to import: an app that shows no frame doesn't pay."""
    code = (
        "import sys\n"
        "import composeui.core.dashboard, composeui.core.dataframesource\n"
        "assert 'narwhals' not in sys.modules, 'the frame helpers imported narwhals'\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 (a command the code builds, no user input)
