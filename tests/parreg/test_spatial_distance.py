"""Spatial distances between divides must be right wherever the divides are."""

import logging
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point

from nwm_region_mgr.parreg.manual_pairings import ManualPairer
from nwm_region_mgr.parreg.process_config import (
    ParameterRegionalizationProcessor as PRP,
)
from nwm_region_mgr.parreg.utils_algo import compute_pairwise_centroid_distances

# Easting in km in EPSG:5070, which is negative west of 96 degrees W.
RECEIVERS = {"r_east": 10, "r_west": -10}


def divides(eastings):
    """Small round divides at the given eastings, all at the same northing."""
    shapes = [Point(x * 1000, 2_000_000).buffer(100) for x in eastings.values()]
    return gpd.GeoDataFrame({"div_id": list(eastings)}, geometry=shapes, crs=5070)


@pytest.mark.unit
@pytest.mark.parametrize(
    "donors",
    [
        {"d1": 50, "d2": 300},  # all east of 96 W
        {"d1": -30, "d2": -300},  # all west
        {"d1": 50, "d2": -30, "d3": -2300, "d4": 2250},  # both, coast to coast
    ],
)
def test_distances_are_right_on_both_sides_of_96_west(donors):
    """The distance does not depend on which side of the projection's origin a divide is."""
    out = compute_pairwise_centroid_distances(divides(donors), divides(RECEIVERS))

    for receiver, x_receiver in RECEIVERS.items():
        for donor, x_donor in donors.items():
            expected = abs(x_receiver - x_donor)
            assert np.isclose(out.loc[receiver, donor], expected, atol=1)


@pytest.mark.unit
def test_distances_are_right_across_puerto_rico():
    """There the northing changes sign: it is positive in San Juan and negative in Ponce."""
    cities = gpd.GeoDataFrame(
        {"div_id": ["san_juan", "ponce"]},
        geometry=gpd.points_from_xy([-66.10, -66.61], [18.46, 18.01], crs=4326),
    ).to_crs(5070)
    out = compute_pairwise_centroid_distances(cities[:1], cities[1:])
    assert np.isclose(out.loc["ponce", "san_juan"], 73, atol=2)


@pytest.fixture
def processor(tmp_path, monkeypatch):
    """A processor with two donors and two receivers around 96 degrees W."""
    proc = PRP.__new__(PRP)
    proc.config = SimpleNamespace(
        general=SimpleNamespace(id_col=SimpleNamespace(divide="div_id"))
    )
    monkeypatch.setattr(PRP, "dist_file", tmp_path / "distances.parquet")
    monkeypatch.setattr(PRP, "gdf_donors", divides({"d1": 50, "d2": -30}))
    monkeypatch.setattr(PRP, "gdf_receivers", divides(RECEIVERS))
    return proc


@pytest.mark.integration
def test_old_file_with_impossible_distances_is_not_reused(processor, caplog):
    """The wrong distances of an older version must not stay, nor mix with right ones."""
    right, _ = processor.compute_donor_receiver_spatial_distance()
    old = right.astype("uint16")
    old.loc["r_west", "d1"] = 65476
    old.drop(columns="d2").to_parquet(processor.dist_file)

    with caplog.at_level(logging.WARNING):
        out, changed = processor.compute_donor_receiver_spatial_distance()

    assert changed
    assert (out == right).all(axis=None)
    assert "impossible distances" in caplog.text


@pytest.mark.integration
def test_good_file_is_reused(processor, caplog):
    """A file without such distances is kept as it is."""
    right, _ = processor.compute_donor_receiver_spatial_distance()
    kept = right + 1  # so that it differs from what would be computed
    kept.to_parquet(processor.dist_file)

    with caplog.at_level(logging.WARNING):
        out, changed = processor.compute_donor_receiver_spatial_distance()

    assert not changed
    assert (out == kept).all(axis=None)
    assert not caplog.records


@pytest.mark.integration
@pytest.mark.parametrize("distance, warnings", [(65476, 1), (60, 0)])
def test_finished_run_with_impossible_distances(
    processor, caplog, monkeypatch, distance, warnings
):
    """A run whose pairs exist is skipped, but says so if they may be wrong."""
    pd.DataFrame({"d1": [distance]}, index=["r_west"]).to_parquet(processor.dist_file)
    monkeypatch.setattr(PRP, "set_vpu", lambda self, vpu: setattr(self, "vpu", vpu))
    monkeypatch.setattr(PRP, "pairer_names", ["gower"])
    processor.config.output = SimpleNamespace(
        pairs=SimpleNamespace(get_file_path=lambda algorithm: processor.dist_file)
    )

    with caplog.at_level(logging.WARNING):
        processor.run_parreg_for_vpu("11", None)

    assert len(caplog.records) == warnings
    assert caplog.text.count("impossible distances") == warnings


@pytest.fixture
def manual_pairer(tmp_path):
    """Manual pairs that name a donor gage with two divides."""
    pairs, crosswalk = tmp_path / "pairs.csv", tmp_path / "crosswalk.csv"
    pd.DataFrame({"receiver_div_id": ["r"], "donor_gage_id": ["G"]}).to_csv(pairs)
    pd.DataFrame({"gage_id": ["G", "G"], "div_id": ["cat-9", "cat-2"]}).to_csv(
        crosswalk
    )
    return ManualPairer(
        SimpleNamespace(
            general=SimpleNamespace(
                id_col=SimpleNamespace(divide="div_id", gage="gage_id"),
                manual_pairings_file=pairs,
                gage_divide_cwt_file=crosswalk,
            )
        )
    )


@pytest.mark.integration
def test_manual_pairs_do_not_use_impossible_distances(manual_pairer, tmp_path):
    """The nearest divide of the donor gage cannot be found with them."""
    file = tmp_path / "distances.parquet"
    pd.DataFrame({"cat-9": [65476], "cat-2": [40]}, index=["r"]).to_parquet(file)

    with pytest.raises(ValueError, match="impossible distances"):
        manual_pairer.get_manual_pairs_for_divide(file)


@pytest.mark.integration
def test_manual_pairs_with_equal_distances(manual_pairer, tmp_path):
    """The divide with the lowest ID is used, not the first one in the crosswalk."""
    file = tmp_path / "distances.parquet"
    pd.DataFrame({"cat-9": [40], "cat-2": [40]}, index=["r"]).to_parquet(file)

    pairs = manual_pairer.get_manual_pairs_for_divide(file)
    assert pairs["donor"].tolist() == ["cat-2"]
