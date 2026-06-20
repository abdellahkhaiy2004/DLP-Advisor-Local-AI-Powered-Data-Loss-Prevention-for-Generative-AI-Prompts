// MV3 service worker: seeds defaults and relays health probes if needed.
const DEFAULTS = {
  dlp_token: "dev-local-token",
  dlp_history_v2: [],
};

chrome.runtime.onInstalled.addListener(async () => {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULTS));
  const patch = {};
  for (const [k, v] of Object.entries(DEFAULTS)) {
    if (stored[k] === undefined) patch[k] = v;
  }
  if (Object.keys(patch).length > 0) {
    await chrome.storage.local.set(patch);
  }
});
