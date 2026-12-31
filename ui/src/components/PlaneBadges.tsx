import { Badge } from "@/components/ui/badge";
import type { SkewPlane } from "@/contracts/profiles";
import { cn } from "@/lib/utils";

export interface PlaneBadgesProps {
  activePlanes: SkewPlane[];
  className?: string;
  showLabel?: boolean;
}

export function PlaneBadges({
  activePlanes,
  className,
  showLabel = false,
}: PlaneBadgesProps) {
  return (
    <div
      data-slot="plane-badges"
      className={cn("flex flex-wrap items-center gap-1.5", className)}
    >
      {showLabel ? (
        <span className="mr-1 text-[13px] font-semibold leading-[18px] text-foreground">
          Active Planes
        </span>
      ) : null}
      {activePlanes.length === 0 ? (
        <Badge variant="secondary">No active skew</Badge>
      ) : (
        activePlanes.map((plane) => (
          <Badge key={plane} variant="active" className="font-mono uppercase">
            {plane.toUpperCase()}
          </Badge>
        ))
      )}
    </div>
  );
}
