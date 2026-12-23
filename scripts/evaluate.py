"""Test the harvest forecast the way it would have been used, then write the tables the tool reads.

    python scripts/evaluate.py

For every harvest from 2010 to the latest, each method sees only earlier harvests, and only the pictures and weather in hand on the date of
the forecast. Regions in the same year share their weather, so the real number of tests is the number of years, not of harvests.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import roc_auc_score
from xgboost import XGBRegressor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from crop_stress.model import CROPS, FORECAST, KNOWN_BY, PARTS, POOR, REGIONS, Line, blocks, forecast, rank  # noqa: E402

DATA, FIRST_TEST, WARM_UP = ROOT / "data", 2010, 2005
STARTS = range(2003, 2009)  # other first years for judging the methods, to see how much the choice of 2005 matters
USED = "boosted_trees"
"""The method behind the published forecasts. It was picked after seeing this table: see ``picked_on_earlier_years`` for what that is worth."""


class Trees:
    make = staticmethod(lambda: XGBRegressor(
            n_estimators=150, max_depth=3, learning_rate=0.05, subsample=0.7, colsample_bytree=0.7, min_child_weight=5, n_jobs=4, random_state=0
    ))

    def fit(self, x, t, year):
        self.m = self.make().fit(x, t)
        return self

    def predict(self, x):
        return self.m.predict(x)


class Plain(Trees):
    make = staticmethod(lambda: XGBRegressor(n_jobs=4, random_state=0))


class Boosted(Trees):
    make = staticmethod(lambda: GradientBoostingRegressor(random_state=0))


class Forest(Trees):
    make = staticmethod(lambda: RandomForestRegressor(300, min_samples_leaf=3, random_state=0, n_jobs=4))


OTHERS = {"XGBoost as it comes": Plain, "scikit-learn gradient boosting as it comes": Boosted, "random forest": Forest}


def load():
    g = pd.read_csv(DATA / "greenness_by_area.csv.gz").query("level == 'region'")
    y = pd.read_csv(DATA / "yields.csv")
    w = pd.read_csv(DATA / "weather.csv").set_index(["district", "year", "month"])
    names, years, days = list(REGIONS), sorted(g.year.unique()), sorted(g.day.unique())
    green = np.stack([g[g.name == r].pivot_table(index="year", columns="day", values="ndvi").reindex(index=years, columns=days).to_numpy() for r in names])
    target = {c: np.stack([y[(y.crop == c) & (y.region == r)].set_index("year")["yield"].reindex(years).to_numpy() for r in names]) for c in CROPS}

    def weather(months, what="rainfall"):
        """Total over the months, region x year. October to December count towards the next harvest. Missing months give no value."""
        s = w[what]
        return np.array([[sum(s.get((REGIONS[r]["weather"], q - (m > 9), m), np.nan) for m in months) for q in years] for r in names], float)

    return names, np.array(years), days, green, target, weather


def methods(green, days, weather, when):
    """What each method may look at on that date."""
    month = KNOWN_BY[when][1]
    winter, spring = weather((10, 11, 12, 1, 2)), weather(range(3, month + 1))
    rain = np.stack([winter / 400, spring / 200, (spring / 200) ** 2], axis=-1)  # a dry and a wet spring can both do harm
    warmth = np.stack([weather((m,), "tmax") for m in range(3, month + 1)], axis=-1)

    def fields(use):
        return blocks(green, days, when, use)

    def everything(use):
        return np.concatenate([fields(use), rain, warmth], axis=-1)

    return spring, {"average": (fields, None), "rain": (lambda use: rain, Line), "greenness": (fields, Line), "greenness_and_weather": (everything, Line), "boosted_trees": (everything, Trees)}


def in_hand(green, days, weather, when):
    """Years for which the pictures and weather of that date have arrived."""
    n, month = KNOWN_BY[when]
    first, last = list(PARTS.values())[n - 1]
    pictures = np.isfinite(green[:, :, [i for i, d in enumerate(days) if first <= d <= last]]).any(axis=(0, 2))
    return pictures & np.isfinite(weather((month,))).all(axis=0)


def main():
    names, years, days, green, target, weather = load()
    harvested = np.isfinite(target["wheat"]).any(axis=0)  # the newest year may have pictures but no harvest yet
    tested, late = [int(q) for q in years[harvested] if q >= FIRST_TEST], years >= FIRST_TEST
    newest = int(np.flatnonzero(harvested)[-1])
    result = {"years": [int(years[0]), int(years[-1])], "tested_years": len(tested), "regions": len(names), "used": USED, "latest_harvest_year": int(years[newest]), "latest_harvest": {}, "crops": {}}
    outlook, skill = [], []
    for crop in CROPS:
        t, out = target[crop], {}
        ok = np.isfinite(t) & late
        for when in KNOWN_BY:
            spring, tries = methods(green, days, weather, when)
            here = in_hand(green, days, weather, when)
            got, normal = {}, np.full(t.shape, np.nan)
            for name, (x, m) in tries.items():
                got[name] = np.full(t.shape, np.nan)
                for q in years[(years >= min(STARTS)) & here]:
                    p, n = forecast(x, t, years, q, m)
                    got[name][:, years == q], normal[:, years == q] = p[:, None], n[:, None]
            five = np.full(t.shape, np.nan)
            for j in range(5, len(years)):
                five[:, j] = np.nanmean(t[:, j - 5 : j], axis=1)
            got["average_of_last_five"] = five
            # pick, for each year, the method that had been best in the years before it
            tried = np.isfinite(got["average"] - t).any(axis=0)
            miss = {k: np.where(tried, np.nansum(np.abs(v - t), axis=0) / np.maximum(np.isfinite(v - t).sum(axis=0), 1), np.nan) for k, v in got.items() if k != "average_of_last_five"}

            def pick_by_year(start):
                out = np.full(t.shape, np.nan)
                for j in np.flatnonzero(late):
                    past = (years >= start) & (np.arange(len(years)) < j)
                    out[:, j] = got[min(miss, key=lambda k: np.nanmean(miss[k][past]))][:, j]
                return out

            starts = {s: pick_by_year(s) for s in STARTS}
            got["picked_on_earlier_years"] = starts[WARM_UP]

            poor = t < (1 - POOR) * normal
            by_year = lambda p: np.array([np.abs(p - t)[:, years == q][ok[:, years == q]].mean() for q in tested])  # noqa: E731
            base, rng = by_year(got["average"]), np.random.default_rng(0)
            draws = rng.integers(0, len(base), (5000, len(base)))
            row = {"harvests": int(ok.sum()), "poor": int(poor[ok].sum())}
            for name, p in got.items():
                e = by_year(p)
                r = {"typical_error": round(float(np.abs(p - t)[ok].mean()), 3)}
                if name != "average":
                    r["gain"], r["years_better"] = round(float(1 - e.mean() / base.mean()), 3), int((e < base).sum())
                    r["gain_90pct"] = np.round(np.percentile(1 - e[draws].mean(axis=1) / base[draws].mean(axis=1), [5, 95]), 3).tolist()
                    r["tells_poor_from_rest"] = round(float(roc_auc_score(poor[ok], -(p / normal)[ok])), 2)
                row[name] = r
            gain = lambda p: round(float(1 - by_year(p).mean() / base.mean()), 3)  # noqa: E731
            row["picked_from_other_start_years"] = {str(s): gain(p) for s, p in starts.items()}
            if crop in FORECAST and when != "1 April":
                row["other_tree_methods"] = {}
                for name, m in OTHERS.items():
                    q2 = np.full(t.shape, np.nan)
                    for q in tested:
                        q2[:, years == q] = forecast(tries[USED][0], t, years, q, m)[0][:, None]
                    row["other_tree_methods"][name] = gain(q2)

            # range and chance of a poor harvest, from this method's own mistakes in earlier years
            p, chance, inside = got[USED], np.full(t.shape, np.nan), []
            for j in np.flatnonzero(late & here):
                past = (np.arange(len(years)) < j) & (years >= WARM_UP)
                e = ((t - p) / normal)[:, past]
                e = e[np.isfinite(e)]
                lo, hi = np.quantile(e, [0.1, 0.9])
                chance[:, j] = [(f + e < 1 - POOR).mean() for f in p[:, j] / normal[:, j]]
                low, high = p[:, j] + lo * normal[:, j], p[:, j] + hi * normal[:, j]
                inside += [low[i] <= t[i, j] <= high[i] for i in range(len(names)) if np.isfinite(t[i, j])]
                if when in FORECAST.get(crop, ()):
                    outlook += [(crop, r, int(years[j]), when, normal[i, j], p[i, j], low[i], high[i], chance[i, j], t[i, j]) for i, r in enumerate(names)]
            row["in_80pct_range"] = round(float(np.mean(inside)), 2)
            band = np.digitize(chance[ok], [0.15, 0.35])
            row["chance_of_poor"] = [
                {"said": round(float(chance[ok][band == b].mean()), 2), "happened": round(float(poor[ok][band == b].mean()), 2), "harvests": int((band == b).sum())}
                for b in range(3) if (band == b).any()
            ]
            out[when] = row
            if when in FORECAST.get(crop, ()):
                skill.append((crop, when, row[USED]["typical_error"], row["average"]["typical_error"], row[USED]["years_better"], len(tested)))
                k = np.isfinite(t[:, newest])
                result["latest_harvest"].setdefault(crop, {"actual_pct_of_usual": round(float(100 * np.mean((t / normal)[k, newest])), 1)})[f"forecast_{when.replace(' ', '_')}_pct"] = round(float(100 * np.mean((p / normal)[k, newest])), 1)
        # a rain gauge as the alarm: is a dry March, a dry March to May or a dry March to June followed by a poor harvest?
        before = lambda v: np.stack([np.nanmean(v[:, years < q], axis=1) if (years < q).any() else np.full(len(names), np.nan) for q in years], axis=1)  # noqa: E731
        alarms = {label: weather(months) for label, months in {"March": (3,), "March to May": (3, 4, 5), "March to June": (3, 4, 5, 6)}.items()}
        out["dry_spell_alarm"] = {k: round(float(roc_auc_score(poor[ok], -(v / before(v))[ok])), 2) for k, v in alarms.items()}
        result["crops"][crop] = out
    table = pd.DataFrame(outlook, columns=["crop", "region", "year", "known_by", "normal", "forecast", "low", "high", "chance_poor", "actual"])
    table.round(3).to_csv(DATA / "outlook.csv.gz", index=False)
    pd.DataFrame(skill, columns=["crop", "known_by", "typical_error", "average_error", "years_better", "years"]).to_csv(DATA / "skill.csv", index=False)

    # did a dry spring mean brown fields, and did either mean a poor harvest?
    all_years = np.ones(len(years), bool)
    june = blocks(green, days, "1 July", all_years)[..., 3]
    dry, soaked = weather((3, 4, 5)), weather((10, 11, 12, 1, 2))
    pc = lambda v: 100 * v / np.nanmean(v, axis=1, keepdims=True)  # noqa: E731
    d = pd.DataFrame({"greenness": 100 * june.mean(axis=0), "winter_rain_pct": pc(soaked).mean(axis=0), "spring_rain_pct": pc(dry).mean(axis=0)}, index=years)
    whole = d.notna().all(axis=1).to_numpy()
    for crop in CROPS:
        d[crop.replace(" ", "_") + "_pct"] = pd.DataFrame(pc(target[crop])).mean().to_numpy()
    d = d[whole]
    pick = lambda f: [{"year": int(q), **{k: round(float(v), 1) for k, v in r.items()}} for q, r in f.iterrows()]  # noqa: E731
    result["brownest_early_summers"] = pick(d.sort_values("greenness").head(6))
    result["driest_springs"] = pick(d.sort_values("spring_rain_pct").head(6))
    rng, link = np.random.default_rng(0), {}
    for name, rain in (("winter_before", d.winter_rain_pct), ("spring", d.spring_rain_pct)):  # each year counts once: the regions share their weather
        r = np.corrcoef(d.greenness, rain)[0, 1]
        by_luck = np.mean([abs(np.corrcoef(d.greenness, rng.permutation(rain))[0, 1]) >= abs(r) for _ in range(10_000)])
        ranked = spearmanr(d.greenness, rain)
        link[name] = {"correlation": round(float(r), 2), "chance_by_luck": round(float(by_luck), 3), "ranked": round(float(ranked.statistic), 2), "ranked_chance_by_luck": round(float(ranked.pvalue), 2)}
    wet = d.winter_rain_pct > 105
    six = d.sort_values("greenness").index[:6]
    link |= {"years": len(d), "winters_over_105pct": int(wet.sum()), "springs_under_80pct": int((d.spring_rain_pct < 80).sum())}
    link["six_brownest"] = {"after_wet_winter": int(wet[six].sum()), "after_dry_spring": int((d.spring_rain_pct < 80)[six].sum()), "both": int((wet & (d.spring_rain_pct < 80))[six].sum())}
    result["early_summer_greenness_and_rain"] = link
    parched = d.spring_rain_pct < 80
    result["springs_under_80pct_rain"] = {"years": [int(q) for q in d.index[parched]]} | {
        crop: {"yield_pct": round(float(d[f"{crop.replace(' ', '_')}_pct"][parched].mean()), 1), "other_years": round(float(d[f"{crop.replace(' ', '_')}_pct"][~parched].mean()), 1)} for crop in FORECAST
    }

    # share of arable land in its brownest tenth of years, date by date
    z = np.load(DATA / "greenness.npz")
    v = np.where(z["ndvi1000"] == -9999, np.nan, z["ndvi1000"] / 1000)
    brown, a = rank(v, axis=0), z["arable"]
    seen = np.isfinite(brown)
    land = (seen * a).sum(axis=2)
    share = np.where(land > 0.5 * a.sum(), ((brown >= 0.9) * a).sum(axis=2) / np.maximum(land, 1), np.nan)
    pd.DataFrame(np.round(share, 3), index=z["years"], columns=z["days"]).rename_axis("year").to_csv(DATA / "brown_share.csv")
    result["squares"] = int(v.shape[2])
    result["latest_year_brown_share"] = {int(k): round(float(s), 2) for k, s in zip(z["days"], share[-1]) if np.isfinite(s)}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/metrics.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


if __name__ == "__main__":
    m = main()
    for crop, o in m["crops"].items():
        print("==", crop, o["dry_spell_alarm"])
        for when, row in o.items():
            if when not in KNOWN_BY:
                continue
            print("     ", row["picked_from_other_start_years"], row.get("other_tree_methods"))
            print("  ", when, f"avg {row['average']['typical_error']} poor {row['poor']}/{row['harvests']} |", " | ".join(f"{k[:12]} {v['typical_error']} {v.get('gain_90pct')} {v['years_better']}y {v['tells_poor_from_rest']}" for k, v in row.items() if isinstance(v, dict) and "gain" in v), "| range", row["in_80pct_range"], [tuple(c.values()) for c in row["chance_of_poor"]])
    print(json.dumps({k: v for k, v in m.items() if k != "crops"}))
