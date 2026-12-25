"""The runs, packed for the browser, which filters, sorts and draws them."""

from __future__ import annotations

import gzip
import hashlib
from dataclasses import dataclass

import numpy as np

from campaign import INPUTS, RESULTS, SIZES, Campaign, load

#: the decimals of each column, in the order of the table
DECIMALS = {**{name: decimals for name, (_, _, decimals) in INPUTS.items()}, **RESULTS}
#: what stands for the missing result of a failed run
MISSING = 65_535


@dataclass(frozen=True)
class Runs:
    """A size of campaign, with its columns as the browser gets them."""

    campaign: Campaign
    #: the columns one after the other, compressed: see `_pack`
    packed: bytes
    #: changes with the numbers, so that a browser can keep them for good
    digest: str


def _pack(campaign: Campaign) -> bytes:
    """Write each number without its decimal point in 16 bits: 12.34 is 1234. It loses nothing."""
    whole = [
        np.nan_to_num(np.round(campaign.columns[name] * 10**decimals), nan=MISSING)
        for name, decimals in DECIMALS.items()
    ]
    return np.concatenate(whole).astype("<u2").tobytes()


def _load(size: str) -> Runs:
    campaign = load(size)
    packed = _pack(campaign)
    return Runs(campaign, gzip.compress(packed, 6), hashlib.sha256(packed).hexdigest()[:12])


#: both sizes, shared by all the pages
CAMPAIGNS = {size: _load(size) for size in SIZES}
