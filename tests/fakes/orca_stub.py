"""Lightweight OrcaSlicer `orca` runtime stub for out-of-slicer pytest verification."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum, auto
import importlib
import json
from pathlib import Path
import sys
import types
from typing import Any, Callable, Iterator


class PluginType(Enum):
    PrinterConnection = auto()
    Pages = auto()
    Analysis = auto()
    Importer = auto()
    Exporter = auto()
    Visualization = auto()
    Script = auto()
    SlicingPipeline = auto()
    ResourceTexture = auto()
    ResourcePrinterAsset = auto()
    Unknown = auto()


class PluginResult(Enum):
    Success = auto()
    Skipped = auto()
    RecoverableError = auto()
    FatalError = auto()


@dataclass(frozen=True)
class ExecutionResult:
    status: PluginResult
    message: str = ""
    data: str = ""

    @classmethod
    def success(cls, message: str = "", data: str = "") -> ExecutionResult:
        return cls(status=PluginResult.Success, message=message, data=data)

    @classmethod
    def skipped(cls, message: str = "") -> ExecutionResult:
        return cls(status=PluginResult.Skipped, message=message, data="")

    @classmethod
    def failure(
        cls, status: PluginResult, message: str, data: str = ""
    ) -> ExecutionResult:
        return cls(status=status, message=message, data=data)


class Step(Enum):
    posSlice = auto()
    posPerimeters = auto()
    posPrepareInfill = auto()
    posInfill = auto()
    posIroning = auto()
    posContouring = auto()
    posSupportMaterial = auto()
    posSimplifyPath = auto()
    psWipeTower = auto()
    psSkirtBrim = auto()
    psGCodePostProcess = auto()


class PythonPluginBase:
    """Stub mirror of OrcaSlicer's `orca.PythonPluginBase`."""

    def __init__(self) -> None:
        self._config_json: str = "{}"
        self._config_version: str = "0.0.1"

    def get_name(self) -> str:
        raise NotImplementedError

    def get_type(self) -> PluginType:
        return PluginType.Unknown

    def has_config_ui(self) -> bool:
        return False

    def get_config_ui(self) -> str:
        return ""

    def get_default_config(self) -> dict[str, Any]:
        return {}

    def get_config(self) -> str:
        return self._config_json

    def get_config_version(self) -> str:
        return self._config_version

    def save_config(self, config: str) -> bool:
        try:
            json.loads(config)
        except (TypeError, json.JSONDecodeError):
            return False
        self._config_json = config
        return True


class SlicingPipelineCapabilityBase(PythonPluginBase):
    def get_type(self) -> PluginType:
        return PluginType.SlicingPipeline

    def execute(self, ctx: Any) -> ExecutionResult:
        raise NotImplementedError


class PagesPluginCapabilityBase(PythonPluginBase):
    """Stub mirror of OrcaSlicer's `orca.pages.PagesPluginCapabilityBase`."""

    def __init__(self) -> None:
        super().__init__()
        self.posted_messages: list[Any] = []

    def get_type(self) -> PluginType:
        return PluginType.Pages

    def get_ui(self) -> str:
        raise NotImplementedError

    def get_icon(self) -> str:
        return ""

    def on_message(self, data: Any) -> None:
        return None

    def post_message(self, data: Any) -> None:
        # Mirror OrcaSlicer JSON round-trip across C++/webview IPC bridge.
        round_tripped = json.loads(json.dumps(data))
        self.posted_messages.append(round_tripped)


class PluginBase:
    """Stub mirror of `orca.base` package base."""

    def register_capabilities(self) -> None:
        raise NotImplementedError


class SlicingPipelineContext:
    """Stub mirror of `orca.slicing.SlicingPipelineContext`."""

    def __init__(
        self,
        *,
        step: Step = Step.psGCodePostProcess,
        gcode_path: str | Path | None = None,
        config_values: dict[str, Any] | None = None,
        cancel_fn: Callable[[], bool] | None = None,
        output_name: str = "test.gcode",
        host: Any = None,
    ) -> None:
        self.step = step
        self.gcode_path = str(gcode_path) if gcode_path is not None else None
        self.output_name = output_name
        self.print = None
        self.object = None
        self.host = host
        self.orca_version = "2.5.3-stub"
        self._config_values = dict(config_values or {})
        self._cancel_fn = cancel_fn

    def config_value(self, key: str) -> Any:
        return self._config_values.get(key)

    def cancelled(self) -> bool:
        return bool(self._cancel_fn()) if self._cancel_fn is not None else False


class _WorkerUiGuard:
    """Raises immediately if a worker-thread capability touches `orca.host.ui`."""

    def __getattr__(self, attr: str) -> Any:
        raise AssertionError(
            f"Worker thread attempted forbidden access to orca.host.ui.{attr}"
        )


class OrcaStub:
    """In-memory OrcaSlicer `orca` bridge capturing registration and permissions."""

    def __init__(self, storage_dir: Path) -> None:
        self.storage_dir = Path(storage_dir)
        self.plugin_class: type[PluginBase] | None = None
        self.plugin_instance: PluginBase | None = None
        self.registered_classes: list[type[PythonPluginBase]] = []
        self.registered_capabilities: list[PythonPluginBase] = []
        self.permission_requests: list[dict[str, Any]] = []
        self._seen_identities: set[tuple[PluginType, str]] = set()
        self.module = self._build_module()

    def _build_module(self) -> types.ModuleType:
        stub = self
        mod = types.ModuleType("orca")
        mod.PluginType = PluginType
        mod.PluginResult = PluginResult
        mod.ExecutionResult = ExecutionResult
        mod.PythonPluginBase = PythonPluginBase
        mod.base = PluginBase

        def plugin_decorator(cls: type[PluginBase]) -> type[PluginBase]:
            if not isinstance(cls, type) or not issubclass(cls, PluginBase):
                raise TypeError("@orca.plugin class must subclass orca.base")
            if stub.plugin_class is not None:
                raise RuntimeError("Only one @orca.plugin class is permitted per module")
            stub.plugin_class = cls
            return cls

        def register_capability(cls: type[PythonPluginBase]) -> None:
            if not isinstance(cls, type) or not issubclass(cls, PythonPluginBase):
                raise ValueError("Capability must subclass orca.PythonPluginBase")
            instance = cls()
            cap_name = instance.get_name()
            if not isinstance(cap_name, str) or not cap_name or ";" in cap_name:
                raise ValueError(
                    f"Capability name {cap_name!r} must be non-empty without ';'"
                )
            identity = (instance.get_type(), cap_name)
            if identity in stub._seen_identities:
                raise ValueError(f"Duplicate capability identity {identity!r}")
            stub._seen_identities.add(identity)
            stub.registered_classes.append(cls)
            stub.registered_capabilities.append(instance)

        def request_permissions(**kwargs: Any) -> None:
            stub.permission_requests.append(kwargs)

        mod.plugin = plugin_decorator
        mod.register_capability = register_capability
        mod.request_permissions = request_permissions

        slicing_mod = types.ModuleType("orca.slicing")
        slicing_mod.Step = Step
        slicing_mod.SlicingPipelineCapabilityBase = SlicingPipelineCapabilityBase
        slicing_mod.SlicingPipelineContext = SlicingPipelineContext
        mod.slicing = slicing_mod

        pages_mod = types.ModuleType("orca.pages")
        pages_mod.PagesPluginCapabilityBase = PagesPluginCapabilityBase
        mod.pages = pages_mod

        plugin_ns = types.SimpleNamespace(storage=self._storage_path)
        host_mod = types.ModuleType("orca.host")
        host_mod.plugin = plugin_ns
        host_mod.ui = _WorkerUiGuard()
        mod.host = host_mod

        return mod

    def _storage_path(self) -> str:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        return str(self.storage_dir)

    def load_plugin(self) -> list[PythonPluginBase]:
        if self.plugin_class is None:
            raise AssertionError("No @orca.plugin class was captured")
        self.plugin_instance = self.plugin_class()
        self.plugin_instance.register_capabilities()
        return list(self.registered_capabilities)

    def get_capability(self, name: str) -> PythonPluginBase:
        for cap in self.registered_capabilities:
            if cap.get_name() == name:
                return cap
        raise KeyError(f"Capability {name!r} not registered")


@contextmanager
def install_orca_stub(storage_dir: Path) -> Iterator[OrcaStub]:
    """Install `OrcaStub` into `sys.modules` and reload SkewShift entrypoint modules."""
    stub = OrcaStub(storage_dir)
    submodules = {
        "orca": stub.module,
        "orca.slicing": stub.module.slicing,
        "orca.pages": stub.module.pages,
        "orca.host": stub.module.host,
    }
    saved = {key: sys.modules.get(key) for key in submodules}
    was_pipeline_loaded = "skewshift.skew_pipeline" in sys.modules
    was_page_loaded = "skewshift.calibration_page" in sys.modules
    was_pkg_loaded = "skewshift" in sys.modules
    sys.modules.update(submodules)
    try:
        import skewshift.skew_pipeline

        if was_pipeline_loaded:
            importlib.reload(skewshift.skew_pipeline)
        import skewshift.calibration_page

        if was_page_loaded:
            importlib.reload(skewshift.calibration_page)
        import skewshift

        if was_pkg_loaded:
            importlib.reload(skewshift)
        stub.load_plugin()
        yield stub
    finally:
        for key, prev in saved.items():
            if prev is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = prev
        if "skewshift.skew_pipeline" in sys.modules:
            importlib.reload(sys.modules["skewshift.skew_pipeline"])
        if "skewshift.calibration_page" in sys.modules:
            importlib.reload(sys.modules["skewshift.calibration_page"])
        if "skewshift" in sys.modules:
            importlib.reload(sys.modules["skewshift"])
