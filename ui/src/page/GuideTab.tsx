import { AlertTriangle } from "lucide-react";
import { useMemo, useState } from "react";
import { CopyableUrlRow } from "@/components/CopyableUrlRow";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import type { SkewProfileData } from "@/contracts/profiles";
import { FIRMWARE_TARGETS, generateFirmwareCommands } from "@/lib/firmware";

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

const INLINE_CODE_CLASS =
  "rounded-sm border border-border bg-muted px-1 py-0.5 font-mono text-[11px] text-foreground";

interface PlaneDiagramProps {
  title: string;
  firstAxisLabel: string;
  secondAxisLabel: string;
  ariaLabel: string;
  cornerNote?: string;
}

function PlaneMeasurementDiagram({
  title,
  firstAxisLabel,
  secondAxisLabel,
  ariaLabel,
  cornerNote,
}: PlaneDiagramProps) {
  return (
    <figure className="flex flex-col items-center gap-1.5 rounded-sm border border-border bg-muted/40 p-3">
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox="0 0 220 176"
        width="220"
        height="176"
        role="img"
        aria-label={ariaLabel}
        className="max-w-full text-foreground"
      >
        <text
          x="110"
          y="15"
          textAnchor="middle"
          fontSize="11"
          fontWeight="600"
          fill="currentColor"
        >
          {title}
        </text>
        {/* Clipped 45-degree square caliper frame */}
        <polygon
          points="66,30 154,30 166,42 166,126 154,138 66,138 54,126 54,42"
          fill="none"
          stroke="var(--border)"
          strokeWidth="2.2"
        />
        {/* Inner opening */}
        <rect
          x="68"
          y="44"
          width="84"
          height="80"
          fill="none"
          stroke="var(--border)"
          strokeWidth="1.2"
          strokeDasharray="3 3"
        />
        {/* Diagonal AC (origin A bottom-left -> C top-right) */}
        <line
          x1="61"
          y1="131"
          x2="159"
          y2="37"
          stroke="var(--ss-brand-cyan)"
          strokeWidth="2.2"
        />
        <text
          x="87"
          y="96"
          fontSize="10"
          fontWeight="700"
          fill="var(--ss-brand-cyan)"
        >
          AC
        </text>
        {/* Diagonal BD (second axis B top-left -> first axis D bottom-right) */}
        <line
          x1="61"
          y1="37"
          x2="159"
          y2="131"
          stroke="var(--ss-brand-emerald)"
          strokeWidth="2.2"
        />
        <text
          x="121"
          y="96"
          fontSize="10"
          fontWeight="700"
          fill="var(--ss-brand-emerald)"
        >
          BD
        </text>
        {/* Optional AD side edge dimension */}
        <line
          x1="54"
          y1="150"
          x2="166"
          y2="150"
          stroke="var(--muted-foreground)"
          strokeWidth="1.3"
          strokeDasharray="4 3"
        />
        <line
          x1="54"
          y1="145"
          x2="54"
          y2="155"
          stroke="var(--muted-foreground)"
          strokeWidth="1.3"
        />
        <line
          x1="166"
          y1="145"
          x2="166"
          y2="155"
          stroke="var(--muted-foreground)"
          strokeWidth="1.3"
        />
        <text
          x="110"
          y="165"
          textAnchor="middle"
          fontSize="10"
          fill="var(--muted-foreground)"
        >
          AD (opt. {firstAxisLabel})
        </text>
        {/* Axis arrows */}
        <line
          x1="40"
          y1="138"
          x2="40"
          y2="34"
          stroke="var(--muted-foreground)"
          strokeWidth="1.3"
        />
        <polygon points="40,28 36,36 44,36" fill="var(--muted-foreground)" />
        <text
          x="26"
          y="87"
          textAnchor="middle"
          fontSize="10"
          fontWeight="600"
          fill="var(--muted-foreground)"
        >
          {secondAxisLabel}
        </text>
        <text
          x="184"
          y="134"
          fontSize="10"
          fontWeight="600"
          fill="var(--muted-foreground)"
        >
          {firstAxisLabel}
        </text>
        {/* Corner labels matching math_skew.py: A=origin, D=first axis, B=second axis, C=opposite A */}
        <text
          x="45"
          y="141"
          textAnchor="end"
          fontSize="11"
          fontWeight="700"
          fill="currentColor"
        >
          A
        </text>
        <text
          x="173"
          y="141"
          fontSize="11"
          fontWeight="700"
          fill="currentColor"
        >
          D
        </text>
        <text
          x="45"
          y="36"
          textAnchor="end"
          fontSize="11"
          fontWeight="700"
          fill="currentColor"
        >
          B
        </text>
        <text x="173" y="36" fontSize="11" fontWeight="700" fill="currentColor">
          C
        </text>
      </svg>
      {cornerNote ? (
        <figcaption className="text-center text-[11px] text-muted-foreground">
          {cornerNote}
        </figcaption>
      ) : null}
    </figure>
  );
}

export interface GuideTabProps {
  openSection?: string;
  onOpenSectionChange?: (value: string) => void;
}

export function GuideTab({ openSection, onOpenSectionChange }: GuideTabProps) {
  const isControlled = openSection !== undefined;
  const [internalOpenSection, setInternalOpenSection] =
    useState<string>("calibrate-xy");

  const activeSection = isControlled ? openSection : internalOpenSection;

  const docLinks = useMemo(() => {
    return FIRMWARE_TARGETS.flatMap((target) => {
      const output = generateFirmwareCommands(target, ZERO_PROFILE);
      return output.docLinks.map((doc) => ({
        target,
        label: doc.label,
        url: doc.url,
      }));
    });
  }, []);

  function handleValueChange(nextValue: string) {
    if (!isControlled) {
      setInternalOpenSection(nextValue);
    }
    onOpenSectionChange?.(nextValue);
  }

  return (
    <div data-slot="guide-tab" className="flex min-w-0 flex-col gap-4">
      <Accordion
        type="single"
        collapsible
        value={activeSection}
        onValueChange={handleValueChange}
      >
        <AccordionItem value="calibrate-xy" id="calibrate-xy">
          <AccordionTrigger>XY Frame</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-3">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1fr)_240px] md:items-start">
              <ol className="list-decimal space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
                <li>
                  Import{" "}
                  <code className={INLINE_CODE_CLASS}>
                    calibration_xy_100mm.stl
                  </code>{" "}
                  flat on the build plate without rotating it (no supports
                  required), then slice and print with SkewShift disabled.
                </li>
                <li>
                  Use the molded corner markings matching the printer axes:
                  origin <strong className="text-foreground">A</strong>{" "}
                  (front-left, <code className={INLINE_CODE_CLASS}>(0, 0)</code>
                  ), <strong className="text-foreground">D</strong> (front-right
                  along <code className={INLINE_CODE_CLASS}>+X</code>
                  ), <strong className="text-foreground">B</strong> (back-left
                  along <code className={INLINE_CODE_CLASS}>+Y</code>), and{" "}
                  <strong className="text-foreground">C</strong> (back-right,
                  opposite A).
                </li>
                <li>
                  Measure opposite diagonals{" "}
                  <strong className="text-foreground">A–C</strong> and{" "}
                  <strong className="text-foreground">B–D</strong> flat across
                  the opposite 45° clipped corner flats. The 0.6 mm bottom bevel
                  keeps jaws clear of first-layer elephant&apos;s foot.
                </li>
                <li>
                  The side length{" "}
                  <strong className="text-foreground">A–D</strong> (flat outer{" "}
                  <code className={INLINE_CODE_CLASS}>X</code> edges) is
                  optional and only needed when the two legs differ in length.
                  Leaving it blank assumes equal legs:{" "}
                  <code className={INLINE_CODE_CLASS}>
                    AB = AD = 0.5 * sqrt(AC² + BD²)
                  </code>
                  .
                </li>
              </ol>
              <PlaneMeasurementDiagram
                title="XY Plane (Top View)"
                firstAxisLabel="+X"
                secondAxisLabel="+Y"
                ariaLabel="XY calibration frame showing origin A at bottom-left, D at bottom-right along +X, B at top-left along +Y, C at top-right, diagonals AC and BD, and optional edge AD"
                cornerNote="45° clipped corners give parallel caliper flats."
              />
            </div>
            <Alert variant="warning" role="note">
              <AlertTriangle aria-hidden="true" />
              <AlertDescription>
                Swapping <code className={INLINE_CODE_CLASS}>AC</code> and{" "}
                <code className={INLINE_CODE_CLASS}>BD</code> inverts the skew
                sign and doubles the error instead of correcting it. Always
                verify corner <strong className="text-foreground">A</strong>{" "}
                before measuring.
              </AlertDescription>
            </Alert>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="calibrate-xz-yz" id="calibrate-xz-yz">
          <AccordionTrigger>XZ / YZ Corner Triad</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-3">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1fr)_240px] md:items-start">
              <ol className="list-decimal space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
                <li>
                  Import{" "}
                  <code className={INLINE_CODE_CLASS}>
                    calibration_xyz_80mm.stl
                  </code>{" "}
                  without rotating it, then slice and print with SkewShift
                  disabled. Its 45° pointed-roof wall cutouts print cleanly with{" "}
                  <strong className="text-foreground">
                    no supports required
                  </strong>
                  .
                </li>
                <li>
                  Each vertical wall has molded{" "}
                  <code className={INLINE_CODE_CLASS}>XZ</code> /{" "}
                  <code className={INLINE_CODE_CLASS}>YZ</code> and corner
                  letters matching the printer axes: origin{" "}
                  <strong className="text-foreground">A</strong> (bottom-left at
                  the shared spine on the build plate),{" "}
                  <strong className="text-foreground">D</strong> along the
                  horizontal axis (<code className={INLINE_CODE_CLASS}>+X</code>{" "}
                  on the <code className={INLINE_CODE_CLASS}>XZ</code> wall,{" "}
                  <code className={INLINE_CODE_CLASS}>+Y</code> on the{" "}
                  <code className={INLINE_CODE_CLASS}>YZ</code> wall),{" "}
                  <strong className="text-foreground">B</strong> along the
                  vertical <code className={INLINE_CODE_CLASS}>+Z</code> spine,
                  and <strong className="text-foreground">C</strong> (top far
                  corner opposite A).
                </li>
                <li>
                  Measure opposite diagonals{" "}
                  <strong className="text-foreground">A–C</strong> and{" "}
                  <strong className="text-foreground">B–D</strong> across the
                  opposite 45° bottom bevel and top corner chamfers, plus
                  optional <strong className="text-foreground">A–D</strong>{" "}
                  across the flat vertical outer faces if horizontal and
                  vertical legs differ in length.
                </li>
              </ol>
              <PlaneMeasurementDiagram
                title="XZ / YZ Wall (Side View)"
                firstAxisLabel="+X / +Y"
                secondAxisLabel="+Z"
                ariaLabel="XZ and YZ wall diagram showing origin A at bottom-left, D at bottom-right along +X or +Y, B at top-left along +Z, C at top-right, diagonals AC and BD, and optional edge AD"
                cornerNote="Bottom 45° bevel lifts jaws off layer 1."
              />
            </div>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="calibrate-3plane" id="calibrate-3plane">
          <AccordionTrigger>Full 3-Plane Calibration</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              Print{" "}
              <code className={INLINE_CODE_CLASS}>
                calibration_xyz_80mm.stl
              </code>{" "}
              once (no supports required) to measure{" "}
              <strong className="text-foreground">XY</strong>,{" "}
              <strong className="text-foreground">XZ</strong>, and{" "}
              <strong className="text-foreground">YZ</strong> in a single job.
              For higher XY sensitivity, pair{" "}
              <code className={INLINE_CODE_CLASS}>
                calibration_xy_100mm.stl
              </code>{" "}
              for <strong className="text-foreground">XY</strong> with{" "}
              <code className={INLINE_CODE_CLASS}>
                calibration_xyz_80mm.stl
              </code>{" "}
              for <strong className="text-foreground">XZ</strong> and{" "}
              <strong className="text-foreground">YZ</strong>.
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              You can also enter results from external tools (such as
              CaliFlower, CaliLantern, or Calistar) directly via the{" "}
              <strong className="text-foreground">Angle</strong> or{" "}
              <strong className="text-foreground">Tangent</strong> input modes
              so SkewShift applies combined 3-axis shear compensation during
              slicing.
            </p>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="profile-crud" id="profile-crud">
          <AccordionTrigger>
            Profiles, Naming &amp; Collision Rules
          </AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <ul className="list-disc space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
              <li>
                Profile names are trimmed, must be non-empty, cannot contain
                control characters, are capped at 80 characters, and must be{" "}
                <strong className="text-foreground">
                  unique case-insensitively
                </strong>
                .
              </li>
              <li>
                <strong className="text-foreground">
                  Save Changes (Overwrite)
                </strong>{" "}
                updates the active profile in place and rejects case-insensitive
                collisions with any other saved profile.
              </li>
              <li>
                <strong className="text-foreground">Save as New Copy</strong>{" "}
                never overwrites an existing profile; collisions automatically
                append <code className={INLINE_CODE_CLASS}>(Copy)</code>,{" "}
                <code className={INLINE_CODE_CLASS}>(Copy 2)</code>, and so on
                (truncated if needed to remain within 80 characters).
              </li>
              <li>
                Switching tabs, switching profiles, or clicking{" "}
                <strong className="text-foreground">Cancel (Reset)</strong> with
                unsaved edits opens a dirty-state confirmation dialog before
                discarding your draft.
              </li>
              <li>
                Deleting a profile requires permanent-removal confirmation.
                Because OrcaSlicer owns global and preset{" "}
                <code className={INLINE_CODE_CLASS}>PluginConfig</code> storage,
                any dangling reference is flagged with a non-blocking notice on
                the next config dialog load and fails slicing with a{" "}
                <code className={INLINE_CODE_CLASS}>RecoverableError</code>{" "}
                until re-saved.
              </li>
            </ul>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="preset-activation" id="preset-activation">
          <AccordionTrigger>
            Activating SkewShift in Global &amp; Preset Config
          </AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              Enable <strong className="text-foreground">SkewShift</strong>{" "}
              under{" "}
              <code className={INLINE_CODE_CLASS}>slicing_pipeline_plugin</code>{" "}
              in OrcaSlicer&apos;s Global Configuration or Process Preset
              settings (note: older drafts such as{" "}
              <code className={INLINE_CODE_CLASS}>initial-spec.md</code>{" "}
              referred to this hook as{" "}
              <code className={INLINE_CODE_CLASS}>post_process_plugin</code>).
            </p>
            <ul className="list-disc space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
              <li>
                <strong className="text-foreground">Global default:</strong>{" "}
                Choosing a profile in Global scope applies it to all presets
                that do not define their own override.
              </li>
              <li>
                <strong className="text-foreground">Preset override:</strong>{" "}
                Process presets can keep inheriting the global default, override
                it with a specific profile, or select{" "}
                <strong className="text-foreground">None</strong> to disable
                SkewShift for that preset.
              </li>
              <li>
                <strong className="text-foreground">
                  Reset Preset Override:
                </strong>{" "}
                Clears the preset-level override so the preset inherits the live
                global default again. Read-only system presets disable editing
                controls while still showing active planes and conflict
                warnings.
              </li>
            </ul>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="double-compensation" id="double-compensation">
          <AccordionTrigger>
            Double-Compensation Warning &amp; Firmware Coexistence
          </AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              Disable firmware skew compensation commands (
              <code className={INLINE_CODE_CLASS}>SET_SKEW</code>,{" "}
              <code className={INLINE_CODE_CLASS}>M852</code>,{" "}
              <code className={INLINE_CODE_CLASS}>M556</code>,{" "}
              <code className={INLINE_CODE_CLASS}>M1005</code>) whenever
              SkewShift post-processing is active or inherited, to avoid double
              compensation.
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              By default, SkewShift&apos;s preamble detection blocks G-code
              containing <code className={INLINE_CODE_CLASS}>SET_SKEW</code>,{" "}
              <code className={INLINE_CODE_CLASS}>SKEW_PROFILE</code>, or{" "}
              <code className={INLINE_CODE_CLASS}>M852</code> at slice time with
              a <code className={INLINE_CODE_CLASS}>RecoverableError</code>. If
              you intentionally run both together, enable{" "}
              <code className={INLINE_CODE_CLASS}>
                allow_firmware_skew_coexistence
              </code>{" "}
              under{" "}
              <strong className="text-foreground">
                Advanced Post-Processor Settings
              </strong>{" "}
              at the bottom of the Profiles tab.
            </p>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="official-docs" id="official-docs">
          <AccordionTrigger>Official Firmware Documentation</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-3">
            {docLinks.map((doc, index) => (
              <CopyableUrlRow
                key={doc.url}
                id={`guide-doc-${doc.target}-${index}`}
                label={doc.label}
                url={doc.url}
              />
            ))}
          </AccordionContent>
        </AccordionItem>
      </Accordion>
    </div>
  );
}
