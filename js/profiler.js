window.REUSS_PROFILER = (() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;

  let map = null;
  let bundle = null;
  let handlers = {};

  let active = false;
  let waypoints = [];
  let drawGroup = null;
  let previewLine = null;
  let customTransect = null;
  let demRow0IsNorth = true;

  function init(leafletMap, atlasBundle, cb) {
    map = leafletMap;
    bundle = atlasBundle;
    handlers = cb || {};

    detectDemOrientation();
    drawGroup = L.layerGroup().addTo(map);

    map.on("click", (ev) => {
      if (!active) return;
      addWaypoint(ev.latlng);
    });

    map.on("dblclick", (ev) => {
      if (!active) return;
      L.DomEvent.stop(ev);
      setActive(false);
    });

    map.on("mousemove", (ev) => {
      if (!active || !waypoints.length) return;
      const last = waypoints[waypoints.length - 1];
      if (!previewLine) {
        previewLine = L.polyline([last, ev.latlng], {
          pane: "pane-profile",
          interactive: false,
          color: S.isDark() ? "#d9a473" : "#743d25",
          weight: 1.5,
          dashArray: "4 4",
          opacity: 0.7
        }).addTo(drawGroup);
      } else {
        previewLine.setLatLngs([last, ev.latlng]);
      }
    });
  }

  function detectDemOrientation() {
    const grid = bundle && bundle.basemap && bundle.basemap.dem_grid;
    if (!grid || !Array.isArray(grid.elev_m) || !grid.rows || !grid.cols) return;
    if (grid.origin === "south" || grid.row0 === "south") {
      demRow0IsNorth = false;
      return;
    }
    if (grid.origin === "north" || grid.row0 === "north") {
      demRow0IsNorth = true;
      return;
    }
    /* Auto-verify: North Reuss (Gera) is lowland ~220 m, South Reuss (Frankenwald) is upland ~620 m */
    const cols = grid.cols;
    const rows = grid.rows;
    let sumTop = 0;
    let sumBot = 0;
    for (let c = 0; c < cols; c += 1) {
      sumTop += Number(grid.elev_m[c] || 0);
      sumBot += Number(grid.elev_m[(rows - 1) * cols + c] || 0);
    }
    demRow0IsNorth = (sumTop / cols) < (sumBot / cols);
  }

  function sampleElevation(lat, lon) {
    const grid = bundle && bundle.basemap && bundle.basemap.dem_grid;
    if (!grid || !Array.isArray(grid.elev_m) || !grid.bounds) return null;
    const [south, west, north, east] = grid.bounds;
    if (lat < south || lat > north || lon < west || lon > east) return null;

    const u = (lon - west) / Math.max(1e-9, east - west);
    const vRaw = (lat - south) / Math.max(1e-9, north - south);
    const v = demRow0IsNorth ? (1 - vRaw) : vRaw;

    const cF = Math.max(0, Math.min(grid.cols - 1, u * (grid.cols - 1)));
    const rF = Math.max(0, Math.min(grid.rows - 1, v * (grid.rows - 1)));
    const c0 = Math.floor(cF);
    const r0 = Math.floor(rF);
    const c1 = Math.min(grid.cols - 1, c0 + 1);
    const r1 = Math.min(grid.rows - 1, r0 + 1);
    const dc = cF - c0;
    const dr = rF - r0;

    const at = (r, c) => Number(grid.elev_m[r * grid.cols + c] ?? 0);
    const top = at(r0, c0) * (1 - dc) + at(r0, c1) * dc;
    const bot = at(r1, c0) * (1 - dc) + at(r1, c1) * dc;
    return Math.round(top * (1 - dr) + bot * dr);
  }

  function setActive(enabled) {
    active = Boolean(enabled);
    const mapEl = document.getElementById("map");
    if (mapEl) mapEl.classList.toggle("is-profiling", active);

    const banner = document.getElementById("profile-banner");
    if (banner) banner.hidden = !active && waypoints.length === 0;

    if (!active && previewLine && drawGroup) {
      drawGroup.removeLayer(previewLine);
      previewLine = null;
    }

    if (map) {
      if (active) map.doubleClickZoom.disable();
      else map.doubleClickZoom.enable();
    }

    for (const id of ["btn-profile-toggle", "btn-profile-ctrl"]) {
      const btn = document.getElementById(id);
      if (btn) btn.setAttribute("aria-pressed", String(active));
    }
    updateBanner();
  }

  function toggle() {
    setActive(!active);
  }

  function addWaypoint(latlng) {
    waypoints.push(latlng);
    redrawLine();
    recomputeProfile();
  }

  function undoWaypoint() {
    if (!waypoints.length) return;
    waypoints.pop();
    redrawLine();
    recomputeProfile();
  }

  function clear() {
    waypoints = [];
    customTransect = null;
    previewLine = null;
    if (drawGroup) drawGroup.clearLayers();
    updateBanner();
    const banner = document.getElementById("profile-banner");
    if (banner && !active) banner.hidden = true;
    if (handlers.onProfileChange) handlers.onProfileChange(null);
  }

  function redrawLine() {
    if (!drawGroup) return;
    drawGroup.clearLayers();
    previewLine = null;
    if (!waypoints.length) return;

    const accent = S.isDark() ? "#d9a473" : "#743d25";

    if (waypoints.length >= 2) {
      L.polyline(waypoints, {
        pane: "pane-profile",
        interactive: false,
        color: accent,
        weight: 2.5,
        dashArray: "7 4",
        opacity: 0.95
      }).addTo(drawGroup);
    }

    waypoints.forEach((pt) => {
      L.marker(pt, {
        pane: "pane-profile",
        interactive: false,
        icon: L.divIcon({
          className: "point-marker-wrap",
          html: '<div class="profile-vertex-dot"></div>',
          iconSize: [10, 10],
          iconAnchor: [5, 5]
        })
      }).addTo(drawGroup);
    });
  }

  function totalDistanceKm(pts) {
    let meters = 0;
    for (let i = 1; i < pts.length; i += 1) {
      meters += map.distance(pts[i - 1], pts[i]);
    }
    return meters / 1000;
  }

  function recomputeProfile() {
    updateBanner();
    if (waypoints.length < 2) {
      customTransect = null;
      if (handlers.onProfileChange) handlers.onProfileChange(null);
      return;
    }

    const segLengths = [];
    let totalM = 0;
    for (let i = 1; i < waypoints.length; i += 1) {
      const d = map.distance(waypoints[i - 1], waypoints[i]);
      segLengths.push(d);
      totalM += d;
    }
    const totalKm = totalM / 1000;
    if (totalKm < 0.05) return;

    const samples = 84;
    const points = [];
    let ascent = 0;
    let prevElev = null;
    let minElev = Infinity;
    let maxElev = -Infinity;
    let lastPlaceName = null;

    for (let s = 0; s <= samples; s += 1) {
      const targetM = (s / samples) * totalM;
      let acc = 0;
      let segIdx = 0;
      while (segIdx < segLengths.length - 1 && acc + segLengths[segIdx] < targetM) {
        acc += segLengths[segIdx];
        segIdx += 1;
      }
      const frac = segLengths[segIdx] > 0 ? Math.min(1, Math.max(0, (targetM - acc) / segLengths[segIdx])) : 0;
      const a = waypoints[segIdx];
      const b = waypoints[segIdx + 1];
      const lat = a.lat + (b.lat - a.lat) * frac;
      const lon = a.lng + (b.lng - a.lng) * frac;
      const elev = sampleElevation(lat, lon) ?? 350;
      const land = window.REUSS_POLYGONS.queryLandscapeAt(lat, lon);

      if (prevElev != null && elev > prevElev) ascent += (elev - prevElev);
      prevElev = elev;
      if (elev < minElev) minElev = elev;
      if (elev > maxElev) maxElev = elev;

      let lbl = "";
      if (land.placeName && land.placeName !== lastPlaceName) {
        lbl = land.placeName;
        lastPlaceName = land.placeName;
      }

      points.push({
        km: (targetM / 1000),
        lat,
        lon,
        elev_m: elev,
        label: lbl,
        nearest_place_id: land.placeId || null,
        geology: land.geology || "",
        dialect: land.dialect || "",
        territory: land.territory || ""
      });
    }

    customTransect = {
      isCustom: true,
      title_de: `${I.t("transect_custom")} (${I.fmtDec(totalKm, 1)} km / ${I.fmtDec(totalKm / 7.4204, 2)} ${I.t("units_meilen")})`,
      title_en: `${I.t("transect_custom")} (${I.fmtDec(totalKm, 1)} km / ${I.fmtDec(totalKm / 7.4204, 2)} ${I.t("units_meilen")})`,
      total_km: totalKm,
      meilen: totalKm / 7.4204,
      wegstunden: totalKm / 4.44,
      min_elev_m: minElev,
      max_elev_m: maxElev,
      ascent_m: Math.round(ascent),
      points
    };

    if (handlers.onProfileChange) handlers.onProfileChange(customTransect);
  }

  function updateBanner() {
    const statsEl = document.getElementById("profile-banner-stats");
    const banner = document.getElementById("profile-banner");
    if (!statsEl || !banner) return;

    if (waypoints.length < 2) {
      statsEl.textContent = I.t("profile_hint");
      return;
    }

    const km = totalDistanceKm(waypoints);
    const meilen = km / 7.4204;
    const stunden = km / 4.44;
    statsEl.textContent = `${I.fmtDec(km, 1)} km  |  ${I.fmtDec(meilen, 2)} ${I.t("units_meilen")}  |  ${I.fmtDec(stunden, 1)} ${I.t("units_wegstunden")}`;
  }

  function refreshTheme() {
    if (waypoints.length) redrawLine();
  }

  return {
    init,
    sampleElevation,
    setActive,
    toggle,
    addWaypoint,
    undoWaypoint,
    clear,
    refreshTheme,
    isActive: () => active,
    getCustomTransect: () => customTransect
  };
})();
