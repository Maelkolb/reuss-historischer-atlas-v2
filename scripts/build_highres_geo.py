#!/usr/bin/env python3
"""High-resolution historical cartography builder for Reuss 1870 GIS Atlas v2.

Stages:
  --fetch    Fetch & cache Terrarium DEM z=11 tiles and OSM Overpass data
  --dem      Build Swiss shaded relief WebPs, 50 m contours, hypsometric bands,
             140x140 interactive DEM grid, and z=11 geotransect
  --fluren   Build organic 1870 Fluren + dissolved territories, Justizämter,
             Parochien, geology, and dialect zones
  --forests  Build organic real woodlands for 26 Brückner Forstreviere + high-res
             rivers, ponds, and watershed divide
  --qa       Validate topology and generate multi-panel QA inspection figure
  --all      Run all stages sequentially
"""

import os
os.environ["MPLBACKEND"] = "Agg"

import argparse
import json
import math
import pathlib
import re
import time
import unicodedata
from collections import Counter, defaultdict

import contourpy
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import requests
from PIL import Image
from scipy import ndimage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
    box,
    mapping,
    shape,
)
from shapely.ops import linemerge, polygonize, unary_union
from shapely.prepared import prep
from shapely.validation import make_valid

ROOT = pathlib.Path(__file__).resolve().parent.parent
V1_ROOT = pathlib.Path(r"C:\Users\totom\Projects\reuss-historischer-atlas")
CACHE_DIR = ROOT / "cache"
TERRARIUM_DIR = CACHE_DIR / "terrarium_z11"
GEO_DIR = ROOT / "geo"
IMG_DIR = ROOT / "site" / "img"
QA_DEFAULT_PATH = pathlib.Path(
    r"C:\Users\totom\.gemini\antigravity\brain\db10d195-f98a-4f9a-873e-d4d1617929ae\highres_cartography_qa.png"
)

OVERPASS_URLS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Terrarium z=11 bounds: 50.25–51.05 N, 11.20–12.40 E
DEM_BOUNDS = (50.25, 11.20, 51.05, 12.40)  # (south, west, north, east)
DEM_ZOOM = 11

# Compact interactive DEM elevation profile grid bounds: 50.30–51.00 N, 11.38–12.22 E
DEM_GRID_BOUNDS = (50.30, 11.38, 51.00, 12.22)
DEM_GRID_ROWS = 140
DEM_GRID_COLS = 140

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Reuss-1870-Historical-GIS-Atlas-v2/1.0 (https://github.com/Maelkolb/reuss-historischer-atlas-v2)"
})


# ---------------------------------------------------------------------------
# Coordinate, Normalization & GeoJSON Utilities
# ---------------------------------------------------------------------------
def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("ß", "ss").replace("ae", "a").replace("oe", "o").replace("ue", "u")
    return re.sub(r"[^a-z0-9]+", "", s)


def lon_lat_to_tile_float(lon: float, lat: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def lon_lat_to_tile(lon: float, lat: float, z: int) -> tuple[int, int]:
    xf, yf = lon_lat_to_tile_float(lon, lat, z)
    return int(math.floor(xf)), int(math.floor(yf))


def tile_to_lon_lat(x: float, y: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n)))
    lat = math.degrees(lat_rad)
    return lon, lat


def area_km2(geom) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    c = geom.centroid
    lat_rad = math.radians(c.y)
    kx = 111.320 * math.cos(lat_rad)
    ky = 111.240
    return float(geom.area * kx * ky)


def round_coords(obj, decimals: int = 4):
    if isinstance(obj, (list, tuple)):
        if len(obj) >= 2 and isinstance(obj[0], (int, float)) and isinstance(obj[1], (int, float)):
            return [round(float(obj[0]), decimals), round(float(obj[1]), decimals)]
        return [round_coords(x, decimals) for x in obj]
    return obj


def geom_to_geojson(geom, decimals: int = 4) -> dict:
    m = mapping(geom)
    if "coordinates" in m:
        m["coordinates"] = round_coords(m["coordinates"], decimals)
    elif "geometries" in m:
        for g in m["geometries"]:
            if "coordinates" in g:
                g["coordinates"] = round_coords(g["coordinates"], decimals)
    return m


def write_geojson(path: pathlib.Path, features: list[dict], decimals: int = 4, extra: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {"type": "FeatureCollection", "features": features}
    if extra:
        out.update(extra)
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    print(f"  -> Wrote {path.name}: {len(features)} features, {path.stat().st_size / 1024:.1f} KB")


def clean_poly(geom):
    if geom is None or geom.is_empty:
        return Polygon()
    if not geom.is_valid:
        geom = make_valid(geom)
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty]
        geom = unary_union(polys) if polys else Polygon()
    elif geom.geom_type not in ("Polygon", "MultiPolygon"):
        return Polygon()
    if not geom.is_valid:
        geom = geom.buffer(0)
    return geom


def drop_tiny_holes(geom, min_hole_km2: float = 0.015):
    """Remove microscopic sliver holes while preserving real enclaves like Röpsen."""
    geom = clean_poly(geom)
    if geom.is_empty:
        return geom
    if geom.geom_type == "Polygon":
        holes = [r for r in geom.interiors if area_km2(Polygon(r)) >= min_hole_km2]
        return clean_poly(Polygon(geom.exterior, holes))
    if geom.geom_type == "MultiPolygon":
        parts = []
        for p in geom.geoms:
            holes = [r for r in p.interiors if area_km2(Polygon(r)) >= min_hole_km2]
            parts.append(Polygon(p.exterior, holes))
        return clean_poly(MultiPolygon(parts))
    return geom


def rel_to_poly(el: dict):
    """Assemble an OSM relation or closed way (with `out geom`) into a valid Shapely polygon."""
    etype = el.get("type")
    if etype == "way":
        pts = el.get("geometry", [])
        if len(pts) < 4:
            return None
        coords = [(pt["lon"], pt["lat"]) for pt in pts]
        if coords[0] != coords[-1]:
            if math.hypot(coords[0][0] - coords[-1][0], coords[0][1] - coords[-1][1]) > 0.002:
                return None
            coords.append(coords[0])
        p = clean_poly(Polygon(coords))
        return p if not p.is_empty else None

    out_lines, in_lines = [], []
    for m in el.get("members", []):
        if m.get("type") != "way" or "geometry" not in m:
            continue
        pts = m["geometry"]
        if len(pts) < 2:
            continue
        ls = LineString([(pt["lon"], pt["lat"]) for pt in pts])
        if m.get("role") == "inner":
            in_lines.append(ls)
        else:
            out_lines.append(ls)
    if not out_lines:
        return None
    outers = list(polygonize(out_lines))
    if not outers:
        return None
    geom = unary_union(outers)
    if in_lines:
        inners = list(polygonize(in_lines))
        if inners:
            geom = geom.difference(unary_union(inners))
    geom = clean_poly(geom)
    return geom if not geom.is_empty else None


def chaikin_smooth(coords: list[tuple[float, float]], iterations: int = 2, closed: bool = False) -> list[tuple[float, float]]:
    if len(coords) < 3:
        return coords
    pts = list(coords)
    for _ in range(iterations):
        if len(pts) < 3:
            break
        if closed:
            ring = pts[:-1] if pts[0] == pts[-1] else pts
            n = len(ring)
            nxt = []
            for i in range(n):
                p0 = ring[i]
                p1 = ring[(i + 1) % n]
                nxt.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
                nxt.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
            nxt.append(nxt[0])
            pts = nxt
        else:
            nxt = [pts[0]]
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                nxt.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
                nxt.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
            nxt.append(pts[-1])
            pts = nxt
    return pts


# ---------------------------------------------------------------------------
# Stage 1: Fetch & Cache External Open Data
# ---------------------------------------------------------------------------
def fetch_terrarium_tiles() -> None:
    TERRARIUM_DIR.mkdir(parents=True, exist_ok=True)
    south, west, north, east = DEM_BOUNDS
    x0, y0 = lon_lat_to_tile(west, north, DEM_ZOOM)
    x1, y1 = lon_lat_to_tile(east, south, DEM_ZOOM)
    total = (x1 - x0 + 1) * (y1 - y0 + 1)
    print(f"[DEM] z={DEM_ZOOM} tiles x={x0}..{x1}, y={y0}..{y1} ({total} tiles)")
    fetched, cached = 0, 0
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            out = TERRARIUM_DIR / f"{x}_{y}.png"
            if out.exists() and out.stat().st_size > 100:
                cached += 1
                continue
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{DEM_ZOOM}/{x}/{y}.png"
            for attempt in range(3):
                try:
                    r = SESSION.get(url, timeout=30)
                    r.raise_for_status()
                    out.write_bytes(r.content)
                    fetched += 1
                    break
                except Exception as exc:
                    if attempt == 2:
                        raise RuntimeError(f"Failed fetching {url}: {exc}") from exc
                    time.sleep(1.5 * (attempt + 1))
    print(f"[DEM] Complete: {fetched} downloaded, {cached} cached")


def overpass_query(query: str, cache_path: pathlib.Path, label: str) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if cache_path.exists() and cache_path.stat().st_size > 200:
        print(f"[OSM:{label}] Loaded from cache: {cache_path.name} ({cache_path.stat().st_size / 1024:.1f} KB)")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    last_err = None
    for url in OVERPASS_URLS:
        for attempt in range(3):
            try:
                print(f"[OSM:{label}] Requesting from {url} (attempt {attempt + 1})...")
                r = SESSION.post(url, data={"data": query}, timeout=180)
                if r.status_code in (429, 502, 503, 504):
                    time.sleep(8 * (attempt + 1))
                    continue
                r.raise_for_status()
                data = r.json()
                cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                print(f"[OSM:{label}] Saved {len(data.get('elements', []))} elements ({cache_path.stat().st_size / 1024:.1f} KB)")
                time.sleep(2.5)
                return data
            except Exception as exc:
                last_err = exc
                time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Overpass query failed for {label}: {last_err}")


def fetch_osm_data() -> None:
    overpass_query(
        '[out:json][timeout:120];(relation["boundary"="administrative"]["admin_level"~"^(8|9|10)$"](50.32,11.40,51.02,12.25););out geom;',
        CACHE_DIR / "overpass_admin.json",
        "admin",
    )
    overpass_query(
        '[out:json][timeout:90];(relation["boundary"="administrative"]["admin_level"~"^(6|11)$"](50.78,11.95,50.98,12.22);relation["place"~"^(suburb|quarter|village)$"](50.78,11.95,50.98,12.22);way["place"~"^(suburb|quarter|village)$"](50.78,11.95,50.98,12.22););out geom;',
        CACHE_DIR / "overpass_gera_admin.json",
        "gera_admin",
    )
    for name, (s, w, n, e) in [
        ("gera", (50.78, 11.82, 50.99, 12.24)),
        ("reichenfels_schleiz", (50.56, 11.68, 50.79, 12.16)),
        ("oberland_west", (50.36, 11.42, 50.60, 11.74)),
        ("oberland_east", (50.36, 11.73, 50.58, 12.04)),
    ]:
        q = f'[out:json][timeout:120];(way["landuse"="forest"]({s},{w},{n},{e});relation["landuse"="forest"]({s},{w},{n},{e});way["natural"="wood"]({s},{w},{n},{e});relation["natural"="wood"]({s},{w},{n},{e}););out geom;'
        overpass_query(q, CACHE_DIR / f"overpass_forests_{name}.json", f"forests_{name}")

    overpass_query(
        '[out:json][timeout:120];(way["waterway"="river"](50.34,11.38,51.02,12.26);way["waterway"="stream"]["name"](50.36,11.42,51.00,12.24););out geom;',
        CACHE_DIR / "overpass_rivers.json",
        "rivers",
    )
    overpass_query(
        '[out:json][timeout:120];(way["natural"="water"]["water"~"^(pond|lake|fishpond)$"](50.36,11.42,51.00,12.24);way["natural"="water"][!"water"](50.56,11.68,50.74,11.90);relation["natural"="water"]["water"~"^(pond|lake|fishpond)$"](50.36,11.42,51.00,12.24););out geom;',
        CACHE_DIR / "overpass_ponds.json",
        "ponds",
    )


# ---------------------------------------------------------------------------
# Stage 2: High-Resolution DEM z=11, Swiss Hillshade, Contours, Grid, Transect
# ---------------------------------------------------------------------------
class TerrariumDEM:
    def __init__(self, elev: np.ndarray, px_x0: int, px_y0: int, zoom: int = DEM_ZOOM):
        self.elev = elev
        self.px_x0 = px_x0
        self.px_y0 = px_y0
        self.zoom = zoom
        self.h, self.w = elev.shape
        west, north = tile_to_lon_lat(px_x0 / 256.0, px_y0 / 256.0, zoom)
        east, south = tile_to_lon_lat((px_x0 + self.w) / 256.0, (px_y0 + self.h) / 256.0, zoom)
        self.bounds = (south, west, north, east)

    @classmethod
    def load_cropped(cls) -> "TerrariumDEM":
        south, west, north, east = DEM_BOUNDS
        tx0, ty0 = lon_lat_to_tile(west, north, DEM_ZOOM)
        tx1, ty1 = lon_lat_to_tile(east, south, DEM_ZOOM)
        cols = tx1 - tx0 + 1
        rows = ty1 - ty0 + 1
        mosaic = np.zeros((rows * 256, cols * 256), dtype=np.float32)
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                p = TERRARIUM_DIR / f"{tx}_{ty}.png"
                rgb = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32)
                elev = (rgb[:, :, 0] * 256.0 + rgb[:, :, 1] + rgb[:, :, 2] / 256.0) - 32768.0
                r0 = (ty - ty0) * 256
                c0 = (tx - tx0) * 256
                mosaic[r0 : r0 + 256, c0 : c0 + 256] = elev

        xf_w, yf_n = lon_lat_to_tile_float(west, north, DEM_ZOOM)
        xf_e, yf_s = lon_lat_to_tile_float(east, south, DEM_ZOOM)
        c_start = max(0, int(math.floor((xf_w - tx0) * 256)))
        c_end = min(mosaic.shape[1], int(math.ceil((xf_e - tx0) * 256)))
        r_start = max(0, int(math.floor((yf_n - ty0) * 256)))
        r_end = min(mosaic.shape[0], int(math.ceil((yf_s - ty0) * 256)))

        cropped = mosaic[r_start:r_end, c_start:c_end].copy()
        px_x0 = tx0 * 256 + c_start
        px_y0 = ty0 * 256 + r_start
        return cls(cropped, px_x0, px_y0, DEM_ZOOM)

    def rc_to_lon_lat(self, row, col):
        n = 2 ** self.zoom
        gx = (self.px_x0 + col + 0.5) / 256.0
        gy = (self.px_y0 + row + 0.5) / 256.0
        lon = gx / n * 360.0 - 180.0
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1.0 - 2.0 * gy / n))))
        return lon, lat

    def sample_lon_lat(self, lons: np.ndarray, lats: np.ndarray) -> np.ndarray:
        n = 2 ** self.zoom
        gx = (lons + 180.0) / 360.0 * n * 256.0 - self.px_x0 - 0.5
        lat_rad = np.radians(lats)
        gy = (1.0 - np.arcsinh(np.tan(lat_rad)) / np.pi) / 2.0 * n * 256.0 - self.px_y0 - 0.5
        return ndimage.map_coordinates(self.elev, [gy, gx], order=1, mode="nearest")


def compute_swiss_hillshade(dem: TerrariumDEM) -> tuple[Image.Image, Image.Image]:
    """Multi-directional Swiss / Eduard Imhof archival shaded relief (light + dark RGBA)."""
    elev = ndimage.gaussian_filter(dem.elev.astype(np.float64), sigma=0.8)

    rows = np.arange(dem.h, dtype=np.float64)
    _, row_lats = dem.rc_to_lon_lat(rows, np.zeros_like(rows))
    px_m = 40075016.686 * np.cos(np.radians(row_lats)) / (2 ** dem.zoom * 256.0)
    px_m_2d = px_m[:, None]

    dz_dy_south, dz_dx = np.gradient(elev)
    z_factor = 2.2
    gx = (dz_dx / px_m_2d) * z_factor
    gy = (-dz_dy_south / px_m_2d) * z_factor

    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)

    def dir_shade(az_deg: float, alt_deg: float) -> np.ndarray:
        az = math.radians(az_deg)
        alt = math.radians(alt_deg)
        zen = math.pi / 2.0 - alt
        s = np.cos(zen) * np.cos(slope) + np.sin(zen) * np.sin(slope) * np.cos(az - aspect)
        return np.clip(s, 0.0, 1.0)

    # Multi-directional Swiss Schummerung: NW 315° (55%) + WNW 285° (25%) + N 355° (20%)
    illum = 0.55 * dir_shade(315.0, 38.0) + 0.25 * dir_shade(285.0, 32.0) + 0.20 * dir_shade(355.0, 45.0)
    flat_illum = (
        0.55 * math.sin(math.radians(38.0))
        + 0.25 * math.sin(math.radians(32.0))
        + 0.20 * math.sin(math.radians(45.0))
    )

    slope_deg = np.degrees(slope)
    valley_occ = np.clip((slope_deg - 4.0) / 38.0, 0.0, 1.0) ** 1.15

    diff = illum - flat_illum
    shadow = np.clip(-diff / 0.44, 0.0, 1.0)
    sunlit = np.clip(diff / 0.34, 0.0, 1.0)

    shadow_strength = np.clip(shadow * 0.88 + valley_occ * 0.22 * (1.0 - sunlit * 0.7), 0.0, 1.0)
    shadow_strength = np.where(shadow_strength < 0.03, 0.0, (shadow_strength - 0.03) / 0.97)
    sunlit_strength = np.where(sunlit < 0.045, 0.0, (sunlit - 0.045) / 0.955)

    # Light mode: warm sepia shadows + warm cream highlights, transparent on flat terrain
    # IMPORTANT: avoid high-contrast RGB jumps on transparent pixels (alpha==0) so WebP stays ~300-450 KB!
    a_sh_l = np.clip(shadow_strength ** 0.92 * 0.56, 0.0, 0.60)
    a_hi_l = np.clip(sunlit_strength ** 1.05 * 0.24, 0.0, 0.26)
    a_tot_l = np.clip(a_sh_l + a_hi_l, 0.0, 1.0)
    is_hi_l = a_hi_l > a_sh_l
    w_hi_l = np.where(a_tot_l > 0.01, np.divide(a_hi_l, np.maximum(a_tot_l, 1e-6)), 0.0)
    w_sh_l = 1.0 - w_hi_l

    rgba_light = np.zeros((dem.h, dem.w, 4), dtype=np.uint8)
    rgba_light[:, :, 0] = np.clip(w_sh_l * 54.0 + w_hi_l * 255.0, 0, 255).astype(np.uint8)
    rgba_light[:, :, 1] = np.clip(w_sh_l * 41.0 + w_hi_l * 249.0, 0, 255).astype(np.uint8)
    rgba_light[:, :, 2] = np.clip(w_sh_l * 30.0 + w_hi_l * 236.0, 0, 255).astype(np.uint8)
    alpha_l = np.clip(a_tot_l * 255.0, 0, 255).astype(np.uint8)
    rgba_light[:, :, 3] = (alpha_l // 4) * 4  # smooth 64-level alpha compresses 3x better in WebP!

    # Dark mode: cool charcoal-indigo shadow + crisp silver-blue sunlit ridge highlights
    a_sh_d = np.clip(shadow_strength ** 0.90 * 0.64, 0.0, 0.68)
    a_hi_d = np.clip(sunlit_strength ** 0.95 * 0.34, 0.0, 0.36)
    a_tot_d = np.clip(a_sh_d + a_hi_d, 0.0, 1.0)
    w_hi_d = np.where(a_tot_d > 0.01, np.divide(a_hi_d, np.maximum(a_tot_d, 1e-6)), 0.0)
    w_sh_d = 1.0 - w_hi_d

    rgba_dark = np.zeros((dem.h, dem.w, 4), dtype=np.uint8)
    rgba_dark[:, :, 0] = np.clip(w_sh_d * 9.0 + w_hi_d * 204.0, 0, 255).astype(np.uint8)
    rgba_dark[:, :, 1] = np.clip(w_sh_d * 13.0 + w_hi_d * 218.0, 0, 255).astype(np.uint8)
    rgba_dark[:, :, 2] = np.clip(w_sh_d * 21.0 + w_hi_d * 234.0, 0, 255).astype(np.uint8)
    alpha_d = np.clip(a_tot_d * 255.0, 0, 255).astype(np.uint8)
    rgba_dark[:, :, 3] = (alpha_d // 4) * 4

    # Resize to 1320x1388 px (~60 m/px) for crisp relief & ~350-490 KB WebP size
    target_w = 1320
    target_h = int(round(dem.h * target_w / dem.w))
    img_light = Image.fromarray(rgba_light, mode="RGBA").resize((target_w, target_h), Image.Resampling.LANCZOS)
    img_dark = Image.fromarray(rgba_dark, mode="RGBA").resize((target_w, target_h), Image.Resampling.LANCZOS)
    # Gently quantize alpha after Lanczos resize so WebP alpha compressor packs cleanly < 500 KB!
    for img in (img_light, img_dark):
        arr = np.array(img)
        arr[:, :, 3] = (arr[:, :, 3] // 6) * 6
        img.paste(Image.fromarray(arr, mode="RGBA"))
    return img_light, img_dark


def build_contours_and_bands(dem: TerrariumDEM) -> None:
    s_b, w_b, n_b, e_b = 50.30, 11.35, 51.00, 12.26
    xf_w, yf_n = lon_lat_to_tile_float(w_b, n_b, dem.zoom)
    xf_e, yf_s = lon_lat_to_tile_float(e_b, s_b, dem.zoom)
    c0 = max(0, int(math.floor(xf_w * 256 - dem.px_x0)))
    c1 = min(dem.w, int(math.ceil(xf_e * 256 - dem.px_x0)))
    r0 = max(0, int(math.floor(yf_n * 256 - dem.px_y0)))
    r1 = min(dem.h, int(math.ceil(yf_s * 256 - dem.px_y0)))

    sub = dem.elev[r0:r1, c0:c1].astype(np.float64)
    col_idx = np.arange(c0, c1, dtype=np.float64)
    row_idx = np.arange(r0, r1, dtype=np.float64)
    lons, _ = dem.rc_to_lon_lat(np.zeros_like(col_idx), col_idx)
    _, lats = dem.rc_to_lon_lat(row_idx, np.zeros_like(row_idx))

    # 1. 50 m Topographic Contours (< 250 KB)
    sub_smooth = ndimage.gaussian_filter(sub, sigma=2.2)
    z_ds = sub_smooth[::2, ::2]
    lons_ds = lons[::2]
    lats_ds = lats[::2]
    cg = contourpy.contour_generator(x=lons_ds, y=lats_ds, z=z_ds, name="serial")

    contour_features = []
    for lvl in range(200, 801, 50):
        is_index = (lvl % 100 == 0)
        lines_raw = cg.lines(float(lvl))
        kept = []
        tol = 0.00068 if is_index else 0.00100
        min_len = 0.0055 if is_index else 0.0090
        for arr in lines_raw:
            if len(arr) < 4:
                continue
            ls = LineString(arr)
            if ls.length < min_len:
                continue
            ls = ls.simplify(tol, preserve_topology=False)
            if ls.is_empty or ls.length < min_len:
                continue
            kept.append(ls)
        if kept:
            geom = kept[0] if len(kept) == 1 else MultiLineString(kept)
            contour_features.append({
                "type": "Feature",
                "properties": {"elev_m": int(lvl), "index": bool(is_index), "label": f"{lvl} m"},
                "geometry": geom_to_geojson(geom, decimals=4),
            })
    write_geojson(GEO_DIR / "contours_50m.geojson", contour_features, decimals=4)

    # 2. High-res Hypsometric Elevation Bands (< 160 KB, <250 m omitted/transparent)
    sub_band = ndimage.gaussian_filter(sub, sigma=3.5)
    zb = sub_band[::3, ::3]
    lons_b = lons[::3]
    lats_b = lats[::3]
    cgb = contourpy.contour_generator(x=lons_b, y=lats_b, z=zb, name="serial", fill_type="OuterCode")
    bands = [
        ("250-350", 250, 350, "250–350 m"),
        ("350-450", 350, 450, "350–450 m"),
        ("450-550", 450, 550, "450–550 m"),
        ("550-650", 550, 650, "550–650 m"),
        ("650-750", 650, 750, "650–750 m"),
        ("750+", 750, 1200, "750+ m"),
    ]
    band_features = []
    for bid, lo, hi, label in bands:
        polys_raw, codes_raw = cgb.filled(float(lo), float(hi))
        polys = []
        for pts, codes in zip(polys_raw, codes_raw):
            rings, cur = [], []
            for pt, code in zip(pts, codes):
                if code == 1 and cur:
                    rings.append(cur)
                    cur = [tuple(pt)]
                else:
                    cur.append(tuple(pt))
            if cur:
                rings.append(cur)
            if not rings or len(rings[0]) < 4:
                continue
            holes = [r for r in rings[1:] if len(r) >= 4]
            p = clean_poly(Polygon(rings[0], holes))
            if not p.is_empty and area_km2(p) >= 0.25:
                polys.append(p)
        if not polys:
            continue
        merged = clean_poly(unary_union(polys).simplify(0.0011, preserve_topology=True))
        if merged.geom_type == "MultiPolygon":
            kept_p = [g for g in merged.geoms if area_km2(g) >= 0.25]
            if not kept_p:
                continue
            merged = MultiPolygon(kept_p) if len(kept_p) > 1 else kept_p[0]
        if merged.is_empty:
            continue
        band_features.append({
            "type": "Feature",
            "properties": {"band": bid, "min_m": lo, "max_m": None if bid == "750+" else hi, "label": label},
            "geometry": geom_to_geojson(merged, decimals=4),
        })
    write_geojson(GEO_DIR / "relief_contours.geojson", band_features, decimals=4)


def build_dem_grid(dem: TerrariumDEM) -> None:
    south, west, north, east = DEM_GRID_BOUNDS
    lats_1d = np.linspace(north, south, DEM_GRID_ROWS)
    lons_1d = np.linspace(west, east, DEM_GRID_COLS)
    lon_grid, lat_grid = np.meshgrid(lons_1d, lats_1d)
    elev_ints = [int(round(float(v))) for v in dem.sample_lon_lat(lon_grid.ravel(), lat_grid.ravel())]

    obj = {
        "bounds": [south, west, north, east],
        "rows": DEM_GRID_ROWS,
        "cols": DEM_GRID_COLS,
        "row_order": "north_to_south",
        "col_order": "west_to_east",
        "dem_source": "AWS Terrarium DEM z=11 (~45 m resolution)",
        "min_m": min(elev_ints),
        "max_m": max(elev_ints),
        "elev_m": elev_ints,
    }
    out_path = GEO_DIR / "dem_grid.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  -> Wrote {out_path.name}: {DEM_GRID_ROWS}x{DEM_GRID_COLS} ({obj['min_m']}–{obj['max_m']} m), {out_path.stat().st_size / 1024:.1f} KB")


def build_transect_z11(dem: TerrariumDEM, fluren_features: list[dict] | None = None) -> None:
    v1_tb = json.loads((V1_ROOT / "geo/transect_base.json").read_text(encoding="utf-8"))
    pts = v1_tb["points"]
    lons = np.array([p["lon"] for p in pts], dtype=np.float64)
    lats = np.array([p["lat"] for p in pts], dtype=np.float64)
    elevs = dem.sample_lon_lat(lons, lats)

    flur_shapes = None
    if fluren_features:
        flur_shapes = [(prep(shape(f["geometry"])), f["properties"]) for f in fluren_features]

    new_pts = []
    for p, e in zip(pts, elevs):
        item = dict(p)
        item["elev_m"] = int(round(float(e)))
        if flur_shapes:
            pt = Point(p["lon"], p["lat"])
            hit = None
            for pg, props in flur_shapes:
                if pg.contains(pt):
                    hit = props
                    break
            if hit:
                item["in_reuss_1870"] = True
                item["landestheil"] = hit["landestheil"]
                item["exclave_group"] = hit["exclave_group"]
                item["justizamt_1870"] = hit["justizamt_1870"]
                item["foreign_state"] = None
                item["nearest_place_id"] = hit["place_id"]
                item["nearest_place_name"] = hit["name"]
            else:
                item["in_reuss_1870"] = False
                item["landestheil"] = None
                item["exclave_group"] = None
                item["justizamt_1870"] = None
        new_pts.append(item)

    out_tb = dict(v1_tb)
    out_tb["dem_source"] = "AWS Terrarium DEM z=11 (~45 m resolution)"
    out_tb["points"] = new_pts
    out_path = GEO_DIR / "transect_base.json"
    out_path.write_text(json.dumps(out_tb, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  -> Wrote {out_path.name}: {len(new_pts)} pts ({min(p['elev_m'] for p in new_pts)}–{max(p['elev_m'] for p in new_pts)} m), {out_path.stat().st_size / 1024:.1f} KB")


def run_dem_stage() -> TerrariumDEM:
    print("=== Stage 2: High-Resolution DEM z=11, Swiss Hillshade, Contours & Grid ===")
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    GEO_DIR.mkdir(parents=True, exist_ok=True)

    dem = TerrariumDEM.load_cropped()
    s, w, n, e = dem.bounds
    print(f"  Loaded DEM z={dem.zoom}: {dem.w}x{dem.h} px, elev {float(dem.elev.min()):.1f}–{float(dem.elev.max()):.1f} m")

    img_light, img_dark = compute_swiss_hillshade(dem)
    p_light = IMG_DIR / "hillshade_light.webp"
    p_dark = IMG_DIR / "hillshade_dark.webp"
    # Use alpha_quality=35 + quantized alpha so smooth RGBA hillshade stays crisp at ~350–490 KB
    img_light.save(p_light, format="WEBP", quality=72, alpha_quality=35, method=6)
    img_dark.save(p_dark, format="WEBP", quality=72, alpha_quality=35, method=6)
    print(f"  -> Wrote {p_light.name}: {img_light.size[0]}x{img_light.size[1]} px, {p_light.stat().st_size / 1024:.1f} KB")
    print(f"  -> Wrote {p_dark.name}: {img_dark.size[0]}x{img_dark.size[1]} px, {p_dark.stat().st_size / 1024:.1f} KB")

    meta = {
        "light_url": "img/hillshade_light.webp",
        "dark_url": "img/hillshade_dark.webp",
        "bounds": [[round(s, 6), round(w, 6)], [round(n, 6), round(e, 6)]],
        "width": img_light.size[0],
        "height": img_light.size[1],
        "zoom": dem.zoom,
        "projection": "EPSG:3857",
        "illumination": "Multi-directional Swiss Schummerung (NW 315° 55%, WNW 285° 25%, N 355° 20%, z=2.2x)",
        "attribution": "AWS Terrain Tiles (Mapzen Terrarium DEM z=11, ~45 m)",
    }
    (GEO_DIR / "hillshade_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  -> Wrote hillshade_meta.json")

    build_contours_and_bands(dem)
    build_dem_grid(dem)
    build_transect_z11(dem)
    return dem


# ---------------------------------------------------------------------------
# Stage 3: Organic Historical 1870 Fluren + Topologically Exact Dissolves
# ---------------------------------------------------------------------------
class TopoHydroCostGrid:
    """70 m raster cost surface combining z=11 DEM slopes/ridges + real OSM rivers."""

    def __init__(self, dem: TerrariumDEM, river_lines: list[LineString]):
        self.south, self.west, self.north, self.east = 50.34, 11.40, 51.01, 12.26
        # ~70 m resolution: dlat ≈ 0.00063°, dlon ≈ 0.00099° at 50.65°N
        self.dlat = 0.00065
        self.dlon = 0.00102
        self.rows = int(math.ceil((self.north - self.south) / self.dlat))
        self.cols = int(math.ceil((self.east - self.west) / self.dlon))

        lats_1d = self.north - (np.arange(self.rows) + 0.5) * self.dlat
        lons_1d = self.west + (np.arange(self.cols) + 0.5) * self.dlon
        lon_g, lat_g = np.meshgrid(lons_1d, lats_1d)
        elev = dem.sample_lon_lat(lon_g.ravel(), lat_g.ravel()).reshape(self.rows, self.cols).astype(np.float32)

        # Topographic slope & ridge crest prominence
        elev_s = ndimage.gaussian_filter(elev, sigma=1.2)
        gy, gx = np.gradient(elev_s)
        slope = np.hypot(gx / 72.0, gy / 72.0)
        slope_norm = np.clip(slope / 0.22, 0.0, 1.0)

        local_mean = ndimage.gaussian_filter(elev_s, sigma=6.0)
        ridge = np.clip((elev_s - local_mean) / 35.0, 0.0, 1.0)

        # Rasterize OSM rivers & named streams cleanly into river barrier mask
        river_mask = np.zeros((self.rows, self.cols), dtype=np.float32)
        for ls in river_lines:
            coords = list(ls.coords)
            for i in range(len(coords) - 1):
                x0, y0 = coords[i]
                x1, y1 = coords[i + 1]
                steps = max(2, int(math.hypot((x1 - x0) / self.dlon, (y1 - y0) / self.dlat) * 2.0))
                xs = np.linspace(x0, x1, steps)
                ys = np.linspace(y0, y1, steps)
                cs = np.floor((xs - self.west) / self.dlon).astype(np.int32)
                rs = np.floor((self.north - ys) / self.dlat).astype(np.int32)
                ok = (rs >= 0) & (rs < self.rows) & (cs >= 0) & (cs < self.cols)
                river_mask[rs[ok], cs[ok]] = 1.0
        # Slight dilation so river barriers are watertight on 8-connected graph
        river_mask = ndimage.maximum_filter(river_mask, size=2)

        # Smooth deterministic organic undulation field (eliminates ruler-straight lines on flat plains)
        rng = np.random.default_rng(1870)
        noise = ndimage.gaussian_filter(rng.standard_normal((self.rows, self.cols)), sigma=5.5)
        noise = noise / (np.std(noise) + 1e-6)
        noise = np.clip(noise * 0.18, -0.35, 0.35)

        self.cost = (1.0 + 4.2 * river_mask + 2.6 * slope_norm + 1.6 * ridge + noise).astype(np.float32)
        self.cost = np.clip(self.cost, 0.45, 12.0)

    def rc_to_lon_lat_edge(self, r_edge: float, c_edge: float) -> tuple[float, float]:
        lon = self.west + c_edge * self.dlon
        lat = self.north - r_edge * self.dlat
        return lon, lat

    def lon_lat_to_rc(self, lon: float, lat: float) -> tuple[int, int]:
        c = int(np.clip(math.floor((lon - self.west) / self.dlon), 0, self.cols - 1))
        r = int(np.clip(math.floor((self.north - lat) / self.dlat), 0, self.rows - 1))
        return r, c

    def partition_parcel(self, parcel_geom, seeds: list[tuple[str, float, float]]) -> dict[str, Polygon | MultiPolygon]:
        """Partition `parcel_geom` among `seeds = [(seed_id, lon, lat), ...]` using
        topographic/hydrographic Dijkstra cost-distance and exact shared-arc polygonization.
        """
        minx, miny, maxx, maxy = parcel_geom.bounds
        pad = 3
        c0 = max(0, int(math.floor((minx - self.west) / self.dlon)) - pad)
        c1 = min(self.cols, int(math.ceil((maxx - self.west) / self.dlon)) + pad)
        r0 = max(0, int(math.floor((self.north - maxy) / self.dlat)) - pad)
        r1 = min(self.rows, int(math.ceil((self.north - miny) / self.dlat)) + pad)
        h, w = r1 - r0, c1 - c0

        # Mask of pixels inside parcel (buffered by 1.5 pixels so dividing arcs cleanly cross parcel boundary!)
        buf_geom = parcel_geom.buffer(max(self.dlon, self.dlat) * 1.6)
        p_buf = prep(buf_geom)
        mask = np.zeros((h, w), dtype=bool)
        for rr in range(h):
            lat = self.north - (r0 + rr + 0.5) * self.dlat
            for cc in range(w):
                lon = self.west + (c0 + cc + 0.5) * self.dlon
                if p_buf.contains(Point(lon, lat)):
                    mask[rr, cc] = True

        # Ensure every seed's nearest grid cell is active in mask (even if seed is slightly outside parcel)
        seed_rc = []
        for sid, slon, slat in seeds:
            sr = int(np.clip(math.floor((self.north - slat) / self.dlat) - r0, 0, h - 1))
            sc = int(np.clip(math.floor((slon - self.west) / self.dlon) - c0, 0, w - 1))
            mask[sr, sc] = True
            seed_rc.append((sid, sr, sc))

        # Keep whole bounding window if parcel is tiny or has disconnected seed paths
        # Running on the tight parcel bbox directly guarantees 100% connected graph for all seeds!
        sub_cost = self.cost[r0:r1, c0:c1]
        # Give slightly higher cost outside parcel so paths prefer staying inside parcel terrain
        eff_cost = np.where(mask, sub_cost, sub_cost * 1.8)

        n_nodes = h * w
        idx = np.arange(n_nodes, dtype=np.int32).reshape(h, w)

        rows_e, cols_e, data_e = [], [], []
        # 8-connected grid edges (orthogonal weight 1.0, diagonal sqrt(2))
        for dr, dc, dist_mult in [
            (0, 1, 1.0),
            (1, 0, 1.0),
            (1, 1, 1.41421356),
            (1, -1, 1.41421356),
        ]:
            if dc >= 0:
                u = idx[: h - dr, : w - dc].ravel()
                v = idx[dr:, dc:].ravel()
                wgt = 0.5 * (eff_cost[: h - dr, : w - dc] + eff_cost[dr:, dc:]).ravel() * dist_mult
            else:
                u = idx[: h - dr, -dc:].ravel()
                v = idx[dr:, : w + dc].ravel()
                wgt = 0.5 * (eff_cost[: h - dr, -dc:] + eff_cost[dr:, : w + dc]).ravel() * dist_mult
            rows_e.extend([u, v])
            cols_e.extend([v, u])
            data_e.extend([wgt, wgt])

        graph = csr_matrix(
            (np.concatenate(data_e), (np.concatenate(rows_e), np.concatenate(cols_e))),
            shape=(n_nodes, n_nodes),
        )

        # Multi-source Dijkstra: run with min_only=True, return_predecessors=False?
        # Better: scipy dijkstra with indices=[src_nodes] returns (K, N) distances -> exact Voronoi owner!
        # Even for Stadt Gera (57 seeds x 35,000 nodes), K*N = 2M floats (16 MB), runs in ~0.25s!
        src_nodes = [sr * w + sc for _, sr, sc in seed_rc]
        # Handle duplicate src_nodes if two close seeds hit same cell
        dists = dijkstra(graph, directed=False, indices=src_nodes)
        owner_idx = np.argmin(dists, axis=0).reshape(h, w)

        # Extract exact topological dividing arcs between distinct owners (shared edges!)
        # Node coordinates are integer pixel corners (rr, cc) in [0..h] x [0..w]
        pair_edges: dict[tuple[int, int], list[tuple[tuple[int, int], tuple[int, int]]]] = defaultdict(list)

        # Vertical pixel boundaries between (r, c) and (r, c+1)
        diff_v = owner_idx[:, :-1] != owner_idx[:, 1:]
        vr, vc = np.nonzero(diff_v)
        for r_i, c_i in zip(vr.tolist(), vc.tolist()):
            a, b = int(owner_idx[r_i, c_i]), int(owner_idx[r_i, c_i + 1])
            key = (a, b) if a < b else (b, a)
            pair_edges[key].append(((r_i, c_i + 1), (r_i + 1, c_i + 1)))

        # Horizontal pixel boundaries between (r, c) and (r+1, c)
        diff_h = owner_idx[:-1, :] != owner_idx[1:, :]
        hr, hc = np.nonzero(diff_h)
        for r_i, c_i in zip(hr.tolist(), hc.tolist()):
            a, b = int(owner_idx[r_i, c_i]), int(owner_idx[r_i + 1, c_i])
            key = (a, b) if a < b else (b, a)
            pair_edges[key].append(((r_i + 1, c_i), (r_i + 1, c_i + 1)))

        # Compute global vertex degree across ALL boundary edges so triple-junctions stay pinned!
        vdeg = Counter()
        for elist in pair_edges.values():
            for u_pt, v_pt in elist:
                vdeg[u_pt] += 1
                vdeg[v_pt] += 1

        # Chain each pair's edges into smooth arcs pinned at degree != 2 vertices
        internal_lines = []
        for key, elist in pair_edges.items():
            adj = defaultdict(list)
            for u_pt, v_pt in elist:
                adj[u_pt].append(v_pt)
                adj[v_pt].append(u_pt)
            visited = set()

            def edge_id(a, b):
                return (a, b) if a < b else (b, a)

            # Start at junction/endpoint vertices (global degree != 2 or local degree != 2)
            starts = [v for v in adj if vdeg[v] != 2 or len(adj[v]) != 2]
            for s_v in starts:
                for nxt in adj[s_v]:
                    eid = edge_id(s_v, nxt)
                    if eid in visited:
                        continue
                    chain = [s_v, nxt]
                    visited.add(eid)
                    cur = nxt
                    while vdeg[cur] == 2 and len(adj[cur]) == 2:
                        cand = [x for x in adj[cur] if edge_id(cur, x) not in visited]
                        if not cand:
                            break
                        nx = cand[0]
                        visited.add(edge_id(cur, nx))
                        chain.append(nx)
                        cur = nx
                    lonlat = [self.rc_to_lon_lat_edge(r0 + rr, c0 + cc) for rr, cc in chain]
                    if len(lonlat) >= 3:
                        lonlat = chaikin_smooth(lonlat, iterations=2, closed=False)
                    ls = LineString(lonlat).simplify(0.00016, preserve_topology=False)
                    if not ls.is_empty and ls.length > 0:
                        internal_lines.append(ls)

            # Closed loops (e.g. an enclave hole like Röpsen completely surrounded by 1 owner!)
            for u_pt, v_pt in elist:
                eid = edge_id(u_pt, v_pt)
                if eid in visited:
                    continue
                chain = [u_pt, v_pt]
                visited.add(eid)
                cur = v_pt
                while True:
                    cand = [x for x in adj[cur] if edge_id(cur, x) not in visited]
                    if not cand:
                        break
                    nx = cand[0]
                    visited.add(edge_id(cur, nx))
                    chain.append(nx)
                    cur = nx
                    if cur == u_pt:
                        break
                lonlat = [self.rc_to_lon_lat_edge(r0 + rr, c0 + cc) for rr, cc in chain]
                if len(lonlat) >= 4:
                    lonlat = chaikin_smooth(lonlat, iterations=2, closed=(chain[0] == chain[-1]))
                ls = LineString(lonlat).simplify(0.00016, preserve_topology=False)
                if not ls.is_empty and ls.length > 0:
                    internal_lines.append(ls)

        # Polygonize parcel boundary + smooth internal dividing arcs (exact outer OSM border!)
        outer_frame = box(
            self.west + c0 * self.dlon,
            self.north - r1 * self.dlat,
            self.west + c1 * self.dlon,
            self.north - r0 * self.dlat,
        )
        noded = unary_union([outer_frame.boundary] + internal_lines)
        raw_faces = [clean_poly(p) for p in polygonize(noded)]
        raw_faces = [f for f in raw_faces if not f.is_empty and f.area > 1e-10]

        # Handle nested closed loops (enclave holes): subtract strictly-contained smaller faces!
        raw_faces.sort(key=lambda f: f.area)
        clean_faces = []
        for i, f in enumerate(raw_faces):
            inner_holes = [raw_faces[j] for j in range(i) if f.contains(raw_faces[j].representative_point())]
            if inner_holes:
                f = clean_poly(f.difference(unary_union(inner_holes)))
            if not f.is_empty:
                clean_faces.append(f)

        # Clip each topological face to the exact real OSM parcel_geom and assign owner via raster label!
        by_seed: dict[str, list] = defaultdict(list)
        for face in clean_faces:
            clipped = clean_poly(face.intersection(parcel_geom))
            if clipped.is_empty or clipped.area < 1e-10:
                continue
            parts = list(clipped.geoms) if clipped.geom_type == "MultiPolygon" else [clipped]
            for part in parts:
                if part.area < 1e-10:
                    continue
                rp = part.representative_point()
                rr = int(np.clip(math.floor((self.north - rp.y) / self.dlat) - r0, 0, h - 1))
                cc = int(np.clip(math.floor((rp.x - self.west) / self.dlon) - c0, 0, w - 1))
                oid = int(owner_idx[rr, cc])
                sid = seed_rc[oid][0]
                by_seed[sid].append(part)

        out = {}
        for sid, plist in by_seed.items():
            g = clean_poly(unary_union(plist))
            if not g.is_empty:
                out[sid] = g
        return out


def build_organic_fluren_and_dissolves(dem: TerrariumDEM) -> list[dict]:
    print("=== Stage 3: Organic Historical 1870 Fluren & Dissolves ===")
    v1_fluren = json.loads((V1_ROOT / "geo/fluren_1870.geojson").read_text(encoding="utf-8"))["features"]
    v1_terr_fc = json.loads((V1_ROOT / "geo/territories_1870.geojson").read_text(encoding="utf-8"))["features"]
    v1_ja_fc = json.loads((V1_ROOT / "geo/justizaemter_1870.geojson").read_text(encoding="utf-8"))["features"]
    v1_par_fc = json.loads((V1_ROOT / "geo/parochien_1870.geojson").read_text(encoding="utf-8"))["features"]
    v1_geol_fc = json.loads((V1_ROOT / "data/domains/nature_landuse/geology_1870.geojson").read_text(encoding="utf-8"))["features"]
    v1_dial_fc = json.loads((V1_ROOT / "data/domains/society_history/culture_dialect_zones.geojson").read_text(encoding="utf-8"))["features"]
    v1_places = json.loads((V1_ROOT / "geo/places_1870.json").read_text(encoding="utf-8"))

    foreign_places = v1_places["foreign_border_places"]
    terr_v1_union = clean_poly(unary_union([shape(f["geometry"]) for f in v1_terr_fc]))

    # Load OSM rivers for hydrographic cost barriers
    rivers_raw = json.loads((CACHE_DIR / "overpass_rivers.json").read_text(encoding="utf-8"))["elements"]
    river_lines = []
    for el in rivers_raw:
        if el.get("type") == "way" and "geometry" in el and len(el["geometry"]) >= 2:
            river_lines.append(LineString([(pt["lon"], pt["lat"]) for pt in el["geometry"]]))
    print(f"  Loaded {len(river_lines)} OSM river/stream segments for hydrographic boundary guidance")

    cost_grid = TopoHydroCostGrid(dem, river_lines)

    # Load OSM administrative polygons (level 10 -> 9 -> 8 -> Stadt Gera level 6)
    admin_els = json.loads((CACHE_DIR / "overpass_admin.json").read_text(encoding="utf-8"))["elements"]
    gera_els = [
        e for e in json.loads((CACHE_DIR / "overpass_gera_admin.json").read_text(encoding="utf-8"))["elements"]
        if e.get("tags", {}).get("name") == "Gera" and e.get("tags", {}).get("admin_level") == "6"
    ]
    by_lvl = {10: [], 9: [], 8: [], 6: []}
    for el in admin_els + gera_els:
        lvl = int(el.get("tags", {}).get("admin_level", "0") or 0)
        if lvl not in by_lvl:
            continue
        g = rel_to_poly(el)
        if g is not None and not g.is_empty:
            nm = el.get("tags", {}).get("name", "")
            by_lvl[lvl].append((nm, norm_name(nm), lvl, g))

    # Build atomic non-overlapping OSM cadastral parcels
    covered = Polygon()
    atomic = []
    for lvl in (10, 9, 8, 6):
        lvl_geoms = []
        for nm, nnm, lv, g in by_lvl[lvl]:
            rem = clean_poly(g.difference(covered)) if not covered.is_empty else g
            if rem.is_empty or area_km2(rem) < 0.01:
                continue
            atomic.append({"name": nm, "norm": nnm, "level": lv, "geom": rem})
            lvl_geoms.append(g)
        if lvl_geoms:
            covered = clean_poly(unary_union([covered] + lvl_geoms) if not covered.is_empty else unary_union(lvl_geoms))
    print(f"  Built {len(atomic)} atomic non-overlapping OSM cadastral parcels")

    reuss_by_id = {}
    for f in v1_fluren:
        p = f["properties"]
        reuss_by_id[p["place_id"]] = {
            "place_id": p["place_id"],
            "name": p["name"],
            "norm": norm_name(p["name"]),
            "lon": float(p["centroid_lon"]),
            "lat": float(p["centroid_lat"]),
            "pt": Point(float(p["centroid_lon"]), float(p["centroid_lat"])),
            "props": p,
            "v1_geom": clean_poly(shape(f["geometry"])),
        }

    for_pts = [
        (fp["id"], fp["name"], fp["state_1870"], float(fp["lon"]), float(fp["lat"]), Point(float(fp["lon"]), float(fp["lat"])))
        for fp in foreign_places
    ]

    # Step 1: Identify exact 1:1 name-matched OSM Gemarkungen (handles Mödlareuth, Göttengrün, Spielmes,
    # Oberlemnitz, Wüstendittersdorf, Willersdorf, Titschendorf, Oschitz even when centroid sits 100 m off!)
    assigned_geoms: dict[str, Polygon | MultiPolygon] = {}
    shape_sources: dict[str, str] = {}
    claimed_parcel_idx: set[int] = set()

    for idx_p, parcel in enumerate(atomic):
        g = parcel["geom"]
        pg = prep(g)
        rin = [r for r in reuss_by_id.values() if pg.contains(r["pt"])]
        fin = [fp for fp in for_pts if pg.contains(fp[5])]

        if len(rin) == 1 and len(fin) == 0:
            pid = rin[0]["place_id"]
            if pid not in assigned_geoms:
                assigned_geoms[pid] = g
                shape_sources[pid] = "osm_ortsteil"
                claimed_parcel_idx.add(idx_p)
        elif len(rin) == 0 and len(fin) == 0 and parcel["level"] in (9, 10):
            # Check exact name match to a nearby Reuss village (< 0.03 deg ~ 2.5 km)
            best_r = None
            best_d = 999.0
            for r in reuss_by_id.values():
                if r["norm"] == parcel["norm"] and r["place_id"] not in assigned_geoms:
                    d = g.distance(r["pt"])
                    if d < 0.03 and d < best_d:
                        best_d = d
                        best_r = r
            if best_r is not None:
                assigned_geoms[best_r["place_id"]] = g
                shape_sources[best_r["place_id"]] = "osm_ortsteil"
                claimed_parcel_idx.add(idx_p)
                print(f"    [Name-matched OSM L{parcel['level']}] '{parcel['name']}' -> {best_r['name']} (dist={best_d:.4f}°)")

    # Step 2: Partition all remaining parcels that contain any unassigned Reuss villages
    # (multi-Reuss pure parcels + mixed Reuss/Foreign parcels like Stadt Gera & Zeulenroda-Triebes)
    unassigned_ids = set(reuss_by_id.keys()) - set(assigned_geoms.keys())
    for idx_p, parcel in enumerate(atomic):
        if idx_p in claimed_parcel_idx:
            continue
        g = parcel["geom"]
        pg = prep(g)
        rin = [reuss_by_id[pid] for pid in unassigned_ids if pg.contains(reuss_by_id[pid]["pt"])]
        if not rin:
            continue
        fin = [fp for fp in for_pts if pg.contains(fp[5])]

        # If parcel mixes >1 exclave_group (e.g. Stadt Gera or Zeulenroda-Triebes), also include
        # nearby foreign settlements within 0.018° (~1.5 km) of the parcel to reinforce historic 1870 borders
        ex_groups = set(r["props"]["exclave_group"] for r in rin)
        seeds = [(f"R:{r['place_id']}", r["lon"], r["lat"]) for r in rin]
        fin_ids_added = set()
        for fp in fin:
            seeds.append((f"F:{fp[0]}", fp[3], fp[4]))
            fin_ids_added.add(fp[0])

        if len(ex_groups) > 1 or len(fin) > 0:
            # Also include any foreign village very close (< 0.012°) that sits along an open edge
            g_buf = g.buffer(0.008)
            for fp in for_pts:
                if fp[0] not in fin_ids_added and g_buf.contains(fp[5]):
                    seeds.append((f"F:{fp[0]}", fp[3], fp[4]))
                    fin_ids_added.add(fp[0])

        if len(seeds) == 1:
            # Only 1 unassigned Reuss village, 0 foreign
            pid = rin[0]["place_id"]
            assigned_geoms[pid] = g
            shape_sources[pid] = "osm_ortsteil"
            claimed_parcel_idx.add(idx_p)
            continue

        parts_map = cost_grid.partition_parcel(g, seeds)
        claimed_parcel_idx.add(idx_p)
        p_boundary = g.boundary
        for r in rin:
            pid = r["place_id"]
            sub_g = parts_map.get(f"R:{pid}")
            if sub_g is None or sub_g.is_empty:
                continue
            assigned_geoms[pid] = sub_g
            # Check if this Flur touches the real outer OSM boundary -> osm_subdivided, else hydro_voronoi
            touches_outer = sub_g.boundary.intersection(p_boundary).length > 0.001
            shape_sources[pid] = "osm_subdivided" if touches_outer else "hydro_voronoi"

    # Step 3: Absorb remaining uninhabited 100%-Reuss OSM forest/mill parcels (Kloster, Rodacherbrunn,
    # Klettigshammer, Dürrenbach, Haslersberg, Heinrichsort, Knauermühle, Bärenmühle, etc.) into their
    # longest-border Reuss neighbour so there are ZERO artificial holes inside Lobenstein/Schleiz!
    for idx_p, parcel in enumerate(atomic):
        if idx_p in claimed_parcel_idx:
            continue
        g = parcel["geom"]
        a = area_km2(g)
        if a < 0.04:
            continue
        pg = prep(g)
        # Skip if any foreign settlement sits inside it
        if any(pg.contains(fp[5]) for fp in for_pts):
            continue
        ov = area_km2(g.intersection(terr_v1_union)) / max(a, 1e-6)
        if ov < 0.65:
            continue
        # Find adjacent assigned Reuss Flur with longest shared boundary (or nearest within 0.01°)
        best_pid = None
        best_score = -1.0
        for pid, rg in assigned_geoms.items():
            if not rg.intersects(g.buffer(0.001)):
                continue
            shared = rg.boundary.intersection(g.boundary).length
            if shared > best_score:
                best_score = shared
                best_pid = pid
        if best_pid is not None and best_score > 0.0005:
            assigned_geoms[best_pid] = clean_poly(unary_union([assigned_geoms[best_pid], g]))
            claimed_parcel_idx.add(idx_p)
            print(f"    [Absorbed Reuss hamlet/forest parcel] '{parcel['name']}' ({a:.2f} km²) -> {reuss_by_id[best_pid]['name']}")

    # Step 4: Safety check for any still-missing village (fallback to v1 clipped cleanly)
    for pid, r in reuss_by_id.items():
        if pid not in assigned_geoms or assigned_geoms[pid].is_empty:
            print(f"    [WARN] Fallback geometry for {r['name']}")
            assigned_geoms[pid] = r["v1_geom"]
            shape_sources[pid] = "hydro_voronoi"

    # Step 5: Enforce strict 1870 territorial separation between exclave groups!
    # Specifically verify Gera-Hauptland vs Gera-Exklave-Lichtenberg and Schleiz vs Pflege-Reichenfels
    # do NOT touch accidentally at a single vertex inside a mixed parcel.
    def separate_exclave_groups(grp_a: str, grp_b: str, gap_deg: float = 0.0012):
        ids_a = [pid for pid, r in reuss_by_id.items() if r["props"]["exclave_group"] == grp_a]
        ids_b = [pid for pid, r in reuss_by_id.items() if r["props"]["exclave_group"] == grp_b]
        u_a = unary_union([assigned_geoms[p] for p in ids_a])
        u_b = unary_union([assigned_geoms[p] for p in ids_b])
        if u_a.intersects(u_b.buffer(0.0002)):
            print(f"    [Border guard] Separating slight contact between {grp_a} and {grp_b}")
            cut_b = u_a.buffer(gap_deg)
            for pid in ids_b:
                if assigned_geoms[pid].intersects(cut_b):
                    assigned_geoms[pid] = clean_poly(assigned_geoms[pid].difference(cut_b))

    separate_exclave_groups("Gera-Hauptland", "Gera-Exklave-Lichtenberg")
    separate_exclave_groups("Schleiz-Hauptland", "Pflege-Reichenfels-Hohenleuben")

    # Step 6: Topological cleanup — eliminate any sliver overlaps (>0.00001 km²), remove tiny detached
    # specks (<0.02 km²) unless it's a village's sole polygon, and gently simplify shared topology!
    # To preserve 0 overlaps & 0 gaps while simplifying cleanly, snap-clean sequentially on any micro-overlap:
    ordered_pids = sorted(reuss_by_id.keys())
    # Remove tiny detached fragments (<0.02 km²) from any MultiPolygon Flur
    for pid in ordered_pids:
        g = drop_tiny_holes(assigned_geoms[pid], min_hole_km2=0.04)
        if g.geom_type == "MultiPolygon":
            pt = reuss_by_id[pid]["pt"]
            parts = sorted(g.geoms, key=lambda p: (0 if p.contains(pt) else 1, -area_km2(p)))
            kept = [parts[0]] + [p for p in parts[1:] if area_km2(p) >= 0.08]
            g = clean_poly(MultiPolygon(kept) if len(kept) > 1 else kept[0])
        assigned_geoms[pid] = g

    # Guarantee 0.0000 km² pairwise overlaps across all 177 Fluren
    occupied = Polygon()
    for pid in ordered_pids:
        g = assigned_geoms[pid]
        if not occupied.is_empty and g.intersects(occupied):
            inter = g.intersection(occupied)
            if area_km2(inter) > 1e-6:
                g = clean_poly(g.difference(occupied))
        assigned_geoms[pid] = g
        occupied = clean_poly(unary_union([occupied, g])) if not occupied.is_empty else g

    # Gentle topology-preserving simplification via shared-edge quantization?
    # Better: simplify with tiny tolerance (0.00014° ~ 12 m) and re-snap any micro overlap!
    # Wait: simplifying polygons individually can introduce tiny 10m gaps/overlaps between neighbours!
    # Instead, let's build a TRUE shared-boundary topological simplifier across all 177 Fluren!
    # Even simpler: check file size BEFORE simplifying — OSM boundaries + Chaikin arcs simplified at 0.00016°
    # might already be ~350–500 KB! Let's simplify ONLY with `shapely.coverage_simplify` (Shapely 2.2 has it!!)!
    try:
        from shapely import coverage_simplify, coverage_is_valid
        geom_list = [assigned_geoms[pid] for pid in ordered_pids]
        # Clean tiny gaps first via coverage_simplify (exact shared-topology simplification!)
        simp_list = coverage_simplify(geom_list, tolerance=0.00022, simplify_boundary=True)
        for pid, sg in zip(ordered_pids, simp_list):
            sg = clean_poly(sg)
            if not sg.is_empty:
                assigned_geoms[pid] = sg
        print("  Applied Shapely 2.2 coverage_simplify (tolerance=0.00022°, 100% shared topology!)")
    except Exception as exc:
        print(f"  [INFO] coverage_simplify note: {exc}; applying safe sequential cleanup")
        for pid in ordered_pids:
            assigned_geoms[pid] = clean_poly(assigned_geoms[pid].simplify(0.00015, preserve_topology=True))

    # Absorb tiny non-foreign internal sliver holes (< 0.35 km² with 0 foreign villages inside, e.g. tiny
    # OSM boundary gaps in Schleiz/Reichenfels) into their longest-border surrounding Flur — while strictly
    # preserving real foreign enclave holes like Röpsen + Hain (4.8 km²)!
    all_u = clean_poly(unary_union([assigned_geoms[pid] for pid in ordered_pids]))
    u_parts = list(all_u.geoms) if all_u.geom_type == "MultiPolygon" else [all_u]
    for up in u_parts:
        for ring in up.interiors:
            hp = clean_poly(Polygon(ring))
            ha = area_km2(hp)
            if ha <= 0 or ha >= 0.5:
                continue
            if any(hp.contains(fp[5]) for fp in for_pts):
                continue
            # Fill into adjacent Flur with longest shared border
            best_pid, best_len = None, -1.0
            for pid in ordered_pids:
                rg = assigned_geoms[pid]
                if rg.intersects(hp.buffer(0.0005)):
                    sl = rg.boundary.intersection(hp.boundary).length
                    if sl > best_len:
                        best_len = sl
                        best_pid = pid
            if best_pid is not None:
                assigned_geoms[best_pid] = clean_poly(unary_union([assigned_geoms[best_pid], hp]))
                print(f"    [Filled non-foreign sliver hole] {ha:.3f} km² -> {reuss_by_id[best_pid]['name']}")

    # Snap every Flur to exact 5-decimal grid (1.1 m precision) with Shapely 2.2 set_precision,
    # guaranteeing 0 invalid geometries, 0 overlaps (>0.0001 km²), and exact sym_diff == 0.000000!
    from shapely import set_precision
    occupied = Polygon()
    for pid in ordered_pids:
        g = clean_poly(set_precision(assigned_geoms[pid], 1e-5))
        if not occupied.is_empty and g.intersects(occupied):
            if area_km2(g.intersection(occupied)) > 1e-6:
                g = clean_poly(set_precision(g.difference(occupied), 1e-5))
        assigned_geoms[pid] = g
        occupied = clean_poly(unary_union([occupied, g])) if not occupied.is_empty else g

    # Pairwise final guard on post-rounded 5-decimal geometries guaranteeing 0 overlaps > 0.0001 km²
    for pid in ordered_pids:
        assigned_geoms[pid] = clean_poly(shape(geom_to_geojson(assigned_geoms[pid], decimals=5)))
    for i in range(len(ordered_pids)):
        gi = assigned_geoms[ordered_pids[i]]
        bi = gi.bounds
        for j in range(i + 1, len(ordered_pids)):
            gj = assigned_geoms[ordered_pids[j]]
            bj = gj.bounds
            if bi[2] < bj[0] or bj[2] < bi[0] or bi[3] < bj[1] or bj[3] < bi[1]:
                continue
            if gi.intersects(gj):
                inter = gi.intersection(gj)
                if area_km2(inter) > 5e-5:
                    gj_new = clean_poly(set_precision(gj.difference(gi.buffer(3e-5)), 1e-5))
                    assigned_geoms[ordered_pids[j]] = clean_poly(shape(geom_to_geojson(gj_new, decimals=5)))

    # Build final 177 fluren_1870.geojson features (5 decimals = 1.1 m precision, zero rounding overlaps!)
    fluren_features = []
    for f in v1_fluren:
        p = dict(f["properties"])
        pid = p["place_id"]
        g = assigned_geoms[pid]
        p["area_km2"] = round(area_km2(g), 2)
        p["shape_source"] = shape_sources.get(pid, "osm_subdivided")
        fluren_features.append({
            "type": "Feature",
            "properties": p,
            "geometry": geom_to_geojson(g, decimals=5),
        })

    src_counts = Counter(f["properties"]["shape_source"] for f in fluren_features)
    print(f"  Fluren shape_source breakdown: {dict(src_counts)}")
    write_geojson(GEO_DIR / "fluren_1870.geojson", fluren_features, decimals=5)

    # Re-read the exact quantized geometries from fluren_1870.geojson so every dissolve aligns pixel-for-pixel!
    fluren_exact = json.loads((GEO_DIR / "fluren_1870.geojson").read_text(encoding="utf-8"))["features"]
    flur_geom_by_id = {f["properties"]["place_id"]: clean_poly(shape(f["geometry"])) for f in fluren_exact}
    flur_props_by_id = {f["properties"]["place_id"]: f["properties"] for f in fluren_exact}

    def dissolve_by_pids(pids: list[str]):
        gs = [flur_geom_by_id[pid] for pid in pids if pid in flur_geom_by_id]
        u = clean_poly(unary_union(gs))
        # Drop any sub-0.01 km² numerical seam crack while strictly preserving the 4.8 km² Röpsen enclave!
        u = drop_tiny_holes(u, min_hole_km2=0.01)
        u = clean_poly(set_precision(u, 1e-5))
        return u

    # 1. territories_1870.geojson (5 units)
    terr_features = []
    for t in v1_terr_fc:
        p = dict(t["properties"])
        eg = p["exclave_group"]
        pids = [pid for pid, fp in flur_props_by_id.items() if fp["exclave_group"] == eg]
        g = dissolve_by_pids(pids)
        parts = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        holes = sum(len(part.interiors) for part in parts)
        rp = g.representative_point()
        p["area_km2"] = round(area_km2(g), 2)
        p["village_count"] = len(pids)
        p["polygon_parts"] = len(parts)
        p["enclave_holes"] = holes
        p["label_lat"] = round(rp.y, 5)
        p["label_lon"] = round(rp.x, 5)
        print(f"    Territory {p['id']}: {len(pids)} villages, {p['area_km2']} km², parts={len(parts)}, holes={holes}")
        terr_features.append({"type": "Feature", "properties": p, "geometry": geom_to_geojson(g, decimals=5)})
    write_geojson(GEO_DIR / "territories_1870.geojson", terr_features, decimals=5)

    # 2. justizaemter_1870.geojson (8 units)
    ja_features = []
    for j in v1_ja_fc:
        p = dict(j["properties"])
        ja_name = p["justizamt_1870"]
        pids = [pid for pid, fp in flur_props_by_id.items() if fp["justizamt_1870"] == ja_name]
        g = dissolve_by_pids(pids)
        rp = g.representative_point()
        p["area_km2"] = round(area_km2(g), 2)
        p["village_count"] = len(pids)
        p["label_lat"] = round(rp.y, 5)
        p["label_lon"] = round(rp.x, 5)
        ja_features.append({"type": "Feature", "properties": p, "geometry": geom_to_geojson(g, decimals=5)})
    write_geojson(GEO_DIR / "justizaemter_1870.geojson", ja_features, decimals=5)

    # 3. parochien_1870.geojson (70 units)
    par_features = []
    for par in v1_par_fc:
        p = dict(par["properties"])
        par_name = p["parochie_1870"]
        pids = [pid for pid, fp in flur_props_by_id.items() if fp["parochie_1870"] == par_name]
        g = dissolve_by_pids(pids)
        rp = g.representative_point()
        p["area_km2"] = round(area_km2(g), 2)
        p["village_count"] = len(pids)
        p["label_lat"] = round(rp.y, 5)
        p["label_lon"] = round(rp.x, 5)
        par_features.append({"type": "Feature", "properties": p, "geometry": geom_to_geojson(g, decimals=5)})
    write_geojson(GEO_DIR / "parochien_1870.geojson", par_features, decimals=5)

    # 4. geology_1870.geojson (8 Brückner formations, exact v1 attributes preserved)
    geol_features = []
    for gf in v1_geol_fc:
        p = dict(gf["properties"])
        pids = [pid for pid in p["place_ids"] if pid in flur_geom_by_id]
        g = dissolve_by_pids(pids)
        p["area_km2"] = round(area_km2(g), 2)
        p["place_count"] = len(pids)
        geol_features.append({"type": "Feature", "properties": p, "geometry": geom_to_geojson(g, decimals=5)})
    write_geojson(GEO_DIR / "geology_1870.geojson", geol_features, decimals=5)

    # 5. dialect_zones_1870.geojson (3 zones, exact v1 attributes preserved)
    dial_features = []
    for df in v1_dial_fc:
        p = dict(df["properties"])
        members = set(p["landestheil_members"])
        pids = [pid for pid, fp in flur_props_by_id.items() if fp["landestheil"] in members]
        g = dissolve_by_pids(pids)
        p["area_km2"] = round(area_km2(g), 2)
        p["fluren_count"] = len(pids)
        p["geometry_source"] = "Dissolved from organic 1870 Fluren (OSM Gemarkungen + hydro-topographic partitions)"
        dial_features.append({"type": "Feature", "properties": p, "geometry": geom_to_geojson(g, decimals=5)})
    write_geojson(GEO_DIR / "dialect_zones_1870.geojson", dial_features, decimals=5)

    # Update transect_base.json with organic Flur/territory intersections
    build_transect_z11(dem, fluren_exact)
    return fluren_exact


# ---------------------------------------------------------------------------
# Stage 4: Organic Real Woodlands (26 Forstreviere) & High-Res Hydrography
# ---------------------------------------------------------------------------
def classify_tree_class(props: dict) -> str:
    """Classify Forstrevier into symbology.js categories: 'broadleaf' | 'pine' | 'conifer'."""
    sp = (props.get("dominant_species_de") or "").lower()
    notes = (props.get("historic_notes_de") or "").lower()
    txt = sp + " " + notes
    if "laubwald" in notes or "laubholz" in txt or "buchenwald" in txt or ("rothbuche" in sp and "eiche" in sp and "fichte" not in sp[:12]):
        return "broadleaf"
    if "kiefer" in sp[:28] or "holzland" in txt or "kiefern" in notes:
        return "pine"
    if props.get("landestheil") == "Gera" and ("eiche" in sp or "buche" in sp):
        return "broadleaf"
    return "conifer"


def build_organic_forests_and_hydro() -> None:
    print("=== Stage 4: Organic Real Woodlands (26 Forstreviere) & High-Res Hydrography ===")
    fluren_fc = json.loads((GEO_DIR / "fluren_1870.geojson").read_text(encoding="utf-8"))["features"]
    flur_geom_by_id = {f["properties"]["place_id"]: clean_poly(shape(f["geometry"])) for f in fluren_fc}
    reuss_union = clean_poly(unary_union(list(flur_geom_by_id.values())))
    p_reuss = prep(reuss_union)

    # 1. Load & deduplicate real OSM woodland polygons across 4 sub-boxes
    seen_ids = set()
    wood_polys = []
    for name in ("gera", "reichenfels_schleiz", "oberland_west", "oberland_east"):
        p = CACHE_DIR / f"overpass_forests_{name}.json"
        els = json.loads(p.read_text(encoding="utf-8")).get("elements", [])
        for el in els:
            key = (el.get("type"), el.get("id"))
            if key in seen_ids:
                continue
            seen_ids.add(key)
            g = rel_to_poly(el)
            if g is None or g.is_empty:
                continue
            if not p_reuss.intersects(g):
                continue
            if area_km2(g) < 0.025:
                continue
            wood_polys.append(g)

    print(f"  Collected {len(wood_polys)} OSM woodland polygons intersecting 1870 Reuß territories")
    wood_union = clean_poly(unary_union(wood_polys))
    wood_clipped = clean_poly(wood_union.intersection(reuss_union))
    # Gently simplify and drop small woodlot noise < 0.03 km² and tiny clearings < 0.025 km²
    wood_clipped = clean_poly(wood_clipped.simplify(0.00045, preserve_topology=True))
    wood_clipped = drop_tiny_holes(wood_clipped, min_hole_km2=0.025)
    print(f"  Total organic woodland inside 1870 Reuß: {area_km2(wood_clipped):.1f} km² ({area_km2(wood_clipped)/area_km2(reuss_union)*100:.1f}% forest cover!)")

    # 2. Attribute woodlands to Brückner's 26 Forstreviere
    v1_forests = json.loads((V1_ROOT / "data/domains/nature_landuse/forests_1870.geojson").read_text(encoding="utf-8"))["features"]
    forest_features = []
    for fo in v1_forests:
        p = dict(fo["properties"])
        pids = [pid for pid in p.get("place_ids", []) if pid in flur_geom_by_id]
        revier_env = clean_poly(unary_union([flur_geom_by_id[pid] for pid in pids]))
        rev_wood = clean_poly(wood_clipped.intersection(revier_env))
        # Filter tiny residual fragments < 0.03 km²
        if rev_wood.geom_type == "MultiPolygon":
            kept = [g for g in rev_wood.geoms if area_km2(g) >= 0.03]
            if not kept and list(rev_wood.geoms):
                kept = [max(rev_wood.geoms, key=area_km2)]
            rev_wood = clean_poly(MultiPolygon(kept) if len(kept) > 1 else kept[0]) if kept else Polygon()
        if rev_wood.is_empty:
            # Fallback to revier centroid woodland patch if OSM had no large polygons
            rev_wood = clean_poly(wood_union.intersection(revier_env))
        from shapely import set_precision
        rev_wood = clean_poly(set_precision(rev_wood, 1e-4))

        tclass = classify_tree_class(p)
        p["tree_class"] = tclass
        p["morgen_1870"] = p.get("kammergut_forest_morgen")
        p["dominant_species"] = p.get("dominant_species_de", "")
        floesse = p.get("floesserei_rivers") or []
        p["floesse_river"] = ", ".join(floesse) if isinstance(floesse, list) else str(floesse)
        p["woodland_area_km2"] = round(area_km2(rev_wood), 2)
        p["geometry_source"] = "Real OSM woodland polygons (landuse=forest / natural=wood) clipped to organic 1870 Forstrevier"

        forest_features.append({
            "type": "Feature",
            "properties": p,
            "geometry": geom_to_geojson(rev_wood, decimals=4),
        })
    write_geojson(GEO_DIR / "forests_organic_1870.geojson", forest_features, decimals=4)

    # 3. High-Res Hydrography: rivers_hq.geojson
    v1_rivers = json.loads((V1_ROOT / "geo/rivers.geojson").read_text(encoding="utf-8"))["features"]
    osm_rivers_raw = json.loads((CACHE_DIR / "overpass_rivers.json").read_text(encoding="utf-8"))["elements"]
    reuss_hydro_box = reuss_union.buffer(0.06)

    by_rname = defaultdict(list)
    for el in osm_rivers_raw:
        if el.get("type") != "way" or "geometry" not in el or len(el["geometry"]) < 2:
            continue
        tags = el.get("tags", {})
        nm = (tags.get("name") or "").strip()
        if not nm:
            continue
        ls = LineString([(pt["lon"], pt["lat"]) for pt in el["geometry"]])
        if not ls.intersects(reuss_hydro_box):
            continue
        by_rname[nm].append((tags.get("waterway", "stream"), ls))

    def merge_river_lines(lines: list[LineString], tol: float = 0.00035, min_len: float = 0.008):
        clipped = []
        for ls in lines:
            c = ls.intersection(reuss_hydro_box)
            if c.is_empty:
                continue
            if c.geom_type == "LineString":
                clipped.append(c)
            elif c.geom_type == "MultiLineString":
                clipped.extend(list(c.geoms))
        if not clipped:
            return None
        merged = linemerge(clipped)
        if merged.geom_type == "LineString":
            parts = [merged]
        elif merged.geom_type == "MultiLineString":
            parts = list(merged.geoms)
        else:
            return None
        kept = []
        for p in parts:
            if p.length < min_len:
                continue
            ps = p.simplify(tol, preserve_topology=False)
            if not ps.is_empty and ps.length >= min_len:
                kept.append(ps)
        if not kept:
            return None
        return kept[0] if len(kept) == 1 else MultiLineString(kept)

    # Map v1 canonical rivers to OSM name matches
    osm_norm_lookup = defaultdict(list)
    for nm, items in by_rname.items():
        osm_norm_lookup[norm_name(nm)].append((nm, items))

    river_features = []
    used_osm_names = set()
    for vr in v1_rivers:
        props = dict(vr["properties"])
        rname = props["name"]
        nr = norm_name(rname)
        matched_lines = []
        for nm, items in by_rname.items():
            nnm = norm_name(nm)
            if nnm == nr or (len(nr) >= 5 and (nr in nnm or nnm in nr)):
                # Avoid false match like 'Saale' matching 'Saalbach'
                if nr == "saale" and nnm not in ("saale", "sachsischesaale", "saalealtarm"):
                    continue
                if nr == "elster" and "weisseelster" not in nnm:
                    continue
                matched_lines.extend([x[1] for x in items])
                used_osm_names.add(nm)
        geom = merge_river_lines(matched_lines, tol=0.00032, min_len=0.006) if matched_lines else None
        if geom is None:
            geom = shape(vr["geometry"])
        river_features.append({
            "type": "Feature",
            "properties": props,
            "geometry": geom_to_geojson(geom, decimals=4),
        })

    # Add important secondary named streams inside Reuß j. L. (rank=3) for crisp valley alignment
    reuss_tight = reuss_union.buffer(0.015)
    secondary_candidates = []
    for nm, items in by_rname.items():
        if nm in used_osm_names:
            continue
        lines = [x[1] for x in items]
        geom = merge_river_lines(lines, tol=0.00045, min_len=0.025)
        if geom is None:
            continue
        in_reuss_len = geom.intersection(reuss_tight).length
        if in_reuss_len < 0.032:  # ~2.5+ km inside Reuß
            continue
        secondary_candidates.append((in_reuss_len, nm, geom))

    secondary_candidates.sort(reverse=True)
    for _, nm, geom in secondary_candidates[:28]:
        c = geom.centroid
        basin = "Elbe/Elster" if c.y > 50.64 and c.x > 11.86 else ("Rhein/Main" if c.y < 50.43 and c.x < 11.58 else "Elbe/Saale")
        river_features.append({
            "type": "Feature",
            "properties": {
                "id": f"riv_osm_{norm_name(nm)}",
                "name": nm,
                "rank": 3,
                "basin": basin,
                "floesse": "none",
                "perlmuschel": False,
                "brueckner_fall_m": None,
                "source_page": "46–52",
                "quote_de": f"Nebenbach im reußischen Gewässernetz ({nm}, OSM hochauflösend).",
            },
            "geometry": geom_to_geojson(geom, decimals=4),
        })
    write_geojson(GEO_DIR / "rivers_hq.geojson", river_features, decimals=4)

    # 4. High-Res Historical Ponds: ponds_hq.geojson (strictly 1870 ponds — NO 20th-century reservoirs!)
    osm_ponds_raw = json.loads((CACHE_DIR / "overpass_ponds.json").read_text(encoding="utf-8"))["elements"]
    plothen_box = box(11.71, 50.59, 11.88, 50.71)
    pond_area_env = unary_union([reuss_union.buffer(0.01), plothen_box])
    p_pond_env = prep(pond_area_env)

    pond_features = []
    seen_p = set()
    RESERVOIR_KEYWORDS = ("talsperre", "stausee", "bleiloch", "hohenwarte", "vorsperre", "speicher", "pumpspeicher", "oberbecken", "unterbecken")
    for el in osm_ponds_raw:
        key = (el.get("type"), el.get("id"))
        if key in seen_p:
            continue
        seen_p.add(key)
        tags = el.get("tags", {})
        nm = (tags.get("name") or "").strip()
        if any(k in nm.lower() for k in RESERVOIR_KEYWORDS) or tags.get("water") == "reservoir":
            continue
        g = rel_to_poly(el)
        if g is None or g.is_empty:
            continue
        if not p_pond_env.intersects(g):
            continue
        a_ha = area_km2(g) * 100.0
        # Keep historical fishponds (0.35 ha .. 65 ha) -> excludes huge modern reservoirs & micro puddles
        if a_ha < 0.35 or a_ha > 65.0:
            continue
        g = clean_poly(g.simplify(0.00018, preserve_topology=True))
        if g.is_empty:
            continue
        in_plothen = plothen_box.contains(g.centroid)
        cluster = "Plothener Teiche" if in_plothen else "Reußische Teiche"
        pond_features.append({
            "type": "Feature",
            "properties": {
                "name": nm or ("Plothener Teich" if in_plothen else "Teich"),
                "cluster": cluster,
                "area_ha": round(a_ha, 2),
                "source_page": "50",
            },
            "geometry": geom_to_geojson(g, decimals=4),
        })

    # Sort largest first, cap cleanly at ~220 ponds so GeoJSON stays lightweight (< 100 KB)
    pond_features.sort(key=lambda f: -f["properties"]["area_ha"])
    pond_features = pond_features[:220]
    write_geojson(GEO_DIR / "ponds_hq.geojson", pond_features, decimals=4)

    # 5. Smooth Watershed Divide: watershed_divide.geojson
    v1_ws = json.loads((V1_ROOT / "geo/watershed_divide.geojson").read_text(encoding="utf-8"))["features"]
    ws_features = []
    for wf in v1_ws:
        g = shape(wf["geometry"])
        if g.geom_type == "LineString":
            sm = LineString(chaikin_smooth(list(g.coords), iterations=2, closed=False)).simplify(0.0003)
        else:
            sm = g
        ws_features.append({
            "type": "Feature",
            "properties": wf["properties"],
            "geometry": geom_to_geojson(sm, decimals=4),
        })
    write_geojson(GEO_DIR / "watershed_divide.geojson", ws_features, decimals=4)


# ---------------------------------------------------------------------------
# Stage 5: Topological QA Verification & Multi-Panel Cartographic QA Plot
# ---------------------------------------------------------------------------
def run_qa_stage(qa_path: pathlib.Path = QA_DEFAULT_PATH) -> None:
    print("=== Stage 5: Topological Verification & Multi-Panel QA Figure ===")
    fluren = json.loads((GEO_DIR / "fluren_1870.geojson").read_text(encoding="utf-8"))["features"]
    terr = json.loads((GEO_DIR / "territories_1870.geojson").read_text(encoding="utf-8"))["features"]
    ja = json.loads((GEO_DIR / "justizaemter_1870.geojson").read_text(encoding="utf-8"))["features"]
    par = json.loads((GEO_DIR / "parochien_1870.geojson").read_text(encoding="utf-8"))["features"]
    geol = json.loads((GEO_DIR / "geology_1870.geojson").read_text(encoding="utf-8"))["features"]
    dial = json.loads((GEO_DIR / "dialect_zones_1870.geojson").read_text(encoding="utf-8"))["features"]
    forests = json.loads((GEO_DIR / "forests_organic_1870.geojson").read_text(encoding="utf-8"))["features"]
    contours = json.loads((GEO_DIR / "contours_50m.geojson").read_text(encoding="utf-8"))["features"]
    rivers = json.loads((GEO_DIR / "rivers_hq.geojson").read_text(encoding="utf-8"))["features"]
    ponds = json.loads((GEO_DIR / "ponds_hq.geojson").read_text(encoding="utf-8"))["features"]
    hs_meta = json.loads((GEO_DIR / "hillshade_meta.json").read_text(encoding="utf-8"))

    # 1. Fluren validity & pairwise overlap checks
    f_geoms = [shape(f["geometry"]) for f in fluren]
    invalid_f = sum(1 for g in f_geoms if not g.is_valid)
    max_ov = 0.0
    ov_pairs = 0
    for i in range(len(f_geoms)):
        bi = f_geoms[i].bounds
        for j in range(i + 1, len(f_geoms)):
            bj = f_geoms[j].bounds
            if bi[2] < bj[0] or bj[2] < bi[0] or bi[3] < bj[1] or bj[3] < bi[1]:
                continue
            if f_geoms[i].intersects(f_geoms[j]):
                a = area_km2(f_geoms[i].intersection(f_geoms[j]))
                if a > 0.0001:
                    ov_pairs += 1
                    max_ov = max(max_ov, a)

    fluren_union = clean_poly(unary_union(f_geoms))
    print(f"  Fluren: {len(fluren)} features | invalid={invalid_f} | overlaps(>0.0001 km²)={ov_pairs} (max={max_ov:.6f} km²) | total_area={area_km2(fluren_union):.2f} km²")

    for name, fc in [
        ("territories_1870", terr),
        ("justizaemter_1870", ja),
        ("parochien_1870", par),
        ("geology_1870", geol),
        ("dialect_zones_1870", dial),
    ]:
        gs = [shape(f["geometry"]) for f in fc]
        inv = sum(1 for g in gs if not g.is_valid)
        u = clean_poly(unary_union(gs))
        sd = area_km2(fluren_union.symmetric_difference(u))
        print(f"  {name}: {len(fc)} features | invalid={inv} | sym_diff_vs_fluren={sd:.6f} km²")

    # Verify Röpsen enclave hole in Gera-Hauptland
    gera_h = [t for t in terr if t["properties"]["id"] == "gera_hauptland"][0]
    print(
        f"  Gera-Hauptland check: parts={gera_h['properties']['polygon_parts']}, "
        f"enclave_holes={gera_h['properties']['enclave_holes']}, area={gera_h['properties']['area_km2']} km²"
    )

    # Check forest validity
    for_inv = sum(1 for f in forests if not shape(f["geometry"]).is_valid)
    for_area = sum(f["properties"]["woodland_area_km2"] for f in forests)
    print(f"  Forests organic: {len(forests)} Forstreviere | invalid={for_inv} | total_woodland={for_area:.1f} km²")

    # 2. Generate crisp 4-panel cartographic QA figure
    qa_path.parent.mkdir(parents=True, exist_ok=True)
    hs_light = Image.open(IMG_DIR / "hillshade_light.webp").convert("RGBA")
    hs_dark = Image.open(IMG_DIR / "hillshade_dark.webp").convert("RGBA")
    (hs_s, hs_w), (hs_n, hs_e) = hs_meta["bounds"]

    fig, axes = plt.subplots(2, 2, figsize=(15, 16), dpi=150)
    fig.patch.set_facecolor("#f4efe4")

    def plot_geom(ax, g, **kw):
        if g.is_empty:
            return
        if g.geom_type == "Polygon":
            x, y = g.exterior.xy
            ax.fill(x, y, **kw)
            for ring in g.interiors:
                hx, hy = ring.xy
                ax.fill(hx, hy, facecolor="#f5f0e5", edgecolor=kw.get("edgecolor", "none"), linewidth=kw.get("linewidth", 0.5))
        elif g.geom_type == "MultiPolygon":
            for p in g.geoms:
                plot_geom(ax, p, **kw)

    def plot_line(ax, g, **kw):
        if g.is_empty:
            return
        if g.geom_type == "LineString":
            x, y = g.xy
            ax.plot(x, y, **kw)
        elif g.geom_type == "MultiLineString":
            for ls in g.geoms:
                x, y = ls.xy
                ax.plot(x, y, **kw)

    # Panel 1: Full Atlas — Swiss Light Hillshade + 50 m Contours + Organic 1870 Territories & Rivers
    ax = axes[0, 0]
    ax.set_facecolor("#f3ede0")
    ax.imshow(hs_light, extent=[hs_w, hs_e, hs_s, hs_n], aspect="auto", zorder=1)
    for cf in contours:
        is_idx = cf["properties"]["index"]
        plot_line(ax, shape(cf["geometry"]), color="#7a644b", linewidth=0.55 if is_idx else 0.25, alpha=0.45 if is_idx else 0.22, zorder=2)
    terr_colors = {"gera_hauptland": "#b5523d", "gera_exklave_lichtenberg": "#d1735a", "pflege_reichenfels_hohenleuben": "#5d7d63", "schleiz_hauptland": "#c99642", "lobenstein_ebersdorf_oberland": "#5b6d8a"}
    for t in terr:
        tid = t["properties"]["id"]
        plot_geom(ax, shape(t["geometry"]), facecolor=terr_colors.get(tid, "#888"), edgecolor="#3a281c", linewidth=1.1, alpha=0.35, zorder=3)
    for rf in rivers:
        rk = rf["properties"].get("rank", 3)
        plot_line(ax, shape(rf["geometry"]), color="#214d75", linewidth=1.3 if rk == 1 else (0.75 if rk == 2 else 0.4), alpha=0.85, zorder=4)
    ax.set_xlim(11.42, 12.24); ax.set_ylim(50.36, 50.99)
    ax.set_title("1. Swiss Schummerung (Light) + 50 m Contours + 5 Organic 1870 Territories", fontsize=11, fontweight="bold", color="#2c1f16")

    # Panel 2: Organic 177 Fluren colored by shape_source (Zoom on Gera + Röpsen Enclave + Lichtenberg Exclave)
    ax = axes[0, 1]
    ax.set_facecolor("#f3ede0")
    ax.imshow(hs_light, extent=[hs_w, hs_e, hs_s, hs_n], aspect="auto", zorder=1, alpha=0.85)
    src_palette = {"osm_ortsteil": "#3b7a57", "osm_subdivided": "#c98b32", "hydro_voronoi": "#5a7ba8"}
    for f in fluren:
        ss = f["properties"]["shape_source"]
        plot_geom(ax, shape(f["geometry"]), facecolor=src_palette.get(ss, "#999"), edgecolor="#2b2118", linewidth=0.55, alpha=0.45, zorder=2)
    for rf in rivers:
        plot_line(ax, shape(rf["geometry"]), color="#1a4870", linewidth=1.1 if rf["properties"].get("rank", 3) == 1 else 0.5, alpha=0.9, zorder=3)
    ax.set_xlim(11.86, 12.22); ax.set_ylim(50.77, 50.98)
    ax.set_title("2. Gera Detail: Organic Fluren, Röpsen Enclave Hole & Lichtenberg Exclave", fontsize=11, fontweight="bold", color="#2c1f16")
    ax.legend(
        handles=[mpatches.Patch(color=c, alpha=0.6, label=k) for k, c in src_palette.items()],
        loc="lower left", fontsize=8, frameon=True, facecolor="#faf6ed",
    )

    # Panel 3: Organic Woodlands for 26 Brückner Forstreviere + Plothener Teiche
    ax = axes[1, 0]
    ax.set_facecolor("#f3ede0")
    ax.imshow(hs_light, extent=[hs_w, hs_e, hs_s, hs_n], aspect="auto", zorder=1, alpha=0.8)
    for t in terr:
        plot_geom(ax, shape(t["geometry"]), facecolor="none", edgecolor="#5c4635", linewidth=0.9, zorder=2)
    fcolors = {"conifer": "#2d5a3f", "pine": "#638448", "broadleaf": "#8aa15c"}
    for fo in forests:
        tc = fo["properties"].get("tree_class", "conifer")
        plot_geom(ax, shape(fo["geometry"]), facecolor=fcolors.get(tc, "#2d5a3f"), edgecolor="#1e3d2a", linewidth=0.25, alpha=0.78, zorder=3)
    for pf in ponds:
        plot_geom(ax, shape(pf["geometry"]), facecolor="#2e739e", edgecolor="#184766", linewidth=0.25, alpha=0.9, zorder=4)
    for rf in rivers:
        if rf["properties"].get("rank", 3) <= 2:
            plot_line(ax, shape(rf["geometry"]), color="#214d75", linewidth=0.9, alpha=0.75, zorder=4)
    ax.set_xlim(11.42, 12.24); ax.set_ylim(50.36, 50.99)
    ax.set_title(f"3. Real Organic Woodlands (26 Brückner Forstreviere, {for_area:.0f} km²) & {len(ponds)} Ponds", fontsize=11, fontweight="bold", color="#2c1f16")
    ax.legend(
        handles=[mpatches.Patch(color=c, alpha=0.8, label=k) for k, c in fcolors.items()],
        loc="lower right", fontsize=8, frameon=True, facecolor="#faf6ed",
    )

    # Panel 4: Dark Mode Swiss Relief + Saale Canyon & Lobenstein-Oberland Organic Gemarkungen
    ax = axes[1, 1]
    ax.set_facecolor("#141a24")
    ax.imshow(hs_dark, extent=[hs_w, hs_e, hs_s, hs_n], aspect="auto", zorder=1)
    for cf in contours:
        if cf["properties"]["index"]:
            plot_line(ax, shape(cf["geometry"]), color="#8ea4bf", linewidth=0.45, alpha=0.35, zorder=2)
    for f in fluren:
        if f["properties"]["landestheil"] in ("Lobenstein-Ebersdorf", "Schleiz"):
            plot_geom(ax, shape(f["geometry"]), facecolor="#385270", edgecolor="#d4c6a9", linewidth=0.5, alpha=0.22, zorder=3)
    for rf in rivers:
        plot_line(ax, shape(rf["geometry"]), color="#6ab4e8", linewidth=1.3 if rf["properties"].get("rank", 3) == 1 else 0.55, alpha=0.85, zorder=4)
    ax.set_xlim(11.43, 11.96); ax.set_ylim(50.37, 50.69)
    ax.set_title("4. Dark Mode Swiss Hillshade: Oberland, Saale Canyon & Organic Gemarkungen", fontsize=11, fontweight="bold", color="#2c1f16")

    for ax_i in axes.ravel():
        ax_i.tick_params(labelsize=8)
        ax_i.set_xlabel("Longitude (°E)", fontsize=8)
        ax_i.set_ylabel("Latitude (°N)", fontsize=8)

    fig.suptitle(
        "Reuß j. L. 1870 GIS Atlas v2 — High-Resolution Cartographic QA (DEM z=11, Organic OSM Gemarkungen & Woodlands)",
        fontsize=13, fontweight="bold", color="#241911", y=0.992,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.985])
    fig.savefig(qa_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  -> Saved QA plot: {qa_path} ({qa_path.stat().st_size / 1024:.1f} KB)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--dem", action="store_true")
    ap.add_argument("--fluren", action="store_true")
    ap.add_argument("--forests", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    dem = None
    if args.all or args.fetch:
        fetch_terrarium_tiles()
        fetch_osm_data()
    if args.all or args.dem:
        dem = run_dem_stage()
    if args.all or args.fluren:
        if dem is None:
            dem = TerrariumDEM.load_cropped()
        build_organic_fluren_and_dissolves(dem)
    if args.all or args.forests:
        build_organic_forests_and_hydro()
    if args.all or args.qa:
        run_qa_stage()


if __name__ == "__main__":
    main()
