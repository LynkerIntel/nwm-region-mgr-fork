"""Spatial distances between divides must be right wherever the divides are."""

import logging
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point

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
