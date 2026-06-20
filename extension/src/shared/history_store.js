// Local-only edit history (ARCH-MST-016 / ARCH-MST-020).
// Stored in chrome.storage.local.
//
// History is a CHANGE reminder, not a prompt log: we only write an entry when
// the user actually submits a prompt AND at least one replacement was applied
// during that session. Duplicates against the last entry are dropped so
// identical re-submissions don't repeat.
//
// Schema per entry:
//   { id, site, page_url, submitted_at,
//     original_prompt, current_prompt,
//     replacements: [{ label, from, to, applied_at }] }
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});
  const MAX_ENTRIES = 100;

  // Resolve the storage key at call time rather than module load so that if
  // `contracts.js` is stale / not yet evaluated / reloaded, we still pick up
  // the right key and never pass `undefined` to chrome.storage.
  function getKey() {
    return (DLP && DLP.HISTORY_KEY) || "dlp_history_v2";
  }

  function hasChromeStorage() {
    try {
      return typeof chrome !== "undefined" && !!chrome.storage && !!chrome.storage.local;
    } catch (_) {
      return false;
    }
  }

  // True when the extension was reloaded and this content script is now
  // orphaned — chrome.* APIs throw on use. Only a page reload fixes it.
  function isContextInvalidated() {
    try {
      return !(chrome && chrome.runtime && chrome.runtime.id);
    } catch (_) {
      return true;
    }
  }

  let warnedInvalidated = false;
  function warnContextOnce() {
    if (warnedInvalidated) return;
    warnedInvalidated = true;
    console.warn(
      "[DLP] Extension was reloaded — this tab's content script is orphaned. " +
      "Reload the page (F5) to restore history, reformulate, and settings sync.",
    );
    try {
      if (DLP.bus && DLP.EVENTS && DLP.EVENTS.TOAST) {
        DLP.bus.emit(DLP.EVENTS.TOAST, {
          kind: "reverted",
          message: "DLP: reload this tab (F5) — extension was updated",
        });
      }
    } catch (_) {}
  }

  async function load() {
    return new Promise((resolve) => {
      if (isContextInvalidated() || !hasChromeStorage()) {
        warnContextOnce();
        resolve([]);
        return;
      }
      const KEY = getKey();
      try {
        chrome.storage.local.get([KEY], (res) => {
          const err = chrome.runtime && chrome.runtime.lastError;
          if (err) {
            console.warn("[DLP history] load error:", err.message || err);
            resolve([]);
            return;
          }
          resolve((res && res[KEY]) || []);
        });
      } catch (e) {
        warnContextOnce();
        resolve([]);
      }
    });
  }

  async function save(entries) {
    return new Promise((resolve) => {
      if (isContextInvalidated() || !hasChromeStorage()) {
        warnContextOnce();
        resolve(false);
        return;
      }
      const KEY = getKey();
      try {
        chrome.storage.local.set(
          { [KEY]: (entries || []).slice(-MAX_ENTRIES) },
          () => {
            const err = chrome.runtime && chrome.runtime.lastError;
            if (err) {
              console.warn("[DLP history] save error:", err.message || err);
              resolve(false);
              return;
            }
            resolve(true);
          },
        );
      } catch (e) {
        warnContextOnce();
        resolve(false);
      }
    });
  }

  function newId() {
    return "HIST-" + Math.random().toString(36).slice(2, 10).toUpperCase();
  }

  function replacementsEqual(a, b) {
    if (!a || !b || a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (
        a[i].label !== b[i].label ||
        a[i].from !== b[i].from ||
        a[i].to !== b[i].to
      ) {
        return false;
      }
    }
    return true;
  }

  DLP.history = {
    async recordSubmission({
      site,
      page_url,
      original_prompt,
      current_prompt,
      replacements,
    }) {
      try {
        if (!replacements || replacements.length === 0) {
          console.debug("[DLP history] skip: no replacements");
          return null;
        }
        const entries = await load();
        const last = entries[entries.length - 1];
        if (
          last &&
          last.site === site &&
          last.original_prompt === original_prompt &&
          last.current_prompt === current_prompt &&
          replacementsEqual(last.replacements, replacements)
        ) {
          console.debug("[DLP history] skip: duplicate of last entry");
          return last;
        }
        const entry = {
          id: newId(),
          site,
          page_url,
          submitted_at: Date.now(),
          original_prompt,
          current_prompt,
          replacements: replacements.map((r) => ({
            ...r,
            applied_at: r.applied_at || Date.now(),
          })),
        };
        entries.push(entry);
        const ok = await save(entries);
        console.debug("[DLP history] recorded", { id: entry.id, saved: ok, total: entries.length });
        return entry;
      } catch (e) {
        console.warn("[DLP history] recordSubmission threw:", e && e.message);
        return null;
      }
    },

    async list() {
      return (await load()).slice().reverse();
    },

    async clear() {
      await save([]);
    },

    async deleteById(id) {
      if (!id) return false;
      const entries = await load();
      const next = entries.filter((e) => e.id !== id);
      if (next.length === entries.length) return false;
      await save(next);
      return true;
    },
  };
})();
