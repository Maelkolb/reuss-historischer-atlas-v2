# Reuß j. L. 1870 — Historical GIS Atlas

Live atlas: https://maelkolb.github.io/reuss-historischer-atlas-v2/

This repository holds an interactive historical GIS atlas of the Principality of Reuß jüngerer Linie (*Fürstenthum Reuß j. L.*) around 1870, compiled from Georg Brückner's *Volks- und Landeskunde des Fürstenthums Reuß j. L.* (Gera, 1870) and paired with a modern comparison layer for present-day Thuringia. Each place, boundary polygon, verbatim quotation, and thematic observation links to its source page in the [Thuringia Digital Edition](https://maelkolb.github.io/Thuringia-digital-edition/) across 393 cited pages of Brückner's text.

## Scope and historical spatial reconstruction

In 1870, the principality comprised three geographically separated parts: the northern *Landestheil* Gera (with the Gera-Lichtenberg exclave and the two-part *Pflege Reichenfels*, enclosing the Saxe-Altenburg enclave of Röpsen), the central *Landestheil* Schleiz, and the southern *Landestheil* Lobenstein-Ebersdorf across the Thuringian Slate Mountains and Franconian Forest.

The spatial reconstruction covers 177 village *Fluren* (855.75 km²) and 269 place dossiers. External borders follow 1870 territorial membership along Reuß älterer Linie (Burgk and Remptendorf), the Prussian notches at Gefell and Sparnberg, and the Bavarian Saale frontier.

- Village *Fluren* (`fluren_1870_organic.geojson`): 76 polygons derive directly from OpenStreetMap *Ortsteil* and *Gemarkung* boundaries, 75 are subdivided from larger OpenStreetMap administrative units where 1870 villages were later amalgamated, and 26 use terrain- and stream-weighted Dijkstra partitioning (*hydro-ridge Voronoi*) where contemporary boundaries no longer reflect historical divisions.
- Dissolved administrative and natural zones: the 5 territories, 8 *Justizämter*, 70 *Parochien*, 8 geognostic formations, and 3 dialect zones are dissolved from the organic *Fluren* union (symmetric difference 0.01 km² or less).
- Shaded relief and elevation data: multi-directional Swiss-style shaded relief (*Schummerung*) is rendered from AWS Terrarium DEM tiles at zoom level 11 (~45 m ground sampling; illumination NW 315° at 55%, WNW 285° at 25%, N 355° at 20%, vertical exaggeration 2.2×) into light and dark WebP overlays (`site/img/hillshade_light.webp`, `site/img/hillshade_dark.webp`). Topographic contours at 50 m intervals (`contours_50m.geojson`) and an embedded 140×140 integer DEM grid (130–784 m) support live terrain profiling in the browser.
- Woodlands and hydrography: 26 organic *Forstreviere* woodland polygons (324.6 km², 38.4% forest cover) are clipped from OpenStreetMap woodland geometry and attributed to Brückner's forestry districts, alongside 47 rivers and named streams and 220 historical ponds (including the Plothen pond plateau, with 20th-century reservoirs omitted from the 1870 base).

Census counts match Brückner's printed 3 December 1867 totals: 38,147 inhabitants in Gera (159.3 km⁻²), 27,368 in Schleiz (87.2 km⁻²), and 22,359 in Lobenstein-Ebersdorf (73.9 km⁻²). The thematic point layers compile 2,455 records, including 257 elevation benchmarks, 158 flora and fauna entries, 145 mills and industrial sites, 51 mines and iron hammers, 381 institutions and monuments, 147 *Wüstungen* and legends, and 1,111 dated historical events between 999 and 1870.

## Modern comparison layer (1870 vs. Heute)

Plate IX and the *1870 vs. Heute* analytics tab compare Brückner's 1870 baseline with contemporary open datasets.

| Theme | 1870 baseline (Brückner) | Modern dataset | Coverage |
|---|---|---|---|
| Climate | 9 observation stations, pp. 55–58 (°R × 1.25) | Open-Meteo ECMWF ERA5 daily normals (1991–2020) | 9 stations (+3 supplementary Oberland towns) |
| Nature and reservoirs | Free-flowing Saale, medieval ponds, fauna (pp. 34–45, 82–90) | BKG DLM250 WFS reservoirs & BfN Schutzgebiete WFS; TLUBN/BfN wildlife | 26 polygons (5 reservoirs, 2 nature parks, 17 NSG, 2 FFH), 12 species |
| Population | 3 December 1867 census (184 settlements) | BKG VG250-EW WFS (Destatis 31 December 2025), verified via Wikidata P439/P1082 | 29 Reuß-core municipalities (+11 external-seat mergers) |
| Economy and transport | 1859–1871 rail, 248 km Chausseen, textile/slate/iron trades | BKG DLM250 WFS motorways & active rail; regional records | 23 corridors (A4, A9, A72, 20 rail lines) & 16 economic sites |

Two methodological safeguards are built into both the data schema and the map interface:

1. Climate source criticism: Brückner regarded only three observation series as reliable multi-year records. From his mid-19th-century baseline to the 1991–2020 ERA5 normal, Gera rose by +1.18 °C (1856–1867), Hohenleuben by +0.96 °C (1854–1860), and Ziegenrück by +1.98 °C (1848–1856); the mean change across those three stations is +1.37 °C. For the six shorter or unshielded Oberland series (Schleiz, Rothenacker, Stelzen, Grumbach, Lobenstein, Saalburg), Brückner noted upward thermometer bias on pages 57–58; those stations carry an asterisk and dashed muted styling on the map and in the climate chart.
2. Municipal amalgamations: all 184 historic settlements are spatially joined to their present-day BKG VG250-EW municipality. Each of the 29 Reuß-core municipalities reports both the combined 1867 total of all incorporated Reuß villages and the 1867 core-town count (Gera grew from 29,810 across its 53 incorporated Reuß settlements, or 16,283 inside the walled town, to 95,162 on 31 December 2025). Eleven municipalities whose modern administrative seat lay outside the principality in 1870 (including Zeulenroda-Triebes, Gefell, Remptendorf, Münchenbernsdorf, and Lehesten) are stored in a separate table so territorial reforms do not distort comparisons.

The modern nature layer maps the 20th-century Saale reservoir cascade (Bleilochtalsperre 1932, Burgkhammer 1932, Hohenwartetalsperre 1942) alongside contemporary reserves such as the *Naturpark Thüringer Schiefergebirge/Obere Saale*, *NSG Dreba-Plothener Teichgebiet*, and the former Bavarian frontier reserves (*NSG Tannbach*, *NSG Thüringische Muschwitz*). A 12-species wildlife comparison contrasts returning fauna (wolf, Eurasian lynx, wildcat, beaver, eagle owl) against species that remain regionally extinct (brown bear, European bison).

## Interactive features

The web application (`site/index.html`) runs entirely in the browser without external CDN requests. Leaflet 1.9.4 and the Source Serif 4, Source Sans 3, and IBM Plex Mono typefaces are vendored locally under `site/vendor/`.

- Curated plates and layer studio: nine preset atlas plates (Plates I–VIII historical, Plate IX *1870 vs. Heute*) pair with a three-tab studio (*Tafeln*, *Ebenen*, *Suche*) controlling shaded relief, 50 m contours, base plates (1870 Atlas, Geognostic underlay, TopPlusOpen WMTS), polygon opacity, 12 thematic polygon modes, corridors, 10 point layers, modern overlays, instant full-text search, a 999–1870 timeline slider, and a status filter.
- Split-screen swipe curtain (*Vergleichsvorhang*): splits the map between historical 1870 panes on the left and modern panes (TopPlusOpen, reservoirs, protected areas, motorways, active rail, climate deltas) on the right. The divider responds to pointer dragging and keyboard controls (`ArrowLeft`, `ArrowRight`, `Shift` for 10% increments, `Home`, `End`).
- Click-anywhere spatial drill-down: clicking inside the principality collects every intersecting village *Flur*, *Forstrevier*, geological formation, dialect zone, river, reserve, and point marker into a switcher strip above a seven-tab dossier (*Übersicht*, *Natur*, *Landnutzung*, *Wirtschaft*, *Gesellschaft*, *Geschichte*, and *Heute* when modern data exists). Clicking outside the principality samples the embedded DEM grid in metres and *preußische Decimalfuß* and provides a one-click jump to the nearest 1870 settlement.
- Custom measure and live DEM elevation profile (*Profil*): clicking two or more points draws a geodesic transect measured in kilometres, 1870 *geographische Meilen* (7.4204 km), and *Wegstunden* (4.44 km). The embedded 140×140 DEM grid is bilinearly sampled in the browser to plot an elevation profile linked to the map cursor and annotated with intersecting geological and dialect bands.
- Five-tab analytics dock (*Analyse*): stays closed on initial load and opens to show the 86.7 km North–South geotransect (or any custom transect), an interactive spatial correlation scatter plot across eight variable pairs, the *1870 vs. Heute* comparison charts, a territorial and *Justizamt* comparison table, and methodology notes with downloads for all 13 validated GeoJSON layers.
- Language, theming, and deep links: switches between German (default) and British English, supports light and dark palettes (following `prefers-color-scheme` unless overridden), and stores active plate, layers, open dossier, swipe mode, and dock tab in the URL hash.

## Local usage

Because `site/data/atlas_v2_bundle.js` assigns `window.REUSS_ATLAS_V2` directly, the atlas works offline via `file://` as well as over HTTP. Open `site/index.html` directly in a browser, or run a local web server and visit `http://127.0.0.1:8080/`:

```sh
python -m http.server 8080 --directory site
```

## Rebuilding and verification

The Python 3 compilation pipeline (`shapely`, `numpy`, `pillow`, `scipy`, `requests`) caches upstream OpenStreetMap, Terrarium DEM, BKG, BfN, Open-Meteo, and Wikidata responses under `cache/` (ignored by Git).

```sh
# 1. Build DEM relief and organic 1870 geometry
python scripts/build_highres_geo.py

# 2. Fetch modern comparison datasets
python scripts/fetch_modern_layers.py

# 3. Compile bundle and 13 GeoJSON exports
python scripts/compile_v2_bundle.py

# 4. Verify site assets and JS syntax
python scripts/build_site.py

# 5. Run headless Microsoft Edge QA (HTTP and file://)
node tools/qa_verify.mjs
```

Automated validation results are recorded in `data/validation_report.json`: 0 invalid geometries across all 16 spatial layers, 0 broken `place_id` references, 0 invalid edition URLs, 0 NaN values, exact 1867 census parity, and a 6.43 MB compiled JS bundle.

## Repository layout

- `site/`: static web application published to GitHub Pages (`index.html`, `css/atlas.css`, `js/*.js`, `img/hillshade_*.webp`, `data/atlas_v2_bundle.js`, `data/geojson/*.geojson`, `vendor/`).
- `scripts/`: reproducible Python build scripts for high-resolution geometry, modern datasets, bundle compilation, and site checks.
- `data/`: compiled JSON bundle, validation report, and modern comparison datasets (`data/modern/`).
- `geo/`: intermediate high-resolution GeoJSON layers, DEM grid, and hillshade metadata.
- `tools/qa_verify.mjs`: zero-dependency Node.js CDP verification script for headless Microsoft Edge.
- `ARCHITECTURE_V2.md` and `DESIGN.md`: data contract and cartographic interface specification.

## Licence and attribution

Source code is licensed under the MIT Licence; compiled spatial datasets, hillshade overlays, and documentation are licensed under CC BY 4.0. Complete third-party attributions and upstream licences (Brückner 1870 / BSB München, Thuringia Digital Edition, AWS Terrain Tiles, OpenStreetMap, BKG TopPlusOpen / VG250-EW / DLM250, BfN Schutzgebiete, Open-Meteo ERA5, Wikidata, Leaflet, and SIL OFL 1.1 fonts) appear in [LICENSE](LICENSE).
