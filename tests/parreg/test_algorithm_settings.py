"""Settings shared by the pairing algorithms must reach them."""

import logging

import numpy as np
import pandas as pd
import pytest

from nwm_region_mgr.parreg.config_schema import AlgorithmConfig
from nwm_region_mgr.parreg.funcs_clust import (
    BIRCHPairer,
    HDBSCANPairer,
    KmeansPairer,
    KmedoidsPairer,
)
from nwm_region_mgr.parreg.funcs_dist import GowerPairer, URFPairer

DONORS = [f"d{i:02d}" for i in range(30)]
RECEIVERS = [f"r{i:03d}" for i in range(150)]
ATTRS = [f"attr{i}" for i in range(6)]

PAIRERS = {
    "gower": GowerPairer,
    "urf": URFPairer,
    "kmeans": KmeansPairer,
    "kmedoids": KmedoidsPairer,
    "hdbscan": HDBSCANPairer,
    "birch": BIRCHPairer,
}

# As in configs/config_parreg.yaml, but with fewer trees.
SETTINGS = {
    "algo_general": {"max_spa_dist": 1500, "n_donor_max": 3},
    "gower": {"max_attr_dist": 1.0, "min_spa_dist": 200},
    "urf": {
        "n_trees": 20,
        "min_attr_dist": 0.1,
        "max_attr_dist": 1.0,
        "min_spa_dist": 200,
        "zero_spa_dist": 1,
    },
    "kmeans": {"n_init": 1, "init": "random"},
    "kmedoids": {"n_iter_max": 100},
    "hdbscan": {},
    "birch": {},
}


def run_pairer(algorithm, general=None, **own):
    """Pair random receivers with random donors, with the settings a config file would give."""
    settings = {
        **SETTINGS,
        "algo_general": {**SETTINGS["algo_general"], **(general or {})},
        algorithm: {**SETTINGS[algorithm], **own},
    }
    ids = DONORS + RECEIVERS
    rng = np.random.default_rng(3)
    attrs = pd.DataFrame(rng.normal(size=(len(ids), len(ATTRS))), columns=ATTRS)
    attrs.insert(0, "div_id", ids)
    attrs["is_donor"] = attrs["div_id"].isin(DONORS)
    attrs["snowy"] = False
    distances = pd.DataFrame(
        rng.uniform(10, 500, (len(RECEIVERS), len(DONORS))),
        index=RECEIVERS,
        columns=DONORS,
    )
    config = {
        **AlgorithmConfig(**settings).model_dump()[algorithm],
        "attrs": {"main": ATTRS, "base": ATTRS[:1]},
        "non_attr_cols": ["div_id", "is_donor", "snowy"],
        "njobs": 1,
    }
    pairs = PAIRERS[algorithm](
        config=config, df_attr_all=attrs, dist_spatial=distances
    ).pair()
    return pairs.sort_values("div_id").reset_index(drop=True)


@pytest.mark.integration
@pytest.mark.parametrize("algorithm", PAIRERS)
@pytest.mark.parametrize("min_var, expected", [(0.01, 1), (0.8, 5), (0.999, 6)])
def test_min_var_pca_decides_the_number_of_components(
    algorithm, min_var, expected, caplog
):
    """Every algorithm that reduces the attributes keeps the share of variance asked for."""
    own = {"pca": True} if algorithm == "urf" else {}
    with caplog.at_level(logging.INFO):
        run_pairer(algorithm, general={"min_var_pca": min_var}, **own)

    assert f"Number of PCs selected: {expected}" in caplog.messages


@pytest.mark.unit
def test_general_settings_reach_algorithms_without_their_own_block():
    """min_var_pca holds for all algorithms, unless one sets its own."""
    config = AlgorithmConfig(
        algo_general={"min_var_pca": 0.6}, kmeans={"min_var_pca": 0.7}, gower={}
    )
    assert config.kmeans.min_var_pca == 0.7
    assert config.gower.min_var_pca == 0.6
    assert config.birch.min_var_pca == 0.6
    assert config.hdbscan.n_donor_max == 20  # its own default, as before


@pytest.mark.unit
def test_min_var_pca_default_is_the_value_always_used():
    """A config that does not set it gives the same pairs as before it had an effect."""
    assert AlgorithmConfig().kmeans.min_var_pca == 0.8
