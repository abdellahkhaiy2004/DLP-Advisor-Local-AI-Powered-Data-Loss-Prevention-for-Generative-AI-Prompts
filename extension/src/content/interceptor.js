// Content-script boot + submit detection.
//
// We don't own the host's send flow across ChatGPT/Claude/Gemini, so we cast
// a wide net and dedup via `submittedRecently`. All signals go through
// `emitSubmit(source, text)` — the `source` is printed so we can tell from
// the console which signal actually fired.
//
// Signals:
//   1. Enter keydown on document (capture). Snapshots text BEFORE firing so
//      hosts that clear/remount the composer after send don't rob us of the
//      payload. No containment check — we don't care which element hosts the
//      Enter, only that there's a composer with non-empty text right now.
//   2. `beforeinput` with inputType `insertParagraph` / `insertLineBreak` —
//      some hosts translate Enter into these before any keydown listener
//      sees it; this catches IME and mobile cases.
//   3. Click on anything that looks like a send button (aria-label /
//      data-testid / form[type=submit]).
//   4. Native `submit` event on any form that contains the target.
//   5. Text transition non-empty → empty via observeTarget's onChange.
//   6. Target element replaced in the DOM while the old one had text — we
//      hook observeTarget via a small wrapper so we can see remounts.
(function () {
  const DLP = window.__DLP__;
  if (!DLP) return;

  const LOG = (...a) => console.debug("[DLP interceptor]", ...a);

  let lastText = "";
  let submittedRecently = false;

  function emitSubmit(source, explicitText) {
    // While the user is editing in the extension's local scratchpad, the
    // site's composer is irrelevant — no submit signal should flush state or
    // write history.
    if (DLP.dom && DLP.dom.isOverride && DLP.dom.isOverride()) {
      LOG("skip (scratchpad active)", source);
      return;
    }
    const raw = explicitText !== undefined ? explicitText : lastText;
    const submitted = (raw || "").trim();
    if (!submitted) { LOG("skip empty", source); return; }
    if (submittedRecently) { LOG("skip dedup", source); return; }
    submittedRecently = true;
    setTimeout(() => { submittedRecently = false; }, 600);
    LOG("emit PROMPT_SUBMITTED", { source, len: submitted.length });
    DLP.bus.emit(DLP.EVENTS.PROMPT_SUBMITTED, {
      prompt_text: submitted,
      source,
    });
    lastText = "";
  }

  // Wrap observeTarget to also catch remounts: when `attach(el)` replaces a
  // non-null `current` with a different element AND the old lastText was
  // non-empty, that is effectively a submit on most hosts (the composer was
  // torn down and a fresh one swapped in).
  let activeTarget = null;
  DLP.dom.observeTarget((text) => {
    const prev = lastText;
    lastText = text;
    DLP.bus.emit(DLP.EVENTS.TEXT_CHANGED, text);
    if (prev && prev.trim() && !text.trim()) emitSubmit("cleared");
  });
  DLP.bus.on(DLP.EVENTS.TARGET_ATTACHED, (el) => {
    if (activeTarget && activeTarget !== el && lastText && lastText.trim()) {
      LOG("target remount while non-empty");
      emitSubmit("remount", lastText);
    }
    activeTarget = el;
  });

  function snapshotFromTarget() {
    const target = DLP.dom.findTarget();
    return target ? DLP.dom.getText(target) : lastText;
  }

  function isInsideDlpUI(target) {
    if (!target || !(target instanceof Element)) return false;
    return !!target.closest(".dlp-card, .dlp-scratch-input, .dlp-reopen-pill");
  }

  function onKeyDown(e) {
    if (e.key !== "Enter") return;
    if (e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
    // Enter inside the extension's own card/scratchpad is a local edit, not
    // a page submit.
    if (isInsideDlpUI(e.target)) return;
    const snapshot = snapshotFromTarget();
    LOG("enter keydown", { hasText: !!snapshot, len: snapshot.length });
    setTimeout(() => emitSubmit("enter", snapshot), 0);
  }

  function onBeforeInput(e) {
    const t = e.inputType;
    if (t !== "insertParagraph" && t !== "insertLineBreak") return;
    if (isInsideDlpUI(e.target)) return;
    const snapshot = snapshotFromTarget();
    LOG("beforeinput", t);
    setTimeout(() => emitSubmit("beforeinput", snapshot), 0);
  }

  function looksLikeSendButton(el) {
    if (!el || !(el instanceof Element)) return false;
    const btn = el.closest(
      'button, [role="button"], input[type="submit"]'
    );
    if (!btn) return false;
    const aria = (btn.getAttribute("aria-label") || "").toLowerCase();
    const testid = (btn.getAttribute("data-testid") || "").toLowerCase();
    if (aria.includes("send") || aria.includes("submit") || aria.includes("envoyer")) return true;
    if (testid.includes("send") || testid.includes("submit")) return true;
    if (btn.type === "submit") {
      const target = DLP.dom.findTarget();
      const form = btn.closest("form");
      if (form && target && form.contains(target)) return true;
    }
    return false;
  }

  function onClick(e) {
    if (isInsideDlpUI(e.target)) return;
    if (!looksLikeSendButton(e.target)) return;
    const snapshot = snapshotFromTarget();
    LOG("send-button click", { len: snapshot.length });
    setTimeout(() => emitSubmit("click", snapshot), 0);
  }

  function onSubmit(e) {
    const target = DLP.dom.findTarget();
    const form = e.target;
    if (!form || !target || !form.contains(target)) return;
    const snapshot = snapshotFromTarget();
    LOG("form submit", { len: snapshot.length });
    setTimeout(() => emitSubmit("form-submit", snapshot), 0);
  }

  document.addEventListener("keydown", onKeyDown, true);
  document.addEventListener("beforeinput", onBeforeInput, true);
  document.addEventListener("click", onClick, true);
  document.addEventListener("submit", onSubmit, true);

  LOG("interceptor ready");
})();
