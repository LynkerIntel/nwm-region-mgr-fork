"""Base model of Pairer for donor-receiver pairing."""

import random

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field


class Pairer(BaseModel):
    """Base Pairer."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    config: dict
    """Configuration for the Pairer."""

    div_col: str = Field(
        default="div_id", description="Column name for divide (catchment) ID."
    )

    df_attr_all: pd.DataFrame
    """DataFrame containing attributes for all donors and receivers."""

    dist_spatial: pd.DataFrame
    """DataFrame containing spatial distances between donors and receivers."""

    def seed_or(self, default: int) -> int:
        """Return the configured random_seed, or the given default if it is not set."""
        seed = self.config.get("random_seed")
        return default if seed is None else seed

    def set_random_seed(self) -> None:
        """Seed the global random generators, which the random forest of URF draws from."""
        np.random.seed(self.seed_or(5))
        random.seed(self.seed_or(5))
