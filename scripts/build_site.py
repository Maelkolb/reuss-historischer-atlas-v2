import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

REQUIRED_FILES = [
    SITE / "index.html",
    SITE / ".nojekyll",
    SITE / "css" / "atlas.css",
    SITE / "vendor" / "leaflet" / "leaflet.js",
    SITE / "vendor" / "leaflet" / "leaflet.css",
    SITE / "js" / "i18n.js",
    SITE / "js" / "symbology.js",
    SITE / "js" / "polygons.js",
    SITE / "js" / "layers.js",
    SITE / "js" / "swipe.js",
    SITE / "js" / "profiler.js",
    SITE / "js" / "inspector.js",
    SITE / "js" / "analytics_dock.js",
    SITE / "js" / "app.js",
]

CDN_PATTERN = re.compile(r"https?://(unpkg|cdn\.jsdelivr|cdnjs|fonts\.googleapis|fonts\.gstatic)", re.IGNORECASE)


def check_required_files():
    missing = [str(p.relative_to(ROOT)) for p in REQUIRED_FILES if not p.exists()]
    if missing:
        raise RuntimeError(f"Missing required files: {missing}")
    fonts = list((SITE / "vendor" / "fonts").glob("*.woff2"))
    if len(fonts) < 6:
        raise RuntimeError(f"Expected vendored woff2 fonts, found {len(fonts)}")
    return len(fonts)


def check_hygiene():
    files = [SITE / "index.html", SITE / "css" / "atlas.css"] + sorted((SITE / "js").glob("*.js"))
    middots = []
    cdns = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        if "\u00b7" in text:
            middots.append(str(path.relative_to(ROOT)))
        if CDN_PATTERN.search(text):
            cdns.append(str(path.relative_to(ROOT)))
    if middots:
        raise RuntimeError(f"Forbidden middot character found in: {middots}")
    if cdns:
        raise RuntimeError(f"Forbidden external CDN reference found in: {cdns}")
    return len(files)


def check_js_syntax():
    js_files = sorted((SITE / "js").glob("*.js"))
    for path in js_files:
        proc = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"JS syntax error in {path.name}:\n{proc.stderr}")
    return len(js_files)


def check_data_bundle():
    bundle_js = SITE / "data" / "atlas_v2_bundle.js"
    bundle_json = ROOT / "data" / "atlas_v2_bundle.json"
    hs_light = SITE / "img" / "hillshade_light.webp"
    hs_dark = SITE / "img" / "hillshade_dark.webp"
    info = {
        "bundle_js_exists": bundle_js.exists(),
        "bundle_json_exists": bundle_json.exists(),
        "hillshade_light_exists": hs_light.exists(),
        "hillshade_dark_exists": hs_dark.exists(),
    }
    if bundle_js.exists():
        info["bundle_js_mb"] = round(bundle_js.stat().st_size / (1024 * 1024), 2)
    if bundle_json.exists():
        data = json.loads(bundle_json.read_text(encoding="utf-8"))
        info["counts"] = data.get("meta", {}).get("counts", {})
        info["plates"] = len(data.get("plates", []))
        info["places"] = len(data.get("places", {}))
        info["polygons"] = {
            k: len(v.get("features", [])) if isinstance(v, dict) else 0
            for k, v in data.get("polygons", {}).items()
        }
        info["modern"] = {
            k: (len(v.get("features", [])) if isinstance(v, dict) else len(v))
            for k, v in data.get("modern", {}).items()
        }
    return info


def main():
    font_count = check_required_files()
    checked_files = check_hygiene()
    js_count = check_js_syntax()
    bundle_info = check_data_bundle()
    summary = {
        "status": "ok",
        "vendored_fonts": font_count,
        "checked_source_files": checked_files,
        "js_modules_valid": js_count,
        "data": bundle_info,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"BUILD CHECK FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
