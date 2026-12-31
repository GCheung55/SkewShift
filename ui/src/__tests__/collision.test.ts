import { describe, expect, it } from "vitest";
import {
  hasCaseInsensitiveCollision,
  hasControlCharacters,
  MAX_PROFILE_NAME_LENGTH,
  resolveCopyName,
  stripCopySuffix,
  validateProfileName,
} from "../lib/collision";

describe("hasControlCharacters", () => {
  it("accepts normal printable single-line text", () => {
    expect(hasControlCharacters("Voron 2.4 (ABS) - 2026")).toBe(false);
    expect(hasControlCharacters("Prüfer-ÄÖÜ")).toBe(false);
  });

  it("detects ASCII and Unicode control chars and line breaks", () => {
    expect(hasControlCharacters("a\x00b")).toBe(true);
    expect(hasControlCharacters("a\nb")).toBe(true);
    expect(hasControlCharacters("a\rb")).toBe(true);
    expect(hasControlCharacters("a\tb")).toBe(true);
    expect(hasControlCharacters("a\x1fb")).toBe(true);
    expect(hasControlCharacters("a\x7fb")).toBe(true);
    expect(hasControlCharacters("a\u0085b")).toBe(true);
    expect(hasControlCharacters("a\u2028b")).toBe(true);
    expect(hasControlCharacters("a\u2029b")).toBe(true);
  });
});

describe("validateProfileName", () => {
  it("trims valid names and allows lengths 1..80", () => {
    expect(validateProfileName("  Voron-2.4  ")).toEqual({
      ok: true,
      value: "Voron-2.4",
    });
    expect(validateProfileName("a")).toEqual({ ok: true, value: "a" });
    const maxName = "x".repeat(MAX_PROFILE_NAME_LENGTH);
    expect(validateProfileName(maxName)).toEqual({ ok: true, value: maxName });
  });

  it("rejects non-strings, empty/whitespace, >80 chars, and control characters", () => {
    expect(validateProfileName(123).ok).toBe(false);
    expect(validateProfileName(null).ok).toBe(false);
    expect(validateProfileName("").ok).toBe(false);
    expect(validateProfileName("   ").ok).toBe(false);
    expect(
      validateProfileName("x".repeat(MAX_PROFILE_NAME_LENGTH + 1)).ok,
    ).toBe(false);
    expect(validateProfileName("Bad\nName").ok).toBe(false);
    expect(validateProfileName("Bad\u2028Name").ok).toBe(false);
  });
});

describe("hasCaseInsensitiveCollision", () => {
  it("detects case-insensitive collisions", () => {
    expect(
      hasCaseInsensitiveCollision("x1c-demo", ["Voron-2.4", "X1C-Demo"]),
    ).toBe(true);
    expect(
      hasCaseInsensitiveCollision("  X1C-DEMO  ", ["Voron-2.4", "X1C-Demo"]),
    ).toBe(true);
    expect(
      hasCaseInsensitiveCollision("Bambu-P1S", ["Voron-2.4", "X1C-Demo"]),
    ).toBe(false);
  });

  it("allows case-only self-rename when excludeName matches exact key", () => {
    expect(
      hasCaseInsensitiveCollision("voron-2.4", ["Voron-2.4"], "Voron-2.4"),
    ).toBe(false);
    expect(
      hasCaseInsensitiveCollision(
        "voron-2.4",
        ["Voron-2.4", "VORON-2.4"],
        "Voron-2.4",
      ),
    ).toBe(true);
  });
});

describe("stripCopySuffix", () => {
  it("iteratively strips trailing (Copy) and (Copy N) suffixes", () => {
    expect(stripCopySuffix("Voron-2.4")).toBe("Voron-2.4");
    expect(stripCopySuffix("Voron-2.4 (Copy)")).toBe("Voron-2.4");
    expect(stripCopySuffix("Voron-2.4 (Copy 2)")).toBe("Voron-2.4");
    expect(stripCopySuffix("Voron-2.4 (Copy 2) (Copy) (Copy 12)")).toBe(
      "Voron-2.4",
    );
    expect(stripCopySuffix("Voron-2.4 (Copy 0)")).toBe("Voron-2.4 (Copy 0)");
  });
});

describe("resolveCopyName", () => {
  it("generates (Copy), (Copy 2), (Copy 3), ... deterministically", () => {
    expect(resolveCopyName("Voron-2.4", ["Voron-2.4"])).toBe(
      "Voron-2.4 (Copy)",
    );
    expect(
      resolveCopyName("Voron-2.4", ["Voron-2.4", "voron-2.4 (copy)"]),
    ).toBe("Voron-2.4 (Copy 2)");
    expect(
      resolveCopyName("Voron-2.4 (Copy 2)", [
        "Voron-2.4",
        "Voron-2.4 (Copy)",
        "Voron-2.4 (Copy 2)",
      ]),
    ).toBe("Voron-2.4 (Copy 3)");
  });

  it("handles unbounded numeric suffixes without capping", () => {
    const existing = ["Base", "Base (Copy)"];
    for (let i = 2; i <= 15; i += 1) {
      existing.push(`Base (Copy ${i})`);
    }
    expect(resolveCopyName("Base", existing)).toBe("Base (Copy 16)");
  });

  it("truncates base cleanly to fit within 80 characters and trims trailing spaces", () => {
    const longBase = `${"A".repeat(72)}   B${"C".repeat(10)}`;
    const first = resolveCopyName(longBase, [longBase]);
    expect(first.length).toBeLessThanOrEqual(MAX_PROFILE_NAME_LENGTH);
    expect(first).toBe(`${"A".repeat(72)} (Copy)`);

    const exact80 = "B".repeat(80);
    const copy1 = resolveCopyName(exact80, [exact80]);
    expect(copy1.length).toBe(80);
    expect(copy1).toBe(`${"B".repeat(73)} (Copy)`);

    const existing = [exact80, copy1];
    for (let i = 2; i <= 9; i += 1) {
      existing.push(`${"B".repeat(71)} (Copy ${i})`);
    }
    const copy10 = resolveCopyName(exact80, existing);
    expect(copy10.length).toBe(80);
    expect(copy10).toBe(`${"B".repeat(70)} (Copy 10)`);
  });

  it("falls back to 'Profile' when baseName is blank", () => {
    expect(resolveCopyName("   ", [])).toBe("Profile (Copy)");
  });
});
