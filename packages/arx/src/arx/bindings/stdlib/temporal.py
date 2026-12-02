"""
title: Register platform clock and sleep calls for stdlib.temporal.
"""

from pathlib import Path

import astx

from irx.analysis.module_interfaces import ParsedModule
from irx.native import NativeArtifact, NativeBinding, NativeFeature
from irx.typecheck import typechecked
from public import private


@private
@typechecked
def prepare_temporal_module(module: astx.Module, origin: str) -> ParsedModule:
    """
    title: Attach the shipped timing source to its private declarations.
    parameters:
      module: Parsed bundled temporal source.
      origin: Bundled source path for diagnostics.
    returns: Parsed module with the platform timing feature registered.
    """
    source = Path(__file__).resolve().parents[2] / "native" / "temporal.c"
    feature = NativeFeature(
        "arx_temporal",
        artifacts=(NativeArtifact("c_source", source),),
    )
    names = {
        "arx_temporal_now_us",
        "arx_temporal_monotonic_ns",
        "arx_temporal_sleep_us",
    }
    return ParsedModule(
        "stdlib.temporal",
        module,
        "stdlib.temporal",
        origin,
        native_features=(feature,),
        native_bindings=tuple(
            NativeBinding(node, (feature.name,))
            for node in module.nodes
            if isinstance(node, astx.FunctionPrototype)
            and node.name in names
            and getattr(node, "is_extern", False)
        ),
        lazy_declarations=True,
        temporal_storage_casts=True,
    )
