window.REUSS_SWIPE = (() => {
  const HIST_PANES = [
    "pane-relief",
    "pane-hillshade",
    "pane-contours",
    "pane-base-geology",
    "pane-neighbours",
    "pane-polygons",
    "pane-outlines",
    "pane-corridors",
    "pane-hist-points",
    "pane-labels"
  ];

  const MODERN_PANES = [
    "pane-modern-tiles",
    "pane-modern-nature",
    "pane-modern-corridors",
    "pane-modern-points"
  ];

  let map = null;
  let onToggleCallback = null;
  let active = false;
  let ratio = 0.5;
  let dragging = false;

  let overlayEl = null;
  let dividerEl = null;
  let handleEl = null;
  let leftBadgeEl = null;
  let rightBadgeEl = null;

  function init(leafletMap, cb) {
    map = leafletMap;
    onToggleCallback = cb && cb.onToggle;

    overlayEl = document.getElementById("swipe-overlay");
    dividerEl = document.getElementById("swipe-divider");
    handleEl = document.getElementById("swipe-handle");
    leftBadgeEl = document.getElementById("swipe-badge-left");
    rightBadgeEl = document.getElementById("swipe-badge-right");

    bindEvents();
    map.on("move zoom viewreset resize", applyClips);
    window.addEventListener("resize", applyClips);
  }

  function bindEvents() {
    if (!handleEl || !dividerEl) return;

    const startDrag = (ev) => {
      if (!active) return;
      ev.preventDefault();
      ev.stopPropagation();
      dragging = true;
      document.body.classList.add("is-dragging-swipe");
      if (map && map.dragging) map.dragging.disable();
      if (ev.pointerId != null && handleEl.setPointerCapture) {
        try { handleEl.setPointerCapture(ev.pointerId); } catch { }
      }
      updateFromClientX(ev.clientX);
    };

    const moveDrag = (ev) => {
      if (!dragging) return;
      ev.preventDefault();
      updateFromClientX(ev.clientX);
    };

    const endDrag = () => {
      if (!dragging) return;
      dragging = false;
      document.body.classList.remove("is-dragging-swipe");
      if (map && map.dragging) map.dragging.enable();
    };

    dividerEl.addEventListener("pointerdown", startDrag);
    handleEl.addEventListener("pointerdown", startDrag);
    window.addEventListener("pointermove", moveDrag);
    window.addEventListener("pointerup", endDrag);
    window.addEventListener("pointercancel", endDrag);

    handleEl.addEventListener("keydown", (ev) => {
      if (!active) return;
      const step = ev.shiftKey ? 0.1 : 0.03;
      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        setRatio(ratio - step);
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        setRatio(ratio + step);
      } else if (ev.key === "Home") {
        ev.preventDefault();
        setRatio(0.08);
      } else if (ev.key === "End") {
        ev.preventDefault();
        setRatio(0.92);
      }
    });
  }

  function updateFromClientX(clientX) {
    if (!map) return;
    const rect = map.getContainer().getBoundingClientRect();
    if (!rect.width) return;
    setRatio((clientX - rect.left) / rect.width);
  }

  function setRatio(next) {
    ratio = Math.max(0.08, Math.min(0.92, Number(next) || 0.5));
    const pct = Math.round(ratio * 100);
    if (dividerEl) dividerEl.style.left = `${ratio * 100}%`;
    if (leftBadgeEl) leftBadgeEl.style.left = `${ratio * 100}%`;
    if (rightBadgeEl) rightBadgeEl.style.left = `${ratio * 100}%`;
    if (handleEl) handleEl.setAttribute("aria-valuenow", String(pct));
    applyClips();
  }

  function applyClips() {
    if (!map) return;
    if (!active) {
      clearClips();
      return;
    }

    const size = map.getSize();
    const splitPx = Math.round(size.x * ratio);
    const nw = map.containerPointToLayerPoint([0, 0]);
    const se = map.containerPointToLayerPoint([size.x, size.y]);
    const midX = map.containerPointToLayerPoint([splitPx, 0]).x;

    const leftPoly = `polygon(${nw.x}px ${nw.y}px, ${midX}px ${nw.y}px, ${midX}px ${se.y}px, ${nw.x}px ${se.y}px)`;
    const rightPoly = `polygon(${midX}px ${nw.y}px, ${se.x}px ${nw.y}px, ${se.x}px ${se.y}px, ${midX}px ${se.y}px)`;

    for (const name of HIST_PANES) {
      const p = map.getPane(name);
      if (p) p.style.clipPath = leftPoly;
    }
    for (const name of MODERN_PANES) {
      const p = map.getPane(name);
      if (p) p.style.clipPath = rightPoly;
    }
  }

  function clearClips() {
    if (!map) return;
    for (const name of HIST_PANES.concat(MODERN_PANES)) {
      const p = map.getPane(name);
      if (p) p.style.clipPath = "";
    }
  }

  function setActive(enabled, initialRatio) {
    active = Boolean(enabled);
    if (initialRatio != null) ratio = Math.max(0.08, Math.min(0.92, Number(initialRatio)));
    if (overlayEl) overlayEl.hidden = !active;

    window.REUSS_POLYGONS.setSwipeForceTopPlus(active);
    window.REUSS_LAYERS.setSwipeForceModern(active);

    if (active) {
      setRatio(ratio);
    } else {
      clearClips();
    }

    const btn = document.getElementById("btn-swipe-toggle");
    if (btn) {
      btn.setAttribute("aria-pressed", String(active));
      btn.classList.toggle("is-modern-active", active);
    }

    if (onToggleCallback) onToggleCallback(active, ratio);
  }

  function toggle() {
    setActive(!active);
  }

  return {
    init,
    setActive,
    toggle,
    setRatio,
    applyClips,
    isActive: () => active,
    getRatio: () => ratio
  };
})();
