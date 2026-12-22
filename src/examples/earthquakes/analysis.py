"""Study the magnitudes of an earthquake catalogue, with the functions of a notebook.

Each function takes a dataframe and parameters, and returns a number, a fit, a dataframe, or a
Matplotlib figure. None of them knows of an app: ``analysis_app.py`` imports them as they are.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import polars as pl
from matplotlib.figure import Figure

STEP = 0.1  # between two magnitudes: most of the catalogue has one decimal
LOWEST, HIGHEST = 2.5, 7.0  # the magnitudes of completeness to try


class Fit(NamedTuple):
    """The Gutenberg-Richter law, log10(N) = a - b M, of `events` earthquakes."""

    completeness: float
    a: float
    b: float
    error: float  # of b
    events: int


def prepare(catalogue: pl.DataFrame) -> pl.DataFrame:
    """Keep the earthquakes: their magnitude in steps of 0.1, their year and their region."""
    # "10 km S of Ridgecrest, CA": the region follows the last comma
    region = pl.col("Place").str.split(", ").list.last()
    magnitude = pl.col("Magnitude").round(1)
    is_kept = (pl.col("Event type") == "earthquake") & (magnitude >= LOWEST)
    return catalogue.filter(is_kept).select(
        magnitude,
        pl.col("Time (UTC)").dt.year().alias("Year"),
        region.replace({"CA": "California", "MX": "Mexico"}).alias("Region"),
    )


def count_magnitudes(earthquakes: pl.DataFrame) -> pl.DataFrame:
    """Count the earthquakes of each magnitude, and those of this magnitude or more."""
    counts = earthquakes.group_by("Magnitude").agg(Events=pl.len().cast(pl.Int64))
    return counts.sort("Magnitude").with_columns(Total=pl.col("Events").cum_sum(reverse=True))


def estimate_completeness(counts: pl.DataFrame) -> float:
    """Get the most frequent magnitude, plus 0.2 (Woessner and Wiemer, 2005)."""
    most_frequent: float = counts.sort("Events", "Magnitude")["Magnitude"][-1]
    return round(min(max(most_frequent + 0.2, LOWEST), HIGHEST), 1)


def fit_law(earthquakes: pl.DataFrame, completeness: float) -> Fit:
    """Estimate b by maximum likelihood, for magnitudes in steps (Tinti and Mulargia, 1987).

    Its error is that of Shi and Bolt (1982).
    """
    magnitudes = earthquakes["Magnitude"].to_numpy()
    magnitudes = magnitudes[magnitudes > completeness - STEP / 2]
    events = len(magnitudes)
    if events == 0 or magnitudes.min() == magnitudes.max():  # no spread: no slope
        return Fit(completeness, math.nan, math.nan, math.nan, events)
    b = math.log10(1 + STEP / (magnitudes.mean() - completeness)) / STEP
    error = math.log(10) * b**2 * magnitudes.std(ddof=1) / math.sqrt(events)
    return Fit(completeness, math.log10(events) + b * completeness, b, error, events)


def draw_law(counts: pl.DataFrame, fit: Fit) -> Figure:
    """Draw the count of earthquakes by magnitude, and the law fitted to it."""
    figure = Figure(figsize=(8, 4), layout="constrained")
    axes = figure.add_subplot(xlabel="Magnitude", ylabel="Earthquakes", yscale="log")
    axes.plot(counts["Magnitude"], counts["Total"], "o", label="This magnitude or more")
    axes.plot(counts["Magnitude"], counts["Events"], "^", label="This magnitude")
    ends = [fit.completeness, counts["Magnitude"][-1]]
    axes.plot(ends, [10 ** (fit.a - fit.b * end) for end in ends], label=f"b = {fit.b:.2f}")
    axes.axvline(fit.completeness, color="gray", linestyle="--")
    axes.legend()
    return figure


def draw_stability(earthquakes: pl.DataFrame, fit: Fit) -> Figure:
    """Draw b by magnitude of completeness: the right one is where b stops growing."""
    tries = range(round(LOWEST / STEP), round(HIGHEST / STEP) + 1)
    tried, _, b, error, _ = zip(*(fit_law(earthquakes, number * STEP) for number in tries))
    figure = Figure(figsize=(8, 3), layout="constrained")
    axes = figure.add_subplot(xlabel="Magnitude of completeness", ylabel="b", ylim=(0, 2))
    axes.errorbar(tried, b, error, fmt=".-")
    axes.axvline(fit.completeness, color="gray", linestyle="--")
    return figure
