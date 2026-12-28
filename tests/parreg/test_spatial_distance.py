"""Spatial distances between divides must be right wherever the divides are."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point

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
