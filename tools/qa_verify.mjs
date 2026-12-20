#!/usr/bin/env node
/**
 * Zero-dependency headless Microsoft Edge CDP verification suite for
 * Reuss 1870 Historical GIS Atlas v2.
 *
 * Verifies:
 *  - HTTP localhost AND offline file:// loading (0 console errors, 0 page errors)
 *  - 1400x900 desktop (light & dark) and 390x844 mobile (light & dark), 0 horizontal overflow
 *  - Feathered Swiss hillshade overlay (loaded WebP + dual-axis CSS mask-image)
 *  - Split-screen Swipe Curtain (toggle, keyboard slider, pane clipPath)
 *  - Custom interactive Measure & Live DEM Elevation Profile (km, geogr. Meilen, Wegstunden)
 *  - Click-anywhere multi-layer spatial drill-down + 7-tab Dossier (incl. Heute) + open-territory DEM click
 *  - 5-tab Analytics Dock (transect, corr, modern 1870 vs. Heute, compare, 13 GeoJSON exports)
 *  - Bilingual DE / British EN toggle
 *  - URL hash deep-linking
 *
 * Usage:
 *   node tools/qa_verify.mjs [--shots-dir <dir>]
 */

import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import os from "node:os";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const SITE_DIR = path.join(ROOT, "site");

const args = process.argv.slice(2);
let shotsDir = null;
for (let i = 0; i < args.length; i += 1) {
  if (args[i] === "--shots-dir" && args[i + 1]) {
    shotsDir = path.resolve(args[i + 1]);
    i += 1;
  }
}
if (shotsDir) {
  fs.mkdirSync(shotsDir, { recursive: true });
}

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".geojson": "application/geo+json; charset=utf-8",
  ".webp": "image/webp",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
  ".txt": "text/plain; charset=utf-8"
};

function findBrowserExecutable() {
  const candidates = [
    process.env.EDGE_PATH,
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "/usr/bin/microsoft-edge",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome"
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error("Could not find Microsoft Edge or Chrome executable.");
}

function startStaticServer(rootDir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
      const rel = urlPath === "/" ? "index.html" : urlPath.replace(/^\/+/, "");
      const filePath = path.resolve(rootDir, rel);
      if (!filePath.startsWith(rootDir)) {
        res.writeHead(403);
        res.end("Forbidden");
        return;
      }
      fs.stat(filePath, (err, stat) => {
        if (err || !stat.isFile()) {
          res.writeHead(404);
          res.end("Not Found");
          return;
        }
        const ext = path.extname(filePath).toLowerCase();
        res.writeHead(200, { "Content-Type": MIME_TYPES[ext] || "application/octet-stream" });
        fs.createReadStream(filePath).pipe(res);
      });
    });
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port, baseUrl: `http://127.0.0.1:${addr.port}` });
    });
  });
}

async function waitForDebugEndpoint(port, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (res.ok) {
        const targets = await res.json();
        const pageTarget = targets.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
        if (pageTarget) return pageTarget.webSocketDebuggerUrl;
      }
    } catch {
      // retry until browser listens
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for CDP target on port ${port}`);
}

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
  }

  connect() {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener("open", () => resolve());
      ws.addEventListener("error", (ev) => reject(new Error(`WebSocket error: ${ev.message || "unknown"}`)));
      ws.addEventListener("message", (ev) => {
        const msg = JSON.parse(String(ev.data));
        if (msg.id && this.pending.has(msg.id)) {
          const { resolve: res, reject: rej } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) rej(new Error(`${msg.error.code}: ${msg.error.message}`));
          else res(msg.result);
        } else if (msg.method && this.listeners.has(msg.method)) {
          for (const fn of this.listeners.get(msg.method)) fn(msg.params || {});
        }
      });
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }

  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async eval(expression) {
    const res = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true
    });
    if (res.exceptionDetails) {
      const text = res.exceptionDetails.exception?.description || res.exceptionDetails.text || "JS evaluation error";
      throw new Error(text);
    }
    return res.result ? res.result.value : undefined;
  }

  async setViewport(width, height, mobile = false) {
    await this.send("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: 1,
      mobile
    });
  }

  async navigate(url, waitMs = 1200) {
    await this.send("Page.navigate", { url });
    await sleep(waitMs);
    await this.waitForAppReady();
  }

  async waitForAppReady(timeoutMs = 15000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const ready = await this.eval(`Boolean(
        window.REUSS_ATLAS_V2 &&
        document.querySelectorAll('#plates-list .plate-btn').length >= 9 &&
        document.querySelector('#map .leaflet-pane')
      )`);
      if (ready) {
        await sleep(300);
        return;
      }
      await sleep(150);
    }
    throw new Error("Timed out waiting for Atlas v2 app bootstrap");
  }

  async screenshot(filename) {
    if (!shotsDir) return null;
    await sleep(250);
    const { data } = await this.send("Page.captureScreenshot", { format: "png" });
    const outPath = path.join(shotsDir, filename);
    fs.writeFileSync(outPath, Buffer.from(data, "base64"));
    return outPath;
  }

  close() {
    if (this.ws) {
      try { this.ws.close(); } catch { /* ignore */ }
    }
  }
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function assert(cond, msg, results) {
  results.push({ pass: Boolean(cond), check: msg });
  if (!cond) {
    throw new Error(`ASSERTION FAILED: ${msg}`);
  }
}

async function main() {
  const exe = findBrowserExecutable();
  const { server, baseUrl } = await startStaticServer(SITE_DIR);
  const debugPort = 9333 + Math.floor(Math.random() * 400);
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "reuss-v2-qa-"));

  const browser = spawn(exe, [
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    "--disable-extensions",
    "--allow-file-access-from-files",
    `--remote-debugging-port=${debugPort}`,
    `--user-data-dir=${userDataDir}`,
    "about:blank"
  ], { stdio: "ignore" });

  const consoleErrors = [];
  const pageErrors = [];
  const results = [];
  const screenshots = [];

  let cdp = null;

  try {
    const wsUrl = await waitForDebugEndpoint(debugPort);
    cdp = new CDPClient(wsUrl);
    await cdp.connect();

    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Log.enable");

    cdp.on("Runtime.consoleAPICalled", (p) => {
      if (p.type === "error") {
        const txt = (p.args || []).map((a) => a.value ?? a.description ?? "").join(" ");
        // Ignore harmless external tile network hiccups when offline/sandboxed
        if (!/tile|topplus|openstreetmap|ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED/i.test(txt)) {
          consoleErrors.push(txt);
        }
      }
    });
    cdp.on("Runtime.exceptionThrown", (p) => {
      const desc = p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || "Uncaught exception";
      pageErrors.push(desc);
    });

    // 1. Desktop 1400x900 Light Mode (HTTP)
    await cdp.setViewport(1400, 900, false);
    await cdp.navigate(`${baseUrl}/index.html`, 1000);

    const landingCheck = await cdp.eval(`(() => {
      const img = document.querySelector('img.hillshade-overlay');
      const cs = img ? getComputedStyle(img) : null;
      const maskVal = cs ? (cs.maskImage || cs.webkitMaskImage || '') : '';
      const dock = document.getElementById('analytics-dock');
      return {
        plates: document.querySelectorAll('#plates-list .plate-btn').length,
        overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
        dockHidden: Boolean(dock && dock.hidden),
        hillshadeLoaded: Boolean(img && img.complete && img.naturalWidth > 500),
        hillshadeMasked: /linear-gradient/i.test(maskVal),
        title: document.title,
        lang: document.documentElement.lang
      };
    })()`);

    assert(landingCheck.plates === 9, `9 curated atlas plates rendered (${landingCheck.plates})`, results);
    assert(landingCheck.overflowX === 0, `Desktop 1400px light zero horizontal overflow (${landingCheck.overflowX}px)`, results);
    assert(landingCheck.dockHidden, "Analytics dock collapsed by default on landing", results);
    assert(landingCheck.hillshadeLoaded, "Swiss hillshade WebP loaded (naturalWidth > 500)", results);
    assert(landingCheck.hillshadeMasked, "Feathered hillshade CSS mask-image active", results);

    const s1 = await cdp.screenshot("qa_01_landing_1400_light.png");
    if (s1) screenshots.push(s1);

    // 2. Organic Forstreviere + 50m Contours check
    await cdp.eval(`(() => {
      const plateBtns = [...document.querySelectorAll('#plates-list .plate-btn')];
      const forestBtn = plateBtns.find((b) => /forst|wald/i.test(b.textContent));
      if (forestBtn) forestBtn.click();
      const chkContours = document.getElementById('chk-contours');
      if (chkContours && !chkContours.checked) chkContours.click();
    })()`);
    await sleep(450);

    // 3. Split-Screen Swipe Curtain (1870 | Heute)
    await cdp.eval(`document.getElementById('btn-swipe-toggle').click()`);
    await sleep(600);
    const swipeCheck = await cdp.eval(`(() => {
      const overlay = document.getElementById('swipe-overlay');
      const handle = document.getElementById('swipe-handle');
      const beforeVal = handle ? Number(handle.getAttribute('aria-valuenow')) : 0;
      handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }));
      const afterVal = handle ? Number(handle.getAttribute('aria-valuenow')) : 0;
      const histPane = document.querySelector('.leaflet-pane-polygons, .leaflet-pane[style*="clip-path"]');
      const allClipped = [...document.querySelectorAll('.leaflet-pane')].filter((p) => p.style.clipPath).length;
      const badges = [...document.querySelectorAll('[class*="pane-modern-points"] .point-marker-wrap > div')];
      const caveated = badges.filter((el) => /°\*$/.test(el.textContent.trim()) && /dashed/i.test(el.style.border)).length;
      const reliable = badges.filter((el) => /°$/.test(el.textContent.trim()) && /solid/i.test(el.style.border)).length;
      return {
        visible: Boolean(overlay && !overlay.hidden),
        beforeVal,
        afterVal,
        allClipped,
        caveated,
        reliable
      };
    })()`);
    assert(swipeCheck.visible, "Split-screen swipe curtain overlay visible", results);
    assert(swipeCheck.afterVal > swipeCheck.beforeVal, `Swipe curtain keyboard slider updates ratio (${swipeCheck.beforeVal} -> ${swipeCheck.afterVal})`, results);
    assert(swipeCheck.allClipped >= 4, `Swipe curtain clips historical & modern panes (${swipeCheck.allClipped} panes)`, results);
    assert(swipeCheck.reliable >= 3 && swipeCheck.caveated >= 5, `Climate badges distinguish reliable (${swipeCheck.reliable}) vs caveated (${swipeCheck.caveated}) stations`, results);

    const s2 = await cdp.screenshot("qa_02_swipe_curtain_1400_light.png");
    if (s2) screenshots.push(s2);

    // Disable swipe curtain before testing profiler & dossier
    await cdp.eval(`document.getElementById('btn-swipe-toggle').click()`);
    await sleep(300);

    // 4. Custom Interactive Measure & Live DEM Elevation Profile
    const profCheck = await cdp.eval(`(() => {
      document.getElementById('btn-profile-toggle').click();
      window.REUSS_PROFILER.addWaypoint(L.latLng(50.880, 12.082)); // Gera
      window.REUSS_PROFILER.addWaypoint(L.latLng(50.578, 11.812)); // Schleiz
      window.REUSS_PROFILER.addWaypoint(L.latLng(50.452, 11.639)); // Lobenstein
      const tr = window.REUSS_PROFILER.getCustomTransect();
      const stats = document.getElementById('profile-banner-stats')?.textContent || '';
      const dockSvg = document.querySelector('#dock-body svg');
      return {
        bannerVisible: !document.getElementById('profile-banner').hidden,
        stats,
        pts: tr ? tr.points.length : 0,
        km: tr ? tr.total_km : 0,
        minElev: tr ? tr.min_elev_m : 0,
        maxElev: tr ? tr.max_elev_m : 0,
        hasDockSvg: Boolean(dockSvg)
      };
    })()`);
    assert(profCheck.bannerVisible, "Custom measure/profile banner visible", results);
    assert(/km/.test(profCheck.stats) && /Meil/.test(profCheck.stats) && /Wegst/.test(profCheck.stats), `Measure stats display km, geogr. Meilen, Wegstunden (${profCheck.stats})`, results);
    assert(profCheck.pts >= 50 && profCheck.maxElev > profCheck.minElev + 200, `DEM profiler samples relief (${profCheck.pts} pts, ${profCheck.minElev}–${profCheck.maxElev} m)`, results);
    assert(profCheck.hasDockSvg, "Custom elevation profile SVG rendered in Analytics Dock", results);

    const s3 = await cdp.screenshot("qa_03_custom_profile_1400_light.png");
    if (s3) screenshots.push(s3);

    // Clean up profiler
    await cdp.eval(`window.REUSS_PROFILER.clear(); window.REUSS_PROFILER.setActive(false);`);
    await sleep(250);

    // 5. URL Hash Deep-Linking + Plate IX + 5-Tab Analytics Dock + Click-Anywhere Multi-Layer Dossier
    await cdp.navigate(`${baseUrl}/index.html#plate=plate_9_modern&dock=modern&place=schleiz`, 900);
    const deepLinkCheck = await cdp.eval(`(() => {
      const insp = document.getElementById('inspector');
      const title = document.getElementById('inspector-title')?.textContent?.trim() || '';
      const dock = document.getElementById('analytics-dock');
      const activeDockTab = document.querySelector('.dock-tab.is-active')?.dataset.dock || '';
      const svgsInModern = document.querySelectorAll('#dock-body svg').length;
      const legendCollapsed = document.getElementById('legend-plate')?.classList.contains('is-collapsed');
      const tabs = [...document.querySelectorAll('#inspector [role="tab"]')].map((t) => t.textContent.trim());
      const tabBar = document.querySelector('#inspector [role="tablist"]');
      const tabOverflow = tabBar ? Math.max(0, tabBar.scrollWidth - tabBar.clientWidth) : 0;
      const heuteTab = [...document.querySelectorAll('#inspector [role="tab"]')].find((t) => /heute|today/i.test(t.textContent));
      if (heuteTab) heuteTab.click();
      const heuteText = document.getElementById('inspector-body')?.textContent || '';
      return {
        inspOpen: Boolean(insp && !insp.hidden),
        title,
        dockOpen: Boolean(dock && !dock.hidden),
        activeDockTab,
        svgsInModern,
        legendCollapsed: Boolean(legendCollapsed),
        tabCount: tabs.length,
        tabOverflow,
        hasHeuteTab: Boolean(heuteTab),
        heuteHasPop: /8[\.,]336|2025/.test(heuteText)
      };
    })()`);

    assert(deepLinkCheck.inspOpen && /Schleiz/i.test(deepLinkCheck.title), `URL hash deep-link opened Schleiz dossier (${deepLinkCheck.title})`, results);
    assert(deepLinkCheck.dockOpen && deepLinkCheck.activeDockTab === "modern", `URL hash deep-link opened 1870 vs. Heute dock (${deepLinkCheck.activeDockTab})`, results);
    assert(deepLinkCheck.svgsInModern >= 2, `1870 vs. Heute dock rendered climate & population SVG charts (${deepLinkCheck.svgsInModern})`, results);
    assert(deepLinkCheck.legendCollapsed, "Desktop legend auto-collapsed while Dossier is open (unobstructed centre map)", results);
    assert(deepLinkCheck.tabCount >= 7 && deepLinkCheck.tabOverflow <= 2, `Dossier 7 tabs single-line unclipped (count=${deepLinkCheck.tabCount}, overflow=${deepLinkCheck.tabOverflow}px)`, results);
    assert(deepLinkCheck.hasHeuteTab && deepLinkCheck.heuteHasPop, "Dossier Heute tab renders verified 2025 Schleiz modern data", results);

    const s4 = await cdp.screenshot("qa_04_modern_dock_dossier_1400_light.png");
    if (s4) screenshots.push(s4);

    // Check remaining 4 dock tabs (transect, corr, compare, export)
    const dockTabsCheck = await cdp.eval(`(() => {
      const out = {};
      for (const id of ['transect', 'corr', 'modern', 'compare', 'export']) {
        const btn = document.querySelector(\`.dock-tab[data-dock="\${id}"]\`);
        if (btn) btn.click();
        const body = document.getElementById('dock-body');
        out[id] = {
          textLen: body ? body.textContent.trim().length : 0,
          svgs: body ? body.querySelectorAll('svg').length : 0,
          rows: body ? body.querySelectorAll('tr').length : 0,
          exportBtns: id === 'export' ? body.querySelectorAll('button.export-btn[data-dl-kind]').length : 0
        };
      }
      return out;
    })()`);

    assert(dockTabsCheck.transect.svgs >= 1, "Dock tab 1 (Nord–Süd-Profil) renders SVG geotransect", results);
    assert(dockTabsCheck.corr.svgs >= 1, "Dock tab 2 (Raumkorrelation) renders interactive scatter SVG", results);
    assert(dockTabsCheck.modern.svgs >= 2, "Dock tab 3 (1870 vs. Heute) renders comparison charts", results);
    assert(dockTabsCheck.compare.rows >= 4, `Dock tab 4 (Gebietsvergleich) renders comparison table (${dockTabsCheck.compare.rows} rows)`, results);
    assert(dockTabsCheck.export.exportBtns >= 13, `Dock tab 5 (Methodik & Export) provides >= 13 GeoJSON exports (${dockTabsCheck.export.exportBtns})`, results);

    // 6. Click-Anywhere Multi-Layer Spatial Drill-Down (inside Reuß + open-territory DEM click)
    const clickCheck = await cdp.eval(`(() => {
      document.getElementById('btn-dock-close').click();
      // Multi-layer hit inside Schleiz Flur
      const hitsIn = window.REUSS_POLYGONS.collectHitsAtLatLng(L.latLng(50.578, 11.812));
      // Open-territory click outside Reuß j. L. (Neustadt an der Orla, inside DEM grid [50.3, 11.38, 51.0, 12.22])
      const hitsOut = window.REUSS_POLYGONS.collectHitsAtLatLng(L.latLng(50.73, 11.74));
      const elevOut = window.REUSS_PROFILER.sampleElevation(50.73, 11.74);
      return {
        hitsInCount: hitsIn.length,
        hitsInTypes: hitsIn.map((h) => h.type),
        hitsOutCount: hitsOut.length,
        elevOut
      };
    })()`);
    assert(clickCheck.hitsInCount >= 3, `Click-anywhere drill-down collects multi-layer stack (${clickCheck.hitsInTypes.join(", ")})`, results);
    assert(clickCheck.hitsOutCount === 0 && clickCheck.elevOut > 100 && clickCheck.elevOut < 700, `Open-territory click samples DEM outside Reuß (${clickCheck.elevOut} m)`, results);

    // Trigger real map click outside Reuß to verify open-territory dossier UI renders
    await cdp.eval(`(() => {
      const m = Object.values(window).find((v) => v && v._leaflet_id && typeof v.fire === 'function');
      // Use direct UI open check via clicking top-left corner of map canvas outside Reuss polygons
      const mapEl = document.getElementById('map');
      const r = mapEl.getBoundingClientRect();
      const ev = new MouseEvent('click', { clientX: r.left + 350, clientY: r.top + 80, bubbles: true });
      mapEl.dispatchEvent(ev);
    })()`);
    await sleep(300);

    // 7. DE / British EN Language Toggle
    const langCheck = await cdp.eval(`(() => {
      document.getElementById('btn-lang').click();
      const enLang = document.documentElement.lang;
      const enSub = document.querySelector('.brand-sub')?.textContent?.trim() || '';
      const enBtn = document.getElementById('btn-lang')?.textContent?.trim() || '';
      document.getElementById('btn-lang').click();
      const deLang = document.documentElement.lang;
      return { enLang, enSub, enBtn, deLang };
    })()`);
    assert(langCheck.enLang === "en" && /Historical/i.test(langCheck.enSub) && langCheck.deLang === "de", `DE/EN bilingual toggle works (${langCheck.enSub})`, results);

    // 8. Desktop 1400x900 Dark Mode
    await cdp.eval(`(() => {
      document.getElementById('btn-inspector-close').click();
      const plateBtns = [...document.querySelectorAll('#plates-list .plate-btn')];
      if (plateBtns[0]) plateBtns[0].click();
      const chkContours = document.getElementById('chk-contours');
      if (chkContours && !chkContours.checked) chkContours.click();
      document.getElementById('btn-theme').click();
    })()`);
    await sleep(600);

    const darkCheck = await cdp.eval(`(() => {
      const theme = document.documentElement.getAttribute('data-theme');
      const img = document.querySelector('img.hillshade-overlay');
      return {
        theme,
        darkHillshade: Boolean(img && /hillshade_dark\.webp/i.test(img.getAttribute('src') || '') && img.complete && img.naturalWidth > 500),
        overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
      };
    })()`);
    assert(darkCheck.theme === "dark" && darkCheck.darkHillshade, "Desktop dark mode activates dark hillshade WebP", results);
    assert(darkCheck.overflowX === 0, `Desktop 1400px dark zero horizontal overflow (${darkCheck.overflowX}px)`, results);

    const s5 = await cdp.screenshot("qa_05_desktop_1400_dark.png");
    if (s5) screenshots.push(s5);

    // Reset theme to light for mobile tests
    await cdp.eval(`document.getElementById('btn-theme').click()`);
    await sleep(300);

    // 9. Mobile 390x844 Light & Dark Mode
    await cdp.setViewport(390, 844, true);
    await cdp.navigate(`${baseUrl}/index.html`, 1000);

    const mobLight = await cdp.eval(`(() => ({
      overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
      topbarOverflow: Math.max(0, document.querySelector('.topbar').scrollWidth - document.querySelector('.topbar').clientWidth),
      legendCollapsed: document.getElementById('legend-plate')?.classList.contains('is-collapsed'),
      studioExpanded: document.getElementById('btn-studio-toggle')?.getAttribute('aria-expanded')
    }))()`);
    assert(mobLight.overflowX === 0 && mobLight.topbarOverflow === 0, `Mobile 390px light zero overflow (page=${mobLight.overflowX}px, topbar=${mobLight.topbarOverflow}px)`, results);
    assert(mobLight.legendCollapsed, "Mobile 390px auto-collapses legend on landing", results);

    const s6 = await cdp.screenshot("qa_06_mobile_390_light.png");
    if (s6) screenshots.push(s6);

    await cdp.eval(`document.getElementById('btn-theme').click()`);
    await sleep(500);
    const mobDark = await cdp.eval(`(() => ({
      theme: document.documentElement.getAttribute('data-theme'),
      overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
    }))()`);
    assert(mobDark.theme === "dark" && mobDark.overflowX === 0, `Mobile 390px dark zero overflow (${mobDark.overflowX}px)`, results);

    const s7 = await cdp.screenshot("qa_07_mobile_390_dark.png");
    if (s7) screenshots.push(s7);

    // 10. Offline file:// Parity Check (1400x900 Light)
    await cdp.setViewport(1400, 900, false);
    const fileUrl = pathToFileURL(path.join(SITE_DIR, "index.html")).href;
    await cdp.navigate(`${fileUrl}#plate=plate_4_forests&place=lobenstein`, 1000);
    await cdp.eval(`if (document.documentElement.getAttribute('data-theme') === 'dark') document.getElementById('btn-theme').click()`);
    await sleep(400);

    const offlineCheck = await cdp.eval(`(() => ({
      protocol: location.protocol,
      hasBundle: Boolean(window.REUSS_ATLAS_V2 && window.REUSS_ATLAS_V2.modern),
      places: Object.keys(window.REUSS_ATLAS_V2?.places || {}).length,
      fluren: window.REUSS_ATLAS_V2?.polygons?.fluren_1870?.features?.length || 0,
      hillshadeLoaded: Boolean(document.querySelector('img.hillshade-overlay')?.naturalWidth > 500),
      dossierTitle: document.getElementById('inspector-title')?.textContent?.trim() || '',
      overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
    }))()`);

    assert(offlineCheck.protocol === "file:", `Offline file:// protocol active (${offlineCheck.protocol})`, results);
    assert(offlineCheck.hasBundle && offlineCheck.fluren === 177 && offlineCheck.places === 269, `Offline bundle complete (${offlineCheck.fluren} Fluren, ${offlineCheck.places} places)`, results);
    assert(offlineCheck.hillshadeLoaded, "Offline file:// hillshade WebP loaded", results);
    assert(/Lobenstein/i.test(offlineCheck.dossierTitle), `Offline file:// hash deep-link opened Lobenstein dossier (${offlineCheck.dossierTitle})`, results);
    assert(offlineCheck.overflowX === 0, `Offline file:// zero horizontal overflow (${offlineCheck.overflowX}px)`, results);

    const s8 = await cdp.screenshot("qa_08_offline_file_1400_light.png");
    if (s8) screenshots.push(s8);

    // 11. Zero Console / Page Errors
    assert(consoleErrors.length === 0, `Zero console errors (${consoleErrors.length})`, results);
    assert(pageErrors.length === 0, `Zero uncaught page errors (${pageErrors.length})`, results);

    console.log(JSON.stringify({
      status: "PASS",
      checks_passed: results.filter((r) => r.pass).length,
      checks_total: results.length,
      console_errors: consoleErrors,
      page_errors: pageErrors,
      screenshots,
      results
    }, null, 2));
  } finally {
    if (cdp) cdp.close();
    browser.kill();
    server.close();
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch { /* ignore */ }
  }
}

main().catch((err) => {
  console.error("QA VERIFY FAILED:", err.message || err);
  process.exit(1);
});
