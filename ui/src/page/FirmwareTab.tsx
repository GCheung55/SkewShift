import { AlertTriangle, Check, Copy, Info } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { CopyableUrlRow } from "@/components/CopyableUrlRow";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type {
  FirmwareSupportStatus,
  FirmwareTargetId,
} from "@/contracts/firmware";
import type { SkewProfileData } from "@/contracts/profiles";
import { FIRMWARE_TARGETS, generateFirmwareCommands } from "@/lib/firmware";
import { getActivePlanes } from "@/lib/skewMath";
import { cn } from "@/lib/utils";

const COPY_FEEDBACK_DURATION_MS = 2500;

type CopyStatus = "idle" | "copied" | "failed";

const ZERO_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: null, bd: null, ad: null },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
  updated_at: "",
};

const TARGET_LABELS: Record<FirmwareTargetId, string> = {
  klipper: "Klipper",
  reprapfirmware: "RepRapFirmware",
  marlin: "Marlin",
  bambu_lab: "Bambu Lab",
};

const STATUS_META: Record<
  FirmwareSupportStatus,
  { label: string; variant: "active" | "secondary" | "outline" }
> = {
  documented: { label: "Documented", variant: "active" },
  compile_gated: { label: "Compile-gated", variant: "secondary" },
  manual_only: { label: "Manual-only", variant: "outline" },
};

export interface FirmwareTabProps {
  profiles: Record<string, SkewProfileData>;
  selectedProfileName?: string | null;
  onSelectProfileName?: (name: string) => void;
  initialTarget?: FirmwareTargetId;
}

export function FirmwareTab({
  profiles,
  selectedProfileName,
  onSelectProfileName,
  initialTarget = "klipper",
}: FirmwareTabProps) {
  const profileSelectId = useId();
  const copyStatusId = useId();
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isMountedRef = useRef(true);

  const isProfileControlled = selectedProfileName !== undefined;
  const [target, setTarget] = useState<FirmwareTargetId>(initialTarget);
  const [internalProfileName, setInternalProfileName] = useState<string | null>(
    null,
  );
  const [copyStatus, setCopyStatus] = useState<CopyStatus>("idle");

  const profileNames = useMemo(() => Object.keys(profiles).sort(), [profiles]);

  const activeProfileName = useMemo(() => {
    if (isProfileControlled) {
      if (
        selectedProfileName !== null &&
        Object.hasOwn(profiles, selectedProfileName)
      ) {
        return selectedProfileName;
      }
      return profileNames[0] ?? null;
    }
    if (internalProfileName && Object.hasOwn(profiles, internalProfileName)) {
      return internalProfileName;
    }
    return profileNames[0] ?? null;
  }, [
    isProfileControlled,
    profiles,
    profileNames,
    selectedProfileName,
    internalProfileName,
  ]);

  const activeProfile = activeProfileName
    ? profiles[activeProfileName]
    : ZERO_PROFILE;

  const activePlanes = useMemo(
    () => getActivePlanes(activeProfile.factors),
    [activeProfile.factors],
  );

  const output = useMemo(
    () => generateFirmwareCommands(target, activeProfile),
    [target, activeProfile],
  );

  const statusMeta = STATUS_META[output.status];
  const commandText = output.commands.join("\n");

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      if (copyTimerRef.current !== null) {
        clearTimeout(copyTimerRef.current);
        copyTimerRef.current = null;
      }
    };
  }, []);

  function handleProfileChange(name: string) {
    if (!isProfileControlled) {
      setInternalProfileName(name);
    }
    setCopyStatus("idle");
    onSelectProfileName?.(name);
  }

  function handleTargetChange(nextTarget: FirmwareTargetId) {
    setTarget(nextTarget);
    setCopyStatus("idle");
  }

  async function handleCopyCommands() {
    if (output.commands.length === 0) {
      return;
    }

    let copied = false;

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(commandText);
        copied = true;
      }
    } catch {
      copied = false;
    }

    if (!isMountedRef.current) {
      return;
    }

    if (!copied && typeof document !== "undefined") {
      const textarea = document.createElement("textarea");
      textarea.value = commandText;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      try {
        textarea.focus();
        textarea.select();
        copied = document.execCommand("copy");
      } catch {
        copied = false;
      } finally {
        document.body.removeChild(textarea);
      }
    }

    setCopyStatus(copied ? "copied" : "failed");

    if (copyTimerRef.current !== null) {
      clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = setTimeout(() => {
      setCopyStatus("idle");
      copyTimerRef.current = null;
    }, COPY_FEEDBACK_DURATION_MS);
  }

  return (
    <div data-slot="firmware-tab" className="flex min-w-0 flex-col gap-5">
      <Alert
        variant="warning"
        role="alert"
        data-testid="firmware-risk-disclaimer"
      >
        <AlertTriangle aria-hidden="true" />
        <AlertTitle>Use Firmware Commands at Your Own Risk</AlertTitle>
        <AlertDescription>
          <p className="text-pretty">
            You are solely responsible for reviewing, testing, and applying
            generated firmware commands at your own risk. The SkewShift author
            assumes no responsibility or liability for printer behavior or
            damage. Verify commands against official vendor documentation before
            executing.
          </p>
        </AlertDescription>
      </Alert>

      <Card>
        <CardContent className="grid grid-cols-1 gap-4 pt-4 md:grid-cols-2 md:items-start">
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor={profileSelectId}>Source Calibration Profile</Label>
            {profileNames.length === 0 ? (
              <div className="flex flex-col gap-2">
                <p
                  data-testid="firmware-empty-profiles"
                  className="rounded-sm border border-border bg-muted px-3 py-2 text-xs text-muted-foreground"
                >
                  No calibration profiles saved yet. Create a profile in
                  Calibrate &amp; Models or Profiles to generate commands from
                  your measurements. Previewing zero-skew clear commands below.
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline">No active skew</Badge>
                </div>
              </div>
            ) : (
              <div className="flex min-w-0 flex-col gap-2">
                <Select
                  value={activeProfileName ?? ""}
                  onValueChange={handleProfileChange}
                >
                  <SelectTrigger
                    id={profileSelectId}
                    className="font-mono text-xs"
                  >
                    <SelectValue placeholder="Select a profile">
                      {activeProfileName}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {profileNames.map((name) => (
                      <SelectItem
                        key={name}
                        value={name}
                        className="font-mono text-xs"
                      >
                        {name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <div
                  data-testid="firmware-active-planes"
                  className="flex flex-wrap items-center gap-1.5"
                >
                  {activePlanes.length === 0 ? (
                    <Badge variant="outline">No active skew</Badge>
                  ) : (
                    activePlanes.map((plane) => (
                      <Badge
                        key={plane}
                        variant="active"
                        className="font-mono uppercase"
                      >
                        {plane}
                      </Badge>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>

          <fieldset className="flex min-w-0 flex-col gap-1.5 border-0 p-0">
            <legend className="mb-1.5 text-[13px] font-semibold leading-[18px] text-foreground">
              Firmware Target
            </legend>
            <div className="flex flex-wrap items-center gap-2">
              {FIRMWARE_TARGETS.map((targetId) => {
                const isSelected = target === targetId;
                return (
                  <Button
                    key={targetId}
                    type="button"
                    variant={isSelected ? "default" : "secondary"}
                    aria-pressed={isSelected}
                    onClick={() => handleTargetChange(targetId)}
                  >
                    {TARGET_LABELS[targetId]}
                  </Button>
                );
              })}
            </div>
          </fieldset>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <CardTitle>{output.displayName}</CardTitle>
            <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
          </div>
          {output.commands.length > 0 && (
            <div className="flex items-center gap-2">
              <span
                id={copyStatusId}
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
                  ? "Commands copied"
                  : copyStatus === "failed"
                    ? "Copy failed"
                    : ""}
              </span>
              <Button
                type="button"
                variant="secondary"
                aria-describedby={copyStatusId}
                onClick={handleCopyCommands}
              >
                {copyStatus === "copied" ? (
                  <Check aria-hidden="true" />
                ) : (
                  <Copy aria-hidden="true" />
                )}
                <span>
                  {copyStatus === "copied" ? "Copied" : "Copy Commands"}
                </span>
              </Button>
            </div>
          )}
        </CardHeader>

        <CardContent className="flex min-w-0 flex-col gap-4 pt-4">
          {output.commands.length > 0 ? (
            <div className="min-w-0 overflow-x-auto rounded-sm border border-border bg-muted p-3.5">
              <pre
                data-testid="firmware-command-block"
                className="font-mono text-[13px] font-medium leading-relaxed text-foreground tabular-nums"
              >
                {commandText}
              </pre>
            </div>
          ) : (
            <div
              data-testid="firmware-manual-only-note"
              className="flex items-start gap-2.5 rounded-sm border border-border bg-muted px-3.5 py-3 text-xs leading-relaxed text-muted-foreground"
            >
              <Info
                aria-hidden="true"
                className="mt-0.5 h-4 w-4 shrink-0 text-foreground"
              />
              <p className="text-pretty">
                No verified firmware command is generated for{" "}
                {output.displayName}. {output.displayName} skew handling is
                manual-only and not guaranteed across firmware versions. Use
                SkewShift G-code post-processing instead of manual{" "}
                <code className="rounded-sm border border-border bg-background px-1 py-0.5 font-mono text-[11px] text-foreground">
                  M1005
                </code>{" "}
                edits.
              </p>
            </div>
          )}

          {output.hasSynthesizedDiagonals && (
            <div
              data-testid="firmware-synthesized-diagonals-note"
              className="flex items-start gap-2.5 rounded-sm border border-border bg-muted/60 px-3.5 py-2.5 text-xs leading-relaxed text-foreground"
            >
              <Info
                aria-hidden="true"
                className="mt-0.5 h-4 w-4 shrink-0 text-foreground"
              />
              <p className="text-pretty">
                100 mm virtual diagonals were synthesized from skew factors
                because raw diagonal measurements were not used for one or more
                active planes.
              </p>
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <h4 className="text-[13px] font-semibold leading-[18px] text-foreground">
              Caveats &amp; Requirements
            </h4>
            <ul className="list-disc space-y-1.5 pl-5 text-xs leading-relaxed text-muted-foreground">
              {output.caveats.map((caveat) => (
                <li key={caveat} className="text-pretty">
                  {caveat}
                </li>
              ))}
            </ul>
          </div>

          <div className="flex min-w-0 flex-col gap-3 border-t border-border pt-3">
            <h4 className="text-[13px] font-semibold leading-[18px] text-foreground">
              Official Documentation
            </h4>
            {output.docLinks.map((doc, index) => (
              <CopyableUrlRow
                key={doc.url}
                id={`firmware-doc-${output.target}-${index}`}
                label={doc.label}
                url={doc.url}
              />
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
