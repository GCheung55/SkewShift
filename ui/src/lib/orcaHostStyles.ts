export const ORCA_PLUGIN_DEFAULTS_STYLE_ID = "orca-plugin-defaults";

function neutralizeStyleElement(element: Element): boolean {
  if (element.tagName.toLowerCase() !== "style") {
    return false;
  }
  const styleEl = element as HTMLStyleElement;
  // Clear textContent BEFORE disabling: Chromium recreates styleEl.sheet on
  // text mutation, which resets styleEl.disabled back to false if done after.
  styleEl.textContent = "";
  styleEl.disabled = true;
  if (styleEl.sheet) {
    styleEl.sheet.disabled = true;
  }
  return true;
}

function findAndNeutralize(doc: Document): boolean {
  const existing = doc.getElementById(ORCA_PLUGIN_DEFAULTS_STYLE_ID);
  return existing !== null && neutralizeStyleElement(existing);
}

/**
 * Neutralize OrcaSlicer's unlayered `<style id="orca-plugin-defaults">` sheet
 * injected into top-level `WebPanel` (`orca.pages`) documents while leaving
 * `<style id="orca-host-theme-vars">` intact.
 *
 * The element stays in the DOM (disabled and empty) so OrcaSlicer's
 * `document_start_injector` id-existence check does not re-inject it.
 */
export function disableOrcaPluginDefaults(
  doc: Document | null = typeof document !== "undefined" ? document : null,
): () => void {
  if (!doc || findAndNeutralize(doc)) {
    return () => {};
  }

  const target = doc.head ?? doc.documentElement;
  if (!target || typeof MutationObserver === "undefined") {
    return () => {};
  }

  const observer = new MutationObserver(() => {
    if (findAndNeutralize(doc)) {
      observer.disconnect();
    }
  });
  observer.observe(target, { childList: true });
  return () => observer.disconnect();
}
