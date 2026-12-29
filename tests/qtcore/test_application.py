"""Tests of the Qt application: the packages that it loads as it starts."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

from tests.packages import install_package

if TYPE_CHECKING:
    from pathlib import Path

#: as it's imported, it tells whether the app made a widget first, which can settle Qt's OpenGL
_DIAL_RENDERERS = textwrap.dedent(
    """
    from qtpy.QtWidgets import QApplication, QDial

    from composeui.qtcore.qtrenderer import QtWidgetRenderer

    print("imported before the widgets:", QApplication.allWidgets() == [])


    class DialRenderer(QtWidgetRenderer):
        needs_opengl = True

        def render(self):
            self._rendered_object = QDial()


    RENDERERS = {"fake_widgets.dial": DialRenderer}
    """
)

_APP = textwrap.dedent(
    """
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication, QDial

    import composeui as cui
    from composeui.qtcore.qtapplication import QtApplication


    @cui.define_view(renderer_key="fake_widgets.dial")
    class DialView(cui.View):
        pass


    @cui.define_view(renderer_key="broken_widgets.dial")
    class BrokenView(cui.View):
        pass


    @cui.define_view
    class TextTab(cui.TabPage):
        title: str = "Text"
        text: cui.LabelView = cui.child(cui.LabelView, text="Speed")


    @cui.define_view
    class DialTab(cui.TabPage):
        title: str = "Dial"
        dial: DialView = cui.child(DialView)


    @cui.define_view
    class BrokenTab(cui.TabPage):
        title: str = "Broken"
        dial: BrokenView = cui.child(BrokenView)


    @cui.define_view
    class Tabs(cui.TabView):
        text: TextTab = cui.child(TextTab)
        dial: DialTab = cui.child(DialTab)
        broken: BrokenTab = cui.child(BrokenTab)


    @cui.define_view
    class AppView(cui.MainView):
        tabs: Tabs = cui.child(Tabs)


    class ReportedApplication(QtApplication):
        def render(self, backend):
            super().render(backend)
            QTimer.singleShot(0, lambda: report(self.main_view.tabs))  # once the window shows


    def report(tabs):
        print("dial made at the start:", tabs.dial.dial.renderer is not None)
        tabs.current_index = 1
        print("dial shown:", isinstance(tabs.dial.dial.renderer.qt_object, QDial))
        try:
            tabs.broken.dial.render(cui.RendererType.QT)
        except RuntimeError as error:
            print("broken:", error)
        QApplication.quit()


    ReportedApplication(build_main_view=AppView).run()
    """
)


def test_an_app_loads_the_packages_of_its_later_tabs_before_it_makes_a_widget(
    tmp_path: Path,
) -> None:
    """A package can choose Qt's OpenGL as it's imported: a mesh shown first would settle it.

    A package that fails to load stops neither the app nor the other tabs, only its own view.
    """
    dial, broken = "qt = fake_widgets:RENDERERS", "qt = broken_widgets:RENDERERS"
    install_package(tmp_path, "fake-widgets", dial, {"fake_widgets": _DIAL_RENDERERS})
    source = "raise RuntimeError('no library')"
    install_package(tmp_path, "broken-widgets", broken, {"broken_widgets": source})
    script = tmp_path / "app.py"
    script.write_text(_APP)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}

    shown = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert shown.stdout.splitlines() == [
        "imported before the widgets: True",
        "dial made at the start: False",
        "dial shown: True",
        "broken: no library",
    ], shown.stderr
