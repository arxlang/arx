"""
title: Load the bundled TCP module and bind its private native declarations.
"""

import sys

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
    title: Bind the private native socket box type within the socket module.
    returns: Socket handle type bindings.
    """
    return {"SocketHandle": astx.OpaqueHandleType("ArxSocket")}


@private
@typechecked
def prepare_socket_module(module: astx.Module, origin: str) -> ParsedModule:
    """
    title: Attach shipped socket source and trusted extern contracts.
    parameters:
      module: The bundled socket module.
      origin: Path to the bundled source.
    returns: The parsed socket module with its native dependency.
    """
    source = Path(__file__).resolve().parents[2] / "native" / "arx_socket.c"
    feature = NativeFeature(
        "arx_socket",
        artifacts=(NativeArtifact("c_source", source),),
        linker_flags=("-lws2_32",) if sys.platform == "win32" else (),
    )
    bindings = []
    for node in module.nodes:
        if not isinstance(node, astx.FunctionPrototype):
            continue
        if not getattr(node, "is_extern", False):
            continue
        if node.name in {"arx_socket_read", "arx_socket_send_all"}:
            setattr(node, "ffi_byte_buffers", True)
        bindings.append(NativeBinding(node, (feature.name,)))
    return ParsedModule(
        "stdlib.socket",
        module,
        "stdlib.socket",
        origin,
        native_features=(feature,),
        native_bindings=tuple(bindings),
        lazy_declarations=True,
    )
