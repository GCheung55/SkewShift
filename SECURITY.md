# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `main` (pre-release) | Yes |
| `0.0.x` (planned, starting at `0.0.1`) | Yes |

## Reporting a Vulnerability

Do **not** open a public GitHub issue for security vulnerabilities.

Report security issues privately through GitHub Security Advisories:
- https://github.com/GCheung55/SkewShift/security/advisories/new

Include a clear description of the issue, reproduction steps or proof-of-concept G-code/JSON payload, and the affected OrcaSlicer build and SkewShift version.

## Plugin Security Boundaries

SkewShift is designed to operate within OrcaSlicer's narrowest permission scope:

- **No elevated `orca.request_permissions(...)` grants:** SkewShift makes no network requests, spawns no subprocesses, creates no background threads, and reads/writes files only inside OrcaSlicer's pre-approved `orca.host.plugin.storage()` folder and `ctx.gcode_path`'s parent directory during `psGCodePostProcess`.
- **Standard-library runtime only:** SkewShift ships zero third-party Python runtime dependencies.
- **Webview input handling:** OrcaSlicer's `orca.pages` and `get_config_ui()` webviews run without a Content Security Policy. SkewShift validates incoming `window.orca` payloads in Python and renders user-supplied strings (`profiles.json` names, error messages) with `textContent` rather than `innerHTML`.
- **Atomic file replacement:** Writes to `profiles.json` and `ctx.gcode_path` stage data into sibling temporary files and swap via `os.replace()`.
