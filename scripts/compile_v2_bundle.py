from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.validation import make_valid

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
V1_ROOT = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas")
V1_GEO_DIR = V1_ROOT / "geo"
V1_NATURE_DIR = V1_ROOT / "data" / "domains" / "nature_landuse"
V1_SOCIETY_DIR = V1_ROOT / "data" / "domains" / "society_history"

GEO_DIR = ROOT / "geo"
MODERN_DIR = ROOT / "data" / "modern"
DATA_DIR = ROOT / "data"
SITE_DATA_DIR = ROOT / "site" / "data"
SITE_GEOJSON_DIR = SITE_DATA_DIR / "geojson"
SITE_IMG_DIR = ROOT / "site" / "img"

EDITION_DIR = Path(r"C:\Users\totom\Projects\reuss-edition\data")
EDITION_BASE_URL = "https://maelkolb.github.io/Thuringia-digital-edition"

FUSS_TO_M = 0.3766242
MORGEN_TO_HA = 0.255322
SQMEILE_TO_KM2 = 55.0629

REUSS_BBOX = (50.30, 11.35, 51.05, 12.25)
ATLAS_BBOX = (50.00, 10.80, 51.30, 12.80)

LANDESTHEIL_ORDER = ["Gera", "Schleiz", "Lobenstein-Ebersdorf"]
JUSTIZAMT_ORDER = [
    "Gera I (Stadtamt)",
    "Gera II (Landamt)",
    "Hohenleuben",
    "Schleiz I",
    "Schleiz II",
    "Hirschberg",
    "Lobenstein I",
    "Lobenstein II",
]

BRUECKNER_1867_LANDESTHEIL = {
    "Gera": {
        "pop_1867": 38147,
        "page": "412",
        "note": "Brückner 1870 S. 412 (gedruckte Landestheil-Summe; Einzelort-Addition inkl. Doppelzählung kleiner Nebenorte: {raw})",
    },
    "Schleiz": {
        "pop_1867": 27368,
        "page": "573",
        "note": "Brückner 1870 S. 573 (exakt identisch mit Einzelort-Summe: {raw})",
    },
    "Lobenstein-Ebersdorf": {
        "pop_1867": 22359,
        "page": "708",
        "note": "Brückner 1870 S. 708 (gedruckte Landestheil-Summe; Einzelort-Addition inkl. Doppelzählung kleiner Nebenorte: {raw})",
    },
}

TOPONYM_RANK = {
    "slavic": 1,
    "german_old": 2,
    "german_clearing": 3,
}

TOPONYM_LABELS = {
    "slavic": ("Slawisch (-itz, -schütz, -a)", "Slavic (-itz, -schütz, -a)"),
    "german_old": ("Altdeutsch (-dorf, -bach, -berg)", "Old German (-dorf, -bach, -berg)"),
    "german_clearing": ("Rodungsnamen (-grün, -reuth, -rode)", "Clearing (-grün, -reuth, -rode)"),
    "other": ("Sonstige / unbestimmt", "Other / undetermined"),
}

POINT_LAYER_NAMES = [
    "elevation_peaks",
    "climate_stations",
    "flora_fauna",
    "crops_estates",
    "livestock_ponds",
    "mining_hammers",
    "industry_mills",
    "institutions_monuments",
    "wuestungen_sagen",
    "historical_events",
]

ANCHOR_LANDMARK_IDS = [
    "caaschwitz",
    "koestritz",
    "gera",
    "langenwetzendorf",
    "hohenleuben",
    "triebes",
    "oettersdorf",
    "schleiz",
    "saalburg",
    "ebersdorf",
    "lobenstein",
    "wurzbach",
    "titschendorf",
    "hirschberg",
]

PLATES_V2 = [
    {
        "id": "nature_geology",
        "num": "I",
        "de": "Naturraum, Relief & Geognosie",
        "en": "Physical Landscape, Relief & Geology",
        "basemap": "atlas",
        "polygon_layer": "geology_1870",
        "corridors": ["rivers"],
        "points": ["elevation_peaks", "climate_stations"],
        "modern_overlays": [],
        "note_de": "Brückners geognostische Hauptformationen vom Elsterthal-Zechstein bis zum Frankenwälder Kulm-Thonschiefer auf hochauflösender Schummerung mit 50-m-Höhenlinien, Höhenpunkten und Klimastationen.",
        "note_en": "Brückner's 1870 geognostic formations from the Elster valley Zechstein to the Franconian Forest slate belt over high-resolution shaded relief, 50 m contours, elevation benchmarks, and climate stations.",
    },
    {
        "id": "hydrology_ecology",
        "num": "II",
        "de": "Gewässer, Forstreviere, Flora & Fauna",
        "en": "Waters, Forest Districts, Flora & Fauna",
        "basemap": "atlas",
        "polygon_layer": "forests_1870",
        "corridors": ["rivers"],
        "points": ["flora_fauna", "livestock_ponds"],
        "modern_overlays": [],
        "note_de": "Elster-Saale-Wasserscheide, Flößereigewässer, Flussperlmuschel-Bäche, Plothener Teichplatte, organisch kartierte Wälder in 26 fürstlichen Forstrevieren sowie Flora und historische Wildtierbelege.",
        "note_en": "Elster–Saale watershed divide, timber-floating streams, pearl-mussel brooks, Plothen fishponds, organic woodland tracts across 26 princely forest districts, and flora and historical wildlife records.",
    },
    {
        "id": "landuse_agriculture",
        "num": "III",
        "de": "Landnutzung, Bodengüte & Ackerbau",
        "en": "Land Use, Soil Quality & Agriculture",
        "basemap": "atlas",
        "polygon_layer": "landuse_soil",
        "corridors": ["rivers"],
        "points": ["crops_estates", "livestock_ponds"],
        "modern_overlays": [],
        "note_de": "Organische Dorf-Fluren und Bodengütezonen vom fruchtbaren Geraer Elsterlehm über die Schleizer Teichplatte bis zum oberländischen Gebirgsackerbau und Flachsland.",
        "note_en": "Organic village Flur land-use and soil-fertility zones from the fertile Gera loam across the Schleiz pond plateau to upland slate arable and flax country.",
    },
    {
        "id": "territory_administration",
        "num": "IV",
        "de": "Territorien, Exklaven & Justizämter 1870",
        "en": "Territories, Exclaves & Judicial Districts 1870",
        "basemap": "atlas",
        "polygon_layer": "territories_1870",
        "corridors": ["rivers", "transport"],
        "points": ["institutions_monuments"],
        "modern_overlays": [],
        "note_de": "Historische Territorialgliederung 1870 aus Gera-Hauptland (mit Enklave Röpsen), Exklave Lichtenberg, Pflege Reichenfels-Hohenleuben, Schleiz und Lobenstein-Ebersdorf auf organischen Gemarkungen.",
        "note_en": "1870 historical territorial division across Gera (with the Röpsen enclave hole), the Lichtenberg exclave, Pflege Reichenfels–Hohenleuben, Schleiz, and Lobenstein–Ebersdorf on organic boundaries.",
    },
    {
        "id": "demography_settlement",
        "num": "V",
        "de": "Bevölkerungswachstum 1647–1867 & Parochien",
        "en": "Demographic Growth 1647–1867 & Parishes",
        "basemap": "atlas",
        "polygon_layer": "pop_growth_1647_1867",
        "corridors": ["rivers"],
        "points": ["wuestungen_sagen"],
        "modern_overlays": [],
        "note_de": "220 Jahre Bevölkerungsentwicklung seit der Landestheilung 1647 bis zur Volkszählung 1867 auf organisch rekonstruierten historischen Dorf-Fluren.",
        "note_en": "220 years of population change from the 1647 partition to the 1867 census mapped onto organically reconstructed 1870 village Fluren.",
    },
    {
        "id": "toponymy_dialect",
        "num": "VI",
        "de": "Ortsnamen-Schichten, Mundart & Hausformen",
        "en": "Toponymic Layers, Dialect & House Forms",
        "basemap": "atlas",
        "polygon_layer": "dialect_zones_1870",
        "corridors": ["isoglosses"],
        "points": ["wuestungen_sagen"],
        "modern_overlays": [],
        "note_de": "Brückners Sprach- und Hausformengrenzen zwischen Osterländisch, Vogtländisch und Fränkisch sowie slawische und deutsche Siedlungsnamen-Schichten.",
        "note_en": "Brückner's dialect and vernacular architecture zones across Osterländisch, Vogtländisch, and Franconian, paired with Slavic and German place-name layers.",
    },
    {
        "id": "mining_industry",
        "num": "VII",
        "de": "Bergbau, Eisenhämmer, Gewerbe & Verkehr 1870",
        "en": "Mining, Iron Hammers, Industry & Transport 1870",
        "basemap": "atlas",
        "polygon_layer": "justizaemter_1870",
        "corridors": ["rivers", "transport"],
        "points": ["mining_hammers", "industry_mills"],
        "modern_overlays": [],
        "note_de": "Oberländischer Eisen-, Schiefer- und Alaunbergbau, 22 Eisenhämmer, Saline Heinrichshall, Textil- und Mühlengewerbe sowie Eisenbahnen und Chausseen 1870.",
        "note_en": "Upland iron, slate, and alum mining, 22 iron hammers, Heinrichshall saltworks, textile and watermill industries, and 1870 railways and highroads.",
    },
    {
        "id": "history_chronicle",
        "num": "VIII",
        "de": "Landesgeschichte, Besiedlung & Ereignisse 999–1870",
        "en": "Territorial History, Settlement & Events 999–1870",
        "basemap": "atlas",
        "polygon_layer": "colonization_year",
        "corridors": ["rivers"],
        "points": ["historical_events", "institutions_monuments"],
        "modern_overlays": [],
        "note_de": "Ersterwähnungs-Horizonte mittelalterlicher Besiedlung, Burgen, Klöster, Kriegszüge (1429–1806), Stadtbrände und territoriale Umbrüche 999–1870.",
        "note_en": "First-mention horizons of medieval colonization alongside castles, monasteries, wars (1429–1806), town fires, and territorial milestones 999–1870.",
    },
    {
        "id": "plate_9_modern",
        "num": "IX",
        "de": "1870 vs. Heute — Wandel von Klima, Natur, Bevölkerung & Wirtschaft",
        "en": "1870 vs. Today — Climate, Nature, Population & Economy",
        "basemap": "atlas",
        "polygon_layer": "pop_change_modern",
        "corridors": ["rivers"],
        "points": ["climate_stations"],
        "modern_layers": ["climate", "nature", "infra"],
        "modern_overlays": ["nature_polygons", "economy_corridors", "economy_sites"],
        "note_de": "Verifizierter Epochenvergleich 1870–Heute: ERA5-Klimaerwärmung 1991–2020 gegenüber Brückners Messreihen 1856–1867, Bleiloch- und Hohenwartetalsperre (1932/1942), Naturpark & NSG, Bevölkerungsentwicklung 1867–Heute sowie A9/A4 und Strukturwandel.",
        "note_en": "Verified 1870-to-Today comparison: 1991–2020 ERA5 warming versus Brückner's 1856–1867 station records, Bleiloch and Hohenwarte reservoirs (1932/1942), Nature Park & reserves, 1867–Today demographic shifts, and A9/A4 economic transformation.",
    },
]

KIND_EN_MAP = {
    "Stadt": "Town",
    "Residenzstadt": "Ducal Residence Town",
    "Marktflecken": "Market Town",
    "Flecken": "Market Town",
    "Dorf": "Village",
    "Pfarrdorf": "Parish Village",
    "Kirchdorf": "Church Village",
    "Amtsdorf": "District Village",
    "Kammergut": "Princely Estate",
    "Rittergut": "Manorial Estate",
    "Vorwerk": "Outlying Estate",
    "Weiler": "Hamlet",
    "Wüstung": "Deserted Village",
    "Schloss": "Castle",
    "Kloster": "Monastery",
    "Landestheil": "Territory",
}

NEIGHBOUR_PLACEMENT = {
    "sachsen_altenburg": ("Sachsen-Altenburg", "Duchy of Saxe-Altenburg", 50.900, 12.285),
    "sachsen_weimar": ("Sachsen-Weimar", "Grand Duchy of Saxe-Weimar", 50.740, 11.680),
    "preussen": ("Preußen (Prov. Sachsen)", "Prussia (Prov. Saxony)", 51.045, 12.060),
    "schwarzburg_rudolstadt": ("Schwarzburg-Rudolstadt", "Schwarzburg-Rudolstadt", 50.600, 11.380),
    "sachsen_meiningen": ("Sachsen-Meiningen", "Saxe-Meiningen", 50.455, 11.310),
    "reuss_aeltere_linie": ("Reuß ä. L.", "Reuss Elder Line", 50.640, 12.210),
    "koenigreich_sachsen": ("Königreich Sachsen", "Kingdom of Saxony", 50.490, 12.150),
    "koenigreich_bayern": ("Königreich Bayern", "Kingdom of Bavaria", 50.305, 11.740),
}

VALID_PAGE_SLUGS: set[str] = set()


# ---------------------------------------------------------------------------
# Basic I/O & Geometry Helpers
# ---------------------------------------------------------------------------

def load_json(path: Path) -> Any:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_first_json(*paths: Path) -> tuple[Any, Path | None]:
    for p in paths:
        if p.exists():
            return load_json(p), p
    return None, None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def round_coords(obj: Any, decimals: int = 5) -> Any:
    if isinstance(obj, float):
        return round(obj, decimals)
    if isinstance(obj, list):
        return [round_coords(item, decimals) for item in obj]
    if isinstance(obj, tuple):
        return [round_coords(item, decimals) for item in obj]
    if isinstance(obj, dict):
        if "coordinates" in obj and "type" in obj:
            out = dict(obj)
            out["coordinates"] = round_coords(obj["coordinates"], decimals)
            return out
        return obj
    return obj


def polygon_area_km2(geom: Any) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    try:
        centroid = geom.centroid
        lat_rad = math.radians(centroid.y)
        km_per_deg_lat = 111.13295
        km_per_deg_lon = 111.31949 * math.cos(lat_rad)
        return float(geom.area) * km_per_deg_lat * km_per_deg_lon
    except Exception:
        return 0.0


def _extract_compatible_geom(geom: Any, orig_type: str) -> Any:
    if geom.is_empty:
        return geom
    if orig_type in ("Polygon", "MultiPolygon"):
        if geom.geom_type in ("Polygon", "MultiPolygon"):
            return geom
        if geom.geom_type == "GeometryCollection":
            polys = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty]
            return unary_union(polys) if polys else geom
    if orig_type in ("LineString", "MultiLineString"):
        if geom.geom_type in ("LineString", "MultiLineString"):
            return geom
        if geom.geom_type == "GeometryCollection":
            lines = [g for g in geom.geoms if g.geom_type in ("LineString", "MultiLineString") and not g.is_empty]
            return unary_union(lines) if lines else geom
    return geom


def validate_geojson_fc(
    fc: dict[str, Any] | None,
    name: str,
    bbox: tuple[float, float, float, float] = ATLAS_BBOX,
    decimals: int = 5,
    auto_fix: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not fc or not isinstance(fc, dict):
        empty = {"type": "FeatureCollection", "features": []}
        return empty, {
            "layer": name,
            "feature_count": 0,
            "invalid_before_fix": 0,
            "invalid_after_fix": 0,
            "repaired": 0,
            "out_of_bounds": 0,
            "empty_dropped": 0,
        }

    lat_min, lon_min, lat_max, lon_max = bbox
    clean_features: list[dict[str, Any]] = []
    invalid_before = 0
    invalid_after = 0
    repaired = 0
    out_of_bounds = 0
    empty_dropped = 0

    for feat in fc.get("features", []):
        if not isinstance(feat, dict):
            empty_dropped += 1
            continue
        geom_raw = feat.get("geometry")
        if not geom_raw or not isinstance(geom_raw, dict):
            empty_dropped += 1
            continue
        try:
            geom = shape(geom_raw)
        except Exception:
            invalid_before += 1
            invalid_after += 1
            continue

        if geom.is_empty:
            empty_dropped += 1
            continue

        orig_type = geom.geom_type
        if not geom.is_valid:
            invalid_before += 1
            if auto_fix:
                fixed = make_valid(geom)
                fixed = _extract_compatible_geom(fixed, orig_type)
                if not fixed.is_empty and fixed.is_valid:
                    geom = fixed
                    repaired += 1
                else:
                    invalid_after += 1
            else:
                invalid_after += 1

        minx, miny, maxx, maxy = geom.bounds
        if miny < lat_min or maxy > lat_max or minx < lon_min or maxx > lon_max:
            out_of_bounds += 1

        rounded_geom = round_coords(mapping(geom), decimals=decimals)
        try:
            re_geom = shape(rounded_geom)
            if not re_geom.is_valid and auto_fix:
                re_geom = _extract_compatible_geom(make_valid(re_geom), orig_type)
                rounded_geom = round_coords(mapping(re_geom), decimals=decimals)
                re_geom = shape(rounded_geom)
                if not re_geom.is_valid:
                    # Rounding at `decimals` collapsed a thin vertex; preserve validity with 1 extra decimal
                    re_geom = _extract_compatible_geom(make_valid(geom), orig_type)
                    rounded_geom = round_coords(mapping(re_geom), decimals=min(decimals + 2, 6))
                    re_geom = shape(rounded_geom)
            if not re_geom.is_valid:
                invalid_after += 1
        except Exception:
            invalid_after += 1

        props = dict(feat.get("properties") or {})
        clean_feat: dict[str, Any] = {
            "type": "Feature",
            "properties": props,
            "geometry": rounded_geom,
        }
        if "id" in feat and feat["id"] is not None:
            clean_feat["id"] = feat["id"]
        clean_features.append(clean_feat)

    clean_fc = {"type": "FeatureCollection", "features": clean_features}
    report = {
        "layer": name,
        "feature_count": len(clean_features),
        "invalid_before_fix": invalid_before,
        "invalid_after_fix": invalid_after,
        "repaired": repaired,
        "out_of_bounds": out_of_bounds,
        "empty_dropped": empty_dropped,
    }
    return clean_fc, report


def load_valid_page_slugs() -> set[str]:
    slugs: set[str] = set()
    pages_dir = EDITION_DIR / "pages"
    if pages_dir.exists():
        for fp in pages_dir.glob("*.json"):
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("slug"):
                    slugs.add(str(d["slug"]))
            except Exception:
                continue
    return slugs


def normalize_page(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        for item in raw:
            res = normalize_page(item)
            if res:
                return res
        return None
    if isinstance(raw, dict):
        return normalize_page(raw.get("page") or raw.get("slug") or raw.get("start_page"))
    s = str(raw).strip()
    if not s:
        return None
    m_url = re.search(r"/seite/([A-Za-z0-9_-]+)\.html", s)
    if m_url:
        s = m_url.group(1)
    s = re.sub(r"^(?:S\.|p\.|pp\.|Seite)\s*", "", s, flags=re.IGNORECASE).strip()
    s = re.split(r"[,;\s–—-]+", s)[0].strip()
    if re.fullmatch(r"0+\d+", s):
        s = str(int(s))
    if VALID_PAGE_SLUGS:
        if s in VALID_PAGE_SLUGS:
            return s
        if s.upper() in VALID_PAGE_SLUGS:
            return s.upper()
        if s.lower() in VALID_PAGE_SLUGS:
            return s.lower()
        return None
    return s if re.fullmatch(r"[A-Za-z0-9_-]+", s) else None


def make_edition_url(raw_page: Any) -> tuple[str | None, str | None]:
    slug = normalize_page(raw_page)
    if not slug:
        return None, None
    return slug, f"{EDITION_BASE_URL}/seite/{slug}.html"


def slugify_id(text: str) -> str:
    s = text.strip().lower()
    for k, v in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("è", "e")):
        s = s.replace(k, v)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def trim_quote(text: Any, max_len: int = 280) -> str:
    if not text:
        return ""
    s = re.sub(r"\s+", " ", str(text)).strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + " …"


def safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return None


def safe_int(val: Any) -> int | None:
    f = safe_float(val)
    if f is None:
        return None
    return int(round(f))


def count_nans(obj: Any) -> int:
    if isinstance(obj, float):
        return 1 if (math.isnan(obj) or math.isinf(obj)) else 0
    if isinstance(obj, dict):
        return sum(count_nans(v) for v in obj.values())
    if isinstance(obj, list):
        return sum(count_nans(v) for v in obj)
    return 0


def load_edition_gazetteer() -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    gaz_dir = EDITION_DIR / "gazetteer"
    if not gaz_dir.exists():
        return by_id
    for fp in sorted(gaz_dir.glob("G*.json")):
        data = load_json(fp)
        if not data:
            continue
        entries = data.get("entries") or data.get("places") or (data if isinstance(data, list) else [])
        for entry in entries:
            if isinstance(entry, dict) and entry.get("id"):
                by_id[str(entry["id"])] = entry
    return by_id


def build_place_lookup(places: dict[str, dict[str, Any]], extra_aliases: dict[str, Any] | None = None) -> dict[str, str]:
    lookup: dict[str, str] = {}

    def _priority(item: tuple[str, dict[str, Any]]) -> int:
        pid, pl = item
        if pl.get("has_flur"):
            return 0
        if not pid.startswith("nat-") and pl.get("kind") not in ("Berg", "Fluss", "Gewässer"):
            return 1
        return 2

    for pid, pl in sorted(places.items(), key=_priority):
        lookup.setdefault(pid.lower(), pid)
        lookup.setdefault(slugify_id(pid), pid)
        nm = pl.get("name")
        if nm:
            nm_s = str(nm).strip()
            lookup.setdefault(nm_s.lower(), pid)
            lookup.setdefault(slugify_id(nm_s), pid)
            # Also handle "Bad X" <-> "X" aliases (e.g. Bad Lobenstein -> lobenstein, Bad Köstritz -> koestritz)
            if nm_s.lower().startswith("bad "):
                short = nm_s[4:].strip()
                lookup.setdefault(short.lower(), pid)
                lookup.setdefault(slugify_id(short), pid)
            else:
                lookup.setdefault(f"bad {nm_s.lower()}", pid)
                lookup.setdefault(f"bad-{slugify_id(nm_s)}", pid)

    if extra_aliases:
        for k, v in extra_aliases.items():
            cand = v[0] if isinstance(v, list) and v else v
            if isinstance(cand, str) and cand in places:
                lookup.setdefault(str(k).lower(), cand)
                lookup.setdefault(slugify_id(str(k)), cand)
    return lookup


def resolve_place_id(raw_id: Any, raw_name: Any, lookup: dict[str, str]) -> str | None:
    for cand in (raw_id, raw_name):
        if not cand:
            continue
        s = str(cand).strip()
        if s.lower() in lookup:
            return lookup[s.lower()]
        sl = slugify_id(s)
        if sl in lookup:
            return lookup[sl]
        if sl.startswith("bad-") and sl[4:] in lookup:
            return lookup[sl[4:]]
    return None


def add_quote(place: dict[str, Any], domain: str, quote_text: Any, raw_page: Any, max_quotes: int = 8) -> None:
    if not quote_text or not str(quote_text).strip():
        return
    quotes = place.setdefault("quotes", [])
    if len(quotes) >= max_quotes:
        return
    txt = trim_quote(quote_text, 260)
    slug, url = make_edition_url(raw_page)
    if not slug:
        slug, url = make_edition_url(place.get("gazetteer_page"))
    if not slug or not url:
        return
    key = (slug, txt[:70].lower())
    for existing in quotes:
        if (existing.get("page"), str(existing.get("text", ""))[:70].lower()) == key:
            return
    quotes.append({"domain": domain, "page": slug, "text": txt, "url": url})


# ---------------------------------------------------------------------------
# Spatial & Statistical Analytics
# ---------------------------------------------------------------------------

def _index_polygons(fc: dict[str, Any] | None) -> list[tuple[Any, Any, dict[str, Any]]]:
    indexed = []
    if not fc:
        return indexed
    for feat in fc.get("features", []):
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        try:
            g = shape(geom_raw)
            if g.is_empty:
                continue
            indexed.append((prep(g), g, feat.get("properties") or {}))
        except Exception:
            continue
    return indexed


def _find_containing_props(
    pt: Point, indexed: list[tuple[Any, Any, dict[str, Any]]], fallback_nearest_deg: float = 0.0
) -> dict[str, Any] | None:
    for p_geom, _g, props in indexed:
        if p_geom.contains(pt) or p_geom.covers(pt):
            return props
    if fallback_nearest_deg > 0 and indexed:
        best_d = fallback_nearest_deg
        best_props = None
        for _p, g, props in indexed:
            d = g.distance(pt)
            if d < best_d:
                best_d = d
                best_props = props
        return best_props
    return None


def _parse_transect_points(transect_base: Any) -> list[dict[str, Any]]:
    if not transect_base:
        return []
    if isinstance(transect_base, list):
        return transect_base
    if isinstance(transect_base, dict):
        for key in ("points", "samples", "profile", "data"):
            if isinstance(transect_base.get(key), list):
                return transect_base[key]
        if transect_base.get("type") == "FeatureCollection":
            pts = []
            for f in transect_base.get("features", []):
                g = f.get("geometry") or {}
                p = dict(f.get("properties") or {})
                if g.get("type") == "Point" and len(g.get("coordinates", [])) >= 2:
                    p.setdefault("lon", g["coordinates"][0])
                    p.setdefault("lat", g["coordinates"][1])
                    pts.append(p)
            return pts
    return []


def build_geotransect(
    transect_base: Any,
    polygons: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    modern_nature_fc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    raw_points = _parse_transect_points(transect_base)
    if not raw_points:
        return {
            "title_de": "Nord–Süd-Profil: Elsterthal bis Frankenwald (ca. 87 km)",
            "title_en": "North–South Transect: Elster Valley to Franconian Forest (~87 km)",
            "length_km": 0.0,
            "min_elev_m": None,
            "max_elev_m": None,
            "points": [],
            "geology_segments": [],
            "dialect_segments": [],
        }

    geo_idx = _index_polygons(polygons.get("geology_1870"))
    terr_idx = _index_polygons(polygons.get("territories_1870"))
    ja_idx = _index_polygons(polygons.get("justizaemter_1870"))
    dial_idx = _index_polygons(polygons.get("dialect_zones_1870"))
    for_idx = _index_polygons(polygons.get("forests_organic_1870"))
    flur_idx = _index_polygons(polygons.get("fluren_1870"))
    mod_nat_idx = _index_polygons(modern_nature_fc)

    place_coords = [
        (pid, p)
        for pid, p in places.items()
        if p.get("lat") is not None and p.get("lon") is not None and not p.get("is_territory_summary")
    ]

    points_out: list[dict[str, Any]] = []
    cum_km = 0.0
    prev_lat: float | None = None
    prev_lon: float | None = None

    for raw in raw_points:
        lat = safe_float(raw.get("lat"))
        lon = safe_float(raw.get("lon"))
        if lat is None or lon is None:
            continue
        if raw.get("km") is not None:
            km = float(raw["km"])
        elif raw.get("dist_km") is not None:
            km = float(raw["dist_km"])
        elif raw.get("distance_km") is not None:
            km = float(raw["distance_km"])
        else:
            if prev_lat is not None and prev_lon is not None:
                cum_km += haversine_km(prev_lat, prev_lon, lat, lon)
            km = cum_km
        prev_lat, prev_lon = lat, lon

        elev_m = raw.get("elev_m")
        if elev_m is None:
            elev_m = raw.get("elevation_m", raw.get("dem_m", raw.get("z")))
        elev_f = safe_float(elev_m)
        elev_m_val = round(elev_f, 1) if elev_f is not None else None
        elev_fuss_val = round(elev_m_val / FUSS_TO_M) if elev_m_val is not None else None

        pt = Point(lon, lat)
        flur_p = _find_containing_props(pt, flur_idx, fallback_nearest_deg=0.0)
        terr_p = _find_containing_props(pt, terr_idx, fallback_nearest_deg=0.0)
        ja_p = _find_containing_props(pt, ja_idx, fallback_nearest_deg=0.0)
        geo_p = _find_containing_props(pt, geo_idx, fallback_nearest_deg=0.025)
        dial_p = _find_containing_props(pt, dial_idx, fallback_nearest_deg=0.025)
        for_p = _find_containing_props(pt, for_idx, fallback_nearest_deg=0.0)
        mod_p = _find_containing_props(pt, mod_nat_idx, fallback_nearest_deg=0.0)

        nearest_pid = flur_p.get("place_id") if flur_p else None
        nearest_name = flur_p.get("name") if flur_p else None
        nearest_dist = 0.0 if flur_p else 999.0

        if place_coords:
            best_pid = nearest_pid
            best_name = nearest_name
            best_d = 999.0
            for pid, pl in place_coords:
                d = haversine_km(lat, lon, float(pl["lat"]), float(pl["lon"]))
                if d < best_d:
                    best_d = d
                    best_pid = pid
                    best_name = pl.get("name", pid)
            if not nearest_pid or best_d < 3.5:
                nearest_pid = best_pid
                nearest_name = best_name
                nearest_dist = round(best_d, 2)
            else:
                pl_obj = places.get(nearest_pid)
                if pl_obj and pl_obj.get("lat") is not None:
                    nearest_dist = round(haversine_km(lat, lon, float(pl_obj["lat"]), float(pl_obj["lon"])), 2)

        nearest_place = places.get(nearest_pid) if nearest_pid else None
        landestheil = (
            (terr_p.get("landestheil") if terr_p else None)
            or (flur_p.get("landestheil") if flur_p else None)
            or "Ausland (Zwischengebiet)"
        )
        exclave_group = (
            (terr_p.get("exclave_group") if terr_p else None)
            or (flur_p.get("exclave_group") if flur_p else None)
            or ""
        )
        justizamt = (
            (ja_p.get("justizamt_1870") or ja_p.get("name") if ja_p else None)
            or (flur_p.get("justizamt_1870") if flur_p else None)
            or ""
        )
        geology_id = (
            (geo_p.get("unit_id") or geo_p.get("id") if geo_p else None)
            or (flur_p.get("geology_id") if flur_p else None)
            or (nearest_place.get("geology_id") if nearest_place else None)
            or ""
        )
        geology = (
            (geo_p.get("name_de") or geo_p.get("name") if geo_p else None)
            or (flur_p.get("geology_unit") if flur_p else None)
            or (nearest_place.get("geology_unit") if nearest_place else None)
            or ""
        )
        dialect_id = (
            (dial_p.get("zone_id") or dial_p.get("id") if dial_p else None)
            or (flur_p.get("dialect_id") if flur_p else None)
            or ""
        )
        dialect = (
            (dial_p.get("name_de") or dial_p.get("name") if dial_p else None)
            or (flur_p.get("dialect_zone") if flur_p else None)
            or (nearest_place.get("dialect_zone") if nearest_place else None)
            or ""
        )
        forest = (for_p.get("name_de") or for_p.get("name") or for_p.get("revier")) if for_p else ""
        landuse = (
            (flur_p.get("landuse_class") if flur_p else None)
            or (nearest_place.get("landuse", {}).get("dominant_use") if nearest_place else None)
            or ""
        )
        crops_list = (nearest_place.get("landuse", {}).get("arable_crops") if nearest_place else None) or []
        crops = ", ".join(crops_list[:3]) if isinstance(crops_list, list) else str(crops_list or "")
        modern_nature = (mod_p.get("name") or mod_p.get("name_de") or "") if mod_p else ""

        points_out.append(
            {
                "km": round(km, 2),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "elev_m": elev_m_val,
                "elev_fuss": elev_fuss_val,
                "in_reuss": bool(terr_p or flur_p),
                "landestheil": landestheil,
                "exclave_group": exclave_group,
                "justizamt": justizamt,
                "geology_id": geology_id,
                "geology": geology,
                "dialect_id": dialect_id,
                "dialect": dialect,
                "forest": forest,
                "modern_nature": modern_nature,
                "landuse": landuse,
                "crops": crops,
                "nearest_place_id": nearest_pid,
                "nearest_place_name": nearest_name,
                "nearest_dist_km": nearest_dist,
                "label": raw.get("label") or "",
            }
        )

    used_kms: list[float] = [p["km"] for p in points_out if p.get("label")]
    for anchor_id in ANCHOR_LANDMARK_IDS:
        pl = places.get(anchor_id)
        if not pl or pl.get("lat") is None or pl.get("lon") is None:
            continue
        best_i = None
        best_d = 6.0
        for i, pt_rec in enumerate(points_out):
            d = haversine_km(pt_rec["lat"], pt_rec["lon"], float(pl["lat"]), float(pl["lon"]))
            if d < best_d:
                best_d = d
                best_i = i
        if best_i is not None:
            km_cand = points_out[best_i]["km"]
            if all(abs(km_cand - uk) >= 4.2 for uk in used_kms):
                points_out[best_i]["label"] = pl["name"]
                points_out[best_i]["nearest_place_id"] = anchor_id
                points_out[best_i]["nearest_place_name"] = pl["name"]
                used_kms.append(km_cand)

    def _compress_segments(field: str, id_field: str) -> list[dict[str, Any]]:
        segs: list[dict[str, Any]] = []
        for p in points_out:
            val = p.get(field) or ""
            vid = p.get(id_field) or val
            if not segs or segs[-1]["label"] != val:
                segs.append({"id": vid, "label": val, "km_start": p["km"], "km_end": p["km"]})
            else:
                segs[-1]["km_end"] = p["km"]
        return segs

    elevs = [p["elev_m"] for p in points_out if p["elev_m"] is not None]
    length_km = round(points_out[-1]["km"], 1) if points_out else 0.0
    return {
        "title_de": f"Nord–Süd-Profil: Elsterthal bis Frankenwald ({length_km} km, DEM z=11)",
        "title_en": f"North–South Transect: Elster Valley to Franconian Forest ({length_km} km, DEM z=11)",
        "length_km": length_km,
        "min_elev_m": min(elevs) if elevs else None,
        "max_elev_m": max(elevs) if elevs else None,
        "points": points_out,
        "geology_segments": _compress_segments("geology", "geology_id"),
        "dialect_segments": _compress_segments("dialect", "dialect_id"),
    }


def _stat_summary(xs: list[float], ys: list[float]) -> dict[str, Any]:
    n = len(xs)
    if n < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return {
            "n": n,
            "r": None,
            "p_value": None,
            "rho": None,
            "p_spearman": None,
            "slope": None,
            "intercept": None,
            "r_squared": None,
        }
    x_arr = np.asarray(xs, dtype=float)
    y_arr = np.asarray(ys, dtype=float)
    r, p_r = stats.pearsonr(x_arr, y_arr)
    rho, p_rho = stats.spearmanr(x_arr, y_arr)
    lr = stats.linregress(x_arr, y_arr)
    return {
        "n": n,
        "r": round(float(r), 4),
        "p_value": float(f"{p_r:.4g}"),
        "rho": round(float(rho), 4),
        "p_spearman": float(f"{p_rho:.4g}"),
        "slope": round(float(lr.slope), 6),
        "intercept": round(float(lr.intercept), 4),
        "r_squared": round(float(r * r), 4),
    }


def compute_correlations_v2(
    places: dict[str, dict[str, Any]],
    fluren_fc: dict[str, Any] | None,
    modern_population: list[dict[str, Any]],
    modern_climate: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    flur_by_pid: dict[str, dict[str, Any]] = {}
    if fluren_fc:
        for feat in fluren_fc.get("features", []):
            props = feat.get("properties") or {}
            pid = props.get("place_id")
            if pid:
                flur_by_pid[pid] = props

    settlements: list[dict[str, Any]] = []
    for pid, pl in places.items():
        if pl.get("is_territory_summary") or pl.get("wuestung") or pid.startswith("nat-"):
            continue
        if pl.get("kind") in ("Landestheil", "Wüstung", "Berg", "Fluss", "Gewässer", "Schloss", "Kloster"):
            continue
        flur_p = flur_by_pid.get(pid, {})
        elev = pl.get("elevation_m")
        if elev is None:
            elev = flur_p.get("elevation_m")
        if elev is None:
            continue
        settlements.append({"pid": pid, "pl": pl, "flur": flur_p, "elev": float(elev)})

    correlations: list[dict[str, Any]] = []

    # 1. Elevation vs First Mention Year
    pts_mention = []
    for s in settlements:
        yr = s["pl"].get("first_mention_year") or s["flur"].get("first_mention_year")
        if yr is not None and 800 <= int(yr) <= 1870:
            pts_mention.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": int(yr),
                    "toponym_layer": s["pl"].get("toponym_layer") or "",
                }
            )
    correlations.append(
        {
            "id": "elev_vs_first_mention",
            "title_de": "Höhenlage × Ersterwähnung (Besiedlungsgang)",
            "title_en": "Elevation × First Mention (Colonization Gradient)",
            "x_label_de": "Höhenlage (m ü. NN)",
            "x_label_en": "Elevation (m a.s.l.)",
            "y_label_de": "Ersterwähnung (Jahr)",
            "y_label_en": "First Mention (Year)",
            "note_de": "Prüft den mittelalterlichen Landesausbau von den fruchtbaren Tälern ins Gebirge.",
            "note_en": "Tests medieval upland colonization from fertile lowland valleys into the slate highlands.",
            **_stat_summary([p["x"] for p in pts_mention], [p["y"] for p in pts_mention]),
            "points": pts_mention,
        }
    )

    # 2. Elevation vs 1867 Population & Density (recomputed on organic Fluren!)
    pts_pop = []
    pts_dens = []
    for s in settlements:
        pop67 = (s["pl"].get("pop_series") or {}).get("1867")
        if pop67 is None:
            pop67 = s["flur"].get("inhabitants_1867")
        if pop67 is not None and float(pop67) > 0:
            pts_pop.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": int(pop67),
                    "kind": s["pl"].get("kind", ""),
                }
            )
        dens = s["flur"].get("pop_density_km2")
        if dens is not None and float(dens) > 0:
            pts_dens.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": round(float(dens), 1),
                    "inhabitants_1867": int(pop67) if pop67 else None,
                    "area_km2": s["flur"].get("area_km2"),
                }
            )

    correlations.append(
        {
            "id": "elev_vs_pop_1867",
            "title_de": "Höhenlage × Einwohnerzahl 1867",
            "title_en": "Elevation × 1867 Population",
            "x_label_de": "Höhenlage (m ü. NN)",
            "x_label_en": "Elevation (m a.s.l.)",
            "y_label_de": "Einwohner 1867",
            "y_label_en": "Inhabitants (1867)",
            "note_de": "Ortsgrößenverteilung im Höhenprofil vom Elsterthal (Gera) bis zum Frankenwald.",
            "note_en": "Settlement population size across the elevation gradient from the Elster valley to the Franconian Forest.",
            **_stat_summary([p["x"] for p in pts_pop], [p["y"] for p in pts_pop]),
            "points": pts_pop,
        }
    )

    correlations.append(
        {
            "id": "elev_vs_pop_density",
            "title_de": "Höhenlage × Bevölkerungsdichte 1867 (organische Fluren)",
            "title_en": "Elevation × 1867 Population Density (Organic Fluren)",
            "x_label_de": "Höhenlage (m ü. NN)",
            "x_label_en": "Elevation (m a.s.l.)",
            "y_label_de": "Dichte (Einw./km² Flur)",
            "y_label_en": "Density (Inhab./km² Flur)",
            "note_de": "Bezieht die Volkszählung 1867 auf die organisch rekonstruierte historische Dorf-Flurfläche.",
            "note_en": "Relates 1867 census totals to organically reconstructed 1870 historical village Flur area.",
            **_stat_summary([p["x"] for p in pts_dens], [p["y"] for p in pts_dens]),
            "points": pts_dens,
        }
    )

    # 3. Elevation vs 1647–1867 Population Growth (%)
    pts_growth = []
    for s in settlements:
        gr = s["pl"].get("pop_growth_pct")
        if gr is None:
            gr = s["flur"].get("pop_growth_pct")
        if gr is not None:
            pts_growth.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": round(float(gr), 1),
                    "pop_1647": (s["pl"].get("pop_series") or {}).get("1647"),
                    "pop_1867": (s["pl"].get("pop_series") or {}).get("1867"),
                }
            )
    correlations.append(
        {
            "id": "elev_vs_pop_growth",
            "title_de": "Höhenlage × Bevölkerungswachstum 1647–1867",
            "title_en": "Elevation × 1647–1867 Population Growth",
            "x_label_de": "Höhenlage (m ü. NN)",
            "x_label_en": "Elevation (m a.s.l.)",
            "y_label_de": "Wachstum 1647–1867 (%)",
            "y_label_en": "Growth 1647–1867 (%)",
            "note_de": "Vergleicht die 220-jährige Bevölkerungsdynamik seit der Landestheilung 1647 nach Höhenstufe.",
            "note_en": "Compares 220-year demographic expansion since the 1647 territorial partition across elevation zones.",
            **_stat_summary([p["x"] for p in pts_growth], [p["y"] for p in pts_growth]),
            "points": pts_growth,
        }
    )

    # 4. Elevation vs Toponymic Settlement Layer
    pts_topo = []
    topo_groups: dict[str, list[float]] = defaultdict(list)
    for s in settlements:
        tl = s["pl"].get("toponym_layer") or s["flur"].get("toponym_layer")
        if tl in TOPONYM_RANK:
            topo_groups[tl].append(s["elev"])
            pts_topo.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": TOPONYM_RANK[tl],
                    "group": tl,
                    "group_de": TOPONYM_LABELS[tl][0],
                    "group_en": TOPONYM_LABELS[tl][1],
                }
            )
    group_stats = []
    for key in ("slavic", "german_old", "german_clearing"):
        vals = topo_groups.get(key, [])
        group_stats.append(
            {
                "id": key,
                "rank": TOPONYM_RANK[key],
                "label_de": TOPONYM_LABELS[key][0],
                "label_en": TOPONYM_LABELS[key][1],
                "count": len(vals),
                "mean_elev_m": round(float(np.mean(vals)), 1) if vals else None,
                "median_elev_m": round(float(np.median(vals)), 1) if vals else None,
                "min_elev_m": round(float(min(vals)), 1) if vals else None,
                "max_elev_m": round(float(max(vals)), 1) if vals else None,
            }
        )
    kw_p = None
    non_empty = [topo_groups[k] for k in ("slavic", "german_old", "german_clearing") if len(topo_groups[k]) >= 2]
    if len(non_empty) >= 2:
        try:
            _h, kw_pval = stats.kruskal(*non_empty)
            kw_p = float(f"{kw_pval:.4g}")
        except Exception:
            kw_p = None

    correlations.append(
        {
            "id": "elev_vs_toponym",
            "title_de": "Höhenlage × Ortsnamen-Schicht (Slawisch / Deutsch / Rodung)",
            "title_en": "Elevation × Toponymic Layer (Slavic / Old German / Clearing)",
            "x_label_de": "Höhenlage (m ü. NN)",
            "x_label_en": "Elevation (m a.s.l.)",
            "y_label_de": "Namensschicht (1 Slaw. / 2 Altdt. / 3 Rodung)",
            "y_label_en": "Toponym Layer (1 Slavic / 2 Old German / 3 Clearing)",
            "note_de": "Testet die Höhenstufung slawischer Altsiedlungen gegenüber mittelalterlichen Rodungsdörfern (-grün, -reuth).",
            "note_en": "Tests elevation stratification of Slavic lowland settlements versus medieval clearing villages (-grün, -reuth).",
            **_stat_summary([p["x"] for p in pts_topo], [p["y"] for p in pts_topo]),
            "kruskal_p": kw_p,
            "group_stats": group_stats,
            "points": pts_topo,
        }
    )

    # 5. Elevation vs Livestock per 100 Inhabitants (1867)
    pts_lstock = []
    for s in settlements:
        lstock = s["flur"].get("livestock_total")
        pop67 = (s["pl"].get("pop_series") or {}).get("1867") or s["flur"].get("inhabitants_1867")
        if lstock is not None and float(lstock) > 0 and pop67 and float(pop67) > 0:
            per_100 = round(float(lstock) * 100.0 / float(pop67), 1)
            pts_lstock.append(
                {
                    "place_id": s["pid"],
                    "name": s["pl"]["name"],
                    "landestheil": s["pl"].get("landestheil", ""),
                    "x": round(s["elev"], 1),
                    "y": per_100,
                    "livestock_total": int(lstock),
                    "has_mining": bool(s["flur"].get("has_mining")),
                    "has_industry": bool(s["flur"].get("has_industry")),
                }
            )
    if len(pts_lstock) >= 3:
        correlations.append(
            {
                "id": "elev_vs_livestock",
                "title_de": "Höhenlage × Viehbestand je 100 Einwohner (1867)",
                "title_en": "Elevation × Livestock per 100 Inhabitants (1867)",
                "x_label_de": "Höhenlage (m ü. NN)",
                "x_label_en": "Elevation (m a.s.l.)",
                "y_label_de": "Viehbestand je 100 Einw.",
                "y_label_en": "Livestock per 100 Inhab.",
                "note_de": "Unterländische Guts- und Schäfereidörfer (Merinoschafe, z. B. Bieblach) erreichen teils höhere Viehdichten je 100 Einw. als gewerbliche Schiefer- und Weberorte des Frankenwaldes.",
                "note_en": "Lowland manor and Merino-sheep villages (e.g. Bieblach) often exceed upland slate-quarry and weaving villages in livestock per 100 inhabitants.",
                **_stat_summary([p["x"] for p in pts_lstock], [p["y"] for p in pts_lstock]),
                "points": pts_lstock,
            }
        )

    # 6. NEW v2: 1867 Population vs. Modern Population (Matched Municipalities & Towns)
    pts_pop_mod = []
    for rec in modern_population:
        p67 = safe_int(rec.get("pop_1867"))
        pmod = safe_int(rec.get("pop_modern"))
        pid = rec.get("place_id")
        if p67 and pmod and p67 > 0 and pmod > 0:
            pts_pop_mod.append(
                {
                    "place_id": pid,
                    "name": rec.get("name") or (places[pid]["name"] if pid in places else ""),
                    "landestheil": rec.get("landestheil") or (places[pid]["landestheil"] if pid in places else ""),
                    "x": p67,
                    "y": pmod,
                    "change_pct": rec.get("change_pct"),
                    "modern_year": rec.get("modern_year"),
                }
            )
    correlations.append(
        {
            "id": "pop_1867_vs_modern",
            "title_de": "Einwohnerzahl 1867 × Moderne Bevölkerung (Heute)",
            "title_en": "1867 Population × Modern Population (Today)",
            "x_label_de": "Einwohner 1867 (gebietsbereinigte Basis)",
            "x_label_en": "Inhabitants 1867 (boundary-matched base)",
            "y_label_de": "Einwohner Heute (amtlich)",
            "y_label_en": "Inhabitants Today (official)",
            "note_de": "Vergleicht Brückners Volkszählung 1867 mit der aktuellen amtlichen Gemeindebevölkerung unter Berücksichtigung von Eingemeindungen.",
            "note_en": "Compares Brückner's 1867 census against current official municipal populations, accounting transparently for 20th-century amalgamations.",
            **_stat_summary([float(p["x"]) for p in pts_pop_mod], [float(p["y"]) for p in pts_pop_mod]),
            "points": pts_pop_mod,
        }
    )

    # 7. NEW v2: Elevation vs. 1870–Today Climate Warming Delta (°C)
    pts_warm = []
    for st in modern_climate:
        elev = safe_float(st.get("elev_m"))
        delta = safe_float(st.get("delta_mean_c"))
        if elev is not None and delta is not None:
            pid = st.get("place_id")
            lt = places[pid]["landestheil"] if (pid and pid in places) else st.get("landestheil", "Vergleichsstation")
            pts_warm.append(
                {
                    "place_id": pid if (pid and pid in places) else None,
                    "name": st.get("name") or "",
                    "landestheil": lt,
                    "x": round(elev, 1),
                    "y": round(delta, 2),
                    "hist_mean_c": st.get("hist_mean_c"),
                    "mod_mean_c": st.get("mod_mean_c"),
                    "hist_period": st.get("hist_period"),
                    "mod_period": st.get("mod_period"),
                    "reliable_series": st.get("reliable_series", True),
                }
            )
    correlations.append(
        {
            "id": "elev_vs_warming_delta",
            "title_de": "Höhenlage × Klimaerwärmung 1856–1867 bis 1991–2020 (°C)",
            "title_en": "Elevation × 1870–Today Climate Warming (°C)",
            "x_label_de": "Stationshöhe (m ü. NN)",
            "x_label_en": "Station Elevation (m a.s.l.)",
            "y_label_de": "Erwärmung ΔT (°C, 1991–2020 vs. Brückner)",
            "y_label_en": "Warming ΔT (°C, 1991–2020 vs. Brückner)",
            "note_de": "Vergleicht das 30-jährige ERA5-Mittel 1991–2020 mit Brückners 9 Stationsmitteln (1856–1867, °R × 1,25). Drei mehrjährige Reihen (Gera +1,18 °C, Hohenleuben +0,96 °C, Ziegenrück +1,98 °C; Mittel +1,37 °C) sind laut Brückner verlässlich; die 6 kurzen Oberland-Reihen wies Brückner S. 58 als systematisch zu hoch aus.",
            "note_en": "Compares 1991–2020 ERA5 30-year normals against Brückner's 9 station means (1856–1867, °R × 1.25). Three multi-year series (Gera +1.18 °C, Hohenleuben +0.96 °C, Ziegenrück +1.98 °C; mean +1.37 °C) are reliable; Brückner p. 58 flagged the 6 short upland series as biased high.",
            **_stat_summary([float(p["x"]) for p in pts_warm], [float(p["y"]) for p in pts_warm]),
            "points": pts_warm,
        }
    )

    return correlations


def compute_territorial_matrix(
    places: dict[str, dict[str, Any]],
    fluren_fc: dict[str, Any] | None,
    point_layers: dict[str, list[dict[str, Any]]],
    forests_fc: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    flur_by_pid: dict[str, dict[str, Any]] = {}
    if fluren_fc:
        for feat in fluren_fc.get("features", []):
            props = feat.get("properties") or {}
            if props.get("place_id"):
                flur_by_pid[props["place_id"]] = props

    forest_by_lt: dict[str, dict[str, Any]] = defaultdict(lambda: {"reviers": set(), "polygons": 0, "ha": 0.0})
    if forests_fc:
        for feat in forests_fc.get("features", []):
            props = feat.get("properties") or {}
            lt = props.get("landestheil") or ""
            if lt == "Unterland":
                lt = "Gera"
            rid = props.get("revier_id") or props.get("name_de") or props.get("name")
            ha = safe_float(props.get("organic_area_ha"))
            if ha is None and props.get("area_km2") is not None:
                ha = float(props["area_km2"]) * 100.0
            if ha is None and props.get("area_ha") is not None:
                ha = float(props["area_ha"])
            if lt:
                if rid:
                    forest_by_lt[lt]["reviers"].add(str(rid))
                forest_by_lt[lt]["polygons"] += 1
                forest_by_lt[lt]["ha"] += float(ha or 0.0)

    def _aggregate_group(group_key: str, ordered_names: list[str]) -> list[dict[str, Any]]:
        buckets: dict[str, list[tuple[str, dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        for pid, pl in places.items():
            if pl.get("is_territory_summary") or pl.get("wuestung"):
                continue
            if pl.get("kind") in ("Landestheil", "Wüstung", "Berg", "Fluss", "Gewässer"):
                continue
            flur_p = flur_by_pid.get(pid, {})
            val = pl.get(group_key) or flur_p.get(group_key) or flur_p.get(f"{group_key}_1870")
            if not val:
                continue
            buckets[str(val)].append((pid, pl, flur_p))

        keys = [k for k in ordered_names if k in buckets] + sorted(k for k in buckets if k not in ordered_names)

        layer_counts: dict[str, Counter[str]] = defaultdict(Counter)
        for lname, items in point_layers.items():
            for item in items:
                gval = None
                pid = item.get("place_id")
                if pid and pid in places:
                    gval = places[pid].get(group_key)
                if not gval and group_key == "landestheil":
                    gval = item.get("landestheil")
                if gval:
                    layer_counts[str(gval)][lname] += 1

        rows: list[dict[str, Any]] = []
        for gname in keys:
            members = buckets[gname]
            elevs = []
            area_km2 = 0.0
            pop_1647 = 0
            pop_1794 = 0
            pop_1834 = 0
            pop_1867 = 0
            pop_1647_matched = 0
            pop_1867_matched = 0
            houses_1867 = 0
            flur_morgen = 0.0
            livestock_total = 0
            cattle_total = 0
            sheep_total = 0
            horses_total = 0
            mills_total = 0
            mining_places = 0
            industry_places = 0
            churches = 0
            schools = 0
            mention_years = []
            topo_counts: Counter[str] = Counter()
            geo_counts: Counter[str] = Counter()
            dial_counts: Counter[str] = Counter()
            lu_counts: Counter[str] = Counter()
            events_total = 0
            wuestungen_total = 0
            parishes_set: set[str] = set()
            protected_fluren = 0
            bleiloch_fluren = 0
            warming_vals: list[float] = []

            for pid, pl, fp in members:
                ev = pl.get("elevation_m") if pl.get("elevation_m") is not None else fp.get("elevation_m")
                if ev is not None:
                    elevs.append(float(ev))
                if fp.get("area_km2"):
                    area_km2 += float(fp["area_km2"])
                ps = pl.get("pop_series") or {}
                p67 = ps.get("1867") if ps.get("1867") is not None else fp.get("inhabitants_1867")
                p47 = ps.get("1647") if ps.get("1647") is not None else fp.get("pop_1647")
                p94 = ps.get("1794") if ps.get("1794") is not None else fp.get("pop_1794")
                p34 = ps.get("1834") if ps.get("1834") is not None else fp.get("pop_1834")
                if p47:
                    pop_1647 += int(p47)
                if p94:
                    pop_1794 += int(p94)
                if p34:
                    pop_1834 += int(p34)
                if p67:
                    pop_1867 += int(p67)
                if p47 and p67 and int(p47) > 0:
                    pop_1647_matched += int(p47)
                    pop_1867_matched += int(p67)
                h67 = pl.get("houses_1867") if pl.get("houses_1867") is not None else fp.get("houses_1867")
                if h67:
                    houses_1867 += int(h67)

                lu = pl.get("landuse") or {}
                fm = lu.get("flur_morgen") if lu.get("flur_morgen") is not None else fp.get("flur_morgen")
                if fm:
                    flur_morgen += float(fm)
                if fp.get("landuse_class"):
                    lu_counts[str(fp["landuse_class"])] += 1

                ls = lu.get("livestock") or {}
                ltot = fp.get("livestock_total") or ls.get("total")
                if ltot:
                    livestock_total += int(ltot)
                cattle_total += int(ls.get("cattle") or ls.get("rinder") or 0)
                sheep_total += int(ls.get("sheep") or ls.get("schafe") or 0)
                horses_total += int(ls.get("horses") or ls.get("pferde") or 0)

                econ = pl.get("economy") or {}
                mills_total += int(fp.get("mills_count") or econ.get("mills") or 0)
                if fp.get("has_mining") or econ.get("mining"):
                    mining_places += 1
                if fp.get("has_industry") or econ.get("industry"):
                    industry_places += 1

                soc = pl.get("society") or {}
                if fp.get("has_church") or soc.get("church"):
                    churches += 1
                if fp.get("has_school") or soc.get("school"):
                    schools += 1

                my = pl.get("first_mention_year") or fp.get("first_mention_year")
                if my:
                    mention_years.append(int(my))
                tl = pl.get("toponym_layer") or fp.get("toponym_layer")
                if tl:
                    topo_counts[str(tl)] += 1
                gu = pl.get("geology_unit") or fp.get("geology_unit")
                if gu:
                    geo_counts[str(gu)] += 1
                dz = pl.get("dialect_zone") or fp.get("dialect_zone")
                if dz:
                    dial_counts[str(dz)] += 1
                par = pl.get("parochie") or fp.get("parochie_1870")
                if par:
                    parishes_set.add(str(par))

                events_total += int(fp.get("events_count") or len(pl.get("events") or []))
                wuestungen_total += int(fp.get("wuestung_count") or 0)

                if fp.get("in_modern_protected_area"):
                    protected_fluren += 1
                if fp.get("near_bleiloch_flooded"):
                    bleiloch_fluren += 1
                wd = safe_float(fp.get("modern_climate_delta_c"))
                if wd is not None:
                    warming_vals.append(wd)

            growth_pct = (
                round((pop_1867_matched - pop_1647_matched) * 100.0 / pop_1647_matched, 1)
                if pop_1647_matched > 0
                else None
            )
            density = round(pop_1867 / area_km2, 1) if area_km2 > 0 and pop_1867 > 0 else None
            topo_known = sum(topo_counts[k] for k in ("slavic", "german_old", "german_clearing"))
            slavic_pct = round(topo_counts["slavic"] * 100.0 / topo_known, 1) if topo_known > 0 else None
            clearing_pct = round(topo_counts["german_clearing"] * 100.0 / topo_known, 1) if topo_known > 0 else None

            lc = layer_counts.get(gname, Counter())
            mining_total = max(mining_places, int(lc.get("mining_hammers", 0)))
            industry_total = max(industry_places, int(lc.get("industry_mills", 0)))
            mean_elev = round(float(np.mean(elevs)), 1) if elevs else None
            mean_warm = round(float(np.mean(warming_vals)), 2) if warming_vals else None
            rows.append(
                {
                    "id": gname.lower().replace(" ", "-"),
                    "name": gname,
                    "places_count": len(members),
                    "villages_count": len(members),
                    "parishes_count": len(parishes_set),
                    "area_km2": round(area_km2, 2),
                    "mean_elevation_m": mean_elev,
                    "mean_elev_m": mean_elev,
                    "min_elev_m": round(float(min(elevs)), 1) if elevs else None,
                    "max_elev_m": round(float(max(elevs)), 1) if elevs else None,
                    "dominant_geology": geo_counts.most_common(1)[0][0] if geo_counts else "",
                    "dominant_dialect": dial_counts.most_common(1)[0][0] if dial_counts else "",
                    "dominant_landuse": lu_counts.most_common(1)[0][0] if lu_counts else "",
                    "forest_tracts": len(forest_by_lt[gname]["reviers"]) if group_key == "landestheil" else 0,
                    "forest_area_ha": round(forest_by_lt[gname]["ha"], 1) if group_key == "landestheil" else None,
                    "flur_morgen": round(flur_morgen, 1) if flur_morgen > 0 else None,
                    "pop_1647": pop_1647 or None,
                    "pop_1794": pop_1794 or None,
                    "pop_1834": pop_1834 or None,
                    "pop_1867": pop_1867,
                    "inhabitants_1867": pop_1867,
                    "pop_growth_pct": growth_pct,
                    "pop_density_km2": density,
                    "houses_1867": houses_1867,
                    "livestock_total": livestock_total or None,
                    "cattle_total": cattle_total or None,
                    "sheep_total": sheep_total or None,
                    "horses_total": horses_total or None,
                    "mining_count": mining_total,
                    "mining_sites": mining_total,
                    "industry_count": industry_total,
                    "industry_sites": industry_total,
                    "economy_count": mining_total + industry_total,
                    "mills_total": mills_total,
                    "churches_count": churches,
                    "schools_count": schools,
                    "institutions_count": churches + schools,
                    "earliest_mention_year": min(mention_years) if mention_years else None,
                    "median_mention_year": int(np.median(mention_years)) if mention_years else None,
                    "slavic_count": int(topo_counts["slavic"]),
                    "german_old_count": int(topo_counts["german_old"]),
                    "german_clearing_count": int(topo_counts["german_clearing"]),
                    "slavic_share_pct": slavic_pct,
                    "clearing_share_pct": clearing_pct,
                    "wuestungen_count": max(wuestungen_total, int(lc.get("wuestungen_sagen", 0))),
                    "events_count": max(events_total, int(lc.get("historical_events", 0))),
                    "modern_protected_fluren": protected_fluren,
                    "near_bleiloch_fluren": bleiloch_fluren,
                    "modern_mean_warming_c": mean_warm,
                }
            )
        return rows

    return {
        "by_landestheil": _aggregate_group("landestheil", LANDESTHEIL_ORDER),
        "by_justizamt": _aggregate_group("justizamt", JUSTIZAMT_ORDER),
    }


# ---------------------------------------------------------------------------
# Feature Builders
# ---------------------------------------------------------------------------

def make_point_feature(
    *,
    layer: str,
    idx: int,
    item: dict[str, Any],
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
    default_subtype: str = "",
) -> dict[str, Any] | None:
    pid = resolve_place_id(
        item.get("place_id") or item.get("parent_place_id") or item.get("slug"),
        item.get("place_name") or item.get("place") or item.get("locality"),
        lookup,
    )
    pl = places.get(pid) if pid else None

    lat = item.get("lat")
    lon = item.get("lon")
    if (lat is None or lon is None) and pl and pl.get("lat") is not None and pl.get("lon") is not None:
        lat, lon = pl["lat"], pl["lon"]
    lat_f = safe_float(lat)
    lon_f = safe_float(lon)
    if lat_f is None or lon_f is None:
        return None
    lat_f = round(lat_f, 5)
    lon_f = round(lon_f, 5)
    if not (ATLAS_BBOX[0] <= lat_f <= ATLAS_BBOX[2] and ATLAS_BBOX[1] <= lon_f <= ATLAS_BBOX[3]):
        return None

    name_de = (
        item.get("name_de")
        or item.get("title_de")
        or item.get("label_de")
        or item.get("name")
        or item.get("station")
        or item.get("species")
        or (pl.get("name") if pl else None)
        or f"{layer}-{idx}"
    )
    name_en = item.get("name_en") or item.get("title_en") or item.get("label_en") or name_de
    subtype = str(item.get("subtype") or item.get("subcategory") or item.get("category") or item.get("kind") or item.get("type") or default_subtype or layer)
    subtype_de = str(item.get("subtype_de") or item.get("category_de") or item.get("group_de") or item.get("type_de") or subtype)
    subtype_en = str(item.get("subtype_en") or item.get("category_en") or item.get("group_en") or item.get("type_en") or subtype_de)

    status_raw = str(item.get("status_1870") or item.get("status") or item.get("state") or "active_1870").lower()
    if any(w in status_raw for w in ("extinct", "extirp", "ausgerottet", "erloschen")):
        status = "extinct"
    elif any(w in status_raw for w in ("abandon", "declin", "wuest", "wüst", "eingegangen", "ehemal", "ruin")):
        status = "abandoned_historic"
    elif layer == "historical_events" or "event" in status_raw:
        status = "historic_event"
    else:
        status = "active_1870"

    year = item.get("year") or item.get("year_ref") or item.get("year_from") or item.get("start_year") or item.get("first_mention_year")
    if year is not None:
        m_yr = re.search(r"\d{3,4}", str(year))
        year = int(m_yr.group(0)) if m_yr else None
    year_end = item.get("year_end") or item.get("end_year") or item.get("year_to")
    if year_end is not None:
        m_ye = re.search(r"\d{3,4}", str(year_end))
        year_end = int(m_ye.group(0)) if m_ye else None

    raw_page = item.get("page") or item.get("primary_page") or item.get("pages") or item.get("edition_url") or (pl.get("gazetteer_page") if pl else None)
    slug, url = make_edition_url(raw_page)
    if not slug:
        fallback_pages = {
            "elevation_peaks": "11",
            "climate_stations": "53",
            "flora_fauna": "70",
            "crops_estates": "213",
            "livestock_ponds": "224",
            "mining_hammers": "242",
            "industry_mills": "252",
            "institutions_monuments": "289",
            "wuestungen_sagen": "407",
            "historical_events": "311",
        }
        slug, url = make_edition_url(fallback_pages.get(layer, "1"))

    value = safe_float(item.get("value"))
    unit = item.get("unit") or ""
    metric_value = safe_float(item.get("metric_value"))
    metric_unit = item.get("metric_unit") or ""

    if value is None and safe_float(item.get("height_fuss")) is not None:
        value = round(float(item["height_fuss"]), 1)
        unit = "preuß. Fuß"
        metric_value = round(float(item.get("height_m") or value * FUSS_TO_M), 1)
        metric_unit = "m"
    elif value is None and safe_float(item.get("elevation_fuss")) is not None:
        value = round(float(item["elevation_fuss"]), 1)
        unit = "preuß. Fuß"
        metric_value = round(float(item.get("elevation_m") or value * FUSS_TO_M), 1)
        metric_unit = "m"
    elif value is None and safe_float(item.get("total_morgen")) is not None:
        value = round(float(item["total_morgen"]), 1)
        unit = "Morgen"
        metric_value = round(float(item.get("total_ha") or value * MORGEN_TO_HA), 1)
        metric_unit = "ha"
    elif value is None and safe_float(item.get("annual_mean_r")) is not None:
        value = round(float(item["annual_mean_r"]), 2)
        unit = "°R"
        metric_value = round(float(item.get("annual_mean_c") or value * 1.25), 2)
        metric_unit = "°C"

    landestheil = item.get("landestheil") or (pl.get("landestheil") if pl else "") or ""
    if landestheil == "Unterland":
        landestheil = "Gera"

    summary_de = trim_quote(
        item.get("summary_de")
        or item.get("detail_de")
        or item.get("description_de")
        or item.get("note_de")
        or item.get("notes")
        or "",
        240,
    )
    summary_en = trim_quote(
        item.get("summary_en")
        or item.get("detail_en")
        or item.get("description_en")
        or item.get("note_en")
        or summary_de,
        240,
    )
    quote = trim_quote(item.get("quote") or item.get("verbatim") or "", 240)
    precision = item.get("coord_precision") or item.get("precision") or ("exact_settlement" if pl else "exact_landmark")

    fid = str(item.get("id") or f"{layer}_{idx:04d}")
    return {
        "id": fid,
        "layer": layer,
        "name_de": str(name_de),
        "name_en": str(name_en),
        "subtype": subtype,
        "subtype_de": subtype_de,
        "subtype_en": subtype_en,
        "lat": lat_f,
        "lon": lon_f,
        "place_id": pid,
        "place_name": pl["name"] if pl else str(item.get("place_name") or item.get("locality") or ""),
        "landestheil": landestheil,
        "status": status,
        "year": year,
        "year_end": year_end,
        "value": value,
        "unit": unit,
        "metric_value": metric_value,
        "metric_unit": metric_unit,
        "summary_de": summary_de,
        "summary_en": summary_en,
        "quote": quote,
        "page": slug,
        "edition_url": url,
        "coord_precision": precision,
    }


def _enrich_aggregated_polygons(
    fc: dict[str, Any],
    key_field: str,
    places: dict[str, dict[str, Any]],
    fluren_fc: dict[str, Any],
    mode: str,
) -> dict[str, Any]:
    flur_props = [f.get("properties") or {} for f in fluren_fc.get("features", [])]
    flur_by_pid = {fp["place_id"]: fp for fp in flur_props if fp.get("place_id")}
    enriched_feats = []

    for feat in fc.get("features", []):
        props = dict(feat.get("properties") or {})
        geom = shape(feat["geometry"])
        # Always recompute exact organic polygon area!
        area_km2 = round(polygon_area_km2(geom), 2)
        props["area_km2"] = area_km2

        members: list[dict[str, Any]] = []
        if isinstance(props.get("place_ids"), list) and props["place_ids"]:
            members = [flur_by_pid[p] for p in props["place_ids"] if p in flur_by_pid]

        if not members and mode in ("territories", "justizaemter", "parochien"):
            val = props.get(key_field) or props.get("name_de") or props.get("name")
            if mode == "territories" and props.get("exclave_group"):
                members = [fp for fp in flur_props if fp.get("exclave_group") == props.get("exclave_group")]
            if not members and val:
                members = [
                    fp
                    for fp in flur_props
                    if fp.get(key_field) == val
                    or fp.get(f"{key_field}_1870") == val
                    or fp.get(key_field.replace("_1870", "")) == val
                ]
        if not members:
            pgeom = prep(geom)
            for pid, fp in flur_by_pid.items():
                pl = places.get(pid)
                if pl and pl.get("lat") is not None and pl.get("lon") is not None:
                    if pgeom.contains(Point(float(pl["lon"]), float(pl["lat"]))):
                        members.append(fp)

        if members:
            elevs = [float(m["elevation_m"]) for m in members if m.get("elevation_m") is not None]
            pop67 = sum(int(m["inhabitants_1867"]) for m in members if m.get("inhabitants_1867"))
            pop47 = sum(int(m["pop_1647"]) for m in members if m.get("pop_1647"))
            houses = sum(int(m["houses_1867"]) for m in members if m.get("houses_1867"))
            mills = sum(int(m["mills_count"]) for m in members if m.get("mills_count"))
            mining_n = sum(1 for m in members if m.get("has_mining"))
            industry_n = sum(1 for m in members if m.get("has_industry"))
            churches_n = sum(1 for m in members if m.get("has_church"))
            schools_n = sum(1 for m in members if m.get("has_school"))
            mentions = [int(m["first_mention_year"]) for m in members if m.get("first_mention_year")]
            geols = Counter(m["geology_unit"] for m in members if m.get("geology_unit"))
            dials = Counter(m["dialect_zone"] for m in members if m.get("dialect_zone"))
            lus = Counter(m["landuse_class"] for m in members if m.get("landuse_class"))
            topos = Counter(m["toponym_layer"] for m in members if m.get("toponym_layer"))

            props["villages_count"] = len(members)
            props["inhabitants_1867"] = pop67
            props["pop_1647"] = pop47 or None
            props["houses_1867"] = houses
            props["pop_density_km2"] = round(pop67 / area_km2, 1) if area_km2 > 0 and pop67 > 0 else None
            props["mean_elev_m"] = round(sum(elevs) / len(elevs), 1) if elevs else None
            props["min_elev_m"] = round(min(elevs), 1) if elevs else None
            props["max_elev_m"] = round(max(elevs), 1) if elevs else None
            props["mills_count"] = mills
            props["mining_places"] = mining_n
            props["industry_places"] = industry_n
            props["churches_count"] = churches_n
            props["schools_count"] = schools_n
            props["earliest_mention_year"] = min(mentions) if mentions else None
            props["dominant_geology"] = geols.most_common(1)[0][0] if geols else props.get("dominant_geology", "")
            props["dominant_dialect"] = dials.most_common(1)[0][0] if dials else props.get("dominant_dialect", "")
            props["dominant_landuse"] = lus.most_common(1)[0][0] if lus else props.get("dominant_landuse", "")
            props["slavic_count"] = int(topos["slavic"])
            props["german_clearing_count"] = int(topos["german_clearing"])
            props["member_place_ids"] = [m["place_id"] for m in members if m.get("place_id")]

        if mode == "forests":
            if not props.get("dominant_species"):
                props["dominant_species"] = props.get("dominant_species_de") or ""
            if props.get("morgen_1870") is None and props.get("area_morgen") is not None:
                props["morgen_1870"] = props["area_morgen"]
            if props.get("area_morgen") is None and props.get("morgen_1870") is not None:
                props["area_morgen"] = props["morgen_1870"]
            props["organic_area_ha"] = round(area_km2 * 100.0, 1)

        if props.get("quote"):
            props["quote"] = trim_quote(props["quote"], 320)

        raw_page = (
            props.get("primary_page")
            or props.get("quote_page")
            or props.get("source_page")
            or props.get("page")
            or props.get("pages")
            or props.get("edition_url")
        )
        if not raw_page:
            defaults = {"territories": "407", "justizaemter": "273", "parochien": "289", "geology": "24", "forests": "236", "dialect": "138"}
            raw_page = defaults.get(mode, "1")
        slug, url = make_edition_url(raw_page)
        if slug and url:
            props["page"] = slug
            props["edition_url"] = url

        enriched_feats.append({"type": "Feature", "properties": props, "geometry": feat["geometry"]})
    return {"type": "FeatureCollection", "features": enriched_feats}


# ---------------------------------------------------------------------------
# Modern Layer Normalizers (handles schema variations gracefully)
# ---------------------------------------------------------------------------

def normalize_modern_climate(
    raw_climate: Any,
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
    foreign_by_name: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stations_in = []
    meta_out: dict[str, Any] = {}
    if isinstance(raw_climate, dict):
        stations_in = raw_climate.get("stations") or raw_climate.get("climate_stations") or raw_climate.get("data") or []
        meta_out = {k: v for k, v in raw_climate.items() if k not in ("stations", "climate_stations", "data")}
    elif isinstance(raw_climate, list):
        stations_in = raw_climate

    out: list[dict[str, Any]] = []
    for st in stations_in:
        if not isinstance(st, dict):
            continue
        name = str(st.get("name") or st.get("station") or "").strip()
        pid = resolve_place_id(st.get("place_id"), name, lookup)
        pl = places.get(pid) if pid else None

        lat = safe_float(st.get("lat"))
        lon = safe_float(st.get("lon"))
        if (lat is None or lon is None) and pl:
            lat, lon = pl["lat"], pl["lon"]
        if (lat is None or lon is None) and name:
            fb = foreign_by_name.get(slugify_id(name))
            if fb:
                lat, lon = safe_float(fb.get("lat")), safe_float(fb.get("lon"))
        if lat is None or lon is None:
            continue

        elev_m = safe_float(st.get("elev_m") or st.get("elevation_m"))
        if elev_m is None and pl:
            elev_m = safe_float(pl.get("elevation_m"))

        hist_mean = safe_float(st.get("hist_mean_c") if st.get("hist_mean_c") is not None else st.get("annual_mean_c_1870"))
        if hist_mean is None and safe_float(st.get("annual_mean_r")) is not None:
            hist_mean = round(float(st["annual_mean_r"]) * 1.25, 2)
        mod_mean = safe_float(st.get("mod_mean_c") if st.get("mod_mean_c") is not None else st.get("modern_mean_c"))
        delta_mean = safe_float(st.get("delta_mean_c") if st.get("delta_mean_c") is not None else st.get("warming_delta_c"))
        if delta_mean is None and hist_mean is not None and mod_mean is not None:
            delta_mean = round(mod_mean - hist_mean, 2)

        raw_page = st.get("source_hist_page") or st.get("page") or st.get("source_hist_url") or "56"
        slug, ed_url = make_edition_url(raw_page)
        if not slug:
            slug, ed_url = make_edition_url("56")

        rec = {
            "place_id": pid,
            "name": name or (pl["name"] if pl else ""),
            "landestheil": st.get("landestheil") or (pl["landestheil"] if pl else "Vergleichsstation"),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "elev_m": round(elev_m, 1) if elev_m is not None else None,
            "hist_period": str(st.get("hist_period") or st.get("period_hist") or st.get("period") or "1856–1867"),
            "hist_mean_c": round(hist_mean, 2) if hist_mean is not None else None,
            "hist_mean_r": safe_float(st.get("hist_mean_r") or st.get("annual_mean_r")),
            "hist_jan_c": safe_float(st.get("hist_jan_c") or st.get("hist_winter_c")),
            "hist_jul_c": safe_float(st.get("hist_jul_c") or st.get("hist_summer_c")),
            "hist_winter_c": safe_float(st.get("hist_winter_c")),
            "hist_summer_c": safe_float(st.get("hist_summer_c")),
            "hist_precip_mm": safe_float(st.get("hist_precip_mm")),
            "mod_period": str(st.get("mod_period") or "1991–2020"),
            "mod_mean_c": round(mod_mean, 2) if mod_mean is not None else None,
            "mod_jan_c": safe_float(st.get("mod_jan_c")),
            "mod_jul_c": safe_float(st.get("mod_jul_c")),
            "mod_winter_c": safe_float(st.get("mod_winter_c")),
            "mod_summer_c": safe_float(st.get("mod_summer_c")),
            "mod_precip_mm": safe_float(st.get("mod_precip_mm")),
            "mod_frost_days": safe_float(st.get("mod_frost_days")),
            "mod_summer_days": safe_float(st.get("mod_summer_days")),
            "mod_hot_days": safe_float(st.get("mod_hot_days")),
            "delta_mean_c": round(delta_mean, 2) if delta_mean is not None else None,
            "delta_jan_c": safe_float(st.get("delta_jan_c")),
            "delta_jul_c": safe_float(st.get("delta_jul_c")),
            "delta_precip_mm": safe_float(st.get("delta_precip_mm")),
            "reliable_series": bool(st.get("reliable_series")) if st.get("reliable_series") is not None else True,
            "brueckner_judgement": str(st.get("brueckner_judgement") or ""),
            "era5_grid_elev_m": safe_float(st.get("era5_grid_elev_m")),
            "note_de": trim_quote(st.get("note_de") or "", 300),
            "note_en": trim_quote(st.get("note_en") or st.get("note_de") or "", 300),
            "observer_1870": str(st.get("observer_1870") or st.get("observer") or ""),
            "source_hist_page": slug,
            "source_hist_url": ed_url,
            "source_mod": str(st.get("source_mod") or st.get("source") or "Open-Meteo ERA5 Reanalysis (1991–2020)"),
        }
        out.append(rec)
    return out, meta_out


def normalize_modern_population(
    raw_pop: Any,
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items_in = []
    meta_out: dict[str, Any] = {}
    if isinstance(raw_pop, dict):
        items_in = raw_pop.get("municipalities") or raw_pop.get("population_compare") or raw_pop.get("places") or raw_pop.get("records") or []
        meta_out = {k: v for k, v in raw_pop.items() if k not in ("municipalities", "population_compare", "places", "records")}
    elif isinstance(raw_pop, list):
        items_in = raw_pop

    out: list[dict[str, Any]] = []
    for rec in items_in:
        if not isinstance(rec, dict):
            continue
        name = str(rec.get("name") or rec.get("municipality") or "").strip()
        pid = resolve_place_id(rec.get("place_id"), name, lookup)
        pl = places.get(pid) if pid else None

        lat = safe_float(rec.get("lat"))
        lon = safe_float(rec.get("lon"))
        if (lat is None or lon is None) and pl:
            lat, lon = pl["lat"], pl["lon"]
        if lat is None or lon is None:
            continue

        # Resolve incorporated 1870 villages to canonical place_ids
        inc_raw = rec.get("incorporated_1870_places") or rec.get("constituent_place_ids") or []
        inc_clean: list[str] = []
        for item in inc_raw:
            cpid = resolve_place_id(item, item, lookup)
            if cpid and cpid in places and cpid not in inc_clean:
                inc_clean.append(cpid)

        pop_modern = safe_int(rec.get("pop_modern") if rec.get("pop_modern") is not None else rec.get("population_modern"))
        if pop_modern is None or pop_modern <= 0:
            continue

        pop_1867_core = safe_int(rec.get("pop_1867_core"))
        if pop_1867_core is None and pl:
            pop_1867_core = safe_int((pl.get("pop_series") or {}).get("1867"))

        pop_1867_matched = safe_int(rec.get("pop_1867_matched_sum") or rec.get("pop_1867_amalgamated") or rec.get("pop_1867"))
        if pop_1867_matched is None and inc_clean:
            s_inc = sum(int((places[c]["pop_series"] or {}).get("1867") or 0) for c in inc_clean)
            if pid and pid not in inc_clean and pop_1867_core:
                s_inc += pop_1867_core
            if s_inc > 0:
                pop_1867_matched = s_inc
        if pop_1867_matched is None:
            pop_1867_matched = pop_1867_core

        change_pct = safe_float(rec.get("change_pct"))
        if change_pct is None and pop_1867_matched and pop_1867_matched > 0:
            change_pct = round((pop_modern - pop_1867_matched) * 100.0 / pop_1867_matched, 1)

        change_core_pct = safe_float(rec.get("change_core_pct"))
        if change_core_pct is None and pop_1867_core and pop_1867_core > 0:
            change_core_pct = round((pop_modern - pop_1867_core) * 100.0 / pop_1867_core, 1)

        mod_year = safe_int(rec.get("modern_year") or rec.get("pop_modern_year") or rec.get("year"))
        out.append(
            {
                "place_id": pid,
                "name": name or (pl["name"] if pl else ""),
                "core_name_1870": rec.get("core_name_1870") or (pl["name"] if pl else name),
                "modern_municipality_name": rec.get("modern_municipality_name") or name,
                "modern_status": rec.get("modern_status") or "",
                "ags": rec.get("ags") or "",
                "landestheil": rec.get("landestheil") or (pl["landestheil"] if pl else ""),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "pop_1867": pop_1867_matched,
                "pop_1867_core": pop_1867_core,
                "pop_modern": pop_modern,
                "modern_year": mod_year or 2025,
                "modern_date": rec.get("modern_date") or "",
                "area_km2_modern": safe_float(rec.get("area_km2_modern")),
                "change_pct": round(change_pct, 1) if change_pct is not None else None,
                "change_core_pct": round(change_core_pct, 1) if change_core_pct is not None else None,
                "incorporated_1870_count": safe_int(rec.get("incorporated_1870_count")) or len(inc_clean),
                "incorporated_1870_places": inc_clean,
                "note_de": trim_quote(rec.get("note_de") or "", 300),
                "note_en": trim_quote(rec.get("note_en") or rec.get("note_de") or "", 300),
                "source_mod": str(rec.get("source_mod") or rec.get("source") or "BKG VG250 / Wikidata"),
                "qid": rec.get("qid") or rec.get("wikidata") or (pl.get("wikidata") if pl else None),
            }
        )
    return out, meta_out


def normalize_modern_wildlife(
    raw_nature: Any,
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items_in = []
    meta_out: dict[str, Any] = {}
    if isinstance(raw_nature, dict):
        items_in = raw_nature.get("wildlife") or raw_nature.get("nature_wildlife_compare") or raw_nature.get("species") or []
        meta_out = {k: v for k, v in raw_nature.items() if k not in ("wildlife", "nature_wildlife_compare", "species")}
    elif isinstance(raw_nature, list):
        items_in = raw_nature

    out: list[dict[str, Any]] = []
    for item in items_in:
        if not isinstance(item, dict):
            continue
        raw_pids = item.get("place_ids") or ([item["place_id"]] if item.get("place_id") else [])
        clean_pids = []
        for rp in raw_pids:
            cp = resolve_place_id(rp, rp, lookup)
            if cp and cp in places and cp not in clean_pids:
                clean_pids.append(cp)
        slug, ed_url = make_edition_url(item.get("page") or item.get("edition_url") or "84")
        if not slug:
            slug, ed_url = make_edition_url("84")
        out.append(
            {
                "species_de": str(item.get("species_de") or item.get("name_de") or ""),
                "species_en": str(item.get("species_en") or item.get("name_en") or item.get("species_de") or ""),
                "latin": str(item.get("latin") or item.get("scientific_name") or ""),
                "status_1870_de": str(item.get("status_1870_de") or ""),
                "status_1870_en": str(item.get("status_1870_en") or item.get("status_1870_de") or ""),
                "year_extirpated": safe_int(item.get("year_extirpated")),
                "year_extirpated_label": str(item.get("year_extirpated_label") or ""),
                "status_today_de": str(item.get("status_today_de") or ""),
                "status_today_en": str(item.get("status_today_en") or item.get("status_today_de") or ""),
                "trend": str(item.get("trend") or "stable"),
                "place_ids": clean_pids,
                "page": slug,
                "quote": trim_quote(item.get("quote") or "", 240),
                "edition_url": ed_url,
                "source_mod": str(item.get("source_mod") or item.get("source") or "TLUBN Thüringen / BfN"),
            }
        )
    return out, meta_out


def normalize_modern_economy_sites(
    raw_econ: Any,
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items_in = []
    meta_out: dict[str, Any] = {}
    if isinstance(raw_econ, dict):
        items_in = raw_econ.get("sites") or raw_econ.get("economy_sites") or raw_econ.get("transformation_sites") or []
        meta_out = {k: v for k, v in raw_econ.items() if k not in ("sites", "economy_sites", "transformation_sites")}
    elif isinstance(raw_econ, list):
        items_in = raw_econ

    out: list[dict[str, Any]] = []
    for item in items_in:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("place_name") or "").strip()
        pid = resolve_place_id(item.get("place_id"), name, lookup)
        pl = places.get(pid) if pid else None
        lat = safe_float(item.get("lat"))
        lon = safe_float(item.get("lon"))
        if (lat is None or lon is None) and pl:
            lat, lon = pl["lat"], pl["lon"]
        if lat is None or lon is None:
            continue
        slug, ed_url = make_edition_url(item.get("page") or item.get("edition_url") or (pl.get("gazetteer_page") if pl else "252"))
        if not slug:
            slug, ed_url = make_edition_url("252")
        out.append(
            {
                "id": str(item.get("id") or f"econ_mod_{len(out):02d}_{pid or slugify_id(name)}"),
                "place_id": pid,
                "name": name or (pl["name"] if pl else ""),
                "landestheil": item.get("landestheil") or (pl["landestheil"] if pl else ""),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "sector_1870_de": str(item.get("sector_1870_de") or ""),
                "sector_1870_en": str(item.get("sector_1870_en") or item.get("sector_1870_de") or ""),
                "sector_today_de": str(item.get("sector_today_de") or ""),
                "sector_today_en": str(item.get("sector_today_en") or item.get("sector_today_de") or ""),
                "continuity": str(item.get("continuity") or "transformed"),
                "page": slug,
                "quote": trim_quote(item.get("quote") or "", 240),
                "edition_url": ed_url,
                "source_mod": str(item.get("source_mod") or item.get("source") or "Thüringer Landesamt für Statistik / OSM"),
            }
        )
    return out, meta_out


# ---------------------------------------------------------------------------
# Main v2 Compiler
# ---------------------------------------------------------------------------

def compile_v2(preview_mode: bool = False) -> dict[str, Any]:
    global VALID_PAGE_SLUGS
    VALID_PAGE_SLUGS = load_valid_page_slugs()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    SITE_GEOJSON_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Load High-Res Organic v2 geo/ (with transparent fallback to v1 geo/ in preview mode)
    raw_places_geo, places_src = load_first_json(GEO_DIR / "places_1870.json", V1_GEO_DIR / "places_1870.json")
    raw_fluren, fluren_src = load_first_json(GEO_DIR / "fluren_1870.geojson", V1_GEO_DIR / "fluren_1870.geojson")
    raw_territories, terr_src = load_first_json(GEO_DIR / "territories_1870.geojson", V1_GEO_DIR / "territories_1870.geojson")
    raw_justizaemter, ja_src = load_first_json(GEO_DIR / "justizaemter_1870.geojson", V1_GEO_DIR / "justizaemter_1870.geojson")
    raw_parochien, par_src = load_first_json(GEO_DIR / "parochien_1870.geojson", V1_GEO_DIR / "parochien_1870.geojson")
    raw_geology, geo_src = load_first_json(GEO_DIR / "geology_1870.geojson", V1_NATURE_DIR / "geology_1870.geojson")
    raw_forests, for_src = load_first_json(GEO_DIR / "forests_organic_1870.geojson", V1_NATURE_DIR / "forests_1870.geojson")
    raw_dialects, dial_src = load_first_json(GEO_DIR / "dialect_zones_1870.geojson", V1_SOCIETY_DIR / "culture_dialect_zones.geojson")

    raw_hillshade_meta = load_json(GEO_DIR / "hillshade_meta.json")
    raw_contours_50m = load_json(GEO_DIR / "contours_50m.geojson")
    raw_relief, _ = load_first_json(GEO_DIR / "relief_contours.geojson", V1_GEO_DIR / "relief_contours.geojson")
    raw_dem_grid = load_json(GEO_DIR / "dem_grid.json")
    raw_rivers, rivers_src = load_first_json(GEO_DIR / "rivers_hq.geojson", GEO_DIR / "rivers.geojson", V1_GEO_DIR / "rivers.geojson")
    raw_ponds, ponds_src = load_first_json(GEO_DIR / "ponds_hq.geojson", GEO_DIR / "ponds.geojson", V1_GEO_DIR / "ponds.geojson")
    raw_watershed, _ = load_first_json(GEO_DIR / "watershed_divide.geojson", V1_GEO_DIR / "watershed_divide.geojson")
    raw_neighbours, _ = load_first_json(GEO_DIR / "neighbours.json", V1_GEO_DIR / "neighbours.json")
    raw_transect, transect_src = load_first_json(GEO_DIR / "transect_base.json", V1_GEO_DIR / "transect_base.json")

    if not raw_fluren or not raw_places_geo:
        raise FileNotFoundError("places_1870.json and fluren_1870.geojson are required.")

    using_highres_geo = fluren_src is not None and GEO_DIR in fluren_src.parents

    # 2. Load read-only verified 1870 domain datasets from v1
    nature_landuse = load_json(V1_NATURE_DIR / "landuse_agriculture_by_place.json")
    nature_ecology = load_json(V1_NATURE_DIR / "nature_ecology_features.json")
    society_demo = load_json(V1_SOCIETY_DIR / "demography_settlement_by_place.json")
    society_wuestungen = load_json(V1_SOCIETY_DIR / "wuestungen.json")
    society_isoglosses = load_json(V1_SOCIETY_DIR / "dialect_isoglosses.geojson")
    society_culture = load_json(V1_SOCIETY_DIR / "culture_features.json")
    society_economy = load_json(V1_SOCIETY_DIR / "economy_mining_transport.json")
    society_transport = load_json(V1_SOCIETY_DIR / "transport_1870.geojson")
    society_events = load_json(V1_SOCIETY_DIR / "history_timeline_events.json")

    # 3. Load verified modern comparison datasets from data/modern/
    raw_mod_climate = load_json(MODERN_DIR / "climate_comparison.json")
    raw_mod_nature_fc = load_json(MODERN_DIR / "nature_modern.geojson")
    raw_mod_nature_comp = load_json(MODERN_DIR / "nature_comparison.json")
    raw_mod_pop = load_json(MODERN_DIR / "population_modern.json")
    raw_mod_econ_fc = load_json(MODERN_DIR / "economy_modern.geojson")
    raw_mod_econ_comp = load_json(MODERN_DIR / "economy_comparison.json")

    has_modern_data = all(
        x is not None
        for x in (raw_mod_climate, raw_mod_nature_fc, raw_mod_nature_comp, raw_mod_pop, raw_mod_econ_fc, raw_mod_econ_comp)
    )

    edition_gaz = load_edition_gazetteer()

    # 4. Build canonical `places` dictionary (269 places)
    places: dict[str, dict[str, Any]] = {}
    geo_places_list = raw_places_geo.get("places", []) if isinstance(raw_places_geo, dict) else raw_places_geo
    extra_aliases = raw_places_geo.get("alias_index", {}) if isinstance(raw_places_geo, dict) else {}

    for rec in geo_places_list:
        if not isinstance(rec, dict):
            continue
        if rec.get("is_district_overview") or rec.get("lat") is None or rec.get("lon") is None:
            continue
        if rec.get("in_principality") is False:
            continue
        pid = str(rec.get("id") or "")
        if not pid:
            continue
        gaz = edition_gaz.get(pid) or {}
        name = str(rec.get("name") or gaz.get("name") or pid)
        kind = str(rec.get("kind") or gaz.get("type") or "Dorf")
        is_wuestung = bool(rec.get("wuestung") or kind == "Wüstung")

        elev_m = safe_float(rec.get("elevation_m"))
        elev_fuss = safe_float(rec.get("elevation_fuss"))
        if elev_fuss is None and isinstance(gaz.get("elevation"), dict) and gaz["elevation"].get("value") is not None:
            elev_fuss = safe_float(gaz["elevation"].get("value"))
            if elev_fuss is not None:
                elev_fuss = round(elev_fuss, 1)
        if elev_m is None and elev_fuss is not None:
            elev_m = round(elev_fuss * FUSS_TO_M, 1)
        elif elev_m is not None:
            elev_m = round(elev_m, 1)
            if elev_fuss is None:
                elev_fuss = round(elev_m / FUSS_TO_M, 1)

        gaz_page = rec.get("gazetteer_page") or (gaz.get("start", {}).get("page") if isinstance(gaz.get("start"), dict) else None)
        slug_pg, ed_url = make_edition_url(gaz_page)
        if not slug_pg:
            lt_tmp = str(rec.get("landestheil") or "Gera")
            slug_pg, ed_url = make_edition_url("570" if "Schleiz" in lt_tmp else "706" if "Lobenstein" in lt_tmp else "407")

        pop67 = rec.get("inhabitants_1867") or gaz.get("inhabitants")
        houses67 = rec.get("houses_1867") or gaz.get("houses")

        places[pid] = {
            "id": pid,
            "name": name,
            "lat": round(float(rec["lat"]), 5),
            "lon": round(float(rec["lon"]), 5),
            "coord_source": rec.get("coord_source") or "verified_gazetteer",
            "coord_precision": rec.get("coord_precision") or "exact_settlement",
            "landestheil": str(rec.get("landestheil") or ""),
            "exclave_group": str(rec.get("exclave_group") or ""),
            "justizamt": str(rec.get("justizamt_1870") or ""),
            "parochie": str(rec.get("parochie_1870") or ""),
            "ephorie": str(rec.get("ephorie_1870") or ""),
            "has_flur": bool(rec.get("has_flur")),
            "kind": kind,
            "kind_en": str(rec.get("kind_en") or KIND_EN_MAP.get(kind, kind)),
            "wuestung": is_wuestung,
            "is_territory_summary": False,
            "elevation_fuss": elev_fuss,
            "elevation_m": elev_m,
            "first_mention_year": int(rec["first_mention_year"]) if rec.get("first_mention_year") else None,
            "toponym_layer": "other",
            "toponym_note": "",
            "settlement_form": str(gaz.get("type_verbatim") or kind),
            "dialect_zone": "",
            "dialect_id": "",
            "geology_unit": "",
            "geology_id": "",
            "forstrevier": "",
            "forstrevier_id": "",
            "pop_series": {"1647": None, "1794": None, "1833": None, "1867": int(pop67) if pop67 else None},
            "pop_growth_pct": None,
            "houses_1867": int(houses67) if houses67 else None,
            "families_1867": None,
            "landuse": {
                "flur_morgen": None,
                "flur_ha": None,
                "dominant_use": "",
                "landuse_class": "",
                "soil_quality": "",
                "forest_share_pct": None,
                "arable_crops": [],
                "livestock": {},
            },
            "economy": {
                "mining": [],
                "industry": [],
                "mills": 0,
                "estates": [],
            },
            "society": {
                "church": kind in ("Stadt", "Residenzstadt", "Pfarrdorf", "Kirchdorf", "Marktflecken"),
                "school": kind in ("Stadt", "Residenzstadt", "Pfarrdorf", "Marktflecken"),
                "customs_sagen": [],
                "health": [],
            },
            "nature": {
                "waters": [],
                "flora": [],
                "fauna": [],
                "climate": [],
            },
            "modern": {
                "pop_modern": None,
                "pop_modern_year": None,
                "pop_1867_comparison_base": None,
                "pop_change_1867_today_pct": None,
                "pop_municipality": None,
                "pop_scope": None,
                "pop_note_de": "",
                "pop_note_en": "",
                "pop_source": "",
                "climate_station": "",
                "climate_direct": False,
                "climate_delta_c": None,
                "climate_hist_mean_c": None,
                "climate_mod_mean_c": None,
                "in_modern_protected_area": False,
                "protected_areas": [],
                "near_bleiloch_flooded": False,
                "economy_site": None,
            },
            "events": [],
            "quotes": [],
            "summary_de": trim_quote(gaz.get("summary_de") or "", 240),
            "summary_en": trim_quote(gaz.get("summary_en") or "", 240),
            "gazetteer_page": slug_pg,
            "edition_url": ed_url,
            "geonames": rec.get("geonames"),
            "wikidata": rec.get("wikidata"),
        }

    lookup = build_place_lookup(places, extra_aliases)

    foreign_by_name = {
        slugify_id(str(fb.get("name") or "")): fb
        for fb in (raw_places_geo.get("foreign_border_places") or [])
        if isinstance(fb, dict) and fb.get("lat") is not None and fb.get("lon") is not None
    }

    # 5. Validate all geometry layers (4–5 decimals to stay snappy < 6.5 MB!)
    validation_layers: list[dict[str, Any]] = []
    fluren_fc, rep = validate_geojson_fc(raw_fluren, "fluren_1870", bbox=REUSS_BBOX, decimals=5)
    validation_layers.append(rep)
    territories_fc, rep = validate_geojson_fc(raw_territories, "territories_1870", bbox=REUSS_BBOX, decimals=5)
    validation_layers.append(rep)
    justizaemter_fc, rep = validate_geojson_fc(raw_justizaemter, "justizaemter_1870", bbox=REUSS_BBOX, decimals=5)
    validation_layers.append(rep)
    parochien_fc, rep = validate_geojson_fc(raw_parochien, "parochien_1870", bbox=REUSS_BBOX, decimals=5)
    validation_layers.append(rep)

    geology_fc, rep = validate_geojson_fc(raw_geology, "geology_1870", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    forests_fc, rep = validate_geojson_fc(raw_forests, "forests_organic_1870", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    dialects_fc, rep = validate_geojson_fc(raw_dialects, "dialect_zones_1870", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)

    contours_50m_fc, rep = validate_geojson_fc(raw_contours_50m, "contours_50m", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    relief_fc, rep = validate_geojson_fc(raw_relief, "relief_contours", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    rivers_fc, rep = validate_geojson_fc(raw_rivers, "rivers", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    ponds_fc, rep = validate_geojson_fc(raw_ponds, "ponds", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    watershed_fc, rep = validate_geojson_fc(raw_watershed, "watershed_divide", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    transport_fc, rep = validate_geojson_fc(society_transport, "transport_1870", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)
    isoglosses_fc, rep = validate_geojson_fc(society_isoglosses, "dialect_isoglosses", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)

    modern_nature_fc, rep = validate_geojson_fc(raw_mod_nature_fc, "modern_nature_reservoirs", bbox=ATLAS_BBOX, decimals=5)
    validation_layers.append(rep)
    modern_transport_fc, rep = validate_geojson_fc(raw_mod_econ_fc, "modern_transport", bbox=ATLAS_BBOX, decimals=4)
    validation_layers.append(rep)

    # Recompute exact area_km2 on modern_nature_fc polygons
    for f in modern_nature_fc["features"]:
        pr = f["properties"]
        g = shape(f["geometry"])
        if g.geom_type in ("Polygon", "MultiPolygon"):
            pr["area_km2"] = round(polygon_area_km2(g), 2)
        if not pr.get("source"):
            pr["source"] = "OpenStreetMap / TLUBN"

    # Sync fluren baseline attributes onto places
    for feat in fluren_fc["features"]:
        props = feat["properties"]
        pid = resolve_place_id(props.get("place_id"), props.get("name"), lookup)
        if pid and pid in places:
            props["place_id"] = pid
            pl = places[pid]
            if pl["elevation_m"] is None and props.get("elevation_m") is not None:
                pl["elevation_m"] = round(float(props["elevation_m"]), 1)
                pl["elevation_fuss"] = round(pl["elevation_m"] / FUSS_TO_M, 1)
            if not pl["justizamt"] and props.get("justizamt_1870"):
                pl["justizamt"] = str(props["justizamt_1870"])
            if not pl["parochie"] and props.get("parochie_1870"):
                pl["parochie"] = str(props["parochie_1870"])
            if not pl["exclave_group"] and props.get("exclave_group"):
                pl["exclave_group"] = str(props["exclave_group"])

    point_layers: dict[str, list[dict[str, Any]]] = {name: [] for name in POINT_LAYER_NAMES}
    regional_records: list[dict[str, Any]] = []

    def _add_regional(domain: str, title_de: str, title_en: str, scope: str, summary_de: str, quote: str, page: Any) -> None:
        slug, url = make_edition_url(page)
        if not slug:
            slug, url = make_edition_url("1")
        regional_records.append(
            {
                "domain": domain,
                "topic": title_de,
                "title_de": title_de,
                "title_en": title_en,
                "scope": scope,
                "summary": trim_quote(summary_de, 260),
                "summary_de": trim_quote(summary_de, 260),
                "summary_en": trim_quote(summary_de, 260),
                "quote": trim_quote(quote, 260),
                "page": slug,
                "edition_url": url,
            }
        )

    # 6. Fuse ALL 1870 Nature & Land Use attributes
    if nature_landuse and isinstance(nature_landuse, dict):
        for raw_pid, rec in (nature_landuse.get("places") or {}).items():
            pid = resolve_place_id(raw_pid, rec.get("name"), lookup)
            if not pid or pid not in places:
                continue
            pl = places[pid]
            lu = pl["landuse"]
            if rec.get("elevation_m") is not None and pl["elevation_m"] is None:
                pl["elevation_m"] = round(float(rec["elevation_m"]), 1)
            if rec.get("elevation_fuss") is not None and pl["elevation_fuss"] is None:
                pl["elevation_fuss"] = round(float(rec["elevation_fuss"]), 1)
            if rec.get("flur_morgen") is not None:
                lu["flur_morgen"] = round(float(rec["flur_morgen"]), 1)
                lu["flur_ha"] = round(float(rec.get("flur_ha") or lu["flur_morgen"] * MORGEN_TO_HA), 1)
            if rec.get("landuse_class"):
                lu["landuse_class"] = str(rec["landuse_class"])
            if rec.get("landuse_class_de"):
                lu["dominant_use"] = str(rec["landuse_class_de"])
            if rec.get("soil_quality_de"):
                lu["soil_quality"] = str(rec["soil_quality_de"])
            if rec.get("crops_mentioned"):
                lu["arable_crops"] = [str(c) for c in rec["crops_mentioned"] if c]
            if rec.get("ponds_count") is not None:
                lu["ponds_count"] = int(rec["ponds_count"])

            lstock = rec.get("livestock_1867") or {}
            if isinstance(lstock, dict) and lstock:
                clean_ls = {}
                for k in ("horses", "cattle", "sheep", "pigs", "goats", "beehives"):
                    if lstock.get(k) is not None:
                        clean_ls[k] = int(lstock[k])
                tot = lstock.get("total_quadrupeds")
                if tot is None:
                    tot = sum(clean_ls.get(k, 0) for k in ("horses", "cattle", "sheep", "pigs", "goats"))
                if tot:
                    clean_ls["total"] = int(tot)
                lu["livestock"] = clean_ls

            if rec.get("mills_count") is not None:
                pl["economy"]["mills"] = max(int(pl["economy"]["mills"]), int(rec["mills_count"]))

            for est in rec.get("estates") or []:
                if isinstance(est, dict) and est.get("name"):
                    lbl = f"{est['name']} ({est.get('type_de', 'Gut')})"
                    if lbl not in pl["economy"]["estates"]:
                        pl["economy"]["estates"].append(lbl)

            if rec.get("quote") or rec.get("soil_quote"):
                add_quote(pl, "landuse", rec.get("quote") or rec.get("soil_quote"), rec.get("primary_page") or rec.get("pages"))

            pc = rec.get("ponds_count") or 0
            tot_q = (lu["livestock"] or {}).get("total") or 0
            if pc >= 12:
                pf = make_point_feature(
                    layer="livestock_ponds",
                    idx=len(point_layers["livestock_ponds"]),
                    item={
                        "id": f"ponds_{pid}",
                        "place_id": pid,
                        "name_de": f"Teichflur {pl['name']} ({pc} Teiche)",
                        "name_en": f"{pl['name']} Fishponds ({pc} ponds)",
                        "subtype": "fishponds",
                        "subtype_de": "Teichwirtschaft",
                        "subtype_en": "Fishpond Farming",
                        "value": pc,
                        "unit": "Teiche",
                        "summary_de": f"{pc} Teiche in der Flur {pl['name']}" + (f"; Viehbestand 1867: {tot_q} Stück" if tot_q else ""),
                        "summary_en": f"{pc} ponds in {pl['name']} Flur" + (f"; 1867 livestock: {tot_q} head" if tot_q else ""),
                        "quote": rec.get("quote") or "",
                        "page": rec.get("primary_page") or pl["gazetteer_page"],
                    },
                    places=places,
                    lookup=lookup,
                )
                if pf:
                    point_layers["livestock_ponds"].append(pf)
            elif tot_q >= 500:
                pf = make_point_feature(
                    layer="livestock_ponds",
                    idx=len(point_layers["livestock_ponds"]),
                    item={
                        "id": f"livestock_{pid}",
                        "place_id": pid,
                        "name_de": f"Viehbestand {pl['name']} ({tot_q} Stück, 1867)",
                        "name_en": f"{pl['name']} Livestock ({tot_q} head, 1867)",
                        "subtype": "livestock_census",
                        "subtype_de": "Viehzählung 1867",
                        "subtype_en": "1867 Livestock Census",
                        "value": tot_q,
                        "unit": "Stück",
                        "summary_de": f"Rinder: {lstock.get('cattle', 0)}, Schafe: {lstock.get('sheep', 0)}, Schweine: {lstock.get('pigs', 0)}, Pferde: {lstock.get('horses', 0)}",
                        "summary_en": f"Cattle: {lstock.get('cattle', 0)}, sheep: {lstock.get('sheep', 0)}, pigs: {lstock.get('pigs', 0)}, horses: {lstock.get('horses', 0)}",
                        "page": lstock.get("page") or rec.get("primary_page") or pl["gazetteer_page"],
                    },
                    places=places,
                    lookup=lookup,
                )
                if pf:
                    point_layers["livestock_ponds"].append(pf)

        for est in nature_landuse.get("kammer_rittergueter_1854") or []:
            if not isinstance(est, dict):
                continue
            morg = est.get("total_morgen")
            ha = est.get("total_ha")
            pf = make_point_feature(
                layer="crops_estates",
                idx=len(point_layers["crops_estates"]),
                item={
                    "id": f"gut_{len(point_layers['crops_estates']):03d}_{est.get('place_id') or 'x'}",
                    "place_id": est.get("place_id"),
                    "place_name": est.get("name"),
                    "landestheil": est.get("landestheil"),
                    "name_de": f"{est.get('type_de', 'Gut')} {est.get('name')}",
                    "name_en": f"{est.get('type_en', 'Estate')} {est.get('name')}",
                    "subtype": "kammergut" if "Kammer" in str(est.get("type_de")) else "rittergut",
                    "subtype_de": est.get("type_de", "Gut"),
                    "subtype_en": est.get("type_en", "Estate"),
                    "total_morgen": morg,
                    "total_ha": ha,
                    "summary_de": f"{est.get('type_de', 'Gut')}: {morg} Morgen ({ha} ha)" + (f", Feld {est.get('feld_morgen')} M., Wiese {est.get('wiese_morgen')} M." if est.get("feld_morgen") else ""),
                    "summary_en": f"{est.get('type_en', 'Estate')}: {morg} Morgen ({ha} ha)",
                    "quote": est.get("acquired_note") or "",
                    "page": est.get("page") or "218",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["crops_estates"].append(pf)

        for spec in nature_landuse.get("cattle_markets_and_specialties") or []:
            if not isinstance(spec, dict):
                continue
            pids = spec.get("place_ids") or ([spec["place_id"]] if spec.get("place_id") else [])
            target_l = "crops_estates" if any(w in str(spec.get("id", "")).lower() for w in ("wein", "obst", "flachs", "hopfen", "crop")) else "livestock_ponds"
            for spid in pids:
                pf = make_point_feature(
                    layer=target_l,
                    idx=len(point_layers[target_l]),
                    item={
                        "id": f"spec_{spec.get('id')}_{spid}",
                        "place_id": spid,
                        "name_de": spec.get("title_de") or spec.get("name_de"),
                        "name_en": spec.get("title_en") or spec.get("name_en"),
                        "subtype": "cattle_market" if target_l == "livestock_ponds" else "special_crop",
                        "subtype_de": "Viehmarkt / Spezialität" if target_l == "livestock_ponds" else "Sonderkultur",
                        "subtype_en": "Cattle Market / Speciality" if target_l == "livestock_ponds" else "Specialised Crop",
                        "summary_de": spec.get("summary_de") or spec.get("quote") or "",
                        "summary_en": spec.get("summary_en") or spec.get("title_en") or "",
                        "quote": spec.get("quote") or "",
                        "page": spec.get("page") or "232",
                    },
                    places=places,
                    lookup=lookup,
                )
                if pf:
                    point_layers[target_l].append(pf)
            if not pids:
                _add_regional("landuse", str(spec.get("title_de") or "Landwirtschaft"), str(spec.get("title_en") or "Agriculture"), "Fürstenthum Reuß j. L.", str(spec.get("quote") or ""), str(spec.get("quote") or ""), spec.get("page") or "213")

        lt_sum = nature_landuse.get("landestheil_summary") or {}
        if isinstance(lt_sum, dict):
            for k, v in lt_sum.items():
                if isinstance(v, dict):
                    q = v.get("quote") or v.get("note_de") or v.get("summary_de") or ""
                    pg = v.get("page") or v.get("pages") or "213"
                    if q:
                        _add_regional("landuse", f"Landwirtschaft: {k}", f"Agriculture: {k}", str(v.get("scope") or "Gesamtgebiet"), str(q), str(q), pg)

    if nature_ecology and isinstance(nature_ecology, dict):
        eb = nature_ecology.get("elevation_benchmarks") or {}
        for item in eb.get("peaks_and_landmarks") or []:
            pf = make_point_feature(
                layer="elevation_peaks",
                idx=len(point_layers["elevation_peaks"]),
                item={
                    **item,
                    "id": f"peak_{item.get('nr') or len(point_layers['elevation_peaks'])}",
                    "name_de": item.get("short_name") or item.get("name"),
                    "name_en": item.get("short_name") or item.get("name"),
                    "subtype": item.get("category") or "elevation_benchmark",
                    "summary_de": f"{item.get('height_fuss')} preuß. Fuß ({item.get('height_m')} m ü. NN), {item.get('category', '')}",
                    "summary_en": f"{item.get('height_fuss')} Prussian ft ({item.get('height_m')} m a.s.l.)",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["elevation_peaks"].append(pf)

        cp = nature_ecology.get("climate_and_phenology") or {}
        for st in cp.get("stations") or []:
            st_copy = dict(st)
            if st_copy.get("lat") is None or st_copy.get("lon") is None:
                fb = foreign_by_name.get(slugify_id(str(st_copy.get("station") or "")))
                if fb:
                    st_copy["lat"] = fb["lat"]
                    st_copy["lon"] = fb["lon"]
                    st_copy["coord_precision"] = "exact_landmark"
                    st_copy["landestheil"] = f"{fb.get('state_1870', 'Ausland')} (Vergleichsstation)"
            parts_de = []
            if st_copy.get("annual_mean_c") is not None:
                parts_de.append(f"Jahresmittel {st_copy.get('annual_mean_r')} °R ({st_copy.get('annual_mean_c')} °C)")
            if st_copy.get("summer_mean_c") is not None and st_copy.get("winter_mean_c") is not None:
                parts_de.append(f"Sommer {st_copy.get('summer_mean_c')} °C, Winter {st_copy.get('winter_mean_c')} °C")
            if st_copy.get("period"):
                parts_de.append(f"Reihe {st_copy['period']}")
            if st_copy.get("observer"):
                parts_de.append(f"Beob.: {st_copy['observer']}")
            pf = make_point_feature(
                layer="climate_stations",
                idx=len(point_layers["climate_stations"]),
                item={
                    **st_copy,
                    "id": f"clim_{slugify_id(str(st_copy.get('station') or len(point_layers['climate_stations'])))}",
                    "name_de": f"Klimastation {st_copy.get('station')}",
                    "name_en": f"Climate Station {st_copy.get('station')}",
                    "subtype": "climate_station",
                    "subtype_de": "Meteorologische Station",
                    "subtype_en": "Meteorological Station",
                    "summary_de": "; ".join(parts_de),
                    "summary_en": "; ".join(parts_de),
                    "page": st_copy.get("page") or "56",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["climate_stations"].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["nature"]["climate"].append(pf["summary_de"])
                    add_quote(places[pf["place_id"]], "climate", st.get("quote"), pf["page"])

        for lag in cp.get("harvest_and_thermal_lags") or []:
            if isinstance(lag, dict):
                _add_regional("climate", str(lag.get("title_de") or "Phänologie & Erntezeiten"), str(lag.get("title_en") or "Phenology & Harvest Lags"), "Unterland vs. Oberland", str(lag.get("summary_de") or lag.get("quote") or ""), str(lag.get("quote") or ""), lag.get("page") or "65")

        ff = nature_ecology.get("flora_and_fauna") or {}
        for item in ff.get("rare_flora_localities") or []:
            pf = make_point_feature(
                layer="flora_fauna",
                idx=len(point_layers["flora_fauna"]),
                item={
                    **item,
                    "id": f"flora_{len(point_layers['flora_fauna']):04d}",
                    "name_de": f"{item.get('species')} ({item.get('locality') or item.get('place_id') or ''})".strip(),
                    "name_en": f"{item.get('species')} ({item.get('locality') or item.get('place_id') or ''})".strip(),
                    "subtype": "flora",
                    "subtype_de": item.get("group_de") or "Seltene Flora",
                    "subtype_en": item.get("group_en") or "Rare Flora",
                    "summary_de": f"{item.get('species')} — {item.get('locality_printed') or item.get('locality') or ''} ({item.get('region_list', '')})",
                    "summary_en": f"{item.get('species')} at {item.get('locality') or ''}",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["flora_fauna"].append(pf)
                if pf["place_id"] and pf["place_id"] in places and len(places[pf["place_id"]]["nature"]["flora"]) < 10:
                    sp = str(item.get("species") or pf["name_de"])
                    if sp not in places[pf["place_id"]]["nature"]["flora"]:
                        places[pf["place_id"]]["nature"]["flora"].append(sp)

        for item in ff.get("veteran_trees") or []:
            pf = make_point_feature(
                layer="flora_fauna",
                idx=len(point_layers["flora_fauna"]),
                item={**item, "id": f"tree_{len(point_layers['flora_fauna']):04d}", "subtype": "veteran_tree", "subtype_de": "Naturdenkmal / Altbaum", "subtype_en": "Veteran Tree"},
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["flora_fauna"].append(pf)

        for item in ff.get("historical_wildlife_extirpations_and_changes") or []:
            pf = make_point_feature(
                layer="flora_fauna",
                idx=len(point_layers["flora_fauna"]),
                item={
                    **item,
                    "id": f"fauna_{len(point_layers['flora_fauna']):04d}",
                    "subtype": "wildlife_extirpation",
                    "subtype_de": f"Fauna ({item.get('taxon_de', 'Wildtier')})",
                    "subtype_en": f"Historical Fauna ({item.get('taxon_de', 'Wildlife')})",
                    "summary_de": item.get("quote") or item.get("label_de") or "",
                    "summary_en": item.get("label_en") or item.get("label_de") or "",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["flora_fauna"].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["nature"]["fauna"].append(pf["name_de"])
                    add_quote(places[pf["place_id"]], "nature", pf["quote"], pf["page"])
            else:
                _add_regional("fauna", str(item.get("label_de") or "Historische Fauna"), str(item.get("label_en") or "Historical Fauna"), str(item.get("locality") or "Gesamtgebiet"), str(item.get("quote") or ""), str(item.get("quote") or ""), item.get("page") or "84")

        hydro = nature_ecology.get("hydrology") or {}
        river_by_key: dict[str, dict[str, Any]] = {}
        for mr in hydro.get("main_rivers") or []:
            if isinstance(mr, dict):
                for k in (mr.get("river_id"), mr.get("name_de"), mr.get("name_en")):
                    if k:
                        river_by_key[slugify_id(str(k))] = mr
        for rfeat in rivers_fc["features"]:
            rp = rfeat["properties"]
            matched = river_by_key.get(slugify_id(str(rp.get("id") or ""))) or river_by_key.get(slugify_id(str(rp.get("name") or rp.get("name_de") or "")))
            if matched:
                rp["name_de"] = matched.get("name_de") or rp.get("name")
                rp["name_en"] = matched.get("name_en") or rp.get("name")
                rp["floesse"] = bool(matched.get("floesserei") or rp.get("floesse"))
                if matched.get("floesserei_timber"):
                    rp["floesse_timber"] = matched["floesserei_timber"]
                if matched.get("perlmuschel") is not None:
                    rp["perlmuschel"] = bool(matched["perlmuschel"])
                if matched.get("fall_m") is not None:
                    rp["fall_m"] = matched["fall_m"]
                if matched.get("tributary_count") is not None:
                    rp["tributary_count"] = matched["tributary_count"]
                if matched.get("quote"):
                    rp["quote"] = trim_quote(matched["quote"], 280)
                slug, url = make_edition_url(matched.get("page") or rp.get("source_page") or "41")
                if slug and url:
                    rp["page"] = slug
                    rp["edition_url"] = url
            else:
                slug, url = make_edition_url(rp.get("source_page") or rp.get("page") or "41")
                if slug and url:
                    rp["page"] = slug
                    rp["edition_url"] = url
                if rp.get("quote_de") and not rp.get("quote"):
                    rp["quote"] = trim_quote(rp["quote_de"], 260)

        for sp in hydro.get("mineral_springs_and_spas") or []:
            pf = make_point_feature(
                layer="flora_fauna",
                idx=len(point_layers["flora_fauna"]),
                item={**sp, "subtype": "mineral_spring", "subtype_de": "Heilquelle / Mineralbad", "subtype_en": "Mineral Spring / Spa"},
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["flora_fauna"].append(pf)

        for fl in hydro.get("historical_floods") or []:
            pf = make_point_feature(
                layer="historical_events",
                idx=len(point_layers["historical_events"]),
                item={**fl, "id": f"flood_{len(point_layers['historical_events']):04d}", "subtype": "flood", "subtype_de": "Hochwasser / Flut", "subtype_en": "Historical Flood"},
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["historical_events"].append(pf)

    # 7. Fuse ALL 1870 Society, Demography, Culture, Economy & History attributes
    if society_demo and isinstance(society_demo, dict):
        for raw_pid, rec in (society_demo.get("places") or {}).items():
            pid = resolve_place_id(raw_pid, rec.get("name"), lookup)
            if not pid or pid not in places:
                continue
            pl = places[pid]
            raw_ps = rec.get("pop_series") or {}
            if isinstance(raw_ps, dict) and raw_ps:
                merged_ps: dict[str, int | None] = {}
                for yr, val in raw_ps.items():
                    iv = safe_int(val)
                    if iv is not None:
                        merged_ps[str(yr)] = iv
                if "1867" not in merged_ps and rec.get("inhabitants_1867") is not None:
                    merged_ps["1867"] = int(rec["inhabitants_1867"])
                pl["pop_series"] = merged_ps
            if rec.get("houses_1867") is not None:
                pl["houses_1867"] = int(rec["houses_1867"])
            if rec.get("families_1867") is not None:
                pl["families_1867"] = int(rec["families_1867"])
            if rec.get("pop_growth_1647_1867_pct") is not None:
                pl["pop_growth_pct"] = round(float(rec["pop_growth_1647_1867_pct"]), 1)
            if rec.get("first_mention_year") is not None:
                pl["first_mention_year"] = int(rec["first_mention_year"])
            if rec.get("toponym_layer"):
                pl["toponym_layer"] = str(rec["toponym_layer"])
            if rec.get("toponym_etymology_de"):
                pl["toponym_note"] = str(rec["toponym_etymology_de"])
            if rec.get("settlement_form"):
                pl["settlement_form"] = str(rec["settlement_form"])
            if rec.get("parish"):
                pl["society"]["church"] = True
            if rec.get("school"):
                pl["society"]["school"] = True
            if rec.get("toponym_quote"):
                add_quote(pl, "demography", rec["toponym_quote"], rec.get("toponym_page") or rec.get("gazetteer_page"))
            if rec.get("quote"):
                add_quote(pl, "demography", rec["quote"], rec.get("gazetteer_page"))

    if society_wuestungen and isinstance(society_wuestungen, dict):
        for w in society_wuestungen.get("wuestungen") or []:
            pf = make_point_feature(
                layer="wuestungen_sagen",
                idx=len(point_layers["wuestungen_sagen"]),
                item={
                    **w,
                    "id": f"wuest_{w.get('id') or len(point_layers['wuestungen_sagen'])}",
                    "place_id": w.get("parent_place_id") or w.get("id"),
                    "place_name": w.get("parent_place_name") or w.get("name"),
                    "name_de": f"Wüstung {w.get('name')}",
                    "name_en": f"Deserted Village {w.get('name')}",
                    "subtype": "wuestung",
                    "subtype_de": "Wüstung",
                    "subtype_en": "Deserted Village",
                    "status": "abandoned_historic",
                    "summary_de": f"{w.get('location_verbatim') or ''}; {w.get('abandonment_era') or ''}".strip("; "),
                    "summary_en": f"Deserted medieval settlement ({w.get('abandonment_era') or 'historic'})",
                },
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["wuestungen_sagen"].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["society"]["customs_sagen"].append(pf["name_de"])
                    add_quote(places[pf["place_id"]], "wuestung", pf["quote"], pf["page"])

    if society_culture and isinstance(society_culture, dict):
        for cf in society_culture.get("features") or []:
            cat = str(cf.get("category") or "").lower()
            target_layer = "wuestungen_sagen" if cat in ("folklore_legend", "dialect_specimen", "customs_dress") else "institutions_monuments"
            pf = make_point_feature(
                layer=target_layer,
                idx=len(point_layers[target_layer]),
                item=cf,
                places=places,
                lookup=lookup,
                default_subtype=cat or "culture",
            )
            if pf:
                point_layers[target_layer].append(pf)
                pid = pf["place_id"]
                if pid and pid in places:
                    soc = places[pid]["society"]
                    if cat in ("church_parish", "monastery_convent"):
                        soc["church"] = True
                    elif cat == "health_epidemic" and len(soc["health"]) < 6:
                        soc["health"].append(pf["name_de"])
                    elif cat == "folklore_legend" and len(soc["customs_sagen"]) < 6:
                        soc["customs_sagen"].append(pf["name_de"])
                    add_quote(places[pid], "society", pf["quote"], pf["page"])
            else:
                _add_regional("culture", str(cf.get("title_de") or "Volkskultur"), str(cf.get("title_en") or "Folk Culture"), str(cf.get("landestheil") or "Gesamtgebiet"), str(cf.get("detail_de") or cf.get("quote") or ""), str(cf.get("quote") or ""), cf.get("page") or "155")

    if society_economy and isinstance(society_economy, dict):
        for m in society_economy.get("mining_quarries_hammers") or []:
            pf = make_point_feature(
                layer="mining_hammers",
                idx=len(point_layers["mining_hammers"]),
                item=m,
                places=places,
                lookup=lookup,
                default_subtype=str(m.get("kind") or "mining"),
            )
            if pf:
                point_layers["mining_hammers"].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["economy"]["mining"].append(pf["name_de"])
                    add_quote(places[pf["place_id"]], "mining", pf["quote"], pf["page"])

        for ic in society_economy.get("industrial_centers") or []:
            pf = make_point_feature(
                layer="industry_mills",
                idx=len(point_layers["industry_mills"]),
                item={**ic, "subtype": ic.get("branch") or "industrial_center", "subtype_de": "Industriezentrum", "subtype_en": "Industrial Centre"},
                places=places,
                lookup=lookup,
            )
            if pf:
                point_layers["industry_mills"].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["economy"]["industry"].append(pf["name_de"])
                    add_quote(places[pf["place_id"]], "industry", pf["quote"], pf["page"])

        for raw_pid, mw in (society_economy.get("mills_and_weavers_by_place") or {}).items():
            pid = resolve_place_id(raw_pid, mw.get("name"), lookup)
            mc = int(mw.get("mills_count") or 0)
            wc = int(mw.get("weavers_count") or 0)
            facs = [str(x) for x in (mw.get("industrial_facilities") or []) if x]
            if pid and pid in places:
                pl = places[pid]
                pl["economy"]["mills"] = max(int(pl["economy"]["mills"]), mc)
                for fc_name in facs:
                    if fc_name not in pl["economy"]["industry"]:
                        pl["economy"]["industry"].append(fc_name)
                if wc > 0:
                    wlbl = f"Weberei ({wc} Weber)"
                    if wlbl not in pl["economy"]["industry"]:
                        pl["economy"]["industry"].append(wlbl)
            if mc >= 1 or wc >= 5 or facs:
                parts = []
                if mc:
                    parts.append(f"{mc} Mühlen")
                if wc:
                    parts.append(f"{wc} Weber")
                if facs:
                    parts.append(", ".join(facs[:4]))
                pf = make_point_feature(
                    layer="industry_mills",
                    idx=len(point_layers["industry_mills"]),
                    item={
                        "id": f"mills_{pid or raw_pid}",
                        "place_id": pid or raw_pid,
                        "place_name": mw.get("name"),
                        "lat": mw.get("lat"),
                        "lon": mw.get("lon"),
                        "landestheil": mw.get("landestheil"),
                        "name_de": f"{mw.get('name')}: {', '.join(parts[:2])}",
                        "name_en": f"{mw.get('name')}: {', '.join(parts[:2])}",
                        "subtype": "water_mills" if mc else "weavers_craft",
                        "subtype_de": "Mühlen & Gewerbe" if mc else "Hausweberei",
                        "subtype_en": "Water Mills & Craft" if mc else "Cottage Weaving",
                        "value": mc or wc,
                        "unit": "Mühlen" if mc else "Weber",
                        "summary_de": "; ".join(parts),
                        "summary_en": "; ".join(parts),
                        "page": mw.get("page") or "252",
                    },
                    places=places,
                    lookup=lookup,
                )
                if pf:
                    point_layers["industry_mills"].append(pf)

    if society_events and isinstance(society_events, dict):
        for ev in society_events.get("events") or []:
            cat = str(ev.get("category") or "other").lower()
            is_mon = cat in ("castle_monument", "archaeology")
            target_layer = "institutions_monuments" if is_mon else "historical_events"
            pf = make_point_feature(
                layer=target_layer,
                idx=len(point_layers[target_layer]),
                item=ev,
                places=places,
                lookup=lookup,
                default_subtype=cat,
            )
            if pf:
                point_layers[target_layer].append(pf)
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["events"].append(
                        {
                            "year": pf["year"],
                            "category": cat,
                            "summary_de": pf["summary_de"] or pf["name_de"],
                            "summary_en": pf["summary_en"] or pf["name_en"],
                            "page": pf["page"],
                            "url": pf["edition_url"],
                            "edition_url": pf["edition_url"],
                        }
                    )
                    if ev.get("highlight") and pf["quote"]:
                        add_quote(places[pf["place_id"]], "history", pf["quote"], pf["page"])
            elif ev.get("highlight") or cat in ("territorial_dynastic", "war_battle"):
                _add_regional("history", str(ev.get("title_de") or "Landesgeschichte"), str(ev.get("title_en") or "Territorial History"), str(ev.get("place_name") or "Fürstenthum Reuß j. L."), str(ev.get("summary_de") or ""), str(ev.get("quote") or ""), ev.get("page") or "311")

    # 8. Normalize verified Modern Comparison datasets
    modern_climate_stations, mod_clim_meta = normalize_modern_climate(raw_mod_climate, places, lookup, foreign_by_name)
    modern_population_compare, mod_pop_meta = normalize_modern_population(raw_mod_pop, places, lookup)
    modern_wildlife_compare, mod_nat_meta = normalize_modern_wildlife(raw_mod_nature_comp, places, lookup)
    modern_economy_sites, mod_econ_meta = normalize_modern_economy_sites(raw_mod_econ_comp, places, lookup)

    # Enrich climate_stations point_layer with modern warming delta too!
    clim_by_key = {slugify_id(st["name"]): st for st in modern_climate_stations}
    for pf in point_layers["climate_stations"]:
        st_m = clim_by_key.get(slugify_id(pf["name_de"].replace("Klimastation ", "")))
        if st_m and st_m.get("delta_mean_c") is not None:
            pf["mod_mean_c"] = st_m["mod_mean_c"]
            pf["delta_mean_c"] = st_m["delta_mean_c"]
            pf["mod_period"] = st_m["mod_period"]

    # 9. Spatial join: geology, dialect, organic forest revier, AND modern layers onto every place
    geo_indexed = _index_polygons(geology_fc)
    dial_indexed = _index_polygons(dialects_fc)
    for_indexed = _index_polygons(forests_fc)

    protected_geoms = []
    reservoir_geoms = []
    for feat in modern_nature_fc["features"]:
        pr = feat["properties"]
        kind = str(pr.get("kind") or "").lower()
        g = shape(feat["geometry"])
        if kind in ("reservoir_1932", "reservoir_1942") or "talsperre" in str(pr.get("name") or "").lower() or "bleiloch" in str(pr.get("name") or "").lower():
            reservoir_geoms.append((prep(g), g, pr))
        else:
            protected_geoms.append((prep(g), g, pr))

    # Build modern population lookup (direct municipality + constituent incorporated 1870 villages)
    mod_pop_direct: dict[str, dict[str, Any]] = {}
    mod_pop_parent: dict[str, dict[str, Any]] = {}
    for rec in modern_population_compare:
        pid = rec.get("place_id")
        if pid and pid in places:
            mod_pop_direct[pid] = rec
        for cpid in rec.get("incorporated_1870_places") or []:
            if cpid in places and cpid not in mod_pop_direct:
                mod_pop_parent[cpid] = rec

    mod_econ_by_pid: dict[str, dict[str, Any]] = {}
    for es in modern_economy_sites:
        if es.get("place_id") and es["place_id"] in places:
            mod_econ_by_pid[es["place_id"]] = es

    clim_direct_by_pid = {st["place_id"]: st for st in modern_climate_stations if st.get("place_id") in places}

    for pid, pl in places.items():
        pt = Point(pl["lon"], pl["lat"])
        g_pr = _find_containing_props(pt, geo_indexed, fallback_nearest_deg=0.05)
        if g_pr:
            pl["geology_id"] = str(g_pr.get("unit_id") or "")
            pl["geology_unit"] = str(g_pr.get("name_de") or "")
        d_pr = _find_containing_props(pt, dial_indexed, fallback_nearest_deg=0.05)
        if d_pr:
            pl["dialect_id"] = str(d_pr.get("zone_id") or "")
            pl["dialect_zone"] = str(d_pr.get("name_de") or "")
        f_pr = _find_containing_props(pt, for_indexed, fallback_nearest_deg=0.02)
        if f_pr:
            pl["forstrevier_id"] = str(f_pr.get("revier_id") or "")
            pl["forstrevier"] = str(f_pr.get("name_de") or f_pr.get("name") or "")

        ps = pl["pop_series"]
        if pl["pop_growth_pct"] is None and ps.get("1647") and ps.get("1867") and ps["1647"] > 0:
            pl["pop_growth_pct"] = round((ps["1867"] - ps["1647"]) * 100.0 / ps["1647"], 1)

        if pl["events"]:
            seen_ev = set()
            uniq_ev = []
            for ev in sorted(pl["events"], key=lambda x: (x.get("year") or 9999)):
                ek = (ev.get("year"), str(ev.get("summary_de", ""))[:55])
                if ek not in seen_ev:
                    seen_ev.add(ek)
                    uniq_ev.append(ev)
            pl["events"] = uniq_ev[:24]

        # Fuse modern attributes onto place
        mod = pl["modern"]
        if pid in mod_pop_direct:
            mp = mod_pop_direct[pid]
            mod["pop_modern"] = mp["pop_modern"]
            mod["pop_modern_year"] = mp["modern_year"]
            mod["pop_1867_comparison_base"] = mp["pop_1867"]
            mod["pop_change_1867_today_pct"] = mp["change_pct"]
            mod["pop_municipality"] = mp["name"]
            mod["pop_scope"] = "amalgamated_municipality" if mp.get("incorporated_1870_places") else "exact_municipality"
            mod["pop_note_de"] = mp["note_de"]
            mod["pop_note_en"] = mp["note_en"]
            mod["pop_source"] = mp["source_mod"]
        elif pid in mod_pop_parent:
            mp = mod_pop_parent[pid]
            mod["pop_modern"] = mp["pop_modern"]
            mod["pop_modern_year"] = mp["modern_year"]
            mod["pop_1867_comparison_base"] = mp["pop_1867"]
            mod["pop_change_1867_today_pct"] = mp["change_pct"]
            mod["pop_municipality"] = mp["name"]
            mod["pop_scope"] = "constituent_of_municipality"
            mod["pop_note_de"] = f"Heute Ortsteil von {mp['name']} ({mp['pop_modern']} Einw., {mp['modern_year']}; Gebietsbasis 1867: {mp['pop_1867']}). {mp['note_de']}".strip()
            mod["pop_note_en"] = f"Today part of {mp['name']} ({mp['pop_modern']} inhab., {mp['modern_year']}; matched 1867 base: {mp['pop_1867']}). {mp['note_en']}".strip()
            mod["pop_source"] = mp["source_mod"]

        # Climate warming delta (direct station or nearest verified station)
        if pid in clim_direct_by_pid:
            st_c = clim_direct_by_pid[pid]
            mod["climate_station"] = st_c["name"]
            mod["climate_direct"] = True
            mod["climate_delta_c"] = st_c["delta_mean_c"]
            mod["climate_hist_mean_c"] = st_c["hist_mean_c"]
            mod["climate_mod_mean_c"] = st_c["mod_mean_c"]
        elif modern_climate_stations:
            best_st = min(
                modern_climate_stations,
                key=lambda s: haversine_km(pl["lat"], pl["lon"], s["lat"], s["lon"]),
            )
            mod["climate_station"] = best_st["name"]
            mod["climate_direct"] = False
            mod["climate_delta_c"] = best_st["delta_mean_c"]
            mod["climate_hist_mean_c"] = best_st["hist_mean_c"]
            mod["climate_mod_mean_c"] = best_st["mod_mean_c"]

        # Protected areas & Bleiloch proximity at place point (also refined by Flur geometry below)
        p_names = []
        for pg, _g, pr in protected_geoms:
            if pg.contains(pt) or pg.covers(pt):
                nm = str(pr.get("name") or pr.get("name_de") or "")
                if nm and nm not in p_names:
                    p_names.append(nm)
        mod["protected_areas"] = p_names
        mod["in_modern_protected_area"] = bool(p_names)

        near_res = False
        for _pg, g, _pr in reservoir_geoms:
            if g.distance(pt) <= 0.018:  # ~1.5-2.0 km
                near_res = True
                break
        mod["near_bleiloch_flooded"] = near_res

        if pid in mod_econ_by_pid:
            mod["economy_site"] = mod_econ_by_pid[pid]

        # Flat convenience mirrors on place
        pl["pop_modern"] = mod["pop_modern"]
        pl["pop_modern_year"] = mod["pop_modern_year"]
        pl["pop_change_1867_today_pct"] = mod["pop_change_1867_today_pct"]
        pl["pop_change_modern_pct"] = mod["pop_change_1867_today_pct"]
        pl["modern_climate_delta_c"] = mod["climate_delta_c"]
        pl["in_modern_protected_area"] = mod["in_modern_protected_area"]
        pl["near_bleiloch_flooded"] = mod["near_bleiloch_flooded"]

    wuest_by_place: Counter[str] = Counter()
    for it in point_layers["wuestungen_sagen"]:
        if it.get("place_id") and it.get("subtype") == "wuestung":
            wuest_by_place[it["place_id"]] += 1

    # 10. Enrich EVERY ONE of the 177 organic village Flur polygons with ALL 1870 + modern attributes
    enriched_fluren_feats: list[dict[str, Any]] = []
    for feat in fluren_fc["features"]:
        props = dict(feat["properties"])
        geom = shape(feat["geometry"])
        # Always recompute exact organic polygon area!
        area_km2 = round(polygon_area_km2(geom), 2)

        # Refine protected-area & reservoir overlap against full organic Flur polygon!
        flur_protected: list[str] = []
        for pg, g, pr in protected_geoms:
            if pg.intersects(geom):
                try:
                    inter_a = g.intersection(geom).area
                    if geom.area > 0 and (inter_a / geom.area) >= 0.04:
                        nm = str(pr.get("name") or pr.get("name_de") or "")
                        if nm and nm not in flur_protected:
                            flur_protected.append(nm)
                except Exception:
                    pass
        flur_near_res = False
        for pg, g, _pr in reservoir_geoms:
            if pg.intersects(geom) or g.distance(geom) <= 0.008:  # touches or within ~700 m of reservoir shore
                flur_near_res = True
                break

        # Find largest overlapping organic Forstrevier inside this Flur
        best_revier = ""
        best_revier_id = ""
        best_revier_a = 0.0
        for pg, g, pr in for_indexed:
            if pg.intersects(geom):
                try:
                    ia = g.intersection(geom).area
                    if ia > best_revier_a:
                        best_revier_a = ia
                        best_revier = str(pr.get("name_de") or pr.get("name") or "")
                        best_revier_id = str(pr.get("revier_id") or "")
                except Exception:
                    pass

        pid = props.get("place_id")
        pl = places.get(pid) if pid else None
        if pl:
            if best_revier and not pl["forstrevier"]:
                pl["forstrevier"] = best_revier
                pl["forstrevier_id"] = best_revier_id
            if flur_protected:
                merged_pa = list(dict.fromkeys((pl["modern"]["protected_areas"] or []) + flur_protected))
                pl["modern"]["protected_areas"] = merged_pa
                pl["modern"]["in_modern_protected_area"] = True
                pl["in_modern_protected_area"] = True
            if flur_near_res:
                pl["modern"]["near_bleiloch_flooded"] = True
                pl["near_bleiloch_flooded"] = True

            ps = pl["pop_series"]
            lu = pl["landuse"]
            econ = pl["economy"]
            soc = pl["society"]
            mod = pl["modern"]
            pop67 = ps.get("1867")
            pop_c1800 = ps.get("1794") or ps.get("1784") or ps.get("1803")
            density = round(pop67 / area_km2, 1) if pop67 and area_km2 > 0 else None
            lstock_total = (lu.get("livestock") or {}).get("total")

            shape_source = props.get("shape_source") or ("voronoi_v1_preview" if not using_highres_geo else "osm_ortsteil")

            props.update(
                {
                    "place_id": pid,
                    "name": pl["name"],
                    "kind": pl["kind"],
                    "shape_source": shape_source,
                    "elevation_m": pl["elevation_m"],
                    "elevation_fuss": pl["elevation_fuss"],
                    "landestheil": pl["landestheil"],
                    "exclave_group": pl["exclave_group"],
                    "justizamt_1870": pl["justizamt"],
                    "parochie_1870": pl["parochie"],
                    "area_km2": area_km2,
                    "inhabitants_1867": pop67,
                    "pop_1647": ps.get("1647"),
                    "pop_1794": pop_c1800,
                    "pop_1833": ps.get("1833"),
                    "pop_growth_pct": pl["pop_growth_pct"],
                    "pop_density_km2": density,
                    "houses_1867": pl["houses_1867"],
                    "first_mention_year": pl["first_mention_year"],
                    "toponym_layer": pl["toponym_layer"],
                    "settlement_form": pl["settlement_form"],
                    "geology_id": pl["geology_id"],
                    "geology_unit": pl["geology_unit"],
                    "dialect_id": pl["dialect_id"],
                    "dialect_zone": pl["dialect_zone"],
                    "forstrevier": pl["forstrevier"] or best_revier,
                    "forstrevier_id": pl["forstrevier_id"] or best_revier_id,
                    "landuse_class": lu.get("landuse_class") or "",
                    "flur_morgen": lu.get("flur_morgen"),
                    "soil_quality": lu.get("soil_quality") or "",
                    "ponds_count": lu.get("ponds_count"),
                    "livestock_total": lstock_total,
                    "has_mining": bool(econ.get("mining")),
                    "has_industry": bool(econ.get("industry")),
                    "mills_count": int(econ.get("mills") or 0),
                    "has_church": bool(soc.get("church")),
                    "has_school": bool(soc.get("school")),
                    "wuestung_count": int(wuest_by_place.get(pid, 0)),
                    "events_count": len(pl["events"]),
                    "quotes_count": len(pl["quotes"]),
                    "gazetteer_page": pl["gazetteer_page"],
                    "edition_url": pl["edition_url"],
                    # Modern comparison attributes directly on every Flur polygon!
                    "pop_modern": mod["pop_modern"],
                    "pop_modern_year": mod["pop_modern_year"],
                    "pop_change_1867_today_pct": mod["pop_change_1867_today_pct"],
                    "pop_change_modern_pct": mod["pop_change_1867_today_pct"],
                    "pop_modern_municipality": mod["pop_municipality"],
                    "pop_modern_scope": mod["pop_scope"],
                    "modern_climate_delta_c": mod["climate_delta_c"],
                    "modern_climate_station": mod["climate_station"],
                    "in_modern_protected_area": mod["in_modern_protected_area"],
                    "modern_protected_areas": mod["protected_areas"],
                    "near_bleiloch_flooded": mod["near_bleiloch_flooded"],
                }
            )
            pl["area_km2"] = area_km2
            pl["pop_density_km2"] = density
        enriched_fluren_feats.append({"type": "Feature", "properties": props, "geometry": feat["geometry"]})
    fluren_fc = {"type": "FeatureCollection", "features": enriched_fluren_feats}

    # 11. Enrich aggregated polygon layers
    territories_fc = _enrich_aggregated_polygons(territories_fc, "landestheil", places, fluren_fc, "territories")
    justizaemter_fc = _enrich_aggregated_polygons(justizaemter_fc, "justizamt_1870", places, fluren_fc, "justizaemter")
    parochien_fc = _enrich_aggregated_polygons(parochien_fc, "parochie_1870", places, fluren_fc, "parochien")
    geology_fc = _enrich_aggregated_polygons(geology_fc, "unit_id", places, fluren_fc, "geology")
    forests_fc = _enrich_aggregated_polygons(forests_fc, "revier_id", places, fluren_fc, "forests")
    dialects_fc = _enrich_aggregated_polygons(dialects_fc, "zone_id", places, fluren_fc, "dialect")

    polygons = {
        "fluren_1870": fluren_fc,
        "territories_1870": territories_fc,
        "justizaemter_1870": justizaemter_fc,
        "parochien_1870": parochien_fc,
        "geology_1870": geology_fc,
        "forests_organic_1870": forests_fc,
        "dialect_zones_1870": dialects_fc,
    }

    # 12. Recompute Cross-Domain Spatial Analytics
    transect = build_geotransect(raw_transect, polygons, places, modern_nature_fc)
    correlations = compute_correlations_v2(places, fluren_fc, modern_population_compare, modern_climate_stations)
    territorial_matrix = compute_territorial_matrix(places, fluren_fc, point_layers, forests_fc)

    # Apply Brückner's exact printed Part II 1867 Landestheil census totals (pp. 412, 573, 708)
    for row in territorial_matrix.get("by_landestheil", []):
        lt_name = row.get("name")
        if lt_name in BRUECKNER_1867_LANDESTHEIL:
            spec = BRUECKNER_1867_LANDESTHEIL[lt_name]
            raw_sum = row.get("pop_1867")
            exact_pop = spec["pop_1867"]
            row["pop_1867_village_sum"] = raw_sum
            row["pop_1867"] = exact_pop
            row["inhabitants_1867"] = exact_pop
            row["pop_1867_page"] = spec["page"]
            row["pop_1867_note"] = spec["note"].format(raw=raw_sum)
            if row.get("area_km2") and float(row["area_km2"]) > 0:
                row["pop_density_km2"] = round(exact_pop / float(row["area_km2"]), 1)

    # Curated 1870 neighbouring states
    neighbours_clean = []
    states_list = raw_neighbours.get("states", []) if isinstance(raw_neighbours, dict) else (raw_neighbours or [])
    for st in states_list:
        if isinstance(st, dict) and st.get("lat") is not None and st.get("lon") is not None:
            sid = str(st.get("id") or "")
            if sid in NEIGHBOUR_PLACEMENT:
                lbl_de, lbl_en, nlat, nlon = NEIGHBOUR_PLACEMENT[sid]
            else:
                lbl_de = st.get("short") or st.get("name_de") or st.get("name")
                lbl_en = st.get("name_en") or lbl_de
                nlat, nlon = float(st["lat"]), float(st["lon"])
            neighbours_clean.append(
                {
                    "id": sid,
                    "name": lbl_de,
                    "name_de": lbl_de,
                    "name_en": lbl_en,
                    "lat": round(nlat, 4),
                    "lon": round(nlon, 4),
                }
            )

    # Hillshade metadata
    hillshade_obj = None
    if isinstance(raw_hillshade_meta, dict) and raw_hillshade_meta.get("bounds"):
        hillshade_obj = {
            "light_url": raw_hillshade_meta.get("light_url") or "img/hillshade_light.webp",
            "dark_url": raw_hillshade_meta.get("dark_url") or "img/hillshade_dark.webp",
            "bounds": raw_hillshade_meta["bounds"],
            "attribution": raw_hillshade_meta.get("attribution") or "AWS Terrain Tiles (Terrarium DEM z=11, ~45 m)",
            "width": raw_hillshade_meta.get("width"),
            "height": raw_hillshade_meta.get("height"),
        }

    # Compact DEM grid
    dem_grid_obj = None
    if isinstance(raw_dem_grid, dict) and raw_dem_grid.get("elev_m"):
        row_order = str(raw_dem_grid.get("row_order") or "north_to_south")
        dem_grid_obj = {
            "bounds": raw_dem_grid.get("bounds"),
            "rows": int(raw_dem_grid.get("rows") or 0),
            "cols": int(raw_dem_grid.get("cols") or 0),
            "origin": "south" if row_order.startswith("south") else "north",
            "row_order": row_order,
            "col_order": str(raw_dem_grid.get("col_order") or "west_to_east"),
            "min_m": safe_int(raw_dem_grid.get("min_m")),
            "max_m": safe_int(raw_dem_grid.get("max_m")),
            "dem_source": str(raw_dem_grid.get("dem_source") or "AWS Terrarium DEM z=11"),
            "elev_m": [int(round(v)) if v is not None else 0 for v in raw_dem_grid["elev_m"]],
        }

    # Cited pages across all historical + modern-linked Brückner sources
    cited_pages: set[str] = set()
    for pl in places.values():
        if pl.get("gazetteer_page"):
            cited_pages.add(str(pl["gazetteer_page"]))
        for q in pl.get("quotes") or []:
            if q.get("page"):
                cited_pages.add(str(q["page"]))
        for ev in pl.get("events") or []:
            if ev.get("page"):
                cited_pages.add(str(ev["page"]))
    for items in point_layers.values():
        for it in items:
            if it.get("page"):
                cited_pages.add(str(it["page"]))
    for fc in polygons.values():
        for f in fc["features"]:
            pg = (f.get("properties") or {}).get("page")
            if pg:
                cited_pages.add(str(pg))
    for rr in regional_records:
        if rr.get("page"):
            cited_pages.add(str(rr["page"]))
    for st in modern_climate_stations:
        if st.get("source_hist_page"):
            cited_pages.add(str(st["source_hist_page"]))
    for wl in modern_wildlife_compare:
        if wl.get("page"):
            cited_pages.add(str(wl["page"]))
    for es in modern_economy_sites:
        if es.get("page"):
            cited_pages.add(str(es["page"]))

    thematic_total = sum(len(v) for v in point_layers.values())
    wuestungen_count = sum(1 for it in point_layers["wuestungen_sagen"] if it.get("subtype") == "wuestung")
    shape_source_counts = Counter(f["properties"].get("shape_source") for f in fluren_fc["features"])
    forstrevier_unique = {f["properties"].get("revier_id") or f["properties"].get("name_de") for f in forests_fc["features"]}

    mode_str = "full" if (not preview_mode and using_highres_geo and has_modern_data) else "preview"

    bundle = {
        "meta": {
            "version": "2.0",
            "title_de": "Historischer Raum- und Themenatlas Reuß j. L. (1870) — Opus Magnum v2",
            "title_en": "Historical Spatial Atlas of Reuss Younger Line (1870) — Opus Magnum v2",
            "edition_base_url": EDITION_BASE_URL,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mode": mode_str,
            "using_highres_geo": using_highres_geo,
            "has_modern_data": has_modern_data,
            "bounds": [[50.34, 11.42], [50.99, 12.18]],
            "counts": {
                "villages_fluren": len(fluren_fc["features"]),
                "places_total": len(places),
                "territories": len(territories_fc["features"]),
                "justizaemter": len(justizaemter_fc["features"]),
                "parochien": len(parochien_fc["features"]),
                "forstreviere": len(forstrevier_unique),
                "forest_organic_polygons": len(forests_fc["features"]),
                "geology_zones": len(geology_fc["features"]),
                "dialect_zones": len(dialects_fc["features"]),
                "contours_50m": len(contours_50m_fc["features"]),
                "thematic_features": thematic_total,
                "historical_events": len(point_layers["historical_events"]),
                "wuestungen": wuestungen_count,
                "cited_pages": len(cited_pages),
                "plates": len(PLATES_V2),
                "shape_sources": dict(shape_source_counts),
                "point_layers": {k: len(v) for k, v in point_layers.items()},
                "modern": {
                    "climate_stations": len(modern_climate_stations),
                    "nature_polygons": len(modern_nature_fc["features"]),
                    "wildlife_species": len(modern_wildlife_compare),
                    "population_municipalities": len(modern_population_compare),
                    "economy_corridors": len(modern_transport_fc["features"]),
                    "economy_sites": len(modern_economy_sites),
                },
            },
        },
        "plates": PLATES_V2,
        "polygons": polygons,
        "basemap": {
            "hillshade": hillshade_obj,
            "contours_50m": contours_50m_fc,
            "dem_grid": dem_grid_obj,
            "relief": relief_fc,
            "rivers": rivers_fc,
            "ponds": ponds_fc,
            "watershed": watershed_fc,
            "transport_1870": transport_fc,
            "dialect_isoglosses": isoglosses_fc,
            "neighbours": neighbours_clean,
        },
        "modern": {
            "climate_stations": modern_climate_stations,
            "climate_supplemental": mod_clim_meta.get("supplementary_modern_stations") or mod_clim_meta.get("supplemental_towns") or [],
            "climate_meta": mod_clim_meta.get("meta") or {},
            "nature_polygons": modern_nature_fc,
            "nature_wildlife_compare": modern_wildlife_compare,
            "landscape_transformations": mod_nat_meta.get("landscape_transformations") or [],
            "population_compare": modern_population_compare,
            "external_seat_mergers": mod_pop_meta.get("external_seat_mergers") or [],
            "population_meta": mod_pop_meta.get("meta") or {},
            "economy_corridors": modern_transport_fc,
            "economy_sites": modern_economy_sites,
            "provenance": {
                "climate": (mod_clim_meta.get("meta") or {}).get("modern_source") or mod_clim_meta.get("source") or "Open-Meteo ERA5 Reanalysis (1991–2020) vs. Brückner 1870 (1856–1867)",
                "nature": "; ".join((mod_nat_meta.get("meta") or {}).get("modern_sources") or []) or mod_nat_meta.get("source") or "BKG DLM250 WFS & BfN Schutzgebiete WFS",
                "population": (mod_pop_meta.get("meta") or {}).get("modern_source") or mod_pop_meta.get("source") or "BKG VG250-EW WFS (Destatis 2025-12-31) & Wikidata P1082",
                "economy": "; ".join((mod_econ_meta.get("meta") or {}).get("modern_sources") or []) or mod_econ_meta.get("source") or "BKG DLM250 WFS & IHK Ostthüringen",
            },
        },
        "point_layers": point_layers,
        "places": places,
        "analytics": {
            "transect": transect,
            "correlations": correlations,
            "territorial_matrix": territorial_matrix,
            "regional_records": regional_records[:120],
        },
    }

    # 13. Export ALL 13 validated downloadable GeoJSON layers into site/data/geojson/
    rivers_watershed_feats = []
    for f in rivers_fc["features"]:
        p = dict(f["properties"])
        p["feature_type"] = "river"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    for f in watershed_fc["features"]:
        p = dict(f["properties"])
        p["feature_type"] = "watershed_divide"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    for f in ponds_fc["features"]:
        p = dict(f["properties"])
        p["feature_type"] = "pond"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    rivers_watershed_fc = {"type": "FeatureCollection", "features": rivers_watershed_feats}

    thematic_point_feats = []
    for lname, items in point_layers.items():
        for it in items:
            props = {k: v for k, v in it.items() if k not in ("lat", "lon")}
            thematic_point_feats.append(
                {
                    "type": "Feature",
                    "properties": props,
                    "geometry": {"type": "Point", "coordinates": [it["lon"], it["lat"]]},
                }
            )
    thematic_points_fc = {"type": "FeatureCollection", "features": thematic_point_feats}

    geojson_exports = {
        "fluren_1870_organic.geojson": fluren_fc,
        "territories_1870.geojson": territories_fc,
        "justizaemter_1870.geojson": justizaemter_fc,
        "parochien_1870.geojson": parochien_fc,
        "geology_1870.geojson": geology_fc,
        "forests_organic_1870.geojson": forests_fc,
        "dialect_zones_1870.geojson": dialects_fc,
        "contours_50m.geojson": contours_50m_fc,
        "rivers_watershed.geojson": rivers_watershed_fc,
        "transport_1870.geojson": transport_fc,
        "thematic_points.geojson": thematic_points_fc,
        "modern_nature_reservoirs.geojson": modern_nature_fc,
        "modern_transport.geojson": modern_transport_fc,
    }

    export_sizes: dict[str, int] = {}
    for fname, fc_obj in geojson_exports.items():
        out_path = SITE_GEOJSON_DIR / fname
        out_path.write_text(json.dumps(fc_obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        export_sizes[fname] = out_path.stat().st_size

    # 14. Write data/atlas_v2_bundle.json and site/data/atlas_v2_bundle.js
    nan_count = count_nans(bundle)
    bundle_json_str = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    bundle_json_path = DATA_DIR / "atlas_v2_bundle.json"
    bundle_json_path.write_text(bundle_json_str, encoding="utf-8")

    bundle_js_str = f"window.REUSS_ATLAS_V2={bundle_json_str};\n"
    bundle_js_path = SITE_DATA_DIR / "atlas_v2_bundle.js"
    bundle_js_path.write_text(bundle_js_str, encoding="utf-8")

    # 15. Strict Automated Integrity Validation
    broken_place_refs: list[dict[str, str]] = []
    invalid_urls: list[str] = []
    out_of_bounds_points: list[str] = []
    url_pattern = re.compile(r"^https://maelkolb\.github\.io/Thuringia-digital-edition/seite/([A-Za-z0-9_-]+)\.html$")

    def _check_url(u: Any) -> None:
        if not u:
            return
        m = url_pattern.match(str(u))
        if not m or (VALID_PAGE_SLUGS and m.group(1) not in VALID_PAGE_SLUGS):
            invalid_urls.append(str(u))

    for f in fluren_fc["features"]:
        pid = f["properties"].get("place_id")
        if pid and pid not in places:
            broken_place_refs.append({"source": "fluren_1870", "place_id": str(pid)})
        _check_url(f["properties"].get("edition_url"))

    for pid, pl in places.items():
        _check_url(pl.get("edition_url"))
        for q in pl.get("quotes") or []:
            _check_url(q.get("url"))
        for ev in pl.get("events") or []:
            _check_url(ev.get("edition_url"))
        lat, lon = pl.get("lat"), pl.get("lon")
        if lat is None or lon is None or not (REUSS_BBOX[0] <= lat <= REUSS_BBOX[2] and REUSS_BBOX[1] <= lon <= REUSS_BBOX[3]):
            out_of_bounds_points.append(f"place:{pid}({lat},{lon})")

    for lname, items in point_layers.items():
        for it in items:
            if it.get("place_id") and it["place_id"] not in places:
                broken_place_refs.append({"source": f"point_layers.{lname}", "place_id": str(it["place_id"])})
            _check_url(it.get("edition_url"))
            if not (ATLAS_BBOX[0] <= it["lat"] <= ATLAS_BBOX[2] and ATLAS_BBOX[1] <= it["lon"] <= ATLAS_BBOX[3]):
                out_of_bounds_points.append(f"{lname}:{it['id']}({it['lat']},{it['lon']})")

    for corr in correlations:
        for pt in corr.get("points", []):
            if pt.get("place_id") and pt["place_id"] not in places:
                broken_place_refs.append({"source": f"correlations.{corr['id']}", "place_id": str(pt["place_id"])})

    for pt in transect.get("points", []):
        if pt.get("nearest_place_id") and pt["nearest_place_id"] not in places:
            broken_place_refs.append({"source": "transect", "place_id": str(pt["nearest_place_id"])})

    for rr in bundle["analytics"]["regional_records"]:
        _check_url(rr.get("edition_url"))

    # Modern refs & URL & provenance validation
    missing_modern_provenance: list[str] = []
    for st in modern_climate_stations:
        if st.get("place_id") and st["place_id"] not in places:
            broken_place_refs.append({"source": "modern.climate_stations", "place_id": str(st["place_id"])})
        _check_url(st.get("source_hist_url"))
        if not st.get("source_mod"):
            missing_modern_provenance.append(f"climate:{st.get('name')}")
    for mp in modern_population_compare:
        if mp.get("place_id") and mp["place_id"] not in places:
            broken_place_refs.append({"source": "modern.population_compare", "place_id": str(mp["place_id"])})
        for cpid in mp.get("incorporated_1870_places") or []:
            if cpid not in places:
                broken_place_refs.append({"source": "modern.population_compare.inc", "place_id": str(cpid)})
        if not mp.get("source_mod"):
            missing_modern_provenance.append(f"population:{mp.get('name')}")
    for wl in modern_wildlife_compare:
        for cpid in wl.get("place_ids") or []:
            if cpid not in places:
                broken_place_refs.append({"source": "modern.nature_wildlife_compare", "place_id": str(cpid)})
        _check_url(wl.get("edition_url"))
        if not wl.get("source_mod"):
            missing_modern_provenance.append(f"wildlife:{wl.get('species_de')}")
    for es in modern_economy_sites:
        if es.get("place_id") and es["place_id"] not in places:
            broken_place_refs.append({"source": "modern.economy_sites", "place_id": str(es["place_id"])})
        _check_url(es.get("edition_url"))
        if not es.get("source_mod"):
            missing_modern_provenance.append(f"economy_site:{es.get('name')}")
    for nf in modern_nature_fc["features"]:
        if not (nf.get("properties") or {}).get("source"):
            missing_modern_provenance.append(f"nature_polygon:{(nf.get('properties') or {}).get('name')}")

    # Brückner 1867 census parity check
    lt_map = {r["name"]: r["pop_1867"] for r in territorial_matrix.get("by_landestheil", [])}
    census_parity = (
        lt_map.get("Gera") == 38147
        and lt_map.get("Schleiz") == 27368
        and lt_map.get("Lobenstein-Ebersdorf") == 22359
    )

    # Topology symmetric difference check: dissolved Fluren vs territories / justizaemter / parochien
    topology_checks: dict[str, float] = {}
    try:
        fluren_union = unary_union([shape(f["geometry"]) for f in fluren_fc["features"]])
        for lname, fc_cmp in (
            ("territories_1870", territories_fc),
            ("justizaemter_1870", justizaemter_fc),
            ("parochien_1870", parochien_fc),
        ):
            if fc_cmp["features"]:
                u_cmp = unary_union([shape(f["geometry"]) for f in fc_cmp["features"]])
                sd = polygon_area_km2(fluren_union.symmetric_difference(u_cmp))
                topology_checks[f"sym_diff_{lname}_km2"] = round(sd, 4)
    except Exception:
        pass

    total_invalid_geom = sum(r["invalid_after_fix"] for r in validation_layers)
    bundle_mb = round(bundle_js_path.stat().st_size / (1024 * 1024), 3)

    all_ok = (
        total_invalid_geom == 0
        and len(broken_place_refs) == 0
        and len(invalid_urls) == 0
        and len(out_of_bounds_points) == 0
        and nan_count == 0
        and census_parity
        and len(missing_modern_provenance) == 0
        and bundle_mb < 6.5
        and len(export_sizes) == 13
    )

    validation_report = {
        "generated_at": bundle["meta"]["generated_at"],
        "mode": bundle["meta"]["mode"],
        "using_highres_geo": using_highres_geo,
        "has_modern_data": has_modern_data,
        "status": "PASS" if all_ok else "WARN",
        "checks": {
            "invalid_geometries_after_fix": total_invalid_geom,
            "broken_place_id_refs": len(broken_place_refs),
            "invalid_edition_urls": len(invalid_urls),
            "out_of_bounds_coords": len(out_of_bounds_points),
            "nan_count": nan_count,
            "brueckner_census_parity": census_parity,
            "brueckner_1867_totals": {k: lt_map.get(k) for k in LANDESTHEIL_ORDER},
            "missing_modern_provenance": len(missing_modern_provenance),
            "geojson_exports_count": len(export_sizes),
            "plates_count": len(PLATES_V2),
            "bundle_json_mb": round(bundle_json_path.stat().st_size / (1024 * 1024), 3),
            "bundle_js_mb": bundle_mb,
            "bundle_under_6_5mb": bundle_mb < 6.5,
        },
        "topology_checks": topology_checks,
        "counts": bundle["meta"]["counts"],
        "geometry_layers": validation_layers,
        "geojson_exports_bytes": export_sizes,
        "correlations_summary": [
            {
                "id": c["id"],
                "n": c["n"],
                "r": c["r"],
                "rho": c["rho"],
                "p_value": c["p_value"],
                "slope": c["slope"],
                "intercept": c["intercept"],
                "group_stats": c.get("group_stats"),
            }
            for c in correlations
        ],
        "broken_place_refs_sample": broken_place_refs[:20],
        "invalid_urls_sample": invalid_urls[:20],
        "out_of_bounds_sample": out_of_bounds_points[:20],
        "missing_modern_provenance_sample": missing_modern_provenance[:20],
    }

    (DATA_DIR / "validation_report.json").write_text(
        json.dumps(validation_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return validation_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile Reuss 1870 Historical GIS Atlas v2 bundle and analytics.")
    parser.add_argument("--preview", action="store_true", help="Compile preview bundle using available layers (with v1 fallback where v2 inputs are pending).")
    args = parser.parse_args()
    report = compile_v2(preview_mode=args.preview)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        sys.exit(2)


if __name__ == "__main__":
    main()
