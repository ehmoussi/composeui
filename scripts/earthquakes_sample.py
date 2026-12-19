"""Write the sample of the earthquakes example: one year of earthquakes of magnitude 2.5 or more.

``uv run python scripts/earthquakes_sample.py`` asks the USGS catalogue
(https://earthquake.usgs.gov/fdsnws/event/1/) for each month of 2025 and writes
``src/examples/earthquakes/earthquakes-sample.parquet``. The API gives at most 20,000 events per
request, hence one request per month. The USGS revises its catalogue: a later run can give a
few events more or less. The sample of the repository was written on 19 December 2026.
USGS data is in the public domain.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import polars as pl

YEAR = 2025
QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query?"
SAMPLE = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "examples"
    / "earthquakes"
    / "earthquakes-sample.parquet"
)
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


def read_month(month: int) -> pl.DataFrame:
    end = date(YEAR + 1, 1, 1) if month == 12 else date(YEAR, month + 1, 1)  # noqa: PLR2004 (December)
    query = urlencode(
        {
            "format": "csv",
            "starttime": date(YEAR, month, 1).isoformat(),
            "endtime": end.isoformat(),
            "minmagnitude": 2.5,
            "orderby": "time-asc",
        }
    )
    # The URL is the fixed HTTPS address of the catalogue with the query above.
    with urlopen(QUERY_URL + query, timeout=120) as response:  # noqa: S310 (fixed HTTPS URL)
        frame = pl.read_csv(response.read(), columns=list(COLUMNS))
    return frame.rename(COLUMNS).with_columns(
        pl.col("Time (UTC)").str.to_datetime("%Y-%m-%dT%H:%M:%S%.fZ", time_zone="UTC")
    )


def main() -> None:
    frame = pl.concat(read_month(month) for month in range(1, 13)).sort("Time (UTC)")
    frame.select(COLUMNS.values()).write_parquet(SAMPLE, compression="zstd", compression_level=19)
    print(f"{frame.height:,} events in {SAMPLE}")  # noqa: T201 (the script's report)


if __name__ == "__main__":
    main()
