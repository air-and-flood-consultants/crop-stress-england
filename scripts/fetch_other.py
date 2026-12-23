"""Fetch monthly weather, official harvest yields and boundaries.

    python scripts/fetch_other.py --out <folder>/crops

No account is needed. A few MB in all.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import requests

WEATHER = "https://www.metoffice.gov.uk/pub/data/weather/uk/climate/datasets/{what}/date/{district}.txt"
DISTRICTS = ["England_E_and_NE", "East_Anglia", "Midlands", "England_NW_and_N_Wales", "England_SW_and_S_Wales", "England_SE_and_Central_S"]
HARVEST = "https://www.gov.uk/api/content/government/statistics/cereal-and-oilseed-rape-production"  # lists the newest file
BOUNDARIES = "https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/{name}/FeatureServer/0/query"
LAYERS = {
    "regions": ("Regions_December_2024_Boundaries_EN_BUC", "RGN24CD,RGN24NM", "1=1"),
    "counties": ("Counties_and_Unitary_Authorities_December_2024_Boundaries_UK_BUC", "CTYUA24CD,CTYUA24NM", "CTYUA24CD LIKE 'E%'"),
    "countries": ("Countries_December_2024_Boundaries_UK_BUC", "CTRY24CD,CTRY24NM", "1=1"),
}


def get(url, **k):
    r = requests.get(url, timeout=120, headers={"User-Agent": "Mozilla/5.0 (open data research)"}, **k)
    r.raise_for_status()
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    out = ap.parse_args().out
    (out / "met").mkdir(parents=True, exist_ok=True)
    for d in DISTRICTS:
        for what in ("Rainfall", "Tmean", "Tmax", "Sunshine"):
            (out / f"met/{what}_{d}.txt").write_text(get(WEATHER.format(what=what, district=d)).text)
    files = [a["url"] for a in get(HARVEST).json()["details"]["attachments"] if a["url"].endswith(".ods")]
    (out / "uk-cops.ods").write_bytes(get(files[0]).content)
    print("yields:", files[0])
    for key, (name, fields, where) in LAYERS.items():
        g = get(BOUNDARIES.format(name=name), params={"where": where, "outFields": fields, "outSR": 27700, "f": "geojson"}).json()
        (out / f"{key}.geojson").write_text(json.dumps(g))
        print(key, len(g["features"]))


if __name__ == "__main__":
    main()
