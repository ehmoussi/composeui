"""Write the earthquakes of magnitude 2.5 or more of the earthquakes examples.

``uv run python scripts/earthquakes_sample.py`` asks the USGS catalogue
(https://earthquake.usgs.gov/fdsnws/event/1/) for each month of 2025 and writes the sample,
``src/examples/earthquakes/earthquakes-sample.parquet``. With ``--full``, it asks for each month
from 1970 to the end of the previous month and writes the catalogue,
``earthquakes-catalogue.parquet`` in the current folder, which a release of the repository
publishes. The API gives at most 20,000 events per request, hence one request per month. The
USGS revises its catalogue: a later run can give a few events more or less. The sample of the
repository was written on 19 December 2026. USGS data is in the public domain.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import polars as pl

SAMPLE_YEAR = 2025
FIRST_YEAR = 1970
QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query?"
MOST_EVENTS = 20_000  # per request
SAMPLE = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "examples"
    / "earthquakes"
    / "earthquakes-sample.parquet"
)
CATALOGUE = Path("earthquakes-catalogue.parquet")
# the same types each month, whatever a month's values look like
SCHEMA = {
    "time": pl.String,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
    "depth": pl.Float64,
    "mag": pl.Float64,
    "magType": pl.String,
    "type": pl.String,
    "place": pl.String,
}
COLUMNS = {
    "time": "Time (UTC)",
    "latitude": "Latitude",
    "longitude": "Longitude",
    "depth": "Depth (km)",
    "mag": "Magnitude",
    "magType": "Magnitude type",
    "type": "Event type",
    "place": "Place",
}


def read_month(start: date) -> pl.DataFrame:
    end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    query = urlencode(
        {
            "format": "csv",
            "starttime": start.isoformat(),
            "endtime": end.isoformat(),
            "minmagnitude": 2.5,
            "orderby": "time-asc",
        }
    )
    # The URL is the fixed HTTPS address of the catalogue with the query above.
    with urlopen(QUERY_URL + query, timeout=300) as response:  # noqa: S310 (fixed HTTPS URL)
        frame = pl.read_csv(response.read(), columns=list(COLUMNS), schema_overrides=SCHEMA)
    if frame.height >= MOST_EVENTS:
        msg = f"{start:%Y-%m} has {MOST_EVENTS:,} events or more: some are missing"
        raise ValueError(msg)
    return frame.rename(COLUMNS).with_columns(
        pl.col("Time (UTC)").str.to_datetime("%Y-%m-%dT%H:%M:%S%.fZ", time_zone="UTC")
    )


def months(first: date, end: date) -> list[date]:
    return [
        date(year, month, 1)
        for year in range(first.year, end.year + 1)
        for month in range(1, 13)
        if first <= date(year, month, 1) < end
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--full", action="store_true", help="write the catalogue since 1970")
    args = parser.parse_args()
    if args.full:
        path, first, end = (
            CATALOGUE,
            date(FIRST_YEAR, 1, 1),
            datetime.now(timezone.utc).date().replace(day=1),
        )
    else:
        path, first, end = SAMPLE, date(SAMPLE_YEAR, 1, 1), date(SAMPLE_YEAR + 1, 1, 1)
    frames = []
    for month in months(first, end):
        frames.append(read_month(month))
        print(f"{month:%Y-%m}: {frames[-1].height:,} events", flush=True)  # noqa: T201 (progress)
    frame = pl.concat(frames).sort("Time (UTC)")
    frame.select(COLUMNS.values()).write_parquet(path, compression="zstd", compression_level=19)
    print(f"{frame.height:,} events in {path}")  # noqa: T201 (the script's report)


if __name__ == "__main__":
    main()
