"""Open SkewShift's offline UIs in a local browser with a mock Orca bridge."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from collections.abc import Sequence
from importlib import resources
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = str(REPO_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from skewshift.profile_store import default_store_data  # noqa: E402
from skewshift.skew_pipeline import (  # noqa: E402
    _safe_json_for_script,
    render_config_ui_html,
)

_THEME_CSS = {
    "light": """
  :root, html[data-orca-theme="light"] {
    color-scheme: light;
    --orca-bg: #ffffff;
    --orca-fg: #18181b;
    --orca-border: #d4d4d8;
    --orca-muted: #71717a;
    --orca-accent: #0078d4;
    --orca-accent-fg: #ffffff;
  }
""",
    "dark": """
  :root, html[data-orca-theme="dark"] {
    color-scheme: dark;
    --orca-bg: #1e1e20;
    --orca-fg: #f4f4f5;
    --orca-border: #3f3f46;
    --orca-muted: #a1a1aa;
    --orca-accent: #2b88d8;
    --orca-accent-fg: #ffffff;
  }
""",
}


def default_demo_store() -> dict[str, Any]:
    """Return realistic sample store data for local UI previewing."""
    data = default_store_data()
    data["profiles"] = {
        "X1C-Demo": {
            "input_mode": "diagonal",
            "measurements": {
                "xy": {"ac": 141.52, "bd": 141.32, "ad": 100.0},
                "xz": {"ac": None, "bd": None, "ad": None},
                "yz": {"ac": None, "bd": None, "ad": None},
            },
            "angles_deg": {"xy": None, "xz": None, "yz": None},
            "factors": {"s_xy": 0.001414, "s_xz": 0.0, "s_yz": 0.0},
            "updated_at": "2026-12-16T00:00:00Z",
        },
        "Voron-2.4": {
            "input_mode": "angle",
            "measurements": {
                "xy": {"ac": None, "bd": None, "ad": None},
                "xz": {"ac": None, "bd": None, "ad": None},
                "yz": {"ac": None, "bd": None, "ad": None},
            },
            "angles_deg": {"xy": 0.12, "xz": -0.05, "yz": 0.0},
            "factors": {"s_xy": 0.002094, "s_xz": -0.000873, "s_yz": 0.0},
            "updated_at": "2026-12-16T00:00:00Z",
        },
    }
    return data


def load_preview_profiles(raw_arg: str) -> dict[str, Any]:
    """Load preview store/profiles from a JSON file path or inline JSON object string."""
    candidate = Path(raw_arg)
    is_file = False
    if not raw_arg.lstrip().startswith("{"):
        try:
            is_file = candidate.is_file()
        except OSError:
            is_file = False

    if is_file:
        text = candidate.read_text(encoding="utf-8-sig")
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in profiles file {candidate}: {exc}") from exc
    else:
        try:
            decoded = json.loads(raw_arg)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"--profiles value {raw_arg!r} is neither an existing file nor valid JSON: {exc}"
            ) from exc

    if not isinstance(decoded, dict):
        raise ValueError("Preview --profiles JSON must be a top-level object")

    if "profiles" in decoded and isinstance(decoded["profiles"], dict):
        store = default_store_data()
        if isinstance(decoded.get("global_settings"), dict):
            store["global_settings"].update(decoded["global_settings"])
        store["profiles"] = dict(decoded["profiles"])
        return store

    store = default_store_data()
    store["profiles"] = decoded
    return store


def _build_mock_bridge_script(
    *,
    view: str,
    store_data: dict[str, Any],
    selected: str,
    scope: str = "global",
    read_only: bool = False,
    has_preset_override: bool = False,
    theme: str | None = None,
) -> str:
    store_json = _safe_json_for_script(store_data)
    selected_json = _safe_json_for_script(selected)

    if view == "config":
        context_json = _safe_json_for_script(
            {
                "scope": scope,
                "readOnly": bool(read_only),
                "hasPresetOverride": bool(has_preset_override),
            }
        )
        theme_json = _safe_json_for_script(theme if theme in ("light", "dark") else None)
        return f"""<script id="skewshift-preview-bridge">
(() => {{
  let configState = {{ profile: {selected_json} }};
  const contextState = {context_json};
  const configuredTheme = {theme_json};
  const configListeners = [];
  const themeListeners = [];

  function currentTheme() {{
    if (configuredTheme === "light" || configuredTheme === "dark") {{
      return configuredTheme;
    }}
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }}

  let notifyTimer = null;

  function notifyConfig() {{
    if (notifyTimer !== null) {{
      clearTimeout(notifyTimer);
    }}
    notifyTimer = setTimeout(() => {{
      notifyTimer = null;
      const payload = JSON.stringify(configState);
      for (const cb of configListeners) {{
        cb(payload);
      }}
    }}, 0);
  }}

  window.orca = {{
    getConfig: () => JSON.stringify(configState),
    getContext: () => ({{ ...contextState }}),
    onConfig: (cb) => {{
      if (typeof cb === "function") {{
        configListeners.push(cb);
        cb(JSON.stringify(configState));
      }}
    }},
    onTheme: (cb) => {{
      if (typeof cb === "function") {{
        themeListeners.push(cb);
        cb(currentTheme());
      }}
    }},
    saveConfig: (cfg) => {{
      configState = typeof cfg === "string" ? JSON.parse(cfg) : cfg;
      window.__previewSavedConfig = configState;
      if (contextState.scope === "preset") {{
        contextState.hasPresetOverride = true;
      }}
      notifyConfig();
      return undefined;
    }},
    restoreDefaults: () => {{
      configState = {{ profile: "" }};
      if (contextState.scope === "preset") {{
        contextState.hasPresetOverride = false;
      }}
      window.__previewRestoredDefaults = true;
      notifyConfig();
      return undefined;
    }},
  }};
}})();
</script>
"""

    return f"""<script>
(() => {{
  const store = {store_json};
  let listeners = [];
  let stlPaths = null;

  function emit(msg) {{
    for (const cb of listeners) {{
      cb(msg);
    }}
  }}

  function computeMockFactors(profile) {{
    const mode = profile && profile.input_mode ? profile.input_mode : "diagonal";
    const factors = {{ s_xy: 0.0, s_xz: 0.0, s_yz: 0.0 }};
    const planes = ["xy", "xz", "yz"];
    for (const p of planes) {{
      if (mode === "diagonal") {{
        const m = profile && profile.measurements && profile.measurements[p];
        if (m && Number.isFinite(m.ac) && Number.isFinite(m.bd)) {{
          const acSq = m.ac * m.ac;
          const bdSq = m.bd * m.bd;
          let cosAlpha = 0.0;
          if (Number.isFinite(m.ad)) {{
            const abSq = 0.5 * (acSq + bdSq) - m.ad * m.ad;
            if (abSq > 0) {{
              cosAlpha = (acSq - bdSq) / (4.0 * Math.sqrt(abSq) * m.ad);
            }}
          }} else {{
            cosAlpha = (acSq - bdSq) / (acSq + bdSq);
          }}
          if (Math.abs(cosAlpha) < 1.0) {{
            factors["s_" + p] = cosAlpha / Math.sqrt(1.0 - cosAlpha * cosAlpha);
          }}
        }}
      }} else if (mode === "angle") {{
        const ang = profile && profile.angles_deg && profile.angles_deg[p];
        if (Number.isFinite(ang)) {{
          factors["s_" + p] = Math.tan((ang * Math.PI) / 180.0);
        }}
      }} else {{
        const raw = profile && profile.factors && profile.factors["s_" + p];
        if (Number.isFinite(raw)) {{
          factors["s_" + p] = raw;
        }}
      }}
    }}
    return factors;
  }}

  function syncState() {{
    emit({{
      type: "state_sync",
      global_settings: {{ ...store.global_settings }},
      profiles: {{ ...store.profiles }},
      stl_paths: stlPaths ? {{ ...stlPaths }} : null,
    }});
  }}

  window.orca = {{
    onMessage: (cb) => {{
      if (typeof cb === "function") {{
        listeners.push(cb);
      }}
    }},
    postMessage: (msg) => {{
      if (!msg || typeof msg !== "object") {{
        return;
      }}
      if (msg.type === "ready") {{
        setTimeout(syncState, 0);
        return;
      }}
      if (msg.type === "save_profile") {{
        const name = String(msg.name || "").trim();
        if (!name) {{
          emit({{ type: "error", code: "validation_error", message: "Profile name is required." }});
          return;
        }}
        if (msg.previous_name && msg.previous_name !== name) {{
          delete store.profiles[msg.previous_name];
        }}
        const profileData = msg.profile || {{}};
        store.profiles[name] = Object.assign({{}}, profileData, {{
          factors: computeMockFactors(profileData),
          updated_at: new Date().toISOString(),
        }});
        syncState();
        return;
      }}
      if (msg.type === "delete_profile") {{
        delete store.profiles[String(msg.name || "")];
        syncState();
        return;
      }}
      if (msg.type === "save_global_settings") {{
        store.global_settings = Object.assign(
          {{}},
          store.global_settings,
          msg.global_settings || {{}}
        );
        syncState();
        return;
      }}
      if (msg.type === "export_calibration_stls") {{
        stlPaths = {{
          xy: "/tmp/skewshift_preview/calibration_xy_100mm.stl",
          xz: "/tmp/skewshift_preview/calibration_xz_100mm.stl",
          yz: "/tmp/skewshift_preview/calibration_yz_100mm.stl",
        }};
        emit({{ type: "calibration_stls_ready", stl_paths: stlPaths }});
      }}
    }},
  }};
}})();
</script>
"""


def _ensure_compiled_ui(repo_root: Path = REPO_ROOT) -> None:
    """Compile UI bundles when missing and `ui/node_modules` is available."""
    required = (
        repo_root / "src" / "skewshift" / "ui" / "page.html",
        repo_root / "src" / "skewshift" / "ui" / "config.html",
    )
    if all(p.is_file() for p in required):
        return
    if not (repo_root / "ui" / "node_modules").is_dir():
        return

    candidates = ("npm.cmd", "npm") if sys.platform == "win32" else ("npm",)
    npm: str | None = None
    for name in candidates:
        found = shutil.which(name)
        if found is not None:
            npm = found
            break
    if npm is None:
        raise FileNotFoundError(
            "npm executable not found on PATH; install Node.js 22+ to build UI bundles."
        )
    subprocess.run([npm, "--prefix", "ui", "run", "build"], cwd=repo_root, check=True)


def build_preview_html(
    *,
    view: str = "page",
    theme: str | None = None,
    store_data: dict[str, Any] | None = None,
    selected: str = "",
    scope: str = "global",
    read_only: bool = False,
    has_preset_override: bool = False,
) -> str:
    """Render SkewShift's config dialog or calibration tab with an offline mock bridge."""
    if scope not in ("global", "preset"):
        raise ValueError(f"Unsupported --scope value: {scope!r}")

    _ensure_compiled_ui()

    active_store = store_data if store_data is not None else default_demo_store()
    profiles = active_store.get("profiles", {})
    profile_names = sorted(str(name) for name in profiles)

    if view == "config":
        global_settings = active_store.get("global_settings", {})
        allow_coexist = bool(global_settings.get("allow_firmware_skew_coexistence", False))
        profiles_map = {
            name: {
                "factors": profiles.get(name, {}).get(
                    "factors",
                    {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0},
                ),
                "updated_at": profiles.get(name, {}).get("updated_at", ""),
            }
            for name in profile_names
        }
        html = render_config_ui_html(
            profile_names,
            profiles_map=profiles_map,
            allow_firmware_skew_coexistence=allow_coexist,
        )
    elif view == "page":
        html = resources.files("skewshift").joinpath("ui", "page.html").read_text(encoding="utf-8")
    else:
        raise ValueError(f"Unsupported --view value: {view!r}")

    head_close = "</head>"
    if head_close not in html:
        raise RuntimeError("UI template missing </head> closing tag")

    if theme in ("light", "dark"):
        target_tag = '<html lang="en">'
        if target_tag not in html:
            raise RuntimeError('UI template missing expected <html lang="en"> root tag')
        html = html.replace(target_tag, f'<html lang="en" data-orca-theme="{theme}">', 1)
        theme_style = f'<style id="preview-theme-override">{_THEME_CSS[theme]}</style>\n'
        html = html.replace(head_close, theme_style + head_close, 1)

    bridge_script = _build_mock_bridge_script(
        view=view,
        store_data=active_store,
        selected=selected,
        scope=scope,
        read_only=read_only,
        has_preset_override=has_preset_override,
        theme=theme,
    )
    return html.replace(head_close, bridge_script + head_close, 1)


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for `scripts/preview_ui.py`."""
    parser = argparse.ArgumentParser(
        prog="scripts/preview_ui.py",
        description="Render SkewShift's offline HTML UIs and open them in a local browser.",
    )
    parser.add_argument(
        "--view",
        choices=("config", "page"),
        default="page",
        help="UI view to preview: Post-Processor config dialog or SkewShift tab (default: page).",
    )
    parser.add_argument(
        "--theme",
        choices=("light", "dark"),
        default=None,
        help="Optional theme override (default follows browser/OS color scheme).",
    )
    parser.add_argument(
        "--profiles",
        dest="profiles_spec",
        default=None,
        help="Optional JSON file path or inline JSON object for pre-seeded mock profiles.",
    )
    parser.add_argument(
        "--selected",
        default="",
        help="Optional initially selected profile name for the config dialog preview.",
    )
    parser.add_argument(
        "--scope",
        choices=("global", "preset"),
        default="global",
        help="Config dialog scope preview: global or preset (default: global).",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Simulate a read-only preset context in the config dialog preview.",
    )
    parser.add_argument(
        "--has-preset-override",
        action="store_true",
        help="Simulate an existing preset override in the config dialog preview.",
    )
    parser.add_argument(
        "--out",
        dest="out_path",
        default=None,
        help=(
            "Optional output HTML path "
            "(default writes a persistent temp .html file in the OS temp dir)."
        ),
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Write the preview HTML and print its path without opening a browser.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint rendering SkewShift's offline UI preview."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)

    try:
        store_data = (
            load_preview_profiles(args.profiles_spec)
            if args.profiles_spec is not None
            else default_demo_store()
        )
        html = build_preview_html(
            view=args.view,
            theme=args.theme,
            store_data=store_data,
            selected=args.selected,
            scope=args.scope,
            read_only=args.read_only,
            has_preset_override=args.has_preset_override,
        )

        if args.out_path is not None:
            out_path = Path(args.out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html, encoding="utf-8")
        else:
            with tempfile.NamedTemporaryFile(
                prefix=f"skewshift_{args.view}_ui_",
                suffix=".html",
                mode="w",
                encoding="utf-8",
                delete=False,
            ) as fh:
                fh.write(html)
                out_path = Path(fh.name)

        print(str(out_path))
        if not args.no_open:
            webbrowser.open(out_path.resolve().as_uri())
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"preview_ui error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
