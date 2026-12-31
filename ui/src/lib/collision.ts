export const MAX_PROFILE_NAME_LENGTH = 80;

const COPY_SUFFIX_RE = / \(Copy(?: [1-9]\d*)?\)$/;

/**
 * Return true if `value` contains ASCII or Unicode control characters / line breaks
 * matching `src/skewshift/profile_store.py:_PROFILE_NAME_CONTROL_RE`.
 * Implemented via charCode checks so no regex control characters are needed.
 */
export function hasControlCharacters(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (
      code <= 0x1f ||
      code === 0x7f ||
      code === 0x85 ||
      code === 0x2028 ||
      code === 0x2029
    ) {
      return true;
    }
  }
  return false;
}

export type ProfileNameValidationResult =
  | { ok: true; value: string }
  | { ok: false; error: string };

/**
 * Validate and trim a SkewShift profile name (1..80 printable single-line chars).
 * Mirrors `src/skewshift/profile_store.py:validate_profile_name`.
 */
export function validateProfileName(
  name: unknown,
): ProfileNameValidationResult {
  if (typeof name !== "string") {
    return { ok: false, error: "Profile name must be a string." };
  }
  if (hasControlCharacters(name)) {
    return {
      ok: false,
      error: "Profile name must not contain control characters or line breaks.",
    };
  }
  const trimmed = name.trim();
  if (trimmed.length < 1 || trimmed.length > MAX_PROFILE_NAME_LENGTH) {
    return {
      ok: false,
      error: `Profile name must be between 1 and ${MAX_PROFILE_NAME_LENGTH} characters after trimming.`,
    };
  }
  return { ok: true, value: trimmed };
}

/**
 * Optimistically check whether `name` collides case-insensitively with any name
 * in `existingNames`. Python `.casefold()` remains authoritative on save.
 */
export function hasCaseInsensitiveCollision(
  name: string,
  existingNames: Iterable<string>,
  excludeName: string | null = null,
): boolean {
  const targetLower = name.trim().toLowerCase();
  const trimmedExclude = excludeName === null ? null : excludeName.trim();
  for (const existing of existingNames) {
    const existingTrimmed = existing.trim();
    if (trimmedExclude !== null && existingTrimmed === trimmedExclude) {
      continue;
    }
    if (existingTrimmed.toLowerCase() === targetLower) {
      return true;
    }
  }
  return false;
}

/**
 * Iteratively strip trailing ` (Copy)` or ` (Copy N)` suffixes (positive integer N).
 */
export function stripCopySuffix(name: string): string {
  let result = name.trimEnd();
  while (COPY_SUFFIX_RE.test(result)) {
    result = result.replace(COPY_SUFFIX_RE, "").trimEnd();
  }
  return result;
}

/**
 * Resolve a deterministic, case-insensitively unique copy name within 80 chars:
 * `<Base> (Copy)`, `<Base> (Copy 2)`, `<Base> (Copy 3)`, ...
 */
export function resolveCopyName(
  baseName: string,
  existingNames: Iterable<string>,
): string {
  const existingLower = new Set<string>();
  for (const existing of existingNames) {
    existingLower.add(existing.trim().toLowerCase());
  }

  const stripped = stripCopySuffix(baseName.trim());
  const cleanBase = stripped.length > 0 ? stripped : "Profile";

  for (let n = 1; ; n += 1) {
    const suffix = n === 1 ? " (Copy)" : ` (Copy ${n})`;
    const maxBaseLength = MAX_PROFILE_NAME_LENGTH - suffix.length;
    const truncatedBase = cleanBase.slice(0, maxBaseLength).trimEnd();
    const candidate = `${truncatedBase}${suffix}`;
    if (!existingLower.has(candidate.toLowerCase())) {
      return candidate;
    }
  }
}
