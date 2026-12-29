import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crop_stress import cli, tables, tool
from crop_stress.model import CROPS, FORECAST, KNOWN_BY, PARTS, REGIONS, Line, blocks, forecast, is_terra, rank

ROOT = Path(__file__).resolve().parents[1]
METRICS = json.loads((ROOT / "results/metrics.json").read_text())
AQUA, SENTINEL = (json.loads((ROOT / f"results/{f}.json").read_text()) for f in ("aqua_alone", "sentinel3"))
SHARE = pd.read_csv(ROOT / "data/brown_share.csv", index_col="year")


# the tables


def test_no_square_holds_more_farmland_than_its_own_size():
    assert tables.squares()["arable"].max() * 5.3665 <= 2500 * 1.05


def test_the_tables_cover_every_year_and_region():
    s = tables.squares()
    assert list(s["years"]) == list(range(METRICS["years"][0], METRICS["years"][1] + 1)) and METRICS["years"][0] == 2000 and np.isfinite(s["ndvi"][3:-1]).mean() > 0.9
    assert {n for level, n in tables.areas() if level == "region"} >= set(REGIONS)


def test_values_are_possible():
    v = tables.squares()["ndvi"]
    assert np.nanmin(v) > 0 and np.nanmax(v) < 1


# the model


def test_rank_counts_the_greener_years():
    r = rank(np.array([[0.9], [0.5], [0.7], [np.nan]]))
    assert r[0, 0] == 0 and r[1, 0] == 1 and r[2, 0] == 0.5 and np.isnan(r[3, 0])


def _toy(years=20, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(8, years, 2))
    return x, 8 + 0.6 * x[..., 0] + rng.normal(0, 0.1, (8, years)), np.arange(2000, 2000 + years)


def test_a_forecast_never_uses_later_harvests():
    x, t, years = _toy()
    a, n = forecast(lambda use: x, t, years, 2012)
    t2 = t.copy()
    t2[:, years >= 2012] = 99
    b, n2 = forecast(lambda use: x, t2, years, 2012)
    assert np.allclose(a, b) and np.allclose(n, n2)


def test_a_forecast_finds_a_real_link_and_ignores_noise():
    x, t, years = _toy()
    p, normal = forecast(lambda use: x, t, years, 2019, Line)
    assert np.abs(p - t[:, -1]).mean() < 0.5 * np.abs(normal - t[:, -1]).mean()


def test_pictures_after_the_date_are_never_used():
    days = np.arange(49, 210, 8)
    green = np.random.default_rng(1).uniform(0.3, 0.8, (8, 27, len(days)))
    use = np.arange(27) < 20
    for when, (n, _) in KNOWN_BY.items():
        last = list(PARTS.values())[n - 1][1]
        changed = green.copy()
        changed[:, :, days > last] = 0
        assert np.allclose(blocks(green, days, when, use), blocks(changed, days, when, use))
        # a 16-day picture that starts on this day must be over before the date of the forecast
        month = {"April": 91, "May": 121, "June": 152, "July": 182}[when.split()[1]]
        assert last + 15 < month


# the tool


def test_a_postcode_a_county_and_coordinates_agree():
    a = tool.fields("IP14 4BA", "2026-06-15")
    assert a["county"] == "Suffolk" and a["region"] == "East of England"
    e, n = (int(v) for v in re.findall(r"\d{5,}", a["place"]))
    assert tool.fields(f"{e} {n}", "2026-06-15")["greenness"] == a["greenness"]
    assert tool.fields("52.2 0.12")["county"] == "Cambridgeshire"
    assert tool.fields("suffolk")["place"] == "Suffolk"


def test_the_picture_covers_the_date_asked_for():
    assert tool.fields("Lincolnshire", "2020-05-20")["pictures"].endswith("May 2020")
    assert tool.fields("Lincolnshire", "2020-05-20")["browner_than_years"] >= 20


@pytest.mark.parametrize("where", ["Yorkshire", "Yorkshire and the Humber", "yorkshire & the humber"])
def test_ways_to_write_a_region(where):
    assert tool.fields(where)["place"] == "Yorkshire and The Humber"


@pytest.mark.parametrize("where, date", [("", None), ("Atlantis", None), ("G1 1AA", None), ("SW1A 1AA", None), ("0.12 52.2", None), ("48.85 2.35", None), ("Suffolk", "2026-12-01"), ("Suffolk", "1999-05-01"), ("Suffolk", "soon"), ("nan nan", None)])
def test_what_it_cannot_answer_it_refuses_in_words(where, date):
    with pytest.raises(tool.NotFound):
        tool.fields(where, date)


def test_brownest_is_sorted_and_matches_the_map():
    r = tool.brownest(top=20)
    v = [c["arable_in_brownest_tenth_pct"] for c in r["first"]]
    assert v == sorted(v, reverse=True) and len(v) == 20
    assert r["england_arable_in_brownest_tenth_pct"] in [round(100 * v) for v in METRICS["latest_year_brown_share"].values()]
    assert tool.brownest("2026-06-15")["england_arable_in_brownest_tenth_pct"] == round(100 * SHARE.loc[2026, str(tool.LAST_GREEN)])


def test_ripening_is_mentioned_from_mid_june_only():
    assert tool.RIPE in tool.fields("Kent", "2026-06-24")["note"] and tool.RIPE not in tool.fields("Kent", "2026-05-01")["note"]


def test_harvest_gives_a_range_and_how_good_it_is():
    r = tool.harvest("Suffolk", "wheat")
    lo, hi = r["likely_range_t_per_ha"]
    assert r["region"] == "East of England" and lo < r["forecast_t_per_ha"] < hi and r["actual_t_per_ha"] == 6.9
    k = r["how_good_is_this"]
    assert k["all_england"]["typical_error_t_per_ha"] < k["all_england"]["error_of_just_using_the_average"]


def test_a_region_gets_its_own_record():
    d = tables.outlook()
    seen = set()
    for crop, dates in FORECAST.items():
        for when in dates:
            for region in REGIONS:
                k = tool.harvest(region, crop, when, METRICS["latest_harvest_year"])["how_good_is_this"]
                g = d[(d.crop == crop) & (d.region == region) & (d.known_by == when)].dropna(subset=["actual"])
                ours, usual = (g.forecast - g.actual).abs(), (g.normal - g.actual).abs()
                assert k["typical_error_t_per_ha"] == round(ours.mean(), 2) and k["years_it_beat_the_average"] == f"{(ours < usual).sum()} of {len(g)}"
                assert k["in_this_region"].startswith("better") == (ours.mean() < 0.95 * usual.mean())
                seen.add(k["in_this_region"].split()[0])
    assert len(seen) > 1  # it does not say better everywhere


def test_places_outside_england_are_told_so():
    for where in ("52.66 -3.147", "53.05 -2.99", "55.6 -2.43"):  # Welshpool, Wrexham, Kelso
        r = tool.fields(where)
        assert "outside England" in r.get("moved", "") or "Wales or Scotland" in r.get("border", "")
        h = tool.harvest(where, "wheat")
        assert {k: v for k, v in h.items() if k in ("moved", "border")} == {k: v for k, v in r.items() if k in ("moved", "border")}
    assert "Wales or Scotland" in tool.fields("55.65 -2.25")["border"]  # Coldstream
    assert "border" not in tool.fields("52.2 0.12")


@pytest.mark.parametrize("said, name", [("Herefordshire", "Herefordshire, County of"), ("Hull", "Kingston upon Hull, City of"), ("Bristol", None), ("Humber", "Yorkshire and The Humber")])
def test_everyday_names(said, name):
    if name:
        assert tool.fields(said)["place"] == name
    else:
        with pytest.raises(tool.NotFound, match="too little arable land"):
            tool.fields(said)


@pytest.mark.parametrize("args", [("Suffolk", "spring barley"), ("Suffolk", "winter barley"), ("Suffolk", "maize"), ("Suffolk", "wheat", "1 April"), ("Suffolk", "wheat", "1 May"), ("Suffolk", "wheat", "1 July", 1998), ("London", "wheat")])
def test_no_forecast_where_the_test_showed_no_skill(args):
    with pytest.raises(tool.NotFound):
        tool.harvest(*args)


def test_every_answer_is_valid_json(capsys):
    for args in (["fields", "Kent"], ["fields", "IP14", "4BA"], ["brownest"], ["harvest", "Kent", "--crop", "oilseed rape"]):
        assert cli.main([*args, "--json"]) == 0
        json.loads(capsys.readouterr().out, parse_constant=lambda c: pytest.fail(c))
        assert cli.main(args) == 0 and not re.search(r"\bnan\b", capsys.readouterr().out)
    assert cli.main(["fields", "Atlantis"]) == 2


def test_mcp_server_answers():
    pytest.importorskip("mcp")
    from crop_stress import mcp_server

    assert mcp_server.field_greenness("Kent")["place"] == "Kent"
    with pytest.raises(Exception, match="barley"):
        mcp_server.harvest_forecast("Kent", "spring barley")


# after Terra


@pytest.fixture
def next_year(monkeypatch):
    """The tables as they will look in 2027: one more year, a copy of 2026 with Aqua's pictures only."""
    s, areas = tables.squares(), tables.areas()
    aqua = ~is_terra(s["days"])
    more = lambda v: np.concatenate([v, np.where(aqua.reshape(-1, *[1] * (v.ndim - 2)), v[-1], np.nan)[None]])  # noqa: E731
    new = s | {"years": np.append(s["years"], 2027), "ndvi": more(s["ndvi"])}
    new_areas = {k: more(v) for k, v in areas.items()}
    monkeypatch.setattr(tables, "squares", lambda: new)
    monkeypatch.setattr(tables, "areas", lambda: new_areas)
    return new


def test_terra_and_aqua_are_told_apart_by_date():
    days = tables.squares()["days"]
    assert [int(d) for d in days if is_terra(d)] == [49, 65, 81, 97, 113, 129, 145, 161, 177, 193, 209]
    early = np.isfinite(tables.squares()["ndvi"][:2]).any(axis=(0, 2))  # Aqua was launched in 2002
    assert not early[~is_terra(days)].any()


def test_every_answer_says_there_are_fewer_pictures(capsys):
    for args in (["fields", "Kent"], ["brownest"], ["harvest", "Kent"]):
        assert cli.main(args) == 0
        assert "stopped on 1 December 2026" in capsys.readouterr().out
    with pytest.raises(tool.NotFound, match="every 16 days"):
        tool.fields("Kent", "2027-06-15")


def test_a_terra_answer_comes_with_the_one_aqua_would_have_given():
    r, before = tool.fields("Lincolnshire", "2026-06-15"), tool.fields("Lincolnshire", "2026-06-05")
    assert r["satellite"].startswith("Terra") and before["satellite"].startswith("Aqua") and "without_terra" not in before
    assert r["without_terra"] == {k: before[k] for k in r["without_terra"]}
    b = tool.brownest("2026-06-15")
    assert b["without_terra"]["england_arable_in_brownest_tenth_pct"] == tool.brownest("2026-06-05")["england_arable_in_brownest_tenth_pct"]


def test_next_year_works_with_aqua_alone(next_year, capsys):
    for date in (None, "2027-05-05", "2027-06-15", "2027-06-24"):
        r = tool.fields("Lincolnshire", date)
        assert r["pictures"].endswith("2027") and r["satellite"].startswith("Aqua") and "without_terra" not in r and r["of_other_years"] >= 20
        assert tool.brownest(date)["satellite"].startswith("Aqua")
        assert cli.main(["fields", "Lincolnshire", *(["--date", date] if date else [])]) == 0
    assert {s["satellite"] for s in tool.fields("Lincolnshire")["season"]} == {"Aqua"}


def _same(k, saved):
    """A record in an answer against the saved test: the table holds three decimals, so a rounded figure may differ by one in the last place."""
    return (
        abs(k["typical_error_t_per_ha"] - saved["typical_error"]) < 0.0061 and abs(k["error_of_just_using_the_average"] - saved["average_error"]) < 0.0061
        and k["years_it_beat_the_average"] == f"{saved['years_better']} of {saved['years']}" and k["in_this_region"] == f"{saved['verdict']} just using the average of earlier years"
    )


@pytest.mark.parametrize("region", list(REGIONS))
def test_a_harvest_answer_gives_the_regions_record_both_ways(region, capsys):
    for crop, dates in FORECAST.items():
        for when in dates:
            r, h = tool.harvest(region, crop, when, 2026), AQUA["harvest"][crop][when]
            assert _same(r["how_good_is_this"], h["regions"][region]["both"]) and _same(r["from_2027_with_aqua_alone"], h["regions"][region]["as_2027"]), (crop, when)
            for k, way in ((r["how_good_is_this"], "both"), (r["from_2027_with_aqua_alone"], "as_2027")):
                e = k["all_england"]
                assert abs(e["typical_error_t_per_ha"] - h[way]["typical_error"]) < 0.0061 and e["years_it_beat_the_average"] == f"{h[way]['years_better']} of 17"
            assert f"move by {h['as_2027']['forecast_moves_t_per_ha']:.2f} tonnes per hectare on average without Terra, and by {h['as_2027']['single_forecasts']['most']:.2f} at most" in r["fewer_pictures"]
            assert "Across all England the typical error stays within 0.01" in r["fewer_pictures"] and abs(h["as_2027"]["typical_error"] - h["both"]["typical_error"]) < 0.01
    assert cli.main(["harvest", region]) == 0
    assert "Here with Aqua alone, as from 2027:" in capsys.readouterr().out


def test_the_south_west_is_told_that_aqua_alone_is_no_better():
    r = tool.harvest("South West", "wheat", "1 July", 2026)
    assert r["how_good_is_this"]["in_this_region"].startswith("better than") and r["from_2027_with_aqua_alone"]["in_this_region"].startswith("no better than")
    assert r["forecast_t_per_ha"] == 7.2 and r["without_terra"]["forecast_t_per_ha"] == 7.5


def test_a_2027_forecast_comes_with_the_record_of_aqua_alone(monkeypatch, capsys):
    d = tables.outlook()
    new = pd.concat([d, d[d.year == 2026].assign(year=2027, actual=np.nan)], ignore_index=True)
    monkeypatch.setattr(tables, "outlook", lambda: new)
    now, then = tool.harvest("South West", "wheat", "1 July", 2027), tool.harvest("South West", "wheat", "1 July", 2026)
    assert now["harvest"] == 2027 and now["actual_t_per_ha"] is None and "without_terra" not in now
    assert now["how_good_is_this"] == then["from_2027_with_aqua_alone"] and now["until_2026_with_both_satellites"] == then["how_good_is_this"]
    assert cli.main(["harvest", "South West"]) == 0
    assert "Here with both satellites, as until 2026:" in capsys.readouterr().out


def test_the_page_opens_next_year_on_aquas_last_green_picture(next_year):
    pytest.importorskip("pyproj")
    sys.path.insert(0, str(ROOT / "scripts"))
    from make_map import opening

    days = [int(d) for d in next_year["days"]]
    assert opening(next_year["ndvi"], days) == (27, days.index(153))
    assert opening(next_year["ndvi"][:27], days) == (26, days.index(161))
    unfinished = next_year["ndvi"].copy()
    unfinished[27, np.array(days) > 120] = np.nan
    assert opening(unfinished, days) == (26, days.index(161))


# the words match the results


def _pct(v):
    return f"{100 * v:.0f}%"


def test_readme_numbers_come_from_the_results():
    text = " ".join((ROOT / "README.md").read_text().split())
    rain, crops, last = METRICS["early_summer_greenness_and_rain"], METRICS["crops"], METRICS["latest_harvest"]
    assert f"{_pct(SHARE.loc[2026, '161'])} of England's arable land was in its brownest tenth" in text
    assert f"the correlation is {rain['winter_before']['correlation']}, but only {rain['winter_before']['ranked']} when the years are simply ranked" in text
    words = ("none", "one", "two", "three", "four", "five", "six")
    six = rain["six_brownest"]
    said = f"{words[six['after_wet_winter']]} came after a wet winter, which can stop"
    assert said in text and said in tool.NOTE and f"{words[six['after_dry_spring']]} after a dry spring" in text and f"{words[six['after_dry_spring']]} after a dry spring" in tool.NOTE and six["both"] == 2
    assert f"between 25 May and 9 June it was {_pct(SHARE.loc[2026, '145'])}" in text
    for label, name in (("Average of the last five years", "average_of_last_five"), ("Average of all earlier years", "average"), ("Greenness alone", "greenness"), ("Greenness, rain and warmth, with boosted trees (used here)", "boosted_trees")):
        cells = [f"{crops[c][w][name]['typical_error']:.2f}" for c, w in (("wheat", "1 June"), ("wheat", "1 July"), ("oilseed rape", "1 May"), ("oilseed rape", "1 July"))]
        row = f"| {label} | " + " | ".join(cells) + " |"
        assert row in text.replace("**", ""), row
    w, r = crops["wheat"]["1 July"], crops["oilseed rape"]["1 July"]
    assert f"On 1 June it is {_pct(crops['wheat']['1 June']['picked_on_earlier_years']['gain'])} for wheat, and on 1 May only {_pct(crops['oilseed rape']['1 May']['picked_on_earlier_years']['gain'])} for rape" in text
    assert f"drops from {_pct(w['boosted_trees']['gain'])} to {_pct(w['picked_on_earlier_years']['gain'])} for wheat and from {_pct(r['boosted_trees']['gain'])} to {_pct(r['picked_on_earlier_years']['gain'])} for rape" in text
    assert f"(forecast {last['oilseed rape']['forecast_1_July_pct'] - 100:.0f}% above usual, actual {last['oilseed rape']['actual_pct_of_usual'] - 100:.0f}% above)" in text
    assert f"(forecast {last['wheat']['forecast_1_July_pct'] - 100:.0f}% above usual, actual {100 - last['wheat']['actual_pct_of_usual']:.0f}% below)" in text


def test_method_numbers_come_from_the_results():
    text = " ".join((ROOT / "docs/METHOD.md").read_text().split())
    for crop, label in (("wheat", "Wheat"), ("oilseed rape", "Oilseed rape")):
        for name in ("boosted_trees", "picked_on_earlier_years"):
            cells = []
            for when in ("1 May", "1 June", "1 July"):
                k = METRICS["crops"][crop][when][name]
                lo, hi = (f"{100 * v + 0:.0f}%".replace("-0%", "0%") for v in k["gain_90pct"])
                cells.append(f"{_pct(k['gain'])} ({lo} to {hi})")
            assert f"| {label}: gain, and 90% range | {' | '.join(cells)} |" in text, cells
        k, dry = METRICS["crops"][crop]["1 July"], METRICS["crops"][crop]["dry_spell_alarm"]
        assert f"| {label} | {k['boosted_trees']['tells_poor_from_rest']:.2f} | {dry['March to June']:.2f} | {dry['March to May']:.2f} | {dry['March']:.2f} |" in text
    for name in METRICS["crops"]["wheat"]["1 May"]["other_tree_methods"]:
        cells = [f"{100 * METRICS['crops'][c][w]['other_tree_methods'][name]:.0f}%" for c in ("wheat", "oilseed rape") for w in ("1 May", "1 June", "1 July")]
        assert f"| {name} | {' | '.join(cells)} |" in text, cells
    assert f"{METRICS['squares']:,} squares" in text


def test_the_words_on_aqua_alone_come_from_the_results():
    f, h = AQUA["fields"], AQUA["harvest"]
    readme, method = (" ".join((ROOT / p).read_text().split()) for p in ("README.md", "docs/METHOD.md"))
    june, land = f["england_brownest_tenth"]["2026"], f["land_with_an_answer_pct"]
    change = f"in {f['words_change_pct']:.0f}% of cases, by two steps or more in {f['words_change_by_two_or_more_pct']:.0f}%"
    assert f["days_with_the_same_picture_pct"] == 50 and change in tool.FEWER["county"]
    for level, one, k in (("square", "a 5 km square", f["squares"]), ("region", "a region", f["regions"])):
        two = f"{k['words_change_by_two_or_more_pct']}%"
        assert f"the words for {one} change in {k['words_change_pct']:.0f}% of cases, by two steps or more in {two}" in tool.FEWER[level]
        assert f"in {k['words_change_pct']}% of {k['answers']:,} answers for {'single 5 km squares' if level == 'square' else 'regions'}, by two steps or more in {two}" in method
    assert f"it is {f['squares']['words_change_pct']:.0f}% and {f['squares']['words_change_by_two_or_more_pct']}%" in readme
    assert tool.fields("IP14 4BA")["fewer_pictures"] == tool.FEWER["square"] and tool.fields("Kent")["fewer_pictures"] == tool.FEWER["county"] and tool.fields("South East")["fewer_pictures"] == tool.FEWER["region"]
    assert f"change in {f['words_change_pct']:.0f}% of cases" in readme and f"by two steps or more in {f['words_change_by_two_or_more_pct']:.0f}%" in readme
    assert f"{june['161']:.0f}% of England's arable land was in its brownest tenth on Terra's picture" in readme and f"Aqua's picture of 2 to 17 June gave {june['153']:.0f}%" in readme
    assert f"{land['aqua_alone']:.0f}% of the arable land has a clear picture from Aqua, against {land['both']:.0f}% from the two together" in readme
    assert f"was {june['153']:.0f}% on Aqua's picture of 2 to 17 June, {june['161']:.0f}% on Terra's of 10 to 25 June and {june['169']:.0f}% on Aqua's" in method
    b, e = f["browner_than_moves_points"], f["england_brownest_tenth"]
    for said in (
        f"Over {b['answers']:,} answers for {f['counties']} counties", f"on average | {b['average']} points of 100", f"one answer in ten | {b['one_in_ten_over']} points",
        f"brownest tenth moves by, on average | {f['brownest_tenth_moves_points']['average']} points", f"(at most) | {e['moves_points_average']} points ({e['moves_points_most']})",
        f"({f['average_move_up_points']} points)", f"just as far from Terra's ({f['browner_than_moves_points_same_answers_next_aqua']['on']['average']} points)",
        f"the figure moves by {f['from_one_aqua_picture_to_the_next_points']['average']} points", f"{land['both']}% of the arable land", f"With Aqua alone it is {land['aqua_alone']}%",
    ):
        assert said in method, said
    slip = {int(y): v for y, v in f["aqua_against_terra_by_year"].items() if int(y) >= 2003}
    before, since = ([v for y, v in slip.items() if (y >= 2022) == late] for late in (False, True))
    assert f"off by {min(before):.3f} to {max(before):.3f} a year up to 2021, and by {min(since):.3f} to {max(since):.3f} from 2022 to 2026" in method
    runs = [(c, w) for c in FORECAST for w in FORECAST[c]]
    for way, label in (("both", "Both satellites, as published"), ("as_2027", "As 2027 will be: Aqua alone in the forecast year"), ("aqua_every_year", "Aqua alone in every year")):
        assert f"| {label} | {' | '.join(format(h[c][w][way]['typical_error'], '.2f') for c, w in runs)} |" in method, way
        if way != "both":
            cells = [f"{_pct(h[c][w][way]['gain'])} ({' to '.join(_pct(v).replace('-0%', '0%') for v in h[c][w][way]['gain_90pct'])})" for c, w in runs]
            assert f"| Gain on the average, and 90% range | {' | '.join(cells)} |" in method, cells
    assert "errors are " + ", ".join(f"{AQUA['why'][c][w]:.2f}" for c, w in runs[:-1]) + f" and {AQUA['why'][runs[-1][0]][runs[-1][1]]:.2f}" in method
    # the published errors were found again, and with Aqua alone in the forecast year every forecast still earns its place
    for c, w in runs:
        r = h[c][w]
        assert r["both"]["typical_error"] == METRICS["crops"][c][w]["boosted_trees"]["typical_error"]
        assert abs(r["as_2027"]["typical_error"] - r["both"]["typical_error"]) <= 0.0045 and r["still_meets_the_rule"]
    # single forecasts and single regions move more than the average does
    one = [h[c][w]["as_2027"] | h[c][w]["as_2027"]["single_forecasts"] for c, w in runs]
    for label, key, form in (("On average", "forecast_moves_t_per_ha", "{:.2f}"), ("One in ten moves by more than", "one_in_ten_moves_over", "{:.2f}"), ("Largest move", "most", "{:.2f}"),
                             ("Goes from above the average to below, or the other way", "other_side_of_the_average_pct", "{:.0f}%")):
        assert f"| {label} | {' | '.join(form.format(v[key]) for v in one)} |" in method, label
    wheat, rape = one[:2], one[2:]
    assert {f"{v['forecast_moves_t_per_ha']:.2f}" for v in wheat} == {"0.09"} and {f"{v['forecast_moves_t_per_ha']:.2f}" for v in rape} == {"0.03"}
    ten, side = (sorted(v[k] for v in wheat) for k in ("one_in_ten_moves_over", "other_side_of_the_average_pct"))
    assert f"moves by about 0.09 tonnes per hectare, and one in ten by more than {ten[0]} to {ten[1]}. The largest move was {max(v['most'] for v in wheat)}" in readme
    assert f"In {side[0]:.0f}% to {side[1]:.0f}% of cases a wheat forecast goes from above" in readme and "Oilseed rape moves by about 0.03" in readme
    g = AQUA["regions"]
    sw = h["wheat"]["1 July"]["regions"]["South West"]
    many, most, seeds, better, unsure = g["error_moves_over_0.01"], g["error_moves_most"], g["with_other_seeds"], g["better_than_the_average"], g["verdict_hangs_on_the_seed"]
    assert f"more than 0.01 in {many} of {g['pairs']} cases" in readme and f"by {most} at most" in readme and f"more than 0.01 in {many} of them, up or down, and by {most} at most" in method
    assert f"in {seeds['error_moves_over_0.01']} of {seeds['cases']}, by {seeds['error_moves_most']} at most" in method
    assert f"holds in {better['both']} of the {g['pairs']} cases with both satellites and in {better['as_2027']} with Aqua alone" in method
    assert f"in {unsure['both']} of the {g['pairs']} cases with both satellites, and {unsure['as_2027']} with Aqua alone" in method
    assert [(v["region"], v["crop"], v["known_by"]) for v in g["verdict_changes"]] == [("South West", "wheat", "1 July")]
    assert f"goes from {sw['both']['typical_error']:.2f} to {sw['as_2027']['typical_error']:.2f}, against {sw['both']['average_error']:.2f} for the average" in readme
    assert f"{sw['both']['typical_error']:.3f} with both and {sw['as_2027']['typical_error']:.3f} with Aqua alone, against {sw['both']['average_error']:.3f}, and closer than the average in {sw['both']['years_better']} and {sw['as_2027']['years_better']} of 17 years" in method
    others = [v for c, w in runs for v in h[c][w]["as_2027"]["other_tree_methods"].values()]
    assert f"(gains of {_pct(min(others))} to {_pct(max(others))})" in method


def test_the_words_on_sentinel_3_come_from_the_results():
    readme, method, page = (" ".join((ROOT / p).read_text().split()) for p in ("README.md", "docs/METHOD.md", "docs/index.html"))
    r, label = SENTINEL["readings"], {"all": "As published", "clear": "Clear pixels only", "bands": "From the red and near infrared layers, clear pixels only"}
    share = lambda k, j="one_offset": _pct(r[k]["joins"][j]["england_share"])  # noqa: E731
    assert not SENTINEL["switch"] and all(not j["passes"] and not j["greenness_passes"] and not j["harvest_passes"] for o in r.values() for j in o["joins"].values())
    assert SENTINEL["closest"] == ["bands", "one_offset"] and f"at best its typical gap to the NASA pictures was {share('bands')} of the usual" in page
    nasa = _pct(r["bands"]["aqua_from_terra_share"])
    assert f"out by {share('all', 'fitted')} to {share('all')} of the usual year to year spread, depending on how we joined it, where the mark was under {_pct(r['all']['pass_mark'])}" in readme
    assert f"the gap fell to {share('bands')}" in readme and f"eight days before and after, is off by {nasa}. Part of that is the eight days" in readme and f"is off by {nasa}. This is not the same measure" in method
    for k, o in r.items():
        for j, said in (("one_offset", "one offset"), ("county_offsets", "county offsets"), ("fitted", "fitted")):
            v = o["joins"][j]
            regions = [x["share"] for x in v["regions"].values()]
            assert len(regions) == 8
            harvest = " | ".join(f"{v['harvest_1_July'][c]['typical_error']:.2f}" for c in ("wheat", "oilseed rape"))
            row = f"| {label[k]} | {said} | {share(k, j)} | {_pct(min(regions))} to {_pct(max(regions))} | {harvest} |"
            assert row in method, row
    ours, nasas = r["bands"]["joins"]["one_offset"]["harvest_1_July"], r["bands"]["harvest_1_July_with_modis"]
    spread = lambda v: " to ".join(f"{x:.2f}" for x in v["other_seeds"])  # noqa: E731
    assert f"for wheat was {ours['wheat']['typical_error']:.2f}, against {nasas['wheat']['typical_error']:.2f} with MODIS, and for rape {ours['oilseed rape']['typical_error']:.2f} against {nasas['oilseed rape']['typical_error']:.2f}" in method
    assert f"{spread(ours['wheat'])} against {spread(nasas['wheat'])}, and {spread(ours['oilseed rape'])} against {spread(nasas['oilseed rape'])}" in method
    level = {y: f"{-v:.2f}" for y, v in r["bands"]["minus_modis_by_year"].items()}
    assert level["2022"] == level["2023"] == "0.08" and level["2024"] == level["2025"] == level["2026"] == "0.04"
    since = r["bands"]["each_year_since_2024_from_the_other_two"]
    assert f"the gap is {_pct(since['england_share'])}, and {_pct(since['worst_region_share'])} in the worst region" in method


def test_what_is_refused_is_refused_for_a_reason():
    for crop in CROPS:
        for when in ("1 May", "1 June", "1 July"):
            row = METRICS["crops"][crop][when]
            sound = row["boosted_trees"]["gain_90pct"][0] > 0 and min(row.get("other_tree_methods", {"none": 0}).values()) > 0
            assert sound == (when in FORECAST.get(crop, ())), (crop, when)


def test_public_text_is_plain():
    for f in ("README.md", "docs/METHOD.md", "DATA-LICENCES.md", "docs/index.html"):
        t = (ROOT / f).read_text()
        assert "\u2014" not in t and "\u2013" not in t and "/Users/" not in t
