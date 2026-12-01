"""
title: Load the bundled JSON module and bind its private native declarations.
"""

from pathlib import Path

import astx

from irx.analysis.module_interfaces import ParsedModule
from irx.native import NativeArtifact, NativeBinding, NativeFeature
from irx.typecheck import typechecked
from public import private


@private
@typechecked
def type_bindings() -> dict[str, astx.DataType]:
    """
    title: Bind the private native JSON document type.
    returns: JSON handle type bindings.
    """
    return {"JsonHandle": astx.OpaqueHandleType("ArxJsonDocument")}


@private
@typechecked
def prepare_json_module(module: astx.Module, origin: str) -> ParsedModule:
    """
    title: Attach shipped JSON source and trusted extern contracts.
    parameters:
      module: The bundled JSON module.
      origin: Path to the bundled source.
    returns: The parsed JSON module with its native dependency.
    """
    source = Path(__file__).resolve().parents[2] / "native" / "arx_json.c"
    feature = NativeFeature(
        "arx_json",
        artifacts=(NativeArtifact("c_source", source),),
    )
    bindings = []
    for node in module.nodes:
        if not isinstance(node, astx.FunctionPrototype):
            continue
        if not getattr(node, "is_extern", False):
            continue
        if isinstance(node.return_type, astx.String):
            setattr(node, "ffi_return_ownership", "owned")
        bindings.append(NativeBinding(node, (feature.name,)))
    return ParsedModule(
        "stdlib.json",
        module,
        "stdlib.json",
        origin,
        native_features=(feature,),
        native_bindings=tuple(bindings),
        lazy_declarations=True,
    )
