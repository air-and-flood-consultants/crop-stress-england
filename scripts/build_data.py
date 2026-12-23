"""Turn the downloads into the small tables the tool needs.

    python scripts/build_data.py --raw <folder>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio.features
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
from crop_stress.model import REGIONS  # noqa: E402
from crop_stress.tables import pack_postcode  # noqa: E402
from fetch_greenness import CELL, COLS, NORTH, PIXEL, ROWS, WEST  # noqa: E402

LEAST = 40  # arable pixels a 5 km square needs before we report on it: about 200 hectares
SHEETS = {"wheat": ["Regional_wheat"], "winter barley": ["Regional_winter_barley"], "spring barley": ["Regional_spring_barley"], "oilseed rape": ["Regional_OSR", "Archive_Regional_OSR"]}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def greenness(raw):
    """One table of greenness: year x date x square, with the pixel counts."""
    files = sorted((raw / "crops/green").glob("*.npz"))
    days = sorted({int(d) for f in files for d in np.load(f)["day"]})
    years = [int(f.stem) for f in files]
    total, count = (np.zeros((len(years), len(days), ROWS * COLS), np.float32) for _ in range(2))
    for i, f in enumerate(files):
        z = np.load(f)
        for d, t, n in zip(z["day"], z["total"], z["count"]):
            total[i, days.index(int(d))] += t
            count[i, days.index(int(d))] += n
    return years, days, total, count


def regions(raw):
    """Which region and county each square lies in, by its centre; squares on the coast take the one covering most of them."""
    out = {}
    for key, field in (("regions", "RGN24NM"), ("counties", "CTYUA24NM")):
        fs = json.loads((raw / f"crops/{key}.geojson").read_text())["features"]
        names = sorted(f["properties"][field] for f in fs)
        shapes = [(f["geometry"], names.index(f["properties"][field]) + 1) for f in fs]
        fine = 20
        a = rasterio.features.rasterize(shapes, out_shape=(ROWS * fine, COLS * fine), transform=from_origin(WEST, NORTH, CELL / fine, CELL / fine), dtype=np.uint8)
        b = a.reshape(ROWS, fine, COLS, fine).transpose(0, 2, 1, 3).reshape(ROWS * COLS, -1)
        n = np.stack([(b == i).sum(axis=1) for i in range(1, len(names) + 1)])
        out[key] = np.where(n.max(axis=0) > 0, n.argmax(axis=0), -1), names
    return out


def border(raw):
    """Squares that reach into Wales or Scotland, so they mix fields on both sides."""
    fs = json.loads((raw / "crops/countries.geojson").read_text())["features"]
    fine = 20
    shapes = [(f["geometry"], 1) for f in fs if f["properties"]["CTRY24NM"] in ("Wales", "Scotland")]
    a = rasterio.features.rasterize(shapes, out_shape=(ROWS * fine, COLS * fine), transform=from_origin(WEST, NORTH, CELL / fine, CELL / fine), dtype=np.uint8)
    return a.reshape(ROWS, fine, COLS, fine).any(axis=(1, 3)).ravel()


def yields(raw):
    """Official yields in tonnes per hectare, by crop, region and year."""
    t, x, o = (f"{{urn:oasis:names:tc:opendocument:xmlns:{k}:1.0}}" for k in ("table", "text", "office"))
    root = ET.fromstring(zipfile.ZipFile(raw / "crops/uk-cops.ods").read("content.xml"))
    sheets = {}
    for tab in root.iter(t + "table"):
        rows = []
        for r in tab.iter(t + "table-row"):
            c = []
            for e in r:
                if e.tag.endswith("table-cell"):
                    v = e.get(o + "value") or "".join("".join(p.itertext()) for p in e.iter(x + "p"))
                    c += [v] * min(int(e.get(t + "number-columns-repeated") or 1), 60)
            rows.append(c)
        sheets[tab.get(t + "name")] = rows
    out = []
    for crop, names in SHEETS.items():
        for name in names:
            rows = sheets[name]
            marks = [i for i, r in enumerate(rows) if r and r[0].startswith(("Areas", "Yields", "Production"))]
            for kind, start in zip(("area", "yield"), marks):
                head = [re.fullmatch(r"(\d{4})(\.0)?( ?\(\d\))?", v.strip()) for v in rows[start]]
                for r in rows[start + 1 : start + 14]:
                    label = (r[0] if r else "").lower().replace("&", "and")
                    region = "England" if label.strip() == "england" else next((k for k, v in REGIONS.items() if label.startswith(v["official"])), None)
                    if region:
                        for h, v in zip(head, r):
                            if h and re.fullmatch(r"[\d.]+", v):
                                out.append((crop, region, int(h[1]), kind, float(v), name.startswith("Archive")))
    d = pd.DataFrame(out, columns=["crop", "region", "year", "kind", "value", "archive"]).sort_values("archive")
    d = d.drop_duplicates(["crop", "region", "year", "kind"])  # the current series wins over the archived one
    return d.pivot_table(index=["crop", "region", "year"], columns="kind", values="value").reset_index()


def weather(raw):
    """Monthly rain, temperature and sunshine by Met Office district, one row per district and month."""
    out = []
    for f in sorted((raw / "crops/met").glob("*.txt")):
        what, district = f.stem.split("_", 1)
        lines = f.read_text().splitlines()
        start = next(i for i, v in enumerate(lines) if v.startswith("year"))
        for v in lines[start + 1 :]:
            for i, m in enumerate(MONTHS):
                cell = v[4 + 7 * i : 11 + 7 * i].strip()
                if cell and cell != "---" and int(v[:4]) >= 1990:
                    out.append((district, int(v[:4]), i + 1, what.lower(), float(cell)))
    return pd.DataFrame(out, columns=["district", "year", "month", "what", "value"]).pivot_table(index=["district", "year", "month"], columns="what", values="value").reset_index()


def postcodes(raw):
    """Every English postcode and the 5 km square it is in, packed small: sorted codes as steps from one to the next."""
    with zipfile.ZipFile(raw / "os/codepo_gb.zip") as z:
        files = [f for f in z.namelist() if f.startswith("Data/") and f.endswith(".csv")]
        d = pd.concat([pd.read_csv(z.open(f), header=None, usecols=range(5), names=["postcode", "quality", "e", "n", "country"]) for f in files], ignore_index=True)
    d = d[(d.country == "E92000001") & (d.quality < 90)]
    col, row = (d.e - WEST) // CELL, (NORTH - d.n) // CELL
    inside = (col >= 0) & (col < COLS) & (row >= 0) & (row < ROWS)
    code = pd.Series(pack_postcode(d.postcode[inside]), name="code")
    s = pd.DataFrame({"code": code, "square": (row * COLS + col)[inside].to_numpy()}).sort_values("code")
    np.savez_compressed(ROOT / "data/postcodes.npz", step=np.diff(s.code.to_numpy(), prepend=0), square=s.square.to_numpy().astype(np.uint16))
    print(len(s), "postcodes")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", required=True, type=Path)
    raw = ap.parse_args().raw.resolve()
    years, days, total, count = greenness(raw)
    where = regions(raw)
    region, region_names = where["regions"]
    county, county_names = where["counties"]
    arable = count.max(axis=(0, 1))
    if arable.max() * PIXEL**2 > 1.05 * CELL**2:
        raise SystemExit("A square holds more farmland than its own size: a picture has been counted twice. Fetch that year again.")
    use = (region >= 0) & (arable >= LEAST)
    print(len(years), "years", len(days), "dates", int(use.sum()), "squares with enough arable land;", f"{arable[use].sum() * 5.3665 / 1e6:.2f} million hectares")

    # squares: a value needs at least a third of the square's arable pixels to be clear
    with np.errstate(all="ignore"):
        v = np.where(count >= np.maximum(arable / 3, 15), total / count, np.nan)[:, :, use]
    pack = np.where(np.isnan(v), -9999, np.round(v * 1000)).astype(np.int16)
    np.savez_compressed(
        ROOT / "data/greenness.npz", ndvi1000=pack, years=years, days=days, square=np.flatnonzero(use).astype(np.int32),
        region=region[use].astype(np.int8), county=county[use].astype(np.int16), arable=arable[use].astype(np.int32),
    )
    rows = []
    for key, names in (("region", region_names), ("county", county_names)):
        idx = region if key == "region" else county
        for i, name in enumerate(names):
            k = use & (idx == i)
            if not k.any():
                continue
            t, n = total[:, :, k].sum(axis=2), count[:, :, k].sum(axis=2)
            with np.errstate(all="ignore"):
                g = np.where(n >= arable[k].sum() / 3, t / n, np.nan)
            rows += [(key, name, years[a], days[b], round(float(g[a, b]), 4)) for a in range(len(years)) for b in range(len(days)) if np.isfinite(g[a, b])]
    pd.DataFrame(rows, columns=["level", "name", "year", "day", "ndvi"]).to_csv(ROOT / "data/greenness_by_area.csv.gz", index=False)

    y = yields(raw)
    y.round(4).to_csv(ROOT / "data/yields.csv", index=False)
    print(y.groupby("crop").agg(rows=("yield", "count"), first=("year", "min"), last=("year", "max")).to_string())
    w = weather(raw)
    w.to_csv(ROOT / "data/weather.csv", index=False)
    print("weather", len(w), "rows to", w.year.max(), "month", w[w.year == w.year.max()].month.max())
    postcodes(raw)
    (ROOT / "data/about.json").write_text(json.dumps({
        "cell": CELL, "west": WEST, "north": NORTH, "cols": COLS, "rows": ROWS, "regions": region_names, "counties": county_names,
        "on_the_border": np.flatnonzero(use & border(raw)).tolist()}) + "\n")


if __name__ == "__main__":
    main()
