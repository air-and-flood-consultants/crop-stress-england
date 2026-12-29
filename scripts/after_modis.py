"""Can Sentinel-3 take over from the two NASA satellites? Writes results/sentinel3.json.

    python scripts/after_modis.py table --raw <folder>     the small table data/sentinel3_by_area.csv.gz, from the downloads
    python scripts/after_modis.py test                     the test, from the tables in data/

The joins learn from 2019 to 2023. The years 2024 to 2026 are held back. The pass marks were written in docs/METHOD.md before this was run.
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from crop_stress import tables  # noqa: E402
from crop_stress.model import FORECAST, REGIONS, forecast  # noqa: E402
from aqua_alone import FIRST_AQUA, LEAST_HECTARES, SEEDS, compare, remember, term # noqa: E402
from evaluate import Trees, load, methods  # noqa: E402

LEARN, HELD = range(2019, 2024), range(2024, 2027)
PASS = 0.25  # the gap must be under this share of the usual year to year spread, in every region
TABLE, OUT = ROOT / "data/sentinel3_by_area.csv.gz", ROOT / "results/sentinel3.json"
JOINS = {"one_offset": "one offset per region and date", "county_offsets": "one offset per county and date", "fitted": "county offsets and a slope per region"}


def table(raw):
    s, a = tables.squares(), tables.about()
    places = [("region", i, n) for i, n in enumerate(a["regions"])] + [("county", i, n) for i, n in enumerate(a["counties"])]
    rows = []
    for f in sorted((raw / "crops/sentinel3").glob("*.npz")):
        z = np.load(f)
        total, count = z["total"][:, s["square"]], z["count"][:, s["square"]]
        for level, i, name in places:
            k = s[level] == i
            if not k.any():
                continue
            t, n = total[:, k].sum(axis=1), count[:, k].sum(axis=1)
            rows += [(level, name, int(f.stem), z["satellite"][j], int(z["first"][j]), int(z["last"][j]), round(float(t[j] / n[j]), 4), int(n[j])) for j in range(len(t)) if n[j]]
    d = pd.DataFrame(rows, columns=["level", "name", "year", "satellite", "first", "last", "ndvi", "pixels"])
    d = d[d.pixels >= d.groupby(["level", "name"]).pixels.transform("max") / 3]  # as for MODIS, at least a third of the arable pixels were clear
    d.drop(columns="pixels").to_csv(TABLE, index=False, compression={"method": "gzip", "mtime": 0})
    print(len(d), "rows", TABLE.stat().st_size // 1000, "KB")


def on_modis_dates(days, years):
    """Sentinel-3 greenness for each MODIS date: the pictures averaged by the days they share with its 16 days. At least 8 must be covered."""
    out = {}
    for (level, name), g in pd.read_csv(TABLE).groupby(["level", "name"]):
        v = np.full((len(years), len(days)), np.nan)
        for i, y in enumerate(years):
            h = g[g.year == y]
            first, last, ndvi = h["first"].to_numpy(), h["last"].to_numpy(), h["ndvi"].to_numpy()
            for j, d in enumerate(days):
                w = np.clip(np.minimum(last, d + 15) - np.maximum(first, d) + 1, 0, None)
                if w.any() and len({q for a, b in zip(first[w > 0], last[w > 0]) for q in range(max(a, d), min(b, d + 15) + 1)}) >= 8:
                    v[i, j] = (w * ndvi).sum() / w.sum()
        out[level, name] = v
    return out


def join(m, s, region, learn, how):
    """Sentinel-3 on the MODIS scale. ``m`` and ``s`` are place x year x date; only the years marked in ``learn`` are used."""
    both = np.isfinite(m) & np.isfinite(s)
    ml, sl = (np.where(both, v, np.nan)[:, learn] for v in (m, s))
    middle_m, middle_s = np.nanmean(ml, axis=1), np.nanmean(sl, axis=1)
    out = np.full(m.shape, np.nan)
    slopes = {}
    for r in np.unique(region):
        k = region == r
        if how == "one_offset":
            out[k] = s[k] + np.nanmean((ml - sl)[k], axis=(0, 1))
            continue
        slope = 1.0
        if how == "fitted":
            x, y = sl[k] - middle_s[k][:, None], ml[k] - middle_m[k][:, None]
            slope = float(np.nansum(x * y) / np.nansum(x * x))
            slopes[int(r)] = round(slope, 2)
        out[k] = middle_m[k][:, None] + slope * (s[k] - middle_s[k][:, None])
    return out, slopes


def test():
    q, a = tables.squares(), tables.about()
    years, days = [int(v) for v in q["years"]], [int(v) for v in q["days"]]
    s3 = on_modis_dates(days, years)
    names = [n for i, n in enumerate(a["counties"]) if q["arable"][q["county"] == i].sum() * 5.3665 >= LEAST_HECTARES]
    region = np.array([np.bincount(q["region"][q["county"] == a["counties"].index(n)]).argmax() for n in names])
    m, s = (np.stack([t["county", n] for n in names]) for t in (tables.areas(), s3))
    learn, held, usual = (np.array([y in w for y in years]) for w in (LEARN, HELD, range(FIRST_AQUA, 2024)))
    out = {"learned_from": [LEARN[0], LEARN[-1]], "held_back": [HELD[0], HELD[-1]], "pass_mark": PASS, "counties": len(names), "joins": {}}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        spread = np.nanstd(m[:, usual], axis=1)
        raw_gap = np.nanmean((s - m)[:, learn])
        out["sentinel3_minus_modis_before_joining"] = round(float(raw_gap), 3)
        dep = lambda v, mid: (v - np.nanmean(np.where(np.isfinite(m) & np.isfinite(s), v, np.nan)[:, learn], axis=1, keepdims=True))[:, mid]  # noqa: E731
        x, y = dep(s, held).ravel(), dep(m, held).ravel()
        k = np.isfinite(x) & np.isfinite(y)
        out["correlation_of_departures"] = round(float(np.corrcoef(x[k], y[k])[0, 1]), 2)
        out["compared"] = int(k.sum())
        for how, label in JOINS.items():
            j, slopes = join(m, s, region, learn, how)
            e = (j - m)[:, held]
            row = {"label": label, "regions": {}}
            for r in np.unique(region):
                g = region == r
                row["regions"][a["regions"][r]] = {"counties": int(g.sum()), "gap": round(float(np.nanmean(np.abs(e[g]))), 4), "spread": round(float(np.nanmean(spread[g])), 4), "share": round(float(np.nanmean(np.abs(e[g])) / np.nanmean(spread[g])), 2)}
                if slopes:
                    row["regions"][a["regions"][r]]["slope"] = slopes[int(r)]
            row["england_gap"], row["england_share"] = round(float(np.nanmean(np.abs(e))), 4), round(float(np.nanmean(np.abs(e)) / np.nanmean(spread)), 2)
            row["lean_by_year"] = {str(v): round(float(np.nanmean((j - m)[:, years.index(v)])), 4) for v in HELD}
            row["share_by_year"] = {str(v): round(float(np.nanmean(np.abs((j - m)[:, years.index(v)])) / np.nanmean(spread)), 2) for v in HELD}
            row["share_by_date"] = {str(d): round(float(np.nanmean(np.abs(e[:, :, n])) / np.nanmean(spread[:, n])), 2) for n, d in enumerate(days) if np.isfinite(e[:, :, n]).any()}
            change, moves = [], []
            for c in range(len(names)):  # the held-back year read from Sentinel-3, all the other years from MODIS
                for i in np.flatnonzero(held):
                    for n in range(len(days)):
                        v = m[c].copy()
                        now = compare(v, i, n)
                        v[i, n] = j[c, i, n]
                        then = compare(v, i, n)
                        if now and then:
                            change.append(abs(term(*now) - term(*then)))
                            moves.append(abs(100 * now[0] / now[1] - 100 * then[0] / then[1]))
            row["words_change_pct"], row["browner_than_moves_points"] = round(100 * float(np.mean(np.array(change) > 0)), 1), round(float(np.mean(moves)), 1)
            row["regions_under_the_mark"] = sum(v["share"] < PASS and v["gap"] / v["spread"] < PASS for v in row["regions"].values())
            row["greenness_passes"] = row["regions_under_the_mark"] == len(row["regions"]) == 8
            out["joins"][how] = row

    # the harvest forecasts of the held-back years, with the forecast year read from Sentinel-3
    order, yr, dd, green, target, weather = load()
    weather = remember(weather)
    assert list(yr) == years and list(dd) == days
    s_region = np.stack([s3["region", n] for n in order])
    old = {}
    for how in (None, "one_offset", "fitted"):  # for whole regions the county offsets are the same as the single one
        got = green
        if how:
            got, _ = join(green, s_region, np.arange(len(order)), learn, how)
        res = {}
        for crop in FORECAST:
            errors = []
            for seed in range(SEEDS + 1):
                class Model(Trees):
                    def fit(self, x, y, year, seed=seed):
                        self.m = self.make().set_params(random_state=seed).fit(x, y)
                        return self

                miss = []
                for y in HELD:
                    g = green.copy()
                    g[:, yr == y] = got[:, yr == y]
                    p, _ = forecast(methods(g, days, weather, "1 July")[1]["boosted_trees"][0], target[crop], yr, y, Model)
                    miss.append(np.abs(p - target[crop][:, yr == y][:, 0]))
                errors.append(float(np.nanmean(miss)))
            res[crop] = {"typical_error": round(errors[0], 3), "other_seeds": [round(min(errors[1:]), 3), round(max(errors[1:]), 3)]}
        if how is None:
            old = res
            out["harvest_1_July_with_modis"] = res | {"harvests": int(np.isfinite(target["wheat"][:, held]).sum())}
        else:
            for name in ("one_offset", "county_offsets") if how == "one_offset" else (how,):
                row = out["joins"][name]
                row["harvest_1_July"] = res
                row["harvest_passes"] = all(round(res[c]["typical_error"], 2) <= round(old[c]["typical_error"], 2) for c in FORECAST)
                row["passes"] = row["greenness_passes"] and row["harvest_passes"]
    out["fitted_beats_the_offset"] = out["joins"]["fitted"]["england_gap"] < out["joins"]["one_offset"]["england_gap"]
    out["switch"] = any(r["passes"] for r in out["joins"].values())
    assert set(REGIONS) == set(out["joins"]["fitted"]["regions"])
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=["table", "test"])
    ap.add_argument("--raw", type=Path)
    a = ap.parse_args()
    table(a.raw.resolve()) if a.what == "table" else test()
