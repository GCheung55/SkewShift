import { AlertCircle, AlertTriangle, Lock } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ConflictWarningAlert } from "@/components/ConflictWarningAlert";
import { PlaneBadges } from "@/components/PlaneBadges";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { SkewFactors, SkewPlane } from "@/contracts/profiles";
import type {
  ConfigInitialSnapshot,
  EffectivePresetBinding,
  HostContext,
  PluginConfigPayload,
} from "@/contracts/scope";
import { computeEffectiveBinding } from "@/lib/configScope";
import {
  type ConfigBridgeClient,
  createConfigBridge,
  type RawOrcaConfigBridge,
} from "@/lib/orcaBridge";
import { cn } from "@/lib/utils";

const SELECT_INHERIT = "__inherit__";
const SELECT_NONE = "__none__";
const PROFILE_VALUE_PREFIX = "profile:";

const EMPTY_SNAPSHOT: ConfigInitialSnapshot = {
  profiles: {},
  allow_firmware_skew_coexistence: false,
  error: null,
};

const DEFAULT_CONFIG: PluginConfigPayload = { profile: "" };

const DEFAULT_CONTEXT: HostContext = {
  scope: null,
  readOnly: false,
  hasPresetOverride: false,
};

const WARNING_CODE_CLASS =
  "rounded-sm border border-chart-2/30 bg-chart-2/15 px-1 py-0.5 font-mono text-[11px] font-medium text-foreground";

const ERROR_CODE_CLASS =
  "rounded-sm border border-destructive/30 bg-destructive/15 px-1 py-0.5 font-mono text-[11px] font-medium text-destructive-text";

type DecodedSelectValue =
  | { kind: "inherit" }
  | { kind: "none" }
  | { kind: "profile"; name: string };

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function snapshotErrorFallback(message: string): ConfigInitialSnapshot {
  return {
    profiles: {},
    allow_firmware_skew_coexistence: false,
    error: message,
  };
}

/**
 * Safely parse and validate the embedded `#skewshift-initial-config` JSON snapshot.
 */
export function parseInitialSnapshot(
  rawText: string | null,
): ConfigInitialSnapshot {
  if (rawText === null || rawText.trim() === "") {
    return snapshotErrorFallback("Initial profile snapshot is missing.");
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    return snapshotErrorFallback("Failed to parse initial profile snapshot.");
  }

  if (!isPlainObject(parsed)) {
    return snapshotErrorFallback(
      "Initial profile snapshot must be a JSON object.",
    );
  }

  if (
    parsed.error !== undefined &&
    parsed.error !== null &&
    typeof parsed.error !== "string"
  ) {
    return snapshotErrorFallback(
      "Initial profile snapshot has an invalid error field.",
    );
  }

  if (typeof parsed.allow_firmware_skew_coexistence !== "boolean") {
    return snapshotErrorFallback(
      "Initial profile snapshot is missing a boolean allow_firmware_skew_coexistence flag.",
    );
  }

  if (!isPlainObject(parsed.profiles)) {
    return snapshotErrorFallback(
      "Initial profile snapshot must contain a profiles object.",
    );
  }

  const entries: Array<[string, { factors: SkewFactors; updated_at: string }]> =
    [];
  for (const [name, entry] of Object.entries(parsed.profiles)) {
    if (!isPlainObject(entry)) {
      return snapshotErrorFallback(
        `Invalid profile entry "${name}" in initial snapshot.`,
      );
    }
    if (!isPlainObject(entry.factors)) {
      return snapshotErrorFallback(
        `Missing skew factors for profile "${name}" in initial snapshot.`,
      );
    }
    const { s_xy, s_xz, s_yz } = entry.factors;
    if (
      !isFiniteNumber(s_xy) ||
      !isFiniteNumber(s_xz) ||
      !isFiniteNumber(s_yz)
    ) {
      return snapshotErrorFallback(
        `Non-finite skew factors for profile "${name}" in initial snapshot.`,
      );
    }
    if (typeof entry.updated_at !== "string") {
      return snapshotErrorFallback(
        `Invalid updated_at timestamp for profile "${name}" in initial snapshot.`,
      );
    }
    entries.push([
      name,
      {
        factors: { s_xy, s_xz, s_yz },
        updated_at: entry.updated_at,
      },
    ]);
  }

  return {
    profiles: Object.fromEntries(entries),
    allow_firmware_skew_coexistence: parsed.allow_firmware_skew_coexistence,
    error: parsed.error ?? null,
  };
}

function encodeProfileValue(name: string): string {
  return `${PROFILE_VALUE_PREFIX}${name}`;
}

function decodeSelectValue(value: string): DecodedSelectValue {
  if (value === SELECT_INHERIT) {
    return { kind: "inherit" };
  }
  if (value === SELECT_NONE) {
    return { kind: "none" };
  }
  if (value.startsWith(PROFILE_VALUE_PREFIX)) {
    return { kind: "profile", name: value.slice(PROFILE_VALUE_PREFIX.length) };
  }
  return { kind: "none" };
}

function deriveSavedSelectValue(
  binding: EffectivePresetBinding,
  context: HostContext,
): string {
  if (binding.selectionKind === "missing") {
    return SELECT_NONE;
  }
  if (context.scope === "preset" && !context.hasPresetOverride) {
    return SELECT_INHERIT;
  }
  if (binding.effectiveProfileName !== null) {
    return encodeProfileValue(binding.effectiveProfileName);
  }
  return SELECT_NONE;
}

function formatSignedFactor(value: number): string {
  const normalized = value === 0 ? 0 : value;
  const sign = normalized >= 0 ? "+" : "";
  return `${sign}${normalized.toFixed(6)}`;
}

function formatActiveFactorsReadout(
  activePlanes: SkewPlane[],
  factors: SkewFactors,
): string {
  if (activePlanes.length === 0) {
    return "Zero skew (identity)";
  }
  return activePlanes
    .map((plane) => `s_${plane} = ${formatSignedFactor(factors[`s_${plane}`])}`)
    .join("  ");
}

function getScopeBadgeLabel(context: HostContext): string {
  if (context.readOnly) {
    return "Read-Only Preset";
  }
  if (context.scope === "global") {
    return "Global Configuration";
  }
  if (context.scope === "preset") {
    return "Preset Override";
  }
  return "SkewShift Profile";
}

function getCardTitle(context: HostContext): string {
  if (context.scope === "global") {
    return "Global Default Profile";
  }
  if (context.scope === "preset") {
    return context.hasPresetOverride
      ? "Preset Skew Profile Override"
      : "Preset Skew Profile";
  }
  return "Calibration Profile";
}

function getCardDescription(context: HostContext): string {
  if (context.scope === "global") {
    return "Selecting a profile other than None applies globally to all process presets running SkewShift Post-Processor unless overridden per preset.";
  }
  if (context.scope === "preset") {
    if (context.readOnly) {
      return "System presets cannot be modified directly. Save as a user preset to override or reset the active profile.";
    }
    if (context.hasPresetOverride) {
      return "Overrides the global default for this process preset only. Resetting restores live inheritance from Global Configuration.";
    }
    return "Inheriting the live global default. Choose a profile or None below to override this preset.";
  }
  return "Select a saved calibration profile to apply during G-code export, or choose None to disable compensation.";
}

function getSelectLabel(context: HostContext): string {
  if (context.scope === "global") {
    return "Default Calibration Profile";
  }
  if (context.scope === "preset") {
    return "Preset Calibration Profile";
  }
  return "Calibration Profile";
}

function getSaveSuccessMessage(scope: HostContext["scope"]): string {
  if (scope === "global") {
    return "Configuration saved globally for all presets.";
  }
  if (scope === "preset") {
    return "Preset configuration saved.";
  }
  return "Configuration saved.";
}

function getIdleFooterStatus(
  context: HostContext,
  isDirty: boolean,
  hasMissingProfile: boolean,
): string {
  if (context.readOnly) {
    return "Read-only preset";
  }
  if (isDirty) {
    return hasMissingProfile
      ? "Unsaved changes — click Save to clear missing reference"
      : "Unsaved changes";
  }
  if (context.scope === "global") {
    return "Saved globally for all presets";
  }
  if (context.scope === "preset") {
    return context.hasPresetOverride
      ? "Preset override saved"
      : "Inheriting global default";
  }
  return "Saved";
}

export interface ConfigAppProps {
  initialSnapshot?: ConfigInitialSnapshot;
  initialConfig?: PluginConfigPayload;
  initialContext?: HostContext;
  initialMalformed?: boolean;
}

export function ConfigApp({
  initialSnapshot,
  initialConfig,
  initialContext,
  initialMalformed = false,
}: ConfigAppProps) {
  const snapshot = initialSnapshot ?? EMPTY_SNAPSHOT;
  const hasExplicitProps =
    initialConfig !== undefined || initialContext !== undefined;

  const sortedProfileNames = useMemo(
    () => Object.keys(snapshot.profiles).sort(),
    [snapshot.profiles],
  );

  const [savedConfig, setSavedConfig] = useState<PluginConfigPayload>(
    initialConfig ?? DEFAULT_CONFIG,
  );
  const [context, setContext] = useState<HostContext>(
    initialContext ?? DEFAULT_CONTEXT,
  );
  const [malformedConfig, setMalformedConfig] = useState(initialMalformed);

  const savedBinding = useMemo(
    () =>
      computeEffectiveBinding({
        config: savedConfig,
        profiles: snapshot.profiles,
        context,
      }),
    [savedConfig, snapshot.profiles, context],
  );

  const [draftValue, setDraftValue] = useState<string>(() =>
    deriveSavedSelectValue(
      computeEffectiveBinding({
        config: initialConfig ?? DEFAULT_CONFIG,
        profiles: snapshot.profiles,
        context: initialContext ?? DEFAULT_CONTEXT,
      }),
      initialContext ?? DEFAULT_CONTEXT,
    ),
  );
  const [isSaving, setIsSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [saveTimeoutNotice, setSaveTimeoutNotice] = useState(false);

  const bridgeRef = useRef<ConfigBridgeClient | null>(null);
  const pendingFeedbackRef = useRef<"save" | "reset" | null>(null);

  useEffect(() => {
    if (hasExplicitProps) {
      return;
    }

    const rawOrca =
      typeof window !== "undefined"
        ? ((window as unknown as { orca?: RawOrcaConfigBridge }).orca ?? null)
        : null;

    if (!bridgeRef.current) {
      bridgeRef.current = createConfigBridge({ orca: rawOrca });
    }
    const bridge = bridgeRef.current;

    if (!bridge.isStandalone) {
      const initialCtx = bridge.readContext();
      const { config, malformed } = bridge.readConfig();
      const binding = computeEffectiveBinding({
        config,
        profiles: snapshot.profiles,
        context: initialCtx,
      });
      setContext(initialCtx);
      setSavedConfig(config);
      setMalformedConfig(malformed);
      setDraftValue(deriveSavedSelectValue(binding, initialCtx));
    }

    bridge.subscribeConfig(
      (event) => {
        const nextBinding = computeEffectiveBinding({
          config: event.config,
          profiles: snapshot.profiles,
          context: event.context,
        });
        setContext(event.context);
        setSavedConfig(event.config);
        setMalformedConfig(event.malformed);
        setDraftValue(deriveSavedSelectValue(nextBinding, event.context));
        setIsSaving(false);
        setSaveTimeoutNotice(false);

        if (pendingFeedbackRef.current === "save") {
          pendingFeedbackRef.current = null;
          setErrorMessage(null);
          setStatusMessage(getSaveSuccessMessage(event.context.scope));
        } else if (pendingFeedbackRef.current === "reset") {
          pendingFeedbackRef.current = null;
          setErrorMessage(null);
          setStatusMessage("Preset override reset to global default.");
        } else {
          setStatusMessage(null);
        }
      },
      () => {
        pendingFeedbackRef.current = null;
        setIsSaving(false);
        setSaveTimeoutNotice(true);
        setStatusMessage(
          "Waiting for OrcaSlicer timed out. Check your settings and try again.",
        );
      },
    );

    bridge.subscribeTheme((theme) => {
      if (theme === "light" || theme === "dark") {
        document.documentElement.setAttribute("data-orca-theme", theme);
      }
    });

    return () => {
      bridge.dispose();
    };
  }, [hasExplicitProps, snapshot.profiles]);

  const savedSelectValue = useMemo(
    () => deriveSavedSelectValue(savedBinding, context),
    [savedBinding, context],
  );
  const decodedDraft = useMemo(
    () => decodeSelectValue(draftValue),
    [draftValue],
  );

  const hasMissingProfile = savedBinding.selectionKind === "missing";
  const isDirty = hasMissingProfile || draftValue !== savedSelectValue;
  const controlsDisabled = context.readOnly || isSaving;
  const canSave =
    !controlsDisabled &&
    (isDirty || (snapshot.error !== null && decodedDraft.kind === "none"));
  const canResetOverride =
    context.scope === "preset" &&
    context.hasPresetOverride &&
    !controlsDisabled;

  const isPreviewingUnknownParent =
    decodedDraft.kind === "inherit" &&
    context.scope === "preset" &&
    context.hasPresetOverride;

  const previewBinding = useMemo(() => {
    if (decodedDraft.kind === "inherit") {
      return savedBinding;
    }
    const previewConfig: PluginConfigPayload =
      decodedDraft.kind === "none"
        ? { profile: "" }
        : { profile: decodedDraft.name };
    return computeEffectiveBinding({
      config: previewConfig,
      profiles: snapshot.profiles,
      context: { ...context, hasPresetOverride: true },
    });
  }, [decodedDraft, savedBinding, snapshot.profiles, context]);

  const showConflictWarning = isPreviewingUnknownParent
    ? savedBinding.warningRequired
    : previewBinding.warningRequired;

  const factorsReadout = useMemo(() => {
    if (isPreviewingUnknownParent) {
      return "Inheriting global default (save to apply)";
    }
    if (decodedDraft.kind === "none") {
      return context.scope === "preset"
        ? "Compensation disabled for this preset"
        : "Compensation disabled";
    }
    const name = previewBinding.effectiveProfileName;
    if (name === null) {
      return context.scope === "preset" && !context.hasPresetOverride
        ? "Global default: None"
        : "Compensation disabled";
    }
    return formatActiveFactorsReadout(
      previewBinding.activePlanes,
      snapshot.profiles[name].factors,
    );
  }, [
    isPreviewingUnknownParent,
    decodedDraft.kind,
    context.scope,
    context.hasPresetOverride,
    previewBinding,
    snapshot.profiles,
  ]);

  function handleSelectChange(nextValue: string): void {
    setDraftValue(nextValue);
    setStatusMessage(null);
    setErrorMessage(null);
    setSaveTimeoutNotice(false);
  }

  function handleResetPresetOverride(): void {
    if (
      context.scope !== "preset" ||
      !context.hasPresetOverride ||
      context.readOnly ||
      isSaving
    ) {
      return;
    }
    const bridge = bridgeRef.current;
    if (!bridge) {
      return;
    }

    setErrorMessage(null);
    setSaveTimeoutNotice(false);
    pendingFeedbackRef.current = "reset";
    const outcome = bridge.restoreDefaults();

    if (outcome === "pending") {
      setIsSaving(true);
      setStatusMessage("Resetting preset override...");
      return;
    }
    if (outcome === "saved" && pendingFeedbackRef.current === "reset") {
      pendingFeedbackRef.current = null;
      setIsSaving(false);
      const { config, malformed } = bridge.readConfig();
      const nextContext: HostContext = {
        ...context,
        hasPresetOverride: false,
      };
      setContext(nextContext);
      setSavedConfig(config);
      setMalformedConfig(malformed);
      setDraftValue(
        deriveSavedSelectValue(
          computeEffectiveBinding({
            config,
            profiles: snapshot.profiles,
            context: nextContext,
          }),
          nextContext,
        ),
      );
      setStatusMessage("Preset override reset to global default.");
      return;
    }
    if (outcome === "failed") {
      pendingFeedbackRef.current = null;
      setIsSaving(false);
      setErrorMessage("Failed to reset preset override.");
    }
  }

  function handleSave(): void {
    if (context.readOnly || isSaving) {
      return;
    }
    if (decodedDraft.kind === "inherit") {
      if (context.scope === "preset" && context.hasPresetOverride) {
        handleResetPresetOverride();
      }
      return;
    }

    const bridge = bridgeRef.current;
    if (!bridge) {
      return;
    }

    const profileName = decodedDraft.kind === "none" ? "" : decodedDraft.name;
    setErrorMessage(null);
    setSaveTimeoutNotice(false);
    pendingFeedbackRef.current = "save";
    const outcome = bridge.saveConfig({ profile: profileName });

    if (outcome === "pending") {
      setIsSaving(true);
      setStatusMessage("Saving configuration...");
      return;
    }
    if (outcome === "saved" && pendingFeedbackRef.current === "save") {
      pendingFeedbackRef.current = null;
      setIsSaving(false);
      const nextConfig: PluginConfigPayload = { profile: profileName };
      const nextContext: HostContext =
        context.scope === "preset"
          ? { ...context, hasPresetOverride: true }
          : context;
      setSavedConfig(nextConfig);
      setContext(nextContext);
      setMalformedConfig(false);
      setDraftValue(
        deriveSavedSelectValue(
          computeEffectiveBinding({
            config: nextConfig,
            profiles: snapshot.profiles,
            context: nextContext,
          }),
          nextContext,
        ),
      );
      setStatusMessage(getSaveSuccessMessage(nextContext.scope));
      return;
    }
    if (outcome === "failed") {
      pendingFeedbackRef.current = null;
      setIsSaving(false);
      setErrorMessage(
        "Failed to save configuration. OrcaSlicer rejected the update.",
      );
    }
  }

  const inheritOptionLabel = context.hasPresetOverride
    ? "Inherit global default (reset preset override)"
    : savedBinding.effectiveProfileName !== null
      ? `Global default: ${savedBinding.effectiveProfileName}`
      : "Global default: None";

  const noneOptionLabel =
    context.scope === "preset"
      ? "None (Disable for this preset)"
      : "None (Disabled)";

  const selectedOptionLabel =
    decodedDraft.kind === "inherit"
      ? inheritOptionLabel
      : decodedDraft.kind === "none"
        ? noneOptionLabel
        : decodedDraft.name;

  const footerStatusText =
    statusMessage ?? getIdleFooterStatus(context, isDirty, hasMissingProfile);

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="w-full border-b border-border bg-sidebar">
        <div className="mx-auto flex w-full max-w-[680px] flex-wrap items-center justify-between gap-3 px-5 py-3">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <svg
              xmlns="http://www.w3.org/2000/svg"
              width="32"
              height="32"
              viewBox="0 0 64 64"
              className="shrink-0"
              aria-hidden="true"
            >
              <polygon
                points="17.5,18.2 55.5,7.9 46.5,45.8 8.5,56.1"
                fill="var(--ss-brand-cyan)"
                fillOpacity="0.12"
              />
              <rect
                x="10.5"
                y="11.6"
                width="43"
                height="40.8"
                fill="var(--ss-brand-cyan)"
                fillOpacity="0.06"
              />
              <rect
                x="10.5"
                y="11.6"
                width="43"
                height="40.8"
                fill="none"
                stroke="var(--ss-brand-cyan)"
                strokeWidth="3.0"
                strokeLinejoin="miter"
              />
              <polygon
                points="17.5,18.2 55.5,7.9 46.5,45.8 8.5,56.1"
                fill="none"
                stroke="var(--ss-brand-emerald)"
                strokeWidth="2.7"
                strokeLinejoin="miter"
              />
            </svg>
            <div className="min-w-0">
              <h1 className="text-[18px] font-semibold leading-[24px] tracking-[-0.015em] text-foreground">
                SkewShift Post-Processor
              </h1>
              <p className="text-pretty text-xs leading-relaxed text-muted-foreground">
                Select the skew calibration profile applied during G-code
                export.
              </p>
            </div>
          </div>

          <Badge
            variant="outline"
            data-testid="scope-badge"
            className="shrink-0 rounded-lg bg-card font-mono text-[11px] font-medium text-muted-foreground"
          >
            {getScopeBadgeLabel(context)}
          </Badge>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-[680px] min-w-0 flex-1 flex-col gap-4 px-5 py-5">
        {context.readOnly ? (
          <Alert
            role="status"
            data-testid="readonly-notice"
            className="border-border border-l-[3px] border-l-input bg-muted text-foreground"
          >
            <Lock aria-hidden="true" className="text-muted-foreground" />
            <AlertDescription>
              This preset is read-only (for example, a system preset). Save it
              as a user preset in OrcaSlicer to change the SkewShift profile.
            </AlertDescription>
          </Alert>
        ) : null}

        {snapshot.error !== null ? (
          <Alert
            variant="destructive"
            role="alert"
            data-testid="snapshot-error-alert"
          >
            <AlertCircle aria-hidden="true" />
            <AlertTitle>Unable to Load Calibration Profiles</AlertTitle>
            <AlertDescription>
              <p className="text-pretty">
                Error reading{" "}
                <code className={ERROR_CODE_CLASS}>profiles.json</code>:{" "}
                <span className="font-medium">{snapshot.error}</span>.{" "}
                {context.readOnly ? (
                  <>
                    Save this preset as a user preset in OrcaSlicer first to
                    disable SkewShift post-processing.
                  </>
                ) : (
                  <>
                    You can still select <strong>{noneOptionLabel}</strong> and
                    click <strong>Save</strong> to disable SkewShift
                    post-processing.
                  </>
                )}
              </p>
            </AlertDescription>
          </Alert>
        ) : null}

        {malformedConfig ? (
          <Alert
            variant="warning"
            role="alert"
            data-testid="malformed-config-alert"
            className="text-foreground"
          >
            <AlertTriangle aria-hidden="true" />
            <AlertTitle>Malformed Configuration Recovered</AlertTitle>
            <AlertDescription>
              <p className="text-pretty">
                The stored SkewShift plugin configuration was invalid and has
                been coerced to <strong>{noneOptionLabel}</strong>.{" "}
                {context.readOnly ? (
                  <>
                    Save this preset as a user preset in OrcaSlicer first to
                    persist a clean setting.
                  </>
                ) : (
                  <>
                    Click <strong>Save</strong> to persist a clean setting.
                  </>
                )}
              </p>
            </AlertDescription>
          </Alert>
        ) : null}

        {hasMissingProfile && snapshot.error === null ? (
          <Alert
            variant="warning"
            role="alert"
            data-testid="missing-profile-alert"
            className="text-foreground"
          >
            <AlertTriangle aria-hidden="true" />
            <AlertTitle>Configured Profile Not Found</AlertTitle>
            <AlertDescription>
              <p className="text-pretty">
                Profile{" "}
                <code className={WARNING_CODE_CLASS}>
                  {savedBinding.missingProfileName}
                </code>{" "}
                was deleted or renamed outside this dialog. Selection has been
                normalized to <strong>{noneOptionLabel}</strong>.{" "}
                {context.readOnly ? (
                  <>
                    Save this preset as a user preset in OrcaSlicer first to
                    update the SkewShift profile.
                  </>
                ) : (
                  <>
                    Click <strong>Save</strong> to persist a clean
                    configuration, or choose another profile below.
                  </>
                )}
              </p>
            </AlertDescription>
          </Alert>
        ) : null}

        {errorMessage !== null ? (
          <Alert variant="destructive" role="alert">
            <AlertCircle aria-hidden="true" />
            <AlertTitle>Action Failed</AlertTitle>
            <AlertDescription>{errorMessage}</AlertDescription>
          </Alert>
        ) : null}

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>{getCardTitle(context)}</CardTitle>
              {isDirty && !context.readOnly ? (
                <Badge
                  variant="outline"
                  data-testid="unsaved-badge"
                  className="border-chart-2/40 bg-chart-2/12 text-warning-accent"
                >
                  Unsaved changes
                </Badge>
              ) : null}
            </div>
            <CardDescription>{getCardDescription(context)}</CardDescription>
          </CardHeader>

          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="skewshift-profile-select">
                {getSelectLabel(context)}
              </Label>
              <Select
                value={draftValue}
                onValueChange={handleSelectChange}
                disabled={controlsDisabled}
              >
                <SelectTrigger
                  id="skewshift-profile-select"
                  className="font-mono"
                  aria-describedby={
                    hasMissingProfile && !context.readOnly
                      ? "normalized-selection-hint"
                      : undefined
                  }
                >
                  <SelectValue>{selectedOptionLabel}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {context.scope === "preset" ? (
                    <SelectItem value={SELECT_INHERIT}>
                      {inheritOptionLabel}
                    </SelectItem>
                  ) : null}
                  <SelectItem value={SELECT_NONE}>{noneOptionLabel}</SelectItem>
                  {sortedProfileNames.map((name) => (
                    <SelectItem key={name} value={encodeProfileValue(name)}>
                      {name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {hasMissingProfile && !context.readOnly ? (
                <p
                  id="normalized-selection-hint"
                  className="text-pretty text-xs text-muted-foreground"
                >
                  Normalized to <strong>{noneOptionLabel}</strong> — this state
                  is unsaved until you click <strong>Save</strong>.
                </p>
              ) : context.scope === "preset" &&
                context.hasPresetOverride &&
                !context.readOnly ? (
                <p className="text-pretty text-xs text-muted-foreground">
                  Choose{" "}
                  <strong className="font-semibold text-foreground">
                    Inherit global default (reset preset override)
                  </strong>{" "}
                  and click <strong>Save</strong>, or use{" "}
                  <strong className="font-semibold text-foreground">
                    Reset Preset Override
                  </strong>{" "}
                  below to restore inheritance.
                </p>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="text-[13px] font-semibold leading-[18px] text-foreground">
                  Active Planes
                </span>
                {isPreviewingUnknownParent ? (
                  <Badge variant="secondary">Inherited</Badge>
                ) : (
                  <PlaneBadges activePlanes={previewBinding.activePlanes} />
                )}
              </div>
              <span
                data-testid="active-planes-readout"
                className="font-mono text-xs tabular-nums text-muted-foreground"
              >
                {factorsReadout}
              </span>
            </div>
          </CardContent>
        </Card>

        {showConflictWarning ? (
          <ConflictWarningAlert
            allowFirmwareSkewCoexistence={
              snapshot.allow_firmware_skew_coexistence
            }
          />
        ) : null}

        <Accordion type="single" collapsible>
          <AccordionItem value="how-to-use">
            <AccordionTrigger>How to Use</AccordionTrigger>
            <AccordionContent>
              <ol className="flex list-inside list-decimal flex-col gap-1.5 text-xs text-muted-foreground">
                <li>
                  Create and save a calibration profile in the{" "}
                  <strong className="font-semibold text-foreground">
                    SkewShift → Calibrate &amp; Models
                  </strong>{" "}
                  tab.
                </li>
                <li>
                  Select that profile above to apply arc-safe skew compensation
                  automatically during G-code export.
                </li>
                <li>
                  To disable compensation{" "}
                  {context.scope === "preset"
                    ? "for this preset"
                    : "globally or test an uncompensated print"}
                  , switch the dropdown to{" "}
                  <strong className="font-semibold text-foreground">
                    {noneOptionLabel}
                  </strong>{" "}
                  and click{" "}
                  <strong className="font-semibold text-foreground">
                    Save
                  </strong>
                  .
                </li>
              </ol>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </main>

      <footer className="sticky bottom-0 z-10 w-full border-t border-border bg-sidebar">
        <div className="mx-auto flex w-full max-w-[680px] flex-wrap items-center justify-between gap-3 px-5 py-3">
          <div className="flex min-w-0 flex-wrap items-center gap-3">
            {context.scope === "preset" ? (
              <Button
                type="button"
                variant="secondary"
                data-testid="reset-preset-override"
                disabled={!canResetOverride}
                onClick={handleResetPresetOverride}
              >
                Reset Preset Override
              </Button>
            ) : null}
            <span
              role="status"
              aria-live="polite"
              className={cn(
                "text-xs",
                saveTimeoutNotice || (isDirty && !context.readOnly)
                  ? "text-warning-accent"
                  : "text-muted-foreground",
              )}
            >
              {footerStatusText}
            </span>
          </div>

          <Button
            type="button"
            data-testid="save-config-btn"
            disabled={!canSave}
            onClick={handleSave}
          >
            {isSaving ? "Saving..." : "Save"}
          </Button>
        </div>
      </footer>
    </div>
  );
}
