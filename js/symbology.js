window.REUSS_SYMBOLOGY = (() => {
  function isDark() {
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "dark") return true;
    if (explicit === "light") return false;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  const RELIEF_BANDS = {
    light: ["#f0e9db", "#e7decb", "#ddd2bb", "#d1c4a9", "#c4b495", "#b5a281"],
    dark: ["#1e1c18", "#24211c", "#2a2620", "#312c24", "#393228", "#433a2d"]
  };

  function reliefColor(props) {
    const pal = isDark() ? RELIEF_BANDS.dark : RELIEF_BANDS.light;
    const elev = Number(props.elev_min ?? props.min_m ?? props.elevation_m ?? props.band_min ?? 200);
    if (elev < 300) return pal[0];
    if (elev < 400) return pal[1];
    if (elev < 500) return pal[2];
    if (elev < 600) return pal[3];
    if (elev < 700) return pal[4];
    return pal[5];
  }

  const TERRITORY_COLORS = {
    gera: { fill: "#c6897e", stroke: "#8f4a40", darkFill: "#9e6156", darkStroke: "#d99d92" },
    lichtenberg: { fill: "#d29f88", stroke: "#9c5e42", darkFill: "#a8765f", darkStroke: "#e2b29b" },
    reichenfels: { fill: "#a88ca8", stroke: "#6c4e6e", darkFill: "#826982", darkStroke: "#c7aec7" },
    schleiz: { fill: "#c8ae62", stroke: "#886f28", darkFill: "#99823f", darkStroke: "#dfca86" },
    lobenstein: { fill: "#829e73", stroke: "#48643a", darkFill: "#5f7a52", darkStroke: "#a4c094" }
  };

  function territoryKey(props) {
    const raw = String(props.exclave_group || props.unit_id || props.id || props.landestheil || props.name_de || props.name || "").toLowerCase();
    if (raw.includes("lichtenberg") || (raw.includes("triebes") && raw.includes("exkl"))) return "lichtenberg";
    if (raw.includes("reichenfels") || raw.includes("hohenleuben")) return "reichenfels";
    if (raw.includes("lobenstein") || raw.includes("ebersdorf") || raw.includes("oberland")) return "lobenstein";
    if (raw.includes("schleiz") || raw.includes("wisenta")) return "schleiz";
    return "gera";
  }

  const JUSTIZAMT_PALETTE = [
    { key: "gera ii", label: "Gera II (Landamt)", fill: "#d29d86", stroke: "#945a42" },
    { key: "gera i", label: "Gera I (Stadtamt)", fill: "#b8746a", stroke: "#7a3b32" },
    { key: "hohenleuben", label: "Hohenleuben", fill: "#a88ca8", stroke: "#6a4c6b" },
    { key: "schleiz ii", label: "Schleiz II", fill: "#d4c07a", stroke: "#8f7a32" },
    { key: "schleiz i", label: "Schleiz I", fill: "#bfa04c", stroke: "#7a5e1b" },
    { key: "hirschberg", label: "Hirschberg", fill: "#93a87b", stroke: "#53693d" },
    { key: "lobenstein ii", label: "Lobenstein II", fill: "#7d99a8", stroke: "#415d6b" },
    { key: "lobenstein i", label: "Lobenstein I", fill: "#6f8e67", stroke: "#3b5735" },
    { key: "saalburg", label: "Saalburg", fill: "#b09674", stroke: "#71593a" }
  ];

  function hashIndex(str, mod) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i += 1) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return Math.abs(h) % mod;
  }

  function justizamtStyle(name) {
    const low = String(name || "").toLowerCase();
    for (const item of JUSTIZAMT_PALETTE) {
      if (low.includes(item.key)) return item;
    }
    return JUSTIZAMT_PALETTE[hashIndex(low, JUSTIZAMT_PALETTE.length)];
  }

  const PARISH_PALETTE = [
    "#c9a087", "#9fb39c", "#b8a6c4", "#cbb57a", "#8ba8b8",
    "#c48d8d", "#a6b37d", "#b59a7a", "#8ca49d", "#bca1b0",
    "#c2aa84", "#919eb8"
  ];

  function parochieColor(name) {
    return PARISH_PALETTE[hashIndex(String(name || "unbekannt").toLowerCase(), PARISH_PALETTE.length)];
  }

  const GEOLOGY_CATS = [
    { key: "kambrium", match: ["kambr", "phycod", "silur", "ordoviz"], color: "#867b96", de: "Kambrium / Silur & Thonschiefer", en: "Cambrian / Silurian & Clay Slate" },
    { key: "kulm", match: ["kulm", "grauwacke", "schiefer"], color: "#7f8d96", de: "Kulm & Grauwacke", en: "Culm & Greywacke" },
    { key: "devon", match: ["devon", "diabas", "grünstein", "gruenstein", "kalk"], color: "#6c8c7b", de: "Devon, Grünstein & Kalk", en: "Devonian, Diabase & Limestone" },
    { key: "rotliegendes", match: ["rotliegend", "rothliegend", "konglomerat"], color: "#b97563", de: "Rotliegendes", en: "Rotliegend" },
    { key: "zechstein", match: ["zechstein", "dolomit", "gips", "kupfer"], color: "#cbb06d", de: "Zechstein & Dolomit", en: "Zechstein & Dolomite" },
    { key: "buntsandstein", match: ["buntsand", "sandstein"], color: "#ca9068", de: "Buntsandstein", en: "Bunter Sandstone" },
    { key: "tertiaer", match: ["terti", "braunkohle", "kies"], color: "#a68566", de: "Tertiär & Braunkohle", en: "Tertiary & Lignite" },
    { key: "alluvium", match: ["alluv", "diluv", "elsterthal", "auen"], color: "#d6c8a5", de: "Elsterthal-Alluvium", en: "Elster Valley Alluvium" }
  ];

  function geologyCategory(props) {
    const raw = String(props.unit_id || props.geology_unit || props.name_de || props.name || "").toLowerCase();
    for (const c of GEOLOGY_CATS) {
      if (c.match.some((m) => raw.includes(m))) return c;
    }
    return { key: "other", color: "#a59b8a", de: props.name_de || "Sonstige Formation", en: props.name_en || "Other formation" };
  }

  function forestCategory(props) {
    const raw = String(props.tree_class || props.dominant_species || props.tree_type || props.dominant_trees || props.forest_type || props.name_de || "").toLowerCase();
    if (raw.includes("kiefer") || raw.includes("pine")) {
      return { key: "pine", color: "#6b884c", stroke: "#455c2e", i18n: "forest_pine" };
    }
    if (raw.includes("buche") || raw.includes("eiche") || raw.includes("laub") || raw.includes("misch") || raw.includes("broad")) {
      return { key: "broadleaf", color: "#8ba364", stroke: "#596e3b", i18n: "forest_broadleaf" };
    }
    return { key: "conifer", color: "#325e43", stroke: "#1f3e2b", i18n: "forest_conifer" };
  }

  const LANDUSE_CATS = [
    { key: "fertile_arable_valley", color: "#c9ad59", i18n: "lu_fertile_arable_valley" },
    { key: "mixed_arable_meadow", color: "#a6ad68", i18n: "lu_mixed_arable_meadow" },
    { key: "pond_plateau_mixed", color: "#6d949e", i18n: "lu_pond_plateau_mixed" },
    { key: "upland_pasture_flax", color: "#c08d63", i18n: "lu_upland_pasture_flax" },
    { key: "forest_slate_upland", color: "#4f7256", i18n: "lu_forest_slate_upland" }
  ];

  function landuseCategory(props) {
    const raw = String(props.landuse_class || props.dominant_use || "").toLowerCase();
    for (const c of LANDUSE_CATS) {
      if (raw === c.key || raw.includes(c.key)) return c;
    }
    if (raw.includes("elster") || raw.includes("frucht") || raw.includes("obst") || raw.includes("acker")) return LANDUSE_CATS[0];
    if (raw.includes("teich") || raw.includes("pond")) return LANDUSE_CATS[2];
    if (raw.includes("wald") || raw.includes("forst") || raw.includes("schiefer")) return LANDUSE_CATS[4];
    if (raw.includes("flachs") || raw.includes("weide") || raw.includes("hoch")) return LANDUSE_CATS[3];
    return LANDUSE_CATS[1];
  }

  const TOPONYM_CATS = [
    { key: "slavic", color: "#5e799c", i18n: "toponym_slavic" },
    { key: "german_old", color: "#bc914a", i18n: "toponym_german_old" },
    { key: "german_clearing", color: "#5c865e", i18n: "toponym_german_clearing" },
    { key: "other", color: "#9d9280", i18n: "toponym_other" }
  ];

  function toponymCategory(props) {
    const raw = String(props.toponym_layer || "").toLowerCase();
    for (const c of TOPONYM_CATS) {
      if (raw === c.key) return c;
    }
    if (raw.includes("slaw") || raw.includes("slav")) return TOPONYM_CATS[0];
    if (raw.includes("clear") || raw.includes("rod") || raw.includes("reuth") || raw.includes("grün")) return TOPONYM_CATS[2];
    if (raw.includes("germ") || raw.includes("deutsch")) return TOPONYM_CATS[1];
    return TOPONYM_CATS[3];
  }

  const DIALECT_CATS = [
    { key: "osterlaendisch", match: ["oster", "thüring", "gera", "obersächs"], color: "#c4906c", de: "Osterländisch", en: "Osterlandic" },
    { key: "vogtlaendisch", match: ["vogtl", "wisenta", "schleiz"], color: "#809a72", de: "Vogtländisch", en: "Vogtlandic" },
    { key: "fraenkisch", match: ["fränk", "frank", "oberland", "lobenstein"], color: "#738ba5", de: "Fränkisch-Oberländisch", en: "Franconian Upland" }
  ];

  function dialectCategory(props) {
    const raw = String(props.dialect_zone || props.unit_id || props.name_de || props.name || "").toLowerCase();
    for (const c of DIALECT_CATS) {
      if (c.match.some((m) => raw.includes(m))) return c;
    }
    return DIALECT_CATS[0];
  }

  const SEQ_DENSITY = {
    breaks: [40, 75, 130, 250, 500],
    colors: ["#efe7d4", "#dfc696", "#cc9c64", "#b26f43", "#8d4630", "#612a21"]
  };

  const DIV_GROWTH = {
    breaks: [0, 50, 120, 220, 350],
    colors: ["#557d8a", "#e4dbc7", "#d8be85", "#c99259", "#ae633d", "#843828"]
  };

  const DIV_MODERN_POP = {
    breaks: [-40, -15, 0, 50, 200],
    colors: ["#3b697c", "#749ba8", "#d7cfb9", "#d4b073", "#b87446", "#833d28"]
  };

  const SEQ_COLONIZATION = {
    breaks: [1150, 1250, 1350, 1450, 1550],
    colors: ["#633627", "#8e5134", "#b57644", "#cf9e5d", "#dfbe82", "#eae0c4"]
  };

  function stepColor(val, scale) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) {
      return isDark() ? "#2a2722" : "#e5decb";
    }
    const num = Number(val);
    for (let i = 0; i < scale.breaks.length; i += 1) {
      if (num < scale.breaks[i]) return scale.colors[i];
    }
    return scale.colors[scale.colors.length - 1];
  }

  const POLYGON_MODES = [
    { id: "territories_1870", source: "territories_1870", swatch: "linear-gradient(90deg,#c6897e 33%,#c8ae62 33% 66%,#829e73 66%)", i18n: "poly_territories_1870" },
    { id: "justizaemter_1870", source: "justizaemter_1870", swatch: "linear-gradient(90deg,#c4887c 25%,#a88ca8 25% 50%,#c8ae62 50% 75%,#6f8e67 75%)", i18n: "poly_justizaemter_1870" },
    { id: "parochien_1870", source: "parochien_1870", swatch: "linear-gradient(90deg,#c9a087 25%,#9fb39c 25% 50%,#b8a6c4 50% 75%,#8ba8b8 75%)", i18n: "poly_parochien_1870" },
    { id: "geology_1870", source: "geology_1870", swatch: "linear-gradient(90deg,#889198 25%,#6c8c7b 25% 50%,#cbb06d 50% 75%,#ca9068 75%)", i18n: "poly_geology_1870" },
    { id: "forests_1870", source: "forests_organic_1870", fallback: "forests_1870", swatch: "linear-gradient(90deg,#325e43 34%,#6b884c 34% 67%,#8ba364 67%)", i18n: "poly_forests_1870" },
    { id: "landuse_soil", source: "fluren_1870", swatch: "linear-gradient(90deg,#c9ad59 25%,#a6ad68 25% 50%,#6d949e 50% 75%,#4f7256 75%)", i18n: "poly_landuse_soil" },
    { id: "pop_density_1867", source: "fluren_1870", swatch: "linear-gradient(90deg,#efe7d4,#dfc696,#cc9c64,#b26f43,#612a21)", i18n: "poly_pop_density_1867" },
    { id: "pop_growth_1647_1867", source: "fluren_1870", swatch: "linear-gradient(90deg,#557d8a,#e4dbc7,#d8be85,#ae633d,#843828)", i18n: "poly_pop_growth_1647_1867" },
    { id: "pop_change_modern", source: "fluren_1870", swatch: "linear-gradient(90deg,#3b697c,#749ba8,#d7cfb9,#d4b073,#833d28)", i18n: "poly_pop_change_modern" },
    { id: "colonization_year", source: "fluren_1870", swatch: "linear-gradient(90deg,#633627,#8e5134,#cf9e5d,#eae0c4)", i18n: "poly_colonization_year" },
    { id: "toponym_layer", source: "fluren_1870", swatch: "linear-gradient(90deg,#5e799c 33%,#bc914a 33% 66%,#5c865e 66%)", i18n: "poly_toponym_layer" },
    { id: "dialect_zones_1870", source: "dialect_zones_1870", swatch: "linear-gradient(90deg,#c4906c 33%,#809a72 33% 66%,#738ba5 66%)", i18n: "poly_dialect_zones_1870" },
    { id: "none", source: null, swatch: "transparent", i18n: "poly_none" }
  ];

  const CORRIDOR_LAYERS = [
    { id: "rivers", i18n: "corr_rivers", color: "#244a6e" },
    { id: "transport", i18n: "corr_transport", color: "#6c4832" },
    { id: "isoglosses", i18n: "corr_isoglosses", color: "#8f3b3e" }
  ];

  const MODERN_LAYERS = [
    { id: "climate", i18n: "mod_climate", color: "#b6482b" },
    { id: "nature", i18n: "mod_nature", color: "#2b6b64" },
    { id: "infra", i18n: "mod_infra", color: "#3d617a" }
  ];

  const POINT_LAYERS = [
    { id: "elevation_peaks", i18n: "pt_elevation_peaks", color: "#785c40", shape: "triangle" },
    { id: "climate_stations", i18n: "pt_climate_stations", color: "#3f7391", shape: "ringdot" },
    { id: "flora_fauna", i18n: "pt_flora_fauna", color: "#267d62", shape: "leaf" },
    { id: "crops_estates", i18n: "pt_crops_estates", color: "#a97614", shape: "diamond" },
    { id: "livestock_ponds", i18n: "pt_livestock_ponds", color: "#8c6629", shape: "hexagon" },
    { id: "mining_hammers", i18n: "pt_mining_hammers", color: "#474b6e", shape: "pick" },
    { id: "industry_mills", i18n: "pt_industry_mills", color: "#ba5429", shape: "cog" },
    { id: "institutions_monuments", i18n: "pt_institutions_monuments", color: "#2f6499", shape: "shield" },
    { id: "wuestungen_sagen", i18n: "pt_wuestungen_sagen", color: "#7c4654", shape: "dagger" },
    { id: "historical_events", i18n: "pt_historical_events", color: "#b3383e", shape: "star" }
  ];

  const POINT_LAYER_MAP = Object.fromEntries(POINT_LAYERS.map((l) => [l.id, l]));

  function pointGlyphSvg(layerId, size = 14, options = {}) {
    const def = POINT_LAYER_MAP[layerId] || { color: "#555", shape: "circle" };
    const color = options.color || def.color;
    const hollow = Boolean(options.hollow);
    const fillOpacity = hollow ? "0.14" : "0.9";
    const dash = hollow ? ' stroke-dasharray="2.1 1.4"' : "";
    const stroke = hollow ? color : (isDark() ? "#181714" : "#f8f4eb");
    const sw = hollow ? "1.6" : "1.1";

    let body = "";
    switch (def.shape) {
      case "triangle":
        body = `<polygon points="10,2.5 17.5,16.5 2.5,16.5" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "ringdot":
        body = `<circle cx="10" cy="10" r="6.8" fill="${color}" fill-opacity="${hollow ? 0.1 : 0.2}" stroke="${color}" stroke-width="1.8"${dash}/><circle cx="10" cy="10" r="2.6" fill="${color}"/>`;
        break;
      case "leaf":
        body = `<path d="M10,2.2 C15.2,5.4 16.4,11.6 10,17.8 C3.6,11.6 4.8,5.4 10,2.2 Z" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "diamond":
        body = `<polygon points="10,2 17.5,10 10,18 2.5,10" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "hexagon":
        body = `<polygon points="10,2.2 16.8,6.1 16.8,13.9 10,17.8 3.2,13.9 3.2,6.1" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "pick":
        body = `<rect x="4.6" y="4.6" width="10.8" height="10.8" transform="rotate(45 10 10)" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/><path d="M7.2,7.2 L12.8,12.8 M12.8,7.2 L7.2,12.8" stroke="${hollow ? color : stroke}" stroke-width="1.3"/>`;
        break;
      case "cog":
        body = `<circle cx="10" cy="10" r="6.4" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/><circle cx="10" cy="10" r="2.3" fill="${hollow ? "none" : stroke}" stroke="${color}" stroke-width="1.2"/>`;
        break;
      case "shield":
        body = `<path d="M4,3.2 H16 V10.2 C16,14 13,16.5 10,17.8 C7,16.5 4,14 4,10.2 Z" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "dagger":
        body = `<circle cx="10" cy="10" r="7.2" fill="${isDark() ? "#1d1b17" : "#f8f4eb"}" fill-opacity="0.88" stroke="${color}" stroke-width="1.3"${dash}/><path d="M10,4.5 V15.5 M6.4,8.2 H13.6" stroke="${color}" stroke-width="1.8" stroke-linecap="square"/>`;
        break;
      case "star":
        body = `<polygon points="10,1.8 12.2,7 17.8,7.5 13.5,11.2 14.8,16.8 10,13.8 5.2,16.8 6.5,11.2 2.2,7.5 7.8,7" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      default:
        body = `<circle cx="10" cy="10" r="6.5" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
    }
    return `<svg viewBox="0 0 20 20" width="${size}" height="${size}" aria-hidden="true">${body}</svg>`;
  }

  function plateSignature(plate) {
    if (!plate) return "linear-gradient(90deg,#c6897e,#c8ae62,#829e73)";
    if (plate.id === "plate_9_modern" || plate.modern_layers) {
      return "linear-gradient(90deg,#743d25 50%,#2b6b64 50%)";
    }
    const mode = POLYGON_MODES.find((m) => m.id === plate.polygon_layer);
    return (mode && mode.swatch && mode.swatch !== "transparent")
      ? mode.swatch
      : "linear-gradient(90deg,#c6897e,#c8ae62,#829e73)";
  }

  return {
    isDark,
    reliefColor,
    RELIEF_BANDS,
    TERRITORY_COLORS,
    territoryKey,
    JUSTIZAMT_PALETTE,
    justizamtStyle,
    parochieColor,
    GEOLOGY_CATS,
    geologyCategory,
    forestCategory,
    LANDUSE_CATS,
    landuseCategory,
    TOPONYM_CATS,
    toponymCategory,
    DIALECT_CATS,
    dialectCategory,
    SEQ_DENSITY,
    DIV_GROWTH,
    DIV_MODERN_POP,
    SEQ_COLONIZATION,
    stepColor,
    POLYGON_MODES,
    CORRIDOR_LAYERS,
    MODERN_LAYERS,
    POINT_LAYERS,
    POINT_LAYER_MAP,
    pointGlyphSvg,
    plateSignature
  };
})();
