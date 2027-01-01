"""The rules that a widget with a value follows on every backend."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

import attrs
import pytest
from attrs.validators import in_, not_

from composeui.core.view import OMIT, define_view

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from composeui.core.view import View
    from composeui.testing.base import Tools


class WidgetTests:
    """A class of tests: each one that takes `tools` runs on each backend of `backends`."""

    #: the tools of each backend that must show the widget, by the name that the tests take
    backends: ClassVar[Mapping[str, type[Tools]]]

    def pytest_generate_tests(self, metafunc: pytest.Metafunc) -> None:
        if "tools" in metafunc.fixturenames:
            metafunc.parametrize(
                "tools", list(self.backends.values()), ids=list(self.backends), indirect=True
            )

    @pytest.fixture
    def tools(self, request: pytest.FixtureRequest) -> Tools:
        """Give the tools of the backend that the test runs on."""
        tools: Tools = request.param(request)
        return tools


class ValueWidgetTests(WidgetTests):
    """The tests of a widget that shows a value and lets the user change it."""

    #: the field that holds the value
    field: ClassVar[str]
    #: the signal that gives the value, alone, once the user changed it
    signal: ClassVar[str]
    #: a value that the app sets
    code_value: ClassVar[Any]
    #: the value that `change` of the tools gives, from the one of `build`
    user_value: ClassVar[Any]
    #: a value of each other field that can change the value shown, such as a limit
    also_set: ClassVar[Mapping[str, Any]] = {}

    def build(self) -> View:
        """Build the view tested, with another value than `code_value` and `user_value`."""
        # not an abstract method: pytest leaves out an abstract class without a word
        msg = f"write `build` in {type(self).__name__}: it makes the view to test"
        raise NotImplementedError(msg)

    def text_of(self, value: Any) -> str:
        """Get the text that the widget shows for `value`."""
        return str(value)

    @pytest.mark.asyncio
    async def test_it_shows_the_app_s_value_and_reports_only_the_user_s(self, tools: Tools) -> None:
        view, reported = self._build()
        async with tools.open(view):
            self._check(tools, view, getattr(view, self.field))
            async with tools.by_code():
                setattr(view, self.field, self.code_value)
            self._check(tools, view, self.code_value)
            assert reported == [], "the app's change is reported as the user's"

        view, reported = self._build()
        async with tools.open(view):
            await tools.work()
            self._check(tools, view, self.user_value)
            assert reported == [self.user_value], "the user's change isn't reported once"

    @pytest.mark.asyncio
    async def test_it_takes_no_change_while_disabled(self, tools: Tools) -> None:
        view, reported = self._build()
        value = getattr(view, self.field)
        async with tools.open(view):
            async with tools.by_code():
                view.is_enabled = False
            await tools.work()
            self._check(tools, view, value)
            assert reported == [], "a change of a disabled widget is reported"
            async with tools.by_code():
                view.is_enabled = True
            await tools.work()
            self._check(tools, view, self.user_value)

    @pytest.mark.asyncio
    async def test_it_shows_the_view_s_value_again_when_the_view_refuses_the_user_s(
        self, tools: Tools
    ) -> None:
        view, reported = self._build()
        message = "the test refuses this value, as a validator of an app can"
        _add_to_field(view, self.field, validator=not_(in_([self.user_value]), msg=message))
        value = getattr(view, self.field)
        async with tools.open(view):
            await tools.work()
            self._check(tools, view, value)
            assert reported == [], "a value that the view refuses is reported"

    @pytest.mark.asyncio
    async def test_it_shows_and_reports_the_value_that_a_converter_gives(
        self, tools: Tools
    ) -> None:
        def convert(value: Any) -> Any:
            return converted if value == self.user_value else value

        view, reported = self._build()
        # a widget of two values, such as a check box: the converter takes the change back
        is_taken_back = self.code_value == self.user_value
        converted = getattr(view, self.field) if is_taken_back else self.code_value
        _add_to_field(view, self.field, converter=convert)
        async with tools.open(view):
            await tools.work()
            self._check(tools, view, converted)
            expected = [] if is_taken_back else [converted]
            assert reported == expected, "the value reported isn't the view's"

    @pytest.mark.asyncio
    async def test_it_shows_the_value_of_a_study_that_the_user_opens(
        self, tools: Tools, tmp_path: Path
    ) -> None:
        study = tmp_path / "study"
        view, _reported = self._build()
        cls: type[Any] = type(view)
        if attrs.fields_dict(cls)[self.field].metadata.get(OMIT):
            pytest.skip(f"a study doesn't hold {self.field!r}")  # ty: ignore[too-many-positional-arguments]
        async with tools.open(view, build=self.build):
            await tools.work()
            tools.main_view.save_state(study)

        view, reported = self._build()
        async with tools.open(view, build=self.build):
            async with tools.by_code():
                tools.main_view.load_state(study)
            self._check(tools, view, self.user_value)
            assert reported == [], "the study's value is reported as the user's"

    @pytest.mark.asyncio
    async def test_it_shows_the_view_s_value_after_a_change_of_another_field(
        self, tools: Tools
    ) -> None:
        if not self.also_set:
            pytest.skip("`also_set` names no other field")  # ty: ignore[too-many-positional-arguments]
        for name, value in self.also_set.items():
            view, reported = self._build()
            cls: type[Any] = type(view)
            assert name in attrs.fields_dict(cls), f"`also_set` names {name!r}: not a field"
            async with tools.open(view):
                async with tools.by_code():
                    setattr(view, name, value)
                self._check(tools, view, getattr(view, self.field))
                assert reported == [], f"a change of {name!r} is reported as the user's"

    def _build(self) -> tuple[View, list[Any]]:
        """Build the view, and the list of the values that its signal gives."""
        view = self.build()
        value = getattr(view, self.field)
        assert value != self.code_value, "`build` gives `code_value`: give it another value"
        assert value != self.user_value, "`build` gives `user_value`: give it another value"
        reported: list[Any] = []
        getattr(view, self.signal).connect(reported.append)
        return view, reported

    def _check(self, tools: Tools, view: View, value: Any) -> None:
        """Check that the view holds `value` and that its widget shows it."""
        assert getattr(view, self.field) == value, "the view holds another value"
        assert tools.read() == self.text_of(value), "the widget doesn't show the view's value"


def _add_to_field(
    view: View,
    name: str,
    *,
    validator: Callable[[Any, Any, Any], Any] | None = None,
    converter: Callable[[Any], Any] | None = None,
) -> None:
    """Give a field of `view`, and of no other view, a validator or a converter more."""
    cls: type[Any] = type(view)
    field = attrs.fields_dict(cls)[name]
    # `define_view` runs the base's validator too, but takes a converter in the base's place
    both = [change for change in (field.converter, converter) if change is not None]
    given = attrs.field(
        default=field.default,
        validator=validator,
        converter=both or None,
        kw_only=field.kw_only,
        metadata=field.metadata,
    )
    body = {"__module__": cls.__module__, "__annotations__": {name: field.type}, name: given}
    view.__class__ = define_view(type(cls.__name__, (cls,), body))
