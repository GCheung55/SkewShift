import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CopyableUrlRow } from "@/components/CopyableUrlRow";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectScrollDownButton,
  SelectScrollUpButton,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const THIS_DIR = dirname(fileURLToPath(import.meta.url));
const COMPONENTS_DIR = resolve(THIS_DIR, "../components");
const UI_PRIMITIVES_DIR = join(COMPONENTS_DIR, "ui");

describe("shadcn/ui primitives", () => {
  it("renders Accordion with trigger and content semantics", () => {
    const html = renderToStaticMarkup(
      <Accordion type="single" collapsible defaultValue="item-1">
        <AccordionItem value="item-1">
          <AccordionTrigger>Advanced Post-Processor Settings</AccordionTrigger>
          <AccordionContent>Arc tolerance details</AccordionContent>
        </AccordionItem>
      </Accordion>,
    );

    expect(html).toContain('data-slot="accordion"');
    expect(html).toContain('data-slot="accordion-item"');
    expect(html).toContain('data-slot="accordion-trigger"');
    expect(html).toContain('data-slot="accordion-content"');
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain("Advanced Post-Processor Settings");
    expect(html).toContain("Arc tolerance details");
    expect(html).toContain("rounded-lg");
    expect(html).toContain("border-border");
    expect(html).toContain("bg-card");
  });

  it("renders Alert variants with role=alert and semantic tokens", () => {
    const defaultHtml = renderToStaticMarkup(
      <Alert>
        <AlertTitle>Info</AlertTitle>
        <AlertDescription>Default alert copy</AlertDescription>
      </Alert>,
    );
    const destructiveHtml = renderToStaticMarkup(
      <Alert variant="destructive">
        <AlertTitle>Error</AlertTitle>
        <AlertDescription>Failure copy</AlertDescription>
      </Alert>,
    );
    const warningHtml = renderToStaticMarkup(
      <Alert variant="warning">
        <AlertTitle>Caution</AlertTitle>
        <AlertDescription>Double compensation warning</AlertDescription>
      </Alert>,
    );

    expect(defaultHtml).toContain('role="alert"');
    expect(defaultHtml).toContain("bg-muted");
    expect(defaultHtml).toContain("text-foreground");
    expect(defaultHtml).toContain('data-slot="alert-title"');
    expect(defaultHtml).toContain('data-slot="alert-description"');

    expect(destructiveHtml).toContain('role="alert"');
    expect(destructiveHtml).toContain("border-destructive/40");
    expect(destructiveHtml).toContain("bg-destructive/10");
    expect(destructiveHtml).toContain("text-destructive-text");
    expect(destructiveHtml).toContain("[&amp;&gt;svg]:text-destructive-text");

    expect(warningHtml).toContain('role="alert"');
    expect(warningHtml).toContain("border-l-[3px]");
    expect(warningHtml).toContain("border-l-chart-2");
    expect(warningHtml).toContain("bg-chart-2/12");
    expect(warningHtml).toContain("[&amp;&gt;svg]:text-warning-accent");
  });

  it("exports AlertDialog primitives and renders trigger cleanly", () => {
    expect(AlertDialogOverlay).toBeTypeOf("function");
    expect(AlertDialogPortal).toBeTypeOf("function");
    expect(AlertDialogContent).toBeTypeOf("function");
    expect(AlertDialogHeader).toBeTypeOf("function");
    expect(AlertDialogFooter).toBeTypeOf("function");
    expect(AlertDialogTitle).toBeTypeOf("function");
    expect(AlertDialogDescription).toBeTypeOf("function");
    expect(AlertDialogAction).toBeTypeOf("function");
    expect(AlertDialogCancel).toBeTypeOf("function");

    const html = renderToStaticMarkup(
      <AlertDialog defaultOpen={false}>
        <AlertDialogTrigger>Delete</AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete profile?</AlertDialogTitle>
            <AlertDialogDescription>
              This action is permanent.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction>Confirm</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>,
    );

    expect(html).toContain('data-slot="alert-dialog-trigger"');
    expect(html).toContain("Delete");
  });

  it("renders Badge variants including active badge tokens", () => {
    const variants = [
      { variant: "default" as const, expected: "bg-primary" },
      { variant: "secondary" as const, expected: "bg-secondary" },
      { variant: "destructive" as const, expected: "bg-destructive" },
      { variant: "outline" as const, expected: "border-border" },
      { variant: "active" as const, expected: "bg-ss-default-badge-bg" },
    ];

    for (const { variant, expected } of variants) {
      const html = renderToStaticMarkup(
        <Badge variant={variant}>{variant}</Badge>,
      );
      expect(html).toContain('data-slot="badge"');
      expect(html).toContain(expected);
      if (variant === "destructive") {
        expect(html).toContain("border-transparent");
        expect(html).toContain("text-destructive-foreground");
      }
      if (variant === "active") {
        expect(html).toContain("border-ss-default-badge-border");
        expect(html).toContain("text-ss-default-badge-fg");
      }
    }
  });

  it("renders Button variants, sizes, and defaults type=button", () => {
    const htmlDefault = renderToStaticMarkup(<Button>Save</Button>);
    expect(htmlDefault).toContain("<button");
    expect(htmlDefault).toContain('type="button"');
    expect(htmlDefault).toContain("bg-primary");
    expect(htmlDefault).toContain("text-primary-foreground");
    expect(htmlDefault).toContain("focus-visible:ring-ring");
    expect(htmlDefault).toContain("rounded-sm");

    const variantCases = [
      { variant: "secondary" as const, expected: "bg-secondary" },
      { variant: "outline" as const, expected: "border-input" },
      { variant: "ghost" as const, expected: "bg-transparent" },
      { variant: "destructive" as const, expected: "bg-destructive" },
    ];
    for (const { variant, expected } of variantCases) {
      const html = renderToStaticMarkup(
        <Button variant={variant} type="submit">
          Act
        </Button>,
      );
      expect(html).toContain('type="submit"');
      expect(html).toContain(expected);
      if (variant === "destructive") {
        expect(html).toContain("text-destructive-foreground");
        expect(html).toContain("hover:brightness-90");
      }
    }

    expect(renderToStaticMarkup(<Button size="sm">S</Button>)).toContain("h-7");
    expect(renderToStaticMarkup(<Button size="lg">L</Button>)).toContain("h-9");
    expect(renderToStaticMarkup(<Button size="icon">I</Button>)).toContain(
      "w-8",
    );
  });

  it("renders Card structure with semantic tokens and flat border styling", () => {
    const html = renderToStaticMarkup(
      <Card>
        <CardHeader>
          <CardTitle>XY Frame</CardTitle>
          <CardDescription>Measure AC, BD, and AD</CardDescription>
        </CardHeader>
        <CardContent>Form fields</CardContent>
        <CardFooter>Footer actions</CardFooter>
      </Card>,
    );

    expect(html).toContain('data-slot="card"');
    expect(html).toContain("bg-card");
    expect(html).toContain("border-border");
    expect(html).toContain("rounded-lg");
    expect(html).toContain('data-slot="card-header"');
    expect(html).toContain('data-slot="card-title"');
    expect(html).toContain('data-slot="card-description"');
    expect(html).toContain('data-slot="card-content"');
    expect(html).toContain('data-slot="card-footer"');
    expect(html).not.toContain("shadow-");
  });

  it("renders Input and Label with semantic styling and association", () => {
    const html = renderToStaticMarkup(
      <div>
        <Label htmlFor="profile-name">Profile Name</Label>
        <Input id="profile-name" placeholder="Voron-2.4" aria-invalid="true" />
      </div>,
    );

    expect(html).toContain('for="profile-name"');
    expect(html).toContain('id="profile-name"');
    expect(html).toContain('type="text"');
    expect(html).toContain("border-input");
    expect(html).toContain("bg-background");
    expect(html).toContain("focus-visible:ring-ring");
    expect(html).toContain('aria-invalid="true"');
  });

  it("renders Select trigger cleanly and exports Select subcomponents", () => {
    expect(SelectGroup).toBeTypeOf("function");
    expect(SelectLabel).toBeTypeOf("function");
    expect(SelectSeparator).toBeTypeOf("function");
    expect(SelectScrollUpButton).toBeTypeOf("function");
    expect(SelectScrollDownButton).toBeTypeOf("function");

    const html = renderToStaticMarkup(
      <Select defaultValue="voron">
        <SelectTrigger aria-label="Active profile">
          <SelectValue placeholder="Choose profile" />
        </SelectTrigger>
        <SelectContent>
          <SelectGroup>
            <SelectLabel>Saved Profiles</SelectLabel>
            <SelectItem value="voron">Voron-2.4</SelectItem>
            <SelectSeparator />
            <SelectItem value="none">None</SelectItem>
          </SelectGroup>
        </SelectContent>
      </Select>,
    );

    expect(html).toContain('data-slot="select-trigger"');
    expect(html).toContain('role="combobox"');
    expect(html).toContain('aria-label="Active profile"');
    expect(html).toContain("border-input");
  });

  it("renders Tabs with accessible tablist, tab, and tabpanel roles", () => {
    const html = renderToStaticMarkup(
      <Tabs defaultValue="calibrate">
        <TabsList aria-label="SkewShift sections">
          <TabsTrigger value="calibrate">Calibrate &amp; Models</TabsTrigger>
          <TabsTrigger value="profiles">Profiles</TabsTrigger>
        </TabsList>
        <TabsContent value="calibrate">Calibrate panel</TabsContent>
        <TabsContent value="profiles">Profiles panel</TabsContent>
      </Tabs>,
    );

    expect(html).toContain('role="tablist"');
    expect(html).toContain('role="tab"');
    expect(html).toContain('role="tabpanel"');
    expect(html).toContain('aria-selected="true"');
    expect(html).toContain("Calibrate panel");
    expect(html).toContain("bg-muted");
  });
});

describe("CopyableUrlRow", () => {
  it("renders a read-only input, associated label, Copy URL button, live status, and zero anchor tags", () => {
    const url = "https://www.klipper3d.org/Skew_Correction.html";
    const html = renderToStaticMarkup(
      <CopyableUrlRow
        id="klipper-docs"
        label="Klipper Skew Correction Documentation"
        url={url}
      />,
    );

    expect(html).toContain('data-slot="copyable-url-row"');
    expect(html).toContain('for="klipper-docs"');
    expect(html).toContain('id="klipper-docs"');
    expect(html).toContain('type="text"');
    expect(html).toMatch(/\breadonly\b/i);
    expect(html).toContain(`value="${url}"`);
    expect(html).toContain('aria-describedby="klipper-docs-status"');
    expect(html).toContain('id="klipper-docs-status"');
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Copy URL");
    expect(html).not.toMatch(/<a\b/i);
    expect(html).not.toContain('target="_blank"');
  });

  it("generates a unique linked id when id prop is omitted", () => {
    const html = renderToStaticMarkup(
      <CopyableUrlRow
        label="Marlin M852 Docs"
        url="https://marlinfw.org/docs/gcode/M852.html"
      />,
    );

    const forMatch = html.match(/for="([^"]+)"/);
    expect(forMatch).not.toBeNull();
    const generatedId = forMatch?.[1] ?? "";
    expect(html).toContain(`id="${generatedId}"`);
    expect(html).toContain(`aria-describedby="${generatedId}-status"`);
    expect(html).not.toMatch(/<a\b/i);
  });
});

describe("component safety and portal invariants", () => {
  it("portals SelectContent into #root with popper positioning and collisionPadding", () => {
    const source = readFileSync(join(UI_PRIMITIVES_DIR, "select.tsx"), "utf8");

    expect(source).toContain('document.getElementById("root")');
    expect(source).toContain("container={resolvedContainer}");
    expect(source).toContain('position = "popper"');
    expect(source).toContain("collisionPadding = 8");
    expect(source).toContain("collisionPadding={collisionPadding}");
  });

  it("portals AlertDialogContent into #root safely with dark overlay scrim", () => {
    const source = readFileSync(
      join(UI_PRIMITIVES_DIR, "alert-dialog.tsx"),
      "utf8",
    );

    expect(source).toContain('document.getElementById("root")');
    expect(source).toContain("container={resolvedContainer}");
    expect(source).toContain("bg-black/50");
    expect(source).toContain("backdrop-blur-[1px]");
  });

  it("ships all 10 required primitive files with no restricted APIs or anchors", () => {
    const primitiveFiles = readdirSync(UI_PRIMITIVES_DIR).sort();
    expect(primitiveFiles).toEqual([
      "accordion.tsx",
      "alert-dialog.tsx",
      "alert.tsx",
      "badge.tsx",
      "button.tsx",
      "card.tsx",
      "input.tsx",
      "label.tsx",
      "select.tsx",
      "tabs.tsx",
    ]);

    const allComponentPaths = [
      ...primitiveFiles.map((file) => join(UI_PRIMITIVES_DIR, file)),
      join(COMPONENTS_DIR, "CopyableUrlRow.tsx"),
    ];

    for (const filePath of allComponentPaths) {
      const source = readFileSync(filePath, "utf8");
      expect(source, filePath).not.toContain("dangerouslySetInnerHTML");
      expect(source, filePath).not.toContain('target="_blank"');
      expect(source, filePath).not.toContain("localStorage");
      expect(source, filePath).not.toContain("XMLHttpRequest");
      expect(source, filePath).not.toMatch(/\bfetch\s*\(/);
      expect(source, filePath).not.toMatch(/\bconfirm\s*\(/);
      expect(source, filePath).not.toMatch(/\balert\s*\(/);
      expect(source, filePath).not.toContain("window.confirm");
      expect(source, filePath).not.toContain("window.alert");
      expect(source, filePath).not.toContain("shadow-");
    }

    const copyableSource = readFileSync(
      join(COMPONENTS_DIR, "CopyableUrlRow.tsx"),
      "utf8",
    );
    expect(copyableSource).not.toMatch(/<a\b/i);
    expect(copyableSource).toContain("navigator.clipboard?.writeText");
    expect(copyableSource).toContain('document.execCommand("copy")');
  });
});
