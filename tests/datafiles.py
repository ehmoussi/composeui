"""A measurements file to read, shared by the backend tests of file fields."""

from __future__ import annotations

from attrs import Factory

from composeui.core.view import (
    FormFilePathInputView,
    FormFileUploadView,
    FormView,
    MainView,
    child,
    define_view,
)


@define_view
class DataFileForm(FormView):
    measurements: FormFilePathInputView = child(
        FormFilePathInputView,
        label="Measurements",
        extensions={"CSV": (".csv",), "Text": (".txt", ".text")},
        has_reload=True,
    )
    dataset: FormFileUploadView = child(
        FormFileUploadView, label="Dataset", extensions={"CSV": (".csv",)}
    )
    #: a shapefile's files, which name each other: given together, or dropped with their folder
    shapes: FormFileUploadView = child(
        FormFileUploadView,
        label="Shapes",
        extensions={"Shapefile": (".shp", ".shx", ".dbf")},
        multiple=True,
        drop_area=True,
        drop_hint_text="The .shp, .shx and .dbf files, or their folder",
    )


@define_view
class DataFileMainView(MainView):
    app_title = "Measurements"
    extension = ".measurements"

    form: DataFileForm = Factory(DataFileForm)
