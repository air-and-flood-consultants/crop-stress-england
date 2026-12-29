"""Regions, crops and dates, and the harvest model: a straight line from how green the fields are to how the harvest will turn out."""

from __future__ import annotations

import warnings

import numpy as np

REGIONS = {
    "North East": {"official": "north east", "weather": "England_E_and_NE"},
    "North West": {"official": "north west", "weather": "England_NW_and_N_Wales"},
    "Yorkshire and The Humber": {"official": "yorkshire", "weather": "England_E_and_NE"},
    "East Midlands": {"official": "east midlands", "weather": "Midlands"},
    "West Midlands": {"official": "west midlands", "weather": "Midlands"},
    "East of England": {"official": "eastern", "weather": "East_Anglia"},
    "South East": {"official": "south east", "weather": "England_SE_and_Central_S"},
    "South West": {"official": "south west", "weather": "England_SW_and_S_Wales"},
}
CROPS = ("wheat", "winter barley", "spring barley", "oilseed rape")
PARTS = {"late winter": (49, 65), "early spring": (73, 97), "late spring": (105, 129), "early summer": (137, 153)}
"""Blocks of satellite pictures, by the first day of the year each 16-day picture covers."""
KNOWN_BY = {"1 April": (1, 3), "1 May": (2, 4), "1 June": (3, 5), "1 July": (4, 6)}
"""What is in hand on each date: how many of the blocks above, and the last full month of weather. Pictures take about a week to arrive."""
FORECAST = {"wheat": ("1 June", "1 July"), "oilseed rape": ("1 May", "1 June", "1 July")}
"""The crops and dates where the forecast beat the average of earlier years whichever tree method was used. The tool refuses the others."""
POOR = 0.10  # a poor harvest is at least this far below the average of the years before
PENALTIES = np.logspace(0, 4, 17)
TERRA_LAST_YEAR = 2026  # NASA's Terra stopped collecting on 1 December 2026; Aqua goes on alone until it stops too


def is_terra(day):
    """Whether the 16-day picture that starts on this day of the year is Terra's. Its pictures start on days 1, 17, 33 ..., Aqua's on days 9, 25, 41 ..."""
    return day % 16 == 1


def blocks(green, days, known_by, use):
    """How much greener or browner than normal each block of pictures was: region x year x block.

    Every date is compared with its own average over the years marked in ``use``, so a year with only late pictures in a block does not look
    greener than it was. A block with no clear picture takes the value of the block before it, or normal if there is none. Later pictures
    are never used.
    """
    days = np.asarray(days)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # some dates have no clear picture at all
        apart = green - np.nanmean(green[:, use], axis=1, keepdims=True)
        out, before = [], np.zeros(green.shape[:2])
        for first, last in list(PARTS.values())[: KNOWN_BY[known_by][0]]:
            v = np.nanmean(apart[..., (days >= first) & (days <= last)], axis=-1)
            before = np.where(np.isfinite(v), v, before)
            out.append(before)
    return np.stack(out, axis=-1)


def _solve(x, t, penalty):
    return np.linalg.solve(x.T @ x + penalty * np.eye(x.shape[1]), x.T @ t)


class Line:
    """Ridge regression without a constant: inputs and target are differences from each region's own average.

    How hard the weights are held back is settled by leaving out one year at a time, because regions in the same year are not separate facts.
    """

    def fit(self, x, t, year):
        self.spread = x.std(axis=0) + 1e-9
        z, best = x / self.spread, np.inf
        for p in PENALTIES:
            miss = 0.0
            for q in np.unique(year):
                k = year != q
                miss += np.abs(t[~k] - z[~k] @ _solve(z[k], t[k], p)).sum()
            if miss < best:
                best, self.penalty = miss, p
        self.weights = _solve(z, t, self.penalty)
        return self

    def predict(self, x):
        return (x / self.spread) @ self.weights


def forecast(x, target, years, upto, model=Line):
    """Forecast the harvest of one year in every region from the years before it.

    ``x`` takes a mark of the years it may learn from and returns region x year x input. ``target`` is region x year, in tonnes per hectare.
    Nothing about harvests from ``upto`` or later is used. Returns the forecast and the average of the years before.
    """
    years = np.asarray(years)
    use, now = years < upto, int(np.flatnonzero(years == upto)[0])
    normal = np.nanmean(target[:, use], axis=1)
    if model is None:
        return normal, normal
    x = x(use)
    middle = np.nanmean(x[:, use], axis=1)
    a = (x[:, use] - middle[:, None]).reshape(-1, x.shape[-1])
    t = (target[:, use] / normal[:, None] - 1).ravel()
    year = np.tile(years[use], len(x))
    k = np.isfinite(t) & np.isfinite(a).all(axis=1)
    m = model().fit(a[k], t[k], year[k])
    return normal * (1 + m.predict(x[:, now] - middle)), normal


def rank(values, axis=0):
    """Share of the other years that were greener on the same date: 1 means the brownest on record, 0 the greenest."""
    v = np.moveaxis(np.asarray(values, float), axis, 0)
    n = np.isfinite(v).sum(axis=0) - 1
    out = np.full(v.shape, np.nan)
    for i in range(len(v)):
        with np.errstate(all="ignore"):
            out[i] = np.where(np.isfinite(v[i]) & (n > 0), (v > v[i]).sum(axis=0) / np.maximum(n, 1), np.nan)
    return np.moveaxis(out, 0, axis)
