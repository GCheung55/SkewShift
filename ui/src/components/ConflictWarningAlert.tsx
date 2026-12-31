import { AlertTriangle } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

export interface ConflictWarningAlertProps {
  allowFirmwareSkewCoexistence?: boolean;
  className?: string;
}

const CODE_CLASS =
  "rounded-sm border border-chart-2/30 bg-chart-2/15 px-1 py-0.5 font-mono text-[11px] font-medium text-foreground";

export function ConflictWarningAlert({
  allowFirmwareSkewCoexistence = false,
  className,
}: ConflictWarningAlertProps) {
  return (
    <Alert
      variant="warning"
      role="alert"
      data-testid="conflict-warning-alert"
      className={cn("text-foreground", className)}
    >
      <AlertTriangle aria-hidden="true" />
      <AlertTitle>
        {allowFirmwareSkewCoexistence
          ? "Firmware Skew Coexistence Enabled"
          : "Disable Firmware Skew Compensation"}
      </AlertTitle>
      <AlertDescription>
        {allowFirmwareSkewCoexistence ? (
          <p className="text-pretty">
            Coexistence is enabled via{" "}
            <code className={CODE_CLASS}>allow_firmware_skew_coexistence</code>{" "}
            in <code className={CODE_CLASS}>profiles.json</code>. SkewShift will
            not block preamble skew commands at slice time — confirm firmware
            skew compensation (<code className={CODE_CLASS}>SET_SKEW</code>,{" "}
            <code className={CODE_CLASS}>M852</code>,{" "}
            <code className={CODE_CLASS}>M556</code>,{" "}
            <code className={CODE_CLASS}>M1005</code>) is disabled or
            intentionally coordinated to avoid double compensation. (When
            coexistence is disabled, runtime preamble detection in{" "}
            <code className={CODE_CLASS}>gcode_lexer.py</code> blocks{" "}
            <code className={CODE_CLASS}>SET_SKEW</code>,{" "}
            <code className={CODE_CLASS}>SKEW_PROFILE</code>, and{" "}
            <code className={CODE_CLASS}>M852</code>.)
          </p>
        ) : (
          <p className="text-pretty">
            SkewShift compensation is active for this configuration. Ensure
            firmware skew compensation (
            <code className={CODE_CLASS}>SET_SKEW</code>,{" "}
            <code className={CODE_CLASS}>M852</code>,{" "}
            <code className={CODE_CLASS}>M556</code>,{" "}
            <code className={CODE_CLASS}>M1005</code>) is disabled on your
            printer to avoid double compensation. (Runtime preamble detection in{" "}
            <code className={CODE_CLASS}>gcode_lexer.py</code> blocks{" "}
            <code className={CODE_CLASS}>SET_SKEW</code>,{" "}
            <code className={CODE_CLASS}>SKEW_PROFILE</code>, and{" "}
            <code className={CODE_CLASS}>M852</code>.)
          </p>
        )}
      </AlertDescription>
    </Alert>
  );
}
