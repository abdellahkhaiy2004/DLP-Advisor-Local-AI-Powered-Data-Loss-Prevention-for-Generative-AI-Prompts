// Finds the prompt input on the host page and exposes a uniform interface.
// Supports:
//   - ChatGPT (contenteditable ProseMirror div)
//   - Claude (contenteditable div)
//   - Gemini (contenteditable rich-textarea)
//   - Generic <textarea> fallback
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});

  const SELECTORS = [
    '#prompt-textarea',
    'div#prompt-textarea',
    'div[contenteditable="true"].ProseMirror',
    'div[contenteditable="true"][role="textbox"]',
    'rich-textarea div[contenteditable="true"]',
    'textarea',
  ];

  // When the user switches the card to scratchpad mode, we override the
  // target resolution so that every existing action (analyze / fix / replace
  // / reformulate / highlight) keeps working — but against the in-card
  // textarea rather than the site's prompt composer. Site mode is the
  // default; set to null to restore page-input behaviour.
  let overrideTarget = null;

  function setOverrideTarget(el) { overrideTarget = el || null; }
  function clearOverrideTarget() { overrideTarget = null; }
  function isOverride() { return !!overrideTarget; }

  function findTarget() {
    if (overrideTarget && document.body.contains(overrideTarget)) return overrideTarget;
    for (const sel of SELECTORS) {
      const el = document.querySelector(sel);
      if (el) return el;
    }
    return null;
  }

  function getText(el) {
    if (!el) return "";
    if (el.tagName === "TEXTAREA") return el.value;
    return el.innerText || "";
  }

  function setText(el, text) {
    if (!el) return;
    if (el.tagName === "TEXTAREA") {
      const setter = Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype,
        "value",
      ).set;
      setter.call(el, text);
      el.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    // contenteditable: replace entire content preserving a caret at end.
    el.focus();
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand("insertText", false, text);
  }

  // Locate the Nth occurrence of `needle` in the actual DOM text content.
  // We match against text node data directly — this avoids having to map
  // innerText offsets (with their virtual newlines per block / <br>) back
  // onto {node, offset} pairs. The previous offset-walking approach
  // miscounted blank lines (empty <p> / <div><br></div>) in pasted code,
  // which silently produced a Range over the wrong DOM region and caused
  // each apply / revert cycle to eat characters around the real target.
  // All detector-emitted values we replace are single-line (API keys,
  // names, cards, …) so they always lie within a single text node, which
  // keeps this approach exact.
  function findNeedleRange(root, needle, skip) {
    if (!needle) return null;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    let node = walker.nextNode();
    let remaining = skip;
    while (node) {
      let from = 0;
      while (true) {
        const idx = node.data.indexOf(needle, from);
        if (idx === -1) break;
        if (remaining === 0) {
          const range = document.createRange();
          range.setStart(node, idx);
          range.setEnd(node, idx + needle.length);
          return range;
        }
        remaining -= 1;
        from = idx + 1;
      }
      node = walker.nextNode();
    }
    return null;
  }

  function countOccurrencesBefore(hay, needle, upTo) {
    if (!needle) return 0;
    let count = 0;
    let pos = 0;
    while (true) {
      const i = hay.indexOf(needle, pos);
      if (i === -1 || i >= upTo) break;
      count += 1;
      pos = i + 1;
    }
    return count;
  }

  function replaceRange(el, start, end, replacement) {
    const full = getText(el);
    const next = full.slice(0, start) + replacement + full.slice(end);
    if (el.tagName === "TEXTAREA") {
      setText(el, next);
      return next;
    }
    // Contenteditable: find the exact DOM range by matching the needle
    // against real text-node content rather than reconstructing it from an
    // innerText offset. This is immune to blank-line / block-boundary
    // mis-counting and keeps surrounding paragraph structure intact.
    const needle = full.slice(start, end);
    if (!needle || needle.indexOf("\n") !== -1) {
      // Multi-line needles straddle text nodes — our matched values are
      // always single-line in practice; fall back to full rewrite only
      // when something unusual happens.
      setText(el, next);
      return next;
    }
    el.focus();
    const skip = countOccurrencesBefore(full, needle, start);
    const range = findNeedleRange(el, needle, skip);
    if (!range) {
      setText(el, next);
      return next;
    }
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand("insertText", false, replacement);
    return next;
  }

  function observeTarget(onChange) {
    let current = null;
    let disposer = null;

    function attach(el) {
      if (el === current) return;
      if (disposer) disposer();
      current = el;
      if (!el) {
        DLP.bus.emit(DLP.EVENTS.TARGET_ATTACHED, null);
        return;
      }
      const handler = () => onChange(getText(el));
      el.addEventListener("input", handler, true);
      el.addEventListener("keyup", handler, true);
      disposer = () => {
        el.removeEventListener("input", handler, true);
        el.removeEventListener("keyup", handler, true);
      };
      DLP.bus.emit(DLP.EVENTS.TARGET_ATTACHED, el);
    }

    const mo = new MutationObserver(() => attach(findTarget()));
    mo.observe(document.body, { subtree: true, childList: true });
    attach(findTarget());
  }

  DLP.dom = {
    findTarget,
    getText,
    setText,
    replaceRange,
    observeTarget,
    findNeedleRange,
    countOccurrencesBefore,
    setOverrideTarget,
    clearOverrideTarget,
    isOverride,
  };
})();
