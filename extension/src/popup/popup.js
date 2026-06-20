// Popup controller.
const DLP = window.__DLP__;

const stateEl      = document.getElementById("service-state");
const dotEl        = document.getElementById("service-dot");
const tokenInput   = document.getElementById("token-input");
const tokenSave    = document.getElementById("token-save");
const historyList  = document.getElementById("history-list");
const historyClear = document.getElementById("history-clear");
const modeEl       = document.getElementById("analyze-mode");
const fixModeEl    = document.getElementById("fix-mode");
const showCardBtn  = document.getElementById("show-card");
const minSevEl     = document.getElementById("min-severity");
const siteEnabledEl  = document.getElementById("site-enabled");
const siteHostnameEl = document.getElementById("site-hostname");
const siteHintEl     = document.getElementById("site-disabled-hint");
const allowlistList  = document.getElementById("allowlist-list");
const allowlistClear = document.getElementById("allowlist-clear");

// Detail modal
const hdModal        = document.getElementById("hd-modal");
const hdMeta         = document.getElementById("hd-modal-meta");
const hdAnnotated    = document.getElementById("hd-annotated");
const hdReplacements = document.getElementById("hd-replacements");
const hdCount        = document.getElementById("hd-count");
const hdRaw          = document.getElementById("hd-raw");
const hdPrev         = document.getElementById("hd-prev");
const hdNext         = document.getElementById("hd-next");
const hdPosition     = document.getElementById("hd-position");
const hdClose        = document.getElementById("hd-close");
const hdDelete       = document.getElementById("hd-delete");
const hdTabs         = document.querySelectorAll(".hd-tab");

let currentHostname = "";
let cachedHistory = []; // newest-first (same order as rendered list)
let currentHdIndex = -1;
let currentRawTab  = "original";

function setState(label) {
  stateEl.className = "popup-state " + label;
  stateEl.textContent = label;
  dotEl.className = "popup-dot " + label;
}

async function loadToken() {
  const res = await chrome.storage.local.get([DLP.TOKEN_KEY]);
  tokenInput.value = res[DLP.TOKEN_KEY] || DLP.DEFAULT_TOKEN;
}

async function loadAnalyzeMode() {
  const res = await chrome.storage.local.get([DLP.ANALYZE_MODE_KEY, DLP.AUTO_ANALYZE_KEY]);
  let mode = res[DLP.ANALYZE_MODE_KEY];
  if (!mode) {
    mode = res[DLP.AUTO_ANALYZE_KEY] ? DLP.ANALYZE_MODES.REALTIME : DLP.ANALYZE_MODE_DEFAULT;
  }
  const valid = Object.values(DLP.ANALYZE_MODES);
  modeEl.value = valid.includes(mode) ? mode : DLP.ANALYZE_MODE_DEFAULT;
}

async function saveAnalyzeMode() {
  await chrome.storage.local.set({ [DLP.ANALYZE_MODE_KEY]: modeEl.value });
}

async function loadFixMode() {
  const res = await chrome.storage.local.get([DLP.FIX_MODE_KEY]);
  const valid = Object.values(DLP.FIX_MODES);
  const m = res[DLP.FIX_MODE_KEY];
  fixModeEl.value = valid.includes(m) ? m : DLP.FIX_MODE_DEFAULT;
}

async function saveFixMode() {
  await chrome.storage.local.set({ [DLP.FIX_MODE_KEY]: fixModeEl.value });
}

async function saveToken() {
  await chrome.storage.local.set({ [DLP.TOKEN_KEY]: tokenInput.value });
  tokenSave.textContent = "Saved ✓";
  tokenSave.style.background = "#15703f";
  setTimeout(() => {
    tokenSave.textContent = "Save";
    tokenSave.style.background = "";
  }, 1400);
  probeHealth();
}

async function probeHealth() {
  try {
    const token = tokenInput.value || DLP.DEFAULT_TOKEN;
    const res = await fetch(DLP.ENDPOINT_HEALTH, {
      headers: { [DLP.AUTH_HEADER]: token },
    });
    if (!res.ok) throw new Error("status " + res.status);
    const body = await res.json();
    if (body.service_state === "READY") setState("ready");
    else setState("degraded");
  } catch {
    setState("offline");
  }
}

function escapeHTML(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function fmtTime(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  return d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}

async function renderHistory() {
  const res = await chrome.storage.local.get([DLP.HISTORY_KEY]);
  const entries = (res[DLP.HISTORY_KEY] || []).slice().reverse();
  cachedHistory = entries;
  if (entries.length === 0) {
    historyList.innerHTML = '<p class="history-empty">No prompts reviewed yet.</p>';
    return;
  }
  const html = entries.map((e, i) => {
    const changes = (e.replacements || []).map((r) => `
      <div class="history-change">
        <span class="label">${escapeHTML(r.label)}</span>
        <span class="from">${escapeHTML(r.from)}</span>
        <span class="arrow">→</span>
        <span class="to">${escapeHTML(r.to)}</span>
      </div>`).join("");
    const ts = e.submitted_at || e.updated_at || e.created_at;
    const count = (e.replacements || []).length;
    const id = escapeHTML(e.id || "");
    return `
      <div class="history-entry" data-index="${i}" data-id="${id}" title="Click to open full review">
        <button class="history-delete" data-id="${id}" title="Delete this entry" aria-label="Delete this entry">×</button>
        <div class="history-meta">
          <span class="history-site">${escapeHTML(e.site || "")}</span>
          <span>${fmtTime(ts)}</span>
          <span>${count} replacement${count !== 1 ? "s" : ""}</span>
        </div>
        <div class="history-prompt original" title="Original">${escapeHTML(e.original_prompt || "")}</div>
        <div class="history-prompt current"  title="Sent">${escapeHTML(e.current_prompt || "")}</div>
        <div class="history-changes">${changes}</div>
      </div>`;
  }).join("");
  historyList.innerHTML = html;

  for (const entry of historyList.querySelectorAll(".history-entry")) {
    entry.addEventListener("click", (ev) => {
      if (ev.target.closest(".history-delete")) return;
      const idx = parseInt(entry.dataset.index, 10);
      openDetailModal(idx);
    });
  }
  for (const btn of historyList.querySelectorAll(".history-delete")) {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const id = btn.dataset.id;
      if (!id) return;
      if (!window.confirm("Delete this history entry? This cannot be undone.")) return;
      deleteHistoryEntry(id);
    });
  }
}

async function deleteHistoryEntry(id) {
  const res = await chrome.storage.local.get([DLP.HISTORY_KEY]);
  const entries = res[DLP.HISTORY_KEY] || [];
  const next = entries.filter((e) => e.id !== id);
  if (next.length === entries.length) return;
  await chrome.storage.local.set({ [DLP.HISTORY_KEY]: next });
  // If the detail modal is open on the deleted entry, close or navigate.
  if (!hdModal.hidden && currentHdIndex >= 0) {
    const currentEntry = cachedHistory[currentHdIndex];
    if (currentEntry && currentEntry.id === id) {
      closeDetailModal();
    }
  }
  renderHistory();
}

// ── Detail modal ────────────────────────────────────────────────────────────

function buildAnnotatedHTML(original, replacements) {
  const text = String(original || "");
  if (!text) return '<span class="hd-empty">Original prompt is empty.</span>';
  const reps = (replacements || []).slice();
  // Locate first non-overlapping occurrence of each "from" in the original text.
  // Pass over the text left-to-right, consuming each replacement greedily.
  const spans = [];
  let cursor = 0;
  // To allow duplicates, track per-"from" next-search-start.
  const nextStart = new Map();
  for (const r of reps) {
    const needle = String(r.from || "");
    if (!needle) continue;
    const from = nextStart.get(needle) ?? 0;
    const idx = text.indexOf(needle, from);
    if (idx === -1) continue;
    spans.push({ start: idx, end: idx + needle.length, from: needle, to: r.to || "", label: r.label || "" });
    nextStart.set(needle, idx + needle.length);
  }
  spans.sort((a, b) => a.start - b.start);
  // Resolve overlaps: keep earliest, drop later overlapping ones.
  const clean = [];
  let lastEnd = -1;
  for (const s of spans) {
    if (s.start < lastEnd) continue;
    clean.push(s);
    lastEnd = s.end;
  }
  let out = "";
  let pos = 0;
  for (const s of clean) {
    out += escapeHTML(text.slice(pos, s.start));
    out += `<span class="hd-rep">` +
           `<span class="hd-rep-from">${escapeHTML(s.from)}</span>` +
           `<span class="hd-rep-to">${escapeHTML(s.to)}</span>` +
           `<span class="hd-rep-label">${escapeHTML(s.label)}</span>` +
           `</span>`;
    pos = s.end;
  }
  out += escapeHTML(text.slice(pos));
  return out || '<span class="hd-empty">Nothing to display.</span>';
}

function buildReplacementsListHTML(replacements) {
  const reps = replacements || [];
  if (reps.length === 0) {
    return '<p class="hd-empty">No replacements were made in this prompt.</p>';
  }
  return reps.map((r) => `
    <div class="hd-rep-row">
      <span class="hd-rl-label" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span>
      <span class="hd-rl-from">${escapeHTML(r.from)}</span>
      <span class="hd-rl-arrow">→</span>
      <span class="hd-rl-to">${escapeHTML(r.to)}</span>
    </div>
  `).join("");
}

function renderDetail(idx) {
  const entry = cachedHistory[idx];
  if (!entry) return;
  currentHdIndex = idx;
  const ts = entry.submitted_at || entry.updated_at || entry.created_at;
  const count = (entry.replacements || []).length;
  hdMeta.textContent = `${entry.site || "—"} · ${fmtTime(ts)} · ${count} replacement${count !== 1 ? "s" : ""}`;
  hdAnnotated.innerHTML = buildAnnotatedHTML(entry.original_prompt, entry.replacements);
  hdReplacements.innerHTML = buildReplacementsListHTML(entry.replacements);
  hdCount.textContent = String(count);
  hdPosition.textContent = `${idx + 1} / ${cachedHistory.length}`;
  // Newest is index 0; Prev goes back in time (higher index), Next goes forward (lower index).
  hdNext.disabled = idx === 0;
  hdPrev.disabled = idx >= cachedHistory.length - 1;
  renderRawTab();
}

function renderRawTab() {
  const entry = cachedHistory[currentHdIndex];
  if (!entry) return;
  hdRaw.textContent = currentRawTab === "sent"
    ? (entry.current_prompt || "")
    : (entry.original_prompt || "");
  for (const t of hdTabs) {
    t.classList.toggle("hd-tab-active", t.dataset.tab === currentRawTab);
  }
}

function openDetailModal(idx) {
  if (!cachedHistory[idx]) return;
  renderDetail(idx);
  hdModal.hidden = false;
  document.body.classList.add("hd-modal-open");
}

function closeDetailModal() {
  hdModal.hidden = true;
  document.body.classList.remove("hd-modal-open");
  currentHdIndex = -1;
}

async function loadMinSeverity() {
  const res = await chrome.storage.local.get([DLP.MIN_SEVERITY_KEY]);
  const val = res[DLP.MIN_SEVERITY_KEY] || DLP.MIN_SEVERITY_DEFAULT;
  const valid = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
  minSevEl.value = valid.includes(val.toUpperCase()) ? val.toUpperCase() : "LOW";
}

async function saveMinSeverity() {
  await chrome.storage.local.set({ [DLP.MIN_SEVERITY_KEY]: minSevEl.value });
}

async function loadSiteToggle() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const tab = tabs[0];
  if (!tab || !tab.url) return;
  try {
    currentHostname = new URL(tab.url).hostname;
  } catch { return; }
  siteHostnameEl.textContent = currentHostname;
  const res = await chrome.storage.local.get([DLP.SITE_PROFILES_KEY]);
  const profiles = res[DLP.SITE_PROFILES_KEY] || {};
  const profile = profiles[currentHostname] || {};
  siteEnabledEl.checked = profile.enabled !== false;
  siteHintEl.hidden = siteEnabledEl.checked;
}

async function saveSiteToggle() {
  if (!currentHostname) return;
  const res = await chrome.storage.local.get([DLP.SITE_PROFILES_KEY]);
  const profiles = res[DLP.SITE_PROFILES_KEY] || {};
  profiles[currentHostname] = { ...(profiles[currentHostname] || {}), enabled: siteEnabledEl.checked };
  await chrome.storage.local.set({ [DLP.SITE_PROFILES_KEY]: profiles });
  siteHintEl.hidden = siteEnabledEl.checked;
}

async function renderAllowlist() {
  const res = await chrome.storage.local.get([DLP.ALLOWLIST_KEY]);
  const entries = res[DLP.ALLOWLIST_KEY] || [];
  if (entries.length === 0) {
    allowlistList.innerHTML = '<p class="history-empty">Nothing ignored yet.</p>';
    return;
  }
  allowlistList.innerHTML = entries.map((text, i) => `
    <div class="allowlist-entry">
      <span class="allowlist-text" title="${escapeHTML(text)}">${escapeHTML(text)}</span>
      <button class="allowlist-remove" data-index="${i}" title="Remove">×</button>
    </div>
  `).join("");
  for (const btn of allowlistList.querySelectorAll(".allowlist-remove")) {
    btn.addEventListener("click", async () => {
      const res2 = await chrome.storage.local.get([DLP.ALLOWLIST_KEY]);
      const arr = res2[DLP.ALLOWLIST_KEY] || [];
      arr.splice(parseInt(btn.dataset.index, 10), 1);
      await chrome.storage.local.set({ [DLP.ALLOWLIST_KEY]: arr });
      renderAllowlist();
    });
  }
}

// ── Events ──────────────────────────────────────────────────────────────────

tokenSave.addEventListener("click", saveToken);
tokenInput.addEventListener("keydown", (e) => { if (e.key === "Enter") saveToken(); });

historyClear.addEventListener("click", async () => {
  await chrome.storage.local.set({ [DLP.HISTORY_KEY]: [] });
  renderHistory();
});

modeEl.addEventListener("change", saveAnalyzeMode);
fixModeEl.addEventListener("change", saveFixMode);
minSevEl.addEventListener("change", saveMinSeverity);
siteEnabledEl.addEventListener("change", saveSiteToggle);

allowlistClear.addEventListener("click", async () => {
  await chrome.storage.local.set({ [DLP.ALLOWLIST_KEY]: [] });
  renderAllowlist();
});

// Detail modal navigation
if (hdClose) hdClose.addEventListener("click", closeDetailModal);
if (hdDelete) {
  hdDelete.addEventListener("click", () => {
    const entry = cachedHistory[currentHdIndex];
    if (!entry || !entry.id) return;
    if (!window.confirm("Delete this history entry? This cannot be undone.")) return;
    deleteHistoryEntry(entry.id);
  });
}
if (hdPrev) {
  hdPrev.addEventListener("click", () => {
    if (currentHdIndex < cachedHistory.length - 1) renderDetail(currentHdIndex + 1);
  });
}
if (hdNext) {
  hdNext.addEventListener("click", () => {
    if (currentHdIndex > 0) renderDetail(currentHdIndex - 1);
  });
}
document.addEventListener("keydown", (e) => {
  if (!hdModal || hdModal.hidden) return;
  if (e.key === "Escape") { closeDetailModal(); return; }
  if (e.key === "ArrowLeft"  && hdPrev && !hdPrev.disabled) renderDetail(currentHdIndex + 1);
  if (e.key === "ArrowRight" && hdNext && !hdNext.disabled) renderDetail(currentHdIndex - 1);
});
if (hdTabs) {
  for (const t of hdTabs) {
    t.addEventListener("click", () => {
      currentRawTab = t.dataset.tab;
      renderRawTab();
    });
  }
}

if (showCardBtn) showCardBtn.addEventListener("click", async () => {
  await chrome.storage.local.set({ [DLP.CARD_HIDDEN_KEY]: false });
  showCardBtn.textContent = "Shown ✓";
  showCardBtn.style.background = "#15703f";
  setTimeout(() => {
    showCardBtn.textContent = "Show on page";
    showCardBtn.style.background = "";
  }, 1400);

  // Also re-enable site if it was paused
  chrome.storage.local.get([DLP.ALLOWLIST_KEY], (res) => renderAllowlist());
});

// ── Init ────────────────────────────────────────────────────────────────────

loadToken();
loadAnalyzeMode();
loadFixMode();
loadMinSeverity();
loadSiteToggle();
probeHealth();
renderHistory();
renderAllowlist();

// Auto-refresh health every 15 s while popup is open.
const healthInterval = setInterval(probeHealth, 15_000);
window.addEventListener("unload", () => clearInterval(healthInterval));

// Live-refresh history and allowlist if they change while the popup is open
// (e.g. a submission happens on another tab, or the content script just wrote
// a new entry right after the popup opened).
try {
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes[DLP.HISTORY_KEY]) renderHistory();
    if (changes[DLP.ALLOWLIST_KEY]) renderAllowlist();
  });
} catch (_) {}
