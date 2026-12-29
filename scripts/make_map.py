"""Write docs/index.html, the demo page.

    python scripts/make_map.py
"""

from __future__ import annotations

import base64
import gzip
import json
import sys
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from crop_stress import tables, tool  # noqa: E402
from crop_stress.model import FORECAST, REGIONS, TERRA_LAST_YEAR  # noqa: E402
from page import bars, legend, render, table  # noqa: E402

RAMP = ["#018571", "#80cdc1", "#e3e3e0", "#dfc27d", "#a6611a"]  # green to brown, told apart by colour-blind readers too
WORDS = ["among the greenest tenth of years", "greener than usual", "about usual", "browner than usual", "among the brownest tenth of years"]
REPO = "https://github.com/air-and-flood-consultants/crop-stress-england"


def pack(a):
    return base64.b64encode(gzip.compress(a.tobytes(), 9, mtime=0)).decode()


def opening(ndvi, days):
    """The year and date the page opens on: the newest year that has got as far as the last green picture, so a half-finished spring does not
    open on an empty map. From 2027 that picture is Aqua's, a week before the one Terra would have taken."""
    late = [j for j, d in enumerate(days) if tool.LAST_GREEN - 8 <= d <= tool.LAST_GREEN]
    clear = np.isfinite(ndvi).mean(axis=2) > 0.5
    year = max(i for i in range(len(ndvi)) if clear[i, late].any())
    return year, max(j for j in late if clear[year, j])


def one_satellite():
    """The section on the years from 2027, when Aqua is alone."""
    r, s3 = (json.loads((ROOT / f"results/{f}.json").read_text()) for f in ("aqua_alone", "sentinel3"))
    f, june = r["fields"], r["fields"]["england_brownest_tenth"]["2026"]
    rows = [
        [f"{crop[0].upper() + crop[1:]}, {when}", *(f"{h[k]['typical_error']:.2f}" for k in ("both", "as_2027")), f"{h['as_2027']['gain']:.0%}"]
        for crop, dates in r["harvest"].items() for when, h in dates.items()
    ]
    near = s3["readings"][s3["closest"][0]]["joins"][s3["closest"][1]]
    moves = r["harvest"]["wheat"]["1 July"]["as_2027"]
    assert not s3["switch"]  # the words below say that no successor passed
    assert [(v["region"], v["crop"], v["known_by"], v["as_2027"]) for v in r["regions"]["verdict_changes"]] == [("South West", "wheat", "1 July", "no better than")]  # and which region changes
    return (
        "<h2>From 2027: one satellite, fewer pictures</h2>"
        "<p class=\"lede\">NASA's Terra satellite stopped on 1 December 2026. Aqua goes on alone, and NASA's plan was for it to stop in September 2027. We left Terra out of the years 2003 to 2026 to see what changes. "
        f"On half of the days, nothing. On the other half the answer comes from a picture eight days older, and the words for a county change in {f['words_change_pct']:.0f}% of cases, by two steps or more in {f['words_change_by_two_or_more_pct']:.0f}%. "
        f"In June 2026 the share of land in its brownest tenth was {june['153']:.0f}% on Aqua's picture of 2 to 17 June and {june['161']:.0f}% on Terra's of 10 to 25 June.</p>"
        f"<p class=\"lede\">The harvest forecasts are as good on average across England when only the newest year has fewer pictures. But single ones move: for wheat on 1 July by {moves['forecast_moves_t_per_ha']:.2f} tonnes per hectare on average and by up to {moves['single_forecasts']['most']:.2f}. "
        f"By region the typical error changes by up to {r['regions']['error_moves_most']:.2f}, and in the South West the wheat forecast on 1 July is then no longer clearly better than the average. Typical error in tonnes per hectare, all eight regions together, 2010 to 2026:</p>"
        + table(["Forecast", "Both satellites", "As 2027 will be", "Smaller error than the average, as 2027 will be"], rows)
        + f"<p class=\"lede\" style=\"margin-top:14px\">We also tried Europe's Sentinel-3 as a successor. It did not pass: at best its typical gap to the NASA pictures was {near['england_share']:.0%} of the usual year to year spread, and the mark was under {s3['readings']['all']['pass_mark']:.0%}. "
        "So nothing has been switched. When Aqua stops, new pictures cannot yet be compared with the past ones.</p>"
    )


def main():
    s, a = tables.squares(), tables.about()
    m = json.loads((ROOT / "results/metrics.json").read_text())
    years, days = [int(v) for v in s["years"]], [int(v) for v in s["days"]]
    # two bytes per value: 0 is no picture, then greenness in thousandths, so the map and the command line give the same answer. Square by square, so it packs well.
    v = np.where(np.isfinite(s["ndvi"]), np.round(s["ndvi"] * 1000) + 1, 0).astype("<u2").transpose(2, 1, 0)
    row, col = s["square"] // a["cols"], s["square"] % a["cols"]
    to = Transformer.from_crs(27700, 4326, always_xy=True)
    corner = []
    for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1)):
        lon, lat = to.transform(a["west"] + (col + dx) * a["cell"], a["north"] - (row + dy) * a["cell"])
        corner += [np.round(lat * 1e4), np.round(lon * 1e4)]
    data = {
        "years": years, "days": days, "v": pack(v), "corners": pack(np.stack(corner, axis=1).astype("<i4")), "counties": a["counties"],
        "county": s["county"].tolist(), "ha": [int(round(x * 5.3665, -1)) for x in s["arable"]],
    }
    newest, first = opening(s["ndvi"], days)
    js = f"""
const C={json.dumps(RAMP)},WORDS={json.dumps(WORDS)},NY=DATA.years.length,ND=DATA.days.length,NS=DATA.county.length,MON='January February March April May June July August'.split(' ');
const unpack=async t=>{{const b=Uint8Array.from(atob(t),c=>c.charCodeAt(0));return new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()}};
const win=(y,d)=>{{const a=new Date(Date.UTC(y,0,d)),b=new Date(Date.UTC(y,0,d+15)),p=x=>x.getUTCDate()+' '+MON[x.getUTCMonth()];return p(a)+' to '+p(b)+' '+y}};
const yearBox=document.getElementById('year'),dayBox=document.getElementById('day'),say=document.getElementById('when'),panel=document.getElementById('panel');
(async()=>{{
let V,K;
try{{V=new Uint16Array(await unpack(DATA.v));K=new Int32Array(await unpack(DATA.corners))}}catch(e){{panel.textContent='This browser is too old to unpack the map. The tables below still work.';return}}
const at=(s,d,y)=>V[(s*ND+d)*NY+y];
const rank=(s,d,y)=>{{const x=at(s,d,y);if(!x)return null;let n=0,b=0;for(let k=0;k<NY;k++){{if(k===y)continue;const o=at(s,d,k);if(o){{n++;if(o>x)b++}}}}return n<10?null:[b,n]}};
const band=r=>{{const p=r[0]/r[1];return p>=.9?4:p>=.7?3:p>=.3?2:p>=.1?1:0}};
let y={newest},d={first},picked=null;
const look=s=>{{const r=rank(s,d,y);return r?{{stroke:false,fillColor:C[band(r)],fillOpacity:.85}}:{{stroke:false,fillColor:'#6d7680',fillOpacity:.75}}}};
const text=s=>{{const r=rank(s,d,y),o={{'Area':DATA.counties[DATA.county[s]],'Arable land':DATA.ha[s].toLocaleString('en-GB')+' ha'}};
if(r){{o['Fields']=WORDS[band(r)];o['Browner than']=r[0]+' of '+r[1]+' other years'}}else o['Fields']='no clear picture';return tip(o)}};
const shapes=DATA.county.map((c,s)=>L.polygon([0,2,4,6].map(i=>[K[s*8+i]/1e4,K[s*8+i+1]/1e4]),look(s)).bindTooltip(()=>text(s),{{sticky:true}}).on('click',()=>{{picked=s;draw()}}).addTo(map));
const draw=()=>{{if(picked===null)return;const s=picked,W=680,H=230,l=40,b=26,X=i=>l+i*(W-l-12)/(ND-1),Y=g=>10+(1-g)*(H-b-10),lo=[],hi=[],mid=[],now=[];
for(let i=0;i<ND;i++){{const o=[];for(let k=0;k<NY;k++)if(k!==y){{const x=at(s,i,k);if(x)o.push((x-1)/1000)}}o.sort((p,q)=>p-q);if(o.length>=10){{lo.push([i,o[0]]);hi.push([i,o[o.length-1]]);mid.push([i,o[o.length>>1]])}}
const x=at(s,i,y);if(x)now.push([i,(x-1)/1000])}}
const path=p=>p.map((q,i)=>(i?'L':'M')+X(q[0]).toFixed(1)+' '+Y(q[1]).toFixed(1)).join('');
panel.innerHTML=`<b>5 km square in ${{DATA.counties[DATA.county[s]]}}, ${{DATA.years[y]}}</b><svg viewBox="0 0 ${{W}} ${{H}}" width="100%" role="img" aria-label="Greenness through the season against other years" style="display:block;max-width:760px;margin-top:6px">
${{[0,.25,.5,.75,1].map(g=>`<line x1="${{l}}" x2="${{W-12}}" y1="${{Y(g)}}" y2="${{Y(g)}}" stroke="#e3e5e8"/><text x="${{l-6}}" y="${{Y(g)+4}}" text-anchor="end" font-size="12" fill="#5c5c5c">${{g}}</text>`).join('')}}
<path d="${{path(hi)}}${{path(lo.slice().reverse()).replace('M','L')}}Z" fill="#d9dde1"/><path d="${{path(mid)}}" fill="none" stroke="#6b7177" stroke-width="2"/><path d="${{path(now)}}" fill="none" stroke="#a6611a" stroke-width="2.5"/>
${{now.map(q=>`<circle cx="${{X(q[0])}}" cy="${{Y(q[1])}}" r="${{q[0]===d?6:4}}" fill="#a6611a" stroke="#fff" stroke-width="2"><title>${{win(DATA.years[y],DATA.days[q[0]])}}: ${{q[1].toFixed(2)}}</title></circle>`).join('')}}
${{[1,5,9,13,17].map(i=>`<text x="${{X(i)}}" y="${{H-6}}" text-anchor="middle" font-size="12" fill="#5c5c5c">${{win(DATA.years[y],DATA.days[i]).split(' to ')[0]}}</text>`).join('')}}</svg>
<div class="legend"><span><i style="background:#a6611a"></i>${{DATA.years[y]}}</span><span><i style="background:#6b7177"></i>middle of the other years</span><span><i style="background:#d9dde1"></i>greenest to brownest of the other years</span></div>`}};
const taken=()=>{{const t=DATA.days[d]%16===1,g=DATA.years[y]>{TERRA_LAST_YEAR};let any=false;for(let s=0;s<NS&&!any;s++)any=at(s,d,y)>0;
return any?(t?', by Terra (stopped)':', by Aqua'):t&&g?': no picture, because Terra has stopped. Move the slider one step.':': no clear picture'}};
const redraw=()=>{{say.textContent=win(DATA.years[y],DATA.days[d])+taken();shapes.forEach((p,s)=>p.setStyle(look(s)));draw()}};
yearBox.addEventListener('change',()=>{{y=+yearBox.value;redraw()}});dayBox.addEventListener('input',()=>{{d=+dayBox.value;redraw()}});redraw();
}})();
"""
    pick = (
        '<label>Year <select id="year" style="font:inherit;padding:4px 8px">'
        + "".join(f'<option value="{i}"{" selected" if i == newest else ""}>{y}</option>' for i, y in reversed(list(enumerate(years))))
        + f'</select></label><label>Time of year <input id="day" type="range" min="0" max="{len(days) - 1}" value="{first}" style="vertical-align:middle;width:220px"></label><b id="when"></b>'
    )
    late, crops = tool.brownest(str(tool._day(years[newest], tool.LAST_GREEN)), top=150), m["crops"]
    rows = [[r["county"], f"{r['arable_in_brownest_tenth_pct']}%", f"{r['browner_than_years']} of {r['of_other_years']}", f"{r['greenness']:.2f}", f"{r['usual']:.2f}"] for r in late["first"]]
    latest = m["latest_harvest_year"]
    crop_rows = []
    for crop in FORECAST:
        for region in REGIONS:
            h = tool.harvest(region, crop, year=latest)
            lo, hi = h["likely_range_t_per_ha"]
            crop_rows.append([f"{region}, {crop}", h["average_of_earlier_years_t_per_ha"], h["forecast_t_per_ha"], f"{lo} to {hi}", f"{h['chance_of_poor_harvest_pct']}%", h["actual_t_per_ha"] if h["actual_t_per_ha"] is not None else "not out yet"])
    link = m["early_summer_greenness_and_rain"]
    six = link["six_brownest"]
    verdicts = []
    for crop in FORECAST:
        said, was = m["latest_harvest"][crop]["forecast_1_July_pct"] - 100, m["latest_harvest"][crop]["actual_pct_of_usual"] - 100
        side = lambda v: f"{abs(v):.0f}% {'above' if v > 0 else 'below'} usual"  # noqa: E731
        verdicts.append(f"{crop[0].upper() + crop[1:]}: forecast {side(said)}, actual {side(was)}.")
    tries = [("Average of earlier years", "average", True), ("Rain alone", "rain", True), ("Greenness alone", "greenness", True), ("Greenness, rain and warmth (this model)", "boosted_trees", False)]
    page = render(
        title="England's fields from space: browner than usual?",
        lede="Every 5 km square with enough arable land, compared with the same dates in every other year since 2000. Pick a year and a time of year. Click a square to see its season. "
        f"The map does not say why fields are brown. Of the six brownest early summers, {six['after_wet_winter']} came after a wet winter and {six['after_dry_spring']} after a dry spring. "
        f'See <a href="{REPO}#limits">the limits</a> and <a href="{REPO}/blob/main/docs/METHOD.md">the method</a>.'
        f'</p><div class="lede" style="display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center;max-width:none">{pick}</div><p hidden>',
        tiles=[
            (f"{late['england_arable_in_brownest_tenth_pct']}%", f"of England's arable land was in its brownest tenth of years between {late['pictures'].replace(' to ', ' and ')}. Part of that is probably crops ripening early"),
            (f"{six['after_wet_winter']} of 6", f"brownest early summers came after a wet winter, and {six['after_dry_spring']} after a dry spring. So brown does not have to mean drought"),
            (f"{crops['wheat']['1 July']['boosted_trees']['gain']:.0%}", "smaller error in the wheat forecast on 1 July than from just using the average of earlier years"),
            ("16 days", "between new pictures from 2027, not 8. NASA's Terra satellite stopped on 1 December 2026 and only Aqua is left"),
        ],
        data=data,
        map_js=js,
        legend_html=legend(list(zip(reversed(RAMP), [w[0].upper() + w[1:] for w in reversed(WORDS)])) + [("#6d7680", "No clear picture")]),
        body='<h2>One square through the season</h2><div id="panel" class="bars">Click a square on the map.</div>'
        f"<h2>By county, {late['pictures']}</h2><p class=\"lede\">Averaged over all years, about 10% of the land is in its brownest tenth. By the middle of June some fields are also ripening, so an early season adds to the brown.</p>"
        + table(["County or council", "Arable land in its brownest tenth", "Browner than, other years", "Greenness", "Usual"], rows)
        + f"<h2>The {latest} harvest: what the forecast said on 1 July, and what happened</h2><p class=\"lede\">Tonnes per hectare. Across the regions: {' '.join(verdicts)}</p>"
        + table(["Region and crop", "Average of earlier years", "Forecast", "Likely range", "Chance of a poor harvest", "What happened"], crop_rows)
        + "".join(
            f"<h2>How far out is {'an' if crop[0] in 'aeiou' else 'a'} {crop} forecast made on 1 July?</h2><p class=\"lede\">Typical error in tonnes per hectare over {m['tested_years']} harvests, each forecast from earlier years only. Shorter is better.</p>"
            + bars([(label, crops[crop]["1 July"][k]["typical_error"], b) for label, k, b in tries], top=0.75, fmt="{:.2f}")
            for crop in FORECAST
        )
        + one_satellite(),
        footer="A first look from open data, not a crop inspection and not financial advice. Greenness is NASA's MODIS 16-day vegetation index. Arable land: &copy; ESA WorldCover project 2021, "
        "contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium, CC BY 4.0. The test of Sentinel-3 contains modified Copernicus Sentinel data [2026]. Yields: Department for Environment, Food and Rural Affairs. Weather: Met Office. "
        "Boundaries: Office for National Statistics. All three licensed under the Open Government Licence v3.0. Contains OS data &copy; Crown copyright and database right 2026. "
        "Built by Air &amp; Flood Consultants. Code: Apache 2.0.",
        centre=(52.7, -1.3),
        zoom=7,
    )
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs/index.html").write_text(page)
    print(f"docs/index.html {len(page) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
