# Reuss 1870 Historical GIS Atlas v2 (Opus Magnum) — Architecture & Data Contract

## Core Goals
1. **Dramatically Higher Geographic Resolution & Organic Shapes**:
   - Replace straight-line Voronoi Fluren with **organic historical *Gemarkung* / *Ortsteil* boundaries** from OSM (`overpass.kumi.systems`), strictly constrained to **1870 historical membership** (preserving the Röpsen enclave hole, Gera-Lichtenberg exclave, Pflege Reichenfels two-part geometry, Burgk/Remptendorf Reuß ä. L. boundary, Prussian Gefell/Sparnberg notches, and Bavarian Saale frontier).
   - Add **high-resolution Terrarium DEM `z=11` (~45 m) multi-directional Swiss-style Shaded Relief (*Schummerung*)** (`site/img/hillshade_light.webp` & `site/img/hillshade_dark.webp`), **50 m Topographic Contours** (`geo/contours_50m.geojson`), and an embedded **140×140 DEM Elevation Grid** (`geo/dem_grid.json`) for live custom map transect/profiling.
   - Replace blocky forest polygons with **organic real woodland polygons** (`geo/forests_organic_1870.geojson`) clipped/attributed to Brückner's 26 historic 1870 *Forsteien*.
2. **Verified Modern Comparison Layer (`1870 vs. Heute`)**:
   - **Weather & Climate**: 1991–2020 ERA5 normals (`archive-api.open-meteo.com`) for all 9 Brückner climate stations vs. Brückner's 1856–1867 observations (verified warming delta in °C, precipitation, frost days).
   - **Nature & Landscape**: Real polygons of 20th-century Saale reservoirs (**Bleilochtalsperre 1932**, **Hohenwartetalsperre 1942**), modern protected areas (*Naturpark Thüringer Schiefergebirge/Obere Saale*, *NSG Plothener Teiche*, *NSG Heinrichstein*, etc.), and wildlife extirpation-vs-return status.
   - **Population**: Verified modern official population (Wikidata/BKG VG250, 2022–2024) vs. Brückner 1867 census (noting municipal amalgamations transparently).
   - **Economy & Infrastructure**: Modern A9/A4 motorways, modern rail network, and verified modern economic continuity/transformation sites (Gera, Schleiz, Bad Lobenstein, Wurzbach, Bad Köstritz, Blankenstein).
3. **Elevated Cartographic Design & Deep Map Click Interactivity**:
   - Full-bleed edge-to-edge archival map canvas with sleek floating translucent rag-paper panels (3-tab Layer Studio: `Tafeln` / `Ebenen` / `Suche & Filter`), **draggable Split-Screen Swipe Curtain (`1870 | Heute`)**, **Click-Anywhere Multi-Layer Spatial Drill-Down**, **Custom Interactive Measure & Elevation Profile Tool (`km` + 1870 `geogr. Meilen` & `Wegstunden`)**, upgraded 5-tab Analytics Dock (including dedicated `1870 vs. Heute` tab), and strict `edition-ui` zero-AI-slop aesthetics.
   - Offline `file://` AND GitHub Pages HTTPS parity (`site/data/atlas_v2_bundle.js` -> `window.REUSS_ATLAS_V2`).

## Directory & Ownership
- Read-only verified 1870 sources: `C:\Users\totom\Projects\reuss-historischer-atlas\data\`, `C:\Users\totom\Projects\reuss-historischer-atlas\geo\`, `C:\Users\totom\Projects\reuss-edition\data\`.
- Project root: `C:\Users\totom\Projects\reuss-historischer-atlas-v2` (NEVER modify v1 `reuss-gis-atlas` or `reuss-historischer-atlas`!).

| Worker | Owned Files |
|---|---|
| `highres-cartographer` | `geo/`, `site/img/`, `scripts/build_highres_geo.py` |
| `modern-data-researcher` | `data/modern/`, `scripts/fetch_modern_layers.py` |
| `atlas-compiler-v2` | `scripts/compile_v2_bundle.py`, `data/atlas_v2_bundle.json`, `data/validation_report.json`, `site/data/` |
| `design-interaction-lead` | `DESIGN.md`, `site/index.html`, `site/css/`, `site/js/`, `site/vendor/`, `site/.nojekyll`, `scripts/build_site.py` |
| `qa-publisher-v2` | `README.md`, `LICENSE`, `tools/qa_verify.mjs`, git repo & GitHub Pages (`Maelkolb/reuss-historischer-atlas-v2`) |

## Compiled Bundle Contract (`window.REUSS_ATLAS_V2`)
Extends the v1 `REUSS_ATLAS` contract seamlessly while adding:
- `basemap.hillshade`: `{light_url: "img/hillshade_light.webp", dark_url: "img/hillshade_dark.webp", bounds: [[south, west], [north, east]], attribution: "..."}`
- `basemap.contours_50m`: `FeatureCollection` of 50 m topographic contours (`elev_m`, `index: bool`)
- `basemap.dem_grid`: `{bounds: [south, west, north, east], rows: 140, cols: 140, elev_m: [int...]}` (compact row-major integer array for instant client-side custom elevation profiling!)
- `polygons.fluren_1870`: **organic** 177 village Fluren with `shape_source` (`osm_ortsteil` | `osm_subdivided` | `voronoi_clipped`) + all 1870 & modern attributes
- `polygons.forests_organic_1870`: **organic OSM woodland polygons** attributed to Brückner's 26 *Forsteien* (`revier_id`, `name_de`, `landestheil`, `tree_class`, `morgen_1870`, `quote`, `edition_url`)
- `polygons.territories_1870`, `justizaemter_1870`, `parochien_1870`, `geology_1870`, `dialect_zones_1870`: all cleanly dissolved from the new **organic** `fluren_1870` (`sym_diff == 0`)
- `modern`:
  - `climate_stations`: `[{place_id, name, lat, lon, elev_m, hist_period, hist_mean_c, hist_jan_c, hist_jul_c, hist_precip_mm, mod_period: "1991–2020", mod_mean_c, mod_jan_c, mod_jul_c, mod_precip_mm, mod_frost_days, mod_summer_days, delta_mean_c, source_hist_page, source_hist_url, source_mod}]`
  - `nature_polygons`: `FeatureCollection` (`kind`: `reservoir_1932` | `reservoir_1942` | `naturpark` | `nsg_reserve`, `name`, `year_est`, `area_km2`, `impact_1870_de`, `impact_1870_en`, `source`)
  - `nature_wildlife_compare`: `[{species_de, species_en, latin, status_1870_de, status_1870_en, year_extirpated, status_today_de, status_today_en, trend, place_ids, page, edition_url}]`
  - `population_compare`: `[{place_id, name, landestheil, lat, lon, pop_1867, pop_modern, modern_year, change_pct, note_de, note_en, source_mod, qid}]`
  - `economy_corridors`: `FeatureCollection` (`kind`: `motorway` | `rail_modern`, `ref`, `name`, `note_de`, `note_en`)
  - `economy_sites`: `[{place_id, name, lat, lon, sector_1870_de, sector_1870_en, sector_today_de, sector_today_en, continuity, page, edition_url, source_mod}]`
- `plates`: 9 curated plates (**I–VIII Historical** + **IX. 1870 vs. Heute: Wandel von Klima, Natur, Bevölkerung & Wirtschaft**).
