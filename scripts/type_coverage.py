"""List the typing gaps that Pyrefly finds in src/: each `Any`, each ignore, and the totals.

`make type-coverage` runs it before a release (the technical guide's "Release"). It has no
minimum: the percentages count the annotations, not how far an `Any` reaches. It counts the
attributes without an annotation but does not list them: the type checkers infer their
types, such as that of ``LOGGER = logging.getLogger(__name__)``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _lines(report: dict[str, Any]) -> list[str]:
    """Get a line for each symbol with an `Any` and each ignore, then the totals."""
    lines: list[str] = []
    for module in report["module_reports"]:
        path = Path(module["path"]).relative_to(ROOT).as_posix()
        lines.extend(
            f"{path}:{symbol['location']['line']}: Any in {symbol['name']}"
            for symbol in module["symbol_reports"]
            if symbol["n_any"] > 0
        )
        lines.extend(
            f"{path}:{ignore['location']['line']}: {ignore['kind']}: ignore"
            f"[{', '.join(ignore['codes'])}]"
            for ignore in module["type_ignores"]
        )
    summary = report["summary"]
    lines.append(
        f"{summary['n_modules']:.0f} modules, {summary['n_typable']:.0f} symbols: "
        f"{summary['coverage']:.1f}% typed, {summary['strict_coverage']:.1f}% without Any; "
        f"{summary['n_any']:.0f} with Any, {summary['n_untyped']:.0f} unannotated, "
        f"{summary['n_type_ignores']:.0f} ignores"
    )
    return lines


def main() -> int:
    pyrefly = shutil.which("pyrefly")
    if pyrefly is None:
        sys.stderr.write("pyrefly is missing: run it with `make type-coverage`\n")
        return 2
    done = subprocess.run(  # noqa: S603 (Pyrefly of the environment, on src/)
        [pyrefly, "coverage", "report", "src/**/*.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode != 0:
        sys.stderr.write(done.stdout + done.stderr)
        return done.returncode
    sys.stdout.write("\n".join(_lines(json.loads(done.stdout))) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
