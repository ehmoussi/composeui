"""Fake packages that add renderers to ComposeUI's backends, installed in a test's folder."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def install_package(
    folder: Path, distribution: str, entry_point: str, modules: dict[str, str]
) -> None:
    """Install `distribution` in `folder`, with its modules and an entry point of a backend.

    For example, `entry_point` is ``qt = fake_widgets:RENDERERS``.
    """
    info = folder / f"{distribution.replace('-', '_')}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {distribution}\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text(f"[composeui.renderers]\n{entry_point}\n")
    for name, source in modules.items():
        (folder / f"{name}.py").write_text(source)
