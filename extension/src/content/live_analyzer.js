// Debounced live analysis + click-to-replace wiring.
//
// History behaviour (ARCH-MST-020): nothing is written to history while the
// user is editing. We keep an in-memory "session" (the original text captured
// on the first replacement + the map of currently-applied swaps). When the
// interceptor announces a prompt submit we flush one entry — or nothing if no
// replacement was applied — then clear the card.
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});

  let token = DLP.DEFAULT_TOKEN;
  let analyzeMode = DLP.ANALYZE_MODE_DEFAULT;
  let fixMode = DLP.FIX_MODE_DEFAULT;
  let autoFixInFlight = false;

  // Allowlist: set of exact matched_text values the user wants to permanently skip
  let allowlist = new Set();
  // Min severity rank for client-side filter (0=LOW, 1=MEDIUM, 2=HIGH, 3=CRITICAL)
  let minSeverityRank = 0;
  // Current site enabled state (true = active, false = paused for this hostname)
  let siteEnabled = true;

  function resolveFixMode(raw) {
    if (raw && Object.values(DLP.FIX_MODES).includes(raw)) return raw;
    return DLP.FIX_MODE_DEFAULT;
  }

  function resolveMode(raw, legacy) {
    if (raw && Object.values(DLP.ANALYZE_MODES).includes(raw)) return raw;
    if (legacy === true) return DLP.ANALYZE_MODES.REALTIME;
    return DLP.ANALYZE_MODE_DEFAULT;
  }

  function loadSiteProfile(res) {
    const profiles = res[DLP.SITE_PROFILES_KEY] || {};
    const profile = profiles[location.hostname] || {};
    siteEnabled = profile.enabled !== false; // default true
    if (profile.analyzeMode) analyzeMode = resolveMode(profile.analyzeMode);
    if (profile.fixMode) fixMode = resolveFixMode(profile.fixMode);
  }

  chrome.storage.local.get(
    [
      DLP.TOKEN_KEY, DLP.ANALYZE_MODE_KEY, DLP.AUTO_ANALYZE_KEY, DLP.FIX_MODE_KEY,
      DLP.ALLOWLIST_KEY, DLP.MIN_SEVERITY_KEY, DLP.SITE_PROFILES_KEY,
    ],
    (res) => {
      if (res[DLP.TOKEN_KEY]) token = res[DLP.TOKEN_KEY];
      analyzeMode = resolveMode(res[DLP.ANALYZE_MODE_KEY], res[DLP.AUTO_ANALYZE_KEY]);
      fixMode = resolveFixMode(res[DLP.FIX_MODE_KEY]);
      allowlist = new Set(res[DLP.ALLOWLIST_KEY] || []);
      const rank = DLP.SEVERITY_RANK || {};
      minSeverityRank = rank[(res[DLP.MIN_SEVERITY_KEY] || DLP.MIN_SEVERITY_DEFAULT).toUpperCase()] ?? 0;
      loadSiteProfile(res);
      DLP.bus.emit(DLP.EVENTS.SETTINGS_CHANGED, { analyzeMode, fixMode, siteEnabled });
    },
  );

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes[DLP.TOKEN_KEY]) token = changes[DLP.TOKEN_KEY].newValue || token;
    if (changes[DLP.ANALYZE_MODE_KEY]) {
      analyzeMode = resolveMode(changes[DLP.ANALYZE_MODE_KEY].newValue);
      DLP.bus.emit(DLP.EVENTS.SETTINGS_CHANGED, { analyzeMode, fixMode, siteEnabled });
    } else if (changes[DLP.AUTO_ANALYZE_KEY]) {
      analyzeMode = resolveMode(undefined, changes[DLP.AUTO_ANALYZE_KEY].newValue);
      DLP.bus.emit(DLP.EVENTS.SETTINGS_CHANGED, { analyzeMode, fixMode, siteEnabled });
    }
    if (changes[DLP.FIX_MODE_KEY]) {
      fixMode = resolveFixMode(changes[DLP.FIX_MODE_KEY].newValue);
      DLP.bus.emit(DLP.EVENTS.SETTINGS_CHANGED, { analyzeMode, fixMode, siteEnabled });
    }
    if (changes[DLP.ALLOWLIST_KEY]) {
      allowlist = new Set(changes[DLP.ALLOWLIST_KEY].newValue || []);
    }
    if (changes[DLP.MIN_SEVERITY_KEY]) {
      const rank = DLP.SEVERITY_RANK || {};
      minSeverityRank = rank[(changes[DLP.MIN_SEVERITY_KEY].newValue || DLP.MIN_SEVERITY_DEFAULT).toUpperCase()] ?? 0;
    }
    if (changes[DLP.SITE_PROFILES_KEY]) {
      chrome.storage.local.get([DLP.SITE_PROFILES_KEY], (res) => {
        loadSiteProfile(res);
        DLP.bus.emit(DLP.EVENTS.SETTINGS_CHANGED, { analyzeMode, fixMode, siteEnabled });
      });
    }
  });

  let debounceTimer = null;
  let currentText = "";
  let currentFindings = [];
  const abortControllers = new Set();
  // finding_id -> { original, synthetic, start, end, label, applied_at }
  const applied = new Map();
  // Original text snippets the user explicitly reverted this session. Once
  // dismissed, we don't re-flag them and auto-fix stays off them — otherwise
  // clicking revert in auto mode would be instantly undone on the next cycle.
  // Flushed at submit, same lifetime as `applied`.
  const dismissed = new Set();
  // Text as it was BEFORE the first replacement of this session (or null
  // when no replacement has happened yet). Submitted as `original_prompt`.
  let sessionOriginalText = null;
  // True when the user triggered a full /reformulate during this session —
  // history should record the submission even if no per-span /replace ran.
  let sessionReformulated = false;

  function headers() {
    const h = { "Content-Type": "application/json" };
    h[DLP.AUTH_HEADER] = token;
    return h;
  }

  async function callAnalyze(text) {
    const ctrl = new AbortController();
    abortControllers.add(ctrl);
    try {
      const res = await fetch(DLP.ENDPOINT_ANALYZE, {
        method: "POST",
        headers: headers(),
        signal: ctrl.signal,
        body: JSON.stringify({
          source: { site: location.hostname, page_url: location.href },
          prompt_text: text,
        }),
      });
      if (!res.ok) throw new Error("analyze " + res.status);
      return await res.json();
    } finally {
      abortControllers.delete(ctrl);
    }
  }

  async function callReplace(text, findings) {
    const res = await fetch(DLP.ENDPOINT_REPLACE, {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({ prompt_text: text, findings }),
    });
    if (!res.ok) throw new Error("replace " + res.status);
    return await res.json();
  }

  async function callReformulate(text) {
    const res = await fetch(DLP.ENDPOINT_REFORMULATE, {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({
        source: { site: location.hostname, page_url: location.href },
        prompt_text: text,
      }),
    });
    if (!res.ok) throw new Error("reformulate " + res.status);
    return await res.json();
  }

  // Something we ALREADY inserted during this session. Re-flagging our own
  // synthetic (e.g. the LLM sees "John" where we replaced "Bob" and wants to
  // replace "John" too) would loop auto-fix forever on every punctuation
  // trigger. One correction per underlying item per session.
  function isOurSynthetic(text) {
    if (!text) return false;
    for (const entry of applied.values()) {
      if (entry.synthetic === text) return true;
    }
    return false;
  }

  // Re-emit each applied entry as a pseudo-finding anchored at the current
  // position of its synthetic in the live text. This keeps the span
  // highlighted and clickable (to revert) even after auto-fix silently
  // consumed the original LLM finding. finding_id is reused so the card's
  // applied-id set, the overlay's click handler, and handleSpanClick all
  // resolve back to the same applied entry.
  function appliedPseudoFindings(text) {
    const out = [];
    for (const [id, info] of applied.entries()) {
      const idx = text.indexOf(info.synthetic);
      if (idx === -1) continue;
      out.push({
        finding_id: id,
        label: info.label,
        severity: "applied",
        start: idx,
        end: idx + info.synthetic.length,
        matched_text: info.synthetic,
      });
    }
    return out;
  }

  // Any fresh finding that sits inside — or straddles — a region we already
  // replaced in this session must be ignored, otherwise the LLM can re-flag
  // a substring (e.g. "Smith" inside our synthetic "John Smith") or a
  // shifted neighbour, and each punctuation trigger would re-run /replace on
  // our own edit. One correction per item per session, full stop.
  function overlapsApplied(f, pseudo) {
    for (const p of pseudo) {
      if (f.start < p.end && f.end > p.start) return true;
    }
    return false;
  }

  function isAllowed(f) {
    const snippet = f.matched_text || "";
    return allowlist.has(snippet);
  }

  function meetsMinSeverity(f) {
    const rank = DLP.SEVERITY_RANK || {};
    const fRank = rank[(f.severity || "").toUpperCase()];
    if (fRank === undefined) return true; // unknown severity → pass through
    return fRank >= minSeverityRank;
  }

  async function performAnalyze(text) {
    if (!text.trim() || !siteEnabled) {
      currentFindings = [];
      DLP.bus.emit(DLP.EVENTS.FINDINGS_UPDATED, { findings: [], text });
      return;
    }
    for (const c of abortControllers) c.abort();
    DLP.bus.emit(DLP.EVENTS.ANALYZE_STARTED);
    try {
      const resp = await callAnalyze(text);
      currentText = text;
      const raw = resp.findings || [];
      const pseudo = appliedPseudoFindings(text);
      const fresh = raw.filter((f) => {
        const snippet = f.matched_text ?? text.slice(f.start, f.end);
        if (isOurSynthetic(snippet)) return false;
        if (overlapsApplied(f, pseudo)) return false;
        if (isAllowed(f)) return false;
        if (!meetsMinSeverity(f)) return false;
        return true;
      });
      currentFindings = [...fresh, ...pseudo].sort((a, b) => a.start - b.start);
      DLP.bus.emit(
        DLP.EVENTS.SERVICE_STATE,
        resp.service_state === "READY" ? "ready" : "degraded",
      );
      DLP.bus.emit(DLP.EVENTS.FINDINGS_UPDATED, {
        findings: currentFindings,
        text,
      });
      maybeAutoFix();
    } catch (e) {
      if (e.name !== "AbortError") {
        console.warn("[DLP] analyze failed:", e.message);
        DLP.bus.emit(DLP.EVENTS.SERVICE_STATE, "offline");
      }
    } finally {
      DLP.bus.emit(DLP.EVENTS.ANALYZE_FINISHED);
    }
  }

  function isSevere(f) {
    const s = (f.severity || "").toUpperCase();
    return s === "HIGH" || s === "CRITICAL";
  }

  async function maybeAutoFix() {
    if (fixMode === DLP.FIX_MODES.MANUAL) return;
    if (autoFixInFlight) return;
    // Dismissed originals stay visible as findings but auto-fix must not
    // touch them — otherwise reverting in auto mode gets instantly undone.
    // Manual click still goes through (handleSpanClick → applyReplacement).
    const pending = currentFindings.filter((f) => {
      if (applied.has(f.finding_id)) return false;
      const snippet = f.matched_text ?? currentText.slice(f.start, f.end);
      if (dismissed.has(snippet)) return false;
      return true;
    });
    const victims = fixMode === DLP.FIX_MODES.AUTO_HIGH
      ? pending.filter(isSevere)
      : pending;
    if (victims.length === 0) return;
    autoFixInFlight = true;
    try {
      // Apply in reverse start order so earlier offsets stay valid.
      const ordered = victims.slice().sort((a, b) => b.start - a.start);
      for (const f of ordered) {
        try { await applyReplacement(f); }
        catch (e) { console.warn("[DLP] auto-fix step failed:", e.message); }
      }
    } finally {
      autoFixInFlight = false;
    }
  }

  function runAnalyze(text) {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => performAnalyze(text), DLP.DEBOUNCE_MS);
  }

  let lastAnalyzedText = "";

  function onTextChanged(text) {
    currentText = text;
    if (analyzeMode === DLP.ANALYZE_MODES.REALTIME) {
      runAnalyze(text);
      return;
    }
    if (analyzeMode === DLP.ANALYZE_MODES.PUNCT) {
      const lastChar = text.slice(-1);
      // Fire only on punctuation boundaries, not per keystroke. We compare
      // against lastAnalyzedText to avoid a second fire when the user keeps
      // typing after the punctuation (e.g. "hello, world").
      if (lastChar && DLP.PUNCT_REGEX.test(lastChar) && text !== lastAnalyzedText) {
        lastAnalyzedText = text;
        performAnalyze(text);
      }
      return;
    }
    // manual — nothing happens until ANALYZE_NOW is emitted.
  }

  function locate(finding, text) {
    const snippet = finding.matched_text;
    if (!snippet) return null;
    const slice = text.slice(finding.start, finding.end);
    if (slice === snippet) return { start: finding.start, end: finding.end };
    const idx = text.indexOf(snippet);
    if (idx === -1) return null;
    return { start: idx, end: idx + snippet.length };
  }

  async function applyReplacement(finding) {
    const target = DLP.dom.findTarget();
    if (!target) return;
    const textBefore = DLP.dom.getText(target);
    const pos = locate(finding, textBefore);
    if (!pos) return;
    const adjusted = { ...finding, start: pos.start, end: pos.end };
    const resp = await callReplace(textBefore, [adjusted]);
    const entry = resp.replacements && resp.replacements[0];
    if (!entry) return;
    if (sessionOriginalText === null) sessionOriginalText = textBefore;
    const originalSnippet = textBefore.slice(entry.start, entry.end);
    // Manual re-apply after a revert overrides the dismissal.
    dismissed.delete(originalSnippet);
    const nextText = DLP.dom.replaceRange(
      target,
      entry.start,
      entry.end,
      entry.synthetic_value,
    );
    applied.set(finding.finding_id, {
      original: originalSnippet,
      synthetic: entry.synthetic_value,
      start: entry.start,
      end: entry.start + entry.synthetic_value.length,
      label: entry.label,
      applied_at: Date.now(),
    });
    DLP.bus.emit(DLP.EVENTS.REPLACEMENT_APPLIED, {
      finding_id: finding.finding_id,
      synthetic: entry.synthetic_value,
    });
    DLP.bus.emit(DLP.EVENTS.TOAST, {
      kind: "applied",
      message: (DLP.UI_COPY.toastApplied || "Replaced") + " · " + (entry.label || finding.label || ""),
    });
    currentText = nextText;
    return nextText;
  }

  function revertReplacement(finding) {
    const info = applied.get(finding.finding_id);
    if (!info) return;
    const target = DLP.dom.findTarget();
    if (!target) return;
    const text = DLP.dom.getText(target);
    const idx = text.indexOf(info.synthetic);
    if (idx === -1) return;
    const nextText = DLP.dom.replaceRange(
      target,
      idx,
      idx + info.synthetic.length,
      info.original,
    );
    applied.delete(finding.finding_id);
    dismissed.add(info.original);
    if (applied.size === 0) sessionOriginalText = null;
    DLP.bus.emit(DLP.EVENTS.REPLACEMENT_REVERTED, {
      finding_id: finding.finding_id,
      original: info.original,
    });
    DLP.bus.emit(DLP.EVENTS.TOAST, {
      kind: "reverted",
      message: (DLP.UI_COPY.toastReverted || "Reverted") + " · " + (info.label || ""),
    });
    currentText = nextText;
  }

  async function handleSpanClick(finding) {
    try {
      if (applied.has(finding.finding_id)) {
        revertReplacement(finding);
      } else {
        await applyReplacement(finding);
      }
    } catch (e) {
      console.warn("[DLP] replace failed:", e.message);
      DLP.bus.emit(DLP.EVENTS.SERVICE_STATE, "offline");
    }
  }

  async function handleReformulate() {
    const target = DLP.dom.findTarget();
    if (!target) return;
    const textBefore = DLP.dom.getText(target);
    if (!textBefore || !textBefore.trim()) return;
    DLP.bus.emit(DLP.EVENTS.REFORMULATE_STARTED);
    try {
      const resp = await callReformulate(textBefore);
      if (!resp || !resp.reformulated_text) {
        DLP.bus.emit(DLP.EVENTS.TOAST, {
          kind: "reverted",
          message: (DLP.UI_COPY.toastReformulateFailed || "Reformulation failed") +
            (resp && resp.error ? " · " + resp.error : ""),
        });
        if (resp && resp.service_state) {
          DLP.bus.emit(
            DLP.EVENTS.SERVICE_STATE,
            resp.service_state === "READY" ? "ready" : "degraded",
          );
        }
        return;
      }
      // Full-prompt rewrite — replace the whole input in one shot.
      if (sessionOriginalText === null) sessionOriginalText = textBefore;
      sessionReformulated = true;
      DLP.dom.setText(target, resp.reformulated_text);
      // Clear per-span applied state — the text is entirely new, old
      // finding offsets no longer mean anything.
      applied.clear();
      dismissed.clear();
      currentText = resp.reformulated_text;
      currentFindings = [];
      lastAnalyzedText = "";
      DLP.bus.emit(DLP.EVENTS.FINDINGS_UPDATED, { findings: [], text: currentText });
      DLP.bus.emit(DLP.EVENTS.TOAST, {
        kind: "applied",
        message: DLP.UI_COPY.toastReformulated || "Prompt reformulated",
      });
      // Re-run analyze so any residual sensitive data in the rewrite is flagged.
      performAnalyze(currentText);
    } catch (e) {
      console.warn("[DLP] reformulate failed:", e.message);
      DLP.bus.emit(DLP.EVENTS.SERVICE_STATE, "offline");
      DLP.bus.emit(DLP.EVENTS.TOAST, {
        kind: "reverted",
        message: (DLP.UI_COPY.toastReformulateFailed || "Reformulation failed") + " · " + e.message,
      });
    } finally {
      DLP.bus.emit(DLP.EVENTS.REFORMULATE_FINISHED);
    }
  }

  async function handleFixAll() {
    const pending = currentFindings
      .filter((f) => !applied.has(f.finding_id))
      .slice()
      .sort((a, b) => b.start - a.start);
    for (const f of pending) {
      try {
        await applyReplacement(f);
      } catch (e) {
        console.warn("[DLP] fix-all step failed:", e.message);
      }
    }
  }

  async function handlePromptSubmitted({ prompt_text, source }) {
    try {
      console.debug("[DLP live] submit received", {
        source,
        appliedCount: applied.size,
        hasSession: sessionOriginalText !== null,
      });
      if ((applied.size > 0 || sessionReformulated) && sessionOriginalText !== null) {
        const replacements = Array.from(applied.values()).map((a) => ({
          label: a.label,
          from: a.original,
          to: a.synthetic,
          applied_at: a.applied_at,
        }));
        if (sessionReformulated) {
          replacements.push({
            label: "FULL_REFORMULATION",
            from: sessionOriginalText,
            to: prompt_text,
            applied_at: Date.now(),
          });
        }
        await DLP.history.recordSubmission({
          site: location.hostname,
          page_url: location.href,
          original_prompt: sessionOriginalText,
          current_prompt: prompt_text,
          replacements,
        });
        console.debug("[DLP live] history row written");
      } else {
        console.debug("[DLP live] history skipped — no replacements were applied during this session");
      }
    } finally {
      applied.clear();
      dismissed.clear();
      sessionOriginalText = null;
      sessionReformulated = false;
      currentFindings = [];
      currentText = "";
      lastAnalyzedText = "";
      for (const c of abortControllers) c.abort();
      clearTimeout(debounceTimer);
      DLP.bus.emit(DLP.EVENTS.SESSION_CLEARED);
    }
  }

  DLP.bus.on(DLP.EVENTS.TEXT_CHANGED, onTextChanged);
  DLP.bus.on(DLP.EVENTS.SPAN_CLICK, handleSpanClick);
  DLP.bus.on(DLP.EVENTS.FIX_ALL, handleFixAll);
  DLP.bus.on(DLP.EVENTS.REFORMULATE, handleReformulate);
  DLP.bus.on(DLP.EVENTS.ANALYZE_NOW, () => performAnalyze(currentText));
  DLP.bus.on(DLP.EVENTS.PROMPT_SUBMITTED, handlePromptSubmitted);

  async function addToAllowlist(matchedText) {
    if (!matchedText) return;
    allowlist.add(matchedText);
    const arr = Array.from(allowlist);
    await chrome.storage.local.set({ [DLP.ALLOWLIST_KEY]: arr });
    DLP.bus.emit(DLP.EVENTS.TOAST, {
      kind: "applied",
      message: (DLP.UI_COPY.toastAllowed || "Added to allowlist") + " · " + matchedText.slice(0, 40),
    });
    // Re-run filter on current findings without a server round-trip
    currentFindings = currentFindings.filter((f) => !allowlist.has(f.matched_text || ""));
    DLP.bus.emit(DLP.EVENTS.FINDINGS_UPDATED, { findings: currentFindings, text: currentText });
  }

  DLP.liveAnalyzer = {
    runAnalyze,
    analyzeNow: () => performAnalyze(currentText),
    fixAll: handleFixAll,
    isApplied: (id) => applied.has(id),
    addToAllowlist,
  };
})();
