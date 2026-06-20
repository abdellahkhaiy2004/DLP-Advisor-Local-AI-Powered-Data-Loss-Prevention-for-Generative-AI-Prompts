// Floating QuillBot-style card: shows each finding as a clickable row.
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});

  let card = null;
  let body = null;
  let stateBadge = null;
  let analyzeBtn = null;
  let fixAllBtn = null;
  let reformulateBtn = null;
  let closeBtn = null;
  let reopenPill = null;
  let headerCount = null;
  let analyzingDots = null;
  let toastHost = null;
  let lastFindings = [];
  const appliedIds = new Set();
  let currentText = "";
  let analyzeMode = DLP.ANALYZE_MODE_DEFAULT;
  let cardHidden = false;
  let analyzing = false;

  // Scratchpad mode lets the user paste / type a prompt inside the card and
  // run analyze / fix / reformulate on it WITHOUT ever writing to the host
  // site's input. They copy the cleaned result out manually when satisfied.
  let mode = "site"; // "site" | "scratch"
  let scratchWrap = null;
  let scratchInput = null;
  let scratchPasteBtn = null;
  let scratchCopyBtn = null;
  let scratchClearBtn = null;
  let siteModeBtn = null;
  let scratchModeBtn = null;

  function injectCSS(href) {
    const url = chrome.runtime.getURL(href);
    if (document.querySelector(`link[href="${url}"]`)) return;
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = url;
    document.head.appendChild(link);
  }

  function buildCard() {
    injectCSS("src/content/card.css");
    card = document.createElement("div");
    card.className = "dlp-card dlp-card-enter";
    card.innerHTML = `
      <div class="dlp-card-header">
        <span class="dlp-card-badge">${DLP.UI_COPY.badge}</span>
        <span class="dlp-card-title">${DLP.UI_COPY.title}</span>
        <span class="dlp-header-count" hidden></span>
        <span class="dlp-analyzing-dots" hidden>
          <span></span><span></span><span></span>
        </span>
        <span class="dlp-card-state">ready</span>
        <button class="dlp-card-close" type="button" title="${DLP.UI_COPY.closeBtn}" aria-label="${DLP.UI_COPY.closeBtn}">×</button>
      </div>
      <div class="dlp-card-actions">
        <button class="dlp-btn dlp-btn-analyze" type="button">${DLP.UI_COPY.analyzeBtn}</button>
        <button class="dlp-btn dlp-btn-fixall" type="button">${DLP.UI_COPY.fixAllBtn}</button>
      </div>
      <div class="dlp-card-actions dlp-card-actions-secondary">
        <button class="dlp-btn dlp-btn-reformulate" type="button" title="${DLP.UI_COPY.reformulateTitle}">
          <span class="dlp-reformulate-icon">✨</span>
          <span class="dlp-reformulate-label">${DLP.UI_COPY.reformulateBtn}</span>
        </button>
      </div>
      <div class="dlp-mode-tabs" role="tablist">
        <button class="dlp-mode-btn dlp-mode-site dlp-mode-active" type="button" title="${DLP.UI_COPY.modeSiteTitle}">${DLP.UI_COPY.modeSite}</button>
        <button class="dlp-mode-btn dlp-mode-scratch" type="button" title="${DLP.UI_COPY.modeScratchTitle}">${DLP.UI_COPY.modeScratch}</button>
      </div>
      <div class="dlp-scratchpad" hidden>
        <textarea class="dlp-scratch-input" placeholder="${DLP.UI_COPY.scratchPlaceholder}" rows="6" spellcheck="false"></textarea>
        <div class="dlp-scratch-actions">
          <button class="dlp-scratch-btn dlp-scratch-paste" type="button">📋 ${DLP.UI_COPY.scratchPaste}</button>
          <button class="dlp-scratch-btn dlp-scratch-copy" type="button">📄 ${DLP.UI_COPY.scratchCopy}</button>
          <button class="dlp-scratch-btn dlp-scratch-clear" type="button">🗑 ${DLP.UI_COPY.scratchClear}</button>
        </div>
      </div>
      <div class="dlp-card-body"></div>
      <div class="dlp-card-footer">
        <span class="dlp-footer-help">${DLP.UI_COPY.help}</span>
        <span class="dlp-footer-shortcuts">${DLP.UI_COPY.shortcuts}</span>
      </div>
    `;
    body = card.querySelector(".dlp-card-body");
    stateBadge = card.querySelector(".dlp-card-state");
    analyzeBtn = card.querySelector(".dlp-btn-analyze");
    fixAllBtn = card.querySelector(".dlp-btn-fixall");
    reformulateBtn = card.querySelector(".dlp-btn-reformulate");
    closeBtn = card.querySelector(".dlp-card-close");
    headerCount = card.querySelector(".dlp-header-count");
    analyzingDots = card.querySelector(".dlp-analyzing-dots");
    siteModeBtn = card.querySelector(".dlp-mode-site");
    scratchModeBtn = card.querySelector(".dlp-mode-scratch");
    scratchWrap = card.querySelector(".dlp-scratchpad");
    scratchInput = card.querySelector(".dlp-scratch-input");
    scratchPasteBtn = card.querySelector(".dlp-scratch-paste");
    scratchCopyBtn = card.querySelector(".dlp-scratch-copy");
    scratchClearBtn = card.querySelector(".dlp-scratch-clear");

    if (analyzeBtn) analyzeBtn.addEventListener("click", () => DLP.bus.emit(DLP.EVENTS.ANALYZE_NOW));
    if (fixAllBtn) fixAllBtn.addEventListener("click", () => DLP.bus.emit(DLP.EVENTS.FIX_ALL));
    if (reformulateBtn) {
      reformulateBtn.addEventListener("click", () => {
        if (reformulateBtn.disabled) return;
        if (!window.confirm(DLP.UI_COPY.confirmReformulate || "Reformulate the whole prompt?")) return;
        DLP.bus.emit(DLP.EVENTS.REFORMULATE);
      });
    }
    if (closeBtn) closeBtn.addEventListener("click", hideCard);
    wireScratchpad();

    makeDraggable(card, card.querySelector(".dlp-card-header"));
    loadPersistedPosition();

    document.body.appendChild(card);

    // remove enter class after animation
    requestAnimationFrame(() => requestAnimationFrame(() => card.classList.remove("dlp-card-enter")));

    applyModeVisibility();
    buildToastHost();
    installKeyboardShortcuts();
  }

  function setMode(next) {
    if (next === mode) return;
    mode = next;
    if (siteModeBtn) siteModeBtn.classList.toggle("dlp-mode-active", mode === "site");
    if (scratchModeBtn) scratchModeBtn.classList.toggle("dlp-mode-active", mode === "scratch");
    if (scratchWrap) scratchWrap.hidden = mode !== "scratch";
    if (mode === "scratch") {
      if (DLP.dom && DLP.dom.setOverrideTarget) DLP.dom.setOverrideTarget(scratchInput);
      // Fresh session in scratch mode — detach any stale page-side state.
      DLP.bus.emit(DLP.EVENTS.SESSION_CLEARED);
      DLP.bus.emit(DLP.EVENTS.TARGET_ATTACHED, scratchInput);
      const text = scratchInput ? scratchInput.value : "";
      DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, text);
    } else {
      if (DLP.dom && DLP.dom.clearOverrideTarget) DLP.dom.clearOverrideTarget();
      DLP.bus.emit(DLP.EVENTS.SESSION_CLEARED);
      const pageTarget = DLP.dom && DLP.dom.findTarget && DLP.dom.findTarget();
      DLP.bus.emit(DLP.EVENTS.TARGET_ATTACHED, pageTarget || null);
      if (pageTarget) {
        DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, DLP.dom.getText(pageTarget));
      }
    }
  }

  async function onPaste() {
    try {
      const txt = await navigator.clipboard.readText();
      if (!scratchInput) return;
      scratchInput.focus();
      scratchInput.value = txt;
      DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, scratchInput.value);
      DLP.bus.emit(DLP.EVENTS.TOAST, { kind: "applied", message: DLP.UI_COPY.toastPasted });
      // Auto-analyze on paste, regardless of mode, so user immediately sees findings.
      DLP.bus.emit(DLP.EVENTS.ANALYZE_NOW);
    } catch (e) {
      console.warn("[DLP scratch] paste failed:", e && e.message);
      DLP.bus.emit(DLP.EVENTS.TOAST, { kind: "reverted", message: DLP.UI_COPY.toastPasteFailed });
    }
  }

  async function onCopy() {
    try {
      const txt = scratchInput ? scratchInput.value : "";
      if (!txt) return;
      await navigator.clipboard.writeText(txt);
      DLP.bus.emit(DLP.EVENTS.TOAST, { kind: "applied", message: DLP.UI_COPY.toastCopied });
    } catch (e) {
      console.warn("[DLP scratch] copy failed:", e && e.message);
      DLP.bus.emit(DLP.EVENTS.TOAST, { kind: "reverted", message: DLP.UI_COPY.toastCopyFailed });
    }
  }

  function onScratchClear() {
    if (!scratchInput || !scratchInput.value) return;
    if (!window.confirm(DLP.UI_COPY.confirmScratchClear)) return;
    scratchInput.value = "";
    DLP.bus.emit(DLP.EVENTS.SESSION_CLEARED);
    DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, "");
  }

  function onScratchInput() {
    if (mode !== "scratch" || !scratchInput) return;
    DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, scratchInput.value);
  }

  function wireScratchpad() {
    if (siteModeBtn) siteModeBtn.addEventListener("click", () => setMode("site"));
    if (scratchModeBtn) scratchModeBtn.addEventListener("click", () => setMode("scratch"));
    if (scratchPasteBtn) scratchPasteBtn.addEventListener("click", onPaste);
    if (scratchCopyBtn) scratchCopyBtn.addEventListener("click", onCopy);
    if (scratchClearBtn) scratchClearBtn.addEventListener("click", onScratchClear);
    if (scratchInput) {
      scratchInput.addEventListener("input", onScratchInput);
      scratchInput.addEventListener("keyup", onScratchInput);
      // Prevent the page-wide Alt+A / Alt+F / Esc capture from swallowing
      // normal editing while the user types in the scratchpad.
      scratchInput.addEventListener("keydown", (e) => e.stopPropagation());
    }
  }

  function buildToastHost() {
    if (toastHost) return;
    toastHost = document.createElement("div");
    toastHost.className = "dlp-toast-host";
    document.body.appendChild(toastHost);
  }

  function showToast({ kind, message }) {
    if (!toastHost) return;
    const el = document.createElement("div");
    el.className = "dlp-toast dlp-toast-" + kind;
    el.textContent = message;
    toastHost.appendChild(el);
    requestAnimationFrame(() => el.classList.add("dlp-toast-visible"));
    setTimeout(() => {
      el.classList.remove("dlp-toast-visible");
      setTimeout(() => el.remove(), 300);
    }, 2200);
  }

  function installKeyboardShortcuts() {
    document.addEventListener("keydown", (e) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === "a" || e.key === "A") {
          e.preventDefault();
          DLP.bus.emit(DLP.EVENTS.ANALYZE_NOW);
        } else if (e.key === "f" || e.key === "F") {
          e.preventDefault();
          DLP.bus.emit(DLP.EVENTS.FIX_ALL);
        }
      }
      if (e.key === "Escape" && !cardHidden) {
        hideCard();
      }
    });
  }

  function buildReopenPill() {
    if (reopenPill) return;
    reopenPill = document.createElement("button");
    reopenPill.type = "button";
    reopenPill.className = "dlp-reopen-pill";
    reopenPill.textContent = DLP.UI_COPY.reopenBtn;
    reopenPill.title = DLP.UI_COPY.reopenTitle;
    reopenPill.addEventListener("click", showCard);
    document.body.appendChild(reopenPill);
    reopenPill.style.display = "none";
  }

  async function hideCard() {
    cardHidden = true;
    if (card) card.classList.add("dlp-card-exit");
    if (reopenPill) reopenPill.style.display = "";
    try {
      await chrome.storage.local.set({ [DLP.CARD_HIDDEN_KEY]: true });
    } catch {}
  }

  async function showCard() {
    cardHidden = false;
    if (card) {
      card.classList.remove("dlp-card-exit");
      card.style.display = "";
    }
    if (reopenPill) reopenPill.style.display = "none";
    try {
      await chrome.storage.local.set({ [DLP.CARD_HIDDEN_KEY]: false });
    } catch {}
  }

  function applyModeVisibility() {
    if (!analyzeBtn) return;
    const showAnalyze = analyzeMode !== DLP.ANALYZE_MODES.REALTIME;
    analyzeBtn.style.display = showAnalyze ? "" : "none";
  }

  function persistPosition(left, top) {
    try {
      chrome.storage.local.set({ [DLP.CARD_POS_KEY]: { left, top } });
    } catch {}
  }

  async function loadPersistedPosition() {
    try {
      const res = await chrome.storage.local.get([DLP.CARD_POS_KEY]);
      const pos = res[DLP.CARD_POS_KEY];
      if (pos && typeof pos.left === "number" && typeof pos.top === "number") {
        card.style.left = pos.left + "px";
        card.style.top = pos.top + "px";
        card.style.right = "auto";
        card.style.bottom = "auto";
      }
    } catch {}
  }

  function makeDraggable(el, handle) {
    let dx = 0, dy = 0, startX = 0, startY = 0, dragging = false;
    handle.addEventListener("mousedown", (e) => {
      if (e.target.closest(".dlp-card-close")) return;
      dragging = true;
      startX = e.clientX;
      startY = e.clientY;
      const rect = el.getBoundingClientRect();
      dx = rect.left;
      dy = rect.top;
      e.preventDefault();
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const newLeft = dx + (e.clientX - startX);
      const newTop = dy + (e.clientY - startY);
      el.style.left = newLeft + "px";
      el.style.top = newTop + "px";
      el.style.right = "auto";
      el.style.bottom = "auto";
    });
    window.addEventListener("mouseup", () => {
      if (dragging) {
        dragging = false;
        persistPosition(parseFloat(el.style.left), parseFloat(el.style.top));
      }
    });
  }

  function positionNearTarget(target) {
    if (!card) return;
    // Don't override if user has already dragged the card to a custom position
    if (card.style.left && card.style.left !== "auto") return;
    if (!target) {
      card.style.right = "16px";
      card.style.bottom = "16px";
      card.style.top = "auto";
      card.style.left = "auto";
      return;
    }
    const rect = target.getBoundingClientRect();
    const cardWidth = 320;
    let left = rect.right + 12;
    if (left + cardWidth > window.innerWidth - 8) {
      left = Math.max(8, rect.left - cardWidth - 12);
    }
    card.style.left = left + "px";
    card.style.top = Math.max(8, rect.top) + "px";
    card.style.right = "auto";
    card.style.bottom = "auto";
  }

  function severityClass(sev) {
    const s = (sev || "").toUpperCase();
    if (s === "CRITICAL") return "dlp-sev-critical";
    if (s === "HIGH") return "dlp-sev-high";
    if (s === "MEDIUM") return "dlp-sev-medium";
    if (s === "LOW") return "dlp-sev-low";
    if (s === "APPLIED") return "dlp-sev-applied";
    return "";
  }

  function severityLabel(sev) {
    const s = (sev || "").toUpperCase();
    return (DLP.UI_COPY.severityLabels || {})[s] || (sev || "").toLowerCase();
  }

  function updateHeaderCount() {
    if (!headerCount) return;
    const total = lastFindings.filter((f) => f.severity !== "applied").length;
    if (total === 0) {
      headerCount.hidden = true;
      return;
    }
    const counts = {};
    for (const f of lastFindings) {
      if (f.severity === "applied") continue;
      counts[f.severity] = (counts[f.severity] || 0) + 1;
    }
    const parts = (DLP.SEVERITY_ORDER || ["CRITICAL", "HIGH", "MEDIUM", "LOW"])
      .filter((s) => counts[s])
      .map((s) => `<span class="dlp-count-${s.toLowerCase()}">${counts[s]}</span>`)
      .join("");
    headerCount.innerHTML = parts || String(total);
    headerCount.hidden = false;
  }

  function setAnalyzing(on) {
    analyzing = on;
    if (!analyzingDots) return;
    analyzingDots.hidden = !on;
    if (stateBadge) {
      stateBadge.textContent = on ? DLP.UI_COPY.analyzing : "ready";
    }
  }

  function render() {
    if (!body) return;
    const hasAny = lastFindings.length > 0;
    if (!hasAny) {
      body.innerHTML = `
        <div class="dlp-card-empty">
          <div class="dlp-empty-icon">✓</div>
          <div>${DLP.UI_COPY.empty}</div>
          <div class="dlp-empty-hint">${DLP.UI_COPY.emptyHint || ""}</div>
        </div>`;
      if (fixAllBtn) fixAllBtn.disabled = true;
      updateHeaderCount();
      return;
    }
    const rows = lastFindings.map((f, i) => renderRow(f, appliedIds.has(f.finding_id), i));
    body.innerHTML = rows.join("");
    const pending = lastFindings.some((f) => !appliedIds.has(f.finding_id) && f.severity !== "applied");
    if (fixAllBtn) fixAllBtn.disabled = !pending;
    updateHeaderCount();
    for (const row of body.querySelectorAll(".dlp-card-row")) {
      row.addEventListener("click", (e) => {
        if (e.target.closest(".dlp-allow-btn")) return;
        const id = row.dataset.findingId;
        const finding = lastFindings.find((f) => f.finding_id === id);
        if (finding) DLP.bus.emit(DLP.EVENTS.SPAN_CLICK, finding);
      });
    }
    for (const btn of body.querySelectorAll(".dlp-allow-btn")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const text = btn.dataset.allow;
        if (text && DLP.liveAnalyzer) DLP.liveAnalyzer.addToAllowlist(text);
      });
    }
  }

  function renderRow(f, isApplied, index) {
    const snippet = (f.matched_text || currentText.slice(f.start, f.end) || "").slice(0, 80);
    const sev = isApplied ? "APPLIED" : (f.severity || "").toUpperCase();
    const sevCls = severityClass(sev);
    const baseCls = isApplied ? "dlp-card-row dlp-row-applied" : "dlp-card-row";
    const hint = isApplied
      ? `<span class="dlp-row-hint">${DLP.UI_COPY.revertHint}</span>`
      : "";
    const allowBtn = !isApplied
      ? `<button class="dlp-allow-btn" data-allow="${escapeHTML(f.matched_text || snippet)}" title="${DLP.UI_COPY.allowBtn || "Always allow"}" type="button">✕ ignore</button>`
      : "";
    const detector = f.detector ? `<span class="dlp-row-detector">${escapeHTML(f.detector)}</span>` : "";
    const style = `animation-delay:${index * 40}ms`;
    return `
      <div class="${baseCls} ${sevCls}" data-finding-id="${f.finding_id}" style="${style}" title="${escapeHTML(f.detector || "")}">
        <div class="dlp-card-row-top">
          <span class="dlp-card-label">${escapeHTML(f.label)}</span>
          <span class="dlp-card-severity ${sevCls}">${severityLabel(sev)}</span>
          ${hint}
          ${allowBtn}
        </div>
        <div class="dlp-card-original">${escapeHTML(snippet)}</div>
        ${detector}
      </div>
    `;
  }

  function escapeHTML(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function setState(state) {
    if (!stateBadge || analyzing) return;
    if (state === "offline") {
      stateBadge.textContent = DLP.UI_COPY.offlineBadge;
      stateBadge.classList.add("dlp-state-offline");
      stateBadge.classList.remove("dlp-state-degraded");
    } else if (state === "degraded") {
      stateBadge.textContent = "degraded";
      stateBadge.classList.remove("dlp-state-offline");
      stateBadge.classList.add("dlp-state-degraded");
    } else {
      stateBadge.textContent = "ready";
      stateBadge.classList.remove("dlp-state-offline", "dlp-state-degraded");
    }
  }

  async function loadHiddenState() {
    try {
      const res = await chrome.storage.local.get([DLP.CARD_HIDDEN_KEY]);
      if (res[DLP.CARD_HIDDEN_KEY]) hideCard();
    } catch {}
  }

  function watchHiddenState() {
    try {
      chrome.storage.onChanged.addListener((changes, area) => {
        if (area !== "local") return;
        if (!changes[DLP.CARD_HIDDEN_KEY]) return;
        const wantHidden = !!changes[DLP.CARD_HIDDEN_KEY].newValue;
        if (wantHidden && !cardHidden) {
          cardHidden = true;
          if (card) card.classList.add("dlp-card-exit");
          if (reopenPill) reopenPill.style.display = "";
        } else if (!wantHidden && cardHidden) {
          cardHidden = false;
          if (card) {
            card.classList.remove("dlp-card-exit");
            card.style.display = "";
          }
          if (reopenPill) reopenPill.style.display = "none";
        }
      });
    } catch {}
  }

  function init() {
    buildCard();
    buildReopenPill();
    loadHiddenState();
    watchHiddenState();

    DLP.bus.on(DLP.EVENTS.TARGET_ATTACHED, (target) => {
      if (!cardHidden) positionNearTarget(target);
    });
    DLP.bus.on(DLP.EVENTS.FINDINGS_UPDATED, ({ findings, text }) => {
      lastFindings = findings || [];
      currentText = text || "";
      const present = new Set(lastFindings.map((f) => f.finding_id));
      for (const id of Array.from(appliedIds)) {
        if (!present.has(id)) appliedIds.delete(id);
      }
      render();
    });
    DLP.bus.on(DLP.EVENTS.REPLACEMENT_APPLIED, ({ finding_id }) => {
      appliedIds.add(finding_id);
      render();
    });
    DLP.bus.on(DLP.EVENTS.REPLACEMENT_REVERTED, ({ finding_id }) => {
      appliedIds.delete(finding_id);
      render();
    });
    DLP.bus.on(DLP.EVENTS.TEXT_CHANGED, (text) => { currentText = text; });
    DLP.bus.on(DLP.EVENTS.SERVICE_STATE, setState);
    DLP.bus.on(DLP.EVENTS.SETTINGS_CHANGED, (s) => {
      if (s && s.analyzeMode) analyzeMode = s.analyzeMode;
      applyModeVisibility();
    });
    DLP.bus.on(DLP.EVENTS.SESSION_CLEARED, () => {
      lastFindings = [];
      currentText = "";
      appliedIds.clear();
      render();
    });
    DLP.bus.on(DLP.EVENTS.ANALYZE_STARTED, () => setAnalyzing(true));
    DLP.bus.on(DLP.EVENTS.ANALYZE_FINISHED, () => setAnalyzing(false));
    DLP.bus.on(DLP.EVENTS.REFORMULATE_STARTED, () => {
      if (reformulateBtn) {
        reformulateBtn.disabled = true;
        reformulateBtn.classList.add("dlp-btn-busy");
        const label = reformulateBtn.querySelector(".dlp-reformulate-label");
        if (label) label.textContent = DLP.UI_COPY.reformulating;
      }
    });
    DLP.bus.on(DLP.EVENTS.REFORMULATE_FINISHED, () => {
      if (reformulateBtn) {
        reformulateBtn.disabled = false;
        reformulateBtn.classList.remove("dlp-btn-busy");
        const label = reformulateBtn.querySelector(".dlp-reformulate-label");
        if (label) label.textContent = DLP.UI_COPY.reformulateBtn;
      }
    });
    DLP.bus.on(DLP.EVENTS.TOAST, showToast);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
