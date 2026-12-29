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
from crop_stress.model import FORECAST, REGIONS, forecast, is_terra  # noqa: E402
from aqua_alone import FIRST_AQUA, LEAST_HECTARES, SEEDS, compare, remember, term # noqa: E402
from evaluate import Trees, load, methods  # noqa: E402

LEARN, HELD = range(2019, 2024), range(2024, 2027)
PASS = 0.25  # the gap must be under this share of the usual year to year spread, in every region
TABLE, OUT = ROOT / "data/sentinel3_by_area.csv.gz", ROOT / "results/sentinel3.json"
READINGS = {
    "all": "the greenness layer as published",
    "clear": "the greenness layer, only pixels its own flags call clear",
    "bands": "greenness worked out from the red and near infrared layers, only clear pixels",
}
"""The first is what the rules named. The other two were added after its result was seen."""
JOINS = {"one_offset": "one offset per region and date", "county_offsets": "one offset per county and date", "fitted": "county offsets and a slope per region"}


def table(raw):
    s, a = tables.squares(), tables.about()
    places = [("region", i, n) for i, n in enumerate(a["regions"])] + [("county", i, n) for i, n in enumerate(a["counties"])]
    rows = []
    for f in sorted((raw / "crops/sentinel3").glob("*.npz")):
        z = np.load(f)
        total, count = ({r: z[f"{what}_{r}"][:, s["square"]] for r in READINGS} for what in ("total", "count"))
        for level, i, name in places:
            k = s[level] == i
            if not k.any():
                continue
            t, n = ({r: v[r][:, k].sum(axis=1) for r in READINGS} for v in (total, count))
            for j in range(len(z["first"])):
                rows.append((level, name, int(f.stem), z["satellite"][j], int(z["first"][j]), int(z["last"][j]), *(t[r][j] / max(n[r][j], 1) for r in READINGS), *(int(n[r][j]) for r in READINGS)))
    d = pd.DataFrame(rows, columns=["level", "name", "year", "satellite", "first", "last", *READINGS, *(f"n_{r}" for r in READINGS)])
    arable = d.groupby(["level", "name"]).n_all.transform("max")
    for r in READINGS:  # as for MODIS, at least a third of the arable pixels must count
        d[r] = d[r].where((d[f"n_{r}"] >= arable / 3) & (d[f"n_{r}"] > 0)).round(4)
    d = d.drop(columns=[f"n_{r}" for r in READINGS]).dropna(subset=list(READINGS), how="all")
    d.to_csv(TABLE, index=False, compression={"method": "gzip", "mtime": 0})
    print(len(d), "rows", TABLE.stat().st_size // 1000, "KB")


def on_modis_dates(days, years, reading):
    """Sentinel-3 greenness for each MODIS date: the pictures averaged by the days they share with its 16 days. At least 8 must be covered."""
    out = {}
    for (level, name), g in pd.read_csv(TABLE).dropna(subset=[reading]).groupby(["level", "name"]):
        v = np.full((len(years), len(days)), np.nan)
        for i, y in enumerate(years):
            h = g[g.year == y]
            first, last, ndvi = h["first"].to_numpy(), h["last"].to_numpy(), h[reading].to_numpy()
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


def nasa_against_nasa(m, spread, days, learn, held):
    """For scale only: the score for Aqua guessed from the Terra pictures eight days before and after, with one offset per county and date. The eight
    days are part of it, and Sentinel-3 is compared on the same dates, so the two scores are not the same measure."""
    mid = [j for j, d in enumerate(days) if not is_terra(d) and d - 8 in days and d + 8 in days]
    guess = np.stack([(m[:, :, j - 1] + m[:, :, j + 1]) / 2 for j in mid], axis=-1)
    e = guess - m[:, :, mid]
    e = e - np.nanmean(e[:, learn], axis=1, keepdims=True)
    return round(float(np.nanmean(np.abs(e[:, held])) / np.nanmean(spread[:, mid])), 2)


def main():
    out = {k: test(k) for k in READINGS}
    best = min(((r, j) for r in out for j in JOINS), key=lambda k: out[k[0]]["joins"][k[1]]["england_share"])
    result = {"readings": out, "closest": best, "switch": any(o["switch"] for o in out.values())}
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    for k, o in out.items():
        print("==", READINGS[k], "| before joining", o["sentinel3_minus_modis_before_joining"], "| correlation", o["correlation_of_departures"], "| compared", o["compared"], "| NASA against NASA", o["aqua_from_terra_share"])
        for j, r in o["joins"].items():
            print("  ", j, "share", r["england_share"], {n[:10]: v["share"] for n, v in r["regions"].items()}, "years", r["share_by_year"], "lean", r["lean_by_year"], "words", r["words_change_pct"], "harvest", r["harvest_1_July"], "passes", r["greenness_passes"], r["harvest_passes"])
        print("   minus MODIS by year", o["minus_modis_by_year"], "| learned from 2022 and 2023 only", o["learned_from_2022_and_2023_only"], "| since 2024", o["each_year_since_2024_from_the_other_two"])
    print("with MODIS", out["all"]["harvest_1_July_with_modis"], "closest", best, "switch", result["switch"])


def test(reading):
    q, a = tables.squares(), tables.about()
    years, days = [int(v) for v in q["years"]], [int(v) for v in q["days"]]
    s3 = on_modis_dates(days, years, reading)
    names = [n for i, n in enumerate(a["counties"]) if q["arable"][q["county"] == i].sum() * 5.3665 >= LEAST_HECTARES]
    region = np.array([np.bincount(q["region"][q["county"] == a["counties"].index(n)]).argmax() for n in names])
    m, s = (np.stack([t["county", n] for n in names]) for t in (tables.areas(), s3))
    learn, held, usual = (np.array([y in w for y in years]) for w in (LEARN, HELD, range(FIRST_AQUA, 2024)))
    out = {"reading": READINGS[reading], "learned_from": [LEARN[0], LEARN[-1]], "held_back": [HELD[0], HELD[-1]], "pass_mark": PASS, "counties": len(names), "joins": {}}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        spread = np.nanstd(m[:, usual], axis=1)
        raw_gap = np.nanmean((s - m)[:, learn])
        out["aqua_from_terra_share"] = nasa_against_nasa(m, spread, days, learn, held)
        out["sentinel3_minus_modis_before_joining"] = round(float(raw_gap), 3)
        # two looks added after the result: is there a step between the years, and what would learning from 2022 and 2023 alone have given?
        out["minus_modis_by_year"] = {str(v): round(float(np.nanmean((s - m)[:, years.index(v)])), 3) for v in (*LEARN, *HELD)}
        late, _ = join(m, s, region, np.array([y in (2022, 2023) for y in years]), "one_offset")
        out["learned_from_2022_and_2023_only"] = {"join": "one_offset", "england_share": round(float(np.nanmean(np.abs((late - m)[:, held])) / np.nanmean(spread)), 2)}
        # and if only the years since 2024 are used, each one joined by the other two?
        gaps = [np.abs(join(m, s, region, np.array([y in HELD and y != v for y in years]), "one_offset")[0] - m)[:, years.index(v)] for v in HELD]
        out["each_year_since_2024_from_the_other_two"] = {"join": "one_offset", "england_share": round(float(np.nanmean(np.stack(gaps)) / np.nanmean(spread)), 2),
                                                          "worst_region_share": round(max(float(np.nanmean(np.stack(gaps)[:, region == r]) / np.nanmean(spread[region == r])) for r in np.unique(region)), 2)}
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
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=["table", "test"])
    ap.add_argument("--raw", type=Path)
    a = ap.parse_args()
    table(a.raw.resolve()) if a.what == "table" else main()
