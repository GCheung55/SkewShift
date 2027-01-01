"""OrcaSlicer `orca.pages` calibration tab capability and static STL materialization."""

from __future__ import annotations

import contextlib
import os
import tempfile
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any

from skewshift.profile_store import ProfileStore, ProfileStoreError

orca: Any = None
try:
    import orca as _orca

    orca = _orca
except ModuleNotFoundError:  # pragma: no cover - outside OrcaSlicer runtime
    orca = None

PAGE_NAME: str = "SkewShift"
CALIBRATION_STL_DIRNAME: str = "calibration_stls"
CALIBRATION_STL_FILES: dict[str, str] = {
    "xy": "calibration_xy_100mm.stl",
    "xz": "calibration_xz_100mm.stl",
    "yz": "calibration_yz_100mm.stl",
}

if TYPE_CHECKING:

    class _PagesCapabilityBase:
        def post_message(self, message: dict[str, Any]) -> None: ...
else:
    _PagesCapabilityBase = orca.pages.PagesPluginCapabilityBase if orca is not None else object


def _infer_error_field(message: str) -> str | None:
    lower = message.lower()
    if "profile name" in lower or "already exists" in lower or "missing profile" in lower:
        return "name"
    if "measurements." in lower or "diagonal" in lower:
        return "measurements"
    if "angles_deg" in lower or "angle" in lower:
        return "angles_deg"
    if "factors" in lower or "s_xy" in lower or "s_xz" in lower or "s_yz" in lower:
        return "factors"
    if "arc_tolerance_mm" in lower:
        return "arc_tolerance_mm"
    if "arc_min_segment_mm" in lower:
        return "arc_min_segment_mm"
    if "out_of_bounds_policy" in lower:
        return "out_of_bounds_policy"
    return None


def _write_bytes_atomic(dest: Path, payload: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=dest.parent,
            prefix=f".{dest.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(payload)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, dest)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


class SkewShiftPage(_PagesCapabilityBase):
    """Top-level `SkewShift` tab in OrcaSlicer for skew profiles and calibration STLs."""

    def get_name(self) -> str:
        return PAGE_NAME

    def get_ui(self) -> str:
        try:
            return (
                resources.files("skewshift").joinpath("ui", "page.html").read_text(encoding="utf-8")
            )
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                "Compiled UI bundle 'skewshift/ui/page.html' is missing. "
                "Run `python scripts/dev.py ui-build` to compile the UI bundles."
            ) from exc

    def _storage_dir(self) -> Path:
        return Path(orca.host.plugin.storage())

    def _existing_stl_paths(self, storage_dir: Path) -> dict[str, str] | None:
        stl_dir = storage_dir / CALIBRATION_STL_DIRNAME
        assets_pkg = resources.files("skewshift").joinpath("assets")
        out_paths: dict[str, str] = {}
        for plane, fname in CALIBRATION_STL_FILES.items():
            path = stl_dir / fname
            if not path.is_file() or path.read_bytes() != assets_pkg.joinpath(fname).read_bytes():
                return None
            out_paths[plane] = str(path)
        return out_paths

    def export_calibration_stls(self) -> dict[str, str]:
        """Materialize bundled 100 mm calibration STL assets into plugin storage."""
        storage_dir = self._storage_dir()
        stl_dir = storage_dir / CALIBRATION_STL_DIRNAME
        assets_pkg = resources.files("skewshift").joinpath("assets")
        out_paths: dict[str, str] = {}
        for plane, fname in CALIBRATION_STL_FILES.items():
            payload = assets_pkg.joinpath(fname).read_bytes()
            dest = stl_dir / fname
            if not (dest.is_file() and dest.read_bytes() == payload):
                _write_bytes_atomic(dest, payload)
            out_paths[plane] = str(dest)
        return out_paths

    def _send_state_sync(self, store: ProfileStore, storage_dir: Path) -> None:
        data = store.load()
        self.post_message(
            {
                "type": "state_sync",
                "global_settings": data["global_settings"],
                "profiles": data["profiles"],
                "stl_paths": self._existing_stl_paths(storage_dir),
            }
        )

    def _send_error(self, code: str, message: str, field: str | None = None) -> None:
        self.post_message(
            {
                "type": "error",
                "code": code,
                "message": message,
                "field": field,
            }
        )

    def on_message(self, data: Any) -> None:
        if not isinstance(data, dict):
            self._send_error("invalid_message", "Message payload must be a JSON object")
            return

        msg_type = data.get("type")
        if not isinstance(msg_type, str) or not msg_type:
            self._send_error("invalid_message", "Missing message 'type'")
            return

        try:
            storage_dir = self._storage_dir()
            store = ProfileStore(storage_dir)

            if msg_type == "ready":
                self._send_state_sync(store, storage_dir)
                return

            if msg_type == "save_profile":
                raw_overwrite = data.get("allow_overwrite", True)
                if not isinstance(raw_overwrite, bool):
                    raise ProfileStoreError("allow_overwrite must be a boolean")
                store.upsert_profile(
                    name=data.get("name"),  # type: ignore[arg-type]
                    profile=data.get("profile"),  # type: ignore[arg-type]
                    previous_name=data.get("previous_name"),
                    allow_overwrite=raw_overwrite,
                )
                self._send_state_sync(store, storage_dir)
                return

            if msg_type == "delete_profile":
                store.delete_profile(data.get("name"))  # type: ignore[arg-type]
                self._send_state_sync(store, storage_dir)
                return

            if msg_type == "save_global_settings":
                store.save_global_settings(data.get("global_settings"))  # type: ignore[arg-type]
                self._send_state_sync(store, storage_dir)
                return

            if msg_type == "export_calibration_stls":
                paths = self.export_calibration_stls()
                self.post_message(
                    {
                        "type": "calibration_stls_ready",
                        "stl_paths": paths,
                    }
                )
                return

            self._send_error(
                "unknown_message",
                f"Unsupported SkewShift message type: {msg_type!r}",
            )
        except ProfileStoreError as exc:
            msg = str(exc)
            self._send_error("validation_error", msg, field=_infer_error_field(msg))
        except (OSError, RuntimeError, ValueError) as exc:
            self._send_error("page_error", str(exc))
