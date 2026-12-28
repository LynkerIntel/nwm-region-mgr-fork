"""Pytest fixtures for nwm-region-mgr tests."""

import shutil
from pathlib import Path

import pytest
import yaml

# Local sample static data (synced via ~/noaa/regionalization/ngwpc-dev/setup_data.sh),
# used by the `slow` CLI tests when present. Its hydrofabric/crosswalk files use the
# divide_id/vpuid/areasqkm naming convention rather than this repo's div_id/vpu_id/area_sqkm
# defaults, so id_col is overridden to match.
LOCAL_STATIC_DATA_DIR = Path.home() / "noaa/regionalization/ngwpc-dev/inputs"


@pytest.fixture
def patched_config_dir(tmp_path, monkeypatch):
    """Create a config directory in tmp_path and patch environment variables."""
    repo_root = Path(__file__).resolve().parents[1]

    # copy configs
    cfg_src = repo_root / "configs"
    cfg_dir = tmp_path / "configs"
    shutil.copytree(cfg_src, cfg_dir, dirs_exist_ok=True)

    # set env vars
    monkeypatch.setenv("WORK_DIR", str(tmp_path))
    monkeypatch.setenv("REPOS_COMMON_ROOT__HOST", str(repo_root.parent))

    # set n_procs to 2 in general config
    general_cfg_file = cfg_dir / "config_general.yaml"
    general_cfg = yaml.safe_load(general_cfg_file.read_text())
    general_cfg["general"]["n_procs"] = 2
    # write to tmp_path, so no run finds, skips or replaces the files of another
    general_cfg["general"]["base_dir"] = str(tmp_path)

    if LOCAL_STATIC_DATA_DIR.is_dir():
        general_cfg["general"]["static_data_dir"] = str(LOCAL_STATIC_DATA_DIR)
        general_cfg["general"]["id_col"] = {
            **general_cfg["general"].get("id_col", {}),
            "divide": "divide_id",
            "vpu": "vpuid",
            "drainage_area": "areasqkm",
        }
    general_cfg_file.write_text(yaml.safe_dump(general_cfg))

    if LOCAL_STATIC_DATA_DIR.is_dir():
        # The local sample data keeps the national WBD snapshot under NHDPlusV3,
        # not the NHDPlusV21/NHDPlusNationalData path the sample config assumes.
        formreg_cfg_file = cfg_dir / "config_formreg.yaml"
        formreg_text = formreg_cfg_file.read_text().replace(
            "NHDPlusV21/NHDPlusNationalData/NationalWBDSnapshot.gdb",
            "NHDPlusV3/NationalWBDSnapshot.gdb",
        )
        formreg_cfg_file.write_text(formreg_text)

        # calval_stats columns in the local sample data are lowercase (csi/kge/nse)
        # rather than the sample configs' uppercase keys, and use "peak_bias" rather
        # than "PKBIAS".
        metric_rename = {
            "CSI": "csi",
            "KGE": "kge",
            "NSE": "nse",
            "PKBIAS": "peak_bias",
        }

        formreg_cfg = yaml.safe_load(formreg_cfg_file.read_text())
        formreg_cfg["summary_score"]["metrics"] = {
            metric_rename.get(k, k): v
            for k, v in formreg_cfg["summary_score"]["metrics"].items()
        }
        formreg_cfg_file.write_text(yaml.safe_dump(formreg_cfg))

        parreg_cfg_file = cfg_dir / "config_parreg.yaml"
        parreg_cfg = yaml.safe_load(parreg_cfg_file.read_text())
        parreg_cfg["donor"]["metric_threshold"] = {
            metric_rename.get(k, k): v
            for k, v in parreg_cfg["donor"]["metric_threshold"].items()
        }
        # The local sample data's hydroatlas attribute file still uses "div_id" (unlike
        # the other attr_datasets, which use "divide_id"), and there's no per-dataset
        # id_col override. snow_cover_file is the only thing that reads it by default
        # (attr_dataset_list doesn't include hydroatlas), so disable it rather than
        # fight a dataset-level inconsistency.
        parreg_cfg["snow_cover"]["consider_snowness"] = False
        # The local sample data has no "_nhf" manual pairs file; its own file holds
        # divide_id pairs that match the local hydrofabric.
        parreg_cfg["general"]["manual_pairings_file"] = parreg_cfg["general"][
            "manual_pairings_file"
        ].replace("_nhf.csv", ".csv")
        parreg_cfg_file.write_text(yaml.safe_dump(parreg_cfg))

    return cfg_dir
