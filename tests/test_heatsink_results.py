"""The heat sink results: the files it comes with, a user's own, and what the sidebar shows."""

from __future__ import annotations

import threading
import time
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

np = pytest.importorskip("numpy")
pytest.importorskip("vtkmodules")

import composeui as cui  # noqa: E402 (after the skips)
from composeui.core.reload import (  # noqa: E402 (after the skips)
    load_reloaded_state,
    save_reloaded_state,
)
from examples.heatsink import results, thermal  # noqa: E402 (after the skips)
from examples.heatsink.results import HeatSinkResults  # noqa: E402 (after the skips)

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

TEMPERATURE, DISPLACEMENT = "Temperature (°C)", "Displacement (mm)"
#: a triangle with a text, a vector and a group of 0s and 1s on its cell, and no field on points
_TRIANGLE = """<?xml version="1.0"?>
<VTKFile type="UnstructuredGrid" version="0.1" byte_order="LittleEndian">
<UnstructuredGrid><Piece NumberOfPoints="3" NumberOfCells="1">
<Points><DataArray type="Float64" NumberOfComponents="3" format="ascii">
0 0 0 1 0 0 0 1 0</DataArray></Points>
<Cells>
<DataArray type="Int64" Name="connectivity" format="ascii">0 1 2</DataArray>
<DataArray type="Int64" Name="offsets" format="ascii">3</DataArray>
<DataArray type="UInt8" Name="types" format="ascii">5</DataArray>
</Cells>
<CellData>
<DataArray type="String" Name="Material" NumberOfTuples="1" format="ascii">65 108 0</DataArray>
<DataArray type="Float64" Name="Stress" NumberOfComponents="3" format="ascii">4 0 0</DataArray>
<DataArray type="Int8" Name="Face" format="ascii">1</DataArray>
<DataArray type="Int32" Name="Indices" NumberOfComponents="3" format="ascii">1 5 7</DataArray>
</CellData>
</Piece></UnstructuredGrid></VTKFile>
"""


@pytest.fixture
def page() -> HeatSinkResults:
    return _started()


def _started() -> HeatSinkResults:
    page = cui.Application(build_main_view=HeatSinkResults).main_view
    page.loaded.emit()  # as `run` does
    page.jobs.wait()
    return page


def _choose(page: HeatSinkResults, result: str) -> None:
    """Choose a result in the list, as the user does."""
    choice = page.controls.result
    choice.value = choice.values[result]
    choice.value_changed.emit(choice.value)
    page.jobs.wait()


def _give(page: HeatSinkResults, path: Path) -> None:
    page.controls.upload.take_file(cui.UploadedFile.of_path(path))
    page.jobs.wait()


def _curve(page: HeatSinkResults) -> tuple[Any, Any]:
    (series,) = page.chart.series
    assert isinstance(series, cui.LineSeries)
    return np.array(series.x), np.array(series.y)


@pytest.mark.parametrize("fin_count", [12, 24])
def test_a_fin_s_curve_gives_the_temperatures_of_the_model(
    page: HeatSinkResults, fin_count: int
) -> None:
    _choose(page, f"{fin_count} fins")
    assert not page.chart.is_visible  # the whole part
    page.controls.group.value = "Fin 1"
    assert page.chart.is_visible
    assert (page.part.shown_field, page.part.shown_groups) == (TEMPERATURE, ["Fin 1"])

    heights, temperatures = _curve(page)
    sink = thermal.HeatSink(fin_count=fin_count)
    solution = thermal.solve(sink)
    bottom, top = sink.base_thickness, sink.base_thickness + sink.fin_height
    assert (heights[0], heights[-1]) == pytest.approx((bottom, top))
    # the model has the temperature between two heights, on either side of the fin's middle
    fin = np.nonzero(~np.isnan(solution.temperatures[-1]))[0][:2]
    between = solution.temperatures[solution.y[:-1] > bottom - 1e-9][:, fin].mean(axis=1)
    assert temperatures[1:-1] == pytest.approx((between[1:] + between[:-1]) / 2, abs=0.02)
    assert temperatures[0] > temperatures[-1] + 2


@pytest.mark.parametrize("fin_count", [12, 24])
def test_a_fin_grows_by_the_expansion_of_its_temperature(
    page: HeatSinkResults, fin_count: int
) -> None:
    _choose(page, f"{fin_count} fins")
    page.controls.group.value = "Fin 6"
    heights, temperatures = _curve(page)
    page.controls.color.value = (DISPLACEMENT, 2)
    raised = _curve(page)[1]

    assert page.part.mesh is not None
    points = page.part.mesh.points
    moved = page.part.mesh.fields[DISPLACEMENT].values
    along = np.polyfit(points[:, 1], moved[:, 1], 1)[0]  # the strain along the fins
    # a long part whose section expands freely, of aluminium: 23e-6 per °C, Poisson's ratio 0.33
    strain = 1.33 * 23e-6 * (temperatures - 25) - 0.33 * along
    grown = ((strain[1:] + strain[:-1]) / 2 * np.diff(heights)).sum()
    assert raised[-1] - raised[0] == pytest.approx(grown, rel=0.01)
    # the depth grows by the mean expansion of the model's section
    solution = thermal.solve(thermal.HeatSink(fin_count=fin_count))
    area = np.diff(solution.y)[:, None] * np.diff(solution.x)
    metal = ~np.isnan(solution.temperatures)
    mean = np.average(solution.temperatures[metal], weights=area[metal])
    assert along == pytest.approx(23e-6 * (mean - 25), rel=1e-3)
    # as much on each side of the middle
    assert moved[:, 0].min() == pytest.approx(-moved[:, 0].max(), rel=1e-3)


def test_the_sidebar_and_the_buttons_set_the_view(page: HeatSinkResults) -> None:
    controls, part = page.controls, page.part
    assert (part.title, part.shown_field, part.shown_groups) == ("12 fins", TEMPERATURE, [])

    controls.color.value = results.GROUPS
    assert part.shown_field is None
    assert part.shown_groups[:3] == ["Base", "Heated face", "Fin 1"]
    assert len(part.shown_groups) == 14
    controls.group.value = "Base"
    assert part.shown_groups == ["Base"]
    assert not page.chart.is_visible  # no field to draw

    controls.color.value = controls.color.values[f"{DISPLACEMENT}, Z"]
    assert (part.shown_field, part.shown_component) == (DISPLACEMENT, 2)
    assert page.chart.title == f"Base: {DISPLACEMENT}, Z"
    controls.other_cells.value = cui.OtherCells.HIDDEN
    controls.edges.is_checked = False
    controls.scale.value = 200
    assert part.other_cells is cui.OtherCells.HIDDEN
    assert not part.edges
    assert (part.deformation, part.deformation_scale) == (DISPLACEMENT, 200)

    for button, side in (
        (page.cameras.front, cui.CameraPreset.FRONT),
        (page.cameras.top, cui.CameraPreset.TOP),
        (page.cameras.iso, cui.CameraPreset.ISO),
    ):
        button.clicked.emit()
        assert part.camera is side


def test_another_result_keeps_the_color_and_the_group_that_it_has(page: HeatSinkResults) -> None:
    _choose(page, "24 fins")
    page.controls.color.value = (DISPLACEMENT, None)
    page.controls.group.value = "Fin 6"
    curve = _curve(page)[1]
    _choose(page, "12 fins")
    assert page.part.title == "12 fins"
    assert (page.part.shown_field, page.part.shown_groups) == (DISPLACEMENT, ["Fin 6"])
    assert (_curve(page)[1] != curve).all()

    _choose(page, "24 fins")
    page.controls.group.value = "Fin 20"
    _choose(page, "12 fins")
    assert page.controls.group.value == ""
    assert page.part.shown_groups == []


@pytest.mark.parametrize(
    ("chosen", "opened"),
    [("24 fins", "24 fins"), ("plate.vtu", "12 fins")],  # the user's own file leaves the list
)
def test_a_reload_opens_a_result_of_the_list(
    page: HeatSinkResults, tmp_path: Path, chosen: str, opened: str
) -> None:
    path = tmp_path / "plate.vtu"
    path.write_text(_TRIANGLE, encoding="utf-8")
    _give(page, path)
    _choose(page, chosen)
    # as the user's own move leaves it: it stays with the part that it shows
    page.part.camera = cui.MeshCamera(position=(1, -3, 1), focal_point=(0, 0, 0))
    save_reloaded_state(page, None, tmp_path)
    reloaded = cui.Application(build_main_view=HeatSinkResults).main_view
    load_reloaded_state(reloaded, None, tmp_path)
    reloaded.jobs.wait()
    assert reloaded.controls.result.value == reloaded.part.title == opened
    assert isinstance(reloaded.part.camera, cui.MeshCamera) == (chosen == opened)
    assert reloaded.part.mesh is not None


def test_a_user_s_file_shows_its_own_groups_and_fields(
    page: HeatSinkResults, tmp_path: Path
) -> None:
    path = tmp_path / "plate.vtu"
    path.write_text(_TRIANGLE, encoding="utf-8")
    # as the user's own move leaves it: it stays for a part of the same size only
    moved = cui.MeshCamera(position=(30, -124, 60), focal_point=(30, 30, 17))
    page.part.camera = moved
    _choose(page, "24 fins")
    assert page.part.camera == moved
    _give(page, path)
    assert isinstance(page.part.camera, cui.CameraSide)

    assert page.part.title == "plate.vtu"
    assert page.controls.result.value == "plate.vtu"
    assert [*page.controls.group.values] == ["Whole part", "Face"]
    assert [*page.controls.color.values] == [
        "Groups",
        "Stress",
        *(f"Stress, {axis}" for axis in "XYZ"),
        "Indices",  # integers, but a vector: not a group
        *(f"Indices, {axis}" for axis in "XYZ"),
    ]
    assert (page.part.shown_field, page.part.deformation) == ("Stress", None)
    page.controls.group.value = "Face"
    assert not page.chart.is_visible  # a value per cell, none at a height
    _choose(page, "12 fins")
    assert page.part.shown_field == TEMPERATURE


def test_a_file_that_cannot_be_read_says_why_until_another_opens(
    page: HeatSinkResults, tmp_path: Path
) -> None:
    page.controls.group.value = "Fin 1"
    cut = tmp_path / "cut.vtu"
    cut.write_bytes((results.FOLDER / results.RESULTS["12 fins"]).read_bytes()[:40_000])
    text = tmp_path / "text.vtu"
    text.write_text("not a mesh", encoding="utf-8")
    for path in (cut, text):
        _give(page, path)
        assert page.status.text == f"Failed: {path.name} can't be read as a VTU file"
        assert page.status.is_visible
        assert not page.part.is_visible
        assert not page.chart.is_visible

    _choose(page, "12 fins")
    assert page.part.is_visible
    assert page.chart.is_visible
    assert not page.status.is_visible


def test_a_result_not_beside_the_script_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    published = results.FOLDER
    monkeypatch.setattr(results, "FOLDER", tmp_path)
    handler = partial(SimpleHTTPRequestHandler, directory=str(published))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            monkeypatch.setattr(results, "FOLDER_URL", f"http://127.0.0.1:{server.server_port}/")
            page = _started()
        finally:
            server.shutdown()
            thread.join()
    assert page.part.mesh is not None
    assert "Fin 12" in page.part.mesh.groups


def test_the_url_names_the_results_in_the_repository() -> None:
    root = Path(__file__).parent.parent
    folder = results.FOLDER_URL.partition("/composeui/main/")[2]
    for file in results.RESULTS.values():
        assert (root / folder / file).is_file()


def test_the_web_page_shows_a_file_that_the_user_uploads() -> None:
    pytest.importorskip("starlette")
    from starlette.testclient import TestClient  # noqa: PLC0415 (the web extra's)

    from composeui.webcore.webapplication import WebApplication  # noqa: PLC0415 (the web extra's)
    from composeui.webcore.webrenderer import WebRenderer  # noqa: PLC0415 (the web extra's)
    from tests.webcore.support import LOCAL_SERVER  # noqa: PLC0415 (the web extra's)

    pages: list[HeatSinkResults] = []

    class ResultsApp(WebApplication[HeatSinkResults]):
        @override
        def setup_session(self, main_view: HeatSinkResults) -> None:
            pages.append(main_view)

    def address(view: cui.View) -> str:
        assert isinstance(view.renderer, WebRenderer)
        return f"/_composeui/widget/{view.renderer.widget_id}"

    app = ResultsApp(build_main_view=HeatSinkResults).create_starlette_app()
    headers = {"Sec-Fetch-Site": "same-origin"}
    with TestClient(app, base_url=LOCAL_SERVER, headers=headers) as client:
        client.get("/")
        (page,) = pages
        file = {"file": ("plate.vtu", _TRIANGLE, "")}
        url = f"{address(page.controls.upload)}/file"
        assert client.post(url, files=file).status_code == HTTPStatus.OK
        for _ in range(600):  # the page's poller: it brings the job's result to the views
            client.get("/_composeui/jobs")
            if page.part.title == "plate.vtu":
                break
            time.sleep(0.05)
        assert page.part.title == "plate.vtu"
        text = client.get("/").text
    assert ">Face</option>" in text  # its group in the list
    assert 'aria-label="Stress' in text  # the legend of its field


def test_the_window_shows_the_result_that_the_job_read(qtbot: QtBot) -> None:
    from qtpy.QtWidgets import QComboBox, QWidget  # noqa: PLC0415 (the pyside6 extra's)

    from composeui.qtcore.qtapplication import QtApplication  # noqa: PLC0415 (as above)
    from composeui.qtcore.qtrenderer import QtWidgetRenderer  # noqa: PLC0415 (as above)

    page = QtApplication(build_main_view=HeatSinkResults).main_view
    page.render(cui.RendererType.QT)
    assert isinstance(page.renderer, QtWidgetRenderer)
    window = page.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.show()
    page.loaded.emit()  # as `run` does

    def groups() -> QComboBox:
        """Get the drop-down list whose choices start with the whole part."""
        lists = window.findChildren(QComboBox)
        return next(choices for choices in lists if choices.itemText(0) == "Whole part")

    qtbot.waitUntil(lambda: groups().count() == 15)
    groups().setCurrentText("Fin 6")
    assert page.part.shown_groups == ["Fin 6"]
    assert page.chart.is_visible
