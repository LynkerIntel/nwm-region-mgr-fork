"""Regionalization must use the configured gage column, whatever its name."""

from types import SimpleNamespace

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from nwm_region_mgr.formreg.select_formulation import _find_calibration_gages
from nwm_region_mgr.parreg.plot_outputs import plot_donor_spatial_map
from nwm_region_mgr.parreg.process_config import (
    ParameterRegionalizationProcessor as PRP,
)

GAGE_COLUMNS = ["gage_id", "site_no"]


@pytest.fixture(params=GAGE_COLUMNS)
def config(request, tmp_path):
    """Config with the given gage column, and a donor gage file that has it."""
    gage_file = tmp_path / "donors.csv"
    pd.DataFrame(
        {
            request.param: ["01", "02", "03"],
            "longitude": [-81.0, -82.0, -100.0],
            "latitude": [28.0, 29.0, 40.0],
        }
    ).to_csv(gage_file, index=False)
    return SimpleNamespace(
        general=SimpleNamespace(
            id_col=SimpleNamespace(gage=request.param, divide="div_id", vpu="vpu_id"),
            donor_gage_file=gage_file,
            domain="conus",
        ),
        donor=SimpleNamespace(buffer_km=100),
        output=SimpleNamespace(pairs=SimpleNamespace(path=tmp_path)),
    )


@pytest.fixture
def florida():
    """A polygon around the first two donors, in the projection used for the buffer."""
    return gpd.GeoSeries([box(-83, 27, -80, 30)], crs=4326).to_crs(3857).iloc[0]


@pytest.mark.integration
def test_donor_basins(config, florida, monkeypatch):
    """Donors are found in the donor gage file by the configured column."""
    monkeypatch.setattr(PRP, "hydrofabric_buffered_polygon", florida)
    proc = PRP.__new__(PRP)
    proc.config = config

    assert proc.donor_basins == ["01", "02"]


@pytest.mark.unit
def test_missing_gage_column_is_named(config):
    """The error names the column that was configured."""
    config.general.id_col.gage = "station"
    proc = PRP.__new__(PRP)
    proc.config = config

    with pytest.raises(ValueError, match="must contain 'station' column"):
        proc.donors_df


@pytest.mark.integration
def test_donor_map(config, florida, tmp_path):
    """The map of the donors is drawn."""
    plot_donor_spatial_map(
        config, "03S", ["01", "02"], ["01"], florida.buffer(1e5), florida
    )
    assert (tmp_path / "plots/map_donors_conus_vpu03S.png").is_file()


@pytest.mark.integration
@pytest.mark.parametrize(
    "huc_id, method, level, expected",
    [
        ("030101010101", "upscaling", "huc12", ["G1", "G2"]),  # enough gages in it
        ("030101010202", "upscaling", "huc8", ["G1", "G2", "G3"]),
        ("030101010202", "nearest-neighbor", "huc12", ["G1", "G2", "G3"]),
    ],
)
@pytest.mark.parametrize("gage_col", GAGE_COLUMNS)
def test_calibration_gages(tmp_path, gage_col, huc_id, method, level, expected):
    """Formulation selection, which runs first, finds gages by the configured column."""
    gages = pd.DataFrame(
        {
            gage_col: ["G1", "G2", "G3"],
            "longitude": [-81.0, -81.1, -81.2],
            "latitude": [28.0, 28.1, 28.2],
        }
    )
    gages.to_csv(tmp_path / "gages.csv", index=False)
    scores = gages.assign(
        huc_id=["030101010101", "030101010101", "030101010202"],
        formulation="noah",
        summary_score=0.5,
    )
    config = SimpleNamespace(
        general=SimpleNamespace(
            id_col=SimpleNamespace(gage=gage_col),
            donor_gage_file=tmp_path / "gages.csv",
        ),
        spatial_unit=SimpleNamespace(nmin_calib_basin=2, basin_fill_method=method),
    )
    huc = gpd.GeoDataFrame(geometry=[box(-81.2, 28, -81, 28.2)], crs=4326)

    found_level, found, _, formulations = _find_calibration_gages(
        huc_id, scores, config, huc
    )
    assert (found_level, sorted(found), formulations) == (level, expected, ["noah"])
