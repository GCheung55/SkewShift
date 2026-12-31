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
            <ol className="list-decimal space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
              <li>
                Import{" "}
                <code className={INLINE_CODE_CLASS}>
                  calibration_xy_100mm.stl
                </code>{" "}
                flat on the build plate without rotating it, then slice and
                print with SkewShift disabled.
              </li>
              <li>
                Before removing the print from the bed, label the corners in
                order: origin <strong className="text-foreground">A</strong>{" "}
                (front-left), <strong className="text-foreground">B</strong>{" "}
                (front-right), <strong className="text-foreground">C</strong>{" "}
                (back-right, opposite A), and{" "}
                <strong className="text-foreground">D</strong> (back-left along
                the second axis).
              </li>
              <li>
                Measure opposite diagonals{" "}
                <strong className="text-foreground">A–C</strong> and{" "}
                <strong className="text-foreground">B–D</strong> with calipers
                near mid-height to avoid first-layer elephant&apos;s foot.
              </li>
              <li>
                The side length <strong className="text-foreground">A–D</strong>{" "}
                is optional and only needed when the two legs differ in length.
                Leaving it blank assumes equal legs:{" "}
                <code className={INLINE_CODE_CLASS}>
                  AB = AD = 0.5 * sqrt(AC² + BD²)
                </code>
                .
              </li>
            </ol>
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
          <AccordionTrigger>XZ / YZ Guides</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <ol className="list-decimal space-y-2 pl-5 text-xs leading-relaxed text-muted-foreground">
              <li>
                Import{" "}
                <code className={INLINE_CODE_CLASS}>
                  calibration_xz_100mm.stl
                </code>{" "}
                and{" "}
                <code className={INLINE_CODE_CLASS}>
                  calibration_yz_100mm.stl
                </code>{" "}
                upright along their matching gantry planes without rotating
                them, then slice and print with SkewShift disabled.
              </li>
              <li>
                Mark origin corner{" "}
                <strong className="text-foreground">A</strong> (bottom-left on
                the build plate), <strong className="text-foreground">B</strong>{" "}
                along the horizontal axis (X or Y),{" "}
                <strong className="text-foreground">C</strong> (top opposite A),
                and <strong className="text-foreground">D</strong> along the
                vertical Z axis.
              </li>
              <li>
                Measure opposite diagonals{" "}
                <strong className="text-foreground">A–C</strong> and{" "}
                <strong className="text-foreground">B–D</strong> with calipers,
                plus optional <strong className="text-foreground">A–D</strong>{" "}
                if the horizontal and vertical legs differ in length.
              </li>
            </ol>
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="calibrate-3plane" id="calibrate-3plane">
          <AccordionTrigger>Full 3-Plane Block</AccordionTrigger>
          <AccordionContent className="flex flex-col gap-2">
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              Print all three bundled 100 mm single-plane STLs (
              <code className={INLINE_CODE_CLASS}>
                calibration_xy_100mm.stl
              </code>
              ,{" "}
              <code className={INLINE_CODE_CLASS}>
                calibration_xz_100mm.stl
              </code>
              ,{" "}
              <code className={INLINE_CODE_CLASS}>
                calibration_yz_100mm.stl
              </code>
              ) or an external 3-plane calibration block in one uncompensated
              job.
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
              Enter the measured <strong className="text-foreground">XY</strong>
              , <strong className="text-foreground">XZ</strong>, and{" "}
              <strong className="text-foreground">YZ</strong> values into a
              single profile so SkewShift applies combined 3-axis shear
              compensation during slicing.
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
