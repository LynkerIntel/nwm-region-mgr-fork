"""Donors at the same distance must be ordered by a fixed rule.

Spatial distances are whole kilometers, so this is common. A sort that is not stable may order equal
distances differently with another version of numpy or on another processor.
"""

import numpy as np
import pandas as pd
import pytest

from nwm_region_mgr.parreg.manual_pairings import ManualPairer
from nwm_region_mgr.parreg.utils_algo import assign_donors

DONORS = [f"cat-{i}" for i in range(100, 160)]


def pair(donors, km, attr=None):
    """Pair one receiver, given the distances of its donors in the order of `donors`."""
    return assign_donors(
        "main",
        donors,
        ["rec"],
        {"max_spa_dist": 1500, "n_donor_max": 3},
        None if attr is None else pd.Series(attr, index=donors),
        pd.DataFrame([km], index=["rec"], columns=donors),
        pd.DataFrame({"div_id": ["rec", *donors], "snowy": False}),
    ).iloc[0]


@pytest.mark.unit
@pytest.mark.parametrize("with_attributes", [False, True])
@pytest.mark.parametrize("seed", range(3))
def test_lowest_id_first(seed, with_attributes):
    """Neither the sort nor the order of the donors decides."""
    donors = np.random.default_rng(seed).permutation(DONORS).tolist()
    km = [40 if d in DONORS[7:] else 90 for d in donors]
    attr = (
        [0.2 if d in DONORS[7:] else 0.6 for d in donors] if with_attributes else None
    )

    result = pair(donors, km, attr)

    assert result["donors"] == ",".join(DONORS[7:10])
    assert result["donor"] == DONORS[7]


@pytest.mark.unit
def test_most_similar_first():
    """The attribute distance goes before the ID, and each donor keeps its own distances."""
    result = pair(["a", "b", "c", "d"], [40, 40, 10, 40], [0.3, 0.1, 0.2, 0.9])

    assert result["donors"] == "c,b,a"
    assert result["distSpatials"] == "10,40,40"
    assert result["distAttrs"] == "0.2,0.1,0.3"


@pytest.mark.unit
def test_manual_pairs(monkeypatch):
    """Of several manual donors at the same distance, the one with the lowest ID is kept."""
    monkeypatch.setattr(ManualPairer, "divide_col", "div_id")
    pairs = pd.DataFrame(
        {"div_id": "rec", "donor": ["far", *DONORS[::-1]], "distSpatial": 40}
    )
    pairs.loc[0, "distSpatial"] = 90

    result = ManualPairer(None)._remove_duplicate_receivers(pairs)

    assert result["donor"].tolist() == [DONORS[0]]
