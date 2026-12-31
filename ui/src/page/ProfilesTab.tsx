import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ALL_PLANES,
  createEmptyProfileDraft,
  draftToProfileData,
  isDraftDirty,
  type ProfileDraft,
  ProfileEditorFields,
  profileDataToDraft,
} from "@/components/ProfileEditorFields";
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
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type {
  GlobalPostProcessorSettings,
  SkewPlane,
  SkewProfileData,
} from "@/contracts/profiles";
import {
  hasCaseInsensitiveCollision,
  resolveCopyName,
  validateProfileName,
} from "@/lib/collision";
import { getActivePlanes } from "@/lib/skewMath";
import { cn } from "@/lib/utils";
import {
  AdvancedGlobalSettingsAccordion,
  isGlobalSettingsField,
} from "@/page/AdvancedGlobalSettingsAccordion";

const PLANE_LABEL: Record<SkewPlane, string> = {
  xy: "XY",
  xz: "XZ",
  yz: "YZ",
};

export function sortProfileNames(
  profiles: Record<string, SkewProfileData>,
): string[] {
  return Object.keys(profiles).sort((a, b) => a.localeCompare(b));
}

export function getNextProfileCopyName(
  draftName: string,
  previousName: string | null,
  existingNames: Iterable<string>,
): string {
  const base = draftName.trim() || previousName?.trim() || "Profile";
  return resolveCopyName(base, existingNames);
}

type PendingDiscardAction =
  | { kind: "select"; name: string }
  | { kind: "new" }
  | { kind: "reset" };

export interface ProfilesTabProps {
  profiles: Record<string, SkewProfileData>;
  globalSettings: GlobalPostProcessorSettings;
  onSaveProfile: (payload: {
    name: string;
    previous_name: string | null;
    profile: SkewProfileData;
    allow_overwrite: boolean;
  }) => void;
  onDeleteProfile: (name: string) => void;
  onSaveGlobalSettings: (settings: GlobalPostProcessorSettings) => void;
  onDirtyChange?: (isDirty: boolean) => void;
  hostError?: { code: string; message: string; field: string | null } | null;
  saveStatusMessage?: string | null;
  saveCounter?: number;
}

export function ProfilesTab({
  profiles,
  globalSettings,
  onSaveProfile,
  onDeleteProfile,
  onSaveGlobalSettings,
  onDirtyChange,
  hostError = null,
  saveStatusMessage = null,
  saveCounter = 0,
}: ProfilesTabProps) {
  const sortedNames = useMemo(() => sortProfileNames(profiles), [profiles]);
  const initialSelected = sortedNames[0] ?? null;

  const [selectedName, setSelectedName] = useState<string | null>(
    initialSelected,
  );
  const [isCreatingNew, setIsCreatingNew] = useState(false);
  const [draft, setDraft] = useState<ProfileDraft>(() =>
    initialSelected !== null && profiles[initialSelected]
      ? profileDataToDraft(initialSelected, profiles[initialSelected])
      : createEmptyProfileDraft("diagonal"),
  );
  const [baseline, setBaseline] = useState<ProfileDraft>(() =>
    initialSelected !== null && profiles[initialSelected]
      ? profileDataToDraft(initialSelected, profiles[initialSelected])
      : createEmptyProfileDraft("diagonal"),
  );

  const [localError, setLocalError] = useState<{
    field: string | null;
    message: string;
    token: number;
  } | null>(null);
  const [hostErrorDismissed, setHostErrorDismissed] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [pendingDiscard, setPendingDiscard] =
    useState<PendingDiscardAction | null>(null);

  const prevSaveCounterRef = useRef(saveCounter);
  const pendingSelectionRef = useRef<string | null>(null);
  const errorTokenRef = useRef(0);

  const isDirty = isDraftDirty(draft, baseline);
  const showEditor = isCreatingNew || selectedName !== null;

  const profileHostError =
    hostError && !isGlobalSettingsField(hostError.field) ? hostError : null;
  const globalHostError =
    hostError && isGlobalSettingsField(hostError.field) ? hostError : null;

  useEffect(() => {
    onDirtyChange?.(isDirty);
  }, [isDirty, onDirtyChange]);

  useEffect(() => {
    if (profileHostError) {
      setHostErrorDismissed(false);
      pendingSelectionRef.current = null;
    }
  }, [profileHostError]);

  const loadProfileIntoEditor = useCallback(
    (name: string, data: SkewProfileData) => {
      const nextDraft = profileDataToDraft(name, data);
      setSelectedName(name);
      setIsCreatingNew(false);
      setDraft(nextDraft);
      setBaseline(nextDraft);
      setLocalError(null);
      setHostErrorDismissed(true);
    },
    [],
  );

  function enterNewProfileMode() {
    const empty = createEmptyProfileDraft("diagonal");
    setSelectedName(null);
    setIsCreatingNew(true);
    setDraft(empty);
    setBaseline(empty);
    setLocalError(null);
    setHostErrorDismissed(true);
  }

  const enterEmptyState = useCallback(() => {
    const empty = createEmptyProfileDraft("diagonal");
    setSelectedName(null);
    setIsCreatingNew(false);
    setDraft(empty);
    setBaseline(empty);
    setLocalError(null);
  }, []);

  // Reconcile incoming `profiles` prop updates (`state_sync`) and acknowledged saves.
  useEffect(() => {
    const saveAcknowledged = saveCounter !== prevSaveCounterRef.current;
    if (saveAcknowledged) {
      prevSaveCounterRef.current = saveCounter;
      const targetName = pendingSelectionRef.current;
      if (targetName === null && isDirty) {
        return;
      }
      pendingSelectionRef.current = null;

      if (targetName && Object.hasOwn(profiles, targetName)) {
        loadProfileIntoEditor(targetName, profiles[targetName]);
        return;
      }

      if (selectedName && Object.hasOwn(profiles, selectedName)) {
        loadProfileIntoEditor(selectedName, profiles[selectedName]);
        return;
      }

      const fallback = sortedNames[0] ?? null;
      if (fallback !== null) {
        loadProfileIntoEditor(fallback, profiles[fallback]);
      } else {
        enterEmptyState();
      }
      return;
    }

    // Never clobber an active dirty draft on unrelated `state_sync` updates.
    if (isDirty) {
      return;
    }

    if (selectedName !== null) {
      if (Object.hasOwn(profiles, selectedName)) {
        const refreshed = profileDataToDraft(
          selectedName,
          profiles[selectedName],
        );
        if (isDraftDirty(refreshed, baseline)) {
          setDraft(refreshed);
          setBaseline(refreshed);
        }
      } else {
        const fallback = sortedNames[0] ?? null;
        if (fallback !== null) {
          loadProfileIntoEditor(fallback, profiles[fallback]);
        } else {
          enterEmptyState();
        }
      }
      return;
    }

    if (!isCreatingNew && sortedNames.length > 0) {
      const first = sortedNames[0];
      loadProfileIntoEditor(first, profiles[first]);
    }
  }, [
    profiles,
    sortedNames,
    saveCounter,
    isDirty,
    isCreatingNew,
    selectedName,
    baseline,
    loadProfileIntoEditor,
    enterEmptyState,
  ]);

  function reportLocalError(field: string | null, message: string) {
    errorTokenRef.current += 1;
    setLocalError({ field, message, token: errorTokenRef.current });
  }

  function handleDraftChange(next: ProfileDraft) {
    setDraft(next);
    setLocalError(null);
    setHostErrorDismissed(true);
  }

  function handleRequestSelectProfile(name: string) {
    if (name === selectedName && !isCreatingNew) {
      return;
    }
    if (isDirty) {
      setPendingDiscard({ kind: "select", name });
      return;
    }
    if (Object.hasOwn(profiles, name)) {
      loadProfileIntoEditor(name, profiles[name]);
    }
  }

  function handleRequestNewProfile() {
    if (isDirty) {
      setPendingDiscard({ kind: "new" });
      return;
    }
    enterNewProfileMode();
  }

  function handleRequestReset() {
    if (!isDirty) {
      return;
    }
    setPendingDiscard({ kind: "reset" });
  }

  function handleConfirmDiscard() {
    const action = pendingDiscard;
    setPendingDiscard(null);
    if (!action) {
      return;
    }
    if (action.kind === "select") {
      if (Object.hasOwn(profiles, action.name)) {
        loadProfileIntoEditor(action.name, profiles[action.name]);
      } else {
        const fallback = sortedNames[0] ?? null;
        if (fallback !== null) {
          loadProfileIntoEditor(fallback, profiles[fallback]);
        } else {
          enterEmptyState();
        }
      }
      return;
    }
    if (action.kind === "new") {
      enterNewProfileMode();
      return;
    }
    // reset
    setDraft(baseline);
    setLocalError(null);
    setHostErrorDismissed(true);
  }

  function handleSaveOverwrite() {
    const nameResult = validateProfileName(draft.name);
    if (!nameResult.ok) {
      reportLocalError("name", nameResult.error);
      return;
    }

    if (
      hasCaseInsensitiveCollision(nameResult.value, sortedNames, selectedName)
    ) {
      reportLocalError(
        "name",
        `A profile named "${nameResult.value}" already exists (names are unique case-insensitively).`,
      );
      return;
    }

    const converted = draftToProfileData(draft, ALL_PLANES);
    if (!converted.ok) {
      reportLocalError(converted.field, converted.message);
      return;
    }

    setLocalError(null);
    setHostErrorDismissed(true);
    pendingSelectionRef.current = nameResult.value;
    onSaveProfile({
      name: nameResult.value,
      previous_name: selectedName,
      profile: converted.profile,
      allow_overwrite: selectedName !== null,
    });
  }

  function handleSaveCopy() {
    const converted = draftToProfileData(draft, ALL_PLANES);
    if (!converted.ok) {
      reportLocalError(converted.field, converted.message);
      return;
    }

    const copyName = getNextProfileCopyName(
      draft.name,
      selectedName,
      sortedNames,
    );
    const nameCheck = validateProfileName(copyName);
    if (!nameCheck.ok) {
      reportLocalError("name", nameCheck.error);
      return;
    }

    setLocalError(null);
    setHostErrorDismissed(true);
    pendingSelectionRef.current = nameCheck.value;
    onSaveProfile({
      name: nameCheck.value,
      previous_name: null,
      profile: converted.profile,
      allow_overwrite: false,
    });
  }

  function handleConfirmDelete() {
    setDeleteDialogOpen(false);
    if (selectedName === null) {
      return;
    }
    const deleted = selectedName;
    const remaining = sortedNames.filter((name) => name !== deleted);
    onDeleteProfile(deleted);
    if (remaining.length > 0 && Object.hasOwn(profiles, remaining[0])) {
      loadProfileIntoEditor(remaining[0], profiles[remaining[0]]);
    } else {
      enterEmptyState();
    }
  }

  const effectiveError =
    localError !== null
      ? {
          field: localError.field,
          message: localError.message,
          token: localError.token,
        }
      : profileHostError && !hostErrorDismissed
        ? {
            field: profileHostError.field,
            message: profileHostError.message,
            token: 0,
          }
        : null;

  return (
    <div data-slot="profiles-tab" className="flex flex-col gap-6">
      <div className="grid grid-cols-1 items-start gap-5 md:grid-cols-[260px_minmax(0,1fr)]">
        {/* Left Column: Saved Profiles */}
        <aside aria-labelledby="saved-profiles-heading" className="min-w-0">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2 space-y-0 pb-3">
              <CardTitle id="saved-profiles-heading">Saved Profiles</CardTitle>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleRequestNewProfile}
              >
                + New Profile
              </Button>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {sortedNames.length > 0 ? (
                <div
                  role="listbox"
                  aria-label="Calibration profiles"
                  className="flex flex-col gap-2"
                >
                  {sortedNames.map((name) => {
                    const data = profiles[name];
                    const activePlanes = getActivePlanes(data.factors);
                    const isSelected = !isCreatingNew && name === selectedName;

                    return (
                      <button
                        key={name}
                        type="button"
                        role="option"
                        aria-selected={isSelected}
                        data-profile-name={name}
                        onClick={() => handleRequestSelectProfile(name)}
                        className={cn(
                          "flex w-full cursor-pointer flex-col gap-2 rounded-lg p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                          isSelected
                            ? "border-2 border-primary bg-primary/5"
                            : "border border-border bg-card hover:bg-muted/60",
                        )}
                      >
                        <span className="truncate font-mono text-xs font-medium text-foreground">
                          {name}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {activePlanes.length > 0 ? (
                            activePlanes.map((plane) => (
                              <Badge
                                key={plane}
                                variant="active"
                                className="font-mono"
                              >
                                {PLANE_LABEL[plane]}
                              </Badge>
                            ))
                          ) : (
                            <Badge variant="secondary">No active skew</Badge>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <p className="rounded-sm border border-border bg-muted px-3 py-3 text-xs leading-relaxed text-muted-foreground">
                  No saved profiles yet. Click{" "}
                  <strong className="font-semibold text-foreground">
                    + New Profile
                  </strong>{" "}
                  to create one, or calibrate on the Calibrate &amp; Models tab.
                </p>
              )}
            </CardContent>
          </Card>
        </aside>

        {/* Right Column: Profile Editor */}
        <section aria-labelledby="edit-profile-heading" className="min-w-0">
          {showEditor ? (
            <Card>
              <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0 border-b border-border">
                <CardTitle id="edit-profile-heading">
                  {selectedName !== null ? (
                    <>
                      Edit Profile:{" "}
                      <span className="font-mono">{selectedName}</span>
                    </>
                  ) : (
                    "New Profile"
                  )}
                </CardTitle>
                {isDirty ? (
                  <Badge
                    variant="outline"
                    className="gap-1.5 border-chart-2/50 bg-chart-2/12 text-warning-accent"
                  >
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 rounded-full bg-warning-accent"
                    />
                    <span>Unsaved changes</span>
                  </Badge>
                ) : null}
              </CardHeader>

              <CardContent className="flex flex-col gap-4 pt-5">
                <p
                  role="status"
                  aria-live="polite"
                  className={cn(
                    "text-xs font-medium text-ss-default-badge-fg",
                    !saveStatusMessage && "sr-only",
                  )}
                >
                  {saveStatusMessage ?? ""}
                </p>

                <ProfileEditorFields
                  idPrefix="profiles"
                  draft={draft}
                  onChange={handleDraftChange}
                  visiblePlanes={ALL_PLANES}
                  errorField={effectiveError?.field ?? null}
                  errorMessage={effectiveError?.message ?? null}
                  errorToken={effectiveError?.token ?? 0}
                />
              </CardContent>

              <CardFooter className="justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  {selectedName !== null ? (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setDeleteDialogOpen(true)}
                      className="border-destructive text-destructive-text hover:bg-destructive/10"
                    >
                      Delete
                    </Button>
                  ) : null}
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!isDirty}
                    onClick={handleRequestReset}
                  >
                    Cancel (Reset)
                  </Button>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={handleSaveCopy}
                  >
                    Save as New Copy
                  </Button>
                  <Button type="button" onClick={handleSaveOverwrite}>
                    Save Changes (Overwrite)
                  </Button>
                </div>
              </CardFooter>
            </Card>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle id="edit-profile-heading">
                  No Saved Profiles
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col items-start gap-3">
                <p className="text-xs leading-relaxed text-muted-foreground">
                  Create a profile to store XY, XZ, and YZ skew measurements, or
                  run guided calibration on the Calibrate &amp; Models tab.
                </p>
                <Button type="button" onClick={handleRequestNewProfile}>
                  + New Profile
                </Button>
              </CardContent>
            </Card>
          )}
        </section>
      </div>

      {/* Bottom Collapsed Global Post-Processor Settings Accordion */}
      <AdvancedGlobalSettingsAccordion
        globalSettings={globalSettings}
        onSaveGlobalSettings={onSaveGlobalSettings}
        hostError={globalHostError}
      />

      {/* Delete Confirmation AlertDialog */}
      <AlertDialog open={deleteDialogOpen} onOpenChange={setDeleteDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete Profile</AlertDialogTitle>
            <AlertDialogDescription>
              Permanently delete profile{" "}
              <strong className="font-mono font-semibold text-foreground">
                {selectedName}
              </strong>
              ? This removal is permanent and cannot be undone. Any global
              default or process preset referencing it will report a missing
              profile until updated.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleConfirmDelete}
              className="bg-destructive text-destructive-foreground hover:brightness-90"
            >
              Delete Permanently
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Unsaved Changes Confirmation AlertDialog */}
      <AlertDialog
        open={pendingDiscard !== null}
        onOpenChange={(open) => {
          if (!open) {
            setPendingDiscard(null);
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard Unsaved Changes?</AlertDialogTitle>
            <AlertDialogDescription>
              {pendingDiscard?.kind === "reset"
                ? "Resetting this profile will discard your unsaved edits."
                : pendingDiscard?.kind === "new"
                  ? "Creating a new profile will discard your unsaved edits to the current profile."
                  : "Switching profiles will discard your unsaved edits to the current profile."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep Editing</AlertDialogCancel>
            <AlertDialogAction onClick={handleConfirmDiscard}>
              Discard Changes
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
