window.REUSS_POLYGONS = (() => {
  const S = window.REUSS_SYMBOLOGY;
  const I = window.REUSS_I18N;

  let map = null;
  let bundle = null;
  let handlers = {};

  let reliefLayer = null;
  let hillshadeLayer = null;
  let contoursLayer = null;
  let baseGeologyLayer = null;
  let topPlusLayer = null;
  let osmFallbackLayer = null;
  let activePolyLayer = null;
  let territoryOutlineLayer = null;
  let highlightLayer = null;
  let hoverHaloLayer = null;

  let currentBase = "atlas";
  let currentMode = "territories_1870";
  let currentOpacity = 0.65;
  let hillshadeEnabled = true;
  let contoursEnabled = false;
  let swipeForceTopPlus = false;

  const flurFeatureByPlaceId = new Map();
  const modernPopByPlaceId = new Map();
  const modernClimateByPlaceId = new Map();
  const bboxCache = new WeakMap();

  function init(leafletMap, atlasBundle, cb) {
    map = leafletMap;
    bundle = atlasBundle;
    handlers = cb || {};

    ensurePanes();
    indexData();
    buildBasemaps();

    map.on("zoomend", () => {
      syncContoursVisibility();
    });
  }

  function ensurePanes() {
    const panes = [
      ["pane-relief", 210],
      ["pane-modern-tiles", 215],
      ["pane-hillshade", 218],
      ["pane-contours", 225],
      ["pane-base-geology", 230],
      ["pane-neighbours", 290],
      ["pane-polygons", 320],
      ["pane-modern-nature", 335],
      ["pane-outlines", 360],
      ["pane-corridors", 420],
      ["pane-modern-corridors", 430],
      ["pane-hist-points", 480],
      ["pane-modern-points", 490],
      ["pane-highlight", 500],
      ["pane-profile", 510],
      ["pane-labels", 520]
    ];
    for (const [name, z] of panes) {
      if (!map.getPane(name)) {
        const p = map.createPane(name);
        p.style.zIndex = String(z);
        if (["pane-labels", "pane-outlines", "pane-neighbours", "pane-hillshade", "pane-contours", "pane-highlight"].includes(name)) {
          p.style.pointerEvents = "none";
        }
      }
    }
  }

  function indexData() {
    flurFeatureByPlaceId.clear();
    modernPopByPlaceId.clear();
    modernClimateByPlaceId.clear();

    const fc = bundle.polygons && bundle.polygons.fluren_1870;
    if (fc && Array.isArray(fc.features)) {
      for (const f of fc.features) {
        const pid = f.properties && (f.properties.place_id || f.properties.id);
        if (pid) flurFeatureByPlaceId.set(String(pid), f);
      }
    }

    const mod = bundle.modern || {};
    for (const rec of (mod.population_compare || [])) {
      if (rec.place_id) modernPopByPlaceId.set(String(rec.place_id), rec);
    }
    for (const rec of (mod.population_compare || [])) {
      if (Array.isArray(rec.incorporated_1870_places)) {
        for (const incId of rec.incorporated_1870_places) {
          const key = String(incId);
          if (!modernPopByPlaceId.has(key)) modernPopByPlaceId.set(key, rec);
        }
      }
    }
    for (const rec of (mod.climate_stations || [])) {
      if (rec.place_id) modernClimateByPlaceId.set(String(rec.place_id), rec);
    }
  }

  function buildBasemaps() {
    if (reliefLayer) map.removeLayer(reliefLayer);
    if (hillshadeLayer) map.removeLayer(hillshadeLayer);
    if (contoursLayer) map.removeLayer(contoursLayer);
    if (baseGeologyLayer) map.removeLayer(baseGeologyLayer);

    const dark = S.isDark();
    const bm = bundle.basemap || {};

    if (bm.relief && Array.isArray(bm.relief.features) && bm.relief.features.length) {
      reliefLayer = L.geoJSON(bm.relief, {
        pane: "pane-relief",
        interactive: false,
        style: (feature) => {
          const p = feature.properties || {};
          const elev = Number(p.min_m ?? p.elev_min ?? p.elevation_m ?? 200);
          if (elev < 250) return { fill: false, stroke: false, fillOpacity: 0, opacity: 0 };
          return {
            fillColor: S.reliefColor(p),
            fillOpacity: bm.hillshade ? (dark ? 0.45 : 0.36) : 0.88,
            stroke: false,
            weight: 0,
            opacity: 0
          };
        }
      });
    }

    if (bm.hillshade && Array.isArray(bm.hillshade.bounds)) {
      const url = dark ? (bm.hillshade.dark_url || bm.hillshade.light_url) : (bm.hillshade.light_url || bm.hillshade.dark_url);
      if (url) {
        hillshadeLayer = L.imageOverlay(url, bm.hillshade.bounds, {
          pane: "pane-hillshade",
          className: "hillshade-overlay",
          interactive: false,
          opacity: dark ? 0.56 : 0.72,
          attribution: bm.hillshade.attribution || "Terrarium DEM"
        });
      }
    }

    if (bm.contours_50m && Array.isArray(bm.contours_50m.features) && bm.contours_50m.features.length) {
      contoursLayer = L.geoJSON(bm.contours_50m, {
        pane: "pane-contours",
        interactive: false,
        style: (feature) => {
          const p = feature.properties || {};
          const isIdx = Boolean(p.index || (Number(p.elev_m) % 100 === 0));
          return {
            color: dark ? "#867b69" : "#7e705c",
            weight: isIdx ? 1.05 : 0.55,
            opacity: isIdx ? (dark ? 0.46 : 0.52) : (dark ? 0.25 : 0.30)
          };
        }
      });
    }

    const geoFc = bundle.polygons && bundle.polygons.geology_1870;
    if (geoFc && Array.isArray(geoFc.features) && geoFc.features.length) {
      baseGeologyLayer = L.geoJSON(geoFc, {
        pane: "pane-base-geology",
        interactive: false,
        style: (feature) => {
          const cat = S.geologyCategory(feature.properties || {});
          return {
            fillColor: cat.color,
            fillOpacity: dark ? 0.38 : 0.44,
            color: dark ? "#4d463c" : "#6d6354",
            weight: 0.7,
            opacity: 0.65
          };
        }
      });
    }

    if (!topPlusLayer) {
      let tileErrors = 0;
      topPlusLayer = L.tileLayer(
        "https://sgx.geodatenzentrum.de/wmts_topplus_open/tile/1.0.0/web_grau/default/WEBMERCATOR/{z}/{y}/{x}.png",
        {
          pane: "pane-modern-tiles",
          maxZoom: 18,
          attribution: "© BKG TopPlusOpen"
        }
      );
      osmFallbackLayer = L.tileLayer(
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
          pane: "pane-modern-tiles",
          maxZoom: 18,
          attribution: "© OpenStreetMap"
        }
      );
      topPlusLayer.on("tileerror", () => {
        tileErrors += 1;
        if (tileErrors === 4 && map.hasLayer(topPlusLayer)) {
          map.removeLayer(topPlusLayer);
          osmFallbackLayer.addTo(map);
        }
      });
    }

    rebuildTerritoryOutline();
    syncBasemapLayers();
  }

  function rebuildTerritoryOutline() {
    if (territoryOutlineLayer) {
      map.removeLayer(territoryOutlineLayer);
      territoryOutlineLayer = null;
    }
    const fc = bundle.polygons && bundle.polygons.territories_1870;
    if (!fc || !Array.isArray(fc.features) || !fc.features.length) return;
    const dark = S.isDark();
    territoryOutlineLayer = L.geoJSON(fc, {
      pane: "pane-outlines",
      interactive: false,
      style: (feature) => {
        const key = S.territoryKey(feature.properties || {});
        const tc = S.TERRITORY_COLORS[key] || S.TERRITORY_COLORS.gera;
        return {
          fill: false,
          color: dark ? tc.darkStroke : tc.stroke,
          weight: 2.0,
          opacity: 0.92
        };
      }
    }).addTo(map);
  }

  function syncBasemapLayers() {
    if (!map) return;
    const toggle = (lyr, show) => {
      if (!lyr) return;
      if (show && !map.hasLayer(lyr)) lyr.addTo(map);
      if (!show && map.hasLayer(lyr)) map.removeLayer(lyr);
    };

    const showHistBase = currentBase !== "topplus" || swipeForceTopPlus;
    toggle(reliefLayer, showHistBase);
    toggle(hillshadeLayer, showHistBase && hillshadeEnabled);
    toggle(baseGeologyLayer, currentBase === "geology");
    toggle(topPlusLayer, currentBase === "topplus" || swipeForceTopPlus);
    if (currentBase !== "topplus" && !swipeForceTopPlus && osmFallbackLayer && map.hasLayer(osmFallbackLayer)) {
      map.removeLayer(osmFallbackLayer);
    }
    syncContoursVisibility();
    updatePolygonOpacity();
  }

  function syncContoursVisibility() {
    if (!contoursLayer || !map) return;
    const show = contoursEnabled || (currentBase !== "topplus" && map.getZoom() >= 11 && hillshadeEnabled);
    if (show && !map.hasLayer(contoursLayer)) contoursLayer.addTo(map);
    if (!show && map.hasLayer(contoursLayer)) map.removeLayer(contoursLayer);
  }

  function setBasemap(baseId) {
    currentBase = baseId || "atlas";
    syncBasemapLayers();
  }

  function setHillshade(enabled) {
    hillshadeEnabled = Boolean(enabled);
    syncBasemapLayers();
  }

  function setContours(enabled) {
    contoursEnabled = Boolean(enabled);
    syncContoursVisibility();
  }

  function setSwipeForceTopPlus(enabled) {
    swipeForceTopPlus = Boolean(enabled);
    syncBasemapLayers();
  }

  function setOverlayOpacity(pct) {
    currentOpacity = Math.max(0.1, Math.min(1, Number(pct) / 100));
    updatePolygonOpacity();
  }

  function updatePolygonOpacity() {
    if (!activePolyLayer) return;
    activePolyLayer.eachLayer((layer) => {
      const baseOp = layer._atlasBaseFillOpacity ?? 0.65;
      layer.setStyle({ fillOpacity: Math.min(0.92, baseOp * (currentOpacity / 0.65)) });
    });
  }

  function getPlaceRecord(props) {
    const pid = props.place_id || props.id;
    return (pid && bundle.places && bundle.places[pid]) || null;
  }

  function resolveFlurValue(props, field) {
    if (props[field] !== undefined && props[field] !== null) return props[field];
    const pid = String(props.place_id || props.id || "");
    if (field === "pop_change_modern_pct") {
      const mp = modernPopByPlaceId.get(pid);
      return mp && mp.change_pct != null ? Number(mp.change_pct) : null;
    }
    const pl = getPlaceRecord(props);
    if (!pl) return null;
    if (field === "inhabitants_1867") return pl.pop_series && pl.pop_series["1867"];
    if (field === "pop_1647") return pl.pop_series && pl.pop_series["1647"];
    if (field === "landuse_class") return pl.landuse && pl.landuse.dominant_use;
    if (field === "soil_quality") return pl.landuse && pl.landuse.soil_quality;
    return pl[field] ?? null;
  }

  function styleForFeature(modeId, feature) {
    const p = feature.properties || {};
    const dark = S.isDark();
    const borderMuted = dark ? "#4a4439" : "#6c6252";
    const scaleFactor = currentOpacity / 0.65;

    let fillColor = dark ? "#2c2822" : "#e3dac7";
    let color = borderMuted;
    let weight = 0.78;
    let baseFill = dark ? 0.50 : 0.56;

    if (modeId === "territories_1870") {
      const tc = S.TERRITORY_COLORS[S.territoryKey(p)] || S.TERRITORY_COLORS.gera;
      fillColor = dark ? tc.darkFill : tc.fill;
      color = dark ? tc.darkStroke : tc.stroke;
      weight = 1.7;
      baseFill = dark ? 0.30 : 0.28;
    } else if (modeId === "justizaemter_1870") {
      const js = S.justizamtStyle(p.justizamt_1870 || p.name_de || p.name || p.id);
      fillColor = js.fill;
      color = dark ? "#d8cebc" : js.stroke;
      weight = 1.4;
      baseFill = dark ? 0.40 : 0.42;
    } else if (modeId === "parochien_1870") {
      fillColor = S.parochieColor(p.parochie_1870 || p.name_de || p.name || p.id);
      color = dark ? "#5b5347" : "#655c4e";
      weight = 0.95;
      baseFill = dark ? 0.42 : 0.46;
    } else if (modeId === "geology_1870") {
      const cat = S.geologyCategory(p);
      fillColor = cat.color;
      color = dark ? "#4e483d" : "#5d5446";
      weight = 1.05;
      baseFill = dark ? 0.48 : 0.52;
    } else if (modeId === "forests_1870") {
      const cat = S.forestCategory(p);
      fillColor = cat.color;
      color = dark ? "#2a4a34" : (cat.stroke || "#254530");
      weight = 0.9;
      baseFill = dark ? 0.60 : 0.64;
    } else if (modeId === "landuse_soil") {
      const cat = S.landuseCategory({
        landuse_class: resolveFlurValue(p, "landuse_class"),
        dominant_use: p.dominant_use
      });
      fillColor = cat.color;
      weight = 0.65;
      baseFill = dark ? 0.54 : 0.58;
    } else if (modeId === "pop_density_1867") {
      const val = resolveFlurValue(p, "pop_density_1867") ?? resolveFlurValue(p, "pop_density_km2");
      fillColor = S.stepColor(val, S.SEQ_DENSITY);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "pop_growth_1647_1867") {
      const val = resolveFlurValue(p, "pop_growth_pct");
      fillColor = S.stepColor(val, S.DIV_GROWTH);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "pop_change_modern") {
      const val = resolveFlurValue(p, "pop_change_modern_pct");
      fillColor = S.stepColor(val, S.DIV_MODERN_POP);
      weight = 0.65;
      baseFill = val != null ? (dark ? 0.64 : 0.68) : (dark ? 0.24 : 0.22);
    } else if (modeId === "colonization_year") {
      const val = resolveFlurValue(p, "first_mention_year");
      fillColor = S.stepColor(val, S.SEQ_COLONIZATION);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "toponym_layer") {
      const cat = S.toponymCategory({ toponym_layer: resolveFlurValue(p, "toponym_layer") });
      fillColor = cat.color;
      weight = 0.65;
      baseFill = dark ? 0.54 : 0.58;
    } else if (modeId === "dialect_zones_1870") {
      const cat = S.dialectCategory(p);
      fillColor = cat.color;
      color = dark ? "#4d463c" : "#5b5244";
      weight = 1.25;
      baseFill = dark ? 0.40 : 0.44;
    }

    return {
      fillColor,
      color,
      weight,
      opacity: 0.88,
      fillOpacity: Math.min(0.92, baseFill * scaleFactor),
      _baseFill: baseFill
    };
  }

  function hoverHtmlForFeature(modeId, feature) {
    const p = feature.properties || {};
    const title = I.pick(p, "name") || p.name || p.justizamt_1870 || p.parochie_1870 || p.unit_id || p.id || "";
    const lines = [];
    let modernLine = "";

    if (modeId === "territories_1870" || modeId === "justizaemter_1870" || modeId === "parochien_1870") {
      const vc = p.village_count ?? p.villages_count ?? p.place_count ?? null;
      const pop = p.pop_1867 ?? p.inhabitants_1867 ?? p.total_pop_1867;
      if (vc != null) lines.push(`${I.fmtInt(vc)} ${I.t("fact_villages")}`);
      if (pop != null) lines.push(`${I.fmtInt(pop)} ${I.t("units_inhabitants")} (1867)`);
      if (p.area_km2) lines.push(`${I.fmtDec(p.area_km2, 1)} km²`);
    } else if (modeId === "geology_1870") {
      const rocks = I.pick(p, "rock_types") || p.rock_types;
      const soil = I.pick(p, "soil_fertility") || p.soil_fertility_de;
      if (rocks) lines.push(String(rocks));
      if (soil) lines.push(String(soil));
    } else if (modeId === "forests_1870") {
      const trees = I.pick(p, "dominant_species") || p.dominant_species || p.tree_class || p.dominant_trees;
      const morgen = p.morgen_1870 || p.kammergut_forest_morgen;
      if (trees) lines.push(String(trees));
      if (morgen) lines.push(`${I.fmtDec(morgen, 0)} ${I.t("units_morgen")}`);
      else if (p.area_km2) lines.push(`${I.fmtDec(p.area_km2, 1)} km²`);
    } else if (modeId === "dialect_zones_1870") {
      const hf = I.pick(p, "house_form") || p.house_form;
      if (hf) lines.push(String(hf).slice(0, 88));
    } else {
      const pid = String(p.place_id || p.id || "");
      const pop = resolveFlurValue(p, "inhabitants_1867");
      const elev = resolveFlurValue(p, "elevation_m");
      const dens = resolveFlurValue(p, "pop_density_km2");
      const growth = resolveFlurValue(p, "pop_growth_pct");
      const fm = resolveFlurValue(p, "first_mention_year");
      const mp = modernPopByPlaceId.get(pid);
      const mc = modernClimateByPlaceId.get(pid);

      if (modeId === "pop_change_modern") {
        if (mp) {
          modernLine = `1867: ${I.fmtInt(mp.pop_1867)} → ${mp.modern_year || "Heute"}: ${I.fmtInt(mp.pop_modern)} (${I.fmtPct(mp.change_pct)})`;
        } else {
          lines.push(I.t("legend_no_data"));
        }
      } else if (modeId === "pop_density_1867") {
        lines.push(`${dens != null ? I.fmtDec(dens, 1) : "–"} ${I.t("units_km2")}`);
        if (pop) lines.push(`${I.fmtInt(pop)} ${I.t("units_inhabitants")} (1867)`);
      } else if (modeId === "pop_growth_1647_1867") {
        lines.push(`${I.t("fact_growth")}: ${I.fmtPct(growth)}`);
      } else if (modeId === "colonization_year") {
        lines.push(`${I.t("fact_first_mention")}: ${fm || "–"}`);
      } else if (modeId === "toponym_layer") {
        lines.push(I.t(S.toponymCategory({ toponym_layer: resolveFlurValue(p, "toponym_layer") }).i18n));
      } else if (modeId === "landuse_soil") {
        lines.push(I.t(S.landuseCategory({ landuse_class: resolveFlurValue(p, "landuse_class") }).i18n));
      }

      if (elev) lines.push(`${I.fmtInt(elev)} m`);
      if (!modernLine && mp) {
        modernLine = `${I.t("tab_modern")}: ${I.fmtInt(mp.pop_modern)} (${I.fmtPct(mp.change_pct)})`;
      } else if (!modernLine && mc && mc.delta_mean_c != null) {
        modernLine = `${I.t("tab_modern")}: ${I.fmtSignedDec(mc.delta_mean_c, 1)} °C`;
      }
    }

    return `<div class="hc-title">${esc(title)}</div>` +
      lines.map((l, idx) => `<div class="${idx === 0 ? "hc-accent" : "hc-line"}">${esc(l)}</div>`).join("") +
      (modernLine ? `<div class="hc-modern">${esc(modernLine)}</div>` : "");
  }

  function entityTypeForMode(modeId) {
    if (modeId === "territories_1870") return "territory";
    if (modeId === "justizaemter_1870") return "justizamt";
    if (modeId === "parochien_1870") return "parochie";
    if (modeId === "geology_1870") return "geology";
    if (modeId === "forests_1870") return "forest";
    if (modeId === "dialect_zones_1870") return "dialect";
    return "place";
  }

  function getForestCollection() {
    if (!bundle || !bundle.polygons) return null;
    const org = bundle.polygons.forests_organic_1870;
    if (org && Array.isArray(org.features) && org.features.length) return org;
    return bundle.polygons.forests_1870 || null;
  }

  function setMode(modeId) {
    currentMode = modeId || "territories_1870";
    if (activePolyLayer) {
      map.removeLayer(activePolyLayer);
      activePolyLayer = null;
    }

    const modeDef = S.POLYGON_MODES.find((m) => m.id === currentMode);
    if (!modeDef || !modeDef.source) return;
    let fc = bundle.polygons && bundle.polygons[modeDef.source];
    if ((!fc || !Array.isArray(fc.features) || !fc.features.length) && modeDef.fallback) {
      fc = bundle.polygons && bundle.polygons[modeDef.fallback];
    }
    if (!fc || !Array.isArray(fc.features) || !fc.features.length) return;

    const entityType = entityTypeForMode(currentMode);

    activePolyLayer = L.geoJSON(fc, {
      pane: "pane-polygons",
      style: (feature) => styleForFeature(currentMode, feature),
      onEachFeature: (feature, layer) => {
        const st = styleForFeature(currentMode, feature);
        layer._atlasBaseFillOpacity = st._baseFill;
        layer._atlasBaseWeight = st.weight;
        layer._atlasBaseColor = st.color;

        layer.on("mouseover", (ev) => {
          layer.setStyle({
            weight: Math.max(2.1, (layer._atlasBaseWeight || 1) + 1.1),
            color: S.isDark() ? "#e7e0cf" : "#24211c"
          });
          if (handlers.onHover) handlers.onHover(hoverHtmlForFeature(currentMode, feature), ev.originalEvent);
        });

        layer.on("mousemove", (ev) => {
          if (handlers.onHoverMove) handlers.onHoverMove(ev.originalEvent);
        });

        layer.on("mouseout", () => {
          layer.setStyle({
            weight: layer._atlasBaseWeight,
            color: layer._atlasBaseColor
          });
          if (handlers.onHoverOut) handlers.onHoverOut();
        });

        layer.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          const p = feature.properties || {};
          const id = p.place_id || p.unit_id || p.revier_id || p.zone_id || p.id || p.name_de || p.name;
          if (handlers.onMapFeatureClick) {
            handlers.onMapFeatureClick(ev.latlng, { type: entityType, id: String(id), feature });
          }
        });
      }
    }).addTo(map);
  }

  function highlightFeature(geojsonFeature, zoomTo = false) {
    clearHighlight();
    if (!geojsonFeature || !map) return;
    highlightLayer = L.geoJSON(geojsonFeature, {
      pane: "pane-highlight",
      interactive: false,
      style: {
        fillColor: S.isDark() ? "#d9a473" : "#743d25",
        fillOpacity: 0.20,
        color: S.isDark() ? "#e7e0cf" : "#24211c",
        weight: 2.5,
        opacity: 1
      }
    }).addTo(map);
    if (zoomTo) {
      const b = highlightLayer.getBounds();
      if (b && b.isValid()) {
        map.fitBounds(b.pad(0.28), { maxZoom: 13 });
      }
    }
  }

  function highlightPlace(placeId, zoomTo = false) {
    const f = flurFeatureByPlaceId.get(String(placeId));
    if (f) {
      highlightFeature(f, zoomTo);
      return true;
    }
    return false;
  }

  function findPolygonFeature(type, id) {
    if (type === "forest") {
      const fc = getForestCollection();
      return matchFeatureInFc(fc, id);
    }
    if (type === "modern_nature") {
      const fc = bundle.modern && bundle.modern.nature_polygons;
      return matchFeatureInFc(fc, id);
    }
    const mapSource = {
      place: "fluren_1870",
      territory: "territories_1870",
      justizamt: "justizaemter_1870",
      parochie: "parochien_1870",
      geology: "geology_1870",
      dialect: "dialect_zones_1870"
    };
    const key = mapSource[type];
    const fc = key && bundle.polygons && bundle.polygons[key];
    return matchFeatureInFc(fc, id);
  }

  function matchFeatureInFc(fc, id) {
    if (!fc || !Array.isArray(fc.features)) return null;
    const needle = String(id || "").toLowerCase().trim();
    return fc.features.find((f) => {
      const p = f.properties || {};
      const cands = [p.place_id, p.unit_id, p.revier_id, p.zone_id, p.id, p.name_de, p.name_en, p.name, p.short_de, p.justizamt_1870, p.parochie_1870, p.landestheil, p.exclave_group];
      return cands.some((v) => v && String(v).toLowerCase().trim() === needle);
    }) || fc.features.find((f) => {
      const p = f.properties || {};
      const cands = [p.name_de, p.name, p.short_de, p.justizamt_1870, p.parochie_1870, p.landestheil, p.unit_id, p.revier_id, p.zone_id];
      return cands.some((v) => v && String(v).toLowerCase().includes(needle));
    }) || null;
  }

  function highlightEntity(type, id, zoomTo = false) {
    const f = findPolygonFeature(type, id);
    if (f) {
      highlightFeature(f, zoomTo);
      return f;
    }
    return null;
  }

  function clearHighlight() {
    if (highlightLayer && map) {
      map.removeLayer(highlightLayer);
      highlightLayer = null;
    }
    if (hoverHaloLayer && map) {
      map.removeLayer(hoverHaloLayer);
      hoverHaloLayer = null;
    }
  }

  /* Fast client-side point-in-polygon for click-anywhere multi-layer drill-down & custom profile */
  function featureBbox(feature) {
    let bb = bboxCache.get(feature);
    if (bb) return bb;
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    const scan = (coords) => {
      if (typeof coords[0] === "number") {
        if (coords[0] < minX) minX = coords[0];
        if (coords[0] > maxX) maxX = coords[0];
        if (coords[1] < minY) minY = coords[1];
        if (coords[1] > maxY) maxY = coords[1];
      } else {
        for (const c of coords) scan(c);
      }
    };
    if (feature && feature.geometry && feature.geometry.coordinates) {
      scan(feature.geometry.coordinates);
    }
    bb = [minX, minY, maxX, maxY];
    bboxCache.set(feature, bb);
    return bb;
  }

  function pointInRing(lon, lat, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0];
      const yi = ring[i][1];
      const xj = ring[j][0];
      const yj = ring[j][1];
      const intersect = ((yi > lat) !== (yj > lat)) &&
        (lon < ((xj - xi) * (lat - yi)) / ((yj - yi) || 1e-12) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function pointInPolygonCoords(lon, lat, rings) {
    if (!rings || !rings.length) return false;
    if (!pointInRing(lon, lat, rings[0])) return false;
    for (let i = 1; i < rings.length; i += 1) {
      if (pointInRing(lon, lat, rings[i])) return false;
    }
    return true;
  }

  function pointInFeature(lat, lon, feature) {
    if (!feature || !feature.geometry) return false;
    const bb = featureBbox(feature);
    if (lon < bb[0] || lon > bb[2] || lat < bb[1] || lat > bb[3]) return false;
    const g = feature.geometry;
    if (g.type === "Polygon") return pointInPolygonCoords(lon, lat, g.coordinates);
    if (g.type === "MultiPolygon") {
      for (const poly of g.coordinates) {
        if (pointInPolygonCoords(lon, lat, poly)) return true;
      }
    }
    return false;
  }

  function findContainingInCollection(fc, lat, lon) {
    if (!fc || !Array.isArray(fc.features)) return null;
    for (const f of fc.features) {
      if (pointInFeature(lat, lon, f)) return f;
    }
    return null;
  }

  function collectHitsAtLatLng(latlng) {
    const lat = latlng.lat;
    const lon = latlng.lng;
    const hits = [];

    const flur = findContainingInCollection(bundle.polygons && bundle.polygons.fluren_1870, lat, lon);
    if (flur) {
      const p = flur.properties || {};
      const pid = String(p.place_id || p.id || "");
      hits.push({ type: "place", id: pid, label: p.name || pid, feature: flur });
    }

    const forest = findContainingInCollection(getForestCollection(), lat, lon);
    if (forest) {
      const p = forest.properties || {};
      const fid = String(p.revier_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "forest", id: fid, label: I.pick(p, "name") || p.name || fid, feature: forest });
    }

    const modNatFc = bundle.modern && bundle.modern.nature_polygons;
    if (modNatFc && Array.isArray(modNatFc.features)) {
      for (const f of modNatFc.features) {
        if (pointInFeature(lat, lon, f)) {
          const p = f.properties || {};
          hits.push({
            type: "modern_nature",
            id: String(p.id || p.name || ""),
            label: I.pick(p, "name") || p.name || "",
            feature: f,
            isModern: true
          });
        }
      }
    }

    const geo = findContainingInCollection(bundle.polygons && bundle.polygons.geology_1870, lat, lon);
    if (geo) {
      const p = geo.properties || {};
      const gid = String(p.unit_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "geology", id: gid, label: I.pick(p, "name") || p.name || gid, feature: geo });
    }

    const dial = findContainingInCollection(bundle.polygons && bundle.polygons.dialect_zones_1870, lat, lon);
    if (dial) {
      const p = dial.properties || {};
      const did = String(p.zone_id || p.unit_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "dialect", id: did, label: I.pick(p, "name") || p.name || did, feature: dial });
    }

    return hits;
  }

  function queryLandscapeAt(lat, lon) {
    const flur = findContainingInCollection(bundle.polygons && bundle.polygons.fluren_1870, lat, lon);
    const geo = findContainingInCollection(bundle.polygons && bundle.polygons.geology_1870, lat, lon);
    const dial = findContainingInCollection(bundle.polygons && bundle.polygons.dialect_zones_1870, lat, lon);
    const terr = findContainingInCollection(bundle.polygons && bundle.polygons.territories_1870, lat, lon);
    return {
      placeId: flur && flur.properties ? (flur.properties.place_id || flur.properties.id) : null,
      placeName: flur && flur.properties ? flur.properties.name : null,
      geology: geo && geo.properties ? (I.pick(geo.properties, "name") || geo.properties.name_de || geo.properties.unit_id) : "",
      dialect: dial && dial.properties ? (I.pick(dial.properties, "name") || dial.properties.name_de || dial.properties.dialect_zone) : "",
      territory: terr && terr.properties ? (terr.properties.landestheil || terr.properties.name_de) : ""
    };
  }

  function refreshTheme() {
    buildBasemaps();
    setMode(currentMode);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  return {
    init,
    setBasemap,
    setHillshade,
    setContours,
    setSwipeForceTopPlus,
    setOverlayOpacity,
    setMode,
    highlightFeature,
    highlightPlace,
    highlightEntity,
    findPolygonFeature,
    clearHighlight,
    collectHitsAtLatLng,
    queryLandscapeAt,
    getModernPop: (pid) => modernPopByPlaceId.get(String(pid)) || null,
    getModernClimate: (pid) => modernClimateByPlaceId.get(String(pid)) || null,
    refreshTheme,
    getMode: () => currentMode,
    getBasemap: () => currentBase,
    isHillshadeEnabled: () => hillshadeEnabled,
    isContoursEnabled: () => contoursEnabled
  };
})();
