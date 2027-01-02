"""Tests of the web dialogs."""

from __future__ import annotations

import gc
import sys
import weakref
from typing import TYPE_CHECKING

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core.registry import RendererType
from composeui.core.view import (
    ContentDialogView,
    DialogKind,
    DialogView,
    InputView,
    MainView,
    PageView,
    Router,
    SourceTableView,
    TabPage,
    TabView,
    VerticalView,
    View,
    WebDialog,
    child,
    define_view,
)
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication, WebModelApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    handle_event,
)
from examples.pipecatalogue import (
    PipeCatalogueMainView,
    PipeCatalogueModel,
)
from examples.pipecatalogue import PipeExpander as CataloguePipeExpander
from tests.containeddialogs import (
    HOLDERS,
    CachedMachineOrdersMainView,
    CachedMachines,
    CachedMachinesMainView,
    HolderMainView,
    Machine,
)
from tests.dialogs import DialogsMainView
from tests.formdialog import PipeMainView as EditedPipeMainView
from tests.longdialog import LongDialogMainView
from tests.plotdialog import PlotMainView
from tests.settingsdialog import NO_FOLDER, SettingsMainView
from tests.studydialog import StudyDialogMainView

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.testclient import TestClient


from tests.webcore.support import (
    _Browser,
    _contains,
    _disable_on_submit,
    _element,
    _field_id,
    _find,
    _NoteMainView,
    _swapped,
    _widget_id,
)


def test_a_catalogue_pipe_s_edit_button_opens_the_form_dialog_on_it() -> None:
    views: list[PipeCatalogueMainView] = []

    class CatalogueApp(WebModelApplication[PipeCatalogueMainView, PipeCatalogueModel]):
        @override
        def setup_session(self, main_view: PipeCatalogueMainView) -> None:
            views.append(main_view)

    app = CatalogueApp(
        build_main_view=PipeCatalogueMainView,
        build_model=PipeCatalogueModel,
        setup_model=PipeCatalogueMainView.connect_model,
    )
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        add_id = _widget_id(view.add.add_pipe.renderer)
        name_id = _field_id(view.add.pipe.name)
        client.post(f"/_composeui/widget/{name_id}", data={"event": "input", "value": "Main line"})
        client.post(f"/_composeui/widget/{add_id}", data={"event": "click"})
        (pipe,) = view.catalogue.browser.pipes.item_views
        assert isinstance(pipe, CataloguePipeExpander)
        edit = pipe.buttons.edit.renderer

        body = client.post(f"/_composeui/widget/{_widget_id(edit)}", data={"event": "click"}).text

        dialog = _swapped(body, _widget_id(view.edit_dialog.renderer))
        assert "hidden" not in dialog.attributes
        name = _element(body, _field_id(view.edit_dialog.form.name))
        assert name.attributes["value"] == "Main line"


@pytest.fixture
def edited_pipe() -> Iterator[tuple[TestClient, EditedPipeMainView]]:
    """Serve an app editing a pipe in a form dialog; yield a client and its main view."""
    views: list[EditedPipeMainView] = []

    class EditApp(WebApplication[EditedPipeMainView]):
        @override
        def setup_session(self, main_view: EditedPipeMainView) -> None:
            views.append(main_view)

    app = EditApp(build_main_view=EditedPipeMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


def test_a_form_dialog_swaps_only_its_ok_as_its_form_s_checks_change(
    edited_pipe: tuple[TestClient, EditedPipeMainView],
) -> None:
    client, view = edited_pipe
    dialog_id = _widget_id(view.edit_dialog.renderer)
    accept_id = f"{dialog_id}-accept"
    name_id = _field_id(view.edit_dialog.form.name)

    body = client.post(
        f"/_composeui/widget/{_widget_id(view.edit.renderer)}", data={"event": "click"}
    ).text
    dialog = _swapped(body, dialog_id)
    assert "hidden" not in dialog.attributes
    assert _contains(dialog, name_id)  # the form, in the dialog
    assert "disabled" not in _element(body, accept_id).attributes

    # the name emptied: only OK swaps, disabled, the dialog left as the user has it
    body = client.post(f"/_composeui/widget/{name_id}", data={"event": "input", "value": ""}).text
    assert "disabled" in _swapped(body, accept_id).attributes
    assert "A name is mandatory" in body
    assert f'id="{dialog_id}"' not in body
    # OK anyway: refused, the dialog left open as it is
    body = client.post(f"/_composeui/widget/{dialog_id}", data={"event": "accept"}).text
    assert view.edit_dialog.is_visible
    assert f'id="{dialog_id}"' not in body

    client.post(f"/_composeui/widget/{name_id}", data={"event": "input", "value": "Return"})
    body = client.post(f"/_composeui/widget/{dialog_id}", data={"event": "accept"}).text
    assert "hidden" in _swapped(body, dialog_id).attributes  # closed
    assert "Return, 12 m" in body


@pytest.fixture
def study_dialog() -> Iterator[tuple[TestClient, StudyDialogMainView]]:
    """Serve an app opening a study from a content dialog; yield a client and its main view."""
    views: list[StudyDialogMainView] = []

    class StudyApp(WebApplication[StudyDialogMainView]):
        @override
        def setup_session(self, main_view: StudyDialogMainView) -> None:
            views.append(main_view)

    app = StudyApp(build_main_view=StudyDialogMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


def test_a_content_dialog_shows_its_view_whose_buttons_leave_it_open(
    study_dialog: tuple[TestClient, StudyDialogMainView],
) -> None:
    client, view = study_dialog
    content = view.open_dialog.content
    dialog_id = _widget_id(view.open_dialog.renderer)
    up_id, table_id = _widget_id(content.up.renderer), _widget_id(content.entries.renderer)

    body = client.post(
        f"/_composeui/widget/{_widget_id(view.open.renderer)}", data={"event": "click"}
    ).text
    dialog = _swapped(body, dialog_id)
    assert "hidden" not in dialog.attributes
    assert all(_contains(dialog, element_id) for element_id in (up_id, table_id))
    assert "disabled" in _element(body, f"{dialog_id}-accept").attributes  # nothing selected

    body = client.post(f"/_composeui/widget/{up_id}", data={"event": "click"}).text

    assert view.open_dialog.is_visible
    assert f'id="{dialog_id}"' not in body  # left as the user has it
    assert "notes.txt" in _swapped(body, table_id).text


def test_a_dialog_s_own_buttons_and_check_show_on_the_web_and_act_on_their_posts() -> None:
    views: list[SettingsMainView] = []

    class SettingsApp(WebApplication[SettingsMainView]):
        @override
        def setup_session(self, main_view: SettingsMainView) -> None:
            main_view.settings.open()
            views.append(main_view)

    with _Browser(SettingsApp(build_main_view=SettingsMainView).create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        settings = view.settings
        dialog_id = _widget_id(settings.renderer)
        apply_id, discard_id = (
            _widget_id(settings.apply.renderer),
            _widget_id(settings.discard.renderer),
        )
        log_id = _widget_id(settings.log_view.renderer)
        field_id = _widget_id(settings.content.folder.renderer)
        dialog = _element(page, dialog_id)
        assert all(_contains(dialog, element_id) for element_id in (apply_id, discard_id, log_id))
        footer = [attributes.get("id") for tag, attributes in dialog.descendants if tag == "button"]
        assert footer[-3:] == [apply_id, discard_id, f"{dialog_id}-accept"]  # after Cancel

        body = client.post(
            f"/_composeui/widget/{field_id}", data={"event": "input", "value": ""}
        ).text
        assert NO_FOLDER in _swapped(body, log_id).text
        assert "disabled" in _swapped(body, f"{dialog_id}-accept").attributes
        assert "disabled" in _swapped(body, apply_id).attributes
        assert (
            client.post(f"/_composeui/widget/{apply_id}", data={"event": "click"}).status_code
            == 400
        )

        client.post(f"/_composeui/widget/{field_id}", data={"event": "input", "value": "out"})
        body = client.post(f"/_composeui/widget/{apply_id}", data={"event": "click"}).text
        assert f'id="{dialog_id}"' not in body  # left open, as the user has it
        body = client.post(f"/_composeui/widget/{discard_id}", data={"event": "click"}).text
        assert "hidden" in _swapped(body, dialog_id).attributes
    assert view.answers == ["apply", "discard"]


@define_view
class _ToolBox(VerticalView):
    tool: DialogView = child(DialogView, title="Tool", text="Run the tool?")


@define_view
class _BoxTab(TabPage):
    box: _ToolBox = child(_ToolBox)


@define_view
class _ToolTabs(TabView):
    first: TabPage = child(TabPage, title="First")
    tools: _BoxTab = child(_BoxTab, title="Tools")


@define_view
class _HomePage(PageView):
    route = "home"
    page_title = "Home"


@define_view
class _ToolsPage(PageView):
    route = "tools"
    page_title = "Tools"

    box: _ToolBox = child(_ToolBox)
    tabs: _ToolTabs = child(_ToolTabs)


@define_view
class _ToolsRouter(Router):
    home: _HomePage = child(_HomePage)
    tools: _ToolsPage = child(_ToolsPage)


@define_view
class _ToolsMainView(MainView):
    app_title = "Tools"
    extension = ".tools"

    router: _ToolsRouter = child(_ToolsRouter)


def test_the_dialogs_of_a_page_not_built_follow_its_enabled_state_then_their_tab_s() -> None:
    view = _ToolsMainView()
    session = WebSession(view)
    page = view.router.tools
    tool = page.tabs.tools.box.tool  # in a tab not shown, of a page not built
    answers: list[str] = []
    tool.accepted.connect(lambda: answers.append("tool"))
    page.is_enabled = False
    tool.open()  # the app opens it whatever the page shown
    tool_id = _widget_id(tool.renderer)

    session.handle_event(tool_id, "accept", {})  # a disabled dialog ignores its answer
    assert (answers, tool.is_visible) == ([], True)
    page.is_enabled = True
    session.handle_event(tool_id, "accept", {})
    assert answers == ["tool"]

    session.open_route("tools")  # its tab not built yet: the tab follows the page meanwhile
    page.tabs.tools.is_enabled = False
    tool.open()
    session.handle_event(tool_id, "accept", {})
    assert (answers, tool.is_visible) == (["tool"], True)
    page.tabs.tools.is_enabled = True
    page.tabs.tools.box.is_enabled = False  # in the tab, not built either
    session.handle_event(tool_id, "accept", {})
    assert (answers, tool.is_visible) == (["tool"], True)
    session.close()


@define_view
class _NamePanel(VerticalView):
    name: InputView = child(InputView)
    samples: SourceTableView = child(SourceTableView)


@define_view
class _RenameDialog(ContentDialogView[_NamePanel]):
    content: _NamePanel = child(_NamePanel)


@define_view
class _InnerBox(VerticalView):
    rename: _RenameDialog = child(_RenameDialog)


@define_view
class _OuterBox(VerticalView):
    inner: _InnerBox = child(_InnerBox)


@define_view
class _BoxesPage(PageView):
    route = "boxes"
    page_title = "Boxes"

    outer: _OuterBox = child(_OuterBox)
    machines: CachedMachines = child(CachedMachines)


@define_view
class _MoreTab(TabPage):
    box: _OuterBox = child(_OuterBox)


@define_view
class _OtherTabs(TabView):
    first: TabPage = child(TabPage, title="First")
    more: _MoreTab = child(_MoreTab, title="More")


@define_view
class _OtherPage(PageView):
    route = "other"
    page_title = "Other"

    box: _OuterBox = child(_OuterBox)
    tabs: _OtherTabs = child(_OtherTabs)


@define_view
class _BoxesRouter(Router):
    home: _HomePage = child(_HomePage)
    boxes: _BoxesPage = child(_BoxesPage)
    other: _OtherPage = child(_OtherPage)


@define_view
class _BoxesMainView(MainView):
    """Dialogs in containers and in a list's records, on pages not built at the start."""

    app_title = "Boxes"
    extension = ".boxes"

    router: _BoxesRouter = child(_BoxesRouter)


def _type_name(session: WebSession, dialog: _RenameDialog, name: str) -> None:
    """Post `name` to the field in `dialog`."""
    field_id = _widget_id(dialog.content.name.renderer)
    assert session.handle_event(field_id, "change", {"value": name}) is not None


@pytest.mark.parametrize("container", ["outer", "inner"])
def test_a_dialog_of_a_page_not_built_follows_the_containers_around_it(container: str) -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    page = view.router.boxes
    rename = page.outer.inner.rename
    box = {"outer": page.outer, "inner": page.outer.inner}[container]
    dialog_id = _widget_id(rename.renderer)

    box.is_enabled = False
    rename.open()  # the app opens it whatever the page shown

    # as the containers of a page built do: the page shows it disabled, and no post acts
    shown = _element(session.page_html(), dialog_id)
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Pump")
    session.handle_event(dialog_id, "accept", {})
    assert "data-keep-open" in shown.attributes
    assert (rename.content.name.text, rename.is_visible) == ("", True)

    box.is_enabled = True
    _type_name(session, rename, "Pump")
    assert rename.content.name.text == "Pump"

    session.open_route("boxes")  # its containers have renderers now
    box.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Valve")
    session.close()


@pytest.mark.parametrize("refused", ["closed dialog", "hidden content"])
def test_a_dialog_of_a_hidden_container_refuses_what_it_does_not_show(refused: str) -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    session.open_route("boxes")
    box = view.router.boxes.outer
    rename = box.inner.rename
    box.is_visible = False
    rename.open()
    _type_name(session, rename, "Pump")

    if refused == "closed dialog":
        rename.is_visible = False
    else:
        rename.content.is_visible = False  # around the field, in the dialog

    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Valve")
    assert rename.content.name.text == "Pump"
    session.close()


def test_a_record_s_dialog_on_a_page_not_built_follows_its_list_and_its_record() -> None:
    view = _BoxesMainView()
    machines = view.router.boxes.machines
    machines.items = ["Machine 1"]
    session = WebSession(view)
    (machine,) = machines.item_views
    assert isinstance(machine, Machine)
    machine.confirm.open()
    confirm_id = _widget_id(machine.confirm.renderer)

    for container in (machines, machine):
        container.is_enabled = False
        session.handle_event(confirm_id, "accept", {})  # a disabled dialog ignores its answer
        assert machine.confirm.is_visible
        container.is_enabled = True

    session.handle_event(confirm_id, "accept", {})
    assert machines.items == []  # its answer deletes the record
    session.close()


def test_a_closed_dialog_s_table_on_a_page_not_built_follows_its_container() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    page = view.router.boxes
    samples = page.outer.inner.rename.content.samples
    samples.search = "pump"
    page.outer.is_enabled = False

    with pytest.raises(UnsupportedEventError):
        session.handle_event(_widget_id(samples.renderer), "search", {"value": ""})

    assert samples.search == "pump"
    session.close()


def test_a_dialog_moved_on_a_page_not_built_follows_the_containers_it_is_in_now() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    outer = view.router.boxes.outer
    rename = outer.inner.rename
    rename.open()

    replaced = weakref.ref(outer.inner)
    outer.inner = _InnerBox(rename=rename, is_enabled=False)
    gc.collect()
    assert replaced() is None  # with the uploads that it alone showed
    shown = _element(session.page_html(), _widget_id(rename.renderer))
    assert "data-keep-open" in shown.attributes  # disabled, as its container
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Pump")
    outer.inner = _InnerBox(rename=rename)
    _type_name(session, rename, "Pump")

    assert rename.content.name.text == "Pump"
    session.close()


def test_a_closed_dialog_is_drawn_once_the_app_replaced_its_container_on_a_page_not_built() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    outer = view.router.boxes.outer
    rename = outer.inner.rename

    outer.inner = _InnerBox(rename=rename)
    gc.collect()  # the container that it was in is gone

    assert _element(session.page_html(), _widget_id(rename.renderer)).tag == "dialog"
    session.close()


def _open_page(session: WebSession, page: PageView) -> str:
    """Click `page`'s link; get the answer."""
    shown = session.handle_event(_widget_id(page.action.renderer), "triggered", {})
    assert shown is not None
    return shown[0]


@pytest.mark.parametrize("is_posted_to_first", [False, True])
@pytest.mark.parametrize("routes", [("boxes", "other"), ("other", "boxes")])
def test_a_dialog_moved_to_another_page_not_built_acts_there_whichever_page_shows_first(
    routes: tuple[str, str], *, is_posted_to_first: bool
) -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    boxes, other = view.router.boxes, view.router.other
    rename = boxes.outer.inner.rename
    dialog_id = _widget_id(rename.renderer)
    rename.open()
    boxes.outer.inner = _InnerBox()
    other.box.inner = _InnerBox(rename=rename)
    if is_posted_to_first:
        _type_name(session, rename, "Pump")
        other.box.is_enabled = False
        with pytest.raises(UnsupportedEventError):
            _type_name(session, rename, "Valve")
        other.box.is_enabled = True

    for route in routes:
        page = view.router.page(route)
        assert page is not None
        sent = _find(_open_page(session, page), dialog_id)
        assert sent is None or sent.attributes.get("hx-swap-oob") != "delete"
        # it follows the containers of the page it is in now, not those that it left
        boxes.outer.is_enabled = False
        _type_name(session, rename, f"Valve {route}")
        assert rename.content.name.text == f"Valve {route}"
        other.box.is_enabled = False
        with pytest.raises(UnsupportedEventError):
            _type_name(session, rename, "Pump")
        boxes.outer.is_enabled = other.box.is_enabled = True

    assert session.page_html().count(f'id="{dialog_id}"') == 1
    session.handle_event(dialog_id, "accept", {})
    assert not rename.is_visible
    session.close()


def test_a_dialog_moved_to_a_tab_not_shown_of_the_page_shown_acts_there() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    boxes, other = view.router.boxes, view.router.other
    rename = boxes.outer.inner.rename
    rename.open()
    _open_page(session, other)

    boxes.outer.inner = _InnerBox()
    other.tabs.more.box.inner = _InnerBox(rename=rename)
    _type_name(session, rename, "Pump")
    assert rename.content.name.text == "Pump"
    # in the tab, then once it is built, by which the page has a renderer for its box
    for current_index in (0, 1):
        other.tabs.current_index = current_index
        other.tabs.more.box.is_enabled = False
        with pytest.raises(UnsupportedEventError):
            _type_name(session, rename, "Valve")
        other.tabs.more.box.is_enabled = True
        _type_name(session, rename, f"Valve {current_index}")
    assert rename.content.name.text == "Valve 1"
    session.close()


def test_a_dialog_moved_to_another_page_not_built_and_back_follows_its_containers_again() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    boxes, other = view.router.boxes, view.router.other
    rename = boxes.outer.inner.rename
    rename.open()

    boxes.outer.inner = _InnerBox()
    other.box.inner = _InnerBox(rename=rename)
    _type_name(session, rename, "Pump")
    other.box.inner = _InnerBox()
    boxes.outer.inner = _InnerBox(rename=rename)
    other.box.is_enabled = False
    _type_name(session, rename, "Valve")
    assert rename.content.name.text == "Valve"
    boxes.outer.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Pump")

    _open_page(session, other)
    _open_page(session, boxes)
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Pump")
    boxes.outer.is_enabled = True
    _type_name(session, rename, "Pump")
    assert rename.content.name.text == "Pump"
    session.close()


def _is_added(body: str, dialog_id: str) -> bool:
    """Tell whether the answer `body` adds the dialog at the page's end, once."""
    elements = _element(f'<div id="response">{body}</div>', "response").descendants
    ends = [a for _, a in elements if a.get("hx-swap-oob") == "beforeend:#app"]
    return (
        len(ends) == 1
        and body.count(f'id="{dialog_id}"') == 1
        and "hx-swap-oob" not in _element(body, dialog_id).attributes
    )


def test_a_dialog_replaced_on_a_page_not_built_takes_no_post_and_goes_once_the_page_shows() -> None:
    view = _BoxesMainView()
    session = WebSession(view)
    box = view.router.boxes.outer.inner
    old = box.rename
    old_id = _widget_id(old.renderer)
    answers: list[str] = []
    old.accepted.connect(lambda: answers.append("old"))
    old.open()

    box.rename = new = _RenameDialog()
    new.accepted.connect(lambda: answers.append("new"))
    new.open()
    with pytest.raises(UnsupportedEventError):
        _type_name(session, old, "Pump")
    with pytest.raises(UnsupportedEventError):
        session.handle_event(_widget_id(old.content.samples.renderer), "clear_filters", {})
    with pytest.raises(UnsupportedEventError):
        session.handle_event(old_id, "accept", {})
    box.rename = old  # the app puts it back: it takes posts again
    _type_name(session, old, "Valve")
    box.rename = new

    shown = session.handle_event(_widget_id(view.router.boxes.action.renderer), "triggered", {})
    assert shown is not None
    new_id = _widget_id(new.renderer)
    assert _element(shown[0], old_id).attributes.get("hx-swap-oob") == "delete"
    assert _is_added(shown[0], new_id)
    assert session.handle_event(old_id, "accept", {}) is None
    assert session.handle_event(_widget_id(old.content.name.renderer), "change", {}) is None
    assert session.handle_event(new_id, "accept", {}) is not None
    assert (old.content.name.text, answers) == ("Valve", ["new"])
    session.close()


def test_a_dialog_moved_to_a_tab_not_built_then_replaced_goes_once_the_tab_shows() -> None:
    """The tab holds the dialog meanwhile, not its page, which is built and drops nothing."""
    view = _BoxesMainView()
    session = WebSession(view)
    boxes, other = view.router.boxes, view.router.other
    rename = boxes.outer.inner.rename
    dialog_id = _widget_id(rename.renderer)
    rename.open()
    _open_page(session, other)
    boxes.outer.inner = _InnerBox()
    other.tabs.more.box.inner = _InnerBox(rename=rename)
    _type_name(session, rename, "Pump")

    other.tabs.more.box.inner = _InnerBox()
    with pytest.raises(UnsupportedEventError):
        _type_name(session, rename, "Valve")
    shown = session.handle_event(_widget_id(other.tabs.renderer), "select", {"index": "1"})

    assert shown is not None
    assert _element(shown[0], dialog_id).attributes.get("hx-swap-oob") == "delete"
    assert session.handle_event(dialog_id, "accept", {}) is None
    assert rename.content.name.text == "Pump"
    session.close()


@pytest.mark.parametrize("is_by_address", [False, True])
def test_the_dialog_of_a_record_deleted_on_a_page_not_built_goes_and_comes_back_with_it(
    *, is_by_address: bool
) -> None:
    view = _BoxesMainView()
    machines = view.router.boxes.machines
    machines.items = ["Machine 1", "Machine 2"]
    session = WebSession(view)
    machine = machines.item_views[0]
    assert isinstance(machine, Machine)
    confirm_id = _widget_id(machine.confirm.renderer)
    to_boxes = _widget_id(view.router.boxes.action.renderer)
    to_home = _widget_id(view.router.home.action.renderer)
    assert confirm_id in session.page_html()

    machines.items = ["Machine 2"]
    if is_by_address:
        session.open_route("boxes")
        assert confirm_id not in session.page_html()
    else:
        shown = session.handle_event(to_boxes, "triggered", {})
        assert shown is not None
        assert _element(shown[0], confirm_id).attributes.get("hx-swap-oob") == "delete"
    assert session.handle_event(confirm_id, "accept", {}) is None

    def give_back(_route: str) -> None:
        machines.items = ["Machine 1", "Machine 2"]
        machine.confirm.open()

    view.router.route_changed.connect(give_back)
    back = session.handle_event(to_home, "triggered", {})
    assert back is not None
    assert _is_added(back[0], confirm_id)
    session.handle_event(confirm_id, "accept", {})
    assert machines.items == ["Machine 2"]
    session.close()


def test_a_dialog_keeps_its_container_once_its_page_rendered_again_is_shown() -> None:
    view = _ToolsMainView()
    view.render(RendererType.WEB)
    view.render(RendererType.WEB)  # as a test or a script may: its column adopts the dialog
    page = view.router.tools
    tool = page.box.tool
    answers: list[str] = []
    tool.accepted.connect(lambda: answers.append("tool"))

    view.router.navigate("tools")
    page.box.is_enabled = False
    tool.open()

    assert isinstance(tool.renderer, WebRenderer)
    handle_event(tool.renderer, "accept", {})  # a disabled dialog ignores its answer
    assert (answers, tool.is_visible) == ([], True)


@pytest.fixture
def dialog_views() -> list[DialogsMainView]:
    """Each session's main view, kept by `dialog_client`'s app."""
    return []


@pytest.fixture
def dialog_client(dialog_views: list[DialogsMainView]) -> Iterator[TestClient]:
    class DialogsApp(WebApplication[DialogsMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=DialogsMainView)

        @override
        def setup_session(self, main_view: DialogsMainView) -> None:
            dialog_views.append(main_view)

    with _Browser(DialogsApp().create_starlette_app()) as client:
        client.get("/")  # starts the session
        yield client


@pytest.fixture
def dialogs_main_view(
    dialog_views: list[DialogsMainView], dialog_client: TestClient
) -> DialogsMainView:
    dialog_client.get("/")  # the client's own session: still the one view built so far
    (main_view,) = dialog_views
    return main_view


def test_an_action_opens_a_dialog_whose_answers_close_it(
    dialogs_main_view: DialogsMainView, dialog_client: TestClient
) -> None:
    dialog_id = _widget_id(dialogs_main_view.confirm_clear.renderer)
    name_id = _widget_id(dialogs_main_view.name.renderer)
    clear_id = _widget_id(dialogs_main_view.edit_menu.clear.renderer)

    def post(widget_id: str, event: str) -> str:
        response: httpx.Response = dialog_client.post(
            f"/_composeui/widget/{widget_id}", data={"event": event}
        )
        return response.text

    closed = _element(dialog_client.get("/").text, dialog_id)
    assert closed.tag == "dialog"
    assert "hidden" in closed.attributes

    body = post(clear_id, "triggered")
    dialog = _swapped(body, dialog_id)
    assert "hidden" not in dialog.attributes
    assert dialog.attributes["hx-trigger"] == "cancel from:self"  # Escape
    title_id = dialog.attributes["aria-labelledby"]
    text_id = dialog.attributes["aria-describedby"]
    assert title_id is not None
    assert text_id is not None
    assert _element(body, title_id).text == "Clear the name"
    assert _element(body, text_id).text == "The name will be lost."
    buttons = [
        attributes.get("hx-vals") for tag, attributes in dialog.descendants if tag == "button"
    ]
    assert buttons == ['{"event": "reject"}', '{"event": "accept"}']

    body = post(dialog_id, "dismiss")  # Escape rejects a confirmation
    assert "hidden" in _swapped(body, dialog_id).attributes
    assert _find(body, name_id) is None

    post(clear_id, "triggered")
    body = post(dialog_id, "accept")
    assert "hidden" in _swapped(body, dialog_id).attributes
    assert _swapped(body, name_id).text == ""

    assert post(dialog_id, "accept") == ""  # a second click on the closed dialog


def test_a_disabled_dialog_cannot_be_answered(
    dialogs_main_view: DialogsMainView, dialog_client: TestClient
) -> None:
    dialog = dialogs_main_view.confirm_clear
    dialog_id = _widget_id(dialog.renderer)
    dialog.is_enabled = False
    dialog.text = "<b>busy</b>"
    dialog.open()

    page = dialog_client.get("/").text
    element = _element(page, dialog_id)
    assert "hx-trigger" not in element.attributes
    assert "data-keep-open" in element.attributes  # the page's script keeps it open
    buttons = [attributes for tag, attributes in element.descendants if tag == "button"]
    assert all("disabled" in attributes for attributes in buttons)
    assert "<b>busy</b>" in element.text
    assert all(tag != "b" for tag, _ in element.descendants)

    dialog_client.post(f"/_composeui/widget/{dialog_id}", data={"event": "accept"})
    assert dialog.is_visible
    assert dialogs_main_view.name.text == "Ada"


def test_a_page_dialog_shows_outside_the_pages_hidden_slots(
    notes: tuple[TestClient, _NoteMainView],
) -> None:
    """A page that isn't shown hides its content: its dialog would never show."""
    client, main_view = notes
    main_view.pages.note.note.open()
    page = client.get("/inputs").text

    dialog_id = _widget_id(main_view.pages.note.note.renderer)
    assert "hidden" not in _element(page, dialog_id).attributes
    router = _element(page, _widget_id(main_view.pages.renderer))
    assert all(attributes.get("id") != dialog_id for _, attributes in router.descendants)


@pytest.mark.parametrize("disabled", ["page", "router"])
def test_disabling_a_page_disables_its_dialog_drawn_apart_from_it(
    notes: tuple[TestClient, _NoteMainView], disabled: str
) -> None:
    client, main_view = notes
    dialog = main_view.pages.note.note
    dialog.open()
    container = main_view.pages.note if disabled == "page" else main_view.pages
    submit_id = _disable_on_submit(main_view, container)
    body = client.post(f"/_composeui/widget/{submit_id}", data={"event": "click"}).text

    dialog_id = _widget_id(dialog.renderer)
    swapped = _swapped(body, dialog_id)
    assert "hx-trigger" not in swapped.attributes  # Escape doesn't dismiss it
    buttons = [attributes for tag, attributes in swapped.descendants if tag == "button"]
    assert all("disabled" in attributes for attributes in buttons)
    # a stale page's answer is ignored, as a disabled dialog's own
    client.post(f"/_composeui/widget/{dialog_id}", data={"event": "accept"})
    assert dialog.is_visible


@pytest.mark.parametrize("question", ["replace_file", "discard_changes"])
def test_the_main_view_s_questions_before_losing_data_focus_cancel(
    notes: tuple[TestClient, _NoteMainView], question: str
) -> None:
    client, main_view = notes
    dialog: DialogView = getattr(main_view, question)
    dialog.open()

    element = _element(client.get("/inputs").text, _widget_id(dialog.renderer))
    focused = [
        attributes.get("hx-vals")
        for tag, attributes in element.descendants
        if tag == "button" and "autofocus" in attributes
    ]
    assert focused == ['{"event": "reject"}']


@pytest.fixture
def holders() -> Iterator[tuple[TestClient, HolderMainView]]:
    """Serve an app holding dialogs in its layouts, form and records; yield it with its view."""
    views: list[HolderMainView] = []

    class HolderApp(WebApplication[HolderMainView]):
        @override
        def setup_session(self, main_view: HolderMainView) -> None:
            views.append(main_view)

    app = HolderApp(build_main_view=HolderMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


@pytest.mark.parametrize("holder_name", HOLDERS)
def test_the_dialogs_of_a_layout_or_a_form_are_drawn_once_at_the_page_s_end(
    holders: tuple[TestClient, HolderMainView], holder_name: str
) -> None:
    client, view = holders
    holder = view.holder(holder_name)
    page = client.get("/").text

    holder_element = _element(page, _widget_id(holder.renderer))
    for dialog in (holder.editor, holder.confirm):
        dialog_id = _widget_id(dialog.renderer)
        assert page.count(f'id="{dialog_id}"') == 1
        assert not _contains(holder_element, dialog_id)
        assert _contains(_element(page, "app"), dialog_id)


def test_a_record_s_dialog_is_added_at_the_page_s_end_and_removed_with_its_record(
    holders: tuple[TestClient, HolderMainView],
) -> None:
    client, view = holders

    body = client.post(
        f"/_composeui/widget/{_widget_id(view.add.renderer)}", data={"event": "click"}
    ).text

    (machine,) = view.machines.item_views
    assert isinstance(machine, Machine)
    dialog_id = _widget_id(machine.confirm.renderer)
    # not in the record, nor in the page sent before: put at its end, open
    assert body.count(f'id="{dialog_id}"') == 1
    assert not _contains(_element(body, _widget_id(machine.renderer)), dialog_id)
    response = _element(f'<div id="response">{body}</div>', "response").descendants
    assert any(a.get("hx-swap-oob") == "beforeend:#app" for _, a in response)
    dialog = _element(body, dialog_id)
    assert dialog.tag == "dialog"
    assert "hidden" not in dialog.attributes
    assert client.get("/").text.count(f'id="{dialog_id}"') == 1

    body = client.post(f"/_composeui/widget/{dialog_id}", data={"event": "accept"}).text

    assert view.machines.items == []
    gone = _element(body, dialog_id)
    assert gone.attributes.get("hx-swap-oob") == "delete"


def test_a_record_added_and_removed_in_one_request_sends_nothing_of_its_dialog(
    holders: tuple[TestClient, HolderMainView],
) -> None:
    client, view = holders
    built: list[str] = []

    def remove_the_machine() -> None:
        (machine,) = view.machines.item_views
        assert isinstance(machine, Machine)
        built.append(_widget_id(machine.confirm.renderer))
        view.machines.items = []

    view.add.clicked.connect(remove_the_machine)

    body = client.post(
        f"/_composeui/widget/{_widget_id(view.add.renderer)}", data={"event": "click"}
    ).text

    (dialog_id,) = built
    assert dialog_id not in body  # neither added nor deleted: the page never had it


def test_a_record_removed_before_the_page_is_sent_leaves_its_dialog_out_of_it() -> None:
    view = HolderMainView()
    session = WebSession(view)
    view.machines.items = ["Machine 1", "Machine 2"]
    first, second = view.machines.item_views
    assert isinstance(first, Machine)
    assert isinstance(second, Machine)
    first_id = _widget_id(first.confirm.renderer)

    view.machines.items = ["Machine 2"]  # e.g. in `setup_session`

    page = session.page_html()
    assert first_id not in page
    assert page.count(f'id="{_widget_id(second.confirm.renderer)}"') == 1
    session.close()


def test_a_record_s_dialog_given_back_with_its_record_is_put_at_the_page_s_end_again() -> None:
    view = CachedMachinesMainView()
    session = WebSession(view)
    (machine,) = view.machines.item_views
    assert isinstance(machine, Machine)
    dialog_id = _widget_id(machine.confirm.renderer)

    def click(button: View) -> str:
        result = session.handle_event(_widget_id(button.renderer), "click", {})
        assert result is not None
        return result[0]

    hidden = click(view.hide)
    shown = click(view.show)
    # back in the request that hid it: its delete never went out, it swaps in place
    view.hide.clicked.connect(lambda: setattr(view.machines, "items", ["Machine 1"]))
    hidden_and_shown = click(view.hide)
    # outside any request: the page, sent whole next, has it
    view.machines.items = []
    view.machines.items = ["Machine 1"]
    page = session.page_html()
    # gone in a job's callback, whose delete the whole page stands for
    assert view.machines.renderer is not None
    view.machines.renderer.call_on_main_thread(lambda: setattr(view.machines, "items", []))
    page_without = session.page_html()
    shown_again = click(view.show)
    machine.confirm.open()
    accepted = session.handle_event(dialog_id, "accept", {})

    assert _element(hidden, dialog_id).attributes.get("hx-swap-oob") == "delete"
    response = _element(f'<div id="response">{shown}</div>', "response").descendants
    assert any(a.get("hx-swap-oob") == "beforeend:#app" for _, a in response)
    assert _element(shown, dialog_id).tag == "dialog"
    assert _element(hidden_and_shown, dialog_id).attributes.get("hx-swap-oob") == "true"
    assert page.count(f'id="{dialog_id}"') == 1
    assert dialog_id not in page_without
    assert _is_added(shown_again, dialog_id)
    assert accepted is not None
    assert view.machines.items == []
    session.close()


def test_a_record_removed_as_its_session_wakes_shows_its_dialog_once_given_back(
    tmp_path: Path,
) -> None:
    before = WebSession(CachedMachinesMainView())
    before.save_to(tmp_path)
    before.suspend()
    view = CachedMachinesMainView()
    session = WebSession(view)
    (machine,) = view.machines.item_views
    assert isinstance(machine, Machine)
    dialog_id = _widget_id(machine.confirm.renderer)
    view.session_restored.connect(lambda: setattr(view.machines, "items", []))

    session.open_saved(tmp_path)
    page = session.page_html()
    shown = session.handle_event(_widget_id(view.show.renderer), "click", {})

    assert dialog_id not in page
    assert shown is not None
    assert _is_added(shown[0], dialog_id)
    session.close()


def test_a_row_detail_s_dialog_given_back_with_its_row_is_put_at_the_page_s_end_again() -> None:
    view = CachedMachineOrdersMainView()
    session = WebSession(view)
    machine = view.orders.detail_view(0)
    assert isinstance(machine, Machine)
    dialog_id = _widget_id(machine.confirm.renderer)

    def click(button: View) -> str:
        result = session.handle_event(_widget_id(button.renderer), "click", {})
        assert result is not None
        return result[0]

    hidden = click(view.hide)
    shown = click(view.show)
    # back in the request that hid it: its delete never went out, it swaps in place
    view.hide.clicked.connect(view.show.clicked.emit)
    hidden_and_shown = click(view.hide)
    machine.confirm.open()
    opened = session.handle_event(dialog_id, "reject", {})

    assert view.orders.detail_view(0) is machine  # the app's cache gave it back
    assert _element(hidden, dialog_id).attributes.get("hx-swap-oob") == "delete"
    response = _element(f'<div id="response">{shown}</div>', "response").descendants
    assert any(a.get("hx-swap-oob") == "beforeend:#app" for _, a in response)
    assert shown.count(f'id="{dialog_id}"') == 1
    assert _element(hidden_and_shown, dialog_id).attributes.get("hx-swap-oob") == "true"
    assert session.page_html().count(f'id="{dialog_id}"') == 1
    assert opened is not None
    session.close()


@pytest.mark.parametrize("event", ["accept", "reject"])
def test_a_blank_dialog_refuses_an_answer_that_its_page_can_t_send(event: str) -> None:
    view = PlotMainView()
    session = WebSession(view)
    view.plot.can_dismiss = False
    view.plot.open()

    with pytest.raises(UnsupportedEventError):
        session.handle_event(_widget_id(view.plot.renderer), event, {})

    assert view.plot.is_visible


@define_view
class _NoticeMainView(MainView):
    notice: ContentDialogView[InputView] = child(
        ContentDialogView, content=InputView(), kind=DialogKind.MESSAGE
    )


def test_a_dialog_with_ok_alone_refuses_a_cancel() -> None:
    view = _NoticeMainView()
    session = WebSession(view)
    view.notice.open()

    with pytest.raises(UnsupportedEventError):
        session.handle_event(_widget_id(view.notice.renderer), "reject", {})

    assert view.notice.is_visible


def test_a_dialog_s_box_has_the_pixels_that_the_app_gives_it_then_changes() -> None:
    views: list[LongDialogMainView] = []

    def build() -> LongDialogMainView:
        view = LongDialogMainView()
        view.settings.max_height = 400
        view.settings.web = WebDialog(width=700)
        view.settings.open()
        views.append(view)
        return view

    with _Browser(WebApplication(build_main_view=build).create_starlette_app()) as client:
        page = client.get("/").text
        view = views[-1]
        assert 'style="max-width: 700px; max-height: clamp(14rem, 400px, 100vh)"' in page

        name = view.settings.content.first.a

        def lower(_text: str) -> None:
            view.settings.max_height = 300

        name.text_edited.connect(lower)
        body = client.post(
            f"/_composeui/widget/{_field_id(name)}", data={"event": "input", "value": "3"}
        ).text
        _swapped(body, _widget_id(view.settings.renderer))
        assert "max-height: clamp(14rem, 300px, 100vh)" in body
