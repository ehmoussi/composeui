"""Color scales: a value's color between a low and a high, e.g. for a table's column."""

from __future__ import annotations

import decimal
import enum
import math
import numbers
import re
import sys
from typing import TYPE_CHECKING, Any, Optional, Union, cast

import attrs
from typing_extensions import assert_never

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from numpy.typing import NDArray

__all__ = ["ColorPalette", "ColorScale", "LogSpacing", "SymlogSpacing"]

_COLOR = re.compile(r"#[0-9a-fA-F]{6}")

#: matplotlib's viridis at 17 even stops: lighter as the value grows, also in grayscale and
#: with color blindness
_VIRIDIS = (
    "#440154", "#48186a", "#472d7b", "#424086", "#3b528b", "#33638d", "#2c728e", "#26828e",
    "#21918c", "#1fa088", "#28ae80", "#3fbc73", "#5ec962", "#84d44b", "#addc30", "#d8e219",
    "#fde725",
)  # fmt: skip
#: Kenneth Moreland's "Cool to Warm", ParaView's default, at 17 even stops: blue, gray at the
#: middle, red
_COOL_TO_WARM = (
    "#3b4cc0", "#4e68d8", "#6282ea", "#779af7", "#8db0fe", "#a3c2fe", "#b9d0f9", "#ccd9ed",
    "#dddcdc", "#ecd3c5", "#f5c4ac", "#f7b093", "#f4987a", "#eb7d62", "#dd5f4b", "#ca3b37",
    "#b40426",
)  # fmt: skip
#: Google's Turbo at 17 even stops, as matplotlib and ParaView have it: a rainbow from dark blue
#: through cyan, green and yellow to dark red, without the false bands of light of jet
_TURBO = (
    "#30123b", "#4040a2", "#466be3", "#4294ff", "#28bceb", "#18ddc2", "#32f298", "#6dfe62",
    "#a4fc3c", "#cdec34", "#eecf3a", "#fdac34", "#fb7e21", "#eb500e", "#d02f05", "#a91601",
    "#7a0403",
)  # fmt: skip
#: matplotlib's cividis at 17 even stops: blue to yellow, the same with color blindness
_CIVIDIS = (
    "#00224e", "#002e6a", "#1a386f", "#32436d", "#434e6c", "#535a6d", "#61656f", "#6f7073",
    "#7d7c78", "#8b8778", "#9a9376", "#aaa073", "#bbad6d", "#ccba64", "#ddc858", "#efd748",
    "#fee838",
)  # fmt: skip
#: matplotlib's inferno at 17 even stops: black, purple, orange, pale yellow
_INFERNO = (
    "#000004", "#0b0724", "#210c4a", "#3d0965", "#57106e", "#71196e", "#8a226a", "#a32c61",
    "#bc3754", "#d04545", "#e35933", "#f1711f", "#f98c0a", "#fcaa0f", "#f9c932", "#f2e865",
    "#fcffa4",
)  # fmt: skip
_GRAY = ("#000000", "#ffffff")
#: the brightness above which a background takes black text, else white
_LIGHT_BACKGROUND = 0.5
#: the steps of the ticks, times a power of ten: each tick's text then has few digits
_TICK_STEPS = (1, 2, 5, 10)
#: the width of a range, over its largest end, up to which its values are equal but for the
#: rounding of the computation that gave them
_ROUNDING = 1e-12
#: the counts of bands that a scale takes: more look like a gradient
FEWEST_BANDS, MOST_BANDS = 2, 20
#: the bands from which a legend writes the value of every other edge only
_CROWDED_BANDS = 10
#: how far below a band's edge, in bands, a value still is on it: the rounding of its place
_ON_EDGE = 1e-9
#: a `SymlogSpacing`'s threshold when it has none, over the range's largest end
_SYMLOG_SHARE = 1e-3
#: the least room between two ticks of a logarithmic legend, over its bar's length
_TICK_ROOM = 0.15
#: the ticks under which a logarithmic legend takes more than the powers of ten
_FEW_TICKS = 3


def _to_colors(colors: Iterable[str]) -> tuple[str, ...]:
    return tuple(color.lower() for color in colors)


def _is_number(value: Any) -> bool:
    """Tell whether `value` takes a color: a real number or a `Decimal`, not a bool, not NaN."""
    if isinstance(value, bool) or not isinstance(value, (numbers.Real, decimal.Decimal)):
        return False
    return not math.isnan(value)


class ColorPalette(enum.Enum):
    """The usual colors of a `ColorScale`: ``ColorScale(ColorPalette.CIVIDIS.colors)``."""

    #: dark blue, green, yellow; also readable in grayscale and with color blindness
    VIRIDIS = enum.auto()
    #: dark blue, gray, yellow; the same to most people with color blindness
    CIVIDIS = enum.auto()
    #: black, purple, orange, pale yellow
    INFERNO = enum.auto()
    #: black to white, e.g. for a print
    GRAY = enum.auto()
    #: Turbo, a rainbow: dark blue, green, yellow, dark red
    TURBO = enum.auto()
    #: ParaView's "Cool to Warm": blue, gray at the middle, red
    COOL_TO_WARM = enum.auto()

    @property
    def colors(self) -> tuple[str, ...]:
        """Get its colors, evenly spaced, as #rrggbb, from the low values' to the high ones'."""
        if self is ColorPalette.VIRIDIS:
            return _VIRIDIS
        if self is ColorPalette.CIVIDIS:
            return _CIVIDIS
        if self is ColorPalette.INFERNO:
            return _INFERNO
        if self is ColorPalette.GRAY:
            return _GRAY
        if self is ColorPalette.TURBO:
            return _TURBO
        if self is ColorPalette.COOL_TO_WARM:
            return _COOL_TO_WARM
        assert_never(self)


@attrs.frozen
class LogSpacing:
    """Colors spaced by the logarithm of the values: 1, 10 and 100 are evenly spaced.

    For values over 0 that cover several powers of ten. A value of 0 or less has no logarithm:
    it takes the color of the scale's low, as any value below it.
    """


@attrs.frozen
class SymlogSpacing:
    """Colors spaced by the logarithm on both sides of 0, for values of both signs.

    A value `v` is at ``sign(v) * log10(1 + abs(v) / threshold)``: about even from
    ``-threshold`` to `threshold`, and logarithmic past them.
    """

    def _check_threshold(
        self, _attribute: attrs.Attribute[Any], threshold: Optional[float]
    ) -> None:
        if threshold is not None and not (math.isfinite(threshold) and threshold > 0):
            msg = f"Cannot space colors with the threshold {threshold}: give a number over 0."
            raise ValueError(msg)

    #: the size under which values are about evenly spaced; None: a thousandth of the range's
    #: largest end, without its sign
    threshold: Optional[float] = attrs.field(default=None, validator=_check_threshold)


@attrs.frozen
class ColorScale:
    """A scale of colors: the color of a value between `low` and `high`, e.g. a cell's.

    `colors` are the stops, evenly spaced from `low`'s color to `high`'s, as ``#rrggbb``;
    a value between two stops takes a color between theirs. A value below `low` takes
    `low`'s color, and a value above `high` takes `high`'s. None, NaN and text take none.

    Without `low` or `high`, the scale needs a range from elsewhere: a table gives it its
    column's, and `color` takes one. With `middle`, the first half of the stops
    covers `low` to `middle`, and the second half `middle` to `high`, e.g. a diverging
    scale's neutral color on zero.

    `spacing` places the values by their logarithm, for values that cover several powers of ten.
    `bands` shows as many plain colors in place of a gradient, each for an equal part of the
    scale. `is_inverted` gives the low values the last colors.

    `sequential`, `diverging` and `rainbow` build the usual scales. The colors are data: the same in
    every theme.
    """

    def _check_colors(self, _attribute: attrs.Attribute[Any], colors: tuple[str, ...]) -> None:
        if len(colors) < 2:  # noqa: PLR2004 (a color at each end)
            msg = f"Cannot build a ColorScale of {len(colors)} color: give 2 at least."
            raise ValueError(msg)
        for color in colors:
            if _COLOR.fullmatch(color) is None:
                msg = f"Cannot build a ColorScale with the color {color!r}: give it as #rrggbb."
                raise ValueError(msg)

    def _check_range(self, attribute: attrs.Attribute[Any], value: Optional[float]) -> None:
        if value is not None and not math.isfinite(value):
            msg = f"Cannot build a ColorScale with {attribute.name} {value}: give a finite one."
            raise ValueError(msg)

    def _check_bands(self, _attribute: attrs.Attribute[Any], bands: Optional[int]) -> None:
        if bands is not None and not FEWEST_BANDS <= bands <= MOST_BANDS:
            msg = (
                f"Cannot build a ColorScale of {bands} bands: give from {FEWEST_BANDS} to "
                f"{MOST_BANDS}."
            )
            raise ValueError(msg)

    #: the stops' colors, as #rrggbb, from `low`'s to `high`'s; `is_inverted` reverses them
    colors: tuple[str, ...] = attrs.field(converter=_to_colors, validator=_check_colors)
    #: the value of the first color; None: the lowest value colored
    low: Optional[float] = attrs.field(default=None, validator=_check_range)
    #: the value of the last color; None: the highest value colored
    high: Optional[float] = attrs.field(default=None, validator=_check_range)
    #: the value of the color halfway, e.g. 0; None: halfway between `low` and `high`
    middle: Optional[float] = attrs.field(default=None, validator=_check_range)
    #: how the values are spaced between `low` and `high`; None: evenly. A `LogSpacing` takes no
    #: `middle`, and only a `low` and a `high` over 0
    spacing: Union[LogSpacing, SymlogSpacing, None] = attrs.field(default=None, kw_only=True)
    #: how many plain colors the scale shows, from 2 to 20; None: a gradient
    bands: Optional[int] = attrs.field(default=None, validator=_check_bands, kw_only=True)
    #: whether the first color is the high values', and the last one the low values'
    is_inverted: bool = attrs.field(default=False, kw_only=True)

    def __attrs_post_init__(self) -> None:
        if self.low is not None and self.high is not None and self.low >= self.high:
            msg = f"Cannot build a ColorScale from {self.low} to {self.high}: low < high."
            raise ValueError(msg)
        if (
            self.middle is not None
            and self.low is not None
            and self.high is not None
            and not self.low <= self.middle <= self.high
        ):
            msg = (
                f"Cannot build a ColorScale with the middle {self.middle} outside "
                f"{self.low} to {self.high}."
            )
            raise ValueError(msg)
        if isinstance(self.spacing, LogSpacing):
            if self.middle is not None:
                msg = (
                    f"Cannot build a ColorScale with a LogSpacing and the middle {self.middle}: "
                    "give middle=None, or a SymlogSpacing."
                )
                raise ValueError(msg)
            for end in (self.low, self.high):
                if end is not None and end <= 0:
                    msg = f"Cannot build a ColorScale with a LogSpacing to {end}: only over 0."
                    raise ValueError(msg)

    @classmethod
    def sequential(
        cls,
        *,
        low: Optional[float] = None,
        high: Optional[float] = None,
        spacing: Union[LogSpacing, SymlogSpacing, None] = None,
        bands: Optional[int] = None,
        is_inverted: bool = False,
    ) -> ColorScale:
        """Build viridis: dark blue for low values, to yellow for high ones."""
        return cls(
            _VIRIDIS,
            low=low,
            high=high,
            spacing=spacing,
            bands=bands,
            is_inverted=is_inverted,
        )

    @classmethod
    def rainbow(
        cls,
        *,
        low: Optional[float] = None,
        high: Optional[float] = None,
        spacing: Union[LogSpacing, SymlogSpacing, None] = None,
        bands: Optional[int] = None,
        is_inverted: bool = False,
    ) -> ColorScale:
        """Build Turbo, a rainbow: blue for low values, through green and yellow, to red."""
        return cls(
            _TURBO,
            low=low,
            high=high,
            spacing=spacing,
            bands=bands,
            is_inverted=is_inverted,
        )

    @classmethod
    def diverging(  # noqa: PLR0913 (the options of the scale, each by its name)
        cls,
        *,
        middle: Optional[float] = 0.0,
        low: Optional[float] = None,
        high: Optional[float] = None,
        spacing: Union[LogSpacing, SymlogSpacing, None] = None,
        bands: Optional[int] = None,
        is_inverted: bool = False,
    ) -> ColorScale:
        """Build ParaView's "Cool to Warm": blue below `middle`, gray on it, red above it."""
        return cls(
            _COOL_TO_WARM,
            low=low,
            high=high,
            middle=middle,
            spacing=spacing,
            bands=bands,
            is_inverted=is_inverted,
        )

    def range(
        self, low: Optional[float] = None, high: Optional[float] = None
    ) -> tuple[float, float]:
        """Get the scale's `low` and `high`, each taken from the arguments when it has none.

        Values that differ by rounding only, a range of at most 1e-12 times its largest end,
        are equal: both ends are then one value, `middle` if it is as close. Integers are
        exact, and keep their range. Raise
        `ValueError` when neither gives an end, for a low above the high, or for a `LogSpacing`
        from a low of 0 or less (see `usable_low`).
        """
        low = low if self.low is None else self.low
        high = high if self.high is None else self.high
        if low is None or high is None:
            msg = "Cannot color a value without a range: give the ColorScale a low and a high."
            raise ValueError(msg)
        if low > high:
            msg = f"Cannot color a value from {low} to {high}: low <= high."
            raise ValueError(msg)
        if isinstance(self.spacing, LogSpacing) and low <= 0:
            msg = f"Cannot color a value by its logarithm from {low}: give a low over 0."
            raise ValueError(msg)
        return _distinct_ends(low, high, self.middle)

    def usable_low(self, low: Optional[float], values: Iterable[Any]) -> Optional[float]:
        """Get the low to color `values` from: `low`, or their lowest over 0 for a logarithm.

        A `LogSpacing` can't start from a `low` of 0 or less. `values` are numbers, with NaN or
        None for no value. None without a `low`, or without a value over 0.
        """
        if low is None or low > 0 or not isinstance(self.spacing, LogSpacing):
            return low
        array = _number_array(values)
        if array is None:
            # a float first, without `_is_number`: much faster on the many cells of a heatmap
            positives = (
                value
                for value in values
                if (type(value) is float or _is_number(value)) and value > 0
            )
            return min(positives, default=None)
        positive = array[array > 0]
        return float(positive.min()) if len(positive) > 0 else None

    def position(
        self, value: float, *, low: Optional[float] = None, high: Optional[float] = None
    ) -> float:
        """Get where `value` falls on the scale, from 0 (`low`) to 1 (`high`), clamped.

        `low` and `high` are the range of a scale without its own (see `range`). Values
        all equal (`low` == `high`) fall in the middle.
        """
        low, high = self.range(low, high)
        return self._position(value, low, high)

    def _position(self, value: float, low: float, high: float) -> float:
        """Get where `value` falls in a range that `range` gave."""
        if self.spacing is None:
            return _position(value, low, high, self.middle)
        # in the range first: a logarithm takes no value of 0 or less
        value = min(max(value, low), high)
        spaced = [
            None if number is None else _spaced(self.spacing, number, low, high)
            for number in (value, low, high, self.middle)
        ]
        return _position(*cast("tuple[float, float, float, Optional[float]]", spaced))

    def color(
        self, value: Any, *, low: Optional[float] = None, high: Optional[float] = None
    ) -> Optional[str]:
        """Get the color of `value`, as #rrggbb; None for None, NaN or text.

        `low` and `high` are the range of a scale without its own (see `range`).
        """
        if not _is_number(value):
            return None
        return self._color_at(self.position(float(value), low=low, high=high))

    def colors_of(
        self, values: Iterable[Any], *, low: Optional[float] = None, high: Optional[float] = None
    ) -> list[Optional[str]]:
        """Get the color of each value, as `color` does: with NumPy for an array of numbers."""
        low, high = self.range(low, high)
        array = _number_array(values)
        if array is None:
            return [self.color(value, low=low, high=high) for value in values]
        return _array_colors(
            self._shown_colors(), self._array_positions(array, low, high), self.bands
        )

    def positions_of(
        self, values: NDArray[Any], *, low: Optional[float] = None, high: Optional[float] = None
    ) -> NDArray[Any]:
        """Get where each number of a NumPy array falls, as `position` does; NaN stays NaN.

        A backend maps these positions through `table`, e.g. a mesh's field. It needs NumPy.
        """
        import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)

        low, high = self.range(low, high)
        return self._array_positions(np.asarray(values, dtype=float), low, high)

    def _array_positions(self, values: NDArray[Any], low: float, high: float) -> NDArray[Any]:
        """Get the positions of an array of numbers as `_position` does, value by value."""
        import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)

        middle = self.middle
        if self.spacing is not None:
            values = _spaced_array(self.spacing, np.clip(values, low, high), low, high)
            middle = None if middle is None else _spaced(self.spacing, middle, low, high)
            low, high = (_spaced(self.spacing, end, low, high) for end in (low, high))
        positions: NDArray[Any] = _array_positions(values, low, high, middle)
        return positions

    def table(self, count: int) -> list[str]:
        """Get `count` colors evenly spaced from the first to the last, e.g. for a lookup table."""
        if count < 2:  # noqa: PLR2004 (a color at each end)
            msg = f"Cannot make a table of {count} color: ask for 2 at least."
            raise ValueError(msg)
        return [self._color_at(index / (count - 1)) for index in range(count)]

    def stops(self) -> list[tuple[float, str]]:
        """Get the places from 0 to 1 and the colors of the gradient that draws the scale.

        Two stops at one place make a sharp edge, between two `bands`.
        """
        colors = self._shown_colors()
        if self.bands is None:
            return [(index / (len(colors) - 1), color) for index, color in enumerate(colors)]
        return [
            (edge / self.bands, color)
            for band, color in enumerate(self.table(self.bands))
            for edge in (band, band + 1)
        ]

    def _shown_colors(self) -> tuple[str, ...]:
        """Get the stops' colors from the low values' to the high values'."""
        return self.colors[::-1] if self.is_inverted else self.colors

    def _color_at(self, position: float) -> str:
        """Get the color at a place of the scale, from 0 to 1: its band's, with `bands`."""
        if self.bands is not None:
            position = _band(position, self.bands) / (self.bands - 1)
        return _color(self._shown_colors(), position)

    def legend_ticks(self, low: float, high: float) -> list[float]:
        """Get the values that a legend of a range writes, from `low` to `high` (see `range`).

        Round values, as `ticks` gives, the powers of ten for a logarithm, or the edges of the
        `bands`: every other one from 11 bands, and always the last.
        """
        low, high = self.range(low, high)
        if low == high:
            return [low]
        if self.bands is not None:
            step = 1 if self.bands <= _CROWDED_BANDS else 2
            edges = [low]
            for number in range(step, self.bands - step + 1, step):
                edge = self._value_at(number / self.bands, low, high)
                # with a `middle` at an end of the range or past it, some bands hold no value:
                # their edges are at this end
                if not _is_rounding(edges[-1], edge) and not _is_rounding(edge, high):
                    edges.append(edge)
            return [*edges, high]
        if self.spacing is None:
            return self.ticks(low, high)
        return self._spaced_ticks(self.spacing, low, high)

    def _spaced_ticks(
        self, spacing: Union[LogSpacing, SymlogSpacing], low: float, high: float
    ) -> list[float]:
        """Get the round values that have room under a logarithmic bar, in order."""
        ticks: list[float] = []
        places: list[float] = []

        def add(values: Iterable[float]) -> None:
            for value in values:
                if low <= value <= high:
                    place = self._position(value, low, high)
                    if all(abs(place - other) >= _TICK_ROOM for other in places):
                        ticks.append(value)
                        places.append(place)

        powers = _powers_of_ten(spacing, low, high)
        add([0.0])  # the center of a symlog, before what would take its room
        for factor in (1, 5, 2):
            if factor == 1 or len(ticks) < _FEW_TICKS:
                add(sign * power * factor for power in powers for sign in (1, -1))
        if len(ticks) < _FEW_TICKS:  # less than a power of ten
            add(self.ticks(low, high))
        return sorted(ticks)

    def _value_at(self, position: float, low: float, high: float) -> float:
        """Get the value at a place of a range, from 0 to 1: what `position` places there."""
        start, stop, share = low, high, position
        if self.middle is not None:
            half = 0.5
            start, stop = (low, self.middle) if position <= half else (self.middle, high)
            share = position * 2 if position <= half else position * 2 - 1
        if self.spacing is None:
            value = start * (1 - share) + stop * share
            return min(max(value, low), high)  # past an end: the `middle` is
        first, last = (_spaced(self.spacing, end, low, high) for end in (start, stop))
        value = _unspaced(self.spacing, first * (1 - share) + last * share, low, high)
        return min(max(value, low), high)

    @staticmethod
    def ticks(low: float, high: float, count: int = 5) -> list[float]:
        """Get about `count` round values from `low` to `high`, e.g. for a legend's ticks.

        They are a step apart, a step of 1, 2 or 5 times a power of ten.
        """
        if not (math.isfinite(low) and math.isfinite(high)) or low > high:
            msg = f"Cannot place ticks from {low} to {high}."
            raise ValueError(msg)
        if low == high:
            return [low]
        # halves: the width of finite ends can be past the largest float
        rough = (high / 2 - low / 2) / max(count, 1) * 2
        if rough == 0:  # ends a few subnormals apart
            return [low, high]
        power = 10.0 ** math.floor(math.log10(rough))

        def span(step: float) -> tuple[int, int]:
            return math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9)

        # the step giving the count closest to `count`, the larger one between two as close
        step = min(
            (step * power for step in reversed(_TICK_STEPS)),
            key=lambda step: abs(span(step)[1] - span(step)[0] + 1 - count),
        )
        digits = max(0, -math.floor(math.log10(step)))
        first, last = span(step)
        return [round(index * step, digits) + 0.0 for index in range(first, last + 1)]


def text_color(background: str) -> str:
    """Get the color of a text on `background` (#rrggbb): black or white, which reads on it."""
    red, green, blue = (int(background[i : i + 2], 16) / 255 for i in (1, 3, 5))
    brightness = 0.299 * red + 0.587 * green + 0.114 * blue
    return "#000000" if brightness > _LIGHT_BACKGROUND else "#ffffff"


def _distinct_ends(low: float, high: float, middle: Optional[float]) -> tuple[float, float]:
    """Get the ends of a range, or one value twice for ends that differ by rounding only."""
    if not _is_rounding(low, high):
        return low, high
    if isinstance(low, int) and isinstance(high, int):
        return low, high  # exact, e.g. identifiers or times in nanoseconds
    value = low / 2 + high / 2 if low != high else low
    # of the value, not of the ends: the range of this range is then the same
    if middle is not None and _is_rounding(min(value, middle), max(value, middle)):
        return middle, middle
    return value, value


def _is_rounding(low: float, high: float) -> bool:
    return high - low <= _ROUNDING * max(abs(low), abs(high))


def _threshold(spacing: SymlogSpacing, low: float, high: float) -> float:
    """Get the threshold of `spacing` in a range: its own, or a share of the largest end."""
    if spacing.threshold is not None:
        return spacing.threshold
    return max(max(abs(low), abs(high)) * _SYMLOG_SHARE, sys.float_info.min)


def _spaced(
    spacing: Union[LogSpacing, SymlogSpacing], value: float, low: float, high: float
) -> float:
    """Get `value`, from `low` to `high`, as `spacing` spaces it: evenly, once it is there."""
    if isinstance(spacing, LogSpacing):
        return math.log10(value)
    if isinstance(spacing, SymlogSpacing):
        # a tiny threshold under a large value is past the largest float
        ratio = min(abs(value) / _threshold(spacing, low, high), sys.float_info.max)
        return math.copysign(math.log1p(ratio) / math.log(10), value)
    assert_never(spacing)


def _spaced_array(
    spacing: Union[LogSpacing, SymlogSpacing], values: Any, low: float, high: float
) -> Any:
    """Get an array of values as `_spaced` does, value by value; NaN stays NaN."""
    import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)

    if isinstance(spacing, LogSpacing):
        return np.log10(values)
    if isinstance(spacing, SymlogSpacing):
        with np.errstate(over="ignore"):
            ratios = np.abs(values) / _threshold(spacing, low, high)
        ratios = np.minimum(ratios, sys.float_info.max)
        return np.copysign(np.log1p(ratios) / math.log(10), values)
    assert_never(spacing)


def _unspaced(
    spacing: Union[LogSpacing, SymlogSpacing], spaced: float, low: float, high: float
) -> float:
    """Get the value that `_spaced` puts at `spaced`, kept from `low` to `high`."""
    if isinstance(spacing, LogSpacing):
        value: float = 10.0**spaced
    elif isinstance(spacing, SymlogSpacing):
        size = math.expm1(abs(spaced) * math.log(10)) * _threshold(spacing, low, high)
        value = math.copysign(size, spaced)
    else:
        assert_never(spacing)
    return min(max(value, low), high)


def _powers_of_ten(
    spacing: Union[LogSpacing, SymlogSpacing], low: float, high: float
) -> list[float]:
    """Get the powers of ten that a range covers, the largest first, without a sign.

    From the threshold of a `SymlogSpacing`: under it, the values are about even.
    """
    smallest = _threshold(spacing, low, high) if isinstance(spacing, SymlogSpacing) else low
    first = math.floor(math.log10(smallest))
    last = math.floor(math.log10(max(abs(low), abs(high))))
    return [float(f"1e{exponent}") for exponent in range(last, first - 1, -1)]


def _band(position: float, bands: int) -> int:
    """Get the band of a place from 0 to 1: the one above for an edge, but at the end."""
    return min(int(position * bands + _ON_EDGE), bands - 1)


def _position(value: float, low: float, high: float, middle: Optional[float]) -> float:
    """Get where `value` falls from `low` (0) to `high` (1), `middle` at 0.5 when given.

    A value past an end is taken at that end. The differences are of halves: the width of
    finite ends can be past the largest float.
    """
    value = min(max(value, low), high)
    if middle is None:
        return 0.5 if high <= low else (value / 2 - low / 2) / (high / 2 - low / 2)
    if value < middle:  # so low < middle
        return 0.5 * (value / 2 - low / 2) / (middle / 2 - low / 2)
    if value > middle:  # so middle < high
        return 0.5 + 0.5 * (value / 2 - middle / 2) / (high / 2 - middle / 2)
    return 0.5


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _color(colors: Sequence[str], position: float) -> str:
    """Get the color at `position`, from 0 to 1, between the two stops around it."""
    scaled = position * (len(colors) - 1)
    index = min(int(scaled), len(colors) - 2)
    fraction = scaled - index
    start, stop = _rgb(colors[index]), _rgb(colors[index + 1])
    red, green, blue = (round(a + (b - a) * fraction) for a, b in zip(start, stop))
    return f"#{red:02x}{green:02x}{blue:02x}"


def _number_array(values: Iterable[Any]) -> Any:
    """Get `values` as a NumPy array of numbers, or None: not an array of numbers, no NumPy."""
    try:
        import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)
    except ImportError:  # pragma: no cover (NumPy is in every test environment)
        return None
    if not isinstance(values, np.ndarray) or values.dtype.kind not in "iuf":
        return None
    return values.astype(float)


def _array_positions(values: Any, low: float, high: float, middle: Optional[float]) -> Any:
    """Get the positions of an array of numbers as `_position` does, value by value."""
    import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)

    values = np.clip(values, low, high)
    # NumPy computes each branch for every value: the errors are in the branches not taken
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        if middle is None:
            positions = (
                np.full(values.shape, 0.5)
                if high <= low
                else (values / 2 - low / 2) / (high / 2 - low / 2)
            )
        else:
            below = 0.5 * (values / 2 - low / 2) / (middle / 2 - low / 2)
            above = 0.5 + 0.5 * (values / 2 - middle / 2) / (high / 2 - middle / 2)
            positions = np.where(values < middle, below, np.where(values > middle, above, 0.5))
    # NaN stays NaN, also where the branch taken gives a number
    return np.where(np.isnan(values), np.nan, positions)


def _array_colors(
    colors: Sequence[str], positions: Any, bands: Optional[int]
) -> list[Optional[str]]:
    """Get the colors at an array of positions as `ColorScale.color` does, value by value."""
    import numpy as np  # noqa: PLC0415 (optional: the scale needs no NumPy)

    if bands is not None:
        # NaN stays NaN
        positions = np.minimum(np.floor(positions * bands + _ON_EDGE), bands - 1) / (bands - 1)
    scaled = positions * (len(colors) - 1)
    index = np.minimum(np.floor(np.nan_to_num(scaled)).astype(int), len(colors) - 2)
    fraction = scaled - index
    stops = np.array([_rgb(color) for color in colors], dtype=float)
    start, stop = stops[index], stops[index + 1]
    rgb = np.rint(start + (stop - start) * fraction[..., None])
    is_number = ~np.isnan(positions)
    # each color as one integer: writing it takes much less time than writing its three parts
    packed = np.where(is_number[..., None], rgb, 0).astype(np.int64) @ np.array([0x10000, 0x100, 1])
    return [
        f"#{color:06x}" if keep else None
        for color, keep in zip(packed.tolist(), is_number.tolist())
    ]
