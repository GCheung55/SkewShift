export type FirmwareTargetId =
  | "klipper"
  | "reprapfirmware"
  | "marlin"
  | "bambu_lab";
export type FirmwareSupportStatus =
  | "documented"
  | "compile_gated"
  | "manual_only";

export interface FirmwareDocLink {
  label: string;
  url: string;
}

export interface FirmwareCommandOutput {
  target: FirmwareTargetId;
  displayName: string;
  status: FirmwareSupportStatus;
  commands: string[];
  caveats: string[];
  docLinks: FirmwareDocLink[];
  hasSynthesizedDiagonals: boolean;
}
