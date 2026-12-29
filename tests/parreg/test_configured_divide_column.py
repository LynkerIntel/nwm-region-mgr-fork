"""Pairing must use the configured divide column, whatever its name."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nwm_region_mgr.parreg.funcs_clust import (
    BIRCHPairer,
    HDBSCANPairer,
    KmeansPairer,
    KmedoidsPairer,
)
from nwm_region_mgr.parreg.funcs_dist import GowerPairer, ProximityPairer, URFPairer
from nwm_region_mgr.parreg.process_config import (
    ParameterRegionalizationProcessor as PRP,
)

DONORS = [f"d{i}" for i in range(12)]
RECEIVERS = [f"r{i}" for i in range(20)]
ATTRS = ["attr1", "attr2", "attr3"]

# Settings of each algorithm, as in configs/config_parreg.yaml but with fewer trees.
DISTANCE = {
    "min_attr_dist": 0.1,
    "max_attr_dist": 1.0,
    "min_spa_dist": 200,
    "zero_spa_dist": 1,
}
PAIRERS = {
    "gower": (GowerPairer, DISTANCE),
    "urf": (URFPairer, {**DISTANCE, "pca": False, "n_trees": 10, "max_depth": 3}),
    "kmeans": (KmeansPairer, {"n_iter_max": 100, "init": "k-means++", "n_init": 3}),
    "kmedoids": (KmedoidsPairer, {"n_iter_max": 100, "init": "heuristic"}),
    "hdbscan": (HDBSCANPairer, {"min_cluster_size": 3}),
    "birch": (
        BIRCHPairer,
        {
            "branching_factor": 50,
            "min_thresh": 1.5,
            "max_thresh": 4.0,
            "max_resample": 20,
        },
    ),
    "proximity": (ProximityPairer, {}),
}


@pytest.fixture
def dist_spatial():
    """Receiver-to-donor distances in km."""
    rng = np.random.default_rng(1)
    return pd.DataFrame(
        rng.uniform(10, 500, (len(RECEIVERS), len(DONORS))),
        index=RECEIVERS,
        columns=DONORS,
    )


def attr_table(div_col):
    """Attributes of donors, then receivers, keyed by the given divide column."""
    ids = DONORS + RECEIVERS
    values = np.random.default_rng(2).normal(size=(len(ids), len(ATTRS)))
    df = pd.DataFrame(values, columns=ATTRS)
    df.insert(0, div_col, ids)
    df["is_donor"] = df[div_col].isin(DONORS)
    df["snowy"] = False
    return df


def run_pairer(algorithm, div_col, dist_spatial):
    """Pair all receivers with one algorithm."""
    pairer, settings = PAIRERS[algorithm]
    config = {
        "attrs": {"main": ATTRS, "base": ATTRS[:1]},
        "non_attr_cols": [div_col, "is_donor", "snowy"],
        "max_spa_dist": 1500,
        "n_donor_max": 3,
        "min_var_pca": 0.8,
        "njobs": 1,
        **settings,
    }
    return pairer(
        div_col=div_col,
        config=config,
        df_attr_all=attr_table(div_col),
        dist_spatial=dist_spatial,
    ).pair()


@pytest.mark.integration
@pytest.mark.parametrize("algorithm", PAIRERS)
def test_pairs_do_not_depend_on_divide_column_name(algorithm, dist_spatial):
    """A renamed divide column gives the same pairs, under the configured name."""
    default = run_pairer(algorithm, "div_id", dist_spatial)
    renamed = run_pairer(algorithm, "divide_id", dist_spatial)

    assert sorted(renamed["divide_id"]) == sorted(RECEIVERS)
    pd.testing.assert_frame_equal(
        renamed.rename(columns={"divide_id": "div_id"}), default
    )


@pytest.mark.integration
def test_supplementary_pairing_uses_configured_divide_column(dist_spatial, monkeypatch):
    """Receivers left over by an algorithm are paired by proximity under the configured name."""
    proc = PRP.__new__(PRP)
    proc.config = SimpleNamespace(
        general=SimpleNamespace(id_col=SimpleNamespace(divide="divide_id"))
    )
    monkeypatch.setattr(
        PRP,
        "update_algorithm_config",
        lambda self, name, df: {"max_spa_dist": 1500, "n_donor_max": 3},
    )
    done = pd.DataFrame({"divide_id": RECEIVERS[:15], "donor": DONORS[0]})

    out = proc.supplementary_pairing(
        "proximity", attr_table("divide_id"), dist_spatial, done, RECEIVERS
    )

    assert sorted(out["divide_id"]) == sorted(RECEIVERS)
    left_over = out.set_index("divide_id").loc[RECEIVERS[15:], "donor"]
    assert (
        left_over.to_dict() == dist_spatial.loc[RECEIVERS[15:]].idxmin(axis=1).to_dict()
    )
