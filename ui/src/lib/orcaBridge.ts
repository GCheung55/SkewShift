import {
  GLOBAL_SETTINGS_DEFAULTS,
  type GlobalPostProcessorSettings,
  type HostToPageMessage,
  type PageToHostMessage,
  type SkewProfileData,
} from "../contracts/profiles";
import type { HostContext, PluginConfigPayload } from "../contracts/scope";
import { hasCaseInsensitiveCollision, validateProfileName } from "./collision";
import { readHostContext } from "./configScope";

export interface RawOrcaPageBridge {
  onMessage?: (handler: (msg: HostToPageMessage) => void) => void;
  postMessage?: (msg: PageToHostMessage) => void;
}

export interface PageBridgeClient {
  readonly isStandalone: boolean;
  mount: (handler: (msg: HostToPageMessage) => void) => void;
  send: (msg: PageToHostMessage) => void;
}

export interface RawOrcaConfigBridge {
  getConfig?: () => unknown;
  saveConfig?: (cfg: PluginConfigPayload) => boolean | undefined;
  getContext?: () => unknown;
  restoreDefaults?: () => boolean | undefined;
  onConfig?: (cb: (cfg: unknown) => void) => void;
  onTheme?: (cb: (theme: string) => void) => void;
}

export interface CoercedConfigResult {
  config: PluginConfigPayload;
  malformed: boolean;
}

export interface ConfigChangeEvent {
  config: PluginConfigPayload;
  malformed: boolean;
  context: HostContext;
}

export type BridgeActionOutcome = "saved" | "pending" | "failed";

export interface ConfigBridgeOptions {
  orca?: RawOrcaConfigBridge | null;
  saveTimeoutMs?: number;
}

export interface ConfigBridgeClient {
  readonly isStandalone: boolean;
  readConfig: () => CoercedConfigResult;
  readContext: () => HostContext;
  getIsSaving: () => boolean;
  subscribeConfig: (
    onChange: (event: ConfigChangeEvent) => void,
    onTimeout?: () => void,
  ) => void;
  subscribeTheme: (onTheme: (theme: string) => void) => void;
  saveConfig: (config: PluginConfigPayload) => BridgeActionOutcome;
  restoreDefaults: () => BridgeActionOutcome;
  dispose: () => void;
}

export const DEFAULT_SAVE_TIMEOUT_MS = 5000;

/**
 * Coerce any raw `window.orca.getConfig()` / `onConfig()` payload to strictly
 * `{ profile: string }`, ignoring extra keys and flagging malformed inputs.
 */
export function coercePluginConfig(raw: unknown): CoercedConfigResult {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return { config: { profile: "" }, malformed: true };
  }
  const record = raw as Record<string, unknown>;
  if (typeof record.profile !== "string") {
    return { config: { profile: "" }, malformed: true };
  }
  return { config: { profile: record.profile }, malformed: false };
}

/**
 * Create a typed `page.html` bridge client.
 * Registers `onMessage` strictly BEFORE posting `{ type: "ready" }`.
 * Falls back to an in-memory mock when `window.orca` is absent.
 */
export function createPageBridge(
  rawOrca?: RawOrcaPageBridge | null,
): PageBridgeClient {
  const isStandalone =
    !rawOrca ||
    typeof rawOrca.onMessage !== "function" ||
    typeof rawOrca.postMessage !== "function";

  let mounted = false;
  let mockHandler: ((msg: HostToPageMessage) => void) | null = null;
  let mockSettings: GlobalPostProcessorSettings = {
    ...GLOBAL_SETTINGS_DEFAULTS,
  };
  const mockProfiles: Record<string, SkewProfileData> = {};
  let mockStlPaths: { xy: string; xz: string; yz: string } | null = null;

  function emitMockState(): void {
    mockHandler?.({
      type: "state_sync",
      global_settings: { ...mockSettings },
      profiles: { ...mockProfiles },
      stl_paths: mockStlPaths ? { ...mockStlPaths } : null,
    });
  }

  function handleMockMessage(msg: PageToHostMessage): void {
    switch (msg.type) {
      case "ready": {
        emitMockState();
        break;
      }
      case "save_profile": {
        const validation = validateProfileName(msg.name);
        if (!validation.ok) {
          mockHandler?.({
            type: "error",
            code: "invalid_profile_name",
            message: validation.error,
            field: "name",
          });
          return;
        }
        const cleanName = validation.value;
        let cleanPrev: string | null = null;
        if (msg.previous_name !== null && msg.previous_name !== "") {
          const prevValidation = validateProfileName(msg.previous_name);
          if (!prevValidation.ok) {
            mockHandler?.({
              type: "error",
              code: "invalid_profile_name",
              message: prevValidation.error,
              field: "name",
            });
            return;
          }
          cleanPrev = prevValidation.value;
        }
        if (cleanPrev !== null) {
          if (!Object.hasOwn(mockProfiles, cleanPrev)) {
            mockHandler?.({
              type: "error",
              code: "profile_not_found",
              message: `Profile "${cleanPrev}" not found.`,
              field: "name",
            });
            return;
          }
          if (
            hasCaseInsensitiveCollision(
              cleanName,
              Object.keys(mockProfiles),
              cleanPrev,
            )
          ) {
            mockHandler?.({
              type: "error",
              code: "profile_exists",
              message: `Profile "${cleanName}" already exists.`,
              field: "name",
            });
            return;
          }
          if (cleanPrev !== cleanName) {
            delete mockProfiles[cleanPrev];
          }
        } else if (
          hasCaseInsensitiveCollision(cleanName, Object.keys(mockProfiles))
        ) {
          if (!msg.allow_overwrite) {
            mockHandler?.({
              type: "error",
              code: "profile_exists",
              message: `Profile "${cleanName}" already exists.`,
              field: "name",
            });
            return;
          }
          const lower = cleanName.toLowerCase();
          for (const key of Object.keys(mockProfiles)) {
            if (key.toLowerCase() === lower && key !== cleanName) {
              delete mockProfiles[key];
            }
          }
        }
        mockProfiles[cleanName] = {
          ...msg.profile,
          updated_at: new Date().toISOString(),
        };
        emitMockState();
        break;
      }
      case "delete_profile": {
        const cleanName = msg.name.trim();
        if (!Object.hasOwn(mockProfiles, cleanName)) {
          mockHandler?.({
            type: "error",
            code: "profile_not_found",
            message: `Profile "${cleanName}" does not exist.`,
            field: null,
          });
          return;
        }
        delete mockProfiles[cleanName];
        emitMockState();
        break;
      }
      case "save_global_settings": {
        mockSettings = { ...msg.global_settings };
        emitMockState();
        break;
      }
      case "export_calibration_stls": {
        mockStlPaths = {
          xy: "calibration_stls/calibration_xy_100mm.stl",
          xz: "calibration_stls/calibration_xz_100mm.stl",
          yz: "calibration_stls/calibration_yz_100mm.stl",
        };
        mockHandler?.({
          type: "calibration_stls_ready",
          stl_paths: { ...mockStlPaths },
        });
        break;
      }
    }
  }

  return {
    isStandalone,
    mount(handler: (msg: HostToPageMessage) => void): void {
      mockHandler = handler;
      if (mounted) {
        return;
      }
      mounted = true;
      if (isStandalone) {
        emitMockState();
        return;
      }
      // CRITICAL: Register onMessage BEFORE sending { type: "ready" }.
      rawOrca.onMessage?.((msg) => {
        mockHandler?.(msg);
      });
      rawOrca.postMessage?.({ type: "ready" });
    },
    send(msg: PageToHostMessage): void {
      if (isStandalone) {
        handleMockMessage(msg);
        return;
      }
      rawOrca.postMessage?.(msg);
    },
  };
}

/**
 * Create a typed `config.html` bridge client wrapping OrcaSlicer's PluginConfig API.
 * - Handles async Nightly `undefined` returns with `isSaving` + timeout notice.
 * - Handles immediate mock `true`/`false` returns.
 * - Guards `onConfig`/`onTheme` against duplicate StrictMode registration.
 * - Re-reads `getContext()` inside `onConfig` so live `hasPresetOverride` propagates.
 * - Gates `restoreDefaults()` strictly on `getContext().scope === "preset"`.
 */
export function createConfigBridge(
  options: ConfigBridgeOptions = {},
): ConfigBridgeClient {
  const orca = options.orca ?? null;
  const saveTimeoutMs = options.saveTimeoutMs ?? DEFAULT_SAVE_TIMEOUT_MS;
  const isStandalone =
    !orca ||
    typeof orca.getConfig !== "function" ||
    typeof orca.saveConfig !== "function";

  let mockConfig: PluginConfigPayload = { profile: "" };
  let configListenerRegistered = false;
  let themeListenerRegistered = false;
  let isSaving = false;
  let echoSeq = 0;
  let pendingTimer: ReturnType<typeof setTimeout> | null = null;
  let latestOnConfig: ((event: ConfigChangeEvent) => void) | null = null;
  let latestOnTheme: ((theme: string) => void) | null = null;
  let latestOnTimeout: (() => void) | null = null;

  function clearPendingTimer(): void {
    if (pendingTimer !== null) {
      clearTimeout(pendingTimer);
      pendingTimer = null;
    }
  }

  function handleAsyncResult(
    result: boolean | undefined,
    beforeEcho: number,
  ): BridgeActionOutcome {
    if (result === false) {
      clearPendingTimer();
      isSaving = false;
      return "failed";
    }
    if (result === true) {
      clearPendingTimer();
      isSaving = false;
      return "saved";
    }
    if (echoSeq !== beforeEcho) {
      // onConfig fired synchronously during saveConfig/restoreDefaults.
      return "saved";
    }
    clearPendingTimer();
    isSaving = true;
    pendingTimer = setTimeout(() => {
      pendingTimer = null;
      isSaving = false;
      latestOnTimeout?.();
    }, saveTimeoutMs);
    return "pending";
  }

  return {
    isStandalone,

    readConfig(): CoercedConfigResult {
      if (isStandalone) {
        return { config: { ...mockConfig }, malformed: false };
      }
      return coercePluginConfig(orca.getConfig?.());
    },

    readContext(): HostContext {
      if (isStandalone) {
        return readHostContext(null);
      }
      return readHostContext(orca);
    },

    getIsSaving(): boolean {
      return isSaving;
    },

    subscribeConfig(
      onChange: (event: ConfigChangeEvent) => void,
      onTimeout?: () => void,
    ): void {
      latestOnConfig = onChange;
      latestOnTimeout = onTimeout ?? null;
      if (configListenerRegistered) {
        return;
      }
      configListenerRegistered = true;

      if (isStandalone) {
        latestOnConfig({
          config: { ...mockConfig },
          malformed: false,
          context: readHostContext(null),
        });
        return;
      }

      if (typeof orca.onConfig === "function") {
        orca.onConfig((rawCfg) => {
          echoSeq += 1;
          clearPendingTimer();
          isSaving = false;
          const { config, malformed } = coercePluginConfig(rawCfg);
          const context = readHostContext(orca);
          latestOnConfig?.({ config, malformed, context });
        });
      }
    },

    subscribeTheme(onTheme: (theme: string) => void): void {
      latestOnTheme = onTheme;
      if (themeListenerRegistered) {
        return;
      }
      themeListenerRegistered = true;

      if (!isStandalone && typeof orca.onTheme === "function") {
        orca.onTheme((theme) => {
          latestOnTheme?.(theme);
        });
      }
    },

    saveConfig(config: PluginConfigPayload): BridgeActionOutcome {
      const payload: PluginConfigPayload = { profile: config.profile };
      if (isStandalone) {
        mockConfig = { ...payload };
        clearPendingTimer();
        isSaving = false;
        latestOnConfig?.({
          config: { ...mockConfig },
          malformed: false,
          context: readHostContext(null),
        });
        return "saved";
      }
      const beforeEcho = echoSeq;
      const result = orca.saveConfig?.(payload);
      return handleAsyncResult(result, beforeEcho);
    },

    restoreDefaults(): BridgeActionOutcome {
      if (isStandalone) {
        return "failed";
      }
      const context = readHostContext(orca);
      if (
        context.scope !== "preset" ||
        typeof orca.restoreDefaults !== "function"
      ) {
        return "failed";
      }
      const beforeEcho = echoSeq;
      const result = orca.restoreDefaults();
      return handleAsyncResult(result, beforeEcho);
    },

    dispose(): void {
      clearPendingTimer();
      isSaving = false;
    },
  };
}
