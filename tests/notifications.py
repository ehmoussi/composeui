"""An app that says when a run ends, shared by the backend tests of `MainView.notify_system`."""

from __future__ import annotations

from attrs import Factory

from composeui.core.view import (
    ButtonView,
    HorizontalView,
    LabelView,
    MainView,
    NotificationPermission,
    child,
    define_view,
)


@define_view
class RunButtons(HorizontalView):
    allow: ButtonView = child(ButtonView, text="Allow notifications")
    run: ButtonView = child(ButtonView, text="Run")


@define_view
class RunsMainView(MainView):
    app_title = "Runs"

    buttons: RunButtons = Factory(RunButtons)
    #: the permission, as `permission_changed` last reported it
    permission: LabelView = child(LabelView, text="")


def runs_main_view() -> RunsMainView:
    """Build the app: Run ends a run at once, and says so to the system."""
    main_view = RunsMainView()
    main_view.notification.timeout = 0  # no timer left running past a test
    main_view.buttons.run.clicked.connect(lambda: main_view.notify_system("Run 1 ended"))
    main_view.buttons.allow.clicked.connect(main_view.ask_system_notifications)

    def show_permission(permission: NotificationPermission) -> None:
        main_view.permission.text = permission.value

    main_view.notification.permission_changed.connect(show_permission)
    return main_view
