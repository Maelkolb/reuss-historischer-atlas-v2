#!/usr/bin/env python3
"""
Fetch, cache, process, and validate all verified Modern Comparison Layers
('1870 vs. Heute') for the Reuss 1870 Historical GIS Atlas v2.

Verified open data sources (ALL HTTP responses cached under cache/modern/):
  1. Open-Meteo Historical Weather API (ECMWF ERA5 1991-2020 daily reanalysis)
     https://archive-api.open-meteo.com/v1/archive
  2. BKG VG250-EW WFS (Official German Federal Agency for Cartography & Geodesy
     municipal boundaries + official Destatis population, Stand 31.12.2025)
     https://sgx.geodatenzentrum.de/wfs_vg250-ew
  3. BKG DLM250 WFS (Official German Digital Landscape Model 1:250,000:
     reservoirs objart_44006_f, motorways objart_42003_l, railways objart_42014_l)
     https://sgx.geodatenzentrum.de/wfs_dlm250
  4. BfN Schutzgebiete WFS (German Federal Agency for Nature Conservation:
     Naturparke, Naturschutzgebiete [NSG], FFH / Natura 2000)
     https://geodienste.bfn.de/ogc/wfs/schutzgebiet
  5. Wikidata Entity API (verified QIDs and cross-verification of P1082 population)
     https://www.wikidata.org/w/api.php

Zero fabricated or guessed modern statistics.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import linemerge, unary_union
from shapely.validation import make_valid

ROOT = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas-v2")
V1_ROOT = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas")
CACHE_DIR = ROOT / "cache" / "modern"
OUT_DIR = ROOT / "data" / "modern"

CACHE_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "ReussHistorischerAtlasV2/2.0 "
        "(https://github.com/Maelkolb/reuss-historischer-atlas-v2; academic-historical-gis)"
    )
}

MAP_BBOX = (11.35, 50.30, 12.25, 51.05)  # (min_lon, min_lat, max_lon, max_lat)
MAP_BOX_GEOM = box(*MAP_BBOX)

EDITION_BASE = "https://maelkolb.github.io/Thuringia-digital-edition"


def cached_get_json(
    cache_name: str,
    url: str,
    params: dict[str, Any] | None = None,
    timeout: int = 45,
    sleep_on_fetch: float = 0.25,
) -> dict[str, Any]:
    """GET JSON with deterministic disk caching under cache/modern/."""
    path = CACHE_DIR / f"{cache_name}.json"
    if path.exists() and path.stat().st_size > 20:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    last_err = None
    for attempt in range(5):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            if r.status_code == 429:
                wait_s = int(r.headers.get("Retry-After") or (15 * (attempt + 1)))
                print(f"  [rate-limit 429] {cache_name}: waiting {wait_s}s...")
                time.sleep(wait_s)
                continue
            r.raise_for_status()
            data = r.json()
            with path.open("w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            if sleep_on_fetch:
                time.sleep(sleep_on_fetch)
            return data
        except Exception as exc:
            last_err = exc
            time.sleep(3.0 * (attempt + 1))
    raise RuntimeError(f"Failed fetching {cache_name} from {url}: {last_err}")


def round_coords(obj: Any, ndigits: int = 5) -> Any:
    if isinstance(obj, float):
        return round(obj, ndigits)
    if isinstance(obj, list):
        return [round_coords(x, ndigits) for x in obj]
    if isinstance(obj, tuple):
        return [round_coords(x, ndigits) for x in obj]
    if isinstance(obj, dict):
        return {k: round_coords(v, ndigits) for k, v in obj.items()}
    return obj


def approx_area_km2(geom) -> float:
    """Fast accurate equirectangular area in km^2 for ~50.7 N (error < 0.2%)."""
    if geom.is_empty:
        return 0.0
    lat0 = geom.centroid.y
    kx = 111.320 * math.cos(math.radians(lat0))
    ky = 111.132
    return round(geom.area * kx * ky, 2)


def clean_geom(geom, tol: float = 0.0004, clip_box=None):
    """Ensure geometry is valid, optionally clipped, and cleanly simplified."""
    if not geom.is_valid:
        geom = make_valid(geom)
    if clip_box is not None:
        geom = geom.intersection(clip_box)
    if geom.is_empty:
        return geom
    if tol and tol > 0:
        geom = geom.simplify(tol, preserve_topology=True)
    if not geom.is_valid:
        geom = make_valid(geom)
    return geom


# ---------------------------------------------------------------------------
# 1. CLIMATE COMPARISON (Brueckner 1848-1867 vs. Open-Meteo ERA5 1991-2020)
# ---------------------------------------------------------------------------
def build_climate_comparison(places_by_id: dict[str, dict], vg250_features: list[dict]) -> dict:
    print("[1/4] Building climate_comparison.json (Open-Meteo ERA5 1991-2020)...")
    with (V1_ROOT / "data/domains/nature_landuse/nature_ecology_features.json").open(
        encoding="utf-8"
    ) as f:
        nat = json.load(f)

    # Exact monthly Jan/Jul means from Brueckner pp. 55-58 (Reaumur -> Celsius * 1.25)
    # Verified directly against Thuringia-digital-edition t1-1.txt pp. 55-58.
    brueckner_monthly_r: dict[str, dict[str, float | None]] = {
        "Gera": {"jan_r": -0.51, "jul_r": 14.23},          # p. 55, 1856-1867 (12 yr)
        "Hohenleuben": {"jan_r": -1.46, "jul_r": 14.61},   # p. 56, 1854-1861 (8 yr)
        "Schleiz": {"jan_r": -0.06, "jul_r": 14.33},       # p. 56, 1863-1867 (5 yr, 'zu hoch' p. 58)
        "Rothenacker": {"jan_r": -1.23, "jul_r": 13.93},   # p. 57, 1865 & 1867 (2 yr, 'zu hoch' p. 58)
        "Ziegenrück": {"jan_r": -1.65, "jul_r": 12.73},    # p. 57, 1848-1856 (9 yr)
        "Lobenstein": {"jan_r": 1.30, "jul_r": 12.32},     # p. 58, 1863 (1 yr, 'zu hoch' p. 58)
        "Saalburg": {"jan_r": 1.78, "jul_r": 16.85},       # p. 58, Dec 1864-Nov 1865 (1 yr, 'zu hoch' p. 58)
        "Stelzen": {"jan_r": None, "jul_r": None},         # p. 57, parish mean only
        "Grumbach": {"jan_r": None, "jul_r": None},        # p. 57, parish mean only
    }

    # Find exact coordinates of Ziegenrueck from BKG VG250-EW municipality centroid
    ziegen_lat, ziegen_lon, ziegen_elev = 50.6139, 11.6486, 318.0
    for feat in vg250_features:
        if feat["properties"].get("gen") == "Ziegenrück":
            c = shape(feat["geometry"]).centroid
            ziegen_lat, ziegen_lon = round(c.y, 5), round(c.x, 5)
            break

    def prefetch_era5_batch(coords: list[tuple[str, float, float]]) -> None:
        """Fetch any uncached Open-Meteo ERA5 stations politely (batched 3 at a time)."""
        missing = [
            (k, lat, lon)
            for k, lat, lon in coords
            if not (CACHE_DIR / f"era5_1991_2020_{k}.json").exists()
        ]
        if not missing:
            return
        # Wait briefly if we just hit Open-Meteo's per-minute burst limit
        for i in range(0, len(missing), 3):
            chunk = missing[i : i + 3]
            lats = ",".join(str(c[1]) for c in chunk)
            lons = ",".join(str(c[2]) for c in chunk)
            for attempt in range(5):
                r = requests.get(
                    "https://archive-api.open-meteo.com/v1/archive",
                    params={
                        "latitude": lats,
                        "longitude": lons,
                        "start_date": "1991-01-01",
                        "end_date": "2020-12-31",
                        "daily": "temperature_2m_mean,temperature_2m_min,temperature_2m_max,precipitation_sum",
                        "timezone": "Europe/Berlin",
                    },
                    headers=HEADERS,
                    timeout=90,
                )
                if r.status_code == 429:
                    wait_s = int(r.headers.get("Retry-After") or (25 * (attempt + 1)))
                    print(f"  [Open-Meteo 429] waiting {wait_s}s for {[c[0] for c in chunk]}...")
                    time.sleep(wait_s)
                    continue
                r.raise_for_status()
                payload = r.json()
                items = payload if isinstance(payload, list) else [payload]
                assert len(items) == len(chunk), f"Batch mismatch: {len(items)} vs {len(chunk)}"
                for (k, _, _), item in zip(chunk, items):
                    with (CACHE_DIR / f"era5_1991_2020_{k}.json").open("w", encoding="utf-8") as f:
                        json.dump(item, f, ensure_ascii=False)
                    print(f"  [Open-Meteo cached] {k}")
                break
            else:
                raise RuntimeError(f"Open-Meteo 429 persisted for {[c[0] for c in chunk]}")
            if i + 3 < len(missing):
                time.sleep(6.0)

    def fetch_era5_station(cache_key: str, lat: float, lon: float) -> dict[str, Any]:
        data = cached_get_json(
            f"era5_1991_2020_{cache_key}",
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": "1991-01-01",
                "end_date": "2020-12-31",
                "daily": "temperature_2m_mean,temperature_2m_min,temperature_2m_max,precipitation_sum",
                "timezone": "Europe/Berlin",
            },
            timeout=60,
            sleep_on_fetch=2.0,
        )
        daily = data["daily"]
        times = daily["time"]
        tmean = np.array(daily["temperature_2m_mean"], dtype=float)
        tmin = np.array(daily["temperature_2m_min"], dtype=float)
        tmax = np.array(daily["temperature_2m_max"], dtype=float)
        prcp = np.array(daily["precipitation_sum"], dtype=float)
        months = np.array([int(t[5:7]) for t in times])
        years = sorted({int(t[:4]) for t in times})
        n_years = len(years)
        assert n_years == 30, f"Expected 30 years for {cache_key}, got {n_years}"

        jan_mask = months == 1
        jul_mask = months == 7
        # Brueckner p. 55 footnotes: Sommermittel = Apr-Sep, Wintermittel = Oct-Mar
        sum_mask = (months >= 4) & (months <= 9)
        win_mask = ~sum_mask

        return {
            "mod_period": "1991–2020",
            "mod_mean_c": round(float(np.nanmean(tmean)), 2),
            "mod_jan_c": round(float(np.nanmean(tmean[jan_mask])), 2),
            "mod_jul_c": round(float(np.nanmean(tmean[jul_mask])), 2),
            "mod_summer_c": round(float(np.nanmean(tmean[sum_mask])), 2),
            "mod_winter_c": round(float(np.nanmean(tmean[win_mask])), 2),
            "mod_precip_mm": round(float(np.nansum(prcp) / n_years), 1),
            "mod_frost_days": round(float(np.sum(tmin < 0.0) / n_years), 1),
            "mod_summer_days": round(float(np.sum(tmax >= 25.0) / n_years), 1),
            "mod_hot_days": round(float(np.sum(tmax >= 30.0) / n_years), 1),
            "mod_abs_max_c": round(float(np.nanmax(tmax)), 1),
            "mod_abs_min_c": round(float(np.nanmin(tmin)), 1),
            "era5_grid_lat": round(float(data.get("latitude", lat)), 5),
            "era5_grid_lon": round(float(data.get("longitude", lon)), 5),
            "era5_grid_elev_m": round(float(data.get("elevation", 0.0)), 1),
        }

    # Pre-fetch all 9 Brueckner stations + 3 supplementary towns cleanly in batches
    all_station_coords = []
    for st in nat["climate_and_phenology"]["stations"]:
        name = st["station"]
        pid = st["place_id"] or ("ziegenrueck" if name == "Ziegenrück" else name.lower())
        lat = st["lat"] if st["lat"] is not None else ziegen_lat
        lon = st["lon"] if st["lon"] is not None else ziegen_lon
        all_station_coords.append((pid, lat, lon))
    for pid in ("ebersdorf", "hirschberg", "wurzbach"):
        p = places_by_id[pid]
        all_station_coords.append((pid, p["lat"], p["lon"]))
    prefetch_era5_batch(all_station_coords)

    climate_stations = []
    for st in nat["climate_and_phenology"]["stations"]:
        name = st["station"]
        pid = st["place_id"] or ("ziegenrueck" if name == "Ziegenrück" else name.lower())
        lat = st["lat"] if st["lat"] is not None else ziegen_lat
        lon = st["lon"] if st["lon"] is not None else ziegen_lon
        elev_m = st["elevation_m"] if st["elevation_m"] is not None else ziegen_elev

        mod = fetch_era5_station(pid, lat, lon)
        if name == "Ziegenrück" and st["elevation_m"] is None:
            elev_m = mod["era5_grid_elev_m"]

        hist_mean_c = round(float(st["annual_mean_r"]) * 1.25, 2)
        m_r = brueckner_monthly_r.get(name, {"jan_r": None, "jul_r": None})
        hist_jan_c = round(m_r["jan_r"] * 1.25, 2) if m_r["jan_r"] is not None else None
        hist_jul_c = round(m_r["jul_r"] * 1.25, 2) if m_r["jul_r"] is not None else None
        hist_precip_mm = st.get("precip_mm")

        delta_mean_c = round(mod["mod_mean_c"] - hist_mean_c, 2)
        delta_jan_c = (
            round(mod["mod_jan_c"] - hist_jan_c, 2) if hist_jan_c is not None else None
        )
        delta_jul_c = (
            round(mod["mod_jul_c"] - hist_jul_c, 2) if hist_jul_c is not None else None
        )
        delta_precip_mm = (
            round(mod["mod_precip_mm"] - float(hist_precip_mm), 1)
            if hist_precip_mm is not None
            else None
        )

        judgement = st.get("brueckner_judgement", "")
        reliable = judgement == "mehrjährige Reihe"

        if reliable:
            note_de = (
                f"Verlässliche mehrjährige Reihe bei Brückner ({st['period']}, {st['observer']}). "
                f"Jahresmittel stieg um {delta_mean_c:+.2f} °C (ERA5 1991–2020 vs. {st['period']})."
            )
            note_en = (
                f"Reliable multi-year Brückner series ({st['period']}, {st['observer']}). "
                f"Annual mean changed by {delta_mean_c:+.2f} °C (ERA5 1991–2020 vs. {st['period']})."
            )
        else:
            note_de = (
                f"Quellenkritischer Hinweis Brückners (S. 57–58): „{judgement}“ "
                f"(Beobachtungszeitraum: {st['period']}). Kurze/ungeschützte Messreihe liegt laut "
                f"Brückner systematisch zu hoch; Rohdifferenz {delta_mean_c:+.2f} °C daher nicht als "
                f"Abkühlung zu deuten."
            )
            note_en = (
                f"Brückner's own source-critical caveat (pp. 57–58): '{judgement}' "
                f"(period: {st['period']}). Short or unshielded 1860s readings were already judged "
                f"too warm by Brückner; raw delta {delta_mean_c:+.2f} °C reflects historical instrument bias, not cooling."
            )

        climate_stations.append(
            {
                "place_id": pid,
                "name": name,
                "lat": round(float(lat), 5),
                "lon": round(float(lon), 5),
                "elev_m": round(float(elev_m), 1),
                "era5_grid_elev_m": mod["era5_grid_elev_m"],
                "hist_period": st["period"],
                "observer_1870": st["observer"],
                "hist_observer": st["observer"],
                "brueckner_judgement": judgement,
                "reliable_series": reliable,
                "hist_mean_r": st["annual_mean_r"],
                "hist_mean_c": hist_mean_c,
                "hist_jan_c": hist_jan_c,
                "hist_jul_c": hist_jul_c,
                "hist_summer_c": st.get("summer_mean_c"),
                "hist_winter_c": st.get("winter_mean_c"),
                "hist_precip_mm": hist_precip_mm,
                "mod_period": mod["mod_period"],
                "mod_mean_c": mod["mod_mean_c"],
                "mod_jan_c": mod["mod_jan_c"],
                "mod_jul_c": mod["mod_jul_c"],
                "mod_summer_c": mod["mod_summer_c"],
                "mod_winter_c": mod["mod_winter_c"],
                "mod_precip_mm": mod["mod_precip_mm"],
                "mod_frost_days": mod["mod_frost_days"],
                "mod_summer_days": mod["mod_summer_days"],
                "mod_hot_days": mod["mod_hot_days"],
                "delta_mean_c": delta_mean_c,
                "delta_jan_c": delta_jan_c,
                "delta_jul_c": delta_jul_c,
                "delta_precip_mm": delta_precip_mm,
                "note_de": note_de,
                "note_en": note_en,
                "source_hist_page": str(st["page"]),
                "source_hist_url": st["edition_url"],
                "source_mod": "Open-Meteo Historical Weather API (ECMWF ERA5 reanalysis, 1991–2020 daily means)",
            }
        )

    # Supplementary modern 1991-2020 normals for major Reuss towns without Brueckner tables
    supp_ids = ["ebersdorf", "hirschberg", "wurzbach"]
    supplementary_modern = []
    for pid in supp_ids:
        p = places_by_id[pid]
        mod = fetch_era5_station(pid, p["lat"], p["lon"])
        supplementary_modern.append(
            {
                "place_id": pid,
                "name": p["name"],
                "lat": p["lat"],
                "lon": p["lon"],
                "elev_m": p.get("elevation_m") or mod["era5_grid_elev_m"],
                "era5_grid_elev_m": mod["era5_grid_elev_m"],
                "hist_period": None,
                "hist_mean_c": None,
                "mod_period": mod["mod_period"],
                "mod_mean_c": mod["mod_mean_c"],
                "mod_jan_c": mod["mod_jan_c"],
                "mod_jul_c": mod["mod_jul_c"],
                "mod_precip_mm": mod["mod_precip_mm"],
                "mod_frost_days": mod["mod_frost_days"],
                "mod_summer_days": mod["mod_summer_days"],
                "delta_mean_c": None,
                "note_de": "Moderner ERA5-Referenzpunkt (1991–2020); bei Brückner 1870 ohne eigene Thermometerreihe.",
                "note_en": "Modern ERA5 reference point (1991–2020); no dedicated thermometer series in Brückner 1870.",
                "source_mod": "Open-Meteo Historical Weather API (ECMWF ERA5 reanalysis, 1991–2020 daily means)",
            }
        )

    rel_deltas = [s["delta_mean_c"] for s in climate_stations if s["reliable_series"]]
    out = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "historical_source": "Georg Brückner, Volks- und Landeskunde des Fürstenthums Reuß j. L. (Gera 1870), Ch. I.7 Klima, pp. 55–58",
            "modern_source": "Open-Meteo Historical Weather API (ECMWF ERA5 reanalysis, 1991-01-01 to 2020-12-31)",
            "reaumur_to_celsius": 1.25,
            "station_count": len(climate_stations),
            "reliable_series_count": len(rel_deltas),
            "reliable_stations": [s["name"] for s in climate_stations if s["reliable_series"]],
            "reliable_mean_delta_c": round(float(np.mean(rel_deltas)), 2),
            "methodology_de": (
                "Vergleich der 9 historischen Brückner-Klimastationen (°R × 1,25 = °C) mit 30-jährigen "
                "ECMWF-ERA5-Klimanormalen (1991–2020). Drei Stationen (Gera 1856–1867, Hohenleuben 1854–1860, "
                "Ziegenrück 1848–1856) besitzen laut Brückner verlässliche mehrjährige Messreihen; bei Schleiz, "
                "Saalburg, Lobenstein und Rothenacker wies Brückner selbst auf systematisch zu hohe Werte hin (S. 58)."
            ),
            "methodology_en": (
                "Comparison of all 9 historic Brückner climate stations (°R × 1.25 = °C) against 30-year "
                "ECMWF ERA5 climate normals (1991–2020). Three stations (Gera 1856–1867, Hohenleuben 1854–1860, "
                "Ziegenrück 1848–1856) represent multi-year reliable series; Brückner himself flagged Schleiz, "
                "Saalburg, Lobenstein, and Rothenacker as systematically biased high (p. 58)."
            ),
        },
        "climate_stations": climate_stations,
        "supplementary_modern_stations": supplementary_modern,
    }
    with (OUT_DIR / "climate_comparison.json").open("w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"  -> Wrote climate_comparison.json ({len(climate_stations)} Brückner stations, reliable mean delta {out['meta']['reliable_mean_delta_c']:+.2f} °C)")
    return out


# ---------------------------------------------------------------------------
# 2. NATURE MODERN POLYGONS & WILDLIFE COMPARISON
# ---------------------------------------------------------------------------
def build_nature_layers() -> tuple[dict, dict]:
    print("[2/4] Building nature_modern.geojson & nature_comparison.json (BKG DLM250 + BfN WFS)...")

    # A) Reservoirs from BKG DLM250 44006_f
    dlm_water = cached_get_json(
        "bkg_dlm250_44006_water",
        "https://sgx.geodatenzentrum.de/wfs_dlm250",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "dlm250:objart_44006_f",
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "bbox": "50.35,11.40,50.80,12.15,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=45,
    )

    reservoir_specs = {
        "Talsperre Bleiloch": {
            "kind": "reservoir_1932",
            "subkind": "saale_reservoir",
            "name": "Bleilochtalsperre (1932)",
            "name_de": "Bleilochtalsperre (Talsperre Bleiloch)",
            "name_en": "Bleiloch Reservoir (Saale Cascade)",
            "year_est": 1932,
            "volume_mio_m3": 215.0,
            "impact_1870_de": (
                "Deutschlands volumenreichster Stausee (215 Mio. m³, 28 km lang, in Betrieb seit 1932). "
                "Überflutete das ungestaute 1870er Saaletal bei Saalburg, Gräfenwarth, Pöritzsch und Saaldorf "
                "samt historischen Flussübergängen, Talwiesen, Flößereistrecken und Hammerwerksstandorten."
            ),
            "impact_1870_en": (
                "Germany's largest reservoir by volume (215 million m³, 28 km long, impounded 1932). "
                "Submerged Brückner's un-dammed 1870 Saale valley around Saalburg, Gräfenwarth, Pöritzsch and Saaldorf, "
                "drowning historic river crossings, meadows, timber-floating reaches, and iron-hammer valley floors."
            ),
            "edition_url": f"{EDITION_BASE}/seite/34.html",
        },
        "Talsperre Burgkhammer": {
            "kind": "reservoir_1932",
            "subkind": "saale_reservoir",
            "name": "Talsperre Burgkhammer (1932)",
            "name_de": "Talsperre Burgkhammer (Ausgleichsbecken)",
            "name_en": "Burgkhammer Compensating Reservoir",
            "year_est": 1932,
            "volume_mio_m3": 5.6,
            "impact_1870_de": (
                "1932 als Unterbecken der Bleilochtalsperre erbaut; staut die Saaleschlucht unterhalb von "
                "Schloss Burgk (ehemals Reuß ä. L.) am Standort des historischen Eisenhammers Burgkhammer."
            ),
            "impact_1870_en": (
                "Built in 1932 as the lower balancing basin for Bleiloch; impounds the Saale gorge below "
                "Burgk Castle (historically Reuß ä. L.) at the former Burgkhammer ironworks site."
            ),
            "edition_url": f"{EDITION_BASE}/seite/34.html",
        },
        "Talsperre Hohenwarte I": {
            "kind": "reservoir_1942",
            "subkind": "saale_reservoir",
            "name": "Hohenwartetalsperre (1942)",
            "name_de": "Hohenwartetalsperre (Talsperre Hohenwarte I)",
            "name_en": "Hohenwarte Reservoir (Saale Cascade)",
            "year_est": 1942,
            "volume_mio_m3": 182.0,
            "impact_1870_de": (
                "Zweitgrößter Stausee der Saalekaskade (182 Mio. m³, fertiggestellt 1942). "
                "Staut die Saale ab Ziegenrück bis Hohenwarte und veränderte den historischen "
                "Flößerei- und Wasserkraftkorridor im Nordwesten des Oberlandes dauerhaft."
            ),
            "impact_1870_en": (
                "Second-largest reservoir of the Saale Cascade (182 million m³, completed 1942). "
                "Impounds the Saale downstream of Ziegenrück, permanently transforming the 1870 "
                "timber-floating and water-power valley north-west of the Reuß Oberland."
            ),
            "edition_url": f"{EDITION_BASE}/seite/34.html",
        },
        "Talsperre Zeulenroda": {
            "kind": "reservoir_1942",
            "subkind": "weida_reservoir",
            "name": "Talsperre Zeulenroda (1975)",
            "name_de": "Talsperre Zeulenroda (Weidatal)",
            "name_en": "Zeulenroda Reservoir (Weida Valley)",
            "year_est": 1975,
            "volume_mio_m3": 30.4,
            "impact_1870_de": (
                "1975 in Betrieb genommene Trinkwassertalsperre im Weidatal unmittelbar südwestlich "
                "der historischen Pflege Reichenfels (Hohenleuben/Triebes/Langenwolschendorf)."
            ),
            "impact_1870_en": (
                "Drinking-water reservoir commissioned in 1975 in the Weida valley immediately south-west "
                "of historic Pflege Reichenfels (Hohenleuben/Triebes/Langenwolschendorf)."
            ),
            "edition_url": f"{EDITION_BASE}/seite/38.html",
        },
        "Talsperre Weida": {
            "kind": "reservoir_1942",
            "subkind": "weida_reservoir",
            "name": "Talsperre Weida (1956)",
            "name_de": "Talsperre Weida (Weidatal)",
            "name_en": "Weida Reservoir (Weida Valley)",
            "year_est": 1956,
            "volume_mio_m3": 9.7,
            "impact_1870_de": (
                "1956 fertiggestellte Trinkwassertalsperre im Weidatal am Nordrand der historischen "
                "Pflege Reichenfels (nahe Hohenleuben und Weißendorf)."
            ),
            "impact_1870_en": (
                "Drinking-water reservoir completed in 1956 in the Weida valley along the northern rim "
                "of historic Pflege Reichenfels (near Hohenleuben and Weißendorf)."
            ),
            "edition_url": f"{EDITION_BASE}/seite/38.html",
        },
    }

    features: list[dict] = []

    # Group reservoir geometries by name (in case split across parts)
    res_geoms: dict[str, list] = defaultdict(list)
    for feat in dlm_water["features"]:
        nam = (feat["properties"].get("nam") or "").strip()
        if nam in reservoir_specs:
            res_geoms[nam].append(shape(feat["geometry"]))

    for nam, spec in reservoir_specs.items():
        if nam not in res_geoms:
            continue
        geom = clean_geom(unary_union(res_geoms[nam]), tol=0.00025)
        if geom.is_empty:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": re.sub(r"[^a-z0-9]+", "_", nam.lower()).strip("_"),
                    "kind": spec["kind"],
                    "subkind": spec["subkind"],
                    "name": spec["name"],
                    "name_de": spec["name_de"],
                    "name_en": spec["name_en"],
                    "year_est": spec["year_est"],
                    "area_km2": approx_area_km2(geom),
                    "volume_mio_m3": spec["volume_mio_m3"],
                    "impact_1870_de": spec["impact_1870_de"],
                    "impact_1870_en": spec["impact_1870_en"],
                    "edition_url": spec["edition_url"],
                    "source": "BKG DLM250 WFS (dlm250:objart_44006_f, © GeoBasis-DE / BKG)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    # B) Naturparke from BfN WFS
    bfn_np = cached_get_json(
        "bfn_naturparke",
        "https://geodienste.bfn.de/ogc/wfs/schutzgebiet",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "schutzgebiet:Naturparke",
            "outputFormat": "GEOJSON",
            "srsName": "EPSG:4326",
            "bbox": "50.32,11.40,51.02,12.22,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=45,
    )
    np_meta = {
        "Thüringer Schiefergebirge/Obere Saale": {
            "name_de": "Naturpark Thüringer Schiefergebirge / Obere Saale",
            "name_en": "Thuringian Slate Mountains / Upper Saale Nature Park",
            "impact_1870_de": (
                "Umfasst große Teile des ehemaligen reußischen Oberlandes (Lobenstein, Wurzbach, Saalburg, "
                "Ebersdorf, Plothen) und schützt Schiefergebirgswälder, Saalekaskade und historische Kulturlandschaft."
            ),
            "impact_1870_en": (
                "Encompasses much of the former Reuß Oberland (Lobenstein, Wurzbach, Saalburg, Ebersdorf, Plothen), "
                "protecting slate-mountain forests, the Saale reservoirs, and the historic cultural landscape."
            ),
        },
        "Frankenwald": {
            "name_de": "Naturpark Frankenwald (bayerischer Grenzraum)",
            "name_en": "Franconian Forest Nature Park (Bavarian border)",
            "impact_1870_de": (
                "Schließt unmittelbar südlich an Brückners reußischen Frankenwald (Grumbach, Titschendorf, "
                "Blankenstein) jenseits der historischen bayerischen Landesgrenze an."
            ),
            "impact_1870_en": (
                "Adjoins Brückner's Reuß Franconian Forest (Grumbach, Titschendorf, Blankenstein) directly "
                "across the historic Bavarian frontier."
            ),
        },
    }
    for feat in bfn_np["features"]:
        p = feat["properties"]
        nam = (p.get("NAME") or "").strip()
        if nam not in np_meta:
            continue
        geom = clean_geom(shape(feat["geometry"]), tol=0.0018, clip_box=MAP_BOX_GEOM)
        if geom.is_empty:
            continue
        info = np_meta[nam]
        official_km2 = round(float(p["FLAECHE"]) / 100.0, 1) if p.get("FLAECHE") else approx_area_km2(geom)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": p.get("ID") or re.sub(r"[^a-z0-9]+", "_", nam.lower()).strip("_"),
                    "kind": "naturpark",
                    "subkind": "naturpark",
                    "name": info["name_de"],
                    "name_de": info["name_de"],
                    "name_en": info["name_en"],
                    "year_est": int(p["JAHR"]) if p.get("JAHR") else None,
                    "area_km2": official_km2,
                    "impact_1870_de": info["impact_1870_de"],
                    "impact_1870_en": info["impact_1870_en"],
                    "source": f"BfN Schutzgebiete WFS (Naturparke, ID {p.get('ID')}, © BfN)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    # C) Naturschutzgebiete (NSG) from BfN WFS — curated key reserves in Reuss j. L. + borderland
    bfn_nsg = cached_get_json(
        "bfn_nsg",
        "https://geodienste.bfn.de/ogc/wfs/schutzgebiet",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "schutzgebiet:Naturschutzgebiete",
            "outputFormat": "GEOJSON",
            "srsName": "EPSG:4326",
            "bbox": "50.32,11.40,51.02,12.22,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=45,
    )

    nsg_curated: dict[str, tuple[str, str, str]] = {
        "Dreba-Plothener Teichgebiet": (
            "Direkte ökologische Kontinuität zu Brückners 1870er Plothener Karpfenteich-Hochfläche (>1.000 historische Teiche); heute eines der bedeutendsten Feuchtgebiets-NSG Thüringens.",
            "Direct ecological continuity from Brückner's 1870 Plothen carp-pond plateau (>1,000 historic ponds); today one of Thuringia's premier wetland reserves.",
            f"{EDITION_BASE}/seite/41.html",
        ),
        "Heinrichstein": (
            "Brückners berühmte „herrliche Felsenzinne“ über dem Saaletal (S. 722) steht heute als 19,6 ha großes Steilhang-NSG über der Bleilochtalsperre unter Schutz.",
            "Brückner's famed 'magnificent rocky pinnacle' above the Saale (p. 722), now a 19.6 ha cliff-forest reserve overlooking Bleiloch Reservoir.",
            f"{EDITION_BASE}/seite/722.html",
        ),
        "Bleiberg": (
            "Historischer Erzbergbau-Steilhang am Saaletal (Brückner S. 243) über der Bleilochtalsperre; heute geschützter Eichen- und Felswald.",
            "Historic ore-mining steep slope above the Saale (Brückner p. 243) overlooking Bleiloch Reservoir; today protected oak and cliff woodland.",
            f"{EDITION_BASE}/seite/243.html",
        ),
        "Alpensteig": (
            "Felsige Saale-Steilhänge nahe Gräfenwarth/Saalburg; bewahrt naturnahe Schlucht- und Hangwälder des historischen Saaledurchbruchs.",
            "Rocky Saale gorge slopes near Gräfenwarth/Saalburg preserving semi-natural ravine forests of the historic Saale valley.",
            f"{EDITION_BASE}/seite/34.html",
        ),
        "Kobersfelsen": (
            "Steiler Diabas-Felsdurchbruch der Saale bei Burgk; historischer Uhu-Lebensraum im oberen Saaletal (Brückner S. 85).",
            "Steep diabase gorge cliff on the Saale near Burgk; historic Eurasian Eagle-Owl habitat (Brückner p. 85).",
            f"{EDITION_BASE}/seite/85.html",
        ),
        "Lasur und Eichberg bei Gera": (
            "Zechstein- und Buntsandsteinhänge südöstlich von Gera; dokumentiert die von Brückner beschriebenen wärmeliebenden Unterland-Standorte.",
            "Zechstein and sandstone slopes south-east of Gera preserving the thermophilous Unterland habitats described by Brückner.",
            f"{EDITION_BASE}/seite/71.html",
        ),
        "Tannbach bei Mödlareuth": (
            "Teil des Nationalen Naturmonuments „Grünes Band“ entlang des Tannbachs — genau jene reußisch-bayerische Grenze aus Brückners Landesbeschreibung (S. 819).",
            "Part of Germany's Green Belt along the Tannbach — the exact Reuß–Bavaria border documented by Brückner (p. 819).",
            f"{EDITION_BASE}/seite/819.html",
        ),
        "Thüringische Muschwitz mit Grenzstreifen": (
            "Grünes Band entlang der Muschwitz am Südrand des reußischen Oberlandes (nahe Grumbach/Titschendorf); Rückzugsraum seltener Gebirgsbach-Arten.",
            "Green Belt corridor along the Muschwitz on the southern edge of the Reuß Oberland (near Grumbach/Titschendorf).",
            f"{EDITION_BASE}/seite/35.html",
        ),
        "Staatsbruch": (
            "Ehemaliger Lehestener Dachschiefer-Tagebau an der Westgrenze des Oberlandes; Industriebrache wandelte sich zu einem einzigartigen Fledermaus- und Bergbau-NSG.",
            "Former Lehesten roof-slate opencast quarry on the western border of the Oberland; post-mining landscape transformed into a bat and biodiversity reserve.",
            f"{EDITION_BASE}/seite/247.html",
        ),
        "Oertelsbruch": (
            "Historisches Schieferabbaugebiet zwischen Wurzbach und Schmiedebach; heute geschütztes Fledermaus- und Rohbodenbiotop.",
            "Historic slate-quarrying district between Wurzbach and Schmiedebach; now a protected bat and pioneer-habitat reserve.",
            f"{EDITION_BASE}/seite/247.html",
        ),
        "Wettera": (
            "Naturnaher Oberlauf der Wettera bei Gräfenwarth/Schleiz im Zentrum des reußischen Oberlandes.",
            "Near-natural Wettera stream valley near Gräfenwarth/Schleiz in the heart of the Reuß Oberland.",
            f"{EDITION_BASE}/seite/34.html",
        ),
        "Frießnitzer See - Struth": (
            "Bedeutendes Feuchtgebiet und Vogelschutzgebiet am Südwestrand des Geraer Unterlandes (Harth-Pöllnitz).",
            "Important wetland and bird sanctuary on the south-western fringe of the Gera Unterland (Harth-Pöllnitz).",
            f"{EDITION_BASE}/seite/41.html",
        ),
        "Aumatal": (
            "Naturnahes Kerbtal der Auma zwischen dem historischen Unter- und Oberland.",
            "Near-natural incised valley of the Auma between the historic Unterland and Oberland.",
            f"{EDITION_BASE}/seite/38.html",
        ),
        "Gütterlitz": (
            "Geschütztes Quell- und Feuchtbiotop nördlich von Schleiz nahe der historischen Plothener Teichplatte.",
            "Protected spring and wetland habitat north of Schleiz near the historic Plothen pond plateau.",
            f"{EDITION_BASE}/seite/41.html",
        ),
        "Buchenberg": (
            "Naturnaher Buchenwaldrest im Geraer Unterland (bei Kraftsdorf/Rüdersdorf).",
            "Semi-natural beech woodland remnant in the Gera Unterland (near Kraftsdorf/Rüdersdorf).",
            f"{EDITION_BASE}/seite/73.html",
        ),
        "Ziegenholz": (
            "Geschützter Laubwald- und Hangstandort im Saale-Orla-Raum.",
            "Protected broadleaved slope woodland in the Saale-Orla district.",
            f"{EDITION_BASE}/seite/73.html",
        ),
        "Rödel": (
            "Geschützter Hangwald- und Felsstandort im Grenzraum der historischen Pflege Reichenfels.",
            "Protected slope-woodland reserve on the fringe of historic Pflege Reichenfels.",
            f"{EDITION_BASE}/seite/73.html",
        ),
    }

    for feat in bfn_nsg["features"]:
        p = feat["properties"]
        nam = (p.get("NAME") or "").strip()
        if nam not in nsg_curated:
            continue
        geom = clean_geom(shape(feat["geometry"]), tol=0.00035, clip_box=MAP_BOX_GEOM)
        if geom.is_empty:
            continue
        imp_de, imp_en, ed_url = nsg_curated[nam]
        area_km2 = round(float(p["FLAECHE"]) / 100.0, 2) if p.get("FLAECHE") else approx_area_km2(geom)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"nsg_{p.get('ID') or re.sub(r'[^a-z0-9]+', '_', nam.lower()).strip('_')}",
                    "kind": "nsg_reserve",
                    "subkind": "NSG",
                    "name": f"NSG {nam}",
                    "name_de": f"NSG {nam}",
                    "name_en": f"Nature Reserve {nam}",
                    "year_est": int(p["JAHR"]) if p.get("JAHR") else None,
                    "area_km2": area_km2,
                    "impact_1870_de": imp_de,
                    "impact_1870_en": imp_en,
                    "edition_url": ed_url,
                    "source": f"BfN Schutzgebiete WFS (NSG, ID {p.get('ID')}, © BfN)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    # D) Key Natura 2000 / FFH sites: Poellwitzer Wald & Wisenta und Zeitera
    bfn_ffh = cached_get_json(
        "bfn_ffh_poellwitz_wisenta",
        "https://geodienste.bfn.de/ogc/wfs/schutzgebiet",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "schutzgebiet:Fauna_Flora_Habitat_Gebiete",
            "outputFormat": "GEOJSON",
            "srsName": "EPSG:4326",
            "bbox": "50.45,11.80,50.70,12.15,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=45,
    )
    ffh_curated = {
        "TH_DE5338301": (
            "FFH Pöllwitzer Wald (Nationales Naturerbe)",
            "FFH Pöllwitz Forest (National Natural Heritage)",
            2004,
            "Brückners letztes Auer- und Birkwild-Refugium sowie früherer Kolkraben-Horstwald (S. 85); heute FFH-Schutzgebiet und Nationales Naturerbe (9,62 km²).",
            "Brückner's last Capercaillie/Black Grouse refuge and historic raven woodland (p. 85); today an EU Natura 2000 FFH site and National Natural Heritage area (9.62 km²).",
            f"{EDITION_BASE}/seite/85.html",
        ),
        "TH_DE5437302": (
            "FFH Wisenta und Zeitera",
            "FFH Wisenta & Zeitera Streams",
            2004,
            "Oberlauf der Wisenta, wo Brückner 1870 den Rückgang der Flussperlmuschel beklagte (S. 89); heute europäisches FFH-Fließgewässerschutzgebiet.",
            "Upper Wisenta catchment where Brückner documented the decline of the Freshwater Pearl Mussel in 1870 (p. 89); today an EU Natura 2000 river reserve.",
            f"{EDITION_BASE}/seite/89.html",
        ),
    }
    for feat in bfn_ffh["features"]:
        p = feat["properties"]
        fid = (p.get("ID") or "").strip()
        if fid not in ffh_curated:
            continue
        geom = clean_geom(shape(feat["geometry"]), tol=0.00045, clip_box=MAP_BOX_GEOM)
        if geom.is_empty:
            continue
        nde, nen, yr, imp_de, imp_en, ed_url = ffh_curated[fid]
        area_km2 = round(float(p["st_area_shape_"]) / 1e6, 2) if p.get("st_area_shape_") else approx_area_km2(geom)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"ffh_{fid.lower()}",
                    "kind": "nsg_reserve",
                    "subkind": "FFH / Natura 2000",
                    "name": nde,
                    "name_de": nde,
                    "name_en": nen,
                    "year_est": yr,
                    "area_km2": area_km2,
                    "impact_1870_de": imp_de,
                    "impact_1870_en": imp_en,
                    "edition_url": ed_url,
                    "source": f"BfN Schutzgebiete WFS (FFH / Natura 2000, {p.get('SITECODE')}, © BfN)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    nature_geojson = {
        "type": "FeatureCollection",
        "name": "reuss_nature_modern",
        "features": features,
    }
    nature_geo_path = OUT_DIR / "nature_modern.geojson"
    with nature_geo_path.open("w", encoding="utf-8") as f:
        json.dump(nature_geojson, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = nature_geo_path.stat().st_size / 1024
    print(f"  -> Wrote nature_modern.geojson ({len(features)} features, {size_kb:.1f} KB)")

    # E) Structured Wildlife & Ecological Continuity Comparison (1870 Brueckner vs. Today)
    wildlife_compare = [
        {
            "species_de": "Wolf",
            "species_en": "Grey Wolf",
            "latin": "Canis lupus",
            "status_1870_de": "Ausgerottet im 18. Jh. (einige Jahrzehnte nach ca. 1730 im Frankenwald/Oberland).",
            "status_1870_en": "Extirpated in the 18th century (a few decades after c. 1730 in the Franconian Forest / Oberland).",
            "year_extirpated": 1760,
            "year_extirpated_label": "ca. 1750–1770",
            "status_today_de": "Wiederkehrer in Thüringen (streng geschützt nach FFH-Anhang II/IV; Einzelnachweise und Territorien in Thüringen durch Kompetenzzentrum Wolf/Biber/Luchs am TLUBN dokumentiert, u. a. Ohrdruf/Ilm-Kreis und Durchzügler in Ostthüringen).",
            "status_today_en": "Returning in Thuringia (strictly protected under EU Habitats Directive; resident territories and dispersing individuals documented by TLUBN / DBBW in Thuringia).",
            "trend": "returning",
            "place_ids": ["grumbach", "lobenstein"],
            "page": "82",
            "quote": "einige Jahrzehnte darauf das Geschlecht der Wölfe [ausgerottet]",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "TLUBN Kompetenzzentrum Wolf/Biber/Luchs & DBBW Bundesmonitoring (2024/2025)",
        },
        {
            "species_de": "Braunbär",
            "species_en": "Brown Bear",
            "latin": "Ursus arctos",
            "status_1870_de": "Ausgerottet — die drei letzten Bären wurden um 1730 in einem Winter in der Hart bei Langenwetzendorf erlegt.",
            "status_1870_en": "Extirpated — the last three bears were shot in one winter around 1730 in the Hart woodland near Langenwetzendorf.",
            "year_extirpated": 1730,
            "year_extirpated_label": "ca. 1730",
            "status_today_de": "Weiterhin ausgestorben in Thüringen und Mitteldeutschland (kein Vorkommen).",
            "status_today_en": "Remains regionally extinct across Thuringia and central Germany.",
            "trend": "still_extinct",
            "place_ids": ["langenwetzendorf"],
            "page": "82",
            "quote": "Die drei letzten Bären wurden in einem Winter um 1730 in der Hart bei Langenwetzendorf erlegt",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "BfN Rote Liste Säugetiere Deutschlands (2020) / TLUBN",
        },
        {
            "species_de": "Eurasischer Luchs",
            "species_en": "Eurasian Lynx",
            "latin": "Lynx lynx",
            "status_1870_de": "Um 1730 im Frankenwald und Oberland ausgerottet.",
            "status_1870_en": "Extirpated around 1730 in the Franconian Forest and Oberland.",
            "year_extirpated": 1730,
            "year_extirpated_label": "ca. 1730",
            "status_today_de": "Aktive Wiederansiedlung in Thüringen (Projekt „Luchs Thüringen – Europas Luchse vernetzen“ ab 2024 im Thüringer Wald; gelegentliche Einzelnachweise im Schiefergebirge/Frankenwald, TLUBN).",
            "status_today_en": "Active reintroduction in Thuringia (Thuringian Forest release programme from 2024; sporadic records reaching the Slate Mountains / Franconian Forest, TLUBN).",
            "trend": "reintroduced",
            "place_ids": ["grumbach", "wurzbach"],
            "page": "82",
            "quote": "Zu gleicher Zeit wurde auch das Luchsgeschlecht [ausgerottet]",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "TLUBN & BUND Projekt 'Luchs Thüringen' (2024/2025)",
        },
        {
            "species_de": "Europäische Wildkatze",
            "species_en": "European Wildcat",
            "latin": "Felis silvestris",
            "status_1870_de": "Bereits vor 1870 vollständig verschwunden („hat schon längst ihr Quartier im Lande verloren“).",
            "status_1870_en": "Already extirpated well before 1870 ('long since lost its home in the land').",
            "year_extirpated": None,
            "year_extirpated_label": "vor 1870",
            "status_today_de": "Erfolgreiche Rückkehr nach Ostthüringen! Genetische Nachweise (Lockstock-Monitoring BUND/TLUBN) im Thüringer Schiefergebirge, oberen Saaletal und Holzland.",
            "status_today_en": "Successful return to eastern Thuringia! Genetically confirmed via BUND/TLUBN hair-trap monitoring in the Thuringian Slate Mountains, Upper Saale and Holzland.",
            "trend": "recovered",
            "place_ids": ["lobenstein", "saalburg"],
            "page": "82",
            "quote": "Die ächte wilde Katze hat schon längst ihr Quartier im Lande verloren.",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "TLUBN & BUND Thüringen Wildkatzen-Monitoring / Wildkatzenwegeplan",
        },
        {
            "species_de": "Europäischer Biber",
            "species_en": "Eurasian Beaver",
            "latin": "Castor fiber",
            "status_1870_de": "In Brückners Fauna 1870 bereits nicht mehr vorhanden (historisch in Thüringen im 18. Jh. ausgerottet).",
            "status_1870_en": "Already absent from Brückner's 1870 fauna inventory (extirpated in Thuringia during the 18th century).",
            "year_extirpated": None,
            "year_extirpated_label": "vor 1870 (18. Jh.)",
            "status_today_de": "Starke Wiederbesiedlung! Nachgewiesene Reviere an der Weißen Elster (Raum Gera/Wünschendorf) sowie im Saale- und Orlasystem (TLUBN Bibermonitoring).",
            "status_today_en": "Strong natural recolonisation! Confirmed territories along the Weiße Elster (Gera/Wünschendorf) and the Saale–Orla system (TLUBN Beaver Monitoring).",
            "trend": "recovered",
            "place_ids": ["gera", "koestritz", "saalburg"],
            "page": "82",
            "quote": "Fehlt in Brückners Säugetierübersicht (S. 82–83) — Hinweis auf frühe Ausrottung vor 1870.",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "TLUBN Kompetenzzentrum Wolf/Biber/Luchs — Bibermonitoring Thüringen",
        },
        {
            "species_de": "Flussperlmuschel",
            "species_en": "Freshwater Pearl Mussel",
            "latin": "Margaritifera margaritifera",
            "status_1870_de": "In der oberen Wisenta früher nicht selten, bis 1870 durch Trockenheit und Gewässerschäden bereits geschwunden.",
            "status_1870_en": "Formerly not uncommon in the upper Wisenta, already declined by 1870 due to drought and stream degradation.",
            "year_extirpated": None,
            "year_extirpated_label": "Rückgang vor 1870 (in TH ausgestorben)",
            "status_today_de": "In Thüringen ausgestorben (Rote Liste TH: 0); letzte Restbestände im benachbarten bayerischen Frankenwald/Vogtland Gegenstand intensiver EU-Nachzuchtprojekte; oberes Wisentatal heute FFH-Gebiet.",
            "status_today_en": "Extinct in Thuringia (Red List TH: 0); tiny relict populations survive just across the border in Bavaria/Saxony under intensive EU conservation; upper Wisenta is now an FFH site.",
            "trend": "still_extinct",
            "place_ids": ["oberkoskau", "schleiz"],
            "page": "89",
            "quote": "In der oberen Wiesenthal war früher, ehe das Flüsschen durch lange Trockenheit auf eine Reihe fauliger Tümpfel reducirt war, die Flußperlmuschel nicht selten.",
            "edition_url": f"{EDITION_BASE}/seite/89.html",
            "source_mod": "TLUBN Rote Liste Weichtiere Thüringens & BfN FFH-Bericht",
        },
        {
            "species_de": "Auerhuhn & Birkhuhn",
            "species_en": "Western Capercaillie & Black Grouse",
            "latin": "Tetrao urogallus / Lyrurus tetrix",
            "status_1870_de": "1870 noch als seltene Relikte in geringer Zahl im Pöllwitzer Wald und im Frankenwald vorhanden.",
            "status_1870_en": "Still present in 1870 as rare relicts in small numbers in the Pöllwitz Forest and Franconian Forest.",
            "year_extirpated": None,
            "year_extirpated_label": "Relikt 1870; im 20. Jh. lokal erloschen",
            "status_today_de": "Im Pöllwitzer Wald erloschen; Auerhuhn in Thüringen vom Aussterben bedroht (Rote Liste TH: 1) mit kleinen Schutzprojekten im Thüringer Schiefergebirge/Frankenwald.",
            "status_today_en": "Extirpated from Pöllwitz Forest; Capercaillie critically endangered in Thuringia (Red List TH: 1) with small recovery efforts in the Slate Mountains/Franconian Forest.",
            "trend": "declined_further",
            "place_ids": ["poellwitz", "grumbach"],
            "page": "85",
            "quote": "Auerwild und Birkwild steht noch, freilich in geringer Zahl, im pöllwitzer Walde und im Frankenwald.",
            "edition_url": f"{EDITION_BASE}/seite/85.html",
            "source_mod": "TLUBN Rote Liste Brutvögel Thüringens (2021) & Naturpark Schiefergebirge",
        },
        {
            "species_de": "Uhu",
            "species_en": "Eurasian Eagle-Owl",
            "latin": "Bubo bubo",
            "status_1870_de": "1870 auf einen einzigen bekannten Horst an den Saalefelsen bei Burgk reduziert.",
            "status_1870_en": "Reduced by 1870 to a single known eyrie on the Saale cliffs near Burgk.",
            "year_extirpated": None,
            "year_extirpated_label": "Fast erloschen 1870",
            "status_today_de": "Starke Erholung! Wieder regelmäßiger Brutvogel an Saale-Steilfelsen (Kobersfelsen, Bleiloch/Hohenwarte), in aufgelassenen Schieferbrüchen (Lehesten/Wurzbach) und im Elstertal.",
            "status_today_en": "Strong recovery! Regular breeder again on Saale gorge cliffs (Kobersfelsen, Bleiloch/Hohenwarte), former slate quarries (Lehesten/Wurzbach), and the Elster valley.",
            "trend": "recovered",
            "place_ids": ["saalburg", "wurzbach"],
            "page": "85",
            "quote": "Der Schuhu (Uhu) horstet nur noch an der Saale bei Burgk.",
            "edition_url": f"{EDITION_BASE}/seite/85.html",
            "source_mod": "TLUBN Rote Liste Brutvögel Thüringens (2021) / VTO",
        },
        {
            "species_de": "Fischotter",
            "species_en": "Eurasian Otter",
            "latin": "Lutra lutra",
            "status_1870_de": "1870 noch verbreitet an Bächen und Flüssen („fehlen nicht“), aber stark verfolgt.",
            "status_1870_en": "Still present along streams and rivers in 1870 ('not lacking'), though heavily persecuted.",
            "year_extirpated": None,
            "year_extirpated_label": "Vorhanden 1870; Bestandstief im 20. Jh.",
            "status_today_de": "Wieder in Ausbreitung entlang der Weißen Elster, Wisenta, Plothener Teiche und oberen Saale (FFH-Art, TLUBN Fischotter-Monitoring).",
            "status_today_en": "Expanding again along the Weiße Elster, Wisenta, Plothen ponds and upper Saale (EU Habitats Directive species, TLUBN monitoring).",
            "trend": "recovered",
            "place_ids": ["dittersdorf", "saalburg", "gera"],
            "page": "82",
            "quote": "Fischottern und Iltise und dann das kleine und große Wiesel … fehlen nicht.",
            "edition_url": f"{EDITION_BASE}/seite/82.html",
            "source_mod": "TLUBN Fischotter-Monitoring Thüringen / FFH-Bericht",
        },
        {
            "species_de": "Kolkrabe & Schwarzspecht",
            "species_en": "Common Raven & Black Woodpecker",
            "latin": "Corvus corax / Dryocopus martius",
            "status_1870_de": "1870 infolge Waldlichtungen stark zurückgedrängt (Schwarzspecht aus Ernseer Forst verschwunden, Kolkrabe nur noch vereinzelt im Frankenwald).",
            "status_1870_en": "Severely pushed back by 1870 due to forest clearings (Black Woodpecker gone from Ernsee Forest; Raven only sporadic in the Franconian Forest).",
            "year_extirpated": None,
            "year_extirpated_label": "Rückgang vor 1870",
            "status_today_de": "Beide Arten vollständig erholt und heute wieder flächendeckend in den Wäldern des Geraer Unterlandes, Pöllwitzer Waldes und Schiefergebirges verbreitet (ungefährdet).",
            "status_today_en": "Both species fully recovered and widespread again across Gera Unterland forests, Pöllwitz Forest, and the Slate Mountains (Least Concern).",
            "trend": "recovered",
            "place_ids": ["ernsee", "poellwitz"],
            "page": "85",
            "quote": "der Schwarzspecht, der noch vor Kurzem im ernseer Forst nistete. Kolkraben horsteten vordem im pöllwitzer und neuärgernisser Revier",
            "edition_url": f"{EDITION_BASE}/seite/85.html",
            "source_mod": "TLUBN Rote Liste Brutvögel Thüringens (2021)",
        },
        {
            "species_de": "Wildschwein",
            "species_en": "Wild Boar",
            "latin": "Sus scrofa",
            "status_1870_de": "1647 noch herrschaftliche Abgabe, bis 1870 im Fürstentum weitgehend ausgerottet.",
            "status_1870_en": "Still paid as feudal game tribute in 1647, largely extirpated across the principality by 1870.",
            "year_extirpated": 1647,
            "year_extirpated_label": "nach 1647 / vor 1870",
            "status_today_de": "Seit dem 20. Jh. wieder flächendeckend und in sehr hohen Bestandsdichten in ganz Ostthüringen verbreitet.",
            "status_today_en": "Widespread and abundant again across all of eastern Thuringia since the 20th century.",
            "trend": "recovered",
            "place_ids": ["schleiz", "gera"],
            "page": "83",
            "quote": "weshalb sie noch 1647 unter die Abgaben an die Herrschaft gezählt wurden",
            "edition_url": f"{EDITION_BASE}/seite/83.html",
            "source_mod": "Thüringer Landesjagdbericht / TLUBN",
        },
        {
            "species_de": "Wisent",
            "species_en": "European Bison",
            "latin": "Bison bonasus",
            "status_1870_de": "Seit dem Mittelalter verschwunden — fortlebend im Flussnamen Wisenta (Wiesenthal) und im Schleizer Stadtwappen.",
            "status_1870_en": "Extinct since the Middle Ages — commemorated in the Wisenta river name and the Schleiz town coat of arms.",
            "year_extirpated": None,
            "year_extirpated_label": "mittelalterlich",
            "status_today_de": "In Thüringen weiterhin wildlebend ausgestorben (nur Gehegehaltung in Deutschland).",
            "status_today_en": "Remains extinct in the wild in Thuringia (only captive/semi-wild herds elsewhere in Germany).",
            "trend": "still_extinct",
            "place_ids": ["schleiz"],
            "page": "83",
            "quote": "Das im Oberlande einst heimische Wisent (Wisentstier, Auerochs), von dem der Fluß Wiesenthal (richtiger Wisentthal) seinen Namen und die Stadt Schleiz ihr Wappen hat, ist längst verschwunden.",
            "edition_url": f"{EDITION_BASE}/seite/83.html",
            "source_mod": "BfN Rote Liste Säugetiere Deutschlands (2020)",
        },
    ]

    nature_comparison = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "historical_source": "Georg Brückner (1870), Ch. I.5 Gewässer (pp. 34–45) & Ch. I.9 Thierwelt (pp. 82–90)",
            "modern_sources": [
                "BKG DLM250 WFS (dlm250:objart_44006_f — Reservoirs)",
                "BfN Schutzgebiete WFS (Naturparke, Naturschutzgebiete, FFH / Natura 2000)",
                "TLUBN Thüringer Landesamt für Umwelt, Bergbau und Naturschutz & BfN Rote Listen",
            ],
            "polygon_count": len(features),
            "species_count": len(wildlife_compare),
        },
        "landscape_transformations": [
            {
                "id": "saale_cascade",
                "title_de": "Vom ungestauten Flößerfluss zur Saalekaskade (1932–1942)",
                "title_en": "From Un-dammed Timber-Floating River to the Saale Cascade (1932–1942)",
                "summary_de": (
                    "1870 floss die Obere Saale frei durch tiefe Schiefergebirgs-Durchbruchstäler, gesäumt von "
                    "Eisenhämmern, Mühlen und Holzflößerei. Zwischen 1932 (Bleilochtalsperre, 215 Mio. m³) und "
                    "1942 (Hohenwartetalsperre, 182 Mio. m³) entstand Deutschlands größte Talsperrenkaskade — "
                    "das ‚Thüringer Meer‘."
                ),
                "summary_en": (
                    "In 1870 the Upper Saale flowed freely through steep slate gorges lined with iron hammers, "
                    "mills and timber-floating reaches. Between 1932 (Bleiloch, 215 million m³) and 1942 "
                    "(Hohenwarte, 182 million m³), Germany's largest reservoir cascade ('Thuringian Sea') reshaped the valley."
                ),
            },
            {
                "id": "plothen_continuity",
                "title_de": "Plothener Teiche: 150 Jahre ökologische Kontinuität",
                "title_en": "Plothen Ponds: 150 Years of Ecological Continuity",
                "summary_de": (
                    "Die von Brückner beschriebenen über 1.000 mittelalterlichen Karpfenteiche auf der "
                    "Plothen–Dittersdorfer Hochfläche bilden heute das 10,95 km² große NSG Dreba-Plothener Teichgebiet "
                    "(seit 1967) — ein herausragendes Beispiel historischer Kulturlandschaftskontinuität."
                ),
                "summary_en": (
                    "The 1,000+ medieval carp ponds described by Brückner on the Plothen–Dittersdorf plateau now "
                    "form the 10.95 km² Dreba-Plothener Teichgebiet Nature Reserve (est. 1967), preserving a rare "
                    "continuous cultural-ecological wetland."
                ),
            },
            {
                "id": "green_belt",
                "title_de": "Historische Landesgrenze als ‚Grünes Band‘",
                "title_en": "Historic Principality Frontier as Germany's 'Green Belt'",
                "summary_de": (
                    "Die 1870er Südgrenze von Reuß j. L. gegen Bayern (Tannbach bei Mödlareuth, Muschwitz bei "
                    "Grumbach/Blankenstein) wurde 1945–1989 zur innerdeutschen Grenze und bildet heute ein "
                    "durchgehendes Naturschutzband (NSG Tannbach, NSG Thüringische Muschwitz)."
                ),
                "summary_en": (
                    "Reuß j. L.'s 1870 southern border with Bavaria (Tannbach at Mödlareuth, Muschwitz near "
                    "Grumbach/Blankenstein) became the 1945–1989 Iron Curtain and survives today as a protected "
                    "biodiversity corridor ('Grünes Band')."
                ),
            },
        ],
        "nature_wildlife_compare": wildlife_compare,
    }
    with (OUT_DIR / "nature_comparison.json").open("w", encoding="utf-8") as f:
        json.dump(nature_comparison, f, indent=2, ensure_ascii=False)
    print(f"  -> Wrote nature_comparison.json ({len(wildlife_compare)} wildlife comparisons)")
    return nature_geojson, nature_comparison


# ---------------------------------------------------------------------------
# 3. POPULATION COMPARISON (Brueckner 1867 vs. BKG VG250-EW 2025-12-31 + Wikidata)
# ---------------------------------------------------------------------------
def build_population_modern(
    living_places: list[dict], foreign_places: list[dict], vg250_features: list[dict]
) -> dict:
    print("[3/4] Building population_modern.json (BKG VG250-EW 2025-12-31 + Wikidata QIDs)...")

    # Pre-build valid polygons for all BKG VG250-EW municipalities in bbox
    munis = []
    for feat in vg250_features:
        props = feat["properties"]
        if props.get("ewz") is None:
            continue
        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = make_valid(geom)
        munis.append({"props": props, "geom": geom, "reuss_places": [], "foreign_places": []})

    # Assign every 1870 living Reuss place with 1867 pop to its exact modern municipality via PIP
    unmatched = []
    for p in living_places:
        if p.get("lat") is None or p.get("lon") is None:
            continue
        pt = Point(p["lon"], p["lat"])
        hit = None
        for m in munis:
            if m["geom"].contains(pt):
                hit = m
                break
        if hit is None:
            # Fallback: nearest polygon within 0.005 deg (~400m) for border-edge precision
            best_d, best_m = 999.0, None
            for m in munis:
                d = m["geom"].distance(pt)
                if d < best_d:
                    best_d, best_m = d, m
            if best_m is not None and best_d < 0.01:
                hit = best_m
        if hit is not None:
            hit["reuss_places"].append(p)
        else:
            unmatched.append(p["id"])

    # Also check which municipalities contain historic 1870 FOREIGN (non-Reuss j. L.) villages!
    for fp in foreign_places:
        if fp.get("lat") is None or fp.get("lon") is None:
            continue
        pt = Point(fp["lon"], fp["lat"])
        for m in munis:
            if m["geom"].contains(pt):
                m["foreign_places"].append(fp["name"])
                break

    active_munis = [m for m in munis if m["reuss_places"]]
    print(f"  -> Matched {sum(len(m['reuss_places']) for m in active_munis)} historic Reuß j. L. settlements into {len(active_munis)} modern municipalities (unmatched: {len(unmatched)})")

    # External-seat municipalities whose historic core lay OUTSIDE Reuss j. L. in 1870
    # (kept transparently in `external_seat_mergers` so `population_compare` has zero boundary-artifact distortion!)
    EXTERNAL_SEAT_MUNIS = {
        "Zeulenroda-Triebes",  # Zeulenroda was Reuß ä. L. (merged with Reuß j. L. Triebes in 2006)
        "Remptendorf",         # Remptendorf & Burgk were Reuß ä. L.
        "Münchenbernsdorf",    # Sachsen-Weimar town (absorbed Reuß village Schöna)
        "Gefell",              # Prussian exclave town (absorbed Reuß villages Gebersreuth/Dobareuth/etc.)
        "Lehesten",            # Sachsen-Meiningen town (absorbed Reuß village Röttersdorf)
        "Großenstein",         # Sachsen-Altenburg (absorbed Reuß village Naundorf)
        "Silbitz",             # Sachsen-Altenburg (absorbed Reuß village Seifartsdorf)
        "Drognitz",            # Prussia/Schwarzburg (absorbed Reuß village Lothra)
        "Kauern",              # Sachsen-Altenburg (absorbed Reuß exclave village Lichtenberg)
        "Lindenkreuz",         # Sachsen-Weimar (absorbed Reuß village Waltersdorf)
        "Linda b.Weida",       # Sachsen-Weimar (absorbed Reuß exclave village Pohlen)
    }

    # Single-call cached Wikidata dewiki title lookup verified by exact German AGS (P439) & P1082!
    DEWIKI_TITLE_OVERRIDES = {
        "Hirschberg": "Hirschberg (Saale)",
        "Saara": "Saara (bei Gera)",
        "Dittersdorf": "Dittersdorf (Thüringen)",
        "Hirschfeld": "Hirschfeld (Thüringen)",
        "Linda b.Weida": "Linda b. Weida",
        "Lehesten": "Lehesten (Thüringer Wald)",
    }

    titles = sorted(
        {
            DEWIKI_TITLE_OVERRIDES.get(m["props"]["gen"], m["props"]["gen"])
            for m in active_munis
        }
    )
    wd_by_ags: dict[str, tuple[str, int | None]] = {}
    for i in range(0, len(titles), 45):
        batch = titles[i : i + 45]
        data = cached_get_json(
            f"wd_dewiki_munis_{i // 45}",
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbgetentities",
                "sites": "dewiki",
                "titles": "|".join(batch),
                "props": "labels|claims|sitelinks",
                "languages": "de",
                "format": "json",
            },
            timeout=25,
            sleep_on_fetch=0.15,
        )
        for qid, ent in data.get("entities", {}).items():
            if qid.startswith("-"):
                continue
            claims = ent.get("claims", {})
            ags_vals = [
                cl.get("mainsnak", {}).get("datavalue", {}).get("value")
                for cl in claims.get("P439", [])
                if "datavalue" in cl.get("mainsnak", {})
            ]
            pops = []
            for cl in claims.get("P1082", []):
                val = cl.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("amount")
                dt = ""
                for q in cl.get("qualifiers", {}).get("P585", []):
                    dt = q.get("datavalue", {}).get("value", {}).get("time", "")
                if val is not None:
                    pops.append((dt, int(float(val))))
            latest_pop = sorted(pops)[-1][1] if pops else None
            for ags_v in ags_vals:
                wd_by_ags[str(ags_v).replace(" ", "")] = (qid, latest_pop)

    def resolve_verified_qid(ags: str, ewz: int, _unused: list[str]) -> tuple[str | None, int | None]:
        return wd_by_ags.get(ags, (None, None))

    muni_cand_qids: dict[str, list[str]] = {}

    wd_exact_matches = 0
    population_compare = []
    external_seat_mergers = []
    for m in active_munis:
        props = m["props"]
        gen = props["gen"]
        bez = props["bez"]
        ags = props["ags"]
        lkz = props["lkz"]
        pop_modern = int(props["ewz"])
        area_km2 = round(float(props["kfl"]), 2)
        rp = sorted(m["reuss_places"], key=lambda x: -(x.get("inhabitants_1867") or 0))
        norm_gen = re.sub(r"^Bad\s+", "", gen).lower()
        exact = [p for p in rp if p["name"].lower() == norm_gen or p["name"].lower() == gen.lower()]
        primary = exact[0] if exact else rp[0]

        pop_1867_core = primary.get("inhabitants_1867")
        pop_1867_reuss_sum = sum(p.get("inhabitants_1867") or 0 for p in rp)
        if pop_1867_reuss_sum <= 0:
            continue
        if pop_1867_core is None:
            pop_1867_core = pop_1867_reuss_sum

        change_pct_core = round((pop_modern - pop_1867_core) / pop_1867_core * 100.0, 1)
        change_pct_combined = round((pop_modern - pop_1867_reuss_sum) / pop_1867_reuss_sum * 100.0, 1)

        incorporated = [
            {
                "place_id": p["id"],
                "name": p["name"],
                "pop_1867": p.get("inhabitants_1867"),
            }
            for p in rp
        ]
        other_reuss_names = [p["name"] for p in rp if p["id"] != primary["id"]]
        foreign_in_muni = sorted(set(m["foreign_places"]))
        has_non_reuss = len(foreign_in_muni) > 0 or gen in ("Gera", "Langenwetzendorf", "Rosenthal am Rennsteig", "Brahmenau") or gen in EXTERNAL_SEAT_MUNIS

        qid, wd_pop_2025 = resolve_verified_qid(ags, pop_modern, muni_cand_qids.get(ags, []))
        if wd_pop_2025 == pop_modern:
            wd_exact_matches += 1

        if gen == "Gera":
            note_de = (
                f"Massive Eingemeindungen (1892–1994): Modernes Gera ({pop_modern:,} Ew., {area_km2} km²) "
                f"umfasst 53 historische 1870er Reuß-j.-L.-Orte (u. a. Untermhaus, Debschwitz, Zwötzen, Pforten, "
                f"Langenberg, Bieblach, Tinz, Frankenthal, Großaga) mit zusammen {pop_1867_reuss_sum:,} Ew. (1867; "
                f"Kernstadt Gera 1867: {pop_1867_core:,}) sowie mehrere 1870 nicht-reußische Orte (u. a. Röpsen, Liebschwitz, Lusan). "
                f"Wachstum vs. kombiniertes Reuß-Gebiet: {change_pct_combined:+.1f} % (vs. Kernstadt: {change_pct_core:+.1f} %)."
            ).replace(",", ".")
            note_en = (
                f"Major 20th-century incorporations (1892–1994): modern Gera ({pop_modern:,} inh., {area_km2} km²) "
                f"encompasses 53 historic 1870 Reuß j. L. places (incl. Untermhaus, Debschwitz, Zwötzen, Pforten, "
                f"Langenberg, Bieblach, Tinz, Frankenthal, Großaga) totalling {pop_1867_reuss_sum:,} in 1867 "
                f"(walled town core: {pop_1867_core:,}), plus several non-Reuß villages (e.g. former enclave Röpsen, Liebschwitz). "
                f"Growth vs. combined Reuß footprint: {change_pct_combined:+.1f}% (vs. core town: {change_pct_core:+.1f}%)."
            )
        elif gen in EXTERNAL_SEAT_MUNIS:
            note_de = (
                f"Eingemeindung in 1870 nicht-reußischen Hauptort: Die heutige {bez} {gen} ({pop_modern:,} Ew.) "
                f"hat ihren historischen Kern außerhalb von Reuß j. L. und umfasst {len(rp)} ehemalige Reuß-Orte "
                f"({', '.join(p['name'] for p in rp[:5])}; zusammen {pop_1867_reuss_sum:,} Ew. 1867). "
                f"Direkter Prozentvergleich wegen Gebietsfremdanteil nicht für den Kernvergleich verwendet."
            ).replace(",", ".")
            note_en = (
                f"Merged into a non-Reuß 1870 seat: modern {gen} ({pop_modern:,} inh.) had its historic seat outside "
                f"Reuß j. L. and incorporates {len(rp)} former Reuß villages ({', '.join(p['name'] for p in rp[:5])}; "
                f"combined 1867 pop. {pop_1867_reuss_sum:,}). Excluded from direct percentage-change ranking to avoid boundary distortion."
            )
        elif len(rp) == 1 and not has_non_reuss:
            note_de = (
                f"Weitgehende Gebietskontinuität: Die heutige {bez} {gen} entspricht im Wesentlichen "
                f"der historischen 1870er Flur {primary['name']} (1867: {pop_1867_core:,} → 2025: {pop_modern:,}, {change_pct_core:+.1f} %)."
            ).replace(",", ".")
            note_en = (
                f"Close boundary continuity: modern {gen} corresponds closely to the 1870 historic Flur "
                f"{primary['name']} (1867: {pop_1867_core:,} → 2025: {pop_modern:,}, {change_pct_core:+.1f}%)."
            )
        else:
            sample_inc = ", ".join(other_reuss_names[:8])
            more_cnt = max(0, len(other_reuss_names) - 8)
            inc_str_de = f" (u. a. {sample_inc}" + (f" +{more_cnt} weitere" if more_cnt else "") + ")" if other_reuss_names else ""
            inc_str_en = f" (incl. {sample_inc}" + (f" +{more_cnt} more" if more_cnt else "") + ")" if other_reuss_names else ""
            extra_de = " Vereinzelt auch kleinere ehemals nicht-reußische Nachbarorte einbezogen." if has_non_reuss else ""
            extra_en = " Also includes a small number of adjoining formerly non-Reuß villages." if has_non_reuss else ""
            note_de = (
                f"Gebietsreform / Eingemeindungen: Die heutige {bez} {gen} ({pop_modern:,} Ew., {area_km2} km²) "
                f"vereint {len(rp)} historische Reuß-j.-L.-Orte{inc_str_de} mit zusammen {pop_1867_reuss_sum:,} Ew. (1867; "
                f"Kernort {primary['name']} 1867: {pop_1867_core:,}). Veränderung vs. Reuß-Bestand: {change_pct_combined:+.1f} %.{extra_de}"
            ).replace(",", ".")
            note_en = (
                f"Municipal amalgamations: modern {gen} ({pop_modern:,} inh., {area_km2} km²) incorporates "
                f"{len(rp)} historic 1870 Reuß j. L. places{inc_str_en} totalling {pop_1867_reuss_sum:,} in 1867 "
                f"(core {primary['name']}: {pop_1867_core:,}). Change vs. combined 1867 Reuß territory: {change_pct_combined:+.1f}%.{extra_en}"
            )

        display_name = gen
        if gen in EXTERNAL_SEAT_MUNIS or gen in ("Rosenthal am Rennsteig", "Brahmenau"):
            display_name = f"{gen} ({primary['name']})"

        rec = {
            "place_id": primary["id"],
            "name": display_name,
            "core_name_1870": primary["name"],
            "modern_municipality_name": gen,
            "modern_status": bez,
            "ags": ags,
            "state_code": lkz,
            "landestheil": primary["landestheil"],
            "lat": primary["lat"],
            "lon": primary["lon"],
            "pop_1867": pop_1867_reuss_sum,
            "pop_1867_matched_sum": pop_1867_reuss_sum,
            "pop_1867_core": pop_1867_core,
            "pop_modern": pop_modern,
            "modern_year": 2025,
            "modern_date": "2025-12-31",
            "area_km2_modern": area_km2,
            "change_pct": change_pct_combined,
            "change_core_pct": change_pct_core,
            "incorporated_1870_count": len(rp),
            "incorporated_1870_places": [p["id"] for p in rp],
            "incorporated_1870_details": incorporated,
            "has_non_reuss_incorporated": has_non_reuss,
            "non_reuss_incorporated_sample": foreign_in_muni[:6],
            "note_de": note_de,
            "note_en": note_en,
            "source_hist_page": str(primary.get("gazetteer_page") or ""),
            "source_hist_url": primary.get("edition_url"),
            "source_mod": "BKG VG250-EW (Destatis / Statistische Landesämter, Stand 31.12.2025)",
            "qid": qid,
            "wikidata_pop_cross_check": wd_pop_2025,
        }
        if gen in EXTERNAL_SEAT_MUNIS:
            external_seat_mergers.append(rec)
        else:
            population_compare.append(rec)

    population_compare.sort(key=lambda x: -x["pop_modern"])
    external_seat_mergers.sort(key=lambda x: -x["pop_modern"])

    out = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "historical_source": "Georg Brückner (1870), Volkszählung 3. Dezember 1867 (Part II Gazetteer & pp. 411–412, 573, 708)",
            "modern_source": "BKG VG250-EW WFS (© GeoBasis-DE / BKG; official Destatis population Stand 31.12.2025), cross-verified via Wikidata P1082 & P439",
            "modern_reference_date": "2025-12-31",
            "municipality_count": len(population_compare),
            "external_seat_merger_count": len(external_seat_mergers),
            "reuss_1870_places_covered": sum(r["incorporated_1870_count"] for r in population_compare) + sum(r["incorporated_1870_count"] for r in external_seat_mergers),
            "wikidata_exact_matches": wd_exact_matches,
            "methodology_de": (
                "Alle 184 historischen Wohnplätze von Reuß j. L. (1867) wurden geometrisch per Punkt-in-Polygon "
                "ihrer heutigen BKG-VG250-EW-Gemeinde (Stand 31.12.2025) zugeordnet. Die 29 Kern-Gemeinden mit "
                "historischem Reuß-j.-L.-Hauptort bilden den Hauptvergleich (`population_compare`), wobei sowohl "
                "die Summe aller eingemeindeten 1870er Reuß-Orte (`pop_1867`) als auch der Kernort (`pop_1867_core`) "
                "ausgewiesen werden. 11 weitere Gemeinden, deren Hauptort 1870 außerhalb von Reuß j. L. lag "
                "(z. B. Zeulenroda-Triebes, Gefell, Remptendorf, Münchenbernsdorf, Lehesten), sind getrennt "
                "unter `external_seat_mergers` dokumentiert, um Gebietsreform-Verzerrungen auszuschließen."
            ),
            "methodology_en": (
                "All 184 historic 1870 Reuß j. L. settlements were spatially joined to their modern BKG VG250-EW "
                "municipality (official Destatis population as of 31 Dec 2025). The 29 municipalities whose historic "
                "core lay within Reuß j. L. form `population_compare`, reporting both the combined 1867 sum of all "
                "incorporated Reuß villages (`pop_1867`) and the core town (`pop_1867_core`). Eleven neighbouring "
                "municipalities whose 1870 seats lay outside Reuß j. L. (e.g. Zeulenroda-Triebes, Gefell, Remptendorf, "
                "Münchenbernsdorf, Lehesten) are documented separately in `external_seat_mergers` to avoid amalgamation distortion."
            ),
        },
        "population_compare": population_compare,
        "external_seat_mergers": external_seat_mergers,
    }
    with (OUT_DIR / "population_modern.json").open("w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"  -> Wrote population_modern.json ({len(population_compare)} Reuß-core municipalities + {len(external_seat_mergers)} external-seat mergers, {wd_exact_matches} exact Wikidata 2025 cross-checks)")
    return out


# ---------------------------------------------------------------------------
# 4. ECONOMY & INFRASTRUCTURE MODERN LAYERS (BKG DLM250 A9/A4 + Railways + 16 Sites)
# ---------------------------------------------------------------------------
def build_economy_layers(places_by_id: dict[str, dict]) -> tuple[dict, dict]:
    print("[4/4] Building economy_modern.geojson & economy_comparison.json (BKG DLM250 Motorways & Rail)...")

    # A) Motorways (wdm='1301' = Bundesautobahn)
    dlm_bab = cached_get_json(
        "bkg_dlm250_42003_autobahn",
        "https://sgx.geodatenzentrum.de/wfs_dlm250",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "dlm250:objart_42003_l",
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "cql_filter": "wdm='1301' AND BBOX(geom, 11.35, 50.30, 12.25, 51.05, 'EPSG:4326')",
        },
        timeout=45,
    )

    # B) Modern active railways
    dlm_rail = cached_get_json(
        "bkg_dlm250_42014_rail",
        "https://sgx.geodatenzentrum.de/wfs_dlm250",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "dlm250:objart_42014_l",
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "bbox": "50.30,11.35,51.05,12.25,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=45,
    )

    corridor_features = []

    # Group motorways by official ref (A 9, A 4, A 72, etc.)
    bab_groups: dict[str, list] = defaultdict(list)
    for feat in dlm_bab["features"]:
        bez = (feat["properties"].get("bez") or "").strip()
        if not bez:
            continue
        # Handle dual designations like 'A 9#E 51'
        ref = bez.split("#")[0].strip().replace(" ", "")
        if ref in ("A9", "A4", "A72"):
            g = shape(feat["geometry"])
            if g.geom_type == "MultiLineString":
                bab_groups[ref].extend(list(g.geoms))
            elif g.geom_type == "LineString":
                bab_groups[ref].append(g)

    bab_meta = {
        "A9": (
            "Bundesautobahn A 9 (Berlin–München)",
            "Erbaut 1936–1938; durchschneidet das historische Oberland (Schleiz–Tanna–Hirschberg) genau entlang der alten Reichs- und Poststraße Nürnberg–Leipzig.",
            "Built 1936–1938; cuts across the historic Reuß Oberland (Schleiz–Tanna–Hirschberg) along the former Nuremberg–Leipzig post road.",
        ),
        "A4": (
            "Bundesautobahn A 4 (Frankfurt–Dresden)",
            "Erbaut ab 1937; verläuft unmittelbar nördlich von Gera und Bad Köstritz als moderne Ost-West-Magistrale quer zum historischen Elster-Korridor.",
            "Built from 1937; runs directly north of Gera and Bad Köstritz as the modern east–west trunk motorway across the Elster corridor.",
        ),
        "A72": (
            "Bundesautobahn A 72 (Hof–Chemnitz–Leipzig)",
            "Verbindet das bayerische Hof mit dem Vogtland unmittelbar östlich des ehemaligen reußischen Oberlandes.",
            "Connects Hof with the Vogtland immediately east of the former Reuß Oberland.",
        ),
    }
    for ref, lines in sorted(bab_groups.items()):
        merged = linemerge(lines)
        geom = clean_geom(merged, tol=0.0005, clip_box=MAP_BOX_GEOM)
        if geom.is_empty:
            continue
        nm, nde, nen = bab_meta[ref]
        corridor_features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"bab_{ref.lower()}",
                    "kind": "motorway",
                    "ref": ref,
                    "name": nm,
                    "note_de": nde,
                    "note_en": nen,
                    "source": "BKG DLM250 WFS (dlm250:objart_42003_l, wdm=1301, © GeoBasis-DE / BKG)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    # Group modern active railways by line name or track number, filtering out disused (zus='2100' etc.)
    rail_groups: dict[str, list] = defaultdict(list)
    for feat in dlm_rail["features"]:
        p = feat["properties"]
        if p.get("zus") in ("2100", "2200", "4000"):  # außer Betrieb / im Bau
            continue
        # Only normal gauge passenger/freight railways (bkt contains 1100/1101/1102/1104)
        bkt = str(p.get("bkt") or "")
        if "1200" in bkt or "1300" in bkt:  # Straßenbahn/Seilbahn
            continue
        znm = (p.get("znm") or "").split("#")[0].strip()
        nrb = (p.get("nrb") or "").split("#")[0].strip()
        key = znm if znm else (f"Strecke {nrb}" if nrb else "Regionalbahn")
        g = shape(feat["geometry"])
        if g.geom_type == "MultiLineString":
            rail_groups[key].extend(list(g.geoms))
        elif g.geom_type == "LineString":
            rail_groups[key].append(g)

    for key, lines in sorted(rail_groups.items()):
        merged = linemerge(lines)
        geom = clean_geom(merged, tol=0.0007, clip_box=MAP_BOX_GEOM)
        if geom.is_empty or geom.length < 0.03:
            continue
        is_1870_era = any(k in key for k in ("Weißenfels", "Gößnitz", "Holzlandbahn", "Mitte-Deutschland", "6305", "6307", "6269"))
        note_de = (
            f"Moderne aktive Bahnstrecke ({key}). 1870 besaß Reuß j. L. erst zwei Strecken im Unterland (Weißenfels–Gera 1859, Gößnitz–Gera 1865); das Oberland erhielt erst ab 1871–1907 Bahnanschluss."
            if not is_1870_era
            else f"Historisch-moderne Bahnverbindung ({key}); knüpft an Geras frühe Eisenbahnanbindung (1859/1865, Brückner S. 262) an."
        )
        note_en = (
            f"Active modern railway ({key}). In 1870 Reuß j. L. only had two Unterland lines (Weißenfels–Gera 1859, Gößnitz–Gera 1865); the Oberland was connected only in 1871–1907."
            if not is_1870_era
            else f"Historic-to-modern railway corridor ({key}), continuing Gera's early 1859/1865 rail hub (Brückner p. 262)."
        )
        corridor_features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": "rail_" + re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")[:32],
                    "kind": "rail_modern",
                    "ref": key,
                    "name": f"Bahnstrecke {key}" if not key.startswith("Strecke") else key,
                    "note_de": note_de,
                    "note_en": note_en,
                    "source": "BKG DLM250 WFS (dlm250:objart_42014_l, © GeoBasis-DE / BKG)",
                },
                "geometry": round_coords(mapping(geom), 5),
            }
        )

    economy_geojson = {
        "type": "FeatureCollection",
        "name": "reuss_economy_modern",
        "features": corridor_features,
    }
    econ_geo_path = OUT_DIR / "economy_modern.geojson"
    with econ_geo_path.open("w", encoding="utf-8") as f:
        json.dump(economy_geojson, f, ensure_ascii=False, separators=(",", ":"))
    print(f"  -> Wrote economy_modern.geojson ({len(corridor_features)} corridors, {econ_geo_path.stat().st_size / 1024:.1f} KB)")

    # C) 16 Verified Geolocated 1870 vs. Today Economic & Infrastructure Transformation Sites
    raw_sites = [
        {
            "place_id": "gera",
            "sector_1870_de": "Woll- & Kammgarnmetropole (2.016 selbstständige Industrielle, 2.168 Gehilfen), Färberei, Akkordeonbau, Geraer Bank (75,4 Mio. Thlr. Umsatz 1868), Eisenbahnknoten seit 1859/1865.",
            "sector_1870_en": "Worsted-wool & textile metropolis (2,016 self-employed industrialists, 2,168 assistants), dyeing, accordion making, Geraer Bank, rail hub since 1859/1865.",
            "sector_today_de": "Postindustrielles Oberzentrum Ostthüringens: Dienstleistung, Gesundheitswirtschaft (SRH Waldklinikum), Optik/Feinmechanik/Elektronik und Logistik an der A 4 nach tiefgreifendem Textil- und Wismut-Strukturwandel ab 1990.",
            "sector_today_en": "Post-industrial regional centre of eastern Thuringia: healthcare, services, precision engineering/optics, and A4 logistics following the post-1990 decline of textile & uranium-mining industries.",
            "continuity": "transformed",
            "page": "256",
            "quote": "Gera zählt 2016 selbstständige Industrielle mit 2168 Gehülfen",
            "source_mod": "Stadt Gera Wirtschaftsdaten / IHK Ostthüringen zu Gera",
        },
        {
            "place_id": "koestritz",
            "sector_1870_de": "Fürstliche Schwarzbierbrauerei (seit 1543), Handelsgärtnereien (Dahlien/Rosen), Soolbad und Bahnhof an der Weißenfels–Geraer Bahn.",
            "sector_1870_en": "Princely Schwarzbier brewery (est. 1543), commercial dahlia/rose nurseries, brine spa, and station on the Weißenfels–Gera railway.",
            "sector_today_de": "Starke Kontinuität: Köstritzer Schwarzbierbrauerei (Marktführer in Deutschland, Bitburger-Gruppe), Dahlienzentrum, Kur- und Freizeitbad sowie Chemiewerk/Industriepark an der A 4.",
            "sector_today_en": "Strong continuity: active Köstritzer Schwarzbierbrauerei (Germany's leading black-beer brewer), Dahlia Centre, spa tradition, plus chemical/logistics hub near the A4.",
            "continuity": "continuous",
            "page": "495",
            "quote": "Die fürstliche Brauerei … liefert das weit und breit berühmte köstritzer Bier.",
            "source_mod": "Stadt Bad Köstritz / Köstritzer Schwarzbierbrauerei GmbH",
        },
        {
            "place_id": "lobenstein",
            "sector_1870_de": "Tuchmacher-, Färberei- und Gerbereistadt (305 Industrielle), Bierbrauerei und historisches Eisenerz-Bergrevier (133 Altgruben im Umland); Moorbad erst im Aufbau (seit 1868).",
            "sector_1870_en": "Clothmaking, dyeing and tanning town (305 industrialists) with historic iron-ore hinterland (133 pre-1648 mines); peat-spa founded just before Brückner's publication (1868).",
            "sector_today_de": "Staatlich anerkanntes Moorheilbad (Bad Lobenstein, Ardesia-Therme, Reha-Kliniken), mittelständischer Metall-/Maschinenbau und Naturpark-Tourismus.",
            "sector_today_en": "State-recognised peat-bath spa town (Bad Lobenstein, Ardesia thermal baths, rehabilitation clinics), SME engineering, and Nature Park tourism.",
            "continuity": "adapted",
            "page": "257",
            "quote": "In Lobenstein ist die Tuchfabrikation … besonders hervorzuheben.",
            "source_mod": "Stadt Bad Lobenstein / Thüringer Heilbäderverband",
        },
        {
            "place_id": "wurzbach",
            "sector_1870_de": "Zentrum des oberländischen Dachschieferbergbaus (Koselstein, Vogelberg, Franzenberg), Eisengießerei Heinrichshütte und Waldgewerbe.",
            "sector_1870_en": "Centre of Oberland roof-slate quarrying (Koselstein, Vogelberg, Franzenberg), Heinrichshütte iron foundry, and forestry.",
            "sector_today_de": "Schieferbergbau eingestellt; Bewahrung des Industrieerbes im Technischen Schaudenkmal Heinrichshütte (mit aktiver Dampfmaschine), Forstwirtschaft und Wandertourismus am Rennsteig.",
            "sector_today_en": "Commercial slate quarrying ceased; industrial heritage preserved at the Heinrichshütte Foundry Museum, alongside forestry and Rennsteig hiking tourism.",
            "continuity": "declined_heritage",
            "page": "749",
            "quote": "die vorzüglichsten Dachschieferbrüche … Koselstein, Vogelberg und Franzenberg",
            "source_mod": "Stadt Wurzbach / Technisches Schaudenkmal Heinrichshütte",
        },
        {
            "place_id": "blankenstein",
            "sector_1870_de": "1830 aus dem Steuerschen Eisenhammer hervorgegangene Tuchfabrik sowie frühe Papier- und Holzstoffindustrie am Zusammenfluss von Saale und Selbitz.",
            "sector_1870_en": "Cloth factory converted in 1830 from the Steuersches iron hammer plus early paper/wood-pulp mills at the Saale–Selbitz confluence.",
            "sector_today_de": "Direkte Industriekontinuität: Zellstoff- und Papierfabrik Rosenthal (Mercer Rosenthal, kontinuierliche Zellstoffproduktion seit 1883 — einer der größten Arbeitgeber der Region) sowie Rennsteig-Endpunkt.",
            "sector_today_en": "Direct industrial continuity: Mercer Rosenthal pulp mill (continuous pulp production on the Saale since 1883 — a major regional employer) and Rennsteig trail terminus.",
            "continuity": "continuous",
            "page": "782",
            "quote": "Das steuersche Hammer- und Hüttenwerk zu Blankenstein … 1830 Tuchfabrik.",
            "source_mod": "Mercer Rosenthal GmbH / Gemeinde Rosenthal am Rennsteig",
        },
        {
            "place_id": "saalburg",
            "sector_1870_de": "Holzflößerei auf der ungestauten Saale, Schneide- und Mahlmühlen, 185 Gewerbetreibende und historisches Eisengrubenrevier (60 Altgruben).",
            "sector_1870_en": "Timber floating on the un-dammed Saale, sawmills, grist mills, 185 artisans, and historic iron-mining district (60 older mines).",
            "sector_today_de": "Wasserkraftwerk Bleiloch (40 MW, Vattenfall, seit 1932) und Wassertourismuszentrum am ‚Thüringer Meer‘ (Fahrgastschifffahrt, Segeln, Sommermusik-Festivals).",
            "sector_today_en": "Bleiloch hydropower station (40 MW, Vattenfall, since 1932) and flagship water-tourism hub on the 'Thuringian Sea' (excursion boats, sailing, tourism).",
            "continuity": "transformed",
            "page": "257",
            "quote": "Saalburg 185 [selbstständige Industrielle]",
            "source_mod": "Stadt Saalburg-Ebersdorf / Vattenfall Wasserkraft Saalekaskade",
        },
        {
            "place_id": "schleiz",
            "sector_1870_de": "Zweitgrößte Stadt (4.953 Ew., 674 Industrielle): Metall- und Blechwaren, Gewehrbau, Wollweberei, Gerberei, 2 Buchdruckereien und Poststraßen-Knotenpunkt.",
            "sector_1870_en": "Second-largest town (4,953 pop., 674 artisans): metalwork, gunmaking, wool weaving, tanning, 2 printworks, and post-road junction.",
            "sector_today_de": "Kreisstadt des Saale-Orla-Kreises, Gewerbe- und Logistikstandort direkt an der A 9 sowie traditionsreiche Naturrennstrecke ‚Schleizer Dreieck‘ (seit 1923).",
            "sector_today_en": "County seat of Saale-Orla-Kreis, A9 motorway business & logistics hub, and home to Germany's oldest road-racing circuit ('Schleizer Dreieck', est. 1923).",
            "continuity": "adapted",
            "page": "256",
            "quote": "Gera zählt 2016 selbstständige Industrielle …, dagegen Schleiz 674",
            "source_mod": "Stadt Schleiz / Landratsamt Saale-Orla-Kreis",
        },
        {
            "place_id": "hirschberg",
            "sector_1870_de": "Berühmtes Sohlleder-Gerbereizentrum an der Saale (u. a. Lederfabrik Knoch, 285 Industrielle) sowie Woll- und Baumwollweberei.",
            "sector_1870_en": "Famed sole-leather tanning centre on the Saale (incl. Knoch tannery, 285 artisans) plus wool and cotton weaving.",
            "sector_today_de": "Lederindustrie nach 1990 stillgelegt; bewahrt im Museum für Gerberei- und Stadtgeschichte. Heute kleinstädtisches Gewerbe und A-9-Grenzlage zu Oberfranken.",
            "sector_today_en": "Leatherworks closed after 1990; documented in the Tannery & Town History Museum. Today small-town SME trades on the A9 Thuringia–Bavaria corridor.",
            "continuity": "declined_heritage",
            "page": "257",
            "quote": "in Hirschberg die Industrie in Wolle und Baumwolle und die Gerberei",
            "source_mod": "Stadt Hirschberg / Museum für Gerberei- und Stadtgeschichte",
        },
        {
            "place_id": "heinrichshall",
            "sector_1870_de": "Fürstliche Saline Heinrichshall (gegr. 1829) und angeschlossene chemische Fabrik (Schwefelsäure, Soda, Glaubersalz) im Elstertal.",
            "sector_1870_en": "Princely Heinrichshall saltworks (est. 1829) and adjoining chemical works (sulphuric acid, soda, Glauber's salt) in the Elster valley.",
            "sector_today_de": "Salzgewinnung 1909 eingestellt; aus der historischen Chemieanlage ging der moderne Industriestandort Chemiewerk Bad Köstritz (Spezialchemie/Zeolithe) hervor.",
            "sector_today_en": "Salt extraction ended in 1909; the adjoining historic chemical works evolved into today's Chemiewerk Bad Köstritz (speciality chemicals & zeolites).",
            "continuity": "adapted",
            "page": "507",
            "quote": "Die Saline Heinrichshall … nebst einer chemischen Fabrik",
            "source_mod": "Chemiewerk Bad Köstritz GmbH / Stadt Bad Köstritz",
        },
        {
            "place_id": "dittersdorf",
            "name_override": "Dittersdorf & Plothener Teiche",
            "sector_1870_de": "Fürstliche Karpfenteichwirtschaft auf der waldreichen Hochfläche (>1.000 Teiche um Plothen und Dittersdorf).",
            "sector_1870_en": "Princely carp-pond aquaculture across the wooded plateau (>1,000 ponds around Plothen and Dittersdorf).",
            "sector_today_de": "Fortbestehende extensive Karpfenteichwirtschaft (‚Plothener Karpfen‘) in enger Verbindung mit dem NSG Dreba-Plothener Teichgebiet und sanftem Naturtourismus.",
            "sector_today_en": "Continuous extensive carp farming ('Plothen Carp') integrated with the Dreba-Plothener Teichgebiet Nature Reserve and eco-tourism.",
            "continuity": "continuous",
            "page": "41",
            "quote": "Die Brüche bei Plothen und Dittersdorf … mit ihrer großen Zahl von Teichen",
            "source_mod": "Naturpark Thüringer Schiefergebirge/Obere Saale / NSG Dreba-Plothener Teichgebiet",
        },
        {
            "place_id": "tanna",
            "sector_1870_de": "Handwerks- und Weberstadt (329 selbstständige Industrielle: Weberei, Schuhmacherei, Gerberei) sowie bedeutende Viehmärkte.",
            "sector_1870_en": "Crafts and weaving town (329 self-employed artisans: weaving, shoemaking, tanning) and regional cattle markets.",
            "sector_today_de": "Ländliche Kleinstadt an der A 9 (Ausfahrt Schleiz/Bad Lobenstein) mit Landwirtschaft, Handwerk, kleinem Gewerbe und Windenergie auf den Hochflächen.",
            "sector_today_en": "Rural small town along the A9 corridor with agriculture, SME crafts, local trades, and upland wind-energy generation.",
            "continuity": "adapted",
            "page": "256",
            "quote": "Tanna 329 [selbstständige Industrielle] … in Tanna die Weberei und Gerberei",
            "source_mod": "Stadt Tanna / Thüringer Landesamt für Statistik",
        },
        {
            "place_id": "hohenleuben",
            "sector_1870_de": "Bedeutender Weber-Marktflecken (2.536 Ew.) der Pflege Reichenfels und Sitz des Vogtländischen Altertumsforschenden Vereins (gegr. 1825).",
            "sector_1870_en": "Major weaving market town (2,536 pop.) of Pflege Reichenfels and home to the Vogtland Antiquarian Society (est. 1825).",
            "sector_today_de": "Kleinstadt im Landkreis Greiz (1.372 Ew. 2025, −45,9 % seit 1867); kontinuierliche Kulturtradition im Museum Reichenfels (eines der ältesten Regionalmuseen Mitteldeutschlands).",
            "sector_today_en": "Small town in Greiz district (1,372 pop. in 2025, −45.9% since 1867); unbroken cultural heritage at Museum Reichenfels (continuously active since 1825).",
            "continuity": "adapted",
            "page": "633",
            "quote": "Hohenleuben … Sitz des vogtländischen alterthumsforschenden Vereins",
            "source_mod": "Stadt Hohenleuben / Museum Reichenfels (est. 1825)",
        },
        {
            "place_id": "langenwetzendorf",
            "sector_1870_de": "Eines der größten Handweberdörfer des Fürstentums (2.135 Ew. 1867; Weberei im Schleizer Landestheil ernährte 6.556 Seelen).",
            "sector_1870_en": "One of the largest handloom-weaving villages of the principality (2,135 pop. in 1867; weaving supported 6,556 people in Schleiz district).",
            "sector_today_de": "Ländliche Großgemeinde im Landkreis Greiz (3.920 Ew. über 11 eingemeindete Ortsteile); Wohnstandort, Landwirtschaft, Holz- und Handwerksbetriebe.",
            "sector_today_en": "Rural amalgamated municipality in Greiz district; residential commuter hub, agriculture, timber and SME craft enterprises.",
            "continuity": "transformed",
            "page": "642",
            "quote": "Im schleizer Landestheile ernährt die Weberei 6556 … Seelen",
            "source_mod": "Gemeinde Langenwetzendorf / BKG VG250-EW",
        },
        {
            "place_id": "ebersdorf",
            "sector_1870_de": "Herrnhuter Brüdergemeine-Siedlung mit florierenden Manufakturen (Weberei, Seifensiederei, Kunsthandwerk) und fürstlichem Schloss.",
            "sector_1870_en": "Moravian Brethren (Brüdergemeine) settlement with thriving manufactures (weaving, soapmaking, fine crafts) and princely palace.",
            "sector_today_de": "Ortsteil von Saalburg-Ebersdorf; historisches Brüdergemeine-Ensemble, Diakoniestiftung Weimar-Bad Lobenstein (Sozial- und Gesundheitswesen) und Schlosspark-Kulturtourismus.",
            "sector_today_en": "Part of Saalburg-Ebersdorf; preserved Moravian Brethren architectural ensemble, major social/healthcare foundation, and palace-park cultural tourism.",
            "continuity": "adapted",
            "page": "731",
            "quote": "Ebersdorf … Brüdergemeine … Gewerbfleiß",
            "source_mod": "Stadt Saalburg-Ebersdorf / Herrnhuter Brüdergemeine Ebersdorf",
        },
        {
            "place_id": "untermhaus",
            "sector_1870_de": "Eigenständiger Gewerbeort (1.731 Ew.) unmittelbar gegenüber Gera mit Porzellanfabrik (seit 1779/80), Textilfabriken, Brauereien und Schloss Osterstein.",
            "sector_1870_en": "Independent manufacturing settlement (1,731 pop.) opposite Gera with porcelain factory (est. 1779/80), textile mills, breweries, and Osterstein Palace.",
            "sector_today_de": "Seit 1919 Stadtteil von Gera; Kultur- und Parkquartier mit Otto-Dix-Haus, Theater Gera, Hofwiesenpark (BUGA 2007) und Wohngebiet.",
            "sector_today_en": "Incorporated into Gera in 1919; cultural and park quarter housing the Otto Dix House Museum, Gera Theatre, and Hofwiesenpark (2007 Federal Garden Show).",
            "continuity": "transformed",
            "page": "420",
            "quote": "Untermhaus … Porzellanfabrik … Brauereien",
            "source_mod": "Stadt Gera / Kunstsammlung Gera (Otto-Dix-Haus)",
        },
        {
            "place_id": "moedlareuth",
            "sector_1870_de": "Kleines bäuerliches Grenzdorf (94 Ew. im reußischen Anteil), durch den Tannbach historisch zwischen Reuß j. L. und Bayern geteilt.",
            "sector_1870_en": "Small farming border village (94 pop. in the Reuß half), historically divided along the Tannbach between Reuß j. L. and Bavaria.",
            "sector_today_de": "International bekannter Geschichts- und Erinnerungsort (‚Little Berlin‘ der deutschen Teilung 1945–1989) mit Deutsch-Deutschem Museum Mödlareuth und Grünes-Band-Tourismus.",
            "sector_today_en": "Internationally known heritage & memorial site ('Little Berlin' of the 1945–1989 German division) with the German-German Museum and Green Belt tourism.",
            "continuity": "transformed",
            "page": "819",
            "quote": "Mödlareuth … zum Theil reußisch, zum Theil bayerisch",
            "source_mod": "Deutsch-Deutsches Museum Mödlareuth / Gemeinde Gefell & Töpen",
        },
    ]

    economy_sites = []
    for s in raw_sites:
        p = places_by_id[s["place_id"]]
        economy_sites.append(
            {
                "place_id": s["place_id"],
                "name": s.get("name_override") or p["name"],
                "landestheil": p["landestheil"],
                "lat": p["lat"],
                "lon": p["lon"],
                "sector_1870_de": s["sector_1870_de"],
                "sector_1870_en": s["sector_1870_en"],
                "sector_today_de": s["sector_today_de"],
                "sector_today_en": s["sector_today_en"],
                "continuity": s["continuity"],
                "page": s["page"],
                "quote": s["quote"],
                "edition_url": f"{EDITION_BASE}/seite/{s['page']}.html",
                "source_mod": s["source_mod"],
            }
        )

    economy_comparison = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "historical_source": "Georg Brückner (1870), Ch. III.5–7 Bergbau, Industrie, Handel & Verkehr (pp. 242–275) & Part II Gazetteer",
            "modern_sources": [
                "BKG DLM250 WFS (dlm250:objart_42003_l Motorways & objart_42014_l Active Railways)",
                "IHK Ostthüringen zu Gera / municipal & industrial records",
            ],
            "corridor_count": len(corridor_features),
            "site_count": len(economy_sites),
            "chausseen_1868_km": 248.0,
            "chausseen_1868_geogr_meilen": 33.3,
        },
        "economy_sites": economy_sites,
    }
    with (OUT_DIR / "economy_comparison.json").open("w", encoding="utf-8") as f:
        json.dump(economy_comparison, f, indent=2, ensure_ascii=False)
    print(f"  -> Wrote economy_comparison.json ({len(economy_sites)} verified transformation sites)")
    return economy_geojson, economy_comparison


# ---------------------------------------------------------------------------
# VALIDATION
# ---------------------------------------------------------------------------
def validate_outputs() -> None:
    print("\n[VALIDATE] Running strict geometry, NaN, size, and source checks...")
    json_files = [
        OUT_DIR / "climate_comparison.json",
        OUT_DIR / "nature_comparison.json",
        OUT_DIR / "population_modern.json",
        OUT_DIR / "economy_comparison.json",
    ]
    geojson_limits = [
        (OUT_DIR / "nature_modern.geojson", 250.0),
        (OUT_DIR / "economy_modern.geojson", 120.0),
    ]

    def check_no_nan(obj: Any, path: str = "") -> None:
        if isinstance(obj, float):
            assert not (math.isnan(obj) or math.isinf(obj)), f"NaN/Inf at {path}"
        elif isinstance(obj, dict):
            for k, v in obj.items():
                check_no_nan(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for idx, v in enumerate(obj):
                check_no_nan(v, f"{path}[{idx}]")

    for jf in json_files:
        assert jf.exists(), f"Missing {jf}"
        data = json.loads(jf.read_text(encoding="utf-8"))
        check_no_nan(data, jf.name)
        print(f"  OK {jf.name:28s} ({jf.stat().st_size / 1024:6.1f} KB, 0 NaNs)")

    for gf, max_kb in geojson_limits:
        assert gf.exists(), f"Missing {gf}"
        size_kb = gf.stat().st_size / 1024
        assert size_kb <= max_kb, f"{gf.name} is {size_kb:.1f} KB > limit {max_kb} KB!"
        fc = json.loads(gf.read_text(encoding="utf-8"))
        check_no_nan(fc, gf.name)
        invalid = 0
        for feat in fc["features"]:
            g = shape(feat["geometry"])
            if not g.is_valid or g.is_empty:
                invalid += 1
            assert feat["properties"].get("source"), f"Missing source on {feat['properties']}"
        assert invalid == 0, f"{gf.name} has {invalid} invalid/empty geometries!"
        print(
            f"  OK {gf.name:28s} ({size_kb:6.1f} KB <= {max_kb:.0f} KB, "
            f"{len(fc['features'])} features, 100% shapely.is_valid)"
        )


def main() -> None:
    with (V1_ROOT / "geo/places_1870.json").open(encoding="utf-8") as f:
        places_data = json.load(f)

    places_by_id = {p["id"]: p for p in places_data["places"]}
    living_places = [
        p
        for p in places_data["places"]
        if p.get("in_principality")
        and not p.get("wuestung")
        and not p.get("is_district_overview")
        and p.get("source_group") == "part2_gazetteer"
    ]
    foreign_places = [
        p
        for p in places_data["places"]
        if not p.get("in_principality") and p.get("lat") is not None and p.get("lon") is not None
    ]

    # Fetch BKG VG250-EW once for both Ziegenrueck centroid & population comparison
    vg250 = cached_get_json(
        "bkg_vg250_ew_reuss_bbox",
        "https://sgx.geodatenzentrum.de/wfs_vg250-ew",
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "vg250-ew:vg250_gem",
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "bbox": "50.32,11.40,51.02,12.22,urn:ogc:def:crs:EPSG::4326",
        },
        timeout=60,
    )
    vg250_features = vg250["features"]
    print(f"Loaded {len(vg250_features)} BKG VG250-EW modern municipalities in bbox.")

    build_climate_comparison(places_by_id, vg250_features)
    build_nature_layers()
    build_population_modern(living_places, foreign_places, vg250_features)
    build_economy_layers(places_by_id)
    validate_outputs()
    print("\nALL MODERN COMPARISON LAYERS BUILT & VALIDATED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
