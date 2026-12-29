"""Load the published tables."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

LETTERS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@lru_cache(maxsize=1)
def folder() -> Path:
    here = Path(__file__).resolve()
    for d in (here.parent / "data", here.parents[2] / "data"):
        if (d / "greenness.npz").exists():
            return d
    raise FileNotFoundError("the data folder is missing; run scripts/build_data.py")


@lru_cache(maxsize=1)
def about() -> dict:
    return json.loads((folder() / "about.json").read_text())


@lru_cache(maxsize=1)
def squares() -> dict:
    """Greenness of arable land in every 5 km square: year x date x square, with where each square is."""
    z = np.load(folder() / "greenness.npz")
    out = {k: z[k] for k in z.files if k != "ndvi1000"}
    out["ndvi"] = np.where(z["ndvi1000"] == -9999, np.nan, z["ndvi1000"] / 1000).astype(np.float32)
    return out


@lru_cache(maxsize=1)
def areas() -> dict:
    """The same for each region and county, keyed by name: year x date."""
    s, d = squares(), pd.read_csv(folder() / "greenness_by_area.csv.gz")
    return {
        (level, name): g.pivot_table(index="year", columns="day", values="ndvi").reindex(index=s["years"], columns=s["days"]).to_numpy()
        for (level, name), g in d.groupby(["level", "name"])
    }


@lru_cache(maxsize=1)
def outlook() -> pd.DataFrame:
    return pd.read_csv(folder() / "outlook.csv.gz")


@lru_cache(maxsize=1)
def outlook_aqua() -> pd.DataFrame:
    """The same forecasts as Aqua alone would have given them: Terra left out of the forecast year and kept in the years before."""
    return pd.read_csv(folder() / "outlook_aqua.csv.gz")


@lru_cache(maxsize=1)
def skill()-> pd.DataFrame:
    return pd.read_csv(folder() / "skill.csv").set_index(["crop", "known_by"])


def pack_postcode(values) -> np.ndarray:
    """A postcode as one whole number, so that 1.4 million of them stay small."""
    out = []
    for v in values:
        n = 0
        for c in "".join(str(v).split()).upper().ljust(7, "0")[:7]:
            n = 36 * n + LETTERS.index(c)
        out.append(n)
    return np.array(out, np.int64)


@lru_cache(maxsize=1)
def postcodes() -> tuple:
    z = np.load(folder() / "postcodes.npz")
    return np.cumsum(z["step"]), z["square"]
