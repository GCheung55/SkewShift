import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PlaneBadges } from "@/components/PlaneBadges";

describe("PlaneBadges", () => {
  it("renders No active skew secondary badge when activePlanes is empty", () => {
    const html = renderToStaticMarkup(<PlaneBadges activePlanes={[]} />);

    expect(html).toContain('data-slot="plane-badges"');
    expect(html).toContain("No active skew");
    expect(html).toContain("bg-secondary");
    expect(html).not.toContain("bg-ss-default-badge-bg");
    expect(html).not.toContain("Active Planes");
  });

  it("renders uppercased active badges for each active plane", () => {
    const html = renderToStaticMarkup(
      <PlaneBadges activePlanes={["xy", "xz", "yz"]} className="custom-gap" />,
    );

    expect(html).toContain("custom-gap");
    expect(html).toContain("XY");
    expect(html).toContain("XZ");
    expect(html).toContain("YZ");
    expect(html).toContain("bg-ss-default-badge-bg");
    expect(html).not.toContain("No active skew");
  });

  it("renders the optional Active Planes label when showLabel is true", () => {
    const html = renderToStaticMarkup(
      <PlaneBadges activePlanes={["xy"]} showLabel />,
    );

    expect(html).toContain("Active Planes");
    expect(html).toContain("XY");
  });
});
