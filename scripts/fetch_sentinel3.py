"""Average Sentinel-3 greenness of England's arable land in every 5 km square, February to August since 2019.

    python scripts/fetch_sentinel3.py mask  --out <folder>/crops
    python scripts/fetch_sentinel3.py green --out <folder>/crops

The greenness is the European SYN V10 product: 1 km, one picture for every ten days or so, from Sentinel-3A and Sentinel-3B. It is used only for the
test in scripts/after_modis.py. No account is needed. Only the part of each file that holds England is read: greenness, red, near infrared and
the status flags. It takes about four minutes a year.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import h5py
import numpy as np
import rasterio
from fetch_greenness import ARABLE, CELL, COLS, CROPLAND, FAST, NORTH, ROWS, WEB, WEST, read_key, search
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT

STEP = 1 / 112  # degrees
GRIDS = {"half": 0.5, "whole": 0.0}  # pixel middles, in pixels from 75 N and 11 W: files of 2019 lie half a pixel off the later ones
TOP, LEFT, HIGH, WIDE = 55.9, -6.5, 680, 940  # the part that holds England, counted from the nearest pixel middle
FINE = 10  # each pixel is split this many times each way to measure its cropland
FIRST_YEAR, LAST_YEAR = 2019, 2026


class Web(io.RawIOBase):
    """A file on the web, read piece by piece."""

    def __init__(self, url):
        self.url, self.at = url, 0
        self.size = int(self.ask(0, 0).headers["Content-Range"].split("/")[1])

    def ask(self, first, last):
        r = WEB.get(self.url, headers={"Range": f"bytes={first}-{last}"}, timeout=120)
        r.raise_for_status()
        return r

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, n, how=0):
        self.at = n + (0, self.at, self.size)[how]
        return self.at

    def readinto(self, b):
        n = min(len(b), self.size - self.at)
        if n <= 0:
            return 0
        b[:n] = self.ask(self.at, self.at + n - 1).content
        self.at += n
        return n


def grid(which):
    """Middles of the pixels we read, on the product's own grid."""
    top, left = np.ceil((75 - TOP) / STEP) + GRIDS[which], np.ceil((LEFT + 11) / STEP) + GRIDS[which]
    return 75 - (top + np.arange(HIGH)) * STEP, -11 + (left + np.arange(WIDE)) * STEP


def mask(out):
    np.savez_compressed(out / "arable_1km.npz", **{which: cells(*grid(which)) for which in GRIDS})


def cells(lat, lon):
    """The 5 km square of every arable pixel of 1 km; -1 for the others."""
    items = {f["id"]: f for f in search("esa-worldcover", bbox=[-6.5, 49.8, 1.9, 55.9]) if "v200" in f["id"] or "2021" in f["id"]}
    key = read_key(next(iter(items.values()))["assets"]["map"]["href"])
    t = Affine(STEP / FINE, 0, lon[0] - STEP / 2, 0, -STEP / FINE, lat[0] + STEP / 2)

    def one(f):
        with rasterio.Env(**FAST), rasterio.open(f"{f['assets']['map']['href']}?{key}") as src, WarpedVRT(
            src, crs="EPSG:4326", transform=t, width=WIDE * FINE, height=HIGH * FINE, resampling=Resampling.nearest, nodata=0
        ) as v:
            return v.read(1)

    got = np.zeros((HIGH * FINE, WIDE * FINE), np.uint8)
    with ThreadPoolExecutor(4) as pool:
        for a in pool.map(one, items.values()):
            np.maximum(got, a, out=got)
    share = (got == CROPLAND).reshape(HIGH, FINE, WIDE, FINE).mean(axis=(1, 3), dtype=np.float32)
    e, n = Transformer.from_crs(4326, 27700, always_xy=True).transform(*np.meshgrid(lon, lat))
    c, r = np.floor((e - WEST) / CELL).astype(int), np.floor((NORTH - n) / CELL).astype(int)
    inside = (c >= 0) & (c < COLS) & (r >= 0) & (r < ROWS)
    cell = np.where(inside & (share >= ARABLE), r * COLS + c, -1).astype(np.int32)
    print(len(items), "WorldCover tiles;", int((cell >= 0).sum()), "arable pixels of 1 km", flush=True)
    return cell


def green(out, years):
    with np.load(out / "arable_1km.npz") as z:
        cells = {which: z[which] for which in GRIDS}
    (out / "sentinel3").mkdir(exist_ok=True)

    def read(href, key, name):
        """One layer over England, in its own units, with NaN where it has no value; the status map comes as it is."""
        with h5py.File(io.BufferedReader(Web(f"{href}?{key}"), 1 << 16)) as h:  # a bigger buffer reads far more than is needed
            la, lo, v = h["latitude"][:], h["longitude"][:], h[next(n for n in h if n.upper() == name)]
            which = "half" if round((75 - la[0]) / STEP * 2) % 2 else "whole"
            lat, lon = grid(which)
            i, j = int(np.abs(la - lat[0]).argmin()), int(np.abs(lo - lon[0]).argmin())
            if max(np.abs(la[i : i + HIGH] - lat).max(), np.abs(lo[j : j + WIDE] - lon).max()) > 0.1 * STEP:
                raise SystemExit(f"The grid of {href} is not the one we expect.")
            a = v[i : i + HIGH, j : j + WIDE][cells[which] >= 0]
            base = h.attrs.get("processing_baseline", b"")
            if name != "SM":
                scale, plus = (float(np.ravel(v.attrs[k])[0]) if k in v.attrs else d for k, d in (("scale_factor", 1.0), ("add_offset", 0.0)))
                a = np.where(a == np.ravel(v.attrs["_FillValue"])[0], np.nan, a * scale + plus)
            return a, cells[which][cells[which] >= 0], base.decode() if isinstance(base, bytes) else str(base)

    def one(job):
        sat, first, last, assets, key = job
        ndvi, cell, base = read(assets["ndvi"]["href"], key, "NDVI")
        flags, red, near = (read(assets[k]["href"], key, k.upper())[0] for k in ("sm", "b2", "b3"))
        clear = ((flags & 0b111) == 0) & ((flags & 0b1100000) == 0b1100000)  # no cloud, shadow, snow or doubt, and good red and near infrared
        with np.errstate(all="ignore"):
            bands = np.where((red > 0) & (near > 0), (near - red) / (near + red), np.nan)
        out = {}
        for name, v, use in (("all", ndvi, ndvi > -0.08), ("clear", ndvi, clear & (ndvi > -0.08)), ("bands", bands, clear)):
            ok = use & np.isfinite(v)
            out[f"total_{name}"], out[f"count_{name}"] = np.bincount(cell[ok], v[ok], minlength=ROWS * COLS), np.bincount(cell[ok], minlength=ROWS * COLS)
        return sat, first, last, base, out

    for year in years:
        path = out / f"sentinel3/{year}.npz"
        if path.exists():
            continue
        t0, jobs = time.time(), {}
        for f in sorted(search("sentinel-3-synergy-v10-l2-netcdf", bbox=[-5.5, 50.2, 1.6, 55.5], datetime=f"{year}-02-01T00:00:00Z/{year}-08-20T23:59:59Z"), key=lambda f: f["assets"]["ndvi"]["href"]):
            p = f["properties"]
            first, last = (dt.datetime.fromisoformat(p[k][:19]) for k in ("start_datetime", "end_datetime"))
            jobs[p["platform"][-2:], first] = last, f["assets"]  # the newest version wins
        key = read_key(next(iter(jobs.values()))[1]["ndvi"]["href"])
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(one, [(s, a, b, assets, key) for (s, a), (b, assets) in sorted(jobs.items())]))
        # first and last whole day of the year each picture covers
        day = lambda t, up: (t - dt.datetime(year, 1, 1)).days + 1 + (1 if up and t.hour >= 12 else 0) - (1 if not up and t.hour < 23 else 0)  # noqa: E731
        np.savez_compressed(
            path, satellite=[g[0] for g in got], first=[day(g[1], True) for g in got], last=[day(g[2], False) for g in got], baseline=[g[3] for g in got],
            **{k: np.stack([g[4][k] for g in got]).astype(np.float32 if k.startswith("total") else np.int32) for k in got[0][4]},
        )
        print(year, len(got), "files", sorted({g[3] for g in got}), f"{time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=["mask", "green"])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--years", nargs="*", type=int, default=list(range(FIRST_YEAR, LAST_YEAR + 1)))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    mask(a.out) if a.what == "mask" else green(a.out, a.years)
