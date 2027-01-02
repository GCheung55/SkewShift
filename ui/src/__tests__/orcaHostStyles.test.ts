import { afterEach, describe, expect, it, vi } from "vitest";
import {
  disableOrcaPluginDefaults,
  ORCA_PLUGIN_DEFAULTS_STYLE_ID,
} from "@/lib/orcaHostStyles";

interface FakeStyleElement {
  tagName: string;
  id: string;
  disabled: boolean;
  sheet: { disabled: boolean } | null;
  textContent: string;
}

interface FakeDocument {
  elements: Map<string, FakeStyleElement>;
  head: object | null;
  documentElement: object | null;
  getElementById: (id: string) => FakeStyleElement | null;
}

function createFakeStyle(
  id: string,
  textContent: string,
  opts: { tagName?: string; withSheet?: boolean } = {},
): FakeStyleElement {
  const { tagName = "STYLE", withSheet = true } = opts;
  return {
    tagName,
    id,
    disabled: false,
    sheet: withSheet ? { disabled: false } : null,
    textContent,
  };
}

function createFakeDocument(
  overrides: { head?: object | null; documentElement?: object | null } = {},
): FakeDocument {
  const elements = new Map<string, FakeStyleElement>();
  return {
    elements,
    head: "head" in overrides ? (overrides.head ?? null) : {},
    documentElement:
      "documentElement" in overrides ? (overrides.documentElement ?? null) : {},
    getElementById: (id: string) => elements.get(id) ?? null,
  };
}

class FakeMutationObserver {
  static instances: FakeMutationObserver[] = [];

  readonly callback: () => void;
  observe = vi.fn();
  disconnect = vi.fn();

  constructor(callback: () => void) {
    this.callback = callback;
    FakeMutationObserver.instances.push(this);
  }

  trigger(): void {
    this.callback();
  }
}

describe("disableOrcaPluginDefaults", () => {
  afterEach(() => {
    FakeMutationObserver.instances = [];
    vi.unstubAllGlobals();
  });

  it("uses global document by default when available and preserves theme vars", () => {
    const themeVars = createFakeStyle(
      "orca-host-theme-vars",
      ":root { --orca-accent: #009688; }",
    );
    const defaults = createFakeStyle(
      ORCA_PLUGIN_DEFAULTS_STYLE_ID,
      "button { background: var(--orca-accent); }",
    );
    const fakeDoc = createFakeDocument();
    fakeDoc.elements.set(themeVars.id, themeVars);
    fakeDoc.elements.set(defaults.id, defaults);
    vi.stubGlobal("document", fakeDoc);

    const cleanup = disableOrcaPluginDefaults();
    cleanup();

    expect(fakeDoc.getElementById(ORCA_PLUGIN_DEFAULTS_STYLE_ID)).toBe(
      defaults,
    );
    expect(defaults.disabled).toBe(true);
    expect(defaults.sheet?.disabled).toBe(true);
    expect(defaults.textContent).toBe("");
    expect(themeVars.disabled).toBe(false);
    expect(themeVars.textContent).toBe(":root { --orca-accent: #009688; }");
  });

  it("disables a pre-existing style element even when its stylesheet is null", () => {
    const defaults = createFakeStyle(
      ORCA_PLUGIN_DEFAULTS_STYLE_ID,
      "button { background: teal; }",
      { withSheet: false },
    );
    const fakeDoc = createFakeDocument();
    fakeDoc.elements.set(defaults.id, defaults);

    disableOrcaPluginDefaults(fakeDoc as unknown as Document);

    expect(defaults.disabled).toBe(true);
    expect(defaults.sheet).toBeNull();
    expect(defaults.textContent).toBe("");
  });

  it("neutralizes a late-injected style via MutationObserver and disconnects afterward", () => {
    vi.stubGlobal("MutationObserver", FakeMutationObserver);
    const fakeDoc = createFakeDocument();

    const cleanup = disableOrcaPluginDefaults(fakeDoc as unknown as Document);
    expect(FakeMutationObserver.instances).toHaveLength(1);
    const observer = FakeMutationObserver.instances[0];
    expect(observer.observe).toHaveBeenCalledWith(fakeDoc.head, {
      childList: true,
    });

    const themeVars = createFakeStyle(
      "orca-host-theme-vars",
      ":root { --orca-bg: #1c1917; }",
    );
    fakeDoc.elements.set(themeVars.id, themeVars);
    observer.trigger();

    expect(themeVars.disabled).toBe(false);
    expect(themeVars.textContent).toBe(":root { --orca-bg: #1c1917; }");
    expect(observer.disconnect).not.toHaveBeenCalled();

    const defaults = createFakeStyle(
      ORCA_PLUGIN_DEFAULTS_STYLE_ID,
      "button { background: var(--orca-accent); }",
    );
    fakeDoc.elements.set(defaults.id, defaults);
    observer.trigger();

    expect(defaults.disabled).toBe(true);
    expect(defaults.sheet?.disabled).toBe(true);
    expect(defaults.textContent).toBe("");
    expect(observer.disconnect).toHaveBeenCalledTimes(1);

    cleanup();
    expect(observer.disconnect).toHaveBeenCalledTimes(2);
  });

  it("ignores a non-style element matching the defaults id", () => {
    vi.stubGlobal("MutationObserver", FakeMutationObserver);
    const div = createFakeStyle(ORCA_PLUGIN_DEFAULTS_STYLE_ID, "keep me", {
      tagName: "DIV",
    });
    const fakeDoc = createFakeDocument();
    fakeDoc.elements.set(div.id, div);

    const cleanup = disableOrcaPluginDefaults(fakeDoc as unknown as Document);
    expect(div.disabled).toBe(false);
    expect(div.textContent).toBe("keep me");
    expect(FakeMutationObserver.instances).toHaveLength(1);

    cleanup();
    expect(FakeMutationObserver.instances[0].disconnect).toHaveBeenCalledTimes(
      1,
    );
  });

  it("falls back to observing documentElement when head is null", () => {
    vi.stubGlobal("MutationObserver", FakeMutationObserver);
    const docEl = {};
    const fakeDoc = createFakeDocument({ head: null, documentElement: docEl });

    const cleanup = disableOrcaPluginDefaults(fakeDoc as unknown as Document);
    expect(FakeMutationObserver.instances[0].observe).toHaveBeenCalledWith(
      docEl,
      { childList: true },
    );

    const defaults = createFakeStyle(
      ORCA_PLUGIN_DEFAULTS_STYLE_ID,
      "input { border: none; }",
    );
    fakeDoc.elements.set(defaults.id, defaults);
    FakeMutationObserver.instances[0].trigger();

    expect(defaults.disabled).toBe(true);
    expect(defaults.textContent).toBe("");
    cleanup();
  });

  it("returns a no-op cleanup when doc is null or unavailable in node", () => {
    expect(() => disableOrcaPluginDefaults()()).not.toThrow();
    expect(() => disableOrcaPluginDefaults(null)()).not.toThrow();
  });

  it("returns a no-op cleanup when MutationObserver is unavailable or targets are missing", () => {
    vi.stubGlobal("MutationObserver", undefined);
    const fakeDoc = createFakeDocument();
    expect(() =>
      disableOrcaPluginDefaults(fakeDoc as unknown as Document)(),
    ).not.toThrow();

    vi.stubGlobal("MutationObserver", FakeMutationObserver);
    const emptyDoc = createFakeDocument({ head: null, documentElement: null });
    expect(() =>
      disableOrcaPluginDefaults(emptyDoc as unknown as Document)(),
    ).not.toThrow();
    expect(FakeMutationObserver.instances).toHaveLength(0);
  });
});
