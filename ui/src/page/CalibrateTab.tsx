import { BookOpen, Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  createEmptyProfileDraft,
  draftToProfileData,
  isDraftDirty,
  type ProfileDraft,
  ProfileEditorFields,
} from "@/components/ProfileEditorFields";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  CALIBRATION_MODELS,
  CALIBRATION_MODELS_BY_ID,
  type CalibrationModelId,
  type SkewPlane,
  type SkewProfileData,
} from "@/contracts/profiles";
import {
  hasCaseInsensitiveCollision,
  validateProfileName,
} from "@/lib/collision";
import { cn } from "@/lib/utils";

const COPY_FEEDBACK_DURATION_MS = 2500;

const STL_FILENAMES: Record<SkewPlane, string> = {
  xy: "calibration_xy_100mm.stl",
  xz: "calibration_xz_100mm.stl",
  yz: "calibration_yz_100mm.stl",
};

const PLANE_LABEL: Record<SkewPlane, string> = {
  xy: "XY",
  xz: "XZ",
  yz: "YZ",
};

export interface CalibrateTabProps {
  profiles: Record<string, SkewProfileData>;
  stlPaths: Record<SkewPlane, string> | null;
  onExportStls: () => void;
  onSaveProfile: (payload: {
    name: string;
    previous_name: null;
    profile: SkewProfileData;
    allow_overwrite: false;
  }) => void;
  onViewGuide: (guideSectionId: string) => void;
  onDirtyChange?: (isDirty: boolean) => void;
  hostError?: { code: string; message: string; field: string | null } | null;
  saveCounter?: number;
}

interface StlPathRowProps {
  plane: SkewPlane;
  path: string;
}

function StlPathRow({ plane, path }: StlPathRowProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isMountedRef = useRef(true);
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">(
    "idle",
  );

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopy() {
    let copied = false;

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(path);
        copied = true;
      }
    } catch {
      copied = false;
    }

    if (!isMountedRef.current) {
      return;
    }

    if (!copied) {
      const input = inputRef.current;
      if (input) {
        input.focus();
        input.select();
        try {
          copied = document.execCommand("copy");
        } catch {
          copied = false;
        }
      }
    }

    if (!isMountedRef.current) {
      return;
    }

    setCopyStatus(copied ? "copied" : "failed");

    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
    }
    timerRef.current = setTimeout(() => {
      if (!isMountedRef.current) {
        return;
      }
      setCopyStatus("idle");
      timerRef.current = null;
    }, COPY_FEEDBACK_DURATION_MS);
  }

  const planeLabel = PLANE_LABEL[plane];

  return (
    <div
      data-testid="stl-path-row"
      className="flex min-w-0 flex-col gap-1.5 sm:flex-row sm:items-center"
    >
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <Badge variant="active" className="shrink-0 font-mono">
          {planeLabel}
        </Badge>
        <Input
          ref={inputRef}
          type="text"
          readOnly
          aria-label={`${planeLabel} calibration STL path`}
          value={path}
          onFocus={(event) => event.currentTarget.select()}
          className="min-w-0 flex-1 font-mono text-xs text-muted-foreground"
        />
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <span
          role="status"
          aria-live="polite"
          className={cn(
            "text-[11px] font-medium",
            copyStatus === "idle" && "sr-only",
            copyStatus === "copied" && "text-ss-default-badge-fg",
            copyStatus === "failed" && "text-destructive-text",
          )}
        >
          {copyStatus === "copied"
            ? `${planeLabel} path copied`
            : copyStatus === "failed"
              ? `Failed to copy ${planeLabel} path`
              : ""}
        </span>
        <Button type="button" variant="secondary" onClick={handleCopy}>
          {copyStatus === "copied" ? (
            <Check aria-hidden="true" />
          ) : (
            <Copy aria-hidden="true" />
          )}
          <span>{copyStatus === "copied" ? "Copied" : "Copy Path"}</span>
        </Button>
      </div>
    </div>
  );
}

export function CalibrateTab({
  profiles,
  stlPaths,
  onExportStls,
  onSaveProfile,
  onViewGuide,
  onDirtyChange,
  hostError = null,
  saveCounter = 0,
}: CalibrateTabProps) {
  const [selectedModelId, setSelectedModelId] =
    useState<CalibrationModelId>("xy_frame");
  const [draft, setDraft] = useState<ProfileDraft>(() =>
    createEmptyProfileDraft("diagonal"),
  );
  const [baseline, setBaseline] = useState<ProfileDraft>(() =>
    createEmptyProfileDraft("diagonal"),
  );
  const [localError, setLocalError] = useState<{
    field: string | null;
    message: string;
    token: number;
  } | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [hostErrorDismissed, setHostErrorDismissed] = useState(false);

  const prevSaveCounterRef = useRef(saveCounter);
  const errorTokenRef = useRef(0);

  const activeModel = CALIBRATION_MODELS_BY_ID[selectedModelId];
  const isDirty = isDraftDirty(draft, baseline);

  useEffect(() => {
    onDirtyChange?.(isDirty);
  }, [isDirty, onDirtyChange]);

  useEffect(() => {
    if (hostError) {
      setHostErrorDismissed(false);
    }
  }, [hostError]);

  useEffect(() => {
    if (saveCounter !== prevSaveCounterRef.current) {
      prevSaveCounterRef.current = saveCounter;
      const reset = createEmptyProfileDraft(draft.input_mode);
      setDraft(reset);
      setBaseline(reset);
      setLocalError(null);
      setStatusMessage("Profile saved.");
    }
  }, [saveCounter, draft.input_mode]);

  function handleDraftChange(next: ProfileDraft) {
    setDraft(next);
    setLocalError(null);
    setStatusMessage(null);
    setHostErrorDismissed(true);
  }

  function handleClear() {
    const reset = createEmptyProfileDraft(draft.input_mode);
    setDraft(reset);
    setBaseline(reset);
    setLocalError(null);
    setStatusMessage(null);
    setHostErrorDismissed(true);
  }

  function reportLocalError(field: string | null, message: string) {
    errorTokenRef.current += 1;
    setLocalError({ field, message, token: errorTokenRef.current });
    setStatusMessage(null);
  }

  function handleSave() {
    const nameResult = validateProfileName(draft.name);
    if (!nameResult.ok) {
      reportLocalError("name", nameResult.error);
      return;
    }

    if (hasCaseInsensitiveCollision(nameResult.value, Object.keys(profiles))) {
      reportLocalError(
        "name",
        `A profile named "${nameResult.value}" already exists (names are unique case-insensitively).`,
      );
      return;
    }

    const converted = draftToProfileData(draft, activeModel.planes);
    if (!converted.ok) {
      reportLocalError(converted.field, converted.message);
      return;
    }

    setLocalError(null);
    setHostErrorDismissed(true);
    setStatusMessage(null);
    onSaveProfile({
      name: nameResult.value,
      previous_name: null,
      profile: converted.profile,
      allow_overwrite: false,
    });
  }

  const effectiveError =
    localError !== null
      ? {
          field: localError.field,
          message: localError.message,
          token: localError.token,
        }
      : hostError && !hostErrorDismissed
        ? {
            field: hostError.field,
            message: hostError.message,
            token: 0,
          }
        : null;

  const visibleStlEntries = activeModel.stlKeys
    .map((plane) => {
      const path = stlPaths?.[plane];
      return path ? { plane, path } : null;
    })
    .filter((entry): entry is { plane: SkewPlane; path: string } =>
      Boolean(entry),
    );

  return (
    <div data-slot="calibrate-tab" className="flex flex-col gap-6">
      {/* Calibration Model Selection */}
      <section
        aria-labelledby="calibrate-model-heading"
        className="flex flex-col gap-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2
            id="calibrate-model-heading"
            className="text-sm font-semibold text-foreground"
          >
            Calibration Model Selection
          </h2>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => onViewGuide(activeModel.guideSectionId)}
          >
            <BookOpen aria-hidden="true" />
            <span>View guide</span>
          </Button>
        </div>

        <div className="grid grid-cols-1 items-stretch gap-4 md:grid-cols-3">
          {CALIBRATION_MODELS.map((model) => {
            const isSelected = model.id === selectedModelId;
            return (
              <button
                key={model.id}
                type="button"
                data-model-id={model.id}
                aria-pressed={isSelected}
                onClick={() => setSelectedModelId(model.id)}
                className={cn(
                  "flex h-full cursor-pointer flex-col justify-between gap-3 rounded-lg p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  isSelected
                    ? "border-2 border-ring bg-ring/10"
                    : "border border-border bg-card hover:bg-muted/60",
                )}
              >
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-foreground">
                      {model.label}
                    </span>
                    {isSelected ? (
                      <Badge variant="active" className="shrink-0">
                        Selected
                      </Badge>
                    ) : null}
                  </div>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    {model.description}
                  </p>
                </div>
                <div className="flex flex-col gap-1 border-t border-border pt-2">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                    {model.stlKeys.length === 1 ? "Mapped STL" : "Mapped STLs"}
                  </span>
                  {model.id === "full_3plane_block" ? (
                    <span className="text-xs text-foreground">
                      All 3 single-plane STLs (or external 3-plane block)
                    </span>
                  ) : (
                    <div className="flex flex-col gap-0.5">
                      {model.stlKeys.map((k) => (
                        <code
                          key={k}
                          className="break-words font-mono text-xs text-foreground"
                        >
                          {STL_FILENAMES[k]}
                        </code>
                      ))}
                    </div>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* Prepare / Copy Calibration STL Paths */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <CardTitle>Prepare / Copy Calibration STL Paths</CardTitle>
            <CardDescription>
              Materialize bundled 100 mm STL files into plugin storage, then
              drag or use{" "}
              <strong className="font-semibold text-foreground">
                File &rarr; Import
              </strong>{" "}
              onto the OrcaSlicer build plate.
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="secondary"
            onClick={onExportStls}
            className="shrink-0"
          >
            Prepare STL Paths
          </Button>
        </CardHeader>
        <CardContent>
          {visibleStlEntries.length > 0 ? (
            <div className="flex flex-col gap-2">
              {visibleStlEntries.map(({ plane, path }) => (
                <StlPathRow key={plane} plane={plane} path={path} />
              ))}
            </div>
          ) : (
            <p className="rounded-sm border border-border bg-muted px-3 py-2 text-xs text-muted-foreground">
              Click{" "}
              <strong className="font-semibold text-foreground">
                Prepare STL Paths
              </strong>{" "}
              to materialize the{" "}
              {activeModel.stlKeys.map((p) => PLANE_LABEL[p]).join(", ")} 100 mm
              calibration STL file(s) and reveal copyable paths.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Calibration Measurements & Live Preview */}
      <Card>
        <CardHeader className="border-b border-border">
          <CardTitle>
            {activeModel.planes.map((p) => PLANE_LABEL[p]).join(" / ")} Plane
            Measurements
          </CardTitle>
          <CardDescription>
            Enter measurements for the selected calibration model. Hidden plane
            values stay preserved while switching models; only enabled planes
            are saved.
          </CardDescription>
        </CardHeader>
        <CardContent className="pt-5">
          <ProfileEditorFields
            idPrefix="calibrate"
            draft={draft}
            onChange={handleDraftChange}
            visiblePlanes={activeModel.planes}
            errorField={effectiveError?.field ?? null}
            errorMessage={effectiveError?.message ?? null}
            errorToken={effectiveError?.token ?? 0}
          />
        </CardContent>
        <CardFooter className="justify-between">
          <span
            role="status"
            aria-live="polite"
            className="text-xs font-medium text-ss-default-badge-fg"
          >
            {statusMessage ?? ""}
          </span>
          <div className="flex items-center gap-2">
            <Button type="button" variant="secondary" onClick={handleClear}>
              Clear
            </Button>
            <Button type="button" onClick={handleSave}>
              Save Profile
            </Button>
          </div>
        </CardFooter>
      </Card>
    </div>
  );
}
