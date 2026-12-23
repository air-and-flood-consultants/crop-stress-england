"""Average greenness of England's arable land in every 5 km square, every spring and summer since 2000.

    python scripts/fetch_greenness.py mask   --out <folder>/crops
    python scripts/fetch_greenness.py green  --out <folder>/crops
    python scripts/fetch_greenness.py green  --out <folder>/crops --years 2026

The greenness is NASA's MODIS 16-day vegetation index (NDVI) at 250 m, from the Terra satellite and, from 2002, Aqua as well, which gives a
new picture every eight days. Arable land comes from the European Space Agency's WorldCover 2021 map. No account is needed. The green step
reads several GB over the network and keeps a few MB.
"""

from __future__ import annotations

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
import requests
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API = "https://planetarycomputer.microsoft.com/api"
SINUSOIDAL = "+proj=sinu +lon_0=0 +x_0=0 +y_0=0 +R=6371007.181 +units=m +no_defs"
PIXEL = 231.65635826395834
WINDOWS = {"h17v03": Window(3000, 1900, 1800, 2900), "h18v03": Window(0, 1900, 600, 2900)}  # the part of each tile that holds England
CORNER = {"h17v03": (-4800 * PIXEL, 6671703.118), "h18v03": (0.0, 6671703.118)}
CELL, WEST, NORTH, COLS, ROWS = 5_000, 80_000, 660_000, 116, 132  # 5 km squares on the National Grid
ARABLE = 0.7  # a 250 m pixel counts as arable when at least this share of it is cropland
CROPLAND = 40  # WorldCover class
FIRST, LAST = 49, 209  # days of the year: mid February to the end of July

WEB = requests.Session()
WEB.mount("https://", HTTPAdapter(max_retries=Retry(6, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=None), pool_maxsize=8))
FAST = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=6, GDAL_HTTP_RETRY_DELAY=2, GDAL_CACHEMAX=128)


def search(collection, **q):
    out, body = [], {"collections": [collection], "limit": 250, **q}
    while body:
        r = WEB.post(f"{API}/stac/v1/search", json=body, timeout=90)
        r.raise_for_status()
        d = r.json()
        out += d["features"]
        body = next((n["body"] for n in d.get("links", []) if n["rel"] == "next"), None)
    return out


def read_key(href):
    return WEB.get(f"{API}/sas/v1/sign", params={"href": href}, timeout=60).json()["href"].split("?", 1)[1]


def place(tile):
    w = WINDOWS[tile]
    x0, y0 = CORNER[tile]
    return Affine(PIXEL, 0, x0 + w.col_off * PIXEL, 0, -PIXEL, y0 - w.row_off * PIXEL), int(w.width), int(w.height)


def mask(out):
    """Share of cropland in each 250 m pixel, and the 5 km square each pixel falls in."""
    items = {f["id"]: f for f in search("esa-worldcover", bbox=[-6.5, 49.8, 1.8, 55.9]) if "v200" in f["id"] or "2021" in f["id"]}
    print(len(items), "WorldCover tiles", flush=True)
    href = lambda f: f["assets"]["map"]["href"]  # noqa: E731
    key = read_key(href(next(iter(items.values()))))
    keep = {}
    for tile in WINDOWS:
        t, w, h = place(tile)
        fine = 8
        got = np.zeros((h * fine, w * fine), np.uint8)

        def one(f):
            with rasterio.Env(**FAST), rasterio.open(f"{href(f)}?{key}") as src, WarpedVRT(
                src, crs=SINUSOIDAL, transform=t * Affine.scale(1 / fine), width=w * fine, height=h * fine, resampling=Resampling.nearest, nodata=0
            ) as v:
                return v.read(1)

        with ThreadPoolExecutor(2) as pool:
            for a in pool.map(one, items.values()):
                np.maximum(got, a, out=got)
        share = (got == CROPLAND).reshape(h, fine, w, fine).mean(axis=(1, 3), dtype=np.float32)
        x = t.c + (np.arange(w) + 0.5) * PIXEL
        y = t.f - (np.arange(h) + 0.5) * PIXEL
        e, n = Transformer.from_crs(SINUSOIDAL, 27700, always_xy=True).transform(*np.meshgrid(x, y))
        c, r = np.floor((e - WEST) / CELL).astype(int), np.floor((NORTH - n) / CELL).astype(int)
        inside = (c >= 0) & (c < COLS) & (r >= 0) & (r < ROWS)
        keep[f"{tile}_cell"] = np.where(inside & (share >= ARABLE), r * COLS + c, -1).astype(np.int32)
        keep[f"{tile}_share"] = np.round(share * 200).astype(np.uint8)
        print(tile, f"{(keep[f'{tile}_cell'] >= 0).mean():.1%} of the window is arable", flush=True)
    np.savez_compressed(out / "arable.npz", **keep)


def green(out, years):
    m = np.load(out / "arable.npz")
    (out / "green").mkdir(exist_ok=True)
    for year in years:
        path = out / f"green/{year}.npz"
        if path.exists() and year != max(years):
            continue
        t0 = time.time()
        items = search("modis-13Q1-061", bbox=[-5.5, 50.2, 1.6, 55.5], datetime=f"{year}-02-01T00:00:00Z/{year}-08-31T23:59:59Z")
        newest = {}  # some pictures were processed twice
        for f in sorted(items, key=lambda f: f["id"].rsplit(".", 1)[-1]):
            sat, when, tile = f["id"].split(".")[:3]
            if tile in WINDOWS and when[1:5] == str(year) and FIRST <= int(when[5:]) <= LAST:
                newest[sat[:3], int(when[5:]), tile] = f["assets"]["250m_16_days_NDVI"]["href"], f["assets"]["250m_16_days_pixel_reliability"]["href"]
        jobs = [(*k, *v) for k, v in sorted(newest.items())]
        if not jobs:
            print(year, "nothing", flush=True)
            continue
        key = read_key(jobs[0][3])

        def one(j):
            sat, day, tile, ndvi, trust = j
            with rasterio.Env(**FAST):
                with rasterio.open(f"{ndvi}?{key}") as a, rasterio.open(f"{trust}?{key}") as b:
                    v, q = a.read(1, window=WINDOWS[tile]), b.read(1, window=WINDOWS[tile])
            cell = m[f"{tile}_cell"]
            ok = (cell >= 0) & (v > -2000) & (v <= 10000) & ((q == 0) | (q == 1))  # good or usable, not snow or cloud
            n = np.bincount(cell[ok], minlength=ROWS * COLS)
            return (sat, day), np.bincount(cell[ok], v[ok] / 10000, minlength=ROWS * COLS), n

        total, count = {}, {}
        with ThreadPoolExecutor(6) as pool:
            for k, s, n in pool.map(one, jobs):
                total[k] = total.get(k, 0) + s
                count[k] = count.get(k, 0) + n
        keys = sorted(total)
        np.savez_compressed(
            path, satellite=[k[0] for k in keys], day=[k[1] for k in keys],
            total=np.stack([total[k] for k in keys]).astype(np.float32), count=np.stack([count[k] for k in keys]).astype(np.int32),
        )
        print(year, len(jobs), "files", len(keys), "dates", f"{time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=["mask", "green"])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--years", nargs="*", type=int, default=list(range(2000, 2027)))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    mask(a.out) if a.what == "mask" else green(a.out, a.years)
