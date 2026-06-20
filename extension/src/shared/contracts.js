// Shared constants + endpoints. Must be loadable both in MV3 content scripts
// and in popup scripts, so we use a plain global object (no ES modules).
(function () {
  const DLP = (window.__DLP__ = window.__DLP__ || {});
  DLP.ENDPOINT_BASE = "http://127.0.0.1:8000";
  DLP.ENDPOINT_ANALYZE = DLP.ENDPOINT_BASE + "/analyze";
  DLP.ENDPOINT_REPLACE = DLP.ENDPOINT_BASE + "/replace";
  DLP.ENDPOINT_REFORMULATE = DLP.ENDPOINT_BASE + "/reformulate";
  DLP.ENDPOINT_HEALTH = DLP.ENDPOINT_BASE + "/health";
  DLP.AUTH_HEADER = "x-dlp-extension-token";
  DLP.DEFAULT_TOKEN = "dev-local-token";
  DLP.DEBOUNCE_MS = 700;
  DLP.HISTORY_KEY = "dlp_history_v2";
  DLP.TOKEN_KEY = "dlp_token";
  DLP.AUTO_ANALYZE_KEY = "dlp_auto_analyze"; // legacy, still read for migration
  DLP.AUTO_ANALYZE_DEFAULT = false;           // legacy
  DLP.ANALYZE_MODE_KEY = "dlp_analyze_mode";
  DLP.ANALYZE_MODES = { MANUAL: "manual", PUNCT: "punctuation", REALTIME: "realtime" };
  DLP.ANALYZE_MODE_DEFAULT = "punctuation";
  DLP.PUNCT_REGEX = /[.,!?;:\n]/;
  DLP.CARD_HIDDEN_KEY = "dlp_card_hidden";
  DLP.CARD_POS_KEY = "dlp_card_pos";
  DLP.FIX_MODE_KEY = "dlp_fix_mode";

  // Allowlist — set of exact matched_text strings to permanently skip
  DLP.ALLOWLIST_KEY = "dlp_allowlist";

  // Per-site profiles — { [hostname]: { enabled: bool, analyzeMode?, fixMode? } }
  DLP.SITE_PROFILES_KEY = "dlp_site_profiles";

  // Minimum severity shown/processed — findings below this are dropped client-side
  DLP.MIN_SEVERITY_KEY = "dlp_min_severity";
  DLP.MIN_SEVERITY_DEFAULT = "LOW";
  DLP.SEVERITY_RANK = { LOW: 0, MEDIUM: 1, HIGH: 2, CRITICAL: 3 };
  DLP.FIX_MODES = {
    MANUAL: "manual",
    AUTO_HIGH: "auto_high",
    AUTO_ALL: "auto_all",
  };
  DLP.FIX_MODE_DEFAULT = "manual";

  DLP.SEVERITIES = {
    LOW: "LOW",
    MEDIUM: "MEDIUM",
    HIGH: "HIGH",
    CRITICAL: "CRITICAL",
    APPLIED: "applied",
  };
  DLP.SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];

  DLP.UI_COPY = {
    badge: "DLP",
    title: "Sensitive spans detected",
    empty: "No sensitive data detected.",
    emptyHint: "Keep typing — I watch in the background.",
    help: "Click a span to fix it. Click it again to revert.",
    shortcuts: "Alt+A analyze · Alt+F fix all · Esc hide",
    analyzing: "Analyzing…",
    offlineBadge: "service offline",
    analyzeBtn: "Analyze now",
    fixAllBtn: "Fix all",
    reformulateBtn: "Reformulate",
    reformulateTitle: "Rewrite the whole prompt with AI — same intent, no sensitive data",
    reformulating: "Reformulating…",
    toastReformulated: "Prompt reformulated",
    toastReformulateFailed: "Reformulation failed",
    confirmReformulate: "Replace your entire prompt with an AI-rewritten version? You can undo (Ctrl+Z) in the input.",
    modeSite: "Site",
    modeSiteTitle: "Edit inside the website's prompt input",
    modeScratch: "Scratchpad",
    modeScratchTitle: "Edit inside the extension — nothing touches the site until you Copy",
    scratchPlaceholder: "Paste or type a prompt here. Analyze / Fix / Reformulate act on this text locally, then Copy the result.",
    scratchPaste: "Paste",
    scratchCopy: "Copy",
    scratchClear: "Clear",
    toastPasted: "Pasted from clipboard",
    toastCopied: "Copied to clipboard",
    toastPasteFailed: "Paste failed — grant clipboard permission",
    toastCopyFailed: "Copy failed",
    confirmScratchClear: "Clear the scratchpad?",
    revertHint: "click again to revert",
    closeBtn: "Hide",
    reopenBtn: "DLP",
    reopenTitle: "Show DLP card",
    toastApplied: "Replaced",
    toastReverted: "Reverted",
    toastAllowed: "Added to allowlist",
    siteDisabled: "DLP paused on this site",
    allowBtn: "Always allow",
    modeLabels: {
      manual: "Manual only",
      punctuation: "On punctuation (.,?!\\n)",
      realtime: "While typing",
    },
    fixModeLabels: {
      manual: "Manual (I click each)",
      auto_high: "Auto — high/critical only",
      auto_all: "Auto — fix everything",
    },
    severityLabels: {
      CRITICAL: "Critical",
      HIGH: "High",
      MEDIUM: "Medium",
      LOW: "Low",
      applied: "Applied",
    },
  };
})();
