import { afterEach, describe, expect, it, vi } from "vitest";
import {
  GLOBAL_SETTINGS_DEFAULTS,
  type HostToPageMessage,
  type PageToHostMessage,
  type SkewProfileData,
} from "../contracts/profiles";
import {
  coercePluginConfig,
  createConfigBridge,
  createPageBridge,
} from "../lib/orcaBridge";

const SAMPLE_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: 141.5, bd: 141.3, ad: 100 },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0.001414, s_xz: 0, s_yz: 0 },
  updated_at: "2026-12-31T00:00:00Z",
};

afterEach(() => {
  vi.useRealTimers();
});

describe("coercePluginConfig", () => {
  it("accepts valid payload and strips extra keys", () => {
    expect(coercePluginConfig({ profile: "Voron-2.4", extra: 123 })).toEqual({
      config: { profile: "Voron-2.4" },
      malformed: false,
    });
  });

  it("coerces malformed payloads to empty profile with malformed=true", () => {
    expect(coercePluginConfig(null)).toEqual({
      config: { profile: "" },
      malformed: true,
    });
    expect(coercePluginConfig(["Voron"])).toEqual({
      config: { profile: "" },
      malformed: true,
    });
    expect(coercePluginConfig({ profile: 42 })).toEqual({
      config: { profile: "" },
      malformed: true,
    });
    expect(coercePluginConfig({})).toEqual({
      config: { profile: "" },
      malformed: true,
    });
  });
});

describe("createPageBridge", () => {
  it("registers onMessage strictly BEFORE sending ready and guards StrictMode double mount", () => {
    const events: string[] = [];
    let hostHandler: ((msg: HostToPageMessage) => void) | undefined;

    const bridge = createPageBridge({
      onMessage: (cb) => {
        events.push("onMessage");
        hostHandler = cb;
      },
      postMessage: (msg) => {
        events.push(`post:${msg.type}`);
      },
    });

    expect(bridge.isStandalone).toBe(false);
    const received1: HostToPageMessage[] = [];
    const received2: HostToPageMessage[] = [];

    bridge.mount((msg) => received1.push(msg));
    bridge.mount((msg) => received2.push(msg));
    expect(events).toEqual(["onMessage", "post:ready"]);

    hostHandler?.({
      type: "calibration_stls_ready",
      stl_paths: { xy: "a", xz: "b", yz: "c" },
    });
    expect(received1).toHaveLength(0);
    expect(received2).toHaveLength(1);

    bridge.send({ type: "export_calibration_stls" });
    expect(events).toEqual([
      "onMessage",
      "post:ready",
      "post:export_calibration_stls",
    ]);
  });

  it("supports standalone in-memory mock workflow for CRUD, validation, settings, and STLs", () => {
    const bridge = createPageBridge(null);
    expect(bridge.isStandalone).toBe(true);

    const messages: HostToPageMessage[] = [];
    bridge.mount((msg) => messages.push(msg));
    // Re-mount should not emit duplicate initial state_sync
    bridge.mount((msg) => messages.push(msg));
    expect(messages).toHaveLength(1);
    expect(messages[0]).toEqual({
      type: "state_sync",
      global_settings: GLOBAL_SETTINGS_DEFAULTS,
      profiles: {},
      stl_paths: null,
    });

    // Invalid name error
    bridge.send({
      type: "save_profile",
      name: "  ",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    expect(messages.at(-1)?.type).toBe("error");

    // Save new profile
    bridge.send({
      type: "save_profile",
      name: "Voron-2.4",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    const afterSave = messages.at(-1);
    expect(afterSave?.type).toBe("state_sync");
    if (afterSave?.type === "state_sync") {
      expect(Object.keys(afterSave.profiles)).toEqual(["Voron-2.4"]);
    }

    // Duplicate blocked when allow_overwrite=false
    bridge.send({
      type: "save_profile",
      name: "voron-2.4",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    expect(messages.at(-1)?.type).toBe("error");

    // Duplicate overwrites existing differently-cased key when allow_overwrite=true
    bridge.send({
      type: "save_profile",
      name: "VORON-2.4",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    const afterOverwrite = messages.at(-1);
    if (afterOverwrite?.type === "state_sync") {
      expect(Object.keys(afterOverwrite.profiles)).toEqual(["VORON-2.4"]);
    }

    // Exact-case overwrite succeeds cleanly
    bridge.send({
      type: "save_profile",
      name: "VORON-2.4",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    const afterExactOverwrite = messages.at(-1);
    if (afterExactOverwrite?.type === "state_sync") {
      expect(Object.keys(afterExactOverwrite.profiles)).toEqual(["VORON-2.4"]);
    }

    // Exact-case self-update (previous_name === name) succeeds cleanly
    bridge.send({
      type: "save_profile",
      name: "VORON-2.4",
      previous_name: "VORON-2.4",
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    const afterSelfUpdate = messages.at(-1);
    if (afterSelfUpdate?.type === "state_sync") {
      expect(Object.keys(afterSelfUpdate.profiles)).toEqual(["VORON-2.4"]);
    }

    // Whitespace-only previous_name is rejected (matching profile_store.py)
    bridge.send({
      type: "save_profile",
      name: "NewName",
      previous_name: "   ",
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    expect(messages.at(-1)).toMatchObject({
      type: "error",
      code: "invalid_profile_name",
      field: "name",
    });

    // Empty string previous_name is treated as absent (matching profile_store.py)
    bridge.send({
      type: "save_profile",
      name: "EmptyPrev",
      previous_name: "",
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    expect(messages.at(-1)?.type).toBe("state_sync");
    bridge.send({ type: "delete_profile", name: "EmptyPrev" });

    // Rename missing profile fails
    bridge.send({
      type: "save_profile",
      name: "Renamed",
      previous_name: "DoesNotExist",
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    expect(messages.at(-1)?.type).toBe("error");

    // Save second profile to test rename collision
    bridge.send({
      type: "save_profile",
      name: "X1C",
      previous_name: null,
      profile: SAMPLE_PROFILE,
      allow_overwrite: false,
    });
    bridge.send({
      type: "save_profile",
      name: "x1c",
      previous_name: "VORON-2.4",
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    expect(messages.at(-1)?.type).toBe("error");

    // Valid rename
    bridge.send({
      type: "save_profile",
      name: "Voron-Renamed",
      previous_name: "VORON-2.4",
      profile: SAMPLE_PROFILE,
      allow_overwrite: true,
    });
    const afterRename = messages.at(-1);
    if (afterRename?.type === "state_sync") {
      expect(Object.keys(afterRename.profiles)).toEqual([
        "X1C",
        "Voron-Renamed",
      ]);
    }

    // Export STLs
    bridge.send({ type: "export_calibration_stls" });
    expect(messages.at(-1)?.type).toBe("calibration_stls_ready");

    // Save global settings and verify ready reflects stl_paths
    bridge.send({
      type: "save_global_settings",
      global_settings: {
        ...GLOBAL_SETTINGS_DEFAULTS,
        arc_tolerance_mm: 0.02,
      },
    });
    const afterSettings = messages.at(-1);
    if (afterSettings?.type === "state_sync") {
      expect(afterSettings.global_settings.arc_tolerance_mm).toBe(0.02);
      expect(afterSettings.stl_paths).not.toBeNull();
    }

    // Ready re-emits current state
    const readyMsg: PageToHostMessage = { type: "ready" };
    bridge.send(readyMsg);
    expect(messages.at(-1)?.type).toBe("state_sync");

    // Delete missing profile fails, existing succeeds
    bridge.send({ type: "delete_profile", name: "Missing" });
    expect(messages.at(-1)?.type).toBe("error");
    bridge.send({ type: "delete_profile", name: "X1C" });
    const afterDelete = messages.at(-1);
    if (afterDelete?.type === "state_sync") {
      expect(Object.keys(afterDelete.profiles)).toEqual(["Voron-Renamed"]);
    }
  });
});

describe("createConfigBridge", () => {
  it("handles standalone mock mode safely and blocks restoreDefaults", () => {
    const bridge = createConfigBridge();
    expect(bridge.isStandalone).toBe(true);
    expect(bridge.readConfig()).toEqual({
      config: { profile: "" },
      malformed: false,
    });
    expect(bridge.readContext()).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });

    const events: string[] = [];
    bridge.subscribeConfig((evt) => events.push(evt.config.profile));
    bridge.subscribeConfig((evt) => events.push(`dup:${evt.config.profile}`));
    expect(events).toEqual([""]);

    expect(bridge.saveConfig({ profile: "Voron-2.4" })).toBe("saved");
    expect(bridge.readConfig()).toEqual({
      config: { profile: "Voron-2.4" },
      malformed: false,
    });
    expect(events).toEqual(["", "dup:Voron-2.4"]);
    expect(bridge.restoreDefaults()).toBe("failed");

    bridge.subscribeTheme(() => {});
    bridge.subscribeTheme(() => {});
    bridge.dispose();
  });

  it("treats undefined save/restore as async Nightly calls, clears isSaving on onConfig, and fires timeout", () => {
    vi.useFakeTimers();
    let onConfigCb: ((cfg: unknown) => void) | undefined;
    let onThemeCb: ((theme: string) => void) | undefined;
    let currentCtx = {
      scope: "preset",
      readOnly: false,
      hasPresetOverride: false,
    };

    const onConfigSpy = vi.fn((cb: (cfg: unknown) => void) => {
      onConfigCb = cb;
    });
    const onThemeSpy = vi.fn((cb: (theme: string) => void) => {
      onThemeCb = cb;
    });
    const timeoutSpy = vi.fn();
    const changeSpy = vi.fn();
    const themeSpy = vi.fn();

    const bridge = createConfigBridge({
      saveTimeoutMs: 250,
      orca: {
        getConfig: () => ({ bad: true }),
        saveConfig: () => undefined,
        getContext: () => currentCtx,
        restoreDefaults: () => undefined,
        onConfig: onConfigSpy,
        onTheme: onThemeSpy,
      },
    });

    expect(bridge.isStandalone).toBe(false);
    expect(bridge.readConfig()).toEqual({
      config: { profile: "" },
      malformed: true,
    });
    expect(bridge.readContext()).toEqual(currentCtx);

    // StrictMode double-registration guard
    bridge.subscribeConfig(changeSpy, timeoutSpy);
    bridge.subscribeConfig(changeSpy, timeoutSpy);
    bridge.subscribeTheme(themeSpy);
    bridge.subscribeTheme(themeSpy);
    expect(onConfigSpy).toHaveBeenCalledTimes(1);
    expect(onThemeSpy).toHaveBeenCalledTimes(1);

    onThemeCb?.("dark");
    expect(themeSpy).toHaveBeenCalledWith("dark");

    // Async save returns pending and clears on echo with updated context
    expect(bridge.saveConfig({ profile: "Voron-2.4" })).toBe("pending");
    expect(bridge.getIsSaving()).toBe(true);
    currentCtx = {
      scope: "preset",
      readOnly: false,
      hasPresetOverride: true,
    };
    onConfigCb?.({ profile: "Voron-2.4" });
    expect(bridge.getIsSaving()).toBe(false);
    expect(changeSpy).toHaveBeenLastCalledWith({
      config: { profile: "Voron-2.4" },
      malformed: false,
      context: { scope: "preset", readOnly: false, hasPresetOverride: true },
    });

    // Timeout triggers when no echo arrives
    expect(bridge.restoreDefaults()).toBe("pending");
    expect(bridge.getIsSaving()).toBe(true);
    vi.advanceTimersByTime(250);
    expect(bridge.getIsSaving()).toBe(false);
    expect(timeoutSpy).toHaveBeenCalledTimes(1);

    // Replacing a pending save resets the timer cleanly
    expect(bridge.saveConfig({ profile: "A" })).toBe("pending");
    expect(bridge.saveConfig({ profile: "B" })).toBe("pending");
    bridge.dispose();
    expect(bridge.getIsSaving()).toBe(false);
  });

  it("handles immediate true/false mock outcomes and gates restoreDefaults on preset scope", () => {
    const saveMock = vi
      .fn<(cfg: { profile: string }) => boolean | undefined>()
      .mockReturnValueOnce(true)
      .mockReturnValueOnce(false);
    const restoreMock = vi.fn(() => true);

    let scope: "global" | "preset" | null = "global";
    const bridge = createConfigBridge({
      orca: {
        getConfig: () => ({ profile: "" }),
        saveConfig: saveMock,
        getContext: () =>
          scope === null
            ? undefined
            : { scope, readOnly: false, hasPresetOverride: true },
        restoreDefaults: restoreMock,
      },
    });

    expect(bridge.saveConfig({ profile: "Voron" })).toBe("saved");
    expect(bridge.saveConfig({ profile: "X1C" })).toBe("failed");

    // Blocked in global scope
    expect(bridge.restoreDefaults()).toBe("failed");
    expect(restoreMock).not.toHaveBeenCalled();

    // Blocked when getContext is absent/invalid
    scope = null;
    expect(bridge.restoreDefaults()).toBe("failed");
    expect(restoreMock).not.toHaveBeenCalled();

    // Allowed in preset scope
    scope = "preset";
    expect(bridge.restoreDefaults()).toBe("saved");
    expect(restoreMock).toHaveBeenCalledTimes(1);
  });

  it("returns failed when restoreDefaults is absent in preset scope", () => {
    const bridge = createConfigBridge({
      orca: {
        getConfig: () => ({ profile: "Voron-2.4" }),
        saveConfig: () => true,
        getContext: () => ({
          scope: "preset",
          readOnly: false,
          hasPresetOverride: true,
        }),
      },
    });
    expect(bridge.restoreDefaults()).toBe("failed");
  });

  it("does not re-arm isSaving or fire timeout when onConfig echoes synchronously during undefined save/restore", () => {
    vi.useFakeTimers();
    let onConfigCb: ((cfg: unknown) => void) | undefined;
    const timeoutSpy = vi.fn();
    const changeSpy = vi.fn();

    const bridge = createConfigBridge({
      saveTimeoutMs: 250,
      orca: {
        getConfig: () => ({ profile: "" }),
        saveConfig: (cfg) => {
          onConfigCb?.(cfg);
          return undefined;
        },
        getContext: () => ({
          scope: "preset",
          readOnly: false,
          hasPresetOverride: true,
        }),
        restoreDefaults: () => {
          onConfigCb?.({ profile: "" });
          return undefined;
        },
        onConfig: (cb) => {
          onConfigCb = cb;
        },
      },
    });

    bridge.subscribeConfig(changeSpy, timeoutSpy);

    expect(bridge.saveConfig({ profile: "Voron-2.4" })).toBe("saved");
    expect(bridge.getIsSaving()).toBe(false);
    expect(changeSpy).toHaveBeenLastCalledWith(
      expect.objectContaining({ config: { profile: "Voron-2.4" } }),
    );

    expect(bridge.restoreDefaults()).toBe("saved");
    expect(bridge.getIsSaving()).toBe(false);
    expect(changeSpy).toHaveBeenLastCalledWith(
      expect.objectContaining({ config: { profile: "" } }),
    );

    vi.advanceTimersByTime(1000);
    expect(timeoutSpy).not.toHaveBeenCalled();
  });
});
