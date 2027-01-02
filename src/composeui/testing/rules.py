"""The rules that a widget which the user changes follows on every backend."""

from __future__ import annotations

from itertools import chain, combinations
from typing import TYPE_CHECKING, Any, ClassVar

import attrs
import pytest
from attrs.validators import in_, not_
from typing_extensions import override

from composeui.core.view import OMIT, define_view

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from composeui.core.view import View
    from composeui.testing.base import Tools


#: the position of the row that the tests select as the app does
_BY_APP = 2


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


class ChangeTests(WidgetTests):
    """The tests that `ValueWidgetTests` and `SelectionWidgetTests` share.

    They are those of any widget whose user changes a field.
    """

    #: the field that the user changes
    field: ClassVar[str]
    #: the signal that gives the field's value, alone, once the user changed it
    signal: ClassVar[str]
    #: a value of each other field that can change what the widget shows, such as a limit
    also_set: ClassVar[Mapping[str, Any]] = {}

    def build(self) -> View:
        """Build the view tested."""
        # not an abstract method: pytest leaves out an abstract class without a word
        msg = f"write `build` in {type(self).__name__}: it makes the view to test"
        raise NotImplementedError(msg)

    @pytest.mark.asyncio
    async def test_it_shows_the_app_s_value_and_reports_only_the_user_s(self, tools: Tools) -> None:
        view, reported = self._build()
        async with tools.open(view):
            self._check(tools, view, getattr(view, self.field))
            async with tools.by_code():
                setattr(view, self.field, self._by_app(view))
            self._check(tools, view, self._by_app(view))
            assert reported == [], "the app's change is reported as the user's"

        view, reported = self._build()
        async with tools.open(view):
            await self._work(tools)
            self._check(tools, view, self._by_user(view))
            assert reported == [self._by_user(view)], "the user's change isn't reported once"

    @pytest.mark.asyncio
    async def test_it_takes_no_change_while_disabled(self, tools: Tools) -> None:
        view, reported = self._build()
        value = getattr(view, self.field)
        async with tools.open(view):
            async with tools.by_code():
                view.is_enabled = False
            await self._work(tools)
            self._check(tools, view, value)
            assert reported == [], "a change of a disabled widget is reported"
            async with tools.by_code():
                view.is_enabled = True
            await self._work(tools)
            self._check(tools, view, self._by_user(view))

    @pytest.mark.asyncio
    async def test_it_shows_the_view_s_value_again_when_the_view_refuses_the_user_s(
        self, tools: Tools
    ) -> None:
        view, reported = self._build()
        message = "the test refuses this value, as a validator of an app can"
        _add_to_field(view, self.field, validator=not_(in_([self._by_user(view)]), msg=message))
        value = getattr(view, self.field)
        async with tools.open(view):
            await self._work(tools)
            self._check(tools, view, value)
            assert reported == [], "a value that the view refuses is reported"

    @pytest.mark.asyncio
    async def test_it_shows_and_reports_the_value_that_a_converter_gives(
        self, tools: Tools
    ) -> None:
        def convert(value: Any) -> Any:
            return converted if value == user_value else value

        view, reported = self._build()
        # a widget of two values, such as a check box: the converter takes the change back
        code_value, user_value = self._by_app(view), self._by_user(view)
        is_taken_back = code_value == user_value
        converted = getattr(view, self.field) if is_taken_back else code_value
        _add_to_field(view, self.field, converter=convert)
        async with tools.open(view):
            await self._work(tools)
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
            await self._work(tools)
            tools.main_view.save_state(study)

        view, reported = self._build()
        async with tools.open(view, build=self.build):
            async with tools.by_code():
                tools.main_view.load_state(study)
            self._check(tools, view, self._by_user(view))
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
        self._check_built(view)
        reported: list[Any] = []
        getattr(view, self.signal).connect(reported.append)
        return view, reported

    def _check(self, tools: Tools, view: View, value: Any) -> None:
        """Check that the view holds `value` and that its widget shows it."""
        assert getattr(view, self.field) == value, "the view holds another value"
        self._check_shown(tools, view, value)

    # the classes below write these; not abstract either, as `build`
    def _check_built(self, view: View) -> None:
        """Check that `build` gives what the tests start from."""
        raise NotImplementedError

    def _by_app(self, view: View) -> Any:
        """Get the value that the tests set as the app does."""
        raise NotImplementedError

    def _by_user(self, view: View) -> Any:
        """Get the value that `_work` gives."""
        raise NotImplementedError

    async def _work(self, tools: Tools) -> None:
        """Change the field as the user does."""
        raise NotImplementedError

    def _check_shown(self, tools: Tools, view: View, value: Any) -> None:
        """Check that the widget shows `value`, which the view holds."""
        raise NotImplementedError


class ValueWidgetTests(ChangeTests):
    """The tests of a widget that shows a value and lets the user change it.

    `build` gives a view with another value than `code_value` and `user_value`.
    """

    #: a value that the app sets
    code_value: ClassVar[Any]
    #: the value that `change` of the tools gives, from the one of `build`
    user_value: ClassVar[Any]

    def text_of(self, value: Any) -> str:
        """Get the text that the widget shows for `value`."""
        return str(value)

    @override
    def _check_built(self, view: View) -> None:
        value = getattr(view, self.field)
        assert value != self.code_value, "`build` gives `code_value`: give it another value"
        assert value != self.user_value, "`build` gives `user_value`: give it another value"

    @override
    def _by_app(self, view: View) -> Any:
        return self.code_value

    @override
    def _by_user(self, view: View) -> Any:
        return self.user_value

    @override
    async def _work(self, tools: Tools) -> None:
        await tools.work()

    @override
    def _check_shown(self, tools: Tools, view: View, value: Any) -> None:
        assert tools.read() == self.text_of(value), "the widget doesn't show the view's value"


class SelectionWidgetTests(ChangeTests):
    """The tests of a widget that shows rows and lets the user select them with a click.

    The `field` holds the selection, and `signal` gives it. The tools of each backend have
    `select` and `selected`, in place of `change` and `shown`. `build` gives a view of three rows or
    more, with the first one alone selected.
    """

    #: the field that holds the rows
    rows: ClassVar[str]
    #: two rows or more that the app gives in place of those of `build`: the first two have another
    #: text than the rows they replace
    other_rows: ClassVar[Any]
    #: whether a click adds its row to the others, and removes it when it is selected
    selects_several: ClassVar[bool] = False

    def selection_of(self, view: View, positions: Sequence[int]) -> Any:
        """Get the value of `field` once the rows at `positions` are selected.

        The positions are those in `rows`, from 0, the lowest first. There is one of them, or any
        number with `selects_several`, none included. This gives them as a list, for a field that
        holds them: write it for another field, such as one that holds the names of the rows.
        """
        del view  # for a widget whose selection is read from its rows
        return list(positions)

    def text_of(self, view: View, position: int) -> str:
        """Get the text that `selected` of the tools reads for the row at `position`."""
        return str(getattr(view, self.rows)[position])

    @pytest.mark.asyncio
    async def test_each_click_takes_the_place_of_the_row_selected_or_adds_and_removes_it(
        self, tools: Tools
    ) -> None:
        # a field that holds the rows in the order of the clicks has the lowest first too
        clicks: list[tuple[int, list[int]]]
        if self.selects_several:
            clicks = [(1, [0, 1]), (2, [0, 1, 2]), (0, [1, 2]), (1, [2]), (2, [])]
            by_app, last, positions_after = [0, 1], 2, [0, 1, 2]
        else:
            clicks = [(1, [1]), (2, [2]), (1, [1])]
            by_app, last, positions_after = [0], 1, [1]  # the row clicked before the app's
        view, reported = self._build()
        async with tools.open(view):
            expected: list[Any] = []
            for position, positions in clicks:
                await tools.select(tools.widget(), position)
                self._check(tools, view, self.selection_of(view, positions))
                expected.append(self.selection_of(view, positions))
                assert reported == expected, "each click isn't reported once"
            await self._select_by_app(tools, view, by_app)
            await tools.select(tools.widget(), last)
            self._check(tools, view, self.selection_of(view, positions_after))
            expected.append(self.selection_of(view, positions_after))
            assert reported == expected, "a click after the app's selection isn't reported once"
            if self.selects_several:
                await self._select_by_app(tools, view, [])

    @pytest.mark.asyncio
    async def test_a_click_selects_the_row_shown_there_once_the_app_gave_other_rows(
        self, tools: Tools
    ) -> None:
        view, reported = self._build()
        before = [self.text_of(view, position) for position in range(2)]
        async with tools.open(view):
            async with tools.by_code():
                setattr(view, self.rows, self.other_rows)
            for position, text in enumerate(before):
                other = self.text_of(view, position)
                assert other != text, f"`other_rows` has {text!r} at the same place: change it"
            self._check(tools, view, getattr(view, self.field))
            assert reported == [], "the app's new rows are reported as the user's selection"
            await self._select_by_app(tools, view, [0])
            await tools.select(tools.widget(), 1)
            positions = [0, 1] if self.selects_several else [1]
            self._check(tools, view, self.selection_of(view, positions))
            assert reported == [self.selection_of(view, positions)], (
                "the row reported isn't the one shown"
            )

    async def _select_by_app(self, tools: Tools, view: View, positions: Sequence[int]) -> None:
        """Select the rows at `positions` as the app does, and check that the widget shows them."""
        selection = self.selection_of(view, positions)
        async with tools.by_code():
            setattr(view, self.field, selection)
        self._check(tools, view, selection)

    @override
    def _check_built(self, view: View) -> None:
        first, selected = self.selection_of(view, [0]), getattr(view, self.field)
        assert selected == first, (
            f"`build` selects {selected!r}, and `selection_of` gives {first!r} for the first row: "
            "select the first row alone, or correct `selection_of`"
        )
        assert len(getattr(view, self.rows)) > _BY_APP, "`build` gives fewer than three rows"

    @override
    def _by_app(self, view: View) -> Any:
        return self.selection_of(view, [_BY_APP])

    @override
    def _by_user(self, view: View) -> Any:
        return self.selection_of(view, [0, 1] if self.selects_several else [1])

    @override
    async def _work(self, tools: Tools) -> None:
        await tools.select(tools.widget(), 1)

    @override
    def _check_shown(self, tools: Tools, view: View, value: Any) -> None:
        texts = sorted(self.text_of(view, position) for position in self._positions_of(view, value))
        # in any order: Qt gives a list's items in the order of the clicks
        selected = sorted(tools.selected(tools.widget()))
        assert selected == texts, "the rows that look selected aren't the view's"

    def _positions_of(self, view: View, value: Any) -> Sequence[int]:
        """Get the positions of the rows that `value` selects, none when it names no row shown."""
        rows = range(len(getattr(view, self.rows)))
        # the tests select several rows among the first three only
        counts = (2, 3) if self.selects_several else ()
        groups = chain(
            combinations(rows, 1),
            chain.from_iterable(combinations(rows[:3], count) for count in counts),
        )
        return next((some for some in groups if self.selection_of(view, some) == value), ())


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
