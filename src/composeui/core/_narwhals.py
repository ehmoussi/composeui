"""Narwhals, as the frame helpers import it: in their functions, as it is slow to import.

Narwhals looks for NumPy's classes once NumPy is in `sys.modules`, where it is before it has
them while a job's thread imports it. Narwhals 2.28 ignores such a module, but needs Python 3.10:
on Python 3.9, NumPy is imported first, which waits for the thread's import.
"""

from __future__ import annotations

import contextlib
import sys

import narwhals.stable.v2 as nw

if sys.version_info < (3, 10):  # pragma: no cover (only Python 3.9 runs it)
    with contextlib.suppress(ImportError):
        import numpy as np  # noqa: F401 (for the reason above)

__all__ = ["nw"]
