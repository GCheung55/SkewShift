import { AlertCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  GLOBAL_SETTINGS_DEFAULTS,
  type GlobalPostProcessorSettings,
  type HostToPageMessage,
  type SkewPlane,
  type SkewProfileData,
} from "@/contracts/profiles";
import {
  createPageBridge,
  type PageBridgeClient,
  type RawOrcaPageBridge,
} from "@/lib/orcaBridge";
import { cn } from "@/lib/utils";
import { isGlobalSettingsField } from "@/page/AdvancedGlobalSettingsAccordion";
import { CalibrateTab } from "@/page/CalibrateTab";
import { FirmwareTab } from "@/page/FirmwareTab";
import { GuideTab } from "@/page/GuideTab";
import { ProfilesTab } from "@/page/ProfilesTab";

export type PageTabId = "calibrate" | "profiles" | "firmware" | "guide";

export interface PageHostError {
  code: string;
  message: string;
  field: string | null;
}

export type PendingPageAction =
  | { kind: "calibrate_save"; name: string }
  | { kind: "profiles_save"; name: string }
  | { kind: "delete_profile"; name: string }
  | { kind: "save_global_settings" };

export interface SyncActionResolution {
  topLevelStatusMessage: string | null;
  profilesSaveStatusMessage: string | null;
  incrementCalibrateSaveCounter: boolean;
  incrementProfilesSaveCounter: boolean;
}

export interface PageAppProps {
  initialTab?: PageTabId;
  initialProfiles?: Record<string, SkewProfileData>;
  initialGlobalSettings?: GlobalPostProcessorSettings;
  initialStlPaths?: Record<SkewPlane, string> | null;
  initialGuideSection?: string;
  initialStatusMessage?: string | null;
  initialHostError?: PageHostError | null;
}

const PAGE_TAB_LABELS: Record<PageTabId, string> = {
  calibrate: "Calibrate & Models",
  profiles: "Profiles",
  firmware: "Firmware Commands",
  guide: "Guide / How-To",
};

const PAGE_TAB_SET: ReadonlySet<string> = new Set<PageTabId>([
  "calibrate",
  "profiles",
  "firmware",
  "guide",
]);

function isPageTabId(value: string): value is PageTabId {
  return PAGE_TAB_SET.has(value);
}

/**
 * Determine whether the currently active tab has unsaved draft edits.
 */
export function isTabDirty(
  activeTab: PageTabId,
  dirty: { calibrate: boolean; profiles: boolean },
): boolean {
  if (activeTab === "calibrate") {
    return dirty.calibrate;
  }
  if (activeTab === "profiles") {
    return dirty.profiles;
  }
  return false;
}

/**
 * Determine whether a host error should be shown in the top-level alert banner
 * rather than being delegated to an inline field error inside the active tab.
 */
export function shouldShowTopLevelHostError(params: {
  activeTab: PageTabId;
  hostError: PageHostError | null;
  hasSavedProfiles: boolean;
}): boolean {
  const { activeTab, hostError, hasSavedProfiles } = params;
  if (hostError === null) {
    return false;
  }
  if (
    hostError.field === null ||
    activeTab === "firmware" ||
    activeTab === "guide"
  ) {
    return true;
  }
  if (activeTab === "calibrate" && isGlobalSettingsField(hostError.field)) {
    return true;
  }
  if (activeTab === "profiles") {
    if (isGlobalSettingsField(hostError.field)) {
      return false;
    }
    return !hasSavedProfiles;
  }
  return false;
}

/**
 * Map a pending host action to the status copy and save-counter increments
 * triggered when the corresponding `state_sync` arrives.
 */
export function deriveSyncStatusMessage(
  action: PendingPageAction | null,
): SyncActionResolution {
  if (action === null) {
    return {
      topLevelStatusMessage: null,
      profilesSaveStatusMessage: null,
      incrementCalibrateSaveCounter: false,
      incrementProfilesSaveCounter: false,
    };
  }
  switch (action.kind) {
    case "calibrate_save":
      return {
        topLevelStatusMessage: `Saved profile "${action.name}".`,
        profilesSaveStatusMessage: null,
        incrementCalibrateSaveCounter: true,
        incrementProfilesSaveCounter: false,
      };
    case "profiles_save":
      return {
        topLevelStatusMessage: null,
        profilesSaveStatusMessage: `Saved profile "${action.name}".`,
        incrementCalibrateSaveCounter: false,
        incrementProfilesSaveCounter: true,
      };
    case "delete_profile":
      return {
        topLevelStatusMessage: `Deleted profile "${action.name}".`,
        profilesSaveStatusMessage: null,
        incrementCalibrateSaveCounter: false,
        incrementProfilesSaveCounter: false,
      };
    case "save_global_settings":
      return {
        topLevelStatusMessage: "Saved advanced post-processor settings.",
        profilesSaveStatusMessage: null,
        incrementCalibrateSaveCounter: false,
        incrementProfilesSaveCounter: false,
      };
  }
}

type PageWindowOrca = RawOrcaPageBridge & {
  onTheme?: (cb: (theme: string) => void) => void;
};

function getWindowOrca(): PageWindowOrca | null {
  if (typeof window === "undefined") {
    return null;
  }
  const candidate = (window as { orca?: unknown }).orca;
  if (!candidate || typeof candidate !== "object") {
    return null;
  }
  return candidate as PageWindowOrca;
}

export function PageApp({
  initialTab = "calibrate",
  initialProfiles = {},
  initialGlobalSettings = GLOBAL_SETTINGS_DEFAULTS,
  initialStlPaths = null,
  initialGuideSection = "calibrate-xy",
  initialStatusMessage = null,
  initialHostError = null,
}: PageAppProps) {
  const [activeTab, setActiveTab] = useState<PageTabId>(initialTab);
  const [profiles, setProfiles] =
    useState<Record<string, SkewProfileData>>(initialProfiles);
  const [globalSettings, setGlobalSettings] =
    useState<GlobalPostProcessorSettings>(initialGlobalSettings);
  const [stlPaths, setStlPaths] = useState<Record<SkewPlane, string> | null>(
    initialStlPaths,
  );
  const [guideOpenSection, setGuideOpenSection] =
    useState<string>(initialGuideSection);
  const [firmwareProfileName, setFirmwareProfileName] = useState<string | null>(
    null,
  );
  const [statusMessage, setStatusMessage] = useState<string | null>(
    initialStatusMessage,
  );
  const [profilesSaveStatusMessage, setProfilesSaveStatusMessage] = useState<
    string | null
  >(null);
  const [hostError, setHostError] = useState<PageHostError | null>(
    initialHostError,
  );
  const [calibrateSaveCounter, setCalibrateSaveCounter] = useState(0);
  const [profilesSaveCounter, setProfilesSaveCounter] = useState(0);
  const [calibrateDirty, setCalibrateDirty] = useState(false);
  const [profilesDirty, setProfilesDirty] = useState(false);
  const [pendingNavigation, setPendingNavigation] = useState<{
    tab: PageTabId;
    guideSectionId?: string;
  } | null>(null);
  const [isStandalone, setIsStandalone] = useState(false);

  const bridgeRef = useRef<PageBridgeClient | null>(null);
  const themeRegisteredRef = useRef(false);
  const pendingActionsRef = useRef<PendingPageAction[]>([]);

  useEffect(() => {
    const rawOrca = getWindowOrca();

    if (
      !themeRegisteredRef.current &&
      rawOrca &&
      typeof rawOrca.onTheme === "function"
    ) {
      themeRegisteredRef.current = true;
      rawOrca.onTheme((theme) => {
        if (theme === "light" || theme === "dark") {
          document.documentElement.setAttribute("data-orca-theme", theme);
        }
      });
    }

    if (!bridgeRef.current) {
      const bridge = createPageBridge(rawOrca);
      bridgeRef.current = bridge;
      setIsStandalone(bridge.isStandalone);
    }

    bridgeRef.current.mount((msg: HostToPageMessage) => {
      if (msg.type === "state_sync") {
        setProfiles(msg.profiles);
        setGlobalSettings(msg.global_settings);
        setStlPaths(msg.stl_paths);
        setFirmwareProfileName((current) =>
          current !== null && !Object.hasOwn(msg.profiles, current)
            ? null
            : current,
        );
        setHostError(null);

        const pendingAction = pendingActionsRef.current.shift() ?? null;
        if (pendingAction !== null) {
          const resolution = deriveSyncStatusMessage(pendingAction);
          setStatusMessage(resolution.topLevelStatusMessage);
          setProfilesSaveStatusMessage(resolution.profilesSaveStatusMessage);
          if (resolution.incrementCalibrateSaveCounter) {
            setCalibrateSaveCounter((count) => count + 1);
          }
          if (resolution.incrementProfilesSaveCounter) {
            setProfilesSaveCounter((count) => count + 1);
          }
        }
        return;
      }

      if (msg.type === "calibration_stls_ready") {
        setStlPaths(msg.stl_paths);
        setHostError(null);
        setStatusMessage("Calibration STL paths are ready.");
        return;
      }

      if (msg.type === "error") {
        pendingActionsRef.current.shift();
        setStatusMessage(null);
        setProfilesSaveStatusMessage(null);
        setHostError({
          code: msg.code,
          message: msg.message,
          field: msg.field,
        });
      }
    });
  }, []);

  const handleCalibrateDirtyChange = useCallback((isDirty: boolean) => {
    setCalibrateDirty(isDirty);
  }, []);

  const handleProfilesDirtyChange = useCallback((isDirty: boolean) => {
    setProfilesDirty(isDirty);
  }, []);

  function commitNavigation(targetTab: PageTabId, guideSectionId?: string) {
    setHostError(null);
    setProfilesSaveStatusMessage(null);
    if (guideSectionId !== undefined) {
      setGuideOpenSection(guideSectionId);
    }
    setActiveTab(targetTab);
  }

  function requestNavigation(targetTab: PageTabId, guideSectionId?: string) {
    if (targetTab === activeTab) {
      if (guideSectionId !== undefined) {
        setGuideOpenSection(guideSectionId);
      }
      return;
    }
    if (
      isTabDirty(activeTab, {
        calibrate: calibrateDirty,
        profiles: profilesDirty,
      })
    ) {
      setPendingNavigation({ tab: targetTab, guideSectionId });
      return;
    }
    commitNavigation(targetTab, guideSectionId);
  }

  function handleViewGuide(sectionId: string) {
    requestNavigation("guide", sectionId);
  }

  function handleConfirmDiscardSwitch() {
    const nav = pendingNavigation;
    setPendingNavigation(null);
    if (!nav) {
      return;
    }
    if (activeTab === "calibrate") {
      setCalibrateDirty(false);
    } else if (activeTab === "profiles") {
      setProfilesDirty(false);
    }
    commitNavigation(nav.tab, nav.guideSectionId);
  }

  function handleExportStls() {
    setHostError(null);
    setStatusMessage(null);
    bridgeRef.current?.send({ type: "export_calibration_stls" });
  }

  function handleCalibrateSaveProfile(payload: {
    name: string;
    previous_name: null;
    profile: SkewProfileData;
    allow_overwrite: false;
  }) {
    pendingActionsRef.current.push({
      kind: "calibrate_save",
      name: payload.name,
    });
    setHostError(null);
    setStatusMessage(null);
    setProfilesSaveStatusMessage(null);
    bridgeRef.current?.send({
      type: "save_profile",
      name: payload.name,
      previous_name: payload.previous_name,
      profile: payload.profile,
      allow_overwrite: payload.allow_overwrite,
    });
  }

  function handleProfilesSaveProfile(payload: {
    name: string;
    previous_name: string | null;
    profile: SkewProfileData;
    allow_overwrite: boolean;
  }) {
    pendingActionsRef.current.push({
      kind: "profiles_save",
      name: payload.name,
    });
    setHostError(null);
    setStatusMessage(null);
    setProfilesSaveStatusMessage(null);
    bridgeRef.current?.send({
      type: "save_profile",
      name: payload.name,
      previous_name: payload.previous_name,
      profile: payload.profile,
      allow_overwrite: payload.allow_overwrite,
    });
  }

  function handleDeleteProfile(name: string) {
    pendingActionsRef.current.push({ kind: "delete_profile", name });
    setHostError(null);
    setStatusMessage(null);
    setProfilesSaveStatusMessage(null);
    bridgeRef.current?.send({ type: "delete_profile", name });
  }

  function handleSaveGlobalSettings(settings: GlobalPostProcessorSettings) {
    pendingActionsRef.current.push({ kind: "save_global_settings" });
    setHostError(null);
    setStatusMessage(null);
    setProfilesSaveStatusMessage(null);
    bridgeRef.current?.send({
      type: "save_global_settings",
      global_settings: settings,
    });
  }

  const hasSavedProfiles = Object.keys(profiles).length > 0;
  const showTopLevelError = shouldShowTopLevelHostError({
    activeTab,
    hostError,
    hasSavedProfiles,
  });

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground">
      <header className="w-full border-b border-border bg-sidebar">
        <div className="mx-auto flex w-full max-w-[960px] flex-wrap items-center justify-between gap-4 px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-3">
            <svg
              xmlns="http://www.w3.org/2000/svg"
              width="36"
              height="36"
              viewBox="0 0 64 64"
              className="shrink-0"
              aria-hidden="true"
            >
              <polygon
                points="17.5,18.2 55.5,7.9 46.5,45.8 8.5,56.1"
                fill="var(--ss-brand-cyan)"
                fillOpacity="0.12"
              />
              <rect
                x="10.5"
                y="11.6"
                width="43"
                height="40.8"
                fill="var(--ss-brand-cyan)"
                fillOpacity="0.06"
              />
              <rect
                x="10.5"
                y="11.6"
                width="43"
                height="40.8"
                fill="none"
                stroke="var(--ss-brand-cyan)"
                strokeWidth="3.0"
                strokeLinejoin="miter"
              />
              <polygon
                points="17.5,18.2 55.5,7.9 46.5,45.8 8.5,56.1"
                fill="none"
                stroke="var(--ss-brand-emerald)"
                strokeWidth="2.7"
                strokeLinejoin="miter"
              />
            </svg>
            <div className="min-w-0">
              <h1 className="text-[18px] leading-[24px] font-semibold tracking-[-0.015em] text-foreground">
                SkewShift
              </h1>
              <p className="text-xs leading-relaxed text-muted-foreground text-pretty">
                In-slicer XY, XZ, and YZ axis skew calibration and arc-safe
                G-code compensation.
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {isStandalone ? (
              <Badge variant="secondary">Standalone preview</Badge>
            ) : null}
            <Badge variant="outline" className="shrink-0 font-mono">
              orca.pages
            </Badge>
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-[960px] flex-1 min-w-0 flex-col gap-5 px-5 py-5">
        <Tabs
          value={activeTab}
          onValueChange={(value) => {
            if (isPageTabId(value)) {
              requestNavigation(value);
            }
          }}
          className="gap-5"
        >
          <TabsList aria-label="SkewShift sections">
            <TabsTrigger value="calibrate">
              {PAGE_TAB_LABELS.calibrate}
            </TabsTrigger>
            <TabsTrigger value="profiles">
              {PAGE_TAB_LABELS.profiles}
            </TabsTrigger>
            <TabsTrigger value="firmware">
              {PAGE_TAB_LABELS.firmware}
            </TabsTrigger>
            <TabsTrigger value="guide">{PAGE_TAB_LABELS.guide}</TabsTrigger>
          </TabsList>

          <p
            role="status"
            aria-live="polite"
            className={cn(
              "rounded-sm border border-border border-l-[3px] border-l-ring bg-card px-3.5 py-2 text-xs font-medium text-foreground",
              !statusMessage && "sr-only",
            )}
          >
            {statusMessage ?? ""}
          </p>

          {showTopLevelError && hostError ? (
            <Alert variant="destructive" data-testid="page-host-error">
              <AlertCircle aria-hidden="true" />
              <AlertDescription>{hostError.message}</AlertDescription>
            </Alert>
          ) : null}

          <TabsContent value="calibrate">
            <CalibrateTab
              profiles={profiles}
              stlPaths={stlPaths}
              onExportStls={handleExportStls}
              onSaveProfile={handleCalibrateSaveProfile}
              onViewGuide={handleViewGuide}
              onDirtyChange={handleCalibrateDirtyChange}
              hostError={
                activeTab === "calibrate" && !showTopLevelError
                  ? hostError
                  : null
              }
              saveCounter={calibrateSaveCounter}
            />
          </TabsContent>

          <TabsContent value="profiles">
            <ProfilesTab
              profiles={profiles}
              globalSettings={globalSettings}
              onSaveProfile={handleProfilesSaveProfile}
              onDeleteProfile={handleDeleteProfile}
              onSaveGlobalSettings={handleSaveGlobalSettings}
              onDirtyChange={handleProfilesDirtyChange}
              hostError={
                activeTab === "profiles" && !showTopLevelError
                  ? hostError
                  : null
              }
              saveStatusMessage={profilesSaveStatusMessage}
              saveCounter={profilesSaveCounter}
            />
          </TabsContent>

          <TabsContent value="firmware">
            <FirmwareTab
              profiles={profiles}
              selectedProfileName={firmwareProfileName}
              onSelectProfileName={setFirmwareProfileName}
            />
          </TabsContent>

          <TabsContent value="guide">
            <GuideTab
              openSection={guideOpenSection}
              onOpenSectionChange={setGuideOpenSection}
            />
          </TabsContent>
        </Tabs>
      </main>

      <AlertDialog
        open={pendingNavigation !== null}
        onOpenChange={(open) => {
          if (!open) {
            setPendingNavigation(null);
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard Unsaved Changes?</AlertDialogTitle>
            <AlertDialogDescription>
              Switching away from{" "}
              <strong className="font-semibold text-foreground">
                {PAGE_TAB_LABELS[activeTab]}
              </strong>{" "}
              will discard your unsaved edits.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep Editing</AlertDialogCancel>
            <AlertDialogAction onClick={handleConfirmDiscardSwitch}>
              Discard &amp; Switch
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
