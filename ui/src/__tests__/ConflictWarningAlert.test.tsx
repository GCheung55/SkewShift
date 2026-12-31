import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ConflictWarningAlert } from "@/components/ConflictWarningAlert";

describe("ConflictWarningAlert", () => {
  it("renders non-dismissible standard warning naming all required commands", () => {
    const html = renderToStaticMarkup(<ConflictWarningAlert />);

    expect(html).toContain('role="alert"');
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toContain("Disable Firmware Skew Compensation");
    expect(html).toContain("SET_SKEW");
    expect(html).toContain("SKEW_PROFILE");
    expect(html).toContain("M852");
    expect(html).toContain("M556");
    expect(html).toContain("M1005");
    expect(html).toContain("gcode_lexer.py");
    expect(html).toContain("double compensation");
    expect(html).not.toContain("<button");
    expect(html).not.toMatch(/\bdismiss\b/i);
    expect(html).not.toMatch(/<a\b/i);
  });

  it("adapts copy for coexistence-aware guidance when allowFirmwareSkewCoexistence is true", () => {
    const html = renderToStaticMarkup(
      <ConflictWarningAlert
        allowFirmwareSkewCoexistence
        className="extra-margin"
      />,
    );

    expect(html).toContain('role="alert"');
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toContain("extra-margin");
    expect(html).toContain("Firmware Skew Coexistence Enabled");
    expect(html).toContain("allow_firmware_skew_coexistence");
    expect(html).toContain("profiles.json");
    expect(html).toContain("SET_SKEW");
    expect(html).toContain("SKEW_PROFILE");
    expect(html).toContain("M852");
    expect(html).toContain("M556");
    expect(html).toContain("M1005");
    expect(html).toContain("gcode_lexer.py");
    expect(html).toContain("double compensation");
    expect(html).not.toContain("<button");
    expect(html).not.toMatch(/\bdismiss\b/i);
  });
});
