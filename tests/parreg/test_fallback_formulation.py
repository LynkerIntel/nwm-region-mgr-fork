"""Receivers an algorithm cannot pair must still get a donor with their own formulation."""

from types import SimpleNamespace

import pandas as pd
import pytest

from nwm_region_mgr.parreg.funcs_dist import ProximityPairer
from nwm_region_mgr.parreg.process_config import (
    ParameterRegionalizationProcessor as PRP,
)


class PairsFirstReceiver(ProximityPairer):
    """An algorithm that leaves every receiver but the first without a donor."""

    def pair(self):
        """Pair only the first receiver."""
        return super().pair(receivers=self.recs0[:1])


@pytest.mark.integration
@pytest.mark.parametrize(
    "formulations, expected",
    [
        ({"noah": ["near"], "sac": ["far", "r1", "r2"]}, "far"),
        # without a donor of the formulation, any donor may be used
        ({"noah": ["near", "far"], "sac": ["r1", "r2"]}, "near"),
    ],
)
def test_fallback_donor(monkeypatch, tmp_path, formulations, expected):
    """The nearest donor of another formulation is used only if there is no other."""
    ids = ["near", "far", "r1", "r2"]
    attrs = pd.DataFrame({"div_id": ids, "is_donor": [True, True, False, False]})
    distances = pd.DataFrame({"near": [5, 5], "far": [50, 50]}, index=["r1", "r2"])
    saved = []
    for name, value in {
        "pairers": {"gower": PairsFirstReceiver, "proximity": ProximityPairer},
        "pairer_names": ["gower"],
        "donors": ["near", "far"],
        "receivers": ["r1", "r2"],
        "vpu": "03S",
        "formulation_dict": formulations,
        "set_formulation_dict": lambda self, frp: None,
        "update_algorithm_config": lambda *_: {"max_spa_dist": 1500, "n_donor_max": 3},
        "add_donors_to_pair_results": lambda self, pairs: pairs,
        "save_pairing_results": lambda self, pairs, name: saved.append(pairs),
        "plot_pairing_outputs": lambda *_: None,
        "create_formulation_parameter_file": lambda *_: None,
        "plot_parameter_outputs": lambda *_: None,
    }.items():
        monkeypatch.setattr(PRP, name, value, raising=False)
    proc = PRP.__new__(PRP)
    pairs_output = SimpleNamespace(get_file_path=lambda algorithm: tmp_path / "none")
    proc.config = SimpleNamespace(
        general=SimpleNamespace(id_col=SimpleNamespace(divide="div_id")),
        output=SimpleNamespace(pairs=pairs_output),
    )

    proc.generate_pairing(
        attrs, distances, SimpleNamespace(config=SimpleNamespace(output=None))
    )

    assert saved[0].set_index("div_id")["donor"].to_dict() == {
        "r1": expected,
        "r2": expected,
    }
