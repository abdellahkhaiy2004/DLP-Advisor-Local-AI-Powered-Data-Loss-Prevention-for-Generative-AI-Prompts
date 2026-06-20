// Tiny pub/sub bus so modules in the same page don't have to know each other.
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});
  const listeners = new Map();

  DLP.bus = {
    on(event, fn) {
      if (!listeners.has(event)) listeners.set(event, new Set());
      listeners.get(event).add(fn);
      return () => listeners.get(event).delete(fn);
    },
    emit(event, payload) {
      const set = listeners.get(event);
      if (!set) return;
      for (const fn of set) {
        try {
          fn(payload);
        } catch (e) {
          console.error("[DLP bus]", event, e);
        }
      }
    },
  };

  DLP.EVENTS = {
    TEXT_CHANGED: "text-changed",
    FINDINGS_UPDATED: "findings-updated",
    REPLACEMENT_APPLIED: "replacement-applied",
    REPLACEMENT_REVERTED: "replacement-reverted",
    TARGET_ATTACHED: "target-attached",
    SERVICE_STATE: "service-state",
    SPAN_CLICK: "span-click",
    FIX_ALL: "fix-all",
    ANALYZE_NOW: "analyze-now",
    REFORMULATE: "reformulate",
    REFORMULATE_STARTED: "reformulate-started",
    REFORMULATE_FINISHED: "reformulate-finished",
    SETTINGS_CHANGED: "settings-changed",
    PROMPT_SUBMITTED: "prompt-submitted",
    SESSION_CLEARED: "session-cleared",
    ANALYZE_STARTED: "analyze-started",
    ANALYZE_FINISHED: "analyze-finished",
    TOAST: "toast",
  };
})();
