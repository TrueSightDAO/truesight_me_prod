#!/usr/bin/env python3
"""Build sunmint/plots/wayback.json: dated Esri World Imagery Wayback pictures per plot.

Esri keeps every past release of its World Imagery basemap ("Wayback"). Each release
carries a metadata layer saying which source picture (capture date, sensor, resolution)
covers a point. For each Sunmint plot this script asks every release which picture covers
the plot's centre, keeps one release per distinct capture date (the newest release that
still shows that capture, so it carries Esri's latest processing), and writes:

  {"generated_at": ..., "plots": {plot_id: {"bbox": [w,s,e,n], "ring": [[lng,lat],...],
     "z": 17, "captures": [{"date": "YYYY-MM-DD", "res_m": 0.5, "provider": "Maxar",
                   "sensor": "WV02", "release": 12718}, ...oldest first]}}}

The plots page draws each capture from public Wayback tiles with the plot outline on top.

Usage: python3 scripts/build_wayback_index.py [--out sunmint/plots/wayback.json] [--only ID ...]
Standard library only. Safe to re-run; it overwrites the output.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PLOTS_URL = "https://raw.githubusercontent.com/TrueSightDAO/sunmint/main/plots/index.geojson"
CONFIG_URL = "https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json"
UA = {"User-Agent": "Mozilla/5.0 (sunmint-wayback-index)"}
MAX_ZOOM = 17            # deepest zoom the page draws
MIN_SPAN_DEG = 0.0016    # ~180 m: small plots keep some surroundings in view
VIEW_PAD = 0.75          # half-side of the square view, as a share of the plot's larger span
MAX_VIEW_PX = 768        # the view must fit in about 3x3 tiles
MAX_RES_M = 3.0          # coarser fallback imagery (e.g. 15 m Terracolor) shows nothing at plot scale
MIN_TILE_BYTES = 1000    # smaller tiles are Esri's blank "no data" tiles
MAX_RING_POINTS = 80


def get(url, timeout=40):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return b""


def get_json(url):
    b = get(url)
    try:
        return json.loads(b) if b else None
    except ValueError:
        return None


def tile_xy(lat, lng, z):
    n = 2 ** z
    x = int((lng + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def outer_ring(geom):
    if not geom:
        return None
    if geom.get("type") == "Polygon":
        return geom["coordinates"][0]
    if geom.get("type") == "MultiPolygon":
        # largest outer ring by vertex span
        rings = [p[0] for p in geom["coordinates"] if p and p[0]]
        return max(rings, key=lambda r: (max(c[0] for c in r) - min(c[0] for c in r)) *
                   (max(c[1] for c in r) - min(c[1] for c in r))) if rings else None
    return None


def thin(ring, n=MAX_RING_POINTS):
    if len(ring) <= n:
        return ring
    step = len(ring) / float(n)
    out = [ring[int(i * step)] for i in range(n)]
    if out[-1] != ring[-1]:
        out.append(ring[-1])
    return out


def view_zoom(bbox):
    """Zoom the page draws this plot at. MUST match wbView() in sunmint/plots/index.html:
    the deepest zoom <= MAX_ZOOM at which the padded square view fits in MAX_VIEW_PX."""
    half = max(bbox[2] - bbox[0], bbox[3] - bbox[1], MIN_SPAN_DEG) * VIEW_PAD
    z = MAX_ZOOM
    while z > 12 and (2 * half) / 360.0 * 256 * 2 ** z > MAX_VIEW_PX:
        z -= 1
    return z


def release_meta(release, lat, lng, z):
    """(release_num, release_date, tile_md5, tile_len, attrs|None) for one release at zoom z."""
    num, r = release
    rel_date = r["itemTitle"].split("Wayback ")[-1].rstrip(")")
    x, y = tile_xy(lat, lng, z)
    t = get(r["itemURL"].replace("{level}", str(z)).replace("{row}", str(y)).replace("{col}", str(x)))
    attrs = None
    q = urllib.parse.urlencode({
        "geometry": "%s,%s" % (lng, lat), "geometryType": "esriGeometryPoint", "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects", "outFields": "SRC_DATE,SRC_RES,SRC_DESC,NICE_DESC",
        "returnGeometry": "false", "f": "json"})
    # Metadata layer N describes what the tiles show at zoom 23-N (layer 6 = 1.2 m = z17).
    # Esri falls back to coarser imagery where none exists at that scale, so do we.
    for lyr in range(23 - z, 14):
        j = get_json("%s/%s/query?%s" % (r["metadataLayerUrl"], lyr, q)) or {}
        feats = j.get("features") or []
        if feats:
            attrs = feats[0].get("attributes") or {}
            break
    return int(num), rel_date, hashlib.md5(t).hexdigest(), len(t), attrs


def captures_for(lat, lng, z, config):
    with ThreadPoolExecutor(12) as ex:
        rows = list(ex.map(lambda kv: release_meta(kv, lat, lng, z), config.items()))
    best = {}  # capture date -> newest release that shows it
    for num, rel_date, _md5, n, a in rows:
        if n < MIN_TILE_BYTES or not a or not a.get("SRC_DATE"):
            continue
        if a.get("SRC_RES") not in (None, "") and float(a["SRC_RES"]) > MAX_RES_M:
            continue
        s = str(int(a["SRC_DATE"]))
        cap = "%s-%s-%s" % (s[:4], s[4:6], s[6:8])
        cur = best.get(cap)
        if cur is None or rel_date > cur["_rel"]:
            res = a.get("SRC_RES")
            best[cap] = {
                "date": cap,
                "res_m": round(float(res), 2) if res not in (None, "") else None,
                "provider": (a.get("NICE_DESC") or "").strip() or None,
                "sensor": (a.get("SRC_DESC") or "").strip() or None,
                "release": num,
                "_rel": rel_date,
            }
    out = sorted(best.values(), key=lambda c: c["date"])
    for c in out:
        c.pop("_rel", None)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sunmint/plots/wayback.json")
    ap.add_argument("--only", nargs="*", help="plot_ids to (re)build; others kept from --out")
    args = ap.parse_args()

    plots = get_json(PLOTS_URL)
    config = get_json(CONFIG_URL)
    if not plots or not config:
        sys.exit("could not load plots geojson or wayback config")

    prev = {}
    if args.only:
        try:
            prev = json.load(open(args.out)).get("plots", {})
        except (OSError, ValueError):
            prev = {}

    result = dict(prev)
    for f in plots.get("features", []):
        p = f.get("properties") or {}
        pid = p.get("plot_id")
        ring = outer_ring(f.get("geometry"))
        if not pid or not ring:
            print("skip %s (no geometry)" % pid, file=sys.stderr)
            continue
        if args.only and pid not in args.only:
            continue
        lngs = [c[0] for c in ring]
        lats = [c[1] for c in ring]
        bbox = [min(lngs), min(lats), max(lngs), max(lats)]
        lat, lng = (bbox[1] + bbox[3]) / 2, (bbox[0] + bbox[2]) / 2
        z = view_zoom(bbox)
        caps = captures_for(lat, lng, z, config)
        result[pid] = {
            "bbox": [round(v, 6) for v in bbox],
            "z": z,
            "ring": [[round(c[0], 6), round(c[1], 6)] for c in thin(ring)],
            "captures": caps,
        }
        print("%-40s z%d %d captures %s" % (pid, z, len(caps), " ".join(c["date"][:7] for c in caps)), file=sys.stderr)

    doc = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Esri World Imagery Wayback (https://livingatlas.arcgis.com/wayback/)",
        "tile_url": "https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/{release}/{z}/{y}/{x}",
        "plots": dict(sorted(result.items())),
    }
    with open(args.out, "w") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")


if __name__ == "__main__":
    main()
