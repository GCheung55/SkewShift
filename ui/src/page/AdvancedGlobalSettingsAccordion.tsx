import { useEffect, useId, useRef, useState } from "react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  GLOBAL_SETTINGS_BOUNDS,
  type GlobalPostProcessorSettings,
} from "@/contracts/profiles";

export type GlobalSettingsFieldKey = keyof GlobalPostProcessorSettings;

const GLOBAL_SETTINGS_FIELDS: ReadonlySet<string> = new Set([
  "arc_tolerance_mm",
  "arc_min_segment_mm",
  "out_of_bounds_policy",
  "allow_firmware_skew_coexistence",
]);

export function isGlobalSettingsField(
  field: string | null | undefined,
): field is GlobalSettingsFieldKey {
  return typeof field === "string" && GLOBAL_SETTINGS_FIELDS.has(field);
}

export interface GlobalSettingsDraft {
  arc_tolerance_mm: string;
  arc_min_segment_mm: string;
  out_of_bounds_policy: string;
  allow_firmware_skew_coexistence: boolean;
}

export type GlobalSettingsValidationResult =
  | { ok: true; value: GlobalPostProcessorSettings }
  | { ok: false; field: GlobalSettingsFieldKey; message: string };

export function globalSettingsToDraft(
  settings: GlobalPostProcessorSettings,
): GlobalSettingsDraft {
  return {
    arc_tolerance_mm: String(settings.arc_tolerance_mm),
    arc_min_segment_mm: String(settings.arc_min_segment_mm),
    out_of_bounds_policy: settings.out_of_bounds_policy,
    allow_firmware_skew_coexistence: Boolean(
      settings.allow_firmware_skew_coexistence,
    ),
  };
}

export function areGlobalSettingsDraftsEqual(
  a: GlobalSettingsDraft,
  b: GlobalSettingsDraft,
): boolean {
  const parseNum = (raw: string): number | null => {
    const trimmed = raw.trim();
    if (trimmed === "") {
      return null;
    }
    const n = Number(trimmed);
    return Number.isFinite(n) ? (n === 0 ? 0 : n) : null;
  };
  return (
    parseNum(a.arc_tolerance_mm) === parseNum(b.arc_tolerance_mm) &&
    parseNum(a.arc_min_segment_mm) === parseNum(b.arc_min_segment_mm) &&
    a.out_of_bounds_policy === b.out_of_bounds_policy &&
    a.allow_firmware_skew_coexistence === b.allow_firmware_skew_coexistence
  );
}

export function validateGlobalSettingsDraft(
  draft: GlobalSettingsDraft,
): GlobalSettingsValidationResult {
  const tolRaw = draft.arc_tolerance_mm.trim();
  const tol = tolRaw === "" ? Number.NaN : Number(tolRaw);
  const tolBounds = GLOBAL_SETTINGS_BOUNDS.arc_tolerance_mm;
  if (!Number.isFinite(tol) || tol < tolBounds.min || tol > tolBounds.max) {
    return {
      ok: false,
      field: "arc_tolerance_mm",
      message: `arc_tolerance_mm must be between ${tolBounds.min} and ${tolBounds.max} mm.`,
    };
  }

  const segRaw = draft.arc_min_segment_mm.trim();
  const seg = segRaw === "" ? Number.NaN : Number(segRaw);
  const segBounds = GLOBAL_SETTINGS_BOUNDS.arc_min_segment_mm;
  if (!Number.isFinite(seg) || seg < segBounds.min || seg > segBounds.max) {
    return {
      ok: false,
      field: "arc_min_segment_mm",
      message: `arc_min_segment_mm must be between ${segBounds.min} and ${segBounds.max} mm.`,
    };
  }

  if (
    draft.out_of_bounds_policy !== "error" &&
    draft.out_of_bounds_policy !== "log"
  ) {
    return {
      ok: false,
      field: "out_of_bounds_policy",
      message: 'out_of_bounds_policy must be "error" or "log".',
    };
  }

  return {
    ok: true,
    value: {
      arc_tolerance_mm: tol,
      arc_min_segment_mm: seg,
      out_of_bounds_policy: draft.out_of_bounds_policy,
      allow_firmware_skew_coexistence: Boolean(
        draft.allow_firmware_skew_coexistence,
      ),
    },
  };
}

export interface AdvancedGlobalSettingsAccordionProps {
  globalSettings: GlobalPostProcessorSettings;
  onSaveGlobalSettings: (settings: GlobalPostProcessorSettings) => void;
  hostError?: { code: string; message: string; field: string | null } | null;
}

export function AdvancedGlobalSettingsAccordion({
  globalSettings,
  onSaveGlobalSettings,
  hostError = null,
}: AdvancedGlobalSettingsAccordionProps) {
  const idPrefix = useId();
  const [draft, setDraft] = useState<GlobalSettingsDraft>(() =>
    globalSettingsToDraft(globalSettings),
  );
  const [baseline, setBaseline] = useState<GlobalSettingsDraft>(() =>
    globalSettingsToDraft(globalSettings),
  );
  const [localError, setLocalError] = useState<{
    field: GlobalSettingsFieldKey | null;
    message: string;
    token: number;
  } | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [hostErrorDismissed, setHostErrorDismissed] = useState(false);
  const [hostErrorToken, setHostErrorToken] = useState(0);

  const hasInitialGlobalError =
    hostError !== null &&
    (hostError.field === null || isGlobalSettingsField(hostError.field));
  const [openValue, setOpenValue] = useState<string>(
    hasInitialGlobalError ? "global-settings" : "",
  );

  const draftRef = useRef(draft);
  draftRef.current = draft;
  const pendingSavedRef = useRef<GlobalPostProcessorSettings | null>(null);
  const errorTokenRef = useRef(0);
  const tolRef = useRef<HTMLInputElement>(null);
  const segRef = useRef<HTMLInputElement>(null);
  const policyRef = useRef<HTMLButtonElement>(null);
  const coexistRef = useRef<HTMLInputElement>(null);

  const isDirty = !areGlobalSettingsDraftsEqual(draft, baseline);

  useEffect(() => {
    const incoming = globalSettingsToDraft(globalSettings);
    const pending = pendingSavedRef.current;

    if (pending) {
      const pendingDraft = globalSettingsToDraft(pending);
      if (areGlobalSettingsDraftsEqual(incoming, pendingDraft)) {
        pendingSavedRef.current = null;
        setBaseline(incoming);
        if (areGlobalSettingsDraftsEqual(draftRef.current, pendingDraft)) {
          setDraft(incoming);
          setStatusMessage("Global settings saved.");
        }
        setLocalError(null);
        return;
      }
    }

    if (!isDirty) {
      setDraft(incoming);
      setBaseline(incoming);
    }
  }, [globalSettings, isDirty]);

  useEffect(() => {
    if (hostError) {
      setHostErrorDismissed(false);
      pendingSavedRef.current = null;
      if (hostError.field === null || isGlobalSettingsField(hostError.field)) {
        setOpenValue("global-settings");
        setHostErrorToken((prev) => prev + 1);
      }
    }
  }, [hostError]);

  const activeError =
    localError !== null
      ? localError
      : hostError &&
          !hostErrorDismissed &&
          isGlobalSettingsField(hostError.field)
        ? {
            field: hostError.field,
            message: hostError.message,
            token: hostErrorToken,
          }
        : hostError && !hostErrorDismissed && hostError.field === null
          ? { field: null, message: hostError.message, token: hostErrorToken }
          : null;

  useEffect(() => {
    const token = activeError?.token ?? 0;
    if (token < 0 || !activeError?.field || openValue !== "global-settings") {
      return;
    }
    if (activeError.field === "arc_tolerance_mm") {
      tolRef.current?.focus();
    } else if (activeError.field === "arc_min_segment_mm") {
      segRef.current?.focus();
    } else if (activeError.field === "out_of_bounds_policy") {
      policyRef.current?.focus();
    } else if (activeError.field === "allow_firmware_skew_coexistence") {
      coexistRef.current?.focus();
    }
  }, [activeError?.field, activeError?.token, openValue]);

  function updateDraft(patch: Partial<GlobalSettingsDraft>) {
    setDraft((prev) => ({ ...prev, ...patch }));
    setLocalError(null);
    setStatusMessage(null);
    setHostErrorDismissed(true);
  }

  function handleSave() {
    const result = validateGlobalSettingsDraft(draft);
    if (!result.ok) {
      errorTokenRef.current += 1;
      setLocalError({
        field: result.field,
        message: result.message,
        token: errorTokenRef.current,
      });
      setStatusMessage(null);
      return;
    }

    setLocalError(null);
    setHostErrorDismissed(true);
    setStatusMessage(null);
    pendingSavedRef.current = result.value;
    onSaveGlobalSettings(result.value);
  }

  const tolId = `${idPrefix}-arc-tolerance`;
  const tolErrId = `${tolId}-error`;
  const segId = `${idPrefix}-arc-min-segment`;
  const segErrId = `${segId}-error`;
  const policyId = `${idPrefix}-oob-policy`;
  const policyErrId = `${policyId}-error`;
  const coexistId = `${idPrefix}-allow-coexistence`;
  const coexistErrId = `${coexistId}-error`;

  const tolError =
    activeError?.field === "arc_tolerance_mm" ? activeError.message : null;
  const segError =
    activeError?.field === "arc_min_segment_mm" ? activeError.message : null;
  const policyError =
    activeError?.field === "out_of_bounds_policy" ? activeError.message : null;
  const coexistError =
    activeError?.field === "allow_firmware_skew_coexistence"
      ? activeError.message
      : null;
  const unmappedError =
    activeError && activeError.field === null ? activeError.message : null;

  return (
    <Accordion
      type="single"
      collapsible
      value={openValue}
      onValueChange={setOpenValue}
      data-testid="advanced-global-settings-accordion"
    >
      <AccordionItem value="global-settings">
        <AccordionTrigger>
          <div className="flex min-w-0 flex-col gap-0.5 text-left">
            <span className="text-sm font-semibold text-foreground">
              Advanced Post-Processor Settings
            </span>
            <span className="text-xs font-normal text-muted-foreground">
              Applies globally across all profiles (
              <code className="font-mono text-foreground">
                arc_tolerance_mm
              </code>
              ,{" "}
              <code className="font-mono text-foreground">
                arc_min_segment_mm
              </code>
              ,{" "}
              <code className="font-mono text-foreground">
                out_of_bounds_policy
              </code>
              ,{" "}
              <code className="font-mono text-foreground">
                allow_firmware_skew_coexistence
              </code>
              ).
            </span>
          </div>
        </AccordionTrigger>
        <AccordionContent className="flex flex-col gap-4">
          {unmappedError ? (
            <Alert variant="destructive">
              <AlertDescription>{unmappedError}</AlertDescription>
            </Alert>
          ) : null}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor={tolId} className="font-mono text-xs">
                arc_tolerance_mm
              </Label>
              <Input
                ref={tolRef}
                id={tolId}
                type="number"
                inputMode="decimal"
                step="0.001"
                value={draft.arc_tolerance_mm}
                aria-invalid={tolError !== null || undefined}
                aria-describedby={tolError !== null ? tolErrId : undefined}
                onChange={(event) =>
                  updateDraft({ arc_tolerance_mm: event.target.value })
                }
                className="font-mono tabular-nums"
              />
              <span className="text-[11px] text-muted-foreground">
                Range: {GLOBAL_SETTINGS_BOUNDS.arc_tolerance_mm.min}–
                {GLOBAL_SETTINGS_BOUNDS.arc_tolerance_mm.max} mm
              </span>
              {tolError !== null ? (
                <p
                  id={tolErrId}
                  role="alert"
                  className="text-xs font-medium text-destructive-text"
                >
                  {tolError}
                </p>
              ) : null}
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor={segId} className="font-mono text-xs">
                arc_min_segment_mm
              </Label>
              <Input
                ref={segRef}
                id={segId}
                type="number"
                inputMode="decimal"
                step="0.01"
                value={draft.arc_min_segment_mm}
                aria-invalid={segError !== null || undefined}
                aria-describedby={segError !== null ? segErrId : undefined}
                onChange={(event) =>
                  updateDraft({ arc_min_segment_mm: event.target.value })
                }
                className="font-mono tabular-nums"
              />
              <span className="text-[11px] text-muted-foreground">
                Range: {GLOBAL_SETTINGS_BOUNDS.arc_min_segment_mm.min}–
                {GLOBAL_SETTINGS_BOUNDS.arc_min_segment_mm.max} mm
              </span>
              {segError !== null ? (
                <p
                  id={segErrId}
                  role="alert"
                  className="text-xs font-medium text-destructive-text"
                >
                  {segError}
                </p>
              ) : null}
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor={policyId} className="font-mono text-xs">
                out_of_bounds_policy
              </Label>
              <Select
                value={draft.out_of_bounds_policy}
                onValueChange={(value) =>
                  updateDraft({ out_of_bounds_policy: value })
                }
              >
                <SelectTrigger
                  ref={policyRef}
                  id={policyId}
                  aria-invalid={policyError !== null || undefined}
                  aria-describedby={
                    policyError !== null ? policyErrId : undefined
                  }
                  className="font-mono"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="error">error</SelectItem>
                  <SelectItem value="log">log</SelectItem>
                </SelectContent>
              </Select>
              <span className="text-[11px] text-muted-foreground">
                Fail slice or log warning when sheared moves exit printable area
              </span>
              {policyError !== null ? (
                <p
                  id={policyErrId}
                  role="alert"
                  className="text-xs font-medium text-destructive-text"
                >
                  {policyError}
                </p>
              ) : null}
            </div>

            <div className="flex items-start gap-2.5 pt-1 sm:pt-6">
              <input
                ref={coexistRef}
                id={coexistId}
                type="checkbox"
                checked={draft.allow_firmware_skew_coexistence}
                aria-invalid={coexistError !== null || undefined}
                aria-describedby={
                  coexistError !== null ? coexistErrId : undefined
                }
                onChange={(event) =>
                  updateDraft({
                    allow_firmware_skew_coexistence: event.target.checked,
                  })
                }
                className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded-sm border border-input accent-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <div className="flex flex-col gap-0.5">
                <Label
                  htmlFor={coexistId}
                  className="cursor-pointer font-mono text-xs"
                >
                  allow_firmware_skew_coexistence
                </Label>
                <span className="text-[11px] text-muted-foreground">
                  Permit preamble firmware skew commands at slice time without
                  RecoverableError.
                </span>
                {coexistError !== null ? (
                  <p
                    id={coexistErrId}
                    role="alert"
                    className="text-xs font-medium text-destructive-text"
                  >
                    {coexistError}
                  </p>
                ) : null}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
            <span
              role="status"
              aria-live="polite"
              className="text-xs font-medium text-ss-default-badge-fg"
            >
              {statusMessage ?? (isDirty ? "Unsaved global settings" : "")}
            </span>
            <Button type="button" onClick={handleSave}>
              Save Global Settings
            </Button>
          </div>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}
