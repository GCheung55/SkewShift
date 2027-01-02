import { useEffect, useId, useRef } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type {
  InputMode,
  SkewFactors,
  SkewPlane,
  SkewProfileData,
} from "@/contracts/profiles";
import {
  computeSkewFromAngle,
  computeSkewFromDiagonals,
  MAX_SKEW_DEG,
  validateSkewFactors,
} from "@/lib/skewMath";
import { areProfileDraftsEqual, cn } from "@/lib/utils";

export const ALL_PLANES: readonly SkewPlane[] = ["xy", "xz", "yz"] as const;

export const DIAGONAL_HELPER_COPY =
  "Measure opposite diagonals A–C and B–D across the frame. Optional edge A–D is only needed if X/Y legs differ in length (leaving it blank assumes equal legs).";

export interface DiagonalDraft {
  ac: string;
  bd: string;
  ad: string;
}

export interface ProfileDraft {
  name: string;
  input_mode: InputMode;
  measurements: Record<SkewPlane, DiagonalDraft>;
  angles_deg: Record<SkewPlane, string>;
  factors: {
    s_xy: string;
    s_xz: string;
    s_yz: string;
  };
}

export type DraftToProfileResult =
  | { ok: true; profile: SkewProfileData }
  | { ok: false; field: string; message: string };

export interface PlanePreviewEntry {
  plane: SkewPlane;
  factor: number | null;
  angleDeg: number | null;
  isActive: boolean;
  error: string | null;
  errorField: string | null;
}

const PLANE_LABEL: Record<SkewPlane, string> = {
  xy: "XY",
  xz: "XZ",
  yz: "YZ",
};

const FACTOR_KEY: Record<SkewPlane, keyof SkewFactors> = {
  xy: "s_xy",
  xz: "s_xz",
  yz: "s_yz",
};

function formatNumberDraft(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "";
  }
  return String(value === 0 ? 0 : value);
}

function formatFactorDraft(value: number | null | undefined): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value) ||
    value === 0
  ) {
    return "";
  }
  return String(value);
}

function parseOptionalNumericString(
  raw: string,
  label: string,
): { ok: true; value: number | null } | { ok: false; message: string } {
  const trimmed = raw.trim();
  if (trimmed === "") {
    return { ok: true, value: null };
  }
  const num = Number(trimmed);
  if (!Number.isFinite(num)) {
    return { ok: false, message: `${label} must be a valid finite number.` };
  }
  return { ok: true, value: num === 0 ? 0 : num };
}

function formatSigned(value: number, decimals: number): string {
  const normalized = Math.abs(value) < 10 ** -(decimals + 2) ? 0 : value;
  const sign = normalized >= 0 ? "+" : "";
  return `${sign}${normalized.toFixed(decimals)}`;
}

export function createEmptyProfileDraft(
  inputMode: InputMode = "diagonal",
): ProfileDraft {
  return {
    name: "",
    input_mode: inputMode,
    measurements: {
      xy: { ac: "", bd: "", ad: "" },
      xz: { ac: "", bd: "", ad: "" },
      yz: { ac: "", bd: "", ad: "" },
    },
    angles_deg: {
      xy: "",
      xz: "",
      yz: "",
    },
    factors: {
      s_xy: "",
      s_xz: "",
      s_yz: "",
    },
  };
}

export function profileDataToDraft(
  name: string,
  profile: SkewProfileData,
): ProfileDraft {
  return {
    name,
    input_mode: profile.input_mode,
    measurements: {
      xy: {
        ac: formatNumberDraft(profile.measurements.xy.ac),
        bd: formatNumberDraft(profile.measurements.xy.bd),
        ad: formatNumberDraft(profile.measurements.xy.ad),
      },
      xz: {
        ac: formatNumberDraft(profile.measurements.xz.ac),
        bd: formatNumberDraft(profile.measurements.xz.bd),
        ad: formatNumberDraft(profile.measurements.xz.ad),
      },
      yz: {
        ac: formatNumberDraft(profile.measurements.yz.ac),
        bd: formatNumberDraft(profile.measurements.yz.bd),
        ad: formatNumberDraft(profile.measurements.yz.ad),
      },
    },
    angles_deg: {
      xy: formatNumberDraft(profile.angles_deg.xy),
      xz: formatNumberDraft(profile.angles_deg.xz),
      yz: formatNumberDraft(profile.angles_deg.yz),
    },
    factors: {
      s_xy: formatFactorDraft(profile.factors.s_xy),
      s_xz: formatFactorDraft(profile.factors.s_xz),
      s_yz: formatFactorDraft(profile.factors.s_yz),
    },
  };
}

export function isDraftDirty(
  draft: ProfileDraft,
  baseline: ProfileDraft,
): boolean {
  return !areProfileDraftsEqual(draft, baseline);
}

function evaluatePlane(
  draft: ProfileDraft,
  plane: SkewPlane,
): PlanePreviewEntry {
  const planeLabel = PLANE_LABEL[plane];
  const factorKey = FACTOR_KEY[plane];

  if (draft.input_mode === "diagonal") {
    const raw = draft.measurements[plane];
    const acParsed = parseOptionalNumericString(raw.ac, `${planeLabel} ac`);
    if (!acParsed.ok) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: acParsed.message,
        errorField: `measurements.${plane}.ac`,
      };
    }
    const bdParsed = parseOptionalNumericString(raw.bd, `${planeLabel} bd`);
    if (!bdParsed.ok) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: bdParsed.message,
        errorField: `measurements.${plane}.bd`,
      };
    }
    const adParsed = parseOptionalNumericString(raw.ad, `${planeLabel} ad`);
    if (!adParsed.ok) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: adParsed.message,
        errorField: `measurements.${plane}.ad`,
      };
    }

    if (
      acParsed.value === null &&
      bdParsed.value === null &&
      adParsed.value === null
    ) {
      return {
        plane,
        factor: 0,
        angleDeg: 0,
        isActive: false,
        error: null,
        errorField: null,
      };
    }

    if (acParsed.value === null) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: `${planeLabel} plane requires both ac and bd when configured.`,
        errorField: `measurements.${plane}.ac`,
      };
    }

    if (bdParsed.value === null) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: `${planeLabel} plane requires both ac and bd when configured.`,
        errorField: `measurements.${plane}.bd`,
      };
    }

    try {
      const factor = computeSkewFromDiagonals(
        acParsed.value,
        bdParsed.value,
        adParsed.value,
      );
      const angleDeg = (Math.atan(factor) * 180) / Math.PI;
      return {
        plane,
        factor,
        angleDeg,
        isActive: Math.abs(factor) > 0,
        error: null,
        errorField: null,
      };
    } catch (err) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: err instanceof Error ? err.message : "Invalid measurements.",
        errorField: `measurements.${plane}.ac`,
      };
    }
  }

  if (draft.input_mode === "angle") {
    const parsed = parseOptionalNumericString(
      draft.angles_deg[plane],
      `${planeLabel} angle`,
    );
    if (!parsed.ok) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: parsed.message,
        errorField: `angles_deg.${plane}`,
      };
    }
    if (parsed.value === null) {
      return {
        plane,
        factor: 0,
        angleDeg: 0,
        isActive: false,
        error: null,
        errorField: null,
      };
    }
    try {
      const factor = computeSkewFromAngle(parsed.value);
      return {
        plane,
        factor,
        angleDeg: parsed.value,
        isActive: Math.abs(factor) > 0,
        error: null,
        errorField: null,
      };
    } catch (err) {
      return {
        plane,
        factor: null,
        angleDeg: null,
        isActive: false,
        error: err instanceof Error ? err.message : "Invalid angle.",
        errorField: `angles_deg.${plane}`,
      };
    }
  }

  // Tangent mode
  const parsed = parseOptionalNumericString(
    draft.factors[factorKey],
    factorKey,
  );
  if (!parsed.ok) {
    return {
      plane,
      factor: null,
      angleDeg: null,
      isActive: false,
      error: parsed.message,
      errorField: `factors.${factorKey}`,
    };
  }
  const value = parsed.value ?? 0;
  try {
    validateSkewFactors({
      s_xy: factorKey === "s_xy" ? value : 0,
      s_xz: factorKey === "s_xz" ? value : 0,
      s_yz: factorKey === "s_yz" ? value : 0,
    });
    const angleDeg = (Math.atan(value) * 180) / Math.PI;
    return {
      plane,
      factor: value,
      angleDeg,
      isActive: Math.abs(value) > 0,
      error: null,
      errorField: null,
    };
  } catch (err) {
    return {
      plane,
      factor: null,
      angleDeg: null,
      isActive: false,
      error: err instanceof Error ? err.message : "Invalid tangent factor.",
      errorField: `factors.${factorKey}`,
    };
  }
}

export function computeDraftPreview(
  draft: ProfileDraft,
  enabledPlanes: readonly SkewPlane[],
): PlanePreviewEntry[] {
  return enabledPlanes.map((plane) => evaluatePlane(draft, plane));
}

/**
 * Convert a UI `ProfileDraft` into a validated `SkewProfileData` payload.
 * Hidden planes (not in `enabledPlanes`) are zeroed in the output without
 * mutating the draft, so callers can toggle visible planes non-destructively.
 */
export function draftToProfileData(
  draft: ProfileDraft,
  enabledPlanes: readonly SkewPlane[] = ALL_PLANES,
): DraftToProfileResult {
  const enabledSet = new Set<SkewPlane>(enabledPlanes);
  const measurements: SkewProfileData["measurements"] = {
    xy: { ac: null, bd: null, ad: null },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  };
  const angles_deg: SkewProfileData["angles_deg"] = {
    xy: null,
    xz: null,
    yz: null,
  };
  const factors: SkewFactors = {
    s_xy: 0,
    s_xz: 0,
    s_yz: 0,
  };

  for (const plane of ALL_PLANES) {
    if (!enabledSet.has(plane)) {
      continue;
    }

    const preview = evaluatePlane(draft, plane);
    if (preview.error !== null || preview.factor === null) {
      return {
        ok: false,
        field: preview.errorField ?? "measurements",
        message: preview.error ?? `Invalid ${PLANE_LABEL[plane]} values.`,
      };
    }

    const factorKey = FACTOR_KEY[plane];
    factors[factorKey] = preview.factor;

    if (draft.input_mode === "diagonal") {
      const raw = draft.measurements[plane];
      const ac = parseOptionalNumericString(raw.ac, "ac");
      const bd = parseOptionalNumericString(raw.bd, "bd");
      const ad = parseOptionalNumericString(raw.ad, "ad");
      measurements[plane] = {
        ac: ac.ok ? ac.value : null,
        bd: bd.ok ? bd.value : null,
        ad: ad.ok ? ad.value : null,
      };
    } else if (draft.input_mode === "angle") {
      const angle = parseOptionalNumericString(
        draft.angles_deg[plane],
        "angle",
      );
      angles_deg[plane] = angle.ok ? angle.value : null;
    }
  }

  try {
    validateSkewFactors(factors, MAX_SKEW_DEG);
  } catch (err) {
    return {
      ok: false,
      field: "factors",
      message: err instanceof Error ? err.message : "Skew factor out of range.",
    };
  }

  return {
    ok: true,
    profile: {
      input_mode: draft.input_mode,
      measurements,
      angles_deg,
      factors,
      updated_at: new Date().toISOString(),
    },
  };
}

export interface ProfileEditorFieldsProps {
  draft: ProfileDraft;
  onChange: (next: ProfileDraft) => void;
  visiblePlanes: readonly SkewPlane[];
  errorField?: string | null;
  errorMessage?: string | null;
  errorToken?: number;
  idPrefix?: string;
  showPlaneStatusBadges?: boolean;
  disabled?: boolean;
}

export function ProfileEditorFields({
  draft,
  onChange,
  visiblePlanes,
  errorField = null,
  errorMessage = null,
  errorToken = 0,
  idPrefix,
  showPlaneStatusBadges = true,
  disabled = false,
}: ProfileEditorFieldsProps) {
  const generatedId = useId();
  const prefix = idPrefix ?? `profile-editor-${generatedId}`;

  const nameRef = useRef<HTMLInputElement>(null);
  const inputRefs = useRef<Record<string, HTMLInputElement | null>>({});
  const firstVisiblePlaneRef = useRef<SkewPlane>(visiblePlanes[0] ?? "xy");
  firstVisiblePlaneRef.current = visiblePlanes[0] ?? "xy";

  const previewEntries = computeDraftPreview(draft, visiblePlanes);
  const firstPreviewError = previewEntries.find(
    (entry) => entry.error !== null,
  );
  const activePreviewEntries = previewEntries.filter((entry) => entry.isActive);

  useEffect(() => {
    if (errorToken < 0 || (!errorField && !errorMessage)) {
      return;
    }
    const firstPlane = firstVisiblePlaneRef.current;
    let target: HTMLInputElement | null = null;

    if (errorField === "name") {
      target = nameRef.current;
    } else if (errorField) {
      target = inputRefs.current[errorField] ?? null;
      if (!target && errorField.startsWith("measurements")) {
        target = inputRefs.current[`measurements.${firstPlane}.ac`] ?? null;
      } else if (!target && errorField.startsWith("angles_deg")) {
        target = inputRefs.current[`angles_deg.${firstPlane}`] ?? null;
      } else if (!target && errorField.startsWith("factors")) {
        target = inputRefs.current[`factors.${FACTOR_KEY[firstPlane]}`] ?? null;
      }
    }

    if (target) {
      target.focus();
    } else if (
      errorMessage?.toLowerCase().includes("name") &&
      nameRef.current
    ) {
      nameRef.current.focus();
    }
  }, [errorField, errorMessage, errorToken]);

  function setRef(key: string) {
    return (el: HTMLInputElement | null) => {
      inputRefs.current[key] = el;
    };
  }

  function updateDiagonal(
    plane: SkewPlane,
    key: keyof DiagonalDraft,
    value: string,
  ) {
    onChange({
      ...draft,
      measurements: {
        ...draft.measurements,
        [plane]: {
          ...draft.measurements[plane],
          [key]: value,
        },
      },
    });
  }

  function updateAngle(plane: SkewPlane, value: string) {
    onChange({
      ...draft,
      angles_deg: {
        ...draft.angles_deg,
        [plane]: value,
      },
    });
  }

  function updateTangent(plane: SkewPlane, value: string) {
    const factorKey = FACTOR_KEY[plane];
    onChange({
      ...draft,
      factors: {
        ...draft.factors,
        [factorKey]: value,
      },
    });
  }

  const nameId = `${prefix}-name`;
  const nameHelpId = `${prefix}-name-help`;
  const nameErrorId = `${prefix}-name-error`;
  const modeId = `${prefix}-input-mode`;

  const isNameInvalid = errorField === "name";
  const matchedSpecificField =
    errorField === "name" ||
    visiblePlanes.some((plane) => {
      if (draft.input_mode === "diagonal") {
        return (
          errorField === `measurements.${plane}.ac` ||
          errorField === `measurements.${plane}.bd` ||
          errorField === `measurements.${plane}.ad`
        );
      }
      if (draft.input_mode === "angle") {
        return errorField === `angles_deg.${plane}`;
      }
      return errorField === `factors.${FACTOR_KEY[plane]}`;
    });

  return (
    <div data-slot="profile-editor-fields" className="flex flex-col gap-5">
      {/* Profile Name & Input Mode */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:max-w-md">
          <Label htmlFor={nameId}>Profile Name</Label>
          <Input
            ref={nameRef}
            id={nameId}
            type="text"
            value={draft.name}
            disabled={disabled}
            placeholder="X1C-Workshop-01"
            aria-invalid={isNameInvalid || undefined}
            aria-describedby={
              isNameInvalid && errorMessage
                ? `${nameHelpId} ${nameErrorId}`
                : nameHelpId
            }
            onChange={(event) =>
              onChange({ ...draft, name: event.target.value })
            }
            className="font-mono"
          />
          <p id={nameHelpId} className="text-xs text-muted-foreground">
            1–80 printable characters, unique case-insensitively
          </p>
          {isNameInvalid && errorMessage ? (
            <p
              id={nameErrorId}
              role="alert"
              className="text-xs font-medium text-destructive-text"
            >
              {errorMessage}
            </p>
          ) : null}
        </div>

        <div className="flex flex-col gap-1.5 sm:w-[220px] sm:shrink-0">
          <Label htmlFor={modeId}>Input Mode</Label>
          <Select
            value={draft.input_mode}
            disabled={disabled}
            onValueChange={(value) =>
              onChange({ ...draft, input_mode: value as InputMode })
            }
          >
            <SelectTrigger id={modeId}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="diagonal">Diagonal (AC / BD / AD)</SelectItem>
              <SelectItem value="angle">Angle</SelectItem>
              <SelectItem value="tangent">Tangent</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {/* Unmapped host/validation error banner */}
      {errorMessage && !matchedSpecificField ? (
        <Alert variant="destructive">
          <AlertDescription>{errorMessage}</AlertDescription>
        </Alert>
      ) : null}

      {/* Per-Plane Inputs */}
      <div className="flex flex-col gap-4">
        {visiblePlanes.map((plane, idx) => {
          const entry = previewEntries[idx];
          const planeLabel = PLANE_LABEL[plane];
          const factorKey = FACTOR_KEY[plane];

          return (
            <div
              key={plane}
              data-testid={`plane-inputs-${plane}`}
              className={cn(
                "flex flex-col gap-3",
                idx > 0 && "border-t border-border pt-4",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-foreground">
                  {planeLabel} Plane{plane !== "xy" ? " (optional)" : ""}
                </span>
                {showPlaneStatusBadges ? (
                  <Badge variant={entry.isActive ? "active" : "secondary"}>
                    {entry.isActive ? "Active" : "Unconfigured"}
                  </Badge>
                ) : null}
              </div>

              {draft.input_mode === "diagonal" ? (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {(
                    [
                      { key: "ac", label: "Diagonal A–C", code: "ac" },
                      { key: "bd", label: "Diagonal B–D", code: "bd" },
                      { key: "ad", label: "Edge A–D", code: "ad, opt." },
                    ] as const
                  ).map(({ key, label, code }) => {
                    const fieldKey = `measurements.${plane}.${key}`;
                    const fieldId = `${prefix}-${plane}-${key}`;
                    const fieldErrId = `${fieldId}-error`;
                    const isHostErr = errorField === fieldKey;
                    const isLiveErr =
                      !errorMessage && entry.errorField === fieldKey;
                    const shownErr = isHostErr
                      ? errorMessage
                      : isLiveErr
                        ? entry.error
                        : null;

                    return (
                      <div key={key} className="flex flex-col gap-1.5">
                        <Label
                          htmlFor={fieldId}
                          className="text-xs font-medium text-muted-foreground"
                        >
                          <span>
                            {label} (
                            <code className="font-mono text-foreground">
                              {code}
                            </code>
                            )
                          </span>
                        </Label>
                        <div className="flex items-stretch">
                          <Input
                            ref={setRef(fieldKey)}
                            id={fieldId}
                            type="number"
                            inputMode="decimal"
                            step="any"
                            disabled={disabled}
                            placeholder="—"
                            value={draft.measurements[plane][key]}
                            aria-invalid={shownErr !== null || undefined}
                            aria-describedby={
                              shownErr !== null ? fieldErrId : undefined
                            }
                            onChange={(event) =>
                              updateDiagonal(plane, key, event.target.value)
                            }
                            className="rounded-r-none border-r-0 font-mono tabular-nums"
                          />
                          <span className="flex shrink-0 select-none items-center rounded-r-sm border border-input bg-muted px-2 font-mono text-xs text-muted-foreground">
                            mm
                          </span>
                        </div>
                        {shownErr !== null ? (
                          <p
                            id={fieldErrId}
                            role="alert"
                            className="text-xs font-medium text-destructive-text"
                          >
                            {shownErr}
                          </p>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              ) : draft.input_mode === "angle" ? (
                (() => {
                  const fieldKey = `angles_deg.${plane}`;
                  const fieldId = `${prefix}-${plane}-angle`;
                  const fieldErrId = `${fieldId}-error`;
                  const isHostErr = errorField === fieldKey;
                  const isLiveErr =
                    !errorMessage && entry.errorField === fieldKey;
                  const shownErr = isHostErr
                    ? errorMessage
                    : isLiveErr
                      ? entry.error
                      : null;

                  return (
                    <div className="flex max-w-xs flex-col gap-1.5">
                      <Label
                        htmlFor={fieldId}
                        className="text-xs font-medium text-muted-foreground"
                      >
                        <span>
                          Skew Angle (
                          <code className="font-mono text-foreground">
                            &theta;_{plane}
                          </code>
                          )
                        </span>
                      </Label>
                      <div className="flex items-stretch">
                        <Input
                          ref={setRef(fieldKey)}
                          id={fieldId}
                          type="number"
                          inputMode="decimal"
                          step="any"
                          disabled={disabled}
                          placeholder="0.000"
                          value={draft.angles_deg[plane]}
                          aria-invalid={shownErr !== null || undefined}
                          aria-describedby={
                            shownErr !== null ? fieldErrId : undefined
                          }
                          onChange={(event) =>
                            updateAngle(plane, event.target.value)
                          }
                          className="rounded-r-none border-r-0 font-mono tabular-nums"
                        />
                        <span className="flex shrink-0 select-none items-center rounded-r-sm border border-input bg-muted px-2 font-mono text-xs text-muted-foreground">
                          deg
                        </span>
                      </div>
                      {shownErr !== null ? (
                        <p
                          id={fieldErrId}
                          role="alert"
                          className="text-xs font-medium text-destructive-text"
                        >
                          {shownErr}
                        </p>
                      ) : null}
                    </div>
                  );
                })()
              ) : (
                (() => {
                  const fieldKey = `factors.${factorKey}`;
                  const fieldId = `${prefix}-${plane}-tangent`;
                  const fieldErrId = `${fieldId}-error`;
                  const isHostErr = errorField === fieldKey;
                  const isLiveErr =
                    !errorMessage && entry.errorField === fieldKey;
                  const shownErr = isHostErr
                    ? errorMessage
                    : isLiveErr
                      ? entry.error
                      : null;

                  return (
                    <div className="flex max-w-xs flex-col gap-1.5">
                      <Label
                        htmlFor={fieldId}
                        className="text-xs font-medium text-muted-foreground"
                      >
                        <span>
                          Tangent Factor (
                          <code className="font-mono text-foreground">
                            {factorKey} = tan(&theta;)
                          </code>
                          )
                        </span>
                      </Label>
                      <Input
                        ref={setRef(fieldKey)}
                        id={fieldId}
                        type="number"
                        inputMode="decimal"
                        step="any"
                        disabled={disabled}
                        placeholder="0.000000"
                        value={draft.factors[factorKey]}
                        aria-invalid={shownErr !== null || undefined}
                        aria-describedby={
                          shownErr !== null ? fieldErrId : undefined
                        }
                        onChange={(event) =>
                          updateTangent(plane, event.target.value)
                        }
                        className="font-mono tabular-nums"
                      />
                      {shownErr !== null ? (
                        <p
                          id={fieldErrId}
                          role="alert"
                          className="text-xs font-medium text-destructive-text"
                        >
                          {shownErr}
                        </p>
                      ) : null}
                    </div>
                  );
                })()
              )}
            </div>
          );
        })}

        {draft.input_mode === "diagonal" ? (
          <p className="text-xs leading-relaxed text-muted-foreground">
            {DIAGONAL_HELPER_COPY}
          </p>
        ) : null}
      </div>

      {/* Live Computed Skew Preview Bar */}
      <div
        data-testid="skew-preview-bar"
        className="flex flex-wrap items-center justify-between gap-3 rounded-sm border border-border bg-muted px-3.5 py-2.5"
      >
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {activePreviewEntries.length > 0 ? (
              activePreviewEntries.map((entry) => (
                <Badge key={entry.plane} variant="active" className="font-mono">
                  {PLANE_LABEL[entry.plane]} Active
                </Badge>
              ))
            ) : (
              <Badge variant="secondary">No active skew</Badge>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs tabular-nums text-foreground">
            {previewEntries.map((entry) => (
              <span key={entry.plane} className="inline-flex gap-2">
                <span>
                  {FACTOR_KEY[entry.plane]} ={" "}
                  {entry.factor !== null ? formatSigned(entry.factor, 6) : "—"}
                </span>
                <span>
                  &theta;_{entry.plane} ={" "}
                  {entry.angleDeg !== null
                    ? `${formatSigned(entry.angleDeg, 3)}°`
                    : "—"}
                </span>
              </span>
            ))}
          </div>
        </div>
        {firstPreviewError ? (
          <span className="text-xs font-medium text-destructive-text">
            {firstPreviewError.error}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">
            Within &plusmn;{MAX_SKEW_DEG.toFixed(1)}&deg; limit
          </span>
        )}
      </div>
    </div>
  );
}
