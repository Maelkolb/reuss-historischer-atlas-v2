(() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;
  const P = window.REUSS_POLYGONS;
  const Lyr = window.REUSS_LAYERS;
  const Swipe = window.REUSS_SWIPE;
  const Prof = window.REUSS_PROFILER;
  const Insp = window.REUSS_INSPECTOR;
  const Dock = window.REUSS_DOCK;

  let bundle = null;
  let map = null;
  let defaultBounds = [[50.34, 11.42], [50.99, 12.18]];
  let searchIndex = [];
  let hoverCardEl = null;

  const state = {
    plate: null,
    base: "atlas",
    hillshade: true,
    contours: false,
    opacity: 65,
    poly: "territories_1870",
    corridors: ["rivers"],
    points: ["elevation_peaks", "climate_stations"],
    modern: [],
    swipe: false,
    yearMin: 999,
    yearMax: 1870,
    status: "all",
    entity: null,
    dock: null,
    corr: null
  };

  async function loadBundle() {
    if (window.REUSS_ATLAS_V2) return window.REUSS_ATLAS_V2;
    if (window.REUSS_ATLAS) return window.REUSS_ATLAS;
    const res = await fetch("data/atlas_v2_bundle.json");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function bootstrap() {
    hoverCardEl = document.getElementById("hover-card");
    try {
      bundle = await loadBundle();
    } catch (err) {
      document.getElementById("map").innerHTML = `<div style="padding:72px 24px;font-family:var(--serif)">Atlas-Daten konnten nicht geladen werden (${String(err)}).</div>`;
      return;
    }

    if (bundle.meta && Array.isArray(bundle.meta.bounds)) {
      defaultBounds = bundle.meta.bounds;
    }

    initTheme();
    I.setLang("de");
    initMap();

    const sharedMapHandlers = {
      isProfiling: () => Prof.isActive(),
      onHover: showHoverCard,
      onHoverMove: positionHoverCard,
      onHoverOut: hideHoverCard,
      onMapFeatureClick: handleMapFeatureClick
    };

    P.init(map, bundle, sharedMapHandlers);
    Lyr.init(map, bundle, sharedMapHandlers);
    Swipe.init(map, {
      onToggle: (on) => {
        state.swipe = on;
        renderLegend();
        writeHash();
      }
    });
    Prof.init(map, bundle, {
      onProfileChange: (tr) => {
        Dock.setCustomTransect(tr);
        if (tr) state.dock = "transect";
      }
    });
    Insp.init(bundle, { onNavigateEntity: handleNavigateEntity });
    Dock.init(bundle, {
      onSelectPlace: (placeId, zoomTo) => handleNavigateEntity({ type: "place", id: placeId, zoomTo }),
      onSelectEntity: (sel) => handleNavigateEntity(sel),
      onCorrChange: (cid) => { state.corr = cid; writeHash(); },
      onResize: () => setTimeout(() => { map.invalidateSize(); Swipe.applyClips(); }, 60)
    });

    buildSearchIndex();
    buildStudioControls();
    bindChromeControls();
    bindKeyboard();

    const parsed = readHash();
    if (parsed.hasHash) {
      applyParsedState(parsed);
    } else if (Array.isArray(bundle.plates) && bundle.plates.length) {
      applyPlate(bundle.plates[0].id, false);
    } else {
      syncAllViews(false);
    }

    window.addEventListener("hashchange", () => {
      const next = readHash();
      if (next.hasHash) applyParsedState(next);
    });

    if (window.innerWidth <= 960) {
      document.getElementById("btn-studio-toggle").setAttribute("aria-expanded", "false");
    }
    if (window.innerWidth < 720) {
      const plate = document.getElementById("legend-plate");
      if (plate) plate.classList.add("is-collapsed");
      const legBtn = document.getElementById("btn-legend-toggle");
      if (legBtn) legBtn.setAttribute("aria-expanded", "false");
    }
  }

  function initTheme() {
    const saved = safeStorageGet("reuss_atlas_v2_theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.setAttribute("data-theme", saved);
    }
    if (window.matchMedia) {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
        if (!document.documentElement.getAttribute("data-theme") && map) {
          refreshAllThemes();
        }
      });
    }
  }

  function refreshAllThemes() {
    P.refreshTheme();
    Lyr.refreshTheme();
    Prof.refreshTheme();
    Swipe.applyClips();
    renderLegend();
    Insp.rerender();
    if (Dock.isOpen()) Dock.render();
  }

  function safeStorageGet(k) {
    try { return localStorage.getItem(k); } catch { return null; }
  }

  function safeStorageSet(k, v) {
    try { localStorage.setItem(k, v); } catch { }
  }

  function initMap() {
    map = L.map("map", {
      zoomControl: false,
      minZoom: 8,
      maxZoom: 16,
      preferCanvas: true,
      maxBounds: [[49.90, 10.60], [51.40, 13.00]],
      maxBoundsViscosity: 0.7
    });

    map.fitBounds(defaultBounds, { paddingTopLeft: [320, 62], paddingBottomRight: [40, 40] });
    if (window.innerWidth <= 960) {
      map.fitBounds(defaultBounds, { padding: [20, 56] });
    }

    const coordEl = document.getElementById("coord-readout");
    map.on("mousemove", (ev) => {
      if (!coordEl) return;
      const elev = Prof.sampleElevation(ev.latlng.lat, ev.latlng.lng);
      const elevTxt = elev != null ? `  ${I.fmtInt(elev)} m` : "";
      coordEl.textContent = `${ev.latlng.lat.toFixed(4)}° N  ${ev.latlng.lng.toFixed(4)}° E${elevTxt}`;
    });

    map.on("click", (ev) => {
      if (Prof.isActive()) return;
      handleMapBackgroundClick(ev.latlng);
    });
  }

  /* Engraved floating hover card */
  function showHoverCard(html, domEvent) {
    if (!hoverCardEl || !html) return;
    hoverCardEl.innerHTML = html;
    hoverCardEl.hidden = false;
    if (domEvent) positionHoverCard(domEvent);
  }

  function positionHoverCard(domEvent) {
    if (!hoverCardEl || hoverCardEl.hidden || !domEvent) return;
    const pad = 14;
    const x = domEvent.clientX + pad;
    const y = domEvent.clientY + pad;
    const maxW = window.innerWidth - 275;
    const maxH = window.innerHeight - 120;
    hoverCardEl.style.left = `${Math.max(10, Math.min(maxW, x))}px`;
    hoverCardEl.style.top = `${Math.max(54, Math.min(maxH, y))}px`;
  }

  function hideHoverCard() {
    if (hoverCardEl) hoverCardEl.hidden = true;
  }

  /* Click-anywhere multi-layer drill-down */
  function handleMapFeatureClick(latlng, primaryHit) {
    const polyHits = P.collectHitsAtLatLng(latlng);
    const stack = [];
    const seen = new Set();

    const pushHit = (h) => {
      if (!h) return;
      const k = `${h.type}:${String(h.id).toLowerCase()}`;
      if (seen.has(k)) return;
      seen.add(k);
      stack.push(h);
    };

    pushHit(primaryHit);
    for (const h of polyHits) pushHit(h);

    if (primaryHit.feature) {
      P.highlightFeature(primaryHit.feature, false);
    } else if (primaryHit.type === "place") {
      P.highlightPlace(primaryHit.id, false);
    } else if (["territory", "justizamt", "parochie", "geology", "forest", "dialect", "modern_nature"].includes(primaryHit.type)) {
      P.highlightEntity(primaryHit.type, primaryHit.id, false);
    } else {
      P.clearHighlight();
    }

    Insp.open(primaryHit, stack);
    state.entity = `${primaryHit.type}:${primaryHit.id}`;
    writeHash();
  }

  function handleMapBackgroundClick(latlng) {
    const polyHits = P.collectHitsAtLatLng(latlng);
    if (polyHits.length) {
      handleMapFeatureClick(latlng, polyHits[0]);
      return;
    }

    /* Open territory outside Reuß j. L.: live DEM elevation + nearest historic Reuß village */
    P.clearHighlight();
    const elevM = Prof.sampleElevation(latlng.lat, latlng.lng);
    let nearest = null;
    let bestDist = Infinity;
    for (const pl of Object.values(bundle.places || {})) {
      if (pl.lat == null || pl.lon == null) continue;
      const d = map.distance(latlng, [pl.lat, pl.lon]);
      if (d < bestDist) {
        bestDist = d;
        nearest = pl;
      }
    }

    Insp.open({
      type: "open_terrain",
      id: `${latlng.lat.toFixed(4)},${latlng.lng.toFixed(4)}`,
      lat: latlng.lat,
      lon: latlng.lng,
      elevM,
      nearestPlace: nearest,
      distKm: bestDist / 1000
    });
    state.entity = null;
    writeHash();
  }

  function handleNavigateEntity(sel) {
    if (!sel) return;
    if (sel.type === "place") {
      const found = P.highlightPlace(sel.id, Boolean(sel.zoomTo));
      const pl = bundle.places && bundle.places[sel.id];
      if (!found && pl && pl.lat != null && pl.lon != null && sel.zoomTo) {
        map.setView([pl.lat, pl.lon], 13);
      }
      Insp.open({ type: "place", id: sel.id });
    } else if (sel.type === "modern_climate" || sel.type === "modern_economy") {
      const rec = sel.record;
      if (rec && rec.lat != null && rec.lon != null && sel.zoomTo) {
        map.setView([rec.lat, rec.lon], 12);
      }
      Insp.open(sel);
    } else {
      const feat = P.highlightEntity(sel.type, sel.id, Boolean(sel.zoomTo));
      Insp.open({ type: sel.type, id: sel.id, feature: feat });
    }
    state.entity = `${sel.type}:${sel.id}`;
    writeHash();
  }

  function buildStudioControls() {
    const counts = (bundle.meta && bundle.meta.counts) || {};
    const cEl = document.getElementById("studio-corpus-count");
    if (cEl && counts.villages_fluren) {
      cEl.textContent = `${I.fmtInt(counts.villages_fluren)} Fluren`;
    }

    const platesEl = document.getElementById("plates-list");
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    platesEl.innerHTML = plates.map((pl) => {
      const isMod = pl.id === "plate_9_modern" || (Array.isArray(pl.modern_layers) && pl.modern_layers.length > 0);
      const title = I.getLang() === "en" ? (pl.en || pl.title_en || pl.de || pl.title_de) : (pl.de || pl.title_de || pl.en || pl.title_en);
      return `
        <button type="button" class="plate-btn${isMod ? " is-modern-plate" : ""}" data-plate-id="${esc(pl.id)}" role="option" aria-selected="false">
          <span class="plate-num">${esc(pl.num || "")}</span>
          <span>${esc(title)}</span>
          <span class="plate-sig" style="background:${S.plateSignature(pl)}" aria-hidden="true"></span>
        </button>
      `;
    }).join("");

    platesEl.querySelectorAll(".plate-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        applyPlate(btn.dataset.plateId, true);
        closeMobileStudio();
      });
    });

    const polyEl = document.getElementById("polygon-modes");
    polyEl.innerHTML = S.POLYGON_MODES.map((m) => `
      <label class="mode-row" data-poly-row="${esc(m.id)}">
        <input type="radio" name="poly-mode" value="${esc(m.id)}">
        <span class="mode-swatch" style="background:${m.swatch}"></span>
        <span class="mode-label">${esc(I.t(m.i18n))}</span>
      </label>
    `).join("");

    polyEl.querySelectorAll("input[name='poly-mode']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        state.poly = inp.value;
        P.setMode(state.poly);
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    const corrEl = document.getElementById("corridor-list");
    corrEl.innerHTML = S.CORRIDOR_LAYERS.map((c) => `
      <label class="check-row" data-corr-row="${esc(c.id)}">
        <input type="checkbox" name="corridor-${esc(c.id)}" value="${esc(c.id)}">
        <span class="legend-line" style="border-top-color:${c.color}"></span>
        <span class="check-label">${esc(I.t(c.i18n))}</span>
      </label>
    `).join("");

    corrEl.querySelectorAll("input[type='checkbox']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        Lyr.toggleCorridor(inp.value, inp.checked);
        state.corridors = Lyr.getActiveCorridors();
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    const ptsEl = document.getElementById("point-layers-list");
    ptsEl.innerHTML = S.POINT_LAYERS.map((l) => `
      <label class="check-row" data-pt-row="${esc(l.id)}">
        <input type="checkbox" name="point-${esc(l.id)}" value="${esc(l.id)}">
        <span class="layer-glyph">${S.pointGlyphSvg(l.id, 15)}</span>
        <span class="check-label">${esc(I.t(l.i18n))}</span>
        <span class="row-count" data-pt-count="${esc(l.id)}"></span>
      </label>
    `).join("");

    ptsEl.querySelectorAll("input[type='checkbox']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        Lyr.togglePointLayer(inp.value, inp.checked);
        state.points = Lyr.getActivePointLayers();
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    const modEl = document.getElementById("modern-layers-list");
    modEl.innerHTML = S.MODERN_LAYERS.map((m) => `
      <label class="check-row" data-mod-row="${esc(m.id)}">
        <input type="checkbox" name="modern-${esc(m.id)}" value="${esc(m.id)}">
        <span class="mode-swatch" style="background:${m.color}"></span>
        <span class="check-label">${esc(I.t(m.i18n))}</span>
      </label>
    `).join("");

    modEl.querySelectorAll("input[type='checkbox']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        Lyr.toggleModernLayer(inp.value, inp.checked);
        state.modern = Lyr.getActiveModernLayers();
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });
  }

  function bindChromeControls() {
    /* Studio 3 tabs */
    document.querySelectorAll(".studio-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.studioTab;
        document.querySelectorAll(".studio-tab").forEach((tEl) => {
          const on = tEl.dataset.studioTab === target;
          tEl.classList.toggle("is-active", on);
          tEl.setAttribute("aria-selected", String(on));
        });
        document.querySelectorAll(".studio-pane").forEach((pane) => {
          pane.hidden = pane.id !== `studio-pane-${target}`;
        });
      });
    });

    /* Collapse / open floating studio */
    document.getElementById("btn-studio-toggle").addEventListener("click", () => {
      const stage = document.getElementById("atlas-stage");
      const bd = document.getElementById("studio-backdrop");
      const btn = document.getElementById("btn-studio-toggle");
      if (window.innerWidth <= 960) {
        const open = stage.classList.toggle("is-studio-open");
        bd.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      } else {
        const collapsed = stage.classList.toggle("is-studio-collapsed");
        btn.setAttribute("aria-expanded", String(!collapsed));
      }
    });
    document.getElementById("studio-backdrop").addEventListener("click", closeMobileStudio);

    /* Basemap, hillshade, contours, opacity */
    document.querySelectorAll("[data-basemap]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.base = btn.dataset.basemap;
        P.setBasemap(state.base);
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    document.getElementById("chk-hillshade").addEventListener("change", (ev) => {
      state.hillshade = ev.target.checked;
      P.setHillshade(state.hillshade);
      document.getElementById("row-hillshade").classList.toggle("is-active", state.hillshade);
      writeHash();
    });

    document.getElementById("chk-contours").addEventListener("change", (ev) => {
      state.contours = ev.target.checked;
      P.setContours(state.contours);
      document.getElementById("row-contours").classList.toggle("is-active", state.contours);
      writeHash();
    });

    const opSlider = document.getElementById("poly-opacity");
    const opVal = document.getElementById("poly-opacity-val");
    opSlider.addEventListener("input", () => {
      state.opacity = Number(opSlider.value);
      opVal.textContent = `${state.opacity} %`;
      P.setOverlayOpacity(state.opacity);
      writeHash();
    });

    /* Swipe curtain & profile tools */
    document.getElementById("btn-swipe-toggle").addEventListener("click", () => {
      Swipe.toggle();
    });

    const toggleProfile = () => Prof.toggle();
    document.getElementById("btn-profile-toggle").addEventListener("click", toggleProfile);
    document.getElementById("btn-profile-ctrl").addEventListener("click", toggleProfile);
    document.getElementById("btn-profile-undo").addEventListener("click", () => Prof.undoWaypoint());
    document.getElementById("btn-profile-clear").addEventListener("click", () => Prof.clear());
    document.getElementById("btn-profile-done").addEventListener("click", () => Prof.setActive(false));

    /* Map zoom & reset */
    document.getElementById("btn-zoom-in").addEventListener("click", () => map.zoomIn());
    document.getElementById("btn-zoom-out").addEventListener("click", () => map.zoomOut());
    document.getElementById("btn-zoom-reset").addEventListener("click", () => {
      map.fitBounds(defaultBounds, window.innerWidth <= 960
        ? { padding: [20, 56] }
        : { paddingTopLeft: [320, 62], paddingBottomRight: [40, 40] });
    });

    /* Legend & inspector & dock */
    document.getElementById("btn-legend-toggle").addEventListener("click", () => {
      const plate = document.getElementById("legend-plate");
      const collapsed = plate.classList.toggle("is-collapsed");
      document.getElementById("btn-legend-toggle").setAttribute("aria-expanded", String(!collapsed));
    });

    document.getElementById("btn-inspector-close").addEventListener("click", () => {
      P.clearHighlight();
      Insp.close();
      state.entity = null;
      writeHash();
    });

    document.getElementById("btn-dock-toggle").addEventListener("click", () => {
      if (Dock.isOpen()) {
        Dock.close();
        state.dock = null;
      } else {
        Dock.open(state.dock || "transect");
        state.dock = Dock.getTab();
      }
      writeHash();
    });

    document.getElementById("btn-dock-close").addEventListener("click", () => {
      Dock.close();
      state.dock = null;
      writeHash();
    });

    document.querySelectorAll(".dock-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        Dock.setTab(tab.dataset.dock);
        state.dock = tab.dataset.dock;
        writeHash();
      });
    });

    document.getElementById("btn-clear-points").addEventListener("click", () => {
      state.plate = null;
      state.points = [];
      Lyr.setPointLayers([]);
      syncStudioState();
      renderLegend();
      writeHash();
    });

    /* Timeline & status filter */
    const yMin = document.getElementById("year-min");
    const yMax = document.getElementById("year-max");
    const syncYears = () => {
      let a = Number(yMin.value);
      let b = Number(yMax.value);
      if (a > b) [a, b] = [b, a];
      state.yearMin = a;
      state.yearMax = b;
      document.getElementById("timeline-readout").textContent = `${a}–${b}`;
      Lyr.setYearRange(a, b);
      updatePointCounts();
      renderLegend();
      writeHash();
    };
    yMin.addEventListener("input", syncYears);
    yMax.addEventListener("input", syncYears);

    document.getElementById("btn-reset-years").addEventListener("click", () => {
      yMin.value = "999";
      yMax.value = "1870";
      syncYears();
    });

    document.querySelectorAll("input[name='status-filter']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.status = inp.value;
        Lyr.setStatusFilter(state.status);
        document.querySelectorAll("input[name='status-filter']").forEach((r) => {
          r.closest(".mode-row").classList.toggle("is-active", r.checked);
        });
        updatePointCounts();
        renderLegend();
        writeHash();
      });
    });

    /* Language & theme */
    document.getElementById("btn-lang").addEventListener("click", () => {
      I.setLang(I.getLang() === "de" ? "en" : "de");
      buildSearchIndex();
      buildStudioControls();
      syncStudioState();
      Lyr.updateDualScale();
      renderLegend();
      Insp.rerender();
      if (Dock.isOpen()) Dock.render();
    });

    document.getElementById("btn-theme").addEventListener("click", () => {
      const next = S.isDark() ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      safeStorageSet("reuss_atlas_v2_theme", next);
      refreshAllThemes();
    });

    bindSearch();
  }

  function closeMobileStudio() {
    const stage = document.getElementById("atlas-stage");
    if (stage.classList.contains("is-studio-open")) {
      stage.classList.remove("is-studio-open");
      document.getElementById("studio-backdrop").hidden = true;
      document.getElementById("btn-studio-toggle").setAttribute("aria-expanded", "false");
    }
  }

  /* Unified search across places, forests, rivers, geology, species, mines, modern sites, and quotes */
  function buildSearchIndex() {
    searchIndex = [];
    for (const pl of Object.values(bundle.places || {})) {
      const qHay = (pl.quotes || []).slice(0, 6).map((q) => q.text || q.quote || "").join(" ");
      searchIndex.push({
        type: "place",
        id: pl.id,
        name: pl.name,
        meta: [pl.landestheil, pl.justizamt].filter(Boolean).join(" / "),
        hay: `${pl.name} ${pl.landestheil || ""} ${pl.justizamt || ""} ${pl.parochie || ""} ${qHay}`.toLowerCase()
      });
    }

    const addPoly = (key, type, labelKey, fallbackKey) => {
      let fc = bundle.polygons && bundle.polygons[key];
      if ((!fc || !Array.isArray(fc.features)) && fallbackKey) fc = bundle.polygons && bundle.polygons[fallbackKey];
      if (!fc || !Array.isArray(fc.features)) return;
      for (const f of fc.features) {
        const p = f.properties || {};
        const name = p.name_de || p.name || p.justizamt_1870 || p.parochie_1870 || p.unit_id || p.id;
        if (!name) continue;
        searchIndex.push({
          type,
          id: String(p.unit_id || p.revier_id || p.id || name),
          name: String(name),
          meta: I.t(labelKey),
          hay: `${name} ${p.name_en || ""} ${p.landestheil || ""} ${p.rock_types_de || ""} ${p.dominant_species || ""}`.toLowerCase()
        });
      }
    };
    addPoly("justizaemter_1870", "justizamt", "entity_justizamt");
    addPoly("parochien_1870", "parochie", "entity_parochie");
    addPoly("forests_organic_1870", "forest", "entity_forest", "forests_1870");
    addPoly("geology_1870", "geology", "entity_geology");

    const rivers = bundle.basemap && bundle.basemap.rivers && bundle.basemap.rivers.features;
    if (Array.isArray(rivers)) {
      for (const f of rivers) {
        const p = f.properties || {};
        const name = p.name_de || p.name;
        if (!name) continue;
        searchIndex.push({
          type: "river",
          id: String(p.id || name),
          name: String(name),
          meta: I.t("entity_river"),
          hay: `${name} ${p.basin || ""} ${p.floesse ? "flößerei" : ""} ${p.perlmuschel ? "perlmuschel" : ""}`.toLowerCase()
        });
      }
    }

    /* Species, mines, and notable thematic records */
    for (const lid of ["flora_fauna", "mining_hammers", "industry_mills", "wuestungen_sagen"]) {
      const arr = (bundle.point_layers && bundle.point_layers[lid]) || [];
      for (const r of arr) {
        const title = r.title_de || r.title || r.name || "";
        if (!title || !r.place_id) continue;
        const pl = bundle.places && bundle.places[r.place_id];
        searchIndex.push({
          type: "place",
          id: r.place_id,
          name: `${title}${pl ? ` (${pl.name})` : ""}`,
          meta: I.t(`pt_${lid}`),
          hay: `${title} ${r.title_en || ""} ${r.quote || ""} ${pl ? pl.name : ""}`.toLowerCase()
        });
      }
    }

    /* Modern reservoirs, reserves, climate stations, economy sites */
    const mod = bundle.modern || {};
    if (mod.nature_polygons && Array.isArray(mod.nature_polygons.features)) {
      for (const f of mod.nature_polygons.features) {
        const p = f.properties || {};
        const name = I.pick(p, "name") || p.name;
        if (!name) continue;
        searchIndex.push({
          type: "modern_nature",
          id: String(p.id || name),
          name: String(name),
          meta: I.t("entity_modern_nature"),
          hay: `${name} ${p.name_de || ""} ${p.name_en || ""} ${p.impact_1870_de || ""} ${p.impact_1870_en || ""}`.toLowerCase()
        });
      }
    }
    for (const st of (mod.climate_stations || [])) {
      searchIndex.push({
        type: "modern_climate",
        id: String(st.place_id || st.name),
        name: `${st.name} (${I.fmtSignedDec(st.delta_mean_c, 1)} °C)`,
        meta: I.t("tab_modern"),
        record: st,
        hay: `${st.name} klima climate warming temperatur`.toLowerCase()
      });
    }
    for (const ec of (mod.economy_sites || [])) {
      searchIndex.push({
        type: "modern_economy",
        id: String(ec.place_id || ec.name),
        name: ec.name,
        meta: I.t("entity_modern_economy"),
        record: ec,
        hay: `${ec.name} ${ec.sector_1870_de || ""} ${ec.sector_today_de || ""} ${ec.sector_today_en || ""}`.toLowerCase()
      });
    }
  }

  function bindSearch() {
    const input = document.getElementById("atlas-search");
    const box = document.getElementById("search-results");
    box.innerHTML = `<div class="search-item"><span class="search-item-meta">${esc(I.t("search_hint"))}</span></div>`;

    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      if (!q) {
        box.innerHTML = `<div class="search-item"><span class="search-item-meta">${esc(I.t("search_hint"))}</span></div>`;
        return;
      }
      const hits = searchIndex
        .filter((item) => item.hay.includes(q))
        .sort((a, b) => Number(b.name.toLowerCase().startsWith(q)) - Number(a.name.toLowerCase().startsWith(q)))
        .slice(0, 14);

      if (!hits.length) {
        box.innerHTML = `<div class="search-item"><span class="search-item-meta">${esc(I.t("search_empty"))}</span></div>`;
        return;
      }

      box.innerHTML = hits.map((h, idx) => `
        <button type="button" class="search-item" data-hit-idx="${idx}">
          <span class="search-item-name">${esc(h.name)}</span>
          <span class="search-item-meta">${esc(h.meta)}</span>
        </button>
      `).join("");

      box.querySelectorAll("[data-hit-idx]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const hit = hits[Number(btn.dataset.hitIdx)];
          if (!hit) return;
          handleNavigateEntity({ type: hit.type, id: hit.id, record: hit.record, zoomTo: true });
          closeMobileStudio();
        });
      });
    });
  }

  function bindKeyboard() {
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (Prof.isActive()) {
          Prof.setActive(false);
          return;
        }
        if (Insp.getSelection()) {
          P.clearHighlight();
          Insp.close();
          state.entity = null;
          writeHash();
        }
      } else if (ev.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        ev.preventDefault();
        const searchTab = document.querySelector(".studio-tab[data-studio-tab='search']");
        if (searchTab) searchTab.click();
        const stage = document.getElementById("atlas-stage");
        if (stage) stage.classList.remove("is-studio-collapsed");
        document.getElementById("atlas-search").focus();
      }
    });
  }

  function applyPlate(plateId, pushHash = true) {
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    const pl = plates.find((x) => x.id === plateId);
    if (!pl) return;
    state.plate = pl.id;
    state.base = pl.basemap || "atlas";
    state.poly = pl.polygon_layer || "territories_1870";
    state.corridors = Array.isArray(pl.corridors) ? [...pl.corridors] : ["rivers"];
    state.points = Array.isArray(pl.points) ? [...pl.points] : [];
    state.modern = Array.isArray(pl.modern_layers) ? [...pl.modern_layers] : [];
    if (pl.hillshade != null) state.hillshade = Boolean(pl.hillshade);
    if (pl.contours != null) state.contours = Boolean(pl.contours);
    syncAllViews(pushHash);
  }

  function syncAllViews(pushHash = true) {
    P.setBasemap(state.base);
    P.setHillshade(state.hillshade);
    P.setContours(state.contours);
    P.setOverlayOpacity(state.opacity);
    P.setMode(state.poly);
    Lyr.setCorridors(state.corridors);
    Lyr.setModernLayers(state.modern);
    Lyr.setYearRange(state.yearMin, state.yearMax);
    Lyr.setStatusFilter(state.status);
    Lyr.setPointLayers(state.points);
    Swipe.setActive(state.swipe);

    syncStudioState();
    renderLegend();
    if (pushHash) writeHash();
  }

  function syncStudioState() {
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    document.querySelectorAll(".plate-btn").forEach((btn) => {
      const on = btn.dataset.plateId === state.plate;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    });
    const noteEl = document.getElementById("plate-note");
    const activePlate = plates.find((p) => p.id === state.plate);
    const noteText = activePlate ? I.pick(activePlate, "note") : "";
    if (noteEl) {
      noteEl.textContent = noteText;
      noteEl.hidden = !noteText;
    }

    document.querySelectorAll("[data-basemap]").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.basemap === state.base);
    });
    const hs = document.getElementById("chk-hillshade");
    if (hs) {
      hs.checked = state.hillshade;
      document.getElementById("row-hillshade").classList.toggle("is-active", state.hillshade);
    }
    const ct = document.getElementById("chk-contours");
    if (ct) {
      ct.checked = state.contours;
      document.getElementById("row-contours").classList.toggle("is-active", state.contours);
    }
    const opSlider = document.getElementById("poly-opacity");
    const opVal = document.getElementById("poly-opacity-val");
    if (opSlider) opSlider.value = String(state.opacity);
    if (opVal) opVal.textContent = `${state.opacity} %`;

    document.querySelectorAll("#polygon-modes input[name='poly-mode']").forEach((inp) => {
      inp.checked = inp.value === state.poly;
      inp.closest(".mode-row").classList.toggle("is-active", inp.checked);
    });

    const corrSet = new Set(state.corridors);
    document.querySelectorAll("#corridor-list input[type='checkbox']").forEach((inp) => {
      inp.checked = corrSet.has(inp.value);
      inp.closest(".check-row").classList.toggle("is-active", inp.checked);
    });

    const ptSet = new Set(state.points);
    document.querySelectorAll("#point-layers-list input[type='checkbox']").forEach((inp) => {
      inp.checked = ptSet.has(inp.value);
      inp.closest(".check-row").classList.toggle("is-active", inp.checked);
    });

    const modSet = new Set(state.modern);
    document.querySelectorAll("#modern-layers-list input[type='checkbox']").forEach((inp) => {
      inp.checked = modSet.has(inp.value);
      inp.closest(".check-row").classList.toggle("is-active", inp.checked);
    });

    updatePointCounts();
  }

  function updatePointCounts() {
    const stats = Lyr.getLayerStats();
    for (const [id, st] of Object.entries(stats)) {
      const el = document.querySelector(`[data-pt-count="${id}"]`);
      if (el) {
        el.textContent = st.mapped === st.total ? I.fmtInt(st.mapped) : `${I.fmtInt(st.mapped)}/${I.fmtInt(st.total)}`;
      }
    }
  }

  function renderLegend() {
    const titleEl = document.getElementById("legend-title");
    const bodyEl = document.getElementById("legend-body");
    const modeDef = S.POLYGON_MODES.find((m) => m.id === state.poly);
    titleEl.textContent = modeDef && state.poly !== "none" ? I.t(modeDef.i18n) : I.t("legend_default");

    const blocks = [];

    if (state.poly === "territories_1870") {
      blocks.push(swatchGroup([
        [S.TERRITORY_COLORS.gera.fill, "Gera (Unterland)"],
        [S.TERRITORY_COLORS.lichtenberg.fill, "Exklave Lichtenberg"],
        [S.TERRITORY_COLORS.reichenfels.fill, "Pflege Reichenfels"],
        [S.TERRITORY_COLORS.schleiz.fill, "Schleiz (Wisentaland)"],
        [S.TERRITORY_COLORS.lobenstein.fill, "Lobenstein-Ebersdorf"]
      ]));
    } else if (state.poly === "justizaemter_1870") {
      const jaFc = bundle.polygons && bundle.polygons.justizaemter_1870;
      if (jaFc && Array.isArray(jaFc.features) && jaFc.features.length) {
        blocks.push(swatchGroup(jaFc.features.map((f) => {
          const p = f.properties || {};
          const lbl = p.justizamt_1870 || p.name_de || p.name || p.id;
          return [S.justizamtStyle(lbl).fill, lbl];
        })));
      }
    } else if (state.poly === "geology_1870") {
      const gFc = bundle.polygons && bundle.polygons.geology_1870;
      if (gFc && Array.isArray(gFc.features) && gFc.features.length) {
        blocks.push(swatchGroup(gFc.features.map((f) => {
          const p = f.properties || {};
          const cat = S.geologyCategory(p);
          return [cat.color, I.pick(p, "name") || (I.getLang() === "en" ? cat.en : cat.de)];
        })));
      }
    } else if (state.poly === "forests_1870") {
      blocks.push(swatchGroup([
        ["#325e43", I.t("forest_conifer")],
        ["#6b884c", I.t("forest_pine")],
        ["#8ba364", I.t("forest_broadleaf")]
      ]));
    } else if (state.poly === "landuse_soil") {
      blocks.push(swatchGroup(S.LANDUSE_CATS.map((c) => [c.color, I.t(c.i18n)])));
    } else if (state.poly === "toponym_layer") {
      blocks.push(swatchGroup(S.TOPONYM_CATS.map((c) => [c.color, I.t(c.i18n)])));
    } else if (state.poly === "dialect_zones_1870") {
      blocks.push(swatchGroup(S.DIALECT_CATS.map((c) => [c.color, I.getLang() === "en" ? c.en : c.de])));
    } else if (state.poly === "pop_density_1867") {
      blocks.push(rampGroup(S.SEQ_DENSITY.colors, ["< 40", "75", "130", "250", "500+"]));
    } else if (state.poly === "pop_growth_1647_1867") {
      blocks.push(rampGroup(S.DIV_GROWTH.colors, ["< 0 %", "+50 %", "+120 %", "+220 %", "+350 %"]));
    } else if (state.poly === "pop_change_modern") {
      blocks.push(rampGroup(S.DIV_MODERN_POP.colors, ["−40 %", "−15 %", "0 %", "+50 %", "+200 %"]));
    } else if (state.poly === "colonization_year") {
      blocks.push(rampGroup(S.SEQ_COLONIZATION.colors, ["< 1150", "1250", "1350", "1450", "1550+"]));
    } else if (state.poly === "none") {
      const pal = S.isDark() ? S.RELIEF_BANDS.dark : S.RELIEF_BANDS.light;
      blocks.push(`<div class="legend-subhead">${esc(I.t("legend_relief"))}</div>` + rampGroup(pal, ["< 300", "400", "500", "600", "700+"]));
    }

    if (state.corridors.length) {
      const cRows = [];
      if (state.corridors.includes("rivers")) {
        cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:var(--water)"></span><span>${esc(I.t("entity_river"))}</span></div>`);
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:#7c4c34"></span><span>${esc(I.t("watershed_line"))}</span></div>`);
      }
      if (state.corridors.includes("transport")) {
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:var(--ink)"></span><span>${esc(I.t("rail_line"))}</span></div>`);
        cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#7a4e32"></span><span>${esc(I.t("chaussee_line"))}</span></div>`);
      }
      if (state.corridors.includes("isoglosses")) {
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:#8f3b3e"></span><span>${esc(I.t("corr_isoglosses"))}</span></div>`);
      }
      blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_corridors"))}</div>${cRows.join("")}</div>`);
    }

    if (state.modern.length || state.swipe) {
      const mRows = [];
      if (state.swipe || state.modern.includes("nature")) {
        mRows.push(`<div class="legend-row"><span class="legend-swatch" style="background:#1c6794"></span><span>${esc(I.t("legend_reservoir"))}</span></div>`);
        mRows.push(`<div class="legend-row"><span class="legend-swatch" style="background:#2b6b64;opacity:0.55"></span><span>${esc(I.t("legend_naturpark"))}</span></div>`);
      }
      if (state.swipe || state.modern.includes("infra")) {
        mRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#225a8c;border-top-width:3px"></span><span>${esc(I.t("legend_motorway"))}</span></div>`);
        mRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:#2b6b64"></span><span>${esc(I.t("legend_modern_rail"))}</span></div>`);
      }
      if (state.swipe || state.modern.includes("climate")) {
        mRows.push(`<div class="legend-row"><span class="legend-swatch" style="background:#b6482b"></span><span>${esc(I.t("legend_climate_delta"))}</span></div>`);
      }
      if (mRows.length) {
        blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_modern"))}</div>${mRows.join("")}</div>`);
      }
    }

    if (state.points.length) {
      const stats = Lyr.getLayerStats();
      const pRows = state.points.map((id) => {
        const st = stats[id] || { mapped: 0, total: 0 };
        const cnt = st.mapped === st.total ? I.fmtInt(st.mapped) : `${I.fmtInt(st.mapped)}/${I.fmtInt(st.total)}`;
        return `<div class="legend-row"><span class="layer-glyph">${S.pointGlyphSvg(id, 13)}</span><span>${esc(I.t(`pt_${id}`))}</span><span class="legend-row-val">${cnt}</span></div>`;
      }).join("");
      blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_points"))}</div>${pRows}</div>`);
    }

    bodyEl.innerHTML = blocks.join("");
  }

  function swatchGroup(items) {
    return `<div class="legend-group">${items.map(([color, label]) => `<div class="legend-row"><span class="legend-swatch" style="background:${color}"></span><span>${esc(label)}</span></div>`).join("")}</div>`;
  }

  function rampGroup(colors, ticks) {
    return `
      <div class="legend-ramp">
        <div class="legend-ramp-bar">${colors.map((c) => `<span style="background:${c}"></span>`).join("")}</div>
        <div class="legend-ramp-ticks">${ticks.map((tk) => `<span>${esc(tk)}</span>`).join("")}</div>
      </div>
    `;
  }

  function readHash() {
    const raw = (location.hash || "").replace(/^#/, "");
    if (!raw) return { hasHash: false };
    return { hasHash: true, params: new URLSearchParams(raw) };
  }

  function applyParsedState(parsed) {
    const p = parsed.params;
    state.plate = null;
    state.base = "atlas";
    state.hillshade = true;
    state.contours = false;
    state.opacity = 65;
    state.modern = [];
    state.swipe = false;
    state.yearMin = 999;
    state.yearMax = 1870;
    state.status = "all";
    state.entity = null;
    state.dock = null;
    state.corr = null;

    if (p.get("plate")) applyPlate(p.get("plate"), false);
    if (p.get("base")) state.base = p.get("base");
    if (p.has("hillshade")) state.hillshade = p.get("hillshade") !== "0";
    if (p.has("contours")) state.contours = p.get("contours") === "1";
    if (p.get("opacity")) state.opacity = Number(p.get("opacity")) || 65;
    if (p.get("poly")) state.poly = p.get("poly");
    if (p.has("corridors")) state.corridors = p.get("corridors") ? p.get("corridors").split(",").filter(Boolean) : [];
    if (p.has("points")) state.points = p.get("points") ? p.get("points").split(",").filter(Boolean) : [];
    if (p.has("modern")) state.modern = p.get("modern") ? p.get("modern").split(",").filter(Boolean) : [];
    if (p.get("swipe") === "1") state.swipe = true;
    if (p.get("status")) state.status = p.get("status");
    if (p.get("year")) {
      const m = p.get("year").match(/^(\d+)-(\d+)$/);
      if (m) {
        state.yearMin = Number(m[1]);
        state.yearMax = Number(m[2]);
      }
    }

    document.getElementById("year-min").value = String(state.yearMin);
    document.getElementById("year-max").value = String(state.yearMax);
    document.getElementById("timeline-readout").textContent = `${state.yearMin}–${state.yearMax}`;
    syncAllViews(false);

    if (p.get("corr")) {
      state.corr = p.get("corr");
      Dock.setCorrId(state.corr);
    }
    if (p.get("dock")) {
      state.dock = p.get("dock");
      Dock.open(state.dock);
    } else if (Dock.isOpen()) {
      Dock.close();
    }
    if (p.get("place")) {
      handleNavigateEntity({ type: "place", id: p.get("place"), zoomTo: true });
    } else if (p.get("entity")) {
      const idx = p.get("entity").indexOf(":");
      if (idx > 0) {
        handleNavigateEntity({
          type: p.get("entity").slice(0, idx),
          id: p.get("entity").slice(idx + 1),
          zoomTo: true
        });
      }
    } else {
      P.clearHighlight();
      Insp.close();
    }
  }

  function writeHash() {
    const p = new URLSearchParams();
    if (state.plate) p.set("plate", state.plate);
    if (state.base !== "atlas") p.set("base", state.base);
    if (!state.hillshade) p.set("hillshade", "0");
    if (state.contours) p.set("contours", "1");
    if (state.opacity !== 65) p.set("opacity", String(state.opacity));
    p.set("poly", state.poly);
    p.set("corridors", state.corridors.join(","));
    p.set("points", state.points.join(","));
    if (state.modern.length) p.set("modern", state.modern.join(","));
    if (state.swipe) p.set("swipe", "1");
    if (state.status !== "all") p.set("status", state.status);
    if (state.yearMin > 999 || state.yearMax < 1870) p.set("year", `${state.yearMin}-${state.yearMax}`);
    if (state.entity) {
      if (state.entity.startsWith("place:")) p.set("place", state.entity.slice(6));
      else p.set("entity", state.entity);
    }
    if (state.dock) p.set("dock", state.dock);
    if (state.corr && state.dock === "corr") p.set("corr", state.corr);
    const next = `#${p.toString()}`;
    if (location.hash !== next) {
      history.replaceState(null, "", next);
    }
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
