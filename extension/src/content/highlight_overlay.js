// Inline highlighting. Instead of painting a transparent mirror <div> over
// the target (which can't reproduce the host page's inter-paragraph
// margins and drifts on multi-line pasted code), we draw one absolutely
// positioned rectangle per client-rect of the finding's live DOM Range.
// getClientRects() already uses the browser's own layout, so highlights
// stay glued to the underlying characters regardless of how the host
// composer formats blocks, blank lines, or code.
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});

  let host = null;
  let target = null;
  let lastFindings = [];
  let lastText = "";
  const appliedFindingIds = new Set();

  function severityCssClass(sev) {
    const s = (sev || "").toUpperCase();
    if (s === "CRITICAL") return "dlp-sev-critical";
    if (s === "HIGH")     return "dlp-sev-high";
    if (s === "MEDIUM")   return "dlp-sev-medium";
    if (s === "LOW")      return "dlp-sev-low";
    return "";
  }

  function injectCSS(href) {
    const url = chrome.runtime.getURL(href);
    if (document.querySelector(`link[href="${url}"]`)) return;
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = url;
    document.head.appendChild(link);
  }

  function ensureHost() {
    if (host) return;
    injectCSS("src/content/overlay.css");
    host = document.createElement("div");
    host.className = "dlp-overlay-host";
    document.body.appendChild(host);
  }

  // Findings are computed against a past snapshot of the text. If the user
  // typed or a replacement shifted offsets, stale spans would float over the
  // wrong characters. Validate each finding's matched_text still occurs at
  // [start, end) in the CURRENT text; drop anything that doesn't.
  function validFindings(findings, text) {
    const out = [];
    for (const f of findings) {
      const snippet = f.matched_text ?? text.slice(f.start, f.end);
      if (!snippet) continue;
      if (f.start < 0 || f.end > text.length || f.start >= f.end) continue;
      if (text.slice(f.start, f.end) !== snippet) continue;
      out.push(f);
    }
    return out;
  }

  function rangeForFinding(f, text) {
    const needle = f.matched_text ?? text.slice(f.start, f.end);
    if (!needle || needle.indexOf("\n") !== -1) return null;
    const skip = DLP.dom.countOccurrencesBefore(text, needle, f.start);
    return DLP.dom.findNeedleRange(target, needle, skip);
  }

  function render(text) {
    if (!host) return;
    lastText = text;
    while (host.firstChild) host.removeChild(host.firstChild);
    if (!text || !target) return;
    const usable = validFindings(lastFindings, text)
      .slice()
      .sort((a, b) => a.start - b.start);
    const scrollX = window.scrollX;
    const scrollY = window.scrollY;
    for (const f of usable) {
      const range = rangeForFinding(f, text);
      if (!range) continue;
      const rects = range.getClientRects();
      const isApplied = appliedFindingIds.has(f.finding_id);
      const sevCls = isApplied ? "" : severityCssClass(f.severity);
      const cls = isApplied
        ? "dlp-span dlp-span-replaced"
        : "dlp-span" + (sevCls ? " " + sevCls : "");
      for (const r of rects) {
        if (r.width === 0 || r.height === 0) continue;
        const box = document.createElement("div");
        box.className = cls;
        box.dataset.findingId = f.finding_id;
        box.style.top = r.top + scrollY + "px";
        box.style.left = r.left + scrollX + "px";
        box.style.width = r.width + "px";
        box.style.height = r.height + "px";
        box.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const finding = lastFindings.find((x) => x.finding_id === f.finding_id);
          if (finding) DLP.bus.emit(DLP.EVENTS.SPAN_CLICK, finding);
        });
        host.appendChild(box);
      }
    }
  }

  function syncFromTarget() {
    if (!target) return;
    render(DLP.dom.getText(target));
  }

  function attach(el) {
    target = el;
    if (!target) {
      if (host) while (host.firstChild) host.removeChild(host.firstChild);
      return;
    }
    ensureHost();
    syncFromTarget();
  }

  function clearAll() {
    lastFindings = [];
    appliedFindingIds.clear();
    if (host) while (host.firstChild) host.removeChild(host.firstChild);
  }

  window.addEventListener("scroll", syncFromTarget, true);
  window.addEventListener("resize", syncFromTarget);

  DLP.bus.on(DLP.EVENTS.TARGET_ATTACHED, attach);
  DLP.bus.on(DLP.EVENTS.FINDINGS_UPDATED, ({ findings, text }) => {
    lastFindings = findings || [];
    render(text ?? lastText);
  });
  DLP.bus.on(DLP.EVENTS.REPLACEMENT_APPLIED, ({ finding_id }) => {
    appliedFindingIds.add(finding_id);
    syncFromTarget();
  });
  DLP.bus.on(DLP.EVENTS.REPLACEMENT_REVERTED, ({ finding_id }) => {
    appliedFindingIds.delete(finding_id);
    syncFromTarget();
  });
  DLP.bus.on(DLP.EVENTS.TEXT_CHANGED, (text) => render(text));
  DLP.bus.on(DLP.EVENTS.SESSION_CLEARED, () => {
    clearAll();
    render(target ? DLP.dom.getText(target) : "");
  });
})();
