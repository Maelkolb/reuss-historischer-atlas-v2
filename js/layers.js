window.REUSS_LAYERS = (() => {
  const S = window.REUSS_SYMBOLOGY;
  const I = window.REUSS_I18N;

  let map = null;
  let bundle = null;
  let handlers = {};

  let corridorGroups = { rivers: null, transport: null, isoglosses: null };
  let modernGroups = { climate: null, nature: null, infra: null };
  let labelsGroup = null;
  let pointsGroup = null;
  let transectMarker = null;

  let activeCorridors = new Set(["rivers"]);
  let activePointLayers = new Set(["elevation_peaks", "climate_stations"]);
  let activeModernLayers = new Set();
  let swipeForceModern = false;
  let yearRange = [999, 1870];
  let statusFilter = "all";
  let layerStats = {};

  function init(leafletMap, atlasBundle, cb) {
    map = leafletMap;
    bundle = atlasBundle;
    handlers = cb || {};

    labelsGroup = L.layerGroup().addTo(map);
    pointsGroup = L.layerGroup().addTo(map);

    buildCorridors();
    buildModernLayers();
    buildCartographicLabels();

    map.on("zoomend", () => {
      buildCartographicLabels();
      renderPoints();
      updateDualScale();
    });
    map.on("moveend", () => {
      buildCartographicLabels();
      updateDualScale();
    });
    updateDualScale();
  }

  function buildCorridors() {
    Object.values(corridorGroups).forEach((g) => {
      if (g && map.hasLayer(g)) map.removeLayer(g);
    });

    const dark = S.isDark();
    const waterColor = dark ? "#84aed4" : "#244a6e";
    const waterWash = dark ? "#4c6c87" : "#5e83a3";

    const riversGrp = L.layerGroup();
    const bm = bundle.basemap || {};

    if (bm.ponds && Array.isArray(bm.ponds.features)) {
      L.geoJSON(bm.ponds, {
        pane: "pane-corridors",
        style: {
          fillColor: waterColor,
          fillOpacity: dark ? 0.54 : 0.46,
          color: waterColor,
          weight: 0.9,
          opacity: 0.85
        },
        onEachFeature: (f, layer) => {
          const name = (f.properties && (I.pick(f.properties, "name") || f.properties.name)) || "Teich";
          bindHover(layer, `<div class="hc-title">${esc(name)}</div>`);
        }
      }).addTo(riversGrp);
    }

    if (bm.rivers && Array.isArray(bm.rivers.features)) {
      L.geoJSON(bm.rivers, {
        pane: "pane-corridors",
        style: (f) => {
          const p = f.properties || {};
          const rank = Number(p.rank || p.order || 2);
          const isFloesse = Boolean(p.floesse || p.floesse_timber || p.timber_floating);
          const isPearl = Boolean(p.perlmuschel || p.pearl_mussel);
          return {
            color: isPearl ? (dark ? "#9ec4e8" : "#1c5a8a") : (rank === 1 ? waterColor : waterWash),
            weight: rank === 1 ? 2.5 : (isFloesse ? 2.0 : 1.4),
            opacity: rank === 1 ? 0.95 : 0.84,
            dashArray: isFloesse && rank > 1 ? "6 3" : null
          };
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const name = I.pick(p, "name") || p.name || "Gewässer";
          const tags = [];
          if (p.floesse || p.timber_floating) tags.push(I.t("fact_floesse"));
          if (p.perlmuschel || p.pearl_mussel) tags.push(I.t("fact_perlmuschel"));
          if (p.mills) tags.push(`${p.mills} ${I.t("fact_mills")}`);
          bindHover(layer, `<div class="hc-title">${esc(name)}</div>${tags.length ? `<div class="hc-accent">${esc(tags.join(", "))}</div>` : ""}`);
          layer.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "river", id: String(p.id || name), label: name, feature: f });
            }
          });
        }
      }).addTo(riversGrp);
    }

    if (bm.watershed && Array.isArray(bm.watershed.features)) {
      L.geoJSON(bm.watershed, {
        pane: "pane-corridors",
        style: {
          color: dark ? "#c99f77" : "#7c4c34",
          weight: 1.6,
          opacity: 0.86,
          dashArray: "7 5 2 5"
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const name = I.pick(p, "name") || p.name || I.t("watershed_line");
          bindHover(layer, `<div class="hc-title">${esc(name)}</div>`);
        }
      }).addTo(riversGrp);
    }

    const transportGrp = L.layerGroup();
    if (bm.transport_1870 && Array.isArray(bm.transport_1870.features)) {
      L.geoJSON(bm.transport_1870, {
        pane: "pane-corridors",
        style: (f) => {
          const p = f.properties || {};
          const kind = String(p.kind || p.type || p.mode || "").toLowerCase();
          const isRail = kind.includes("rail") || kind.includes("bahn");
          return {
            color: isRail ? (dark ? "#e7e0cf" : "#24211c") : (dark ? "#c4966e" : "#7a4e32"),
            weight: isRail ? 2.4 : 1.7,
            opacity: 0.9,
            dashArray: isRail ? "8 4" : null
          };
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const name = I.pick(p, "name") || p.name || "Verkehrsweg";
          const yr = p.year || p.opened_year ? ` (${p.year || p.opened_year})` : "";
          bindHover(layer, `<div class="hc-title">${esc(name + yr)}</div>`);
          layer.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "transport", id: String(p.id || name), label: name, feature: f });
            }
          });
        }
      }).addTo(transportGrp);
    }

    const isoglossGrp = L.layerGroup();
    if (bm.dialect_isoglosses && Array.isArray(bm.dialect_isoglosses.features)) {
      L.geoJSON(bm.dialect_isoglosses, {
        pane: "pane-corridors",
        style: {
          color: dark ? "#d88a82" : "#8f3b3e",
          weight: 2.0,
          opacity: 0.92,
          dashArray: "5 4"
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const name = I.pick(p, "name") || p.name || I.t("entity_isogloss");
          bindHover(layer, `<div class="hc-title">${esc(name)}</div>`);
          layer.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "isogloss", id: String(p.id || name), label: name, feature: f });
            }
          });
        }
      }).addTo(isoglossGrp);
    }

    corridorGroups = { rivers: riversGrp, transport: transportGrp, isoglosses: isoglossGrp };
    syncCorridors();
  }

  function buildModernLayers() {
    Object.values(modernGroups).forEach((g) => {
      if (g && map.hasLayer(g)) map.removeLayer(g);
    });

    const mod = bundle.modern || {};
    const dark = S.isDark();

    /* Modern nature: Bleiloch 1932, Hohenwarte 1942, Naturpark, NSG reserves */
    const natureGrp = L.layerGroup();
    if (mod.nature_polygons && Array.isArray(mod.nature_polygons.features)) {
      L.geoJSON(mod.nature_polygons, {
        pane: "pane-modern-nature",
        style: (f) => {
          const kind = String((f.properties && f.properties.kind) || "").toLowerCase();
          const isRes = kind.includes("reservoir");
          if (isRes) {
            return {
              fillColor: dark ? "#4d91b8" : "#1c6794",
              fillOpacity: dark ? 0.72 : 0.68,
              color: dark ? "#9ed0ec" : "#0e4366",
              weight: 1.5,
              opacity: 0.95
            };
          }
          const isPark = kind.includes("naturpark");
          return {
            fillColor: dark ? "#3f8c7a" : "#2b6b64",
            fillOpacity: isPark ? (dark ? 0.14 : 0.12) : (dark ? 0.34 : 0.28),
            color: dark ? "#6dbbb1" : "#2b6b64",
            weight: isPark ? 1.5 : 1.2,
            dashArray: isPark ? "6 4" : null,
            opacity: 0.86
          };
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const name = I.pick(p, "name") || p.name || "";
          const yr = p.year_est ? ` (${p.year_est})` : "";
          const impact = I.pick(p, "impact_1870") || "";
          bindHover(layer,
            `<div class="hc-title">${esc(name + yr)}</div>` +
            (p.area_km2 ? `<div class="hc-modern">${I.fmtDec(p.area_km2, 1)} km²</div>` : "") +
            (impact ? `<div class="hc-line">${esc(truncate(impact, 95))}</div>` : "")
          );
          layer.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "modern_nature", id: String(p.id || name), label: name, feature: f, isModern: true });
            }
          });
        }
      }).addTo(natureGrp);
    }

    /* Modern infrastructure: A4 / A9 motorways, modern rail, modern economy sites */
    const infraGrp = L.layerGroup();
    if (mod.economy_corridors && Array.isArray(mod.economy_corridors.features)) {
      L.geoJSON(mod.economy_corridors, {
        pane: "pane-modern-corridors",
        style: (f) => {
          const kind = String((f.properties && f.properties.kind) || "").toLowerCase();
          const isMway = kind.includes("motorway") || kind.includes("autobahn");
          return {
            color: isMway ? (dark ? "#5998c9" : "#225a8c") : (dark ? "#7ab8ae" : "#2b6b64"),
            weight: isMway ? 3.0 : 1.7,
            opacity: 0.9,
            dashArray: isMway ? null : "6 4"
          };
        },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          const title = [p.ref, I.pick(p, "name") || p.name].filter(Boolean).join(" ");
          const note = I.pick(p, "note") || "";
          bindHover(layer, `<div class="hc-title">${esc(title)}</div>${note ? `<div class="hc-modern">${esc(truncate(note, 90))}</div>` : ""}`);
          layer.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "modern_corridor", id: String(p.ref || p.name || title), label: title, feature: f, isModern: true });
            }
          });
        }
      }).addTo(infraGrp);
    }

    for (const site of (mod.economy_sites || [])) {
      if (site.lat == null || site.lon == null) continue;
      const html = `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><rect x="3.5" y="3.5" width="13" height="13" fill="${dark ? "#6dbbb1" : "#2b6b64"}" stroke="${dark ? "#181714" : "#f8f4eb"}" stroke-width="1.4"/><circle cx="10" cy="10" r="2.6" fill="${dark ? "#181714" : "#f8f4eb"}"/></svg>`;
      const m = L.marker([site.lat, site.lon], {
        pane: "pane-modern-points",
        icon: L.divIcon({ className: "point-marker-wrap", html, iconSize: [16, 16], iconAnchor: [8, 8] })
      });
      bindHover(m,
        `<div class="hc-title">${esc(site.name)}</div>` +
        `<div class="hc-line">1870: ${esc(truncate(I.pick(site, "sector_1870"), 70))}</div>` +
        `<div class="hc-modern">${esc(I.t("tab_modern"))}: ${esc(truncate(I.pick(site, "sector_today"), 70))}</div>`
      );
      m.on("click", (ev) => {
        if (handlers.isProfiling && handlers.isProfiling()) return;
        L.DomEvent.stopPropagation(ev);
        if (handlers.onMapFeatureClick) {
          handlers.onMapFeatureClick(ev.latlng, { type: "modern_economy", id: String(site.place_id || site.name), label: site.name, record: site, isModern: true });
        }
      });
      m.addTo(infraGrp);
    }

    /* Modern climate warming stations */
    const climateGrp = L.layerGroup();
    for (const st of (mod.climate_stations || [])) {
      if (st.lat == null || st.lon == null) continue;
      const rel = st.reliable_series !== false;
      const delta = st.delta_mean_c != null ? `${I.fmtSignedDec(st.delta_mean_c, 1)}°${rel ? "" : "*"}` : "Heute";
      const bg = rel ? (dark ? "#2c1d19" : "#f8efe8") : (dark ? "rgba(33,31,27,0.92)" : "rgba(244,239,228,0.92)");
      const bdr = rel
        ? `1.3px solid ${dark ? "#e07b5a" : "#b6482b"}`
        : `1.2px dashed ${dark ? "#8b8374" : "#6e6659"}`;
      const col = rel ? (dark ? "#f0a186" : "#96341a") : (dark ? "#bfb6a3" : "#4c463c");
      const fw = rel ? "600" : "500";
      const html = `<div style="padding:1px 5px;background:${bg};border:${bdr};color:${col};font-family:var(--mono);font-size:10.5px;font-weight:${fw};white-space:nowrap;box-shadow:var(--shadow)">${esc(delta)}</div>`;
      const m = L.marker([st.lat, st.lon], {
        pane: "pane-modern-points",
        icon: L.divIcon({ className: "point-marker-wrap", html, iconSize: null, iconAnchor: [-10, 20] })
      });
      const caveat = !rel ? `<div class="hc-line">${esc(I.getLang() === "de" ? "* Kurze / ungeschützte Messreihe (Brückner S. 57 f.)" : "* Short / unshielded series (Brückner pp. 57–58)")}</div>` : "";
      bindHover(m,
        `<div class="hc-title">${esc(st.name)}</div>` +
        `<div class="hc-accent">1856–1867: ${I.fmtDec(st.hist_mean_c, 1)} °C</div>` +
        `<div class="hc-modern">1991–2020: ${I.fmtDec(st.mod_mean_c, 1)} °C (${I.fmtSignedDec(st.delta_mean_c, 1)} °C)</div>` +
        caveat
      );
      m.on("click", (ev) => {
        if (handlers.isProfiling && handlers.isProfiling()) return;
        L.DomEvent.stopPropagation(ev);
        if (handlers.onMapFeatureClick) {
          handlers.onMapFeatureClick(ev.latlng, { type: "modern_climate", id: String(st.place_id || st.name), label: st.name, record: st, isModern: true });
        }
      });
      m.addTo(climateGrp);
    }

    modernGroups = { climate: climateGrp, nature: natureGrp, infra: infraGrp };
    syncModernLayers();
  }

  function syncCorridors() {
    for (const [id, grp] of Object.entries(corridorGroups)) {
      if (!grp) continue;
      if (activeCorridors.has(id)) {
        if (!map.hasLayer(grp)) grp.addTo(map);
      } else if (map.hasLayer(grp)) {
        map.removeLayer(grp);
      }
    }
  }

  function syncModernLayers() {
    for (const [id, grp] of Object.entries(modernGroups)) {
      if (!grp) continue;
      const show = swipeForceModern || activeModernLayers.has(id);
      if (show) {
        if (!map.hasLayer(grp)) grp.addTo(map);
      } else if (map.hasLayer(grp)) {
        map.removeLayer(grp);
      }
    }
  }

  function setCorridors(list) {
    activeCorridors = new Set(list || []);
    syncCorridors();
    buildCartographicLabels();
  }

  function toggleCorridor(id, enabled) {
    if (enabled) activeCorridors.add(id);
    else activeCorridors.delete(id);
    syncCorridors();
    buildCartographicLabels();
  }

  function setModernLayers(list) {
    activeModernLayers = new Set(list || []);
    syncModernLayers();
    buildCartographicLabels();
  }

  function toggleModernLayer(id, enabled) {
    if (enabled) activeModernLayers.add(id);
    else activeModernLayers.delete(id);
    syncModernLayers();
    buildCartographicLabels();
  }

  function setSwipeForceModern(enabled) {
    swipeForceModern = Boolean(enabled);
    syncModernLayers();
  }

  /* Collision-culled zoom-progressive Handatlas typography */
  function buildCartographicLabels() {
    if (!labelsGroup || !bundle || !map) return;
    labelsGroup.clearLayers();
    const zoom = map.getZoom();
    const bm = bundle.basemap || {};
    const occupied = [];

    const tryPlaceLabel = (lat, lon, text, className, paneName, anchor = [0, 0], padX = 5, padY = 2) => {
      const pt = map.latLngToContainerPoint([lat, lon]);
      const charW = className.includes("territory") ? 8.2 : (className.includes("town") ? 7.0 : 6.2);
      const w = Math.max(26, text.length * charW) + padX * 2;
      const h = 15 + padY * 2;
      const x1 = pt.x - w / 2 - anchor[0];
      const y1 = pt.y - h / 2 - anchor[1];
      const box = [x1, y1, x1 + w, y1 + h];
      for (const o of occupied) {
        if (box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1]) return false;
      }
      occupied.push(box);
      L.marker([lat, lon], {
        pane: paneName,
        interactive: false,
        icon: L.divIcon({ className, html: esc(text), iconSize: null, iconAnchor: anchor })
      }).addTo(labelsGroup);
      return true;
    };

    /* 1. Towns & prominent settlements first (highest legibility priority) */
    const places = Object.values(bundle.places || {})
      .filter((pl) => pl.lat != null && pl.lon != null)
      .sort((a, b) => {
        const score = (x) => {
          const k = String(x.kind || "").toLowerCase();
          return (k.includes("stadt") ? 100000 : (k.includes("flecken") ? 40000 : 0)) + Number((x.pop_series && x.pop_series["1867"]) || x.inhabitants_1867 || 0);
        };
        return score(b) - score(a);
      });

    for (const pl of places) {
      const kind = String(pl.kind || "").toLowerCase();
      const isTown = kind.includes("stadt") || kind.includes("flecken");
      const pop = Number((pl.pop_series && pl.pop_series["1867"]) || pl.inhabitants_1867 || 0);
      if (isTown) {
        tryPlaceLabel(pl.lat, pl.lon, pl.name, "map-label-town", "pane-labels", [-6, 10], 4, 2);
      } else if ((zoom >= 11 && pop >= 420) || (zoom >= 12 && pop >= 160) || zoom >= 13) {
        tryPlaceLabel(pl.lat, pl.lon, pl.name, "map-label-village", "pane-labels", [-5, 9], 3, 1);
      }
    }

    /* 2. Territories (at overview zoom) */
    const terrFc = bundle.polygons && bundle.polygons.territories_1870;
    if (zoom <= 10 && terrFc && Array.isArray(terrFc.features)) {
      const shortNames = {
        "Gera-Hauptland": "Gera",
        "Gera-Exklave-Lichtenberg": "Exkl. Lichtenberg",
        "Pflege-Reichenfels-Hohenleuben": "Pflege Reichenfels",
        "Schleiz-Hauptland": "Schleiz",
        "Lobenstein-Ebersdorf-Oberland": "Lobenstein-Ebersdorf"
      };
      for (const f of terrFc.features) {
        const p = f.properties || {};
        if (p.label_lat == null || p.label_lon == null) continue;
        const lbl = shortNames[p.exclave_group || p.landestheil || p.name_de] || p.landestheil || p.name_de;
        if (lbl) tryPlaceLabel(p.label_lat, p.label_lon, lbl, "map-label-territory", "pane-labels");
      }
    }

    /* 3. Rivers */
    if (activeCorridors.has("rivers") && bm.rivers && Array.isArray(bm.rivers.features)) {
      for (const f of bm.rivers.features) {
        const p = f.properties || {};
        const rank = Number(p.rank || p.order || 2);
        if (rank > 1 && zoom < 11) continue;
        const pt = midpointOfGeometry(f.geometry);
        const name = I.pick(p, "name") || p.name;
        if (pt && name) tryPlaceLabel(pt[0], pt[1], name, "map-label-water", "pane-labels");
      }
    }

    /* 4. Neighbour states */
    const nbList = Array.isArray(bm.neighbours)
      ? bm.neighbours
      : (bm.neighbours && Array.isArray(bm.neighbours.states) ? bm.neighbours.states : []);
    for (const nb of nbList) {
      const lat = nb.lat ?? nb.label_lat;
      const lon = nb.lon ?? nb.label_lon;
      const name = nb.name_de || nb.name;
      if (lat != null && lon != null && name) {
        tryPlaceLabel(lat, lon, name, "map-label-neighbour", "pane-neighbours");
      }
    }

    /* 5. Isoglosses */
    if (activeCorridors.has("isoglosses") && bm.dialect_isoglosses && Array.isArray(bm.dialect_isoglosses.features)) {
      for (const f of bm.dialect_isoglosses.features) {
        const p = f.properties || {};
        const pt = midpointOfGeometry(f.geometry);
        const name = I.pick(p, "name") || p.name;
        if (pt && name) tryPlaceLabel(pt[0], pt[1], name, "map-label-isogloss", "pane-labels");
      }
    }
  }

  function midpointOfGeometry(geom) {
    if (!geom || !geom.coordinates) return null;
    if (geom.type === "LineString" && geom.coordinates.length) {
      const mid = geom.coordinates[Math.floor(geom.coordinates.length / 2)];
      return [mid[1], mid[0]];
    }
    if (geom.type === "MultiLineString" && geom.coordinates.length) {
      const longest = geom.coordinates.reduce((a, b) => (b.length > a.length ? b : a), geom.coordinates[0]);
      if (!longest || !longest.length) return null;
      const mid = longest[Math.floor(longest.length / 2)];
      return [mid[1], mid[0]];
    }
    return null;
  }

  function recordYear(rec) {
    const y = rec.year ?? rec.year_start ?? rec.date_year ?? rec.first_mention_year;
    if (y === null || y === undefined || y === "") return null;
    const n = parseInt(String(y), 10);
    return Number.isNaN(n) ? null : n;
  }

  function isRecordHistoric(rec) {
    const st = String(rec.status || "").toLowerCase();
    return st.includes("abandoned") || st.includes("extinct") || st.includes("declining") || st.includes("historic");
  }

  function passesFilters(rec) {
    if (statusFilter === "historic" && !isRecordHistoric(rec)) return false;
    if (statusFilter === "active" && isRecordHistoric(rec)) return false;
    if (yearRange[0] <= 999 && yearRange[1] >= 1870) return true;
    const y = recordYear(rec);
    if (y === null) return true;
    return y >= yearRange[0] && y <= yearRange[1];
  }

  function resolveCoords(rec) {
    if (rec.lat != null && rec.lon != null) return [Number(rec.lat), Number(rec.lon)];
    const pl = rec.place_id && bundle.places && bundle.places[rec.place_id];
    if (pl && pl.lat != null && pl.lon != null) return [Number(pl.lat), Number(pl.lon)];
    return null;
  }

  function renderPoints() {
    if (!pointsGroup || !bundle) return;
    pointsGroup.clearLayers();
    layerStats = {};

    const zoom = map.getZoom();
    const overviewMode = zoom < 11;
    const allLayers = bundle.point_layers || {};
    const byCoordKey = new Map();

    for (const def of S.POINT_LAYERS) {
      const rawList = Array.isArray(allLayers[def.id]) ? allLayers[def.id] : [];
      const filtered = rawList.filter(passesFilters);
      let mapped = 0;

      const geocoded = [];
      for (const rec of filtered) {
        const coords = resolveCoords(rec);
        if (!coords) continue;
        mapped += 1;
        if (activePointLayers.has(def.id)) geocoded.push({ rec, coords });
      }
      layerStats[def.id] = { total: filtered.length, mapped };

      if (!activePointLayers.has(def.id) || !geocoded.length) continue;

      if (overviewMode && geocoded.length > 26) {
        const cellDeg = def.id === "elevation_peaks" ? 0.085 : 0.062;
        const cells = new Map();
        for (const item of geocoded) {
          const ck = `${Math.floor(item.coords[0] / cellDeg)},${Math.floor(item.coords[1] / cellDeg)}`;
          if (!cells.has(ck)) cells.set(ck, []);
          cells.get(ck).push(item);
        }
        for (const items of cells.values()) {
          items.sort((a, b) => pointPriority(b.rec, def.id) - pointPriority(a.rec, def.id));
          const lead = items[0];
          const key = lead.rec.place_id || `${lead.coords[0].toFixed(4)},${lead.coords[1].toFixed(4)}`;
          if (!byCoordKey.has(key)) byCoordKey.set(key, { coords: lead.coords, placeId: lead.rec.place_id || null, groups: new Map() });
          const bucket = byCoordKey.get(key);
          if (!bucket.groups.has(def.id)) bucket.groups.set(def.id, []);
          for (const it of items) bucket.groups.get(def.id).push(it.rec);
        }
      } else {
        for (const { rec, coords } of geocoded) {
          const key = rec.place_id || `${coords[0].toFixed(4)},${coords[1].toFixed(4)}`;
          if (!byCoordKey.has(key)) byCoordKey.set(key, { coords, placeId: rec.place_id || null, groups: new Map() });
          const bucket = byCoordKey.get(key);
          if (!bucket.groups.has(def.id)) bucket.groups.set(def.id, []);
          bucket.groups.get(def.id).push(rec);
        }
      }
    }

    for (const bucket of byCoordKey.values()) {
      const entries = Array.from(bucket.groups.entries());
      const k = entries.length;
      if (k > 1) {
        L.marker(bucket.coords, {
          pane: "pane-hist-points",
          interactive: false,
          icon: L.divIcon({ className: "point-marker-wrap", html: '<div class="point-anchor-dot"></div>', iconSize: [4, 4], iconAnchor: [2, 2] })
        }).addTo(pointsGroup);
      }

      entries.forEach(([layerId, recs], idx) => {
        const count = recs.length;
        const baseSz = layerId === "elevation_peaks" ? 9 : 11;
        const size = Math.round(Math.min(overviewMode ? 17 : 22, Math.max(10, baseSz + Math.sqrt(count) * (overviewMode ? 1.8 : 2.8))));
        const allHistoric = recs.every(isRecordHistoric);

        let dx = 0;
        let dy = 0;
        if (k > 1) {
          const angle = (2 * Math.PI * idx) / k - Math.PI / 2;
          const radius = k <= 3 ? 9 : 12;
          dx = Math.round(Math.cos(angle) * radius);
          dy = Math.round(Math.sin(angle) * radius);
        }

        const svg = S.pointGlyphSvg(layerId, size, { hollow: allHistoric });
        const marker = L.marker(bucket.coords, {
          pane: "pane-hist-points",
          zIndexOffset: 500 - size * 10,
          icon: L.divIcon({
            className: "point-marker-wrap",
            html: svg,
            iconSize: [size, size],
            iconAnchor: [Math.round(size / 2) - dx, Math.round(size / 2) - dy]
          })
        });

        const pl = bucket.placeId && bundle.places && bundle.places[bucket.placeId];
        const title = (pl && pl.name) || I.pick(recs[0], "name") || recs[0].title || recs[0].name || I.t(`pt_${layerId}`);
        const preview = recs.slice(0, 2).map((r) => {
          const yr = recordYear(r);
          const lbl = I.pick(r, "title") || I.pick(r, "label") || r.title || r.name || r.category || "";
          return yr ? `${yr}: ${lbl}` : lbl;
        }).filter(Boolean);

        bindHover(marker,
          `<div class="hc-title">${esc(title)}</div>` +
          `<div class="hc-accent">${esc(I.t(`pt_${layerId}`))} (${I.fmtInt(count)})</div>` +
          preview.map((l) => `<div class="hc-line">${esc(truncate(l, 72))}</div>`).join("")
        );

        marker.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          if (!handlers.onMapFeatureClick) return;
          if (bucket.placeId && bundle.places && bundle.places[bucket.placeId]) {
            handlers.onMapFeatureClick(ev.latlng, { type: "place", id: bucket.placeId, label: title, focusLayer: layerId, records: recs });
          } else {
            handlers.onMapFeatureClick(ev.latlng, { type: "point", id: `${layerId}:${idx}`, label: title, layerId, records: recs, title });
          }
        });

        marker.addTo(pointsGroup);
      });
    }
  }

  function pointPriority(rec, layerId) {
    if (layerId === "elevation_peaks") return Number(rec.metric_value ?? rec.elevation_m ?? rec.value ?? 0);
    const pl = rec.place_id && bundle.places && bundle.places[rec.place_id];
    let score = 0;
    if (pl) {
      const kind = String(pl.kind || "").toLowerCase();
      if (kind.includes("stadt")) score += 50000;
      else if (kind.includes("flecken")) score += 20000;
      score += Number((pl.pop_series && pl.pop_series["1867"]) || 0);
    }
    return score;
  }

  function bindHover(layer, html) {
    layer.on("mouseover", (ev) => {
      if (handlers.onHover) handlers.onHover(html, ev.originalEvent);
    });
    layer.on("mousemove", (ev) => {
      if (handlers.onHoverMove) handlers.onHoverMove(ev.originalEvent);
    });
    layer.on("mouseout", () => {
      if (handlers.onHoverOut) handlers.onHoverOut();
    });
  }

  /* Dual engraved scale bar: km + 1870 geogr. Meilen (1 geogr. Meile = 7.4204 km) */
  function updateDualScale() {
    if (!map) return;
    const kmBar = document.getElementById("scale-km-bar");
    const kmVal = document.getElementById("scale-km-val");
    const mBar = document.getElementById("scale-meilen-bar");
    const mVal = document.getElementById("scale-meilen-val");
    if (!kmBar || !kmVal || !mBar || !mVal) return;

    const size = map.getSize();
    const y = size.y / 2;
    const p1 = map.containerPointToLatLng([size.x / 2, y]);
    const p2 = map.containerPointToLatLng([size.x / 2 + 100, y]);
    const metersPer100px = map.distance(p1, p2);
    if (!metersPer100px || metersPer100px <= 0) return;

    const niceKm = [0.5, 1, 2, 5, 10, 20, 50];
    const targetKm = (metersPer100px / 1000) * 0.95;
    let bestKm = niceKm[0];
    for (const k of niceKm) {
      if (k <= targetKm * 1.25) bestKm = k;
    }
    const kmPx = Math.max(28, Math.min(110, Math.round((bestKm * 1000 / metersPer100px) * 100)));
    kmBar.style.width = `${kmPx}px`;
    kmVal.textContent = `${bestKm < 1 ? I.fmtDec(bestKm, 1) : I.fmtInt(bestKm)} km`;

    const niceMeilen = [0.1, 0.25, 0.5, 1, 2, 3, 5];
    const targetM = targetKm / 7.4204;
    let bestM = niceMeilen[0];
    for (const m of niceMeilen) {
      if (m <= targetM * 1.25) bestM = m;
    }
    const mPx = Math.max(28, Math.min(110, Math.round((bestM * 7420.4 / metersPer100px) * 100)));
    mBar.style.width = `${mPx}px`;
    const unit = bestM === 1 ? I.t("units_meile_sg") : I.t("units_meilen");
    mVal.textContent = `${bestM < 1 ? I.fmtDec(bestM, bestM === 0.25 ? 2 : 1) : I.fmtInt(bestM)} ${unit}`;
  }

  function setPointLayers(list) {
    activePointLayers = new Set(list || []);
    renderPoints();
  }

  function togglePointLayer(id, enabled) {
    if (enabled) activePointLayers.add(id);
    else activePointLayers.delete(id);
    renderPoints();
  }

  function setYearRange(minY, maxY) {
    yearRange = [Number(minY), Number(maxY)];
    renderPoints();
  }

  function setStatusFilter(val) {
    statusFilter = val || "all";
    renderPoints();
  }

  function showTransectPoint(pt) {
    if (!map || !pt || pt.lat == null || pt.lon == null) return;
    const html = `<svg viewBox="0 0 22 22" width="22" height="22"><circle cx="11" cy="11" r="8" fill="none" stroke="${S.isDark() ? "#d9a473" : "#743d25"}" stroke-width="2"/><circle cx="11" cy="11" r="3" fill="${S.isDark() ? "#e7e0cf" : "#24211c"}"/></svg>`;
    if (!transectMarker) {
      transectMarker = L.marker([pt.lat, pt.lon], {
        pane: "pane-profile",
        interactive: false,
        zIndexOffset: 900,
        icon: L.divIcon({ className: "point-marker-wrap", html, iconSize: [22, 22], iconAnchor: [11, 11] })
      }).addTo(map);
    } else {
      transectMarker.setLatLng([pt.lat, pt.lon]);
      if (!map.hasLayer(transectMarker)) transectMarker.addTo(map);
    }
  }

  function hideTransectPoint() {
    if (transectMarker && map && map.hasLayer(transectMarker)) {
      map.removeLayer(transectMarker);
    }
  }

  function refreshTheme() {
    buildCorridors();
    buildModernLayers();
    buildCartographicLabels();
    renderPoints();
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function truncate(s, max) {
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  }

  return {
    init,
    setCorridors,
    toggleCorridor,
    setModernLayers,
    toggleModernLayer,
    setSwipeForceModern,
    setPointLayers,
    togglePointLayer,
    setYearRange,
    setStatusFilter,
    renderPoints,
    updateDualScale,
    refreshTheme,
    showTransectPoint,
    hideTransectPoint,
    getActiveCorridors: () => Array.from(activeCorridors),
    getActivePointLayers: () => Array.from(activePointLayers),
    getActiveModernLayers: () => Array.from(activeModernLayers),
    getLayerStats: () => layerStats
  };
})();
