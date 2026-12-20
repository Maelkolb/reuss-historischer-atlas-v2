# Reuß j. L. 1870 — Historischer Handatlas v2: Design & Interaction Specification

## Subject & Editorial Direction

An interactive cartographic edition of Georg Brückner's *Volks- und Landeskunde des Fürstenthums Reuß j. L.* (Gera 1870), pairing organic 1870 historical boundaries, high-resolution Swiss-style shaded relief, and 50 m topographic contours with a verified modern Thuringia comparison layer (*1870 vs. Heute*).

The page is a **full-bleed museum Handatlas** first and a spatial research instrument second:
- Edge-to-edge 100 % viewport map canvas; controls float lightly as translucent archival rag-paper plates (`backdrop-filter: blur(10px)`) with hairline engraved rules and subtle corner registration ticks.
- Strict `edition-ui` restraint: zero middots (`·`), zero uppercase eyebrow kickers, zero explanatory blurbs under controls, zero KPI hero cards, zero rounded card grids, zero onboarding tours.
- Sentence case labels in German (default) and British English; tabular lining numerals (`font-variant-numeric: tabular-nums`) in all readouts, scales, charts, and tables; en dashes (`–`) for ranges.
- 100 % offline-capable (`file://` and HTTPS GitHub Pages parity): Leaflet 1.9.4, Source Serif 4, Source Sans 3, and IBM Plex Mono vendored locally under `site/vendor/`; zero external CDN dependencies.

## Colour Tokens

Derived from 19th-century lithographic rag paper, iron-gall ink, Prussian-blue hydrography, and mineral watercolour border washes (*Grenzkolorit*).

| Token | Light | Dark | Purpose |
|---|---|---|---|
| `--paper` | `#f4efe4` | `#181714` | Map canvas ground & archival sheet |
| `--panel` | `rgba(248, 244, 235, 0.90)` | `rgba(26, 24, 21, 0.90)` | Translucent floating studios, dossier, dock |
| `--panel-solid` | `#f8f4eb` | `#1d1b17` | Opaque surfaces (tooltips, select menus, badges) |
| `--ink` | `#24211c` | `#e7e0cf` | Primary typography, map labels, engraved outlines |
| `--ink-2` | `#4c463c` | `#bfb6a3` | Secondary metadata, body prose |
| `--muted` | `#6e6659` | `#918876` | Captions, inactive controls, grid lines |
| `--rule` | `rgba(38, 35, 31, 0.14)` | `rgba(231, 224, 207, 0.14)` | Hairline engraved borders & dividers |
| `--rule-strong` | `rgba(38, 35, 31, 0.28)` | `rgba(231, 224, 207, 0.28)` | Active outlines, corner registration ticks |
| `--accent` | `#743d25` | `#d9a473` | Selected plate, active tab, elevation profile, highlight |
| `--water` | `#244a6e` | `#84aed4` | Prussian-blue hydrography & Saale/Elster system |
| `--modern` | `#2b6b64` | `#6dbbb1` | Modern *Heute* comparison accent & curtain handle |

Dark mode activates automatically via `@media (prefers-color-scheme: dark)` guarded by `:root:not([data-theme="light"])`, and explicitly via `:root[data-theme="dark"]` with `color-scheme: dark`.

## Typography

- **Source Serif 4** (optical size variable woff2): Atlas masthead, plate titles, place names, dossier headings, verbatim Brückner quotations, territory & river labels.
- **Source Sans 3** (variable woff2): Compact studio tabs, layer toggles, legends, analytical tables, form inputs.
- **IBM Plex Mono** (400 / 500 woff2): Coordinates, elevation readouts, dual scale bar, census counts, statistics, year spans.
- Map typography follows 19th-century Handatlas conventions: italic Prussian-blue water names, letter-spaced small-caps territory names (`font-variant: small-caps`), upright roman town/village labels with subtle rag-paper halo and screen-space collision culling.

## Spatial Layout

- **Full-Viewport Map Canvas (`100vw × 100dvh`)**: Always visible edge to edge behind floating chrome.
- **Floating Compact Header Bar (top, `44 px` height)**:
  - Left: Studio collapse toggle, masthead (`Reuß j. L. 1870`).
  - Centre: `Vergleichsvorhang` (`1870 | Heute` swipe curtain toggle), `Profil` (interactive measure & elevation transect tool), `Analyse` (5-tab dock toggle).
  - Right: `EN`/`DE` language toggle, Light/Dark theme toggle.
- **Floating 3-Tab Layer Studio (top-left, `296 px` wide, collapsible to full-screen map)**:
  1. `Tafeln`: 9 curated Atlas Plates (I–VIII Historical + IX. 1870 vs. Heute) with miniature chromatic theme signatures.
  2. `Ebenen`: Compact grouped layer composer — *Relief & Basis* (Hillshade toggle, 50 m Contours toggle, Base Plate `1870 Atlas` / `Geognostik` / `TopPlusOpen`, live Polygon Opacity slider), *Themenflächen* (12 modes incl. organic *Forstreviere* and *Bevölkerungswandel 1867–Heute*), *Korridore* (1870 waters, roads/rail, isoglosses), *Thematische Punkte* (10 layers), and *Heute — Vergleich* (1991–2020 climate normals, Bleiloch/Hohenwarte reservoirs & reserves, A4/A9 motorways & modern economy).
  3. `Suche`: Unified instant search across settlements, forests, rivers, geology, species, mines, modern sites, and Brückner quotes + 999–1870 Timeline Slider + Status filter (`Alle` / `Bestehend 1870` / `Historisch & erloschen`).
- **Map Accessories**:
  - Bottom-left: Engraved dual scale bar (`km` + 1870 `geogr. Meilen`), subtle compass rose (`N`), live coordinate & DEM elevation readout.
  - Bottom-right (above dock when open): Collapsible engraved Legend Plate (auto-collapsed on mobile `< 720 px`) and compact Zoom/Reset/Profile controls.
  - Floating Engraved Hover Card: Follows pointer with non-intrusive live readout of hovered Flur, Forstrevier, geology unit, river, modern reserve, or point marker (including 1870→Heute delta when relevant).
- **Floating Right Unified Cross-Domain Dossier (`396 px` desktop, bottom sheet on mobile)**:
  - Compact *Am Klickpunkt / At click* multi-layer switcher strip whenever multiple overlapping layers intersect the clicked coordinate.
  - Single-line unclipped `role="tab"` strip (`Übersicht`, `Natur`, `Landnutzung`, `Wirtschaft`, `Gesellschaft`, `Geschichte`, plus `Heute` whenever modern data exists for that location).
  - Open-territory fallback readout (coordinates, bilinearly sampled DEM elevation in m and preuß. Decimalfuß, and 1-click jump to the nearest 1870 Reuß settlement).
- **Collapsible 5-Tab Bottom Analytics Dock (collapsed by default on landing)**:
  1. `Nord–Süd-Profil`: 86.7 km preset transect or user's custom drawn transect, bi-directionally synced with the map.
  2. `Raumkorrelation`: Linked scatter plot with keyboard-focusable points (`Enter` opens dossier).
  3. `1870 vs. Heute`: Climate warming SVG chart (1856–1867 vs. 1991–2020), 1867→Today population dumbbell chart, Bleiloch/nature & wildlife continuity matrix, and economic transition overview.
  4. `Gebietsvergleich`: Keyboard-navigable Landestheile & 8 Justizämter cross-domain comparison table.
  5. `Methodik & Export`: Transparent 1870 & modern data provenance + 1-click GeoJSON downloads for all 13 spatial layers.

## Core Interactive Mechanisms

1. **Split-Screen Swipe Curtain (`1870 | Heute`)**: Pure Leaflet pane architecture (`clip-path: inset(...)` on dedicated historical vs. modern panes synced on drag, zoom, pan, and resize) with mouse, touch, and keyboard slider control (`ArrowLeft`/`ArrowRight`, `Shift` for 10 % steps, `Home`/`End`).
2. **Custom Interactive Measure & Live Elevation Profile**: Click 2+ points on the map to measure geodesic distance in `km`, `geogr. Meilen` (`÷ 7.4204`), and `Wegstunden` (`÷ 4.44`), sampling the embedded 140×140 DEM grid client-side and intersecting 1870 territories, geology, and dialect zones live.
3. **Click-Anywhere Multi-Layer Spatial Drill-Down**: Ray-casting point-in-polygon and nearest-segment queries assemble every feature intersecting a map click into a clean top-of-dossier switcher strip.
4. **Accessibility & Craft Floor**: Keyboard shortcuts (`/` search, `Escape` close/cancel), `:focus-visible` rings, `name` on every input, `touch-action: manipulation`, `overscroll-behavior: contain`, `prefers-reduced-motion` support, responsive 390 px drawer with zero horizontal overflow.
