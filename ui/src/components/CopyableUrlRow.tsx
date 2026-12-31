import { Check, Copy } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

const COPY_FEEDBACK_DURATION_MS = 2500;

type CopyStatus = "idle" | "copied" | "failed";

export interface CopyableUrlRowProps {
  label: string;
  url: string;
  id?: string;
  className?: string;
}

export function CopyableUrlRow({
  label,
  url,
  id,
  className,
}: CopyableUrlRowProps) {
  const generatedId = useId();
  const inputId = id ?? `copyable-url-${generatedId}`;
  const statusId = `${inputId}-status`;
  const inputRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [copyStatus, setCopyStatus] = useState<CopyStatus>("idle");

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopy() {
    let copied = false;

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(url);
        copied = true;
      }
    } catch {
      copied = false;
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

    setCopyStatus(copied ? "copied" : "failed");

    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
    }
    timerRef.current = setTimeout(() => {
      setCopyStatus("idle");
      timerRef.current = null;
    }, COPY_FEEDBACK_DURATION_MS);
  }

  return (
    <div
      data-slot="copyable-url-row"
      className={cn("flex min-w-0 flex-col gap-1.5", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Label htmlFor={inputId} className="text-xs font-semibold">
          {label}
        </Label>
        <span
          id={statusId}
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
            ? "Copied"
            : copyStatus === "failed"
              ? "Copy failed"
              : ""}
        </span>
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-2 sm:flex-nowrap">
        <Input
          ref={inputRef}
          id={inputId}
          type="text"
          readOnly
          value={url}
          aria-describedby={statusId}
          onFocus={(event) => event.currentTarget.select()}
          className="min-w-0 flex-1 font-mono text-xs text-muted-foreground"
        />
        <Button
          type="button"
          variant="secondary"
          size="default"
          onClick={handleCopy}
          className="shrink-0"
        >
          {copyStatus === "copied" ? (
            <Check aria-hidden="true" />
          ) : (
            <Copy aria-hidden="true" />
          )}
          <span>{copyStatus === "copied" ? "Copied" : "Copy URL"}</span>
        </Button>
      </div>
    </div>
  );
}
