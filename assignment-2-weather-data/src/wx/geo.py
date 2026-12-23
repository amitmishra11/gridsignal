"""Regions, grid nodes and grid->region area weights."""
import json
import math
from functools import lru_cache

from shapely.geometry import box, shape
from shapely.ops import unary_union

from . import config as C


@lru_cache(maxsize=1)
def regions():
    with open(C.BOUNDARIES, encoding="utf-8-sig") as f:
        fc = json.load(f)
    out = {}
    for ft in fc["features"]:
        p = ft["properties"]
        out[p["region_id"]] = {**p, "geom": shape(ft["geometry"])}
    return out


def snap(x):
    return round(round(x / C.STEP) * C.STEP, 4)


def cell(lat, lon):
    h = C.STEP / 2
    return box(lon - h, lat - h, lon + h, lat + h)


@lru_cache(maxsize=1)
def nodes():
    """All 0.25 deg nodes whose cell intersects a state polygon (sorted)."""
    found = set()
    for rid in C.STATES:
        g = regions()[rid]["geom"]
        w, s, e, n = g.bounds
        lat = snap(s) - C.STEP
        while lat <= n + C.STEP:
            lon = snap(w) - C.STEP
            while lon <= e + C.STEP:
                if cell(lat, lon).intersects(g):
                    found.add((round(lat, 4), round(lon, 4)))
                lon += C.STEP
            lat += C.STEP
    return sorted(found)


@lru_cache(maxsize=1)
def weights():
    """{region_id: {(lat, lon): w}} with w = share of the region's (cos-lat weighted) area in that cell.

    Only the part of a cell that is inside the region counts, so a coastal cell that is mostly sea
    contributes in proportion to its land share. A region with no overlap (not expected) falls back to
    the nearest node so it never silently returns nothing."""
    node_list = nodes()
    out = {}
    for rid, r in regions().items():
        g = r["geom"]
        raw = {}
        for lat, lon in node_list:
            a = cell(lat, lon).intersection(g).area
            if a > 0:
                raw[(lat, lon)] = a * math.cos(math.radians(lat))
        if not raw:
            c = g.representative_point()
            nn = min(node_list, key=lambda n: (n[0] - c.y) ** 2 + (n[1] - c.x) ** 2)
            raw = {nn: 1.0}
        tot = sum(raw.values())
        out[rid] = {k: v / tot for k, v in raw.items()}
    return out


def coverage(rid):
    """Fraction of the region's area inside the union of requested cells (sanity check)."""
    g = regions()[rid]["geom"]
    u = unary_union([cell(la, lo) for la, lo in nodes()])
    return g.intersection(u).area / g.area


def locate(lat, lon):
    """Most specific region containing the point, or None."""
    from shapely.geometry import Point
    p = Point(lon, lat)
    hit = [r for r in regions().values() if r["geom"].contains(p)]
    hit.sort(key=lambda r: 0 if r["level"] == "district" else 1)
    return hit[0]["region_id"] if hit else None
