window.REUSS_INSPECTOR = (() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;

  let bundle = null;
  let onNavigateEntity = null;
  let currentSelection = null;
  let clickStack = [];
  let activeStackIndex = 0;
  let activeTab = "all";
  let legendWasExpanded = false;

  function init(atlasBundle, handlers) {
    bundle = atlasBundle;
    onNavigateEntity = handlers.onNavigateEntity;
  }

  function editionUrl(page) {
    const base = (bundle.meta && bundle.meta.edition_base_url) || "https://maelkolb.github.io/Thuringia-digital-edition";
    const num = String(page || "").replace(/[^\d]/g, "");
    return num ? `${base}/seite/${num}.html` : base;
  }

  function open(selection, stack = null) {
    currentSelection = selection;
    clickStack = Array.isArray(stack) && stack.length > 1 ? stack : [];
    activeStackIndex = 0;
    if (clickStack.length) {
      const idx = clickStack.findIndex((s) => s.type === selection.type && String(s.id) === String(selection.id));
      activeStackIndex = idx >= 0 ? idx : 0;
    }
    activeTab = selection.focusTab || "all";
    render();
    const el = document.getElementById("inspector");
    const wasHidden = el ? el.hidden : true;
    if (el) el.hidden = false;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.add("is-inspector-open");

    if (wasHidden && window.innerWidth > 960) {
      const leg = document.getElementById("legend-plate");
      const legBtn = document.getElementById("btn-legend-toggle");
      if (leg && !leg.classList.contains("is-collapsed")) {
        legendWasExpanded = true;
        leg.classList.add("is-collapsed");
        if (legBtn) legBtn.setAttribute("aria-expanded", "false");
      } else {
        legendWasExpanded = false;
      }
    }
  }

  function close() {
    currentSelection = null;
    clickStack = [];
    const el = document.getElementById("inspector");
    if (el) el.hidden = true;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.remove("is-inspector-open");
    if (legendWasExpanded && window.innerWidth > 960) {
      const leg = document.getElementById("legend-plate");
      const legBtn = document.getElementById("btn-legend-toggle");
      if (leg) leg.classList.remove("is-collapsed");
      if (legBtn) legBtn.setAttribute("aria-expanded", "true");
      legendWasExpanded = false;
    }
  }

  function rerender() {
    if (currentSelection) render();
  }

  function renderClickStack() {
    const stackEl = document.getElementById("click-stack");
    if (!stackEl) return;
    if (!clickStack.length || clickStack.length < 2) {
      stackEl.hidden = true;
      stackEl.innerHTML = "";
      return;
    }
    stackEl.hidden = false;
    stackEl.innerHTML = `<span class="click-stack-label">${esc(I.t("at_click_label"))}</span>` +
      clickStack.map((item, idx) => {
        const cls = `stack-chip${idx === activeStackIndex ? " is-active" : ""}${item.isModern ? " is-modern" : ""}`;
        const tag = shortTypeLabel(item.type);
        const lbl = item.label ? `${tag}: ${truncate(item.label, 22)}` : tag;
        return `<button type="button" class="${cls}" data-stack-idx="${idx}">${esc(lbl)}</button>`;
      }).join("");

    stackEl.querySelectorAll("[data-stack-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.stackIdx);
        if (clickStack[idx]) {
          activeStackIndex = idx;
          currentSelection = clickStack[idx];
          activeTab = "all";
          if (currentSelection.feature) {
            window.REUSS_POLYGONS.highlightFeature(currentSelection.feature, false);
          } else if (currentSelection.type === "place") {
            window.REUSS_POLYGONS.highlightPlace(currentSelection.id, false);
          }
          render();
        }
      });
    });
  }

  function shortTypeLabel(type) {
    const de = I.getLang() === "de";
    const map = {
      place: de ? "Flur" : "Flur",
      territory: de ? "Land" : "Territory",
      justizamt: de ? "Amt" : "District",
      parochie: de ? "Parochie" : "Parish",
      geology: de ? "Geologie" : "Geology",
      forest: de ? "Forst" : "Forest",
      dialect: de ? "Mundart" : "Dialect",
      river: de ? "Gewässer" : "River",
      transport: de ? "Weg 1870" : "Road",
      isogloss: de ? "Isoglosse" : "Isogloss",
      point: de ? "Beleg" : "Record",
      modern_nature: de ? "Heute Natur" : "Today Nature",
      modern_climate: de ? "Heute Klima" : "Today Climate",
      modern_economy: de ? "Heute Wirtsch." : "Today Econ.",
      modern_corridor: de ? "Heute Verkehr" : "Today Axis"
    };
    return map[type] || type;
  }

  function render() {
    if (!currentSelection || !bundle) return;
    renderClickStack();

    const bcEl = document.getElementById("inspector-breadcrumb");
    const titleEl = document.getElementById("inspector-title");
    const subEl = document.getElementById("inspector-subtitle");
    const bodyEl = document.getElementById("inspector-body");

    const t = currentSelection.type;
    if (t === "place") renderPlace(bcEl, titleEl, subEl, bodyEl);
    else if (["territory", "justizamt", "parochie"].includes(t)) renderAdminUnit(bcEl, titleEl, subEl, bodyEl);
    else if (["geology", "forest", "dialect"].includes(t)) renderThematicPolygon(bcEl, titleEl, subEl, bodyEl);
    else if (["river", "transport", "isogloss"].includes(t)) renderCorridor(bcEl, titleEl, subEl, bodyEl);
    else if (t === "modern_nature") renderModernNature(bcEl, titleEl, subEl, bodyEl);
    else if (t === "modern_climate") renderModernClimate(bcEl, titleEl, subEl, bodyEl);
    else if (t === "modern_economy") renderModernEconomy(bcEl, titleEl, subEl, bodyEl);
    else if (t === "modern_corridor") renderModernCorridor(bcEl, titleEl, subEl, bodyEl);
    else if (t === "open_terrain") renderOpenTerrain(bcEl, titleEl, subEl, bodyEl);
    else renderPointGroup(bcEl, titleEl, subEl, bodyEl);
  }

  function gatherModernForPlace(pid, pl) {
    const mod = bundle.modern || {};
    const pop = window.REUSS_POLYGONS.getModernPop(pid)
      || (mod.population_compare || []).find((r) => String(r.place_id) === String(pid))
      || null;
    const climate = (mod.climate_stations || []).find((r) => String(r.place_id) === String(pid)) || null;
    const econ = (mod.economy_sites || []).find((r) => String(r.place_id) === String(pid)) || null;
    const wildlife = (mod.nature_wildlife_compare || []).filter((w) => Array.isArray(w.place_ids) && w.place_ids.includes(String(pid)));

    const nearbyNature = [];
    if (pl && pl.lat != null && pl.lon != null) {
      const hits = window.REUSS_POLYGONS.collectHitsAtLatLng({ lat: pl.lat, lng: pl.lon });
      for (const h of hits) {
        if (h.type === "modern_nature" && h.feature) nearbyNature.push(h.feature);
      }
    }
    const hasAny = Boolean(pop || climate || econ || wildlife.length || nearbyNature.length);
    return { hasAny, pop, climate, econ, wildlife, nearbyNature };
  }

  function renderPlace(bcEl, titleEl, subEl, bodyEl) {
    const pid = currentSelection.id;
    const pl = (bundle.places && bundle.places[pid]) || {};
    const flurFeat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature("place", pid);
    const fp = (flurFeat && flurFeat.properties) || {};

    const name = pl.name || fp.name || pid;
    const landestheil = pl.landestheil || fp.landestheil || "";
    const justizamt = pl.justizamt || fp.justizamt_1870 || "";
    const parochie = pl.parochie || fp.parochie_1870 || "";
    const geology = pl.geology_unit || fp.geology_unit || "";
    const dialect = pl.dialect_zone || fp.dialect_zone || "";
    const kind = I.getLang() === "en" ? (pl.kind_en || pl.kind || "") : (pl.kind || "");

    const crumbs = [I.t("entity_place")];
    if (landestheil) crumbs.push(`<button type="button" class="crumb-link" data-jump-type="territory" data-jump-id="${esc(landestheil)}">${esc(landestheil)}</button>`);
    if (justizamt) crumbs.push(`<button type="button" class="crumb-link" data-jump-type="justizamt" data-jump-id="${esc(justizamt)}">${esc(justizamt)}</button>`);
    bcEl.innerHTML = crumbs.join(" / ");

    titleEl.textContent = name;
    const subParts = [];
    if (kind) subParts.push(esc(kind));
    if (pl.settlement_form && pl.settlement_form.toLowerCase() !== kind.toLowerCase()) {
      subParts.push(esc(pl.settlement_form));
    }
    if (pl.gazetteer_page) {
      subParts.push(`<a class="edition-link" href="${esc(pl.edition_url || editionUrl(pl.gazetteer_page))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(pl.gazetteer_page)}</a>`);
    }
    subEl.innerHTML = subParts.join(" ");

    const popSeries = pl.pop_series || {};
    const pop1867 = popSeries["1867"] ?? fp.inhabitants_1867 ?? null;
    const houses = pl.houses_1867 ?? fp.houses_1867 ?? null;
    const growth = pl.pop_growth_pct ?? fp.pop_growth_pct ?? null;
    const fm = pl.first_mention_year ?? fp.first_mention_year ?? null;
    const elevFuss = pl.elevation_fuss ?? fp.elevation_fuss ?? null;
    const elevM = pl.elevation_m ?? fp.elevation_m ?? null;
    const topo = pl.toponym_layer || fp.toponym_layer || "";
    const topoLabel = topo ? I.t(S.toponymCategory({ toponym_layer: topo }).i18n) : "–";

    const modInfo = gatherModernForPlace(pid, pl);

    const factsHtml = `
      <div class="dossier-facts">
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_elevation"))}</span>
          <span class="fact-val">${esc(I.fmtElevation(elevFuss, elevM))}</span>
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_pop_1867"))}</span>
          <span class="fact-val">${I.fmtInt(pop1867)}${houses ? ` (${I.fmtInt(houses)} ${esc(I.t("units_houses"))})` : ""}</span>
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_justizamt"))}</span>
          ${justizamt ? `<button type="button" class="fact-link" data-jump-type="justizamt" data-jump-id="${esc(justizamt)}">${esc(justizamt)}</button>` : '<span class="fact-val">–</span>'}
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_parochie"))}</span>
          ${parochie ? `<button type="button" class="fact-link" data-jump-type="parochie" data-jump-id="${esc(parochie)}">${esc(parochie)}</button>` : '<span class="fact-val">–</span>'}
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_geology"))}</span>
          ${geology ? `<button type="button" class="fact-link" data-jump-type="geology" data-jump-id="${esc(geology)}">${esc(geology)}</button>` : '<span class="fact-val">–</span>'}
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_dialect"))}</span>
          ${dialect ? `<button type="button" class="fact-link" data-jump-type="dialect" data-jump-id="${esc(dialect)}">${esc(dialect)}</button>` : '<span class="fact-val">–</span>'}
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_first_mention"))}</span>
          <span class="fact-val">${fm ? esc(String(fm)) : "–"}</span>
        </div>
        <div class="fact-cell">
          <span class="fact-label">${esc(I.t("fact_toponym"))}</span>
          <span class="fact-val">${esc(topoLabel)}</span>
        </div>
      </div>
    `;

    const sparkHtml = buildPopulationSparkline(popSeries, growth);

    const tabs = [
      ["all", I.t("tab_all")],
      ["nature", I.t("tab_nature")],
      ["landuse", I.t("tab_landuse")],
      ["economy", I.t("tab_economy")],
      ["society", I.t("tab_society")],
      ["history", I.t("tab_history")]
    ];
    if (modInfo.hasAny) {
      tabs.push(["modern", I.t("tab_modern")]);
    } else if (activeTab === "modern") {
      activeTab = "all";
    }

    const tabsHtml = `
      <div class="dossier-tabs" role="tablist">
        ${tabs.map(([id, label]) => `
          <button type="button"
                  class="dossier-tab${id === "modern" ? " is-modern-tab" : ""}${activeTab === id ? " is-active" : ""}"
                  role="tab"
                  aria-selected="${activeTab === id ? "true" : "false"}"
                  data-dossier-tab="${id}">${esc(label)}</button>
        `).join("")}
      </div>
    `;

    let contentHtml = "";
    if (activeTab === "modern") {
      contentHtml = buildPlaceModernTab(modInfo, pop1867);
    } else {
      const detailHtml = buildPlaceDomainDetails(pl, fp, activeTab, modInfo);
      const quotes = collectPlaceQuotes(pl, activeTab);
      contentHtml = detailHtml + renderQuotesBlock(quotes);
    }

    bodyEl.innerHTML = factsHtml + sparkHtml + tabsHtml + contentHtml;
    bindBodyEvents(bodyEl, bcEl);
  }

  function buildPlaceModernTab(modInfo, pop1867) {
    const parts = [];
    const stripItems = [];
    if (modInfo.climate && modInfo.climate.delta_mean_c != null) {
      stripItems.push(`<div class="modern-delta-item"><span class="fact-label">1856–67 → 1991–2020</span><span class="modern-delta-val">${I.fmtSignedDec(modInfo.climate.delta_mean_c, 1)} °C</span></div>`);
    }
    if (modInfo.pop) {
      stripItems.push(`<div class="modern-delta-item"><span class="fact-label">1867 → ${modInfo.pop.modern_year || I.t("tab_modern")}</span><span class="modern-delta-val">${I.fmtInt(modInfo.pop.pop_modern)} (${I.fmtPct(modInfo.pop.change_pct)})</span></div>`);
    }
    if (stripItems.length) {
      parts.push(`<div class="modern-delta-strip">${stripItems.join("")}</div>`);
    }

    if (modInfo.climate) {
      const c = modInfo.climate;
      const rows = [
        [I.getLang() === "de" ? "Mittel 1856–1867" : "Mean 1856–1867", `${I.fmtDec(c.hist_mean_c, 1)} °C`],
        [I.getLang() === "de" ? "Mittel 1991–2020" : "Mean 1991–2020", `${I.fmtDec(c.mod_mean_c, 1)} °C (${I.fmtSignedDec(c.delta_mean_c, 1)} °C)`]
      ];
      if (c.mod_jan_c != null && c.mod_jul_c != null) {
        rows.push([I.getLang() === "de" ? "Jan / Jul heute" : "Jan / Jul today", `${I.fmtDec(c.mod_jan_c, 1)} °C / ${I.fmtDec(c.mod_jul_c, 1)} °C`]);
      }
      if (c.mod_precip_mm != null) {
        rows.push([I.getLang() === "de" ? "Niederschlag heute" : "Precipitation today", `${I.fmtInt(c.mod_precip_mm)} mm/a`]);
      }
      if (c.mod_frost_days != null) {
        rows.push([I.getLang() === "de" ? "Frost- / Sommertage" : "Frost / summer days", `${I.fmtInt(c.mod_frost_days)} / ${I.fmtInt(c.mod_summer_days)}`]);
      }
      if (c.reliable_series === false && (I.pick(c, "note") || c.brueckner_judgement)) {
        rows.push([I.getLang() === "de" ? "Quellenkritik 1870" : "1870 caveat", I.pick(c, "note") || c.brueckner_judgement]);
      }
      if (c.source_mod) rows.push([I.getLang() === "de" ? "Quelle" : "Source", c.source_mod]);
      parts.push(renderDlSection(I.t("entity_modern_climate"), rows));
    }

    if (modInfo.pop) {
      const m = modInfo.pop;
      const rows = [];
      if (m.modern_municipality_name) {
        rows.push([I.getLang() === "de" ? "Heutige Gemeinde" : "Modern municipality", m.modern_municipality_name]);
      }
      rows.push([I.getLang() === "de" ? "Gebietsstand 1867" : "1867 combined area", I.fmtInt(m.pop_1867 ?? pop1867)]);
      if (m.pop_1867_core && m.pop_1867_core !== m.pop_1867) {
        rows.push([I.getLang() === "de" ? "Kernort 1867" : "1867 core town", I.fmtInt(m.pop_1867_core)]);
      }
      rows.push([`${I.t("fact_pop_modern")} (${m.modern_year || "2025"})`, I.fmtInt(m.pop_modern)]);
      rows.push([I.getLang() === "de" ? "Veränderung" : "Change", I.fmtPct(m.change_pct)]);
      const note = I.pick(m, "note");
      if (note) rows.push([I.getLang() === "de" ? "Hinweis" : "Note", note]);
      if (m.source_mod) rows.push([I.getLang() === "de" ? "Quelle" : "Source", m.source_mod]);
      parts.push(renderDlSection(I.t("modern_pop_title"), rows));
    }

    if (modInfo.econ) {
      const e = modInfo.econ;
      const rows = [
        ["1870", I.pick(e, "sector_1870")],
        [I.t("tab_modern"), I.pick(e, "sector_today")],
        [I.getLang() === "de" ? "Kontinuität" : "Continuity", e.continuity || "–"]
      ];
      if (e.source_mod) rows.push([I.getLang() === "de" ? "Quelle" : "Source", e.source_mod]);
      parts.push(renderDlSection(I.t("entity_modern_economy"), rows));
    }

    if (modInfo.nearbyNature.length) {
      const links = modInfo.nearbyNature.map((f) => {
        const p = f.properties || {};
        const nm = I.pick(p, "name") || p.name || "";
        return `<button type="button" class="member-row" data-jump-type="modern_nature" data-jump-id="${esc(p.id || nm)}"><span class="member-name">${esc(nm)}</span><span class="member-stat">${p.year_est || ""}</span></button>`;
      }).join("");
      parts.push(`<div class="dossier-section"><h3 class="dossier-sec-title">${esc(I.t("entity_modern_nature"))}</h3><div class="member-list">${links}</div></div>`);
    }

    if (modInfo.wildlife.length) {
      const rows = modInfo.wildlife.map((w) => [
        I.pick(w, "species") || w.species_de,
        `${I.pick(w, "status_1870")} → ${I.pick(w, "status_today")}`
      ]);
      parts.push(renderDlSection(I.getLang() === "de" ? "Wildtiere 1870 → Heute" : "Wildlife 1870 → Today", rows));
    }

    return parts.join("");
  }

  function buildPopulationSparkline(series, growthPct) {
    if (!series || typeof series !== "object") return "";
    const pts = Object.entries(series)
      .map(([yr, v]) => ({ yr: Number(yr), v: v != null ? Number(v) : null }))
      .filter((d) => !Number.isNaN(d.yr) && d.v !== null && !Number.isNaN(d.v) && d.v > 0)
      .sort((a, b) => a.yr - b.yr);
    if (pts.length < 2) return "";

    const w = 360;
    const h = 72;
    const padL = 22;
    const padR = 22;
    const padT = 18;
    const padB = 20;
    const minY = pts[0].yr;
    const maxY = pts[pts.length - 1].yr;
    const spanY = Math.max(1, maxY - minY);
    const maxV = Math.max(...pts.map((d) => d.v));
    const minV = Math.min(...pts.map((d) => d.v)) * 0.85;
    const spanV = Math.max(1, maxV - minV);

    const coords = pts.map((d) => ({
      yr: d.yr,
      v: d.v,
      x: padL + ((d.yr - minY) / spanY) * (w - padL - padR),
      y: h - padB - ((d.v - minV) / spanV) * (h - padT - padB),
      showLbl: true
    }));

    for (let i = coords.length - 2; i >= 1; i -= 1) {
      if (coords[coords.length - 1].x - coords[i].x < 38 || coords[i].x - coords[0].x < 38) {
        coords[i].showLbl = false;
      }
    }

    const pathD = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const stroke = S.isDark() ? "#d9a473" : "#743d25";
    const textCol = S.isDark() ? "#bfb6a3" : "#4c463c";

    return `
      <div class="sparkline-box">
        <div class="sparkline-head">
          <span>${esc(I.t("pop_series_title"))} (${pts[0].yr}–${pts[pts.length - 1].yr})</span>
          <span class="mono-num">${growthPct != null ? esc(I.fmtPct(growthPct)) : ""}</span>
        </div>
        <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" aria-label="${esc(I.t("pop_series_title"))}">
          <path d="${pathD}" fill="none" stroke="${stroke}" stroke-width="1.8"/>
          ${coords.map((c) => `
            <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="3" fill="${stroke}"/>
            ${c.showLbl ? `<text x="${c.x.toFixed(1)}" y="${(c.y - 6).toFixed(1)}" text-anchor="middle" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${textCol}">${esc(I.fmtInt(c.v))}</text>
            <text x="${c.x.toFixed(1)}" y="${h - 4}" text-anchor="middle" font-size="9" font-family="IBM Plex Mono, monospace" fill="${textCol}">${c.yr}</text>` : ""}
          `).join("")}
        </svg>
      </div>
    `;
  }

  function buildPlaceDomainDetails(pl, fp, tab, modInfo) {
    const sections = [];
    const lu = pl.landuse || {};
    const eco = pl.economy || {};
    const soc = pl.society || {};
    const nat = pl.nature || {};

    if (tab === "all" && modInfo && modInfo.hasAny) {
      const strip = [];
      if (modInfo.climate && modInfo.climate.delta_mean_c != null) {
        strip.push(`<div class="modern-delta-item"><span class="fact-label">Klima 1856–67 → Heute</span><span class="modern-delta-val">${I.fmtSignedDec(modInfo.climate.delta_mean_c, 1)} °C</span></div>`);
      }
      if (modInfo.pop) {
        strip.push(`<div class="modern-delta-item"><span class="fact-label">${esc(I.t("fact_pop_modern"))}</span><span class="modern-delta-val">${I.fmtInt(modInfo.pop.pop_modern)} (${I.fmtPct(modInfo.pop.change_pct)})</span></div>`);
      }
      if (strip.length) sections.push(`<div class="modern-delta-strip">${strip.join("")}</div>`);
    }

    if (tab === "all" || tab === "landuse") {
      const rows = [];
      const luCat = S.landuseCategory({ landuse_class: fp.landuse_class || lu.dominant_use });
      rows.push([I.t("fact_landuse"), I.t(luCat.i18n)]);
      if (lu.soil_quality || fp.soil_quality) rows.push([I.t("fact_soil"), lu.soil_quality || fp.soil_quality]);
      if (lu.flur_morgen || fp.flur_morgen) rows.push([I.t("fact_flur_area"), `${I.fmtInt(lu.flur_morgen || fp.flur_morgen)} ${I.t("units_morgen")}`]);
      if (Array.isArray(lu.arable_crops) && lu.arable_crops.length) rows.push([I.t("pt_crops_estates"), lu.arable_crops.join(", ")]);
      if (lu.livestock && typeof lu.livestock === "object" && Object.keys(lu.livestock).length) {
        const lsNames = I.getLang() === "de"
          ? { horses: "Pferde", cattle: "Rinder", sheep: "Schafe", pigs: "Schweine", goats: "Ziegen", beehives: "Bienenstöcke" }
          : { horses: "Horses", cattle: "Cattle", sheep: "Sheep", pigs: "Pigs", goats: "Goats", beehives: "Beehives" };
        const ls = Object.entries(lu.livestock)
          .filter(([k, v]) => k !== "total" && v != null && Number(v) > 0)
          .map(([k, v]) => `${lsNames[k] || k}: ${I.fmtInt(v)}`)
          .join(", ");
        if (ls) rows.push([I.t("pt_livestock_ponds"), ls]);
      }
      if (rows.length) sections.push(renderDlSection(I.t("tab_landuse"), rows));
    }

    if (tab === "all" || tab === "nature") {
      const rows = [];
      if (Array.isArray(nat.waters) && nat.waters.length) rows.push([I.t("entity_river"), nat.waters.join(", ")]);
      if (Array.isArray(nat.flora) && nat.flora.length) rows.push(["Flora", nat.flora.join(", ")]);
      if (Array.isArray(nat.fauna) && nat.fauna.length) rows.push(["Fauna", nat.fauna.join(", ")]);
      if (Array.isArray(nat.climate) && nat.climate.length) rows.push([I.t("pt_climate_stations"), nat.climate.join(", ")]);
      if (rows.length) sections.push(renderDlSection(I.t("tab_nature"), rows));
    }

    if (tab === "all" || tab === "economy") {
      const rows = [];
      if (Array.isArray(eco.mining) && eco.mining.length) rows.push([I.t("pt_mining_hammers"), eco.mining.join(", ")]);
      if (Array.isArray(eco.industry) && eco.industry.length) rows.push([I.t("pt_industry_mills"), eco.industry.join(", ")]);
      if (eco.mills || fp.mills_count) rows.push([I.t("fact_mills"), I.fmtInt(eco.mills || fp.mills_count)]);
      if (Array.isArray(eco.estates) && eco.estates.length) rows.push(["Güter", eco.estates.join(", ")]);
      if (rows.length) sections.push(renderDlSection(I.t("tab_economy"), rows));
    }

    if (tab === "all" || tab === "society") {
      const rows = [];
      const inst = [];
      if (soc.church || fp.has_church) inst.push(I.getLang() === "de" ? "Kirche" : "Church");
      if (soc.school || fp.has_school) inst.push(I.getLang() === "de" ? "Schule" : "School");
      if (inst.length) rows.push([I.t("pt_institutions_monuments"), inst.join(", ")]);
      if (Array.isArray(soc.customs_sagen) && soc.customs_sagen.length) rows.push([I.t("pt_wuestungen_sagen"), soc.customs_sagen.join(", ")]);
      if (Array.isArray(soc.health) && soc.health.length) rows.push([I.getLang() === "de" ? "Gesundheit / Seuchen" : "Health / Epidemics", soc.health.join(", ")]);
      if (rows.length) sections.push(renderDlSection(I.t("tab_society"), rows));
    }

    if (tab === "all" || tab === "history") {
      const evs = Array.isArray(pl.events) ? pl.events : [];
      if (evs.length) {
        const list = evs.slice(0, 12).map((ev) => {
          const yr = ev.year || ev.date || "";
          const txt = I.pick(ev, "summary") || ev.text || ev.title || ev.description || "";
          const pg = ev.page ? ` <a class="edition-link" href="${esc(ev.edition_url || editionUrl(ev.page))}" target="_blank" rel="noopener">${esc(I.t("open_edition"))} ${esc(ev.page)}</a>` : "";
          return `<div class="quote-item"><p class="quote-text">${yr ? `<strong class="mono-num">${esc(String(yr))}</strong> ` : ""}${esc(txt)}${pg}</p></div>`;
        }).join("");
        sections.push(`<div class="dossier-section"><h3 class="dossier-sec-title">${esc(I.t("tab_history"))}</h3><div class="quote-list">${list}</div></div>`);
      }
    }

    return sections.join("");
  }

  function renderDlSection(title, rows) {
    return `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(title)}</h3>
        <dl class="dossier-dl">
          ${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(String(v))}</dd>`).join("")}
        </dl>
      </div>
    `;
  }

  function collectPlaceQuotes(pl, tab) {
    const raw = Array.isArray(pl.quotes) ? pl.quotes : [];
    if (tab === "all") return raw;
    return raw.filter((q) => {
      const d = String(q.domain || q.category || "").toLowerCase();
      if (tab === "nature") return /natur|geolog|hydro|klima|flora|fauna|relief|wald|forest/.test(d);
      if (tab === "landuse") return /land|agri|crop|livestock|flur|acker|vieh|forst|wald/.test(d);
      if (tab === "economy") return /econ|min|berg|ind|gewerb|mill|mühl|trade|handel|trans/.test(d);
      if (tab === "society") return /soc|demo|dial|mundart|cult|church|kirch|school|schul|wuest|sagen/.test(d);
      if (tab === "history") return /hist|event|burg|castle|war|krieg|brand|monument/.test(d);
      return true;
    });
  }

  function renderQuotesBlock(quotes) {
    if (!quotes || !quotes.length) {
      return `<div class="dossier-section"><h3 class="dossier-sec-title">${esc(I.t("quotes_title"))}</h3><p class="quote-text" style="color:var(--muted)">${esc(I.t("no_quotes"))}</p></div>`;
    }
    return `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("quotes_title"))}</h3>
        <div class="quote-list">
          ${quotes.slice(0, 14).map((q) => {
            const page = q.page || (Array.isArray(q.pages) ? q.pages[0] : "");
            const url = q.url || q.edition_url || editionUrl(page);
            const txt = q.text || q.quote || "";
            return `
              <div class="quote-item">
                <p class="quote-text">„${esc(txt)}“</p>
                <div class="quote-meta">
                  <span>${esc(q.domain || q.topic || "")}</span>
                  ${page ? `<a class="edition-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(page)}</a>` : ""}
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderAdminUnit(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature(type, currentSelection.id);
    const p = (feat && feat.properties) || {};
    const name = I.pick(p, "name") || p.name || p.justizamt_1870 || p.parochie_1870 || p.landestheil || currentSelection.id;

    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.innerHTML = p.landestheil && type !== "territory"
      ? `<button type="button" class="crumb-link" data-jump-type="territory" data-jump-id="${esc(p.landestheil)}">${esc(p.landestheil)}</button>`
      : "";

    const members = Object.values(bundle.places || {}).filter((pl) => {
      const needle = String(name).toLowerCase();
      if (type === "territory") {
        return String(pl.exclave_group || "").toLowerCase() === needle || String(pl.landestheil || "").toLowerCase() === needle;
      }
      if (type === "justizamt") return String(pl.justizamt || "").toLowerCase() === needle;
      if (type === "parochie") return String(pl.parochie || "").toLowerCase() === needle;
      return false;
    }).sort((a, b) => ((b.pop_series && b.pop_series["1867"]) || 0) - ((a.pop_series && a.pop_series["1867"]) || 0));

    const totalPop = p.pop_1867 ?? p.inhabitants_1867 ?? members.reduce((acc, m) => acc + Number((m.pop_series && m.pop_series["1867"]) || 0), 0);
    const meanElev = p.mean_elevation_m ?? (members.length ? Math.round(members.reduce((a, m) => a + Number(m.elevation_m || 0), 0) / (members.filter((m) => m.elevation_m).length || 1)) : null);

    const facts = `
      <div class="dossier-facts">
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_villages"))}</span><span class="fact-val">${I.fmtInt(p.village_count || p.villages_count || members.length)}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_pop_1867"))}</span><span class="fact-val">${I.fmtInt(totalPop)}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("col_elev"))}</span><span class="fact-val">${meanElev ? `${I.fmtInt(meanElev)} m` : "–"}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(p.area_km2 ? "Fläche (1870)" : I.t("fact_growth"))}</span><span class="fact-val">${p.area_km2 ? `${I.fmtDec(p.area_km2, 1)} km²` : I.fmtPct(p.pop_growth_pct)}</span></div>
      </div>
    `;

    const membersHtml = members.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("member_places"))} (${I.fmtInt(members.length)})</h3>
        <div class="member-list">
          ${members.map((m) => {
            const pop = (m.pop_series && m.pop_series["1867"]) || null;
            return `<button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(m.id)}"><span class="member-name">${esc(m.name)}</span><span class="member-stat">${pop ? I.fmtInt(pop) : "–"}${m.elevation_m ? ` / ${I.fmtInt(m.elevation_m)} m` : ""}</span></button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    const quotes = normalizeFeatureQuotes(p);
    bodyEl.innerHTML = facts + (quotes.length ? renderQuotesBlock(quotes) : "") + membersHtml;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderThematicPolygon(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature(type, currentSelection.id);
    const p = (feat && feat.properties) || {};
    const name = I.pick(p, "name") || p.name || currentSelection.id;

    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.textContent = p.landestheil || "";

    const rows = [];
    if (type === "geology") {
      const rocks = I.pick(p, "rock_types") || p.rock_types;
      if (rocks) rows.push([I.t("fact_rocks"), Array.isArray(rocks) ? rocks.join(", ") : rocks]);
      if (I.pick(p, "soil_fertility")) rows.push([I.t("fact_soil"), I.pick(p, "soil_fertility")]);
      if (Array.isArray(p.mineral_resources) && p.mineral_resources.length) {
        const resTxt = p.mineral_resources.map((r) => typeof r === "string" ? r : ((I.pick(r, "resource") || r.resource_de || r.name || "") + (r.localities ? ` (${r.localities})` : ""))).filter(Boolean).slice(0, 8).join("; ");
        if (resTxt) rows.push([I.t("fact_minerals"), resTxt]);
      } else if (typeof p.mineral_resources === "string" && p.mineral_resources) {
        rows.push([I.t("fact_minerals"), p.mineral_resources]);
      }
      if (p.fossils_summary) rows.push(["Fossilien", p.fossils_summary]);
    } else if (type === "forest") {
      const trees = I.pick(p, "dominant_species") || p.dominant_species || p.tree_class || p.dominant_trees;
      if (trees) rows.push([I.t("fact_dominant_trees"), trees]);
      const morgen = p.morgen_1870 || p.kammergut_forest_morgen;
      if (morgen) {
        const ha = p.kammergut_forest_ha || (Number(morgen) * 0.2553);
        rows.push([I.t("fact_flur_area"), `${I.fmtDec(morgen, 1)} ${I.t("units_morgen")} (${I.fmtDec(ha, 1)} ha)`]);
      } else if (p.area_km2) {
        rows.push([I.t("fact_flur_area"), `${I.fmtDec(p.area_km2, 1)} km²`]);
      }
      if (p.ownership_dominant || p.ownership) rows.push([I.t("fact_ownership"), p.ownership_dominant || p.ownership]);
      if (p.forstamt_inspection) rows.push(["Forstaufsicht", p.forstamt_inspection]);
      if (Array.isArray(p.floesserei_rivers) && p.floesserei_rivers.length) rows.push([I.t("fact_floesse"), p.floesserei_rivers.join(", ")]);
      if (I.pick(p, "historic_notes")) rows.push([I.getLang() === "de" ? "Bestand & Geschichte" : "Woodland notes", I.pick(p, "historic_notes")]);
    } else if (type === "dialect") {
      if (I.pick(p, "house_form") || p.house_form) rows.push([I.t("fact_house_form"), I.pick(p, "house_form") || p.house_form]);
      if (I.pick(p, "dialect_features")) rows.push([I.t("fact_dialect"), I.pick(p, "dialect_features")]);
      if (Array.isArray(p.dialect_examples) && p.dialect_examples.length) {
        const ex = p.dialect_examples.map((e) => typeof e === "string" ? e : (e.word || e.text || e.example || "")).filter(Boolean).slice(0, 8).join(", ");
        if (ex) rows.push([I.getLang() === "de" ? "Beispiele" : "Examples", ex]);
      }
    }

    const dlHtml = rows.length ? renderDlSection(I.t(`entity_${type}`), rows) : "";
    const quotes = normalizeFeatureQuotes(p);
    if (type === "dialect" && p.housing_quote) {
      quotes.push({ text: p.housing_quote, page: p.page || "129", url: p.edition_url });
    }
    const memberIds = Array.isArray(p.member_place_ids) ? p.member_place_ids : (Array.isArray(p.place_ids) ? p.place_ids : []);
    const members = memberIds.map((id) => bundle.places && bundle.places[id]).filter(Boolean)
      .sort((a, b) => ((b.pop_series && b.pop_series["1867"]) || 0) - ((a.pop_series && a.pop_series["1867"]) || 0));
    const membersHtml = members.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("member_places"))} (${I.fmtInt(members.length)})</h3>
        <div class="member-list">
          ${members.slice(0, 40).map((m) => {
            const pop = (m.pop_series && m.pop_series["1867"]) || null;
            return `<button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(m.id)}"><span class="member-name">${esc(m.name)}</span><span class="member-stat">${pop ? I.fmtInt(pop) : "–"}${m.elevation_m ? ` / ${I.fmtInt(m.elevation_m)} m` : ""}</span></button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    bodyEl.innerHTML = dlHtml + renderQuotesBlock(quotes) + membersHtml;
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderCorridor(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    const name = I.pick(p, "name") || p.name || currentSelection.id;

    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.textContent = p.year || p.opened_year ? String(p.year || p.opened_year) : "";

    const rows = [];
    if (p.basin) rows.push(["Flusssystem", p.basin]);
    if (p.floesse || p.timber_floating) rows.push([I.t("fact_floesse"), I.getLang() === "de" ? "Belegt" : "Attested"]);
    if (p.perlmuschel || p.pearl_mussel) rows.push([I.t("fact_perlmuschel"), I.getLang() === "de" ? "Belegt" : "Attested"]);
    if (p.mills) rows.push([I.t("fact_mills"), I.fmtInt(p.mills)]);
    if (p.kind || p.type) rows.push(["Typ", p.kind || p.type]);
    if (p.route || p.description) rows.push(["Verlauf", p.route || p.description]);

    bodyEl.innerHTML = (rows.length ? renderDlSection(I.t(`entity_${type}`), rows) : "") + renderQuotesBlock(normalizeFeatureQuotes(p));
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderModernNature(bcEl, titleEl, subEl, bodyEl) {
    const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature("modern_nature", currentSelection.id);
    const p = (feat && feat.properties) || {};
    const name = I.pick(p, "name") || p.name || currentSelection.id;
    bcEl.textContent = I.t("entity_modern_nature");
    titleEl.textContent = name;
    subEl.textContent = p.year_est ? String(p.year_est) : "";

    const rows = [];
    if (p.year_est) rows.push([I.getLang() === "de" ? "Entstehung / Ausweisung" : "Established", String(p.year_est)]);
    if (p.area_km2) rows.push([I.getLang() === "de" ? "Fläche" : "Area", `${I.fmtDec(p.area_km2, 1)} km²`]);
    const impact = I.pick(p, "impact_1870");
    if (impact) rows.push([I.getLang() === "de" ? "Wandel seit 1870" : "Change since 1870", impact]);
    if (p.source) rows.push([I.getLang() === "de" ? "Quelle" : "Source", p.source]);

    bodyEl.innerHTML = renderDlSection(I.t("tab_modern"), rows);
  }

  function renderModernClimate(bcEl, titleEl, subEl, bodyEl) {
    const c = currentSelection.record || (bundle.modern && (bundle.modern.climate_stations || []).find((x) => String(x.place_id || x.name) === String(currentSelection.id))) || {};
    bcEl.textContent = I.t("entity_modern_climate");
    titleEl.textContent = c.name || currentSelection.id;
    subEl.innerHTML = c.place_id && bundle.places && bundle.places[c.place_id]
      ? `<button type="button" class="crumb-link" data-jump-type="place" data-jump-id="${esc(c.place_id)}">${esc(I.t("jump_to_place"))}</button>`
      : "";

    const strip = `
      <div class="modern-delta-strip">
        <div class="modern-delta-item"><span class="fact-label">1856–1867</span><span class="modern-delta-val">${I.fmtDec(c.hist_mean_c, 1)} °C</span></div>
        <div class="modern-delta-item"><span class="fact-label">1991–2020</span><span class="modern-delta-val">${I.fmtDec(c.mod_mean_c, 1)} °C (${I.fmtSignedDec(c.delta_mean_c, 1)} °C)</span></div>
      </div>
    `;
    const rows = [
      [I.t("fact_elevation"), c.elev_m ? `${I.fmtInt(c.elev_m)} m` : "–"],
      [I.getLang() === "de" ? "Januar (1856–67 / heute)" : "January (1856–67 / today)", `${I.fmtDec(c.hist_jan_c, 1)} °C / ${I.fmtDec(c.mod_jan_c, 1)} °C`],
      [I.getLang() === "de" ? "Juli (1856–67 / heute)" : "July (1856–67 / today)", `${I.fmtDec(c.hist_jul_c, 1)} °C / ${I.fmtDec(c.mod_jul_c, 1)} °C`],
      [I.getLang() === "de" ? "Niederschlag heute" : "Precipitation today", c.mod_precip_mm != null ? `${I.fmtInt(c.mod_precip_mm)} mm/a` : "–"],
      [I.getLang() === "de" ? "Frost- / Sommertage" : "Frost / summer days", `${I.fmtInt(c.mod_frost_days)} / ${I.fmtInt(c.mod_summer_days)}`],
      [I.getLang() === "de" ? "Quelle heute" : "Modern source", c.source_mod || "ERA5 1991–2020"]
    ];
    const edLink = c.source_hist_page ? `<p><a class="edition-link" href="${esc(c.source_hist_url || editionUrl(c.source_hist_page))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(c.source_hist_page)}</a></p>` : "";
    bodyEl.innerHTML = strip + renderDlSection(I.t("tab_modern"), rows) + edLink;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderModernEconomy(bcEl, titleEl, subEl, bodyEl) {
    const e = currentSelection.record || (bundle.modern && (bundle.modern.economy_sites || []).find((x) => String(x.place_id || x.name) === String(currentSelection.id))) || {};
    bcEl.textContent = I.t("entity_modern_economy");
    titleEl.textContent = e.name || currentSelection.id;
    subEl.innerHTML = e.place_id && bundle.places && bundle.places[e.place_id]
      ? `<button type="button" class="crumb-link" data-jump-type="place" data-jump-id="${esc(e.place_id)}">${esc(I.t("jump_to_place"))}</button>`
      : "";

    const rows = [
      ["1870", I.pick(e, "sector_1870")],
      [I.t("tab_modern"), I.pick(e, "sector_today")],
      [I.getLang() === "de" ? "Kontinuität" : "Continuity", e.continuity || "–"],
      [I.getLang() === "de" ? "Quelle" : "Source", e.source_mod || "–"]
    ];
    const edLink = e.page ? `<p><a class="edition-link" href="${esc(e.edition_url || editionUrl(e.page))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(e.page)}</a></p>` : "";
    bodyEl.innerHTML = renderDlSection(I.t("tab_economy"), rows) + edLink;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderModernCorridor(bcEl, titleEl, subEl, bodyEl) {
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    bcEl.textContent = I.t("entity_modern_corridor");
    titleEl.textContent = [p.ref, I.pick(p, "name") || p.name].filter(Boolean).join(" ") || currentSelection.id;
    subEl.textContent = p.kind || "";
    const rows = [];
    if (p.ref) rows.push(["Kennung", p.ref]);
    if (I.pick(p, "note")) rows.push([I.getLang() === "de" ? "Einordnung" : "Context", I.pick(p, "note")]);
    bodyEl.innerHTML = renderDlSection(I.t("tab_modern"), rows);
  }

  function renderOpenTerrain(bcEl, titleEl, subEl, bodyEl) {
    const { lat, lon, elevM, nearestPlace, distKm } = currentSelection;
    bcEl.textContent = I.t("entity_open_terrain");
    titleEl.textContent = `${lat.toFixed(4)}° N, ${lon.toFixed(4)}° E`;
    subEl.textContent = elevM != null ? I.fmtElevation(null, elevM) : "";

    const rows = [
      [I.t("fact_coords"), `${lat.toFixed(5)}° N, ${lon.toFixed(5)}° E`],
      [I.t("fact_dem_elev"), elevM != null ? I.fmtElevation(null, elevM) : "–"]
    ];
    const jumpHtml = nearestPlace ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("nearest_village"))}</h3>
        <div class="member-list">
          <button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(nearestPlace.id)}">
            <span class="member-name">${esc(nearestPlace.name)} (${esc(nearestPlace.landestheil || "")})</span>
            <span class="member-stat">${I.fmtDec(distKm, 1)} km</span>
          </button>
        </div>
      </div>
    ` : "";

    bodyEl.innerHTML = renderDlSection(I.t("fact_dem_elev"), rows) + jumpHtml;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderPointGroup(bcEl, titleEl, subEl, bodyEl) {
    const recs = currentSelection.records || [];
    bcEl.textContent = I.t(`pt_${currentSelection.layerId}`) || I.t("entity_point");
    titleEl.textContent = currentSelection.title || I.t("entity_point");
    subEl.textContent = `${I.fmtInt(recs.length)} ${I.getLang() === "de" ? "Belege" : "records"}`;

    const list = recs.map((r) => {
      const page = r.page || (Array.isArray(r.pages) ? r.pages[0] : "");
      const url = r.edition_url || r.url || editionUrl(page);
      const head = I.pick(r, "title") || r.title || r.name || r.category || "";
      const q = r.quote || r.text || r.summary || "";
      const yr = r.year || r.year_start ? `<span class="mono-num">${esc(String(r.year || r.year_start))}</span> ` : "";
      return `
        <div class="quote-item">
          <div style="font-weight:600;margin-bottom:2px">${yr}${esc(head)}</div>
          ${q ? `<p class="quote-text">„${esc(q)}“</p>` : ""}
          <div class="quote-meta">
            <span>${esc(r.status || r.value || "")}</span>
            ${page ? `<a class="edition-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(page)}</a>` : ""}
          </div>
        </div>
      `;
    }).join("");

    bodyEl.innerHTML = `<div class="quote-list">${list}</div>`;
  }

  function normalizeFeatureQuotes(p) {
    const out = [];
    const defaultPage = p.page || p.source_page || (Array.isArray(p.pages) ? p.pages[0] : p.pages);
    if (Array.isArray(p.quotes)) {
      for (const q of p.quotes) {
        if (typeof q === "string") out.push({ text: q, page: defaultPage, url: p.edition_url });
        else if (q && (q.text || q.quote)) out.push(q);
      }
    }
    const singleQuote = p.quote || p.quote_de || p.note_de;
    if (singleQuote && !out.length) {
      out.push({ text: singleQuote, page: defaultPage, url: p.edition_url });
    }
    return out;
  }

  function bindBodyEvents(bodyEl, extraEl) {
    const bindRoot = (root) => {
      if (!root) return;
      root.querySelectorAll("[data-jump-type]").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (onNavigateEntity) {
            onNavigateEntity({ type: btn.dataset.jumpType, id: btn.dataset.jumpId, zoomTo: true });
          }
        });
      });
      root.querySelectorAll("[data-dossier-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeTab = btn.dataset.dossierTab;
          render();
        });
      });
    };
    bindRoot(bodyEl);
    bindRoot(extraEl);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function truncate(s, max) {
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  }

  return { init, open, close, rerender, getSelection: () => currentSelection };
})();
