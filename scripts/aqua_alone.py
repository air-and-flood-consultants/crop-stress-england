"""What the tool loses with Aqua alone, now that Terra has stopped: writes results/aqua_alone.json.

    python scripts/aqua_alone.py fields
    python scripts/aqua_alone.py harvest     about six minutes; also writes data/outlook_aqua.csv.gz, which the tool reads
    python scripts/aqua_alone.py why
    python scripts/aqua_alone.py regions     after harvest; takes seconds

Terra's pictures start on days 49, 65, 81 ... of the year and Aqua's on days 57, 73, 89 ..., so either can be left out by date. The rules
were written in docs/METHOD.md before this was run.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from crop_stress import tables  # noqa: E402
from crop_stress.model import FORECAST, is_terra, forecast, rank  # noqa: E402
from crop_stress.tool import _verdict, _words  # noqa: E402
from evaluate import FIRST_TEST, OTHERS, Trees, load, methods  # noqa: E402

FIRST_AQUA = 2003  # Aqua's pictures begin in July 2002
LEAST_HECTARES = 5000  # as in the tool's ranking of counties
SEEDS = 5
OUT = ROOT / "results/aqua_alone.json"
TERMS = ["among the greenest tenth of years", "greener than usual", "about usual", "browner than usual", "among the brownest tenth of years"]


def remember(weather):
    """The same weather is asked for hundreds of times: look each sum up once."""
    kept = {}

    def ask(months, what="rainfall"):
        k = tuple(months), what
        if k not in kept:
            kept[k] = weather(*k)
        return kept[k]

    return ask


def term(browner, of):
    """The words the tool uses, as a step from 0 to 4. The very greenest and brownest on record count with their tenth."""
    w = _words(browner, of)
    return 0 if w.startswith("the greenest") else 4 if w.startswith("the brownest") else TERMS.index(w)


def compare(v, i, j):
    """Years greener than year ``i`` on date ``j``, and years compared."""
    others = np.delete(v[:, j], i)
    others = others[np.isfinite(others)]
    return (int((others > v[i, j]).sum()), len(others)) if np.isfinite(v[i, j]) and len(others) >= 10 else None


def summary(gap):
    gap = np.abs(np.asarray(gap, float))
    return {"answers": len(gap), "average": round(float(gap.mean()), 1), "middle": round(float(np.median(gap)), 1), "one_in_ten_over": round(float(np.percentile(gap, 90)), 1)}


def words_change(v, years, days):
    """How often the words change without Terra, for places in ``v`` (year x date x place): the same count as for the counties, for squares or regions."""
    others = np.isfinite(v).sum(axis=0) - np.isfinite(v)
    step = np.where(np.isfinite(v) & (others >= 10), np.digitize(np.nan_to_num(rank(v, axis=0)), [0.1, 0.3, 0.7, 0.9]), -9)
    late = [i for i, y in enumerate(years) if y >= FIRST_AQUA]
    gap = []
    for d in days:
        if is_terra(d) and d - 8 in days:
            now, then = step[late, days.index(d)], step[late, days.index(d - 8)]
            gap.append(np.abs(now - then)[(now >= 0) & (then >= 0)])
    gap = np.concatenate(gap)
    return {"answers": len(gap), "words_change_pct": round(float(100 * (gap > 0).mean()), 1), "words_change_by_two_or_more_pct": round(float(100 * (gap > 1).mean()), 1)}


def fields():
    s, a = tables.squares(), tables.about()
    years, days, land = [int(y) for y in s["years"]], [int(d) for d in s["days"]], s["arable"].astype(float)
    brown = rank(s["ndvi"], axis=0)
    counties = [(c, n) for c, n in enumerate(a["counties"]) if land[s["county"] == c].sum() * 5.3665 >= LEAST_HECTARES]

    def share(i, j, k):
        b = brown[i, j, k]
        ok = np.isfinite(b)
        return 100 * land[k][ok & (b >= 0.9)].sum() / land[k][ok].sum() if ok.any() else np.nan

    rows = []
    for c, name in counties:
        v, k = tables.areas()["county", name], np.flatnonzero(s["county"] == c)
        for i, year in enumerate(years):
            if year < FIRST_AQUA:
                continue
            for j, day in enumerate(days):
                if not is_terra(day) or day - 8 not in days:
                    continue
                now, then = compare(v, i, j), compare(v, i, days.index(day - 8))
                after = compare(v, i, days.index(day + 8)) if day + 8 in days else None
                if now and then:
                    rows.append((year, day, 100 * now[0] / now[1], 100 * then[0] / then[1], term(*now), term(*then), share(i, j, k), share(i, days.index(day - 8), k), 100 * after[0] / after[1] if after else np.nan))
    d = np.array(rows, float)
    steps = np.abs(d[:, 4] - d[:, 5])
    both_ways = np.isfinite(d[:, 8])

    # how often there is an answer at all, over every square, year and day of the season; the second half of Aqua's 16 days had a newer Terra picture
    seen = np.isfinite(s["ndvi"])
    newer = [(days.index(q), days.index(q - 8)) for q in days if is_terra(q) and q - 8 in days]
    own = [(days.index(q), days.index(q - 8)) for q in days if not is_terra(q)]
    late = [i for i, y in enumerate(years) if y >= FIRST_AQUA and not (y == 2025)]  # the 2025 pictures stop at the end of June
    w = lambda x: float((x * land).sum() / (x.size / len(land) * land.sum()))  # noqa: E731
    with_both = np.mean([w(seen[late][:, a] | seen[late][:, b]) for a, b in newer + own])
    alone = np.mean([w(seen[late][:, b]) for _, b in newer] + [w(seen[late][:, a]) for a, _ in own])

    england = lambda i, j: round(share(i, j, np.arange(len(land))), 1)  # noqa: E731
    last = years.index(2026)
    gap = [abs(england(i, days.index(q)) - england(i, days.index(q - 8))) for i in range(years.index(FIRST_AQUA), len(years)) for q in days if is_terra(q) and q - 8 in days and seen[i, days.index(q)].any() and seen[i, days.index(q - 8)].any()]

    # has Aqua slipped since its orbit was let go in December 2021? Its departure on each date against the Terra pictures on either side
    region = np.stack([v for (level, _), v in sorted(tables.areas().items()) if level == "region"])
    use = [i for i, y in enumerate(years) if FIRST_AQUA <= y <= 2021]
    dep = region - np.nanmean(region[:, use], axis=1, keepdims=True)
    mid = [days.index(q) for q in days if not is_terra(q) and q - 8 in days and q + 8 in days]
    slip = np.nanmean(np.stack([dep[:, :, j] - (dep[:, :, j - 1] + dep[:, :, j + 1]) / 2 for j in mid], axis=-1), axis=(0, 2))
    spread = float(np.nanstd(dep[:, use][:, :, mid]))
    again = words_change(np.stack([tables.areas()["county", n] for _, n in counties], axis=-1), years, days)
    assert again["answers"] == len(d) and again["words_change_pct"] == round(float(100 * (steps > 0).mean()), 1), "the two ways of counting changed words disagree"
    return {
        "counties": len(counties), "years": [FIRST_AQUA, years[-1]],
        # of the days of the season that Aqua covers, those whose newest picture was Aqua's anyway
        "days_with_the_same_picture_pct": round(100 * float(np.mean([not is_terra(max(q for q in days if q <= n)) for n in range(min(q for q in days if not is_terra(q)), max(q for q in days if not is_terra(q)) + 16)]))),
        "from_one_aqua_picture_to_the_next_points": summary((d[:, 3] - d[:, 8])[both_ways]),
        "browner_than_moves_points": summary(d[:, 2] - d[:, 3]),
        "browner_than_moves_points_same_answers_next_aqua": {"back": summary((d[:, 2] - d[:, 3])[both_ways]), "on": summary((d[:, 2] - d[:, 8])[both_ways])},
        "brownest_tenth_moves_points": summary((d[:, 6] - d[:, 7])[np.isfinite(d[:, 6] - d[:, 7])]),
        "brownest_tenth_moves_over_20_points_pct": round(float(100 * np.nanmean(np.abs(d[:, 6] - d[:, 7]) > 20)), 1),
        "average_move_up_points": round(float((d[:, 3] - d[:, 2]).mean()), 1),
        "words_change_pct": round(float(100 * (steps > 0).mean()), 1), "words_change_by_two_or_more_pct": round(float(100 * (steps > 1).mean()), 1),
        "squares": words_change(s["ndvi"], years, days), "regions": words_change(np.moveaxis(region, 0, -1), years, days),
        "by_date": {str(int(q)): {"browner_than": summary((d[:, 2] - d[:, 3])[d[:, 1] == q])["average"], "words_change_pct": round(float(100 * (steps[d[:, 1] == q] > 0).mean()), 1)} for q in np.unique(d[:, 1])},
        "england_brownest_tenth": {"moves_points_average": round(float(np.mean(gap)), 1), "moves_points_most": round(float(max(gap)), 1),
                                   "2026": {str(q): england(last, days.index(q)) for q in days if 137 <= q <= 177}},
        "land_with_an_answer_pct": {"both": round(100 * float(with_both), 1), "aqua_alone": round(100 * float(alone), 1)},
        "aqua_against_terra_by_year": {str(y): round(float(slip[i]), 4) for i, y in enumerate(years) if np.isfinite(slip[i])},
        "year_to_year_spread_of_regions": round(spread, 4),
    }


def harvest(why=False):
    names, years, days, green, target, weather = load()
    weather = remember(weather)
    terra = np.array([is_terra(d) for d in days])
    aqua = green.copy()
    aqua[:, :, terra] = np.nan
    harvested = np.isfinite(target["wheat"]).any(axis=0)  # the newest year may have pictures but no harvest yet
    tested = [int(q) for q in years[harvested] if q >= FIRST_TEST]
    published = json.loads((ROOT / "results/metrics.json").read_text())["crops"]
    alone = []  # every forecast as Aqua alone would have made it, for the tool

    def run(crop, when, way, make, seed=None):
        t, p, normal = target[crop], np.full((len(names), len(tested)), np.nan), np.full((len(names), len(tested)), np.nan)

        class Model(make):
            def fit(self, x, y, year):
                self.m = self.make()
                if seed is not None:
                    self.m.set_params(random_state=seed)
                self.m.fit(x, y)
                return self

        for n, q in enumerate(tested):
            g = green.copy() if way != "aqua_every_year" else aqua.copy()
            if way in ("as_2027", "aqua_every_year"):
                g[:, years == q] = aqua[:, years == q]
            x = methods(g, days, weather, when)[1]["boosted_trees"][0]
            blind = ~np.isfinite(g[:, :, np.array(days) < 137]).any(axis=(0, 2))  # years without a single spring picture teach nothing
            if way == "both_from_2003":
                blind = blind | (years < FIRST_AQUA)

            def seen(use, x=x, blind=blind):
                v = x(use & ~blind).copy()
                v[:, blind] = np.nan
                return v

            p[:, n], normal[:, n] = forecast(seen, t, years, q, Model)
        return p, normal

    out = {}
    for crop, dates in FORECAST.items():
        t = target[crop][:, np.isin(years, tested)]
        ok = np.isfinite(t)
        if why:  # added after the first results: how much of the loss comes from 2000 to 2002 teaching nothing, with both satellites kept?
            out[crop] = {when: round(float(np.abs(run(crop, when, "both_from_2003", Trees)[0] - t)[ok].mean()), 3) for when in dates}
            continue
        by_year = lambda p: np.array([np.abs(p - t)[:, n][ok[:, n]].mean() for n in range(len(tested))])  # noqa: E731
        draws = np.random.default_rng(0).integers(0, len(tested), (5000, len(tested)))
        out[crop] = {}
        for when in dates:
            row, base, first = {"regions": {r: {} for r in names}}, None, None
            for way in ("both", "as_2027", "aqua_every_year"):
                p, normal = run(crop, when, way, Trees)
                e, base = by_year(p), by_year(normal)
                first = e if way == "both" else first
                r = {"typical_error": round(float(np.abs(p - t)[ok].mean()), 3), "gain": round(float(1 - e.mean() / base.mean()), 3),
                     "gain_90pct": np.round(np.percentile(1 - e[draws].mean(axis=1) / base[draws].mean(axis=1), [5, 95]), 3).tolist(), "years_better": int((e < base).sum())}
                if way == "both" and (r["typical_error"] != published[crop][when]["boosted_trees"]["typical_error"]):
                    print("   NOT the published error:", crop, when, r["typical_error"], published[crop][when]["boosted_trees"]["typical_error"])
                if way != "both":
                    r["error_change_90pct"] = np.round(np.percentile((e - first)[draws].mean(axis=1), [5, 95]), 3).tolist()
                    r["forecast_moves_t_per_ha"] = round(float(np.abs(p - kept)[ok].mean()), 3)
                else:
                    kept = p
                if way == "as_2027":
                    r["other_tree_methods"] = {k: round(float(1 - by_year(run(crop, when, way, m)[0]).mean() / base.mean()), 3) for k, m in OTHERS.items()}
                    move, side = np.abs(p - kept)[ok], ((p > normal) != (kept > normal))[ok]
                    r["single_forecasts"] = {"forecasts": len(move), "one_in_ten_moves_over": round(float(np.percentile(move, 90)), 2), "most": round(float(move.max()), 2), "other_side_of_the_average_pct": round(100 * float(side.mean()), 1)}
                    alone += [(crop, name, q, when, p[i, n]) for i, name in enumerate(names) for n, q in enumerate(tested)]
                others = [run(crop, when, way, Trees, s)[0] for s in range(1, SEEDS + 1)]
                seeds = [float(np.abs(o - t)[ok].mean()) for o in others]
                r["typical_error_other_seeds"] = [round(min(seeds), 3), round(max(seeds), 3)]
                if way != "aqua_every_year":  # region by region, with the words the tool uses
                    for i, name in enumerate(names):
                        k, usual = ok[i], np.abs(normal - t)[i][ok[i]]
                        of = lambda p, i=i, k=k: np.abs(p - t)[i][k]  # noqa: E731
                        row["regions"][name][way] = {
                            "typical_error": round(float(of(p).mean()), 3), "average_error": round(float(usual.mean()), 3), "years_better": int((of(p) < usual).sum()), "years": int(k.sum()),
                            "verdict": _verdict(of(p), usual), "verdict_other_seeds": [_verdict(of(o), usual) for o in others],
                            "typical_error_other_seeds": [round(float(of(o).mean()), 3) for o in others],
                        }
                row[way] = r
                print(crop, when, way, r, flush=True)
            a = row["as_2027"]
            row["still_meets_the_rule"] = a["gain_90pct"][0] > 0 and min(a["other_tree_methods"].values()) > 0
            out[crop][when] = row
    if alone:
        pd.DataFrame(alone, columns=["crop", "region", "year", "known_by", "forecast"]).round(3).to_csv(ROOT / "data/outlook_aqua.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    return out


def regions(harvest):
    """How far the all-England result holds region by region, counted from the saved harvest test."""
    pairs = [(crop, when, name, v["both"], v["as_2027"]) for crop, dates in harvest.items() for when, h in dates.items() for name, v in h["regions"].items()]
    move = [round(abs(a["typical_error"] - b["typical_error"]), 3) for *_, a, b in pairs]
    flips = [(*p[:3], p[3]["verdict"], p[4]["verdict"]) for p in pairs if p[3]["verdict"] != p[4]["verdict"]]
    unsure = lambda v: len({v["verdict"], *v["verdict_other_seeds"]}) > 1  # noqa: E731
    for crop, when, name, a, b in pairs:
        print(f"{crop:<13}{when:<8}{name:<26}{a['typical_error']:.3f} {b['typical_error']:.3f} average {a['average_error']:.3f} | {a['years_better']} {b['years_better']} of {a['years']} | {a['verdict']} / {b['verdict']}{' | hangs on the seed' if unsure(a) or unsure(b) else ''}")
    seeds = [round(abs(x - y), 3) for *_, a, b in pairs for x, y in zip([a["typical_error"], *a["typical_error_other_seeds"]], [b["typical_error"], *b["typical_error_other_seeds"]])]
    return {
        "pairs": len(pairs), "error_moves_over_0.01": sum(m > 0.01 for m in move), "error_moves_most": round(max(move), 3),
        "with_other_seeds": {"cases": len(seeds), "error_moves_over_0.01": sum(m > 0.01 for m in seeds), "error_moves_most": round(max(seeds), 3)},
        "verdict_changes": [dict(zip(("crop", "known_by", "region", "both", "as_2027"), f)) for f in flips],
        "verdict_hangs_on_the_seed": {"both": sum(unsure(a) for *_, a, b in pairs), "as_2027": sum(unsure(b) for *_, a, b in pairs)},
        "better_than_the_average": {"both": sum(a["verdict"] == "better than" for *_, a, b in pairs), "as_2027": sum(b["verdict"] == "better than" for *_, a, b in pairs)},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=["fields", "harvest", "why", "regions"])
    a = ap.parse_args()
    have = json.loads(OUT.read_text()) if OUT.exists() else {}
    got = fields() if a.what == "fields" else regions(have["harvest"]) if a.what == "regions" else harvest(why=a.what == "why")
    have = json.loads(OUT.read_text()) if OUT.exists() else {}  # another part may have finished in the meantime
    OUT.write_text(json.dumps(dict(sorted((have | {a.what: got}).items())), indent=1) + "\n")
    if a.what != "harvest":
        print(json.dumps(got, indent=1))
