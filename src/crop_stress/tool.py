"""Three questions: how green are the fields here, where are they brownest, and what does it say about the harvest?"""

from __future__ import annotations

import datetime as dt
import re

import numpy as np

from . import tables
from .model import CROPS, FORECAST, POOR, REGIONS, TERRA_LAST_YEAR, is_terra, rank

NOTE = (
    "Greenness is a satellite measure of how much green leaf the arable fields carry, compared with the same dates in every other year since "
    "2000. It does not say why fields are brown. Of England's six brownest early summers since 2000, five came after a wet winter, which can stop "
    "autumn sowing, and three after a dry spring. A first look from open data, not a crop inspection."
)
RIPE = "From the middle of June fields also turn brown because crops ripen, so a brown picture may partly mean an early season."
RIPENING = 153  # pictures that start on this day of the year or later carry that warning
HARVEST = (
    "A statistical forecast for a whole region from field greenness, rain and warmth. Across England it beat the average of earlier years in most of the test years, not all: it missed the "
    "poor wheat harvest of 2026. It says nothing about one farm, and it is not financial advice."
)
STOPPED = (
    "Fewer pictures from 2027: NASA's Terra satellite stopped on 1 December 2026. Its partner Aqua goes on alone, with a new picture every 16 days, not every 8. "
    "NASA's plan was for Aqua to stop in September 2027."
)
FEWER = {
    level: STOPPED + " We left Terra out of 2003 to 2026 to see what that does. On half of the days nothing changes, because Aqua's picture was the newest anyway. On the other half the "
    f"answer comes from a picture eight days older, and the words for {one} change in {some} of cases, by two steps or more in {two}."
    for level, one, some, two in (("square", "a 5 km square", "54%", "12.5%"), ("county", "a county", "50%", "10%"), ("region", "a region", "47%", "8.5%"))
}
ALSO = {"herefordshire": "Herefordshire, County of", "bristol": "Bristol, City of", "hull": "Kingston upon Hull, City of", "kingston upon hull": "Kingston upon Hull, City of", "durham": "County Durham",
        "humber": "Yorkshire and The Humber", "bournemouth": "Bournemouth, Christchurch and Poole", "poole": "Bournemouth, Christchurch and Poole", "eastern england": "East of England", "southend": "Southend-on-Sea", "telford": "Telford and Wrekin"}
FURTHEST = 15_000  # how far from a place we look for farmland, in metres
LAST_GREEN = 161  # pictures that start later than this mostly show crops ripening


class NotFound(ValueError):
    """The place, date or crop is not covered. The message says what to try."""


def _day(year, day):
    return dt.date(year, 1, 1) + dt.timedelta(days=int(day) - 1)


def _window(year, day):
    a = _day(year, day)
    b = a + dt.timedelta(days=15)
    return f"{a.day} to {b.day} {b:%B %Y}" if a.month == b.month else f"{a.day} {a:%B} to {b.day} {b:%B %Y}"


def _words(browner, of):
    if browner == of:
        return "the brownest on record for the time of year"
    if browner == 0:
        return "the greenest on record for the time of year"
    s = browner / of
    for least, words in ((0.9, "among the brownest tenth of years"), (0.7, "browner than usual"), (0.3, "about usual"), (0.1, "greener than usual")):
        if s >= least:
            return words
    return "among the greenest tenth of years"


def _reading(v, i, j):
    """How year ``i`` compares with the other years on date ``j``. ``v`` is year x date."""
    now, others = v[i, j], np.delete(v[:, j], i)
    others = others[np.isfinite(others)]
    if not np.isfinite(now) or len(others) < 10:
        return None
    n = int((others > now).sum())
    return {"greenness": round(float(now), 2), "usual": round(float(np.median(others)), 2), "browner_than_years": n, "of_other_years": len(others), "reading": _words(n, len(others))}


def _verdict(ours, usual):
    """Whether the forecast was better than the average of earlier years: only if its typical error is at least 5% smaller."""
    ours, usual = np.mean(ours), np.mean(usual)
    return "better than" if ours < 0.95 * usual else "no better than" if ours < 1.05 * usual else "worse than"


def _satellite(year, day):
    return f"{'Terra' if is_terra(day) else 'Aqua'}, {'which stopped on 1 December 2026' if is_terra(day) else 'the only one of the two still working' if year <= TERRA_LAST_YEAR else 'the only one of the two left'}"


def _without_terra(v, year, i, j, days):
    """What the tool would have said about a Terra picture's date from Aqua alone: the picture that started eight days before."""
    k = np.flatnonzero(np.asarray(days) == days[j] - 8)
    r = _reading(v, i, int(k[0])) if len(k) else None
    return {"pictures": _window(year, days[k[0]]), **r} if r else None


def _when(date):
    """Row of the year and the dates to try, best first."""
    s = tables.squares()
    years, days = s["years"], s["days"]
    if date is None:
        return len(years) - 1, [j for j in range(len(days) - 1, -1, -1) if days[j] <= LAST_GREEN]
    try:
        d = date if isinstance(date, dt.date) else dt.date.fromisoformat(str(date).strip())
    except ValueError:
        raise NotFound(f"{date} is not a date. Write it like {years[-1]}-06-15.") from None
    if d.year not in years:
        later = " NASA's Terra satellite stopped on 1 December 2026, so from 2027 there will be a new picture every 16 days, not every 8." if d.year > years[-1] else ""
        raise NotFound(f"The pictures cover {years[0]} to {years[-1]}, so there is nothing for {d.year}.{later}")
    n = d.timetuple().tm_yday
    hold = [j for j in range(len(days) - 1, -1, -1) if days[j] <= n <= days[j] + 15]
    if not hold:
        raise NotFound(f"We look at fields from {_day(2025, days[0]).day} {_day(2025, days[0]):%B} to {_day(2025, days[-1] + 15).day} {_day(2025, days[-1] + 15):%B}. Try a date in between.")
    return int(np.flatnonzero(years == d.year)[0]), hold


def _square_at(e, n):
    """The square with enough farmland nearest to a point, and how far away its middle is if the point is not in it."""
    a, s = tables.about(), tables.squares()
    row, col = s["square"] // a["cols"], s["square"] % a["cols"]
    x, y = a["west"] + (col + 0.5) * a["cell"], a["north"] - (row + 0.5) * a["cell"]
    away = np.hypot(np.maximum(np.abs(x - e) - a["cell"] / 2, 0), np.maximum(np.abs(y - n) - a["cell"] / 2, 0))
    k = int(np.argmin(away))
    if away[k] > FURTHEST:
        raise NotFound(f"There is no square with enough arable land within {FURTHEST // 1000} km. The map covers England only.")
    return k, float(away[k])


def _caveats(key, away):
    """What to say when the square is not where the person asked, or is partly in another country."""
    s, a, out = tables.squares(), tables.about(), {}
    if away:
        out["moved"] = (
            "We have no reading for the place itself: it has too little arable land, or it is outside England. This is the nearest square in England with enough, "
            f"in {a['counties'][s['county'][key]]}, {max(1, round(away / 1000))} km away."
        )
    if int(s["square"][key]) in a["on_the_border"]:
        out["border"] = "This square reaches into Wales or Scotland, so it mixes fields on both sides. The harvest forecasts are for England only."
    return out


def _find(where):
    """What the person means: a square, a county or a region."""
    text = " ".join(str(where).replace(",", " ").split())
    if not text:
        raise NotFound("Give a postcode, a county, a region, or two coordinates.")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", text)
    if m:
        a, b = float(m[1]), float(m[2])
        if 49 <= a <= 56.5 and -7 <= b <= 2.5:
            from pyproj import Transformer

            a, b = Transformer.from_crs(4326, 27700, always_xy=True).transform(b, a)
        elif -7 <= a <= 2.5 and 49 <= b <= 56.5:
            raise NotFound("Those look like longitude then latitude. Give latitude first.")
        return ("square", *_square_at(a, b))
    if re.fullmatch(r"[A-Za-z]{1,2}\d[A-Za-z\d]? ?\d[A-Za-z]{2}", text):
        codes, squares = tables.postcodes()
        code = tables.pack_postcode([text])[0]
        i = int(np.searchsorted(codes, code))
        if i == len(codes) or codes[i] != code:
            raise NotFound(f"{text.upper()} is not in our list of English postcodes. The map covers England only. If the postcode is English and new, try one next to it.")
        a = tables.about()
        row, col = divmod(int(squares[i]), a["cols"])
        return ("square", *_square_at(a["west"] + (col + 0.5) * a["cell"], a["north"] - (row + 0.5) * a["cell"]))
    plain = lambda v: re.sub(r"[^a-z ]", "", v.lower().replace("&", "and")).replace(" and the humber", "").removeprefix("county ").removesuffix(" county council").removesuffix(" council").strip()  # noqa: E731
    names = {plain(name): (level, name) for level, name in tables.areas()}
    said = plain(ALSO.get(plain(text), text))
    if said in names:
        level, name = names[said]
        return level, name, 0.0
    if said in {plain(v) for v in tables.about()["counties"] + tables.about()["regions"]}:
        raise NotFound(f"{text} has too little arable land to report on. Try the county next to it.")
    near = sorted(name for p, (_, name) in names.items() if plain(text) and (plain(text) in p or p in plain(text)))
    raise NotFound(f"We do not know {text}." + (f" Did you mean {', '.join(near[:4])}?" if near else " Give a postcode, a county or unitary council, a region, or two coordinates."))


def fields(where, date=None) -> dict:
    """How green the arable fields are at a postcode, coordinates, county or region, against the same dates in every other year."""
    level, key, away = _find(where)
    i, tries = _when(date)
    s, a = tables.squares(), tables.about()
    if level == "square":
        v = s["ndvi"][:, :, key]
        row, col = divmod(int(s["square"][key]), a["cols"])
        out = {
            "place": f"5 km square around {int(a['west'] + (col + 0.5) * a['cell'])}, {int(a['north'] - (row + 0.5) * a['cell'])}",
            "county": a["counties"][s["county"][key]], "region": a["regions"][s["region"][key]], "arable_hectares": int(round(s["arable"][key] * 5.3665, -1)),
        }
        out |= _caveats(key, away)
    else:
        v = tables.areas()[level, key]
        inside = s[level] == a["regions" if level == "region" else "counties"].index(key)
        out = {"place": key, "arable_hectares": int(round(s["arable"][inside].sum() * 5.3665, -2))}
    j = next((j for j in tries if np.isfinite(v[i, j])), None)
    year, days = int(s["years"][i]), s["days"]
    if j is None:
        raise NotFound("There was no clear picture then. Try a date a week or two earlier or later.")
    r = _reading(v, i, j)
    if r is None:
        raise NotFound("Too few clear pictures from other years to compare that date. Try a week or two earlier or later.")
    out |= {"pictures": _window(year, days[j]), "satellite": _satellite(year, days[j]), **r}
    if is_terra(days[j]) and (alone := _without_terra(v, year, i, j, days)):
        out["without_terra"] = alone
    out["fewer_pictures"] = FEWER[level]
    if level != "square":
        b = rank(s["ndvi"][:, j][:, inside])[i]
        k = np.isfinite(b)
        if k.any():
            land = s["arable"][inside]
            out["arable_in_brownest_tenth_pct"] = int(round(100 * land[k & (b >= 0.9)].sum() / land[k].sum()))
    season = [(j2, _reading(v, i, j2)) for j2 in range(len(days))]
    out["season"] = [{"pictures": _window(year, days[j2]), "satellite": "Terra" if is_terra(days[j2]) else "Aqua", **q} for j2, q in season if q]
    out["note"] = NOTE + (f" {RIPE}" if days[j] >= RIPENING else "")
    return out


def brownest(date=None, top=10) -> dict:
    """The counties and unitary councils where the most arable land is in its brownest tenth of years on a date."""
    if not 1 <= int(top) <= 150:
        raise NotFound("Ask for between 1 and 150 places.")
    i, tries = _when(date)
    s, a = tables.squares(), tables.about()
    land = s["arable"].astype(float)
    seen = lambda j: land[np.isfinite(s["ndvi"][i, j])].sum() / land.sum()  # noqa: E731
    j = next((j for j in tries if seen(j) >= 0.5), None)
    if j is None:
        raise NotFound("Less than half of England's fields had a clear picture then. Try a week or two earlier or later.")
    b = rank(s["ndvi"][:, j])[i]
    ok = np.isfinite(b)
    rows = []
    for c, name in enumerate(a["counties"]):
        k = ok & (s["county"] == c)
        if land[k].sum() * 5.3665 < 5000:  # too little farmland to rank
            continue
        r = _reading(tables.areas()["county", name], i, j)
        if r:
            rows.append({"county": name, "arable_in_brownest_tenth_pct": int(round(100 * land[k & (b >= 0.9)].sum() / land[k].sum())), **r})
    rows.sort(key=lambda r: (-r["arable_in_brownest_tenth_pct"], -r["browner_than_years"] / r["of_other_years"], r["county"]))
    year, days, extra = int(s["years"][i]), s["days"], {}
    before = np.flatnonzero(days == days[j] - 8)
    if is_terra(days[j]) and len(before) and seen(int(before[0])) >= 0.5:
        b2 = rank(s["ndvi"][:, int(before[0])])[i]
        k = np.isfinite(b2)
        extra["without_terra"] = {"pictures": _window(year, days[before[0]]), "england_arable_in_brownest_tenth_pct": int(round(100 * land[k & (b2 >= 0.9)].sum() / land[k].sum()))}
    return {
        "pictures": _window(year, days[j]),
        "satellite": _satellite(year, days[j]),
        "england_arable_in_brownest_tenth_pct": int(round(100 * land[ok & (b >= 0.9)].sum() / land[ok].sum())),
        "average_of_all_years_pct": 10,
        **extra,
        "fewer_pictures": FEWER["county"],
        "first": rows[: int(top)],
        "note": NOTE + (f" {RIPE}" if s["days"][j] >= RIPENING else ""),
    }


def _forecasts(crop, known_by):
    """Every published forecast of a crop on a date, with the one Aqua alone would have given in ``alone``. After 2026 they are the same."""
    d, a = tables.outlook(), tables.outlook_aqua()
    keys = ["crop", "region", "year", "known_by"]
    d = d[(d.crop == crop) & (d.known_by == known_by)].merge(a.rename(columns={"forecast": "alone"}), on=keys, how="left")
    d["alone"] = d.alone.where(d.year <= TERRA_LAST_YEAR, d.forecast)
    return d


def _record(every, region, column):
    """How far out past forecasts were in a region and across England: with both satellites (``forecast``, to 2026) or with Aqua alone in the forecast year (``alone``)."""
    d = every[np.isfinite(every.actual) & np.isfinite(every[column])]
    if column == "forecast":
        d = d[d.year <= TERRA_LAST_YEAR]
    d = d.assign(ours=(d[column] - d.actual).abs(), usual=(d.normal - d.actual).abs())
    here, by_year = d[d.region == region], d.groupby("year")[["ours", "usual"]].mean()
    out = lambda k, n: {"typical_error_t_per_ha": round(float(k.ours.mean()), 2), "error_of_just_using_the_average": round(float(k.usual.mean()), 2), "years_it_beat_the_average": f"{int((n.ours < n.usual).sum())} of {len(n)}"}  # noqa: E731
    return {"in_this_region": f"{_verdict(here.ours, here.usual)} just using the average of earlier years", **out(here, here), "all_england": out(d, by_year)}


def harvest(region, crop, known_by="1 July", year=None) -> dict:
    """The harvest forecast for a region from what was known on 1 June or 1 July (oilseed rape also 1 May), and how the harvest turned out if that is known."""
    c = {"rape": "oilseed rape", "osr": "oilseed rape", "barley": "winter barley"}.get(" ".join(str(crop).lower().split()), " ".join(str(crop).lower().split()))
    if c in CROPS and c not in FORECAST:
        raise NotFound(f"We do not forecast {c}. In our test the forecast was no better than the average of earlier years. Try wheat or oilseed rape.")
    if c not in FORECAST:
        raise NotFound(f"We forecast {' and '.join(FORECAST)} only.")
    when = " ".join(str(known_by).split()).removeprefix("0").capitalize()
    when = next((k for k in FORECAST[c] if k.lower() == when.lower()), None)
    if when is None:
        raise NotFound(f"For {c}, choose one of these dates: {', '.join(FORECAST[c])}. Earlier in the year our forecast was not reliably better than the average.")
    level, name, away = _find(region)
    caveats = _caveats(name, away) if level == "square" else {}
    if level == "square":
        name = tables.about()["regions"][tables.squares()["region"][name]]
    elif level == "county":
        s, a = tables.squares(), tables.about()
        inside = s["county"] == a["counties"].index(name)
        name = a["regions"][int(np.bincount(s["region"][inside]).argmax())]
    if name not in REGIONS:
        raise NotFound(f"There is no harvest forecast for {name}. Official yields cover {', '.join(REGIONS)}.")
    every = _forecasts(c, when)
    d = every[every.region == name].set_index("year")
    y = int(d.index.max()) if year is None else int(year)
    if y not in d.index:
        raise NotFound(f"Forecasts cover {d.index.min()} to {d.index.max()}.")
    r = d.loc[y]
    # the record that belongs to a forecast is the one made with the same satellites
    made_with, other = ("forecast", "alone") if y <= TERRA_LAST_YEAR else ("alone", "forecast")
    move = (every.alone - every.forecast).abs()[every.year <= TERRA_LAST_YEAR].dropna()
    fewer = (
        f"{STOPPED} Across all England the typical error stays within 0.01 tonnes per hectare with Aqua alone in the forecast year, but it differs more by region, so this answer gives the record of {name} both ways. "
        f"Single forecasts of {c} on {when} move by {move.mean():.2f} tonnes per hectare on average without Terra, and by {move.max():.2f} at most."
    )
    out = {
        "region": name, **caveats, "crop": c, "harvest": y, "known_by": f"{when} {y}",
        "forecast_t_per_ha": round(float(r.forecast), 1), "likely_range_t_per_ha": [round(float(r.low), 1), round(float(r.high), 1)],
        "average_of_earlier_years_t_per_ha": round(float(r.normal), 1), "forecast_against_average_pct": int(round(100 * (r.forecast / r.normal - 1))),
        "chance_of_poor_harvest_pct": int(round(100 * r.chance_poor)), "poor_means": f"at least {POOR:.0%} below the average of earlier years",
        "actual_t_per_ha": round(float(r.actual), 1) if np.isfinite(r.actual) else None,
        "how_good_is_this": _record(every, name, made_with),
        "from_2027_with_aqua_alone" if other == "alone" else "until_2026_with_both_satellites": _record(every, name, other),
    }
    if y <= TERRA_LAST_YEAR and np.isfinite(r.alone):
        out["without_terra"] = {"forecast_t_per_ha": round(float(r.alone), 1), "forecast_against_average_pct": int(round(100 * (r.alone / r.normal - 1)))}
    return out | {"fewer_pictures": fewer, "note": HARVEST}
