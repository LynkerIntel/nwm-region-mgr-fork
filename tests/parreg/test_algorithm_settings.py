"""Settings shared by the pairing algorithms must reach them."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_info, threadpool_limits

from nwm_region_mgr.parreg import funcs_clust
from nwm_region_mgr.parreg.config_schema import AlgorithmConfig, Config
from nwm_region_mgr.parreg.funcs_clust import (
    BIRCHPairer,
    HDBSCANPairer,
    KmeansPairer,
    KmedoidsPairer,
)
from nwm_region_mgr.parreg.funcs_dist import GowerPairer, URFPairer
from nwm_region_mgr.utils.io_utils import save_data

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
def test_general_settings_hold_unless_an_algorithm_sets_its_own():
    """min_var_pca holds for all algorithms, unless one sets its own."""
    config = AlgorithmConfig(
        algo_general={"min_var_pca": 0.6}, kmeans={"min_var_pca": 0.7}, gower={}
    )
    assert config.kmeans.min_var_pca == 0.7
    assert config.gower.min_var_pca == 0.6


def sample_config(algorithm):
    """The sample config, set to run one algorithm."""
    folder = Path(__file__).resolve().parents[2] / "configs"
    general, config = (
        yaml.safe_load((folder / f"config_{name}.yaml").read_text())
        for name in ("general", "parreg")
    )
    config["general"] = {
        **general["general"],
        **config["general"],
        "n_procs": 1,
        "algorithm_list": [algorithm],
    }
    return config


@pytest.mark.unit
@pytest.mark.parametrize("algorithm", PAIRERS)
def test_listed_algorithm_without_a_block_is_an_error(algorithm):
    """An algorithm must not run on defaults because its block is missing or misspelled."""
    config = sample_config(algorithm)
    Config(**config)

    config = sample_config(algorithm)
    del config["algorithms"][algorithm]
    with pytest.raises(ValueError, match=f"missing from the 'algorithms'.*{algorithm}"):
        Config(**config)


@pytest.mark.unit
@pytest.mark.parametrize("value", [0, 1.0, 80, -0.1])
def test_impossible_min_var_pca_is_rejected_when_the_config_is_loaded(value):
    """PCA would only fail on these values partway through a run."""
    with pytest.raises(ValueError, match="min_var_pca"):
        AlgorithmConfig(algo_general={"min_var_pca": value})


@pytest.mark.integration
def test_min_var_pca_null_keeps_all_components(caplog):
    """This is the way to ask for all of the variance."""
    with caplog.at_level(logging.INFO):
        run_pairer("kmeans", general={"min_var_pca": None})
    assert f"Number of PCs selected: {len(ATTRS)}" in caplog.messages


@pytest.mark.unit
def test_min_var_pca_default_is_the_value_always_used():
    """A config that does not set it gives the same pairs as before it had an effect."""
    assert AlgorithmConfig().kmeans.min_var_pca == 0.8


@pytest.mark.integration
@pytest.mark.parametrize("algorithm", ["kmeans", "birch", "urf"])
def test_random_seed_repeats_and_changes_the_pairs(algorithm):
    """One seed always gives the same pairs; another gives others."""
    first, again, other = (
        run_pairer(algorithm, general={"random_seed": seed}) for seed in (1, 1, 2)
    )
    pd.testing.assert_frame_equal(first, again)
    assert not first.equals(other)


@pytest.mark.integration
def test_kmeans_uses_one_thread(monkeypatch):
    """With several, the same seed can give other pairs, but too rarely to test for that."""
    threads = []

    class Recorder(KMeans):
        def fit(self, *args, **kwargs):
            threads.extend(pool["num_threads"] for pool in threadpool_info())
            return super().fit(*args, **kwargs)

    monkeypatch.setattr(funcs_clust, "KMeans", Recorder)
    with threadpool_limits(4):
        run_pairer("kmeans")
    assert set(threads) == {1}


@pytest.mark.integration
@pytest.mark.parametrize(
    "algorithm, seed", [("kmeans", 42), ("kmedoids", 42), ("urf", 5)]
)
def test_without_random_seed_the_fixed_seeds_are_used(algorithm, seed):
    """Leaving the setting out gives the same pairs as before it existed."""
    pd.testing.assert_frame_equal(
        run_pairer(algorithm), run_pairer(algorithm, general={"random_seed": seed})
    )


@pytest.mark.unit
def test_birch_shuffles_differ_by_iteration_and_seed():
    """Without a seed, the shuffles are the ones used before the setting existed."""

    def shuffle(seed, iteration):
        pairer = BIRCHPairer.model_construct(config={"random_seed": seed})
        order = pd.Series(range(50)).sample(
            frac=1, random_state=pairer.shuffle_seed(iteration)
        )
        return tuple(order)

    assert shuffle(None, 3) == tuple(
        pd.Series(range(50)).sample(frac=1, random_state=3)
    )
    shuffles = {shuffle(seed, i) for seed in (None, 1, 2) for i in (1, 2, 3)}
    assert len(shuffles) == 9


@pytest.mark.unit
def test_random_seed_reaches_every_algorithm():
    """The seed is set once, for all algorithms, and is off by default."""
    config = AlgorithmConfig(
        algo_general={"random_seed": 7}, kmeans={"n_init": 3}, birch={}
    )
    assert config.kmeans.random_seed == config.birch.random_seed == 7
    assert AlgorithmConfig().kmeans.random_seed is None
    with pytest.raises(ValueError, match="random_seed"):
        AlgorithmConfig(algo_general={"random_seed": -1})


@pytest.mark.unit
@pytest.mark.parametrize("min_var_pca", [None, 0.5])
def test_saved_config_gives_the_same_settings(tmp_path, min_var_pca):
    """A null that is not the default must be saved, or a run from the file differs."""
    settings = AlgorithmConfig(
        algo_general={"min_var_pca": min_var_pca}, gower=SETTINGS["gower"]
    )
    save_data(settings, tmp_path / "config.yaml")

    saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
    assert AlgorithmConfig(**saved) == settings
    assert "random_seed" not in saved["gower"]  # its default is null
