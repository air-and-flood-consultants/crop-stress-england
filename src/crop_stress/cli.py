"""Command line: crop-stress fields | brownest | harvest"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .tool import NotFound, brownest, fields, harvest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crop-stress", description="How green England's arable fields are against every other year since 2000, and what it says about the harvest.")
    ap.add_argument("--version", action="version", version=__version__)
    either = argparse.ArgumentParser(add_help=False)
    either.add_argument("--json", action="store_true", help="print the full answer as JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fields", help="the fields at a postcode, coordinates, county or region", parents=[either])
    f.add_argument("where", nargs="+")
    f.add_argument("--date", help="like 2026-06-15; the latest June picture if left out")
    b = sub.add_parser("brownest", help="the counties with the most fields browner than usual", parents=[either])
    b.add_argument("--date")
    b.add_argument("--top", type=int, default=10)
    h = sub.add_parser("harvest", help="the harvest forecast for a region", parents=[either])
    h.add_argument("region", nargs="+")
    h.add_argument("--crop", default="wheat", help="wheat or oilseed rape")
    h.add_argument("--known-by", default="1 July", help="1 June or 1 July; for oilseed rape also 1 May")
    h.add_argument("--year", type=int)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "fields":
            r = fields(" ".join(a.where), a.date)
        elif a.cmd == "brownest":
            r = brownest(a.date, a.top)
        else:
            r = harvest(" ".join(a.region), a.crop, a.known_by, a.year)
    except NotFound as e:
        print(e, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0
    for k in ("moved", "border"):
        if k in r:
            print(r[k])
    if a.cmd == "fields":
        print(f"{r['place']}{', ' + r['county'] if 'county' in r else ''}: about {r['arable_hectares']:,} hectares of arable land.")
        print(f"{r['pictures']}: {r['reading']}. Browner than {r['browner_than_years']} of {r['of_other_years']} other years.")
        print(f"Greenness {r['greenness']:.2f}, usually {r['usual']:.2f} (0 is bare ground, about 0.9 is a full green crop).")
        if "arable_in_brownest_tenth_pct" in r:
            print(f"{r['arable_in_brownest_tenth_pct']}% of its arable land is in its brownest tenth of years. Averaged over all years it is about 10%.")
        print(f"Satellite: {r['satellite']}.")
        if "without_terra" in r:
            w = r["without_terra"]
            print(f"Without Terra the answer would have come from {w['pictures']}: {w['reading']}, browner than {w['browner_than_years']} of {w['of_other_years']} other years.")
        print(f"  {'Pictures':<34}{'Satellite':<10}{'Greenness':>10}{'Usual':>7}  Browner than")
        for s in r["season"]:
            print(f"  {s['pictures']:<34}{s['satellite']:<10}{s['greenness']:>10.2f}{s['usual']:>7.2f}  {s['browner_than_years']} of {s['of_other_years']} other years")
    elif a.cmd == "brownest":
        print(f"{r['pictures']}: {r['england_arable_in_brownest_tenth_pct']}% of England's arable land was in its brownest tenth of years. Averaged over all years it is about 10%.")
        print(f"Satellite: {r['satellite']}.")
        if "without_terra" in r:
            w = r["without_terra"]
            print(f"Without Terra the answer would have come from {w['pictures']}: {w['england_arable_in_brownest_tenth_pct']}%.")
        print(f"  {'County or council':<36}{'In brownest tenth':>18}  Browner than")
        for s in r["first"]:
            print(f"  {s['county']:<36}{s['arable_in_brownest_tenth_pct']:>17}%  {s['browner_than_years']} of {s['of_other_years']} other years")
    else:
        lo, hi = r["likely_range_t_per_ha"]
        k = r["how_good_is_this"]
        print(f"{r['region']}, {r['crop']}, harvest {r['harvest']}, from what was known by {r['known_by']}")
        print(f"Forecast {r['forecast_t_per_ha']} tonnes per hectare, likely {lo} to {hi}. The average of earlier years is {r['average_of_earlier_years_t_per_ha']}.")
        print(f"Chance of a poor harvest: {r['chance_of_poor_harvest_pct']}%. Poor means {r['poor_means']}.")
        if r["actual_t_per_ha"] is not None:
            print(f"What happened: {r['actual_t_per_ha']}.")
        if "without_terra" in r:
            print(f"Without Terra's pictures of {r['harvest']} the forecast would have been {r['without_terra']['forecast_t_per_ha']}.")
        e = k["all_england"]
        record = lambda k: f"typical error {k['typical_error_t_per_ha']:.2f} against {k['error_of_just_using_the_average']:.2f}, closer in {k['years_it_beat_the_average']} years"  # noqa: E731
        print(f"How good is this here: {k['in_this_region']}. {record(k)[0].upper()}{record(k)[1:]}.")
        for key, said in (("from_2027_with_aqua_alone", "Here with Aqua alone, as from 2027"), ("until_2026_with_both_satellites", "Here with both satellites, as until 2026")):
            if key in r:
                print(f"{said}: {r[key]['in_this_region']}, {record(r[key])}.")
        print(f"Across all England: {record(e)}.")
    print(r["fewer_pictures"])
    print(r["note"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
