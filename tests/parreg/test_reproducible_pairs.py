"""The same config and inputs must give the same pairs in every run.

Python orders the strings in a set differently in every process, unless PYTHONHASHSEED is set, so
no list that affects the pairs may take its order from a set.
"""

from types import SimpleNamespace

import pytest

from nwm_region_mgr.parreg.process_config import (
    ParameterRegionalizationProcessor as PRP,
)


@pytest.fixture
def processor():
    """A processor without config or data."""
    return PRP.__new__(PRP)


@pytest.mark.unit
def test_base_attributes_keep_the_order_of_the_config(processor, monkeypatch):
    """The random forest of urf depends on the order of the attributes."""
    ngen = ["slope", "elevation", "aspect", "twi", "impervious", "soil", "forest"]
    monkeypatch.setattr(PRP, "datasets", ["ngen", "streamcat", "hlr"])
    processor.config = SimpleNamespace(
        attr_datasets=SimpleNamespace(
            ngen=SimpleNamespace(base_attr_list=[*ngen, "slope"]),
            streamcat=SimpleNamespace(base_attr_list=None),
            hlr=SimpleNamespace(base_attr_list=["slope", "relief"]),
        )
    )

    assert processor.get_base_attr_list_all == [
        *(f"ngen_{name}" for name in ngen),
        "hlr_slope",
        "hlr_relief",
    ]


@pytest.mark.unit
def test_donors_and_receivers_of_a_formulation_are_sorted(processor, monkeypatch):
    """The order of the donors decides between donors in the immediate vicinity."""
    donors = [f"cat-{i}" for i in range(10, 30)]
    receivers = [f"cat-{i}" for i in range(30, 60)]
    monkeypatch.setattr(PRP, "donors", donors[::-1])
    monkeypatch.setattr(PRP, "receivers", receivers[::-1])
    monkeypatch.setattr(PRP, "vpu", "03S", raising=False)
    monkeypatch.setattr(
        PRP, "formulation_dict", {"noah": donors + receivers}, raising=False
    )

    assert processor.get_donors_receivers_by_form("noah", donors + receivers) == (
        donors,
        receivers,
    )
