"""The formulations shared by the gages of a spatial unit must be the same in every run."""

import pandas as pd
import pytest

from nwm_region_mgr.formreg.select_formulation import (
    _get_gages_with_shared_formulations,
)


def scores(formulations_by_gage):
    """One row per gage and formulation, as in the table of summary scores."""
    return pd.DataFrame(
        [(g, f) for g, forms in formulations_by_gage.items() for f in forms],
        columns=["gage_id", "formulation"],
    )


@pytest.mark.unit
@pytest.mark.parametrize("prefix", ["noah", "cfes", "sac", "topmodel"])
def test_first_of_equally_large_sets_is_chosen(prefix):
    """Eight formulations have two gages each, so each of them could be chosen."""
    df = scores(
        {f"G{i}{side}": [f"{prefix}{i}"] for i in range(8) for side in "ab"}
    ).iloc[::-1]

    assert _get_gages_with_shared_formulations(df, min_gages=2) == (
        True,
        ["G0a", "G0b"],
        [f"{prefix}0"],
    )


@pytest.mark.unit
def test_larger_set_goes_first():
    """Alphabetical order only decides between sets of the same size."""
    df = scores({"G1": ["a"], "G2": ["a"], "G3": ["b", "c"], "G4": ["c", "b"]})

    assert _get_gages_with_shared_formulations(df, min_gages=2) == (
        True,
        ["G3", "G4"],
        ["b", "c"],
    )
