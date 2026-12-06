"""
title: Host-facing module interfaces for multi-module analysis.
summary: Define the parser-agnostic types that hosts pass into IRx
  for multi-module compilation.
attributes:
  ModuleKey: Module key.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeAlias, runtime_checkable

import astx

from public import private, public

from irx.diagnostics import SourceLocation
from irx.native import (
    BuiltinClassBinding,
    ClassImplementationBinding,
    NativeBinding,
    NativeFeature,
    NativeHandleClassBinding,
    TableIOOperation,
)
from irx.typecheck import typechecked

ModuleKey: TypeAlias = str


@public
@typechecked
class ImportResolutionError(LookupError):
    """
    title: Expected host failure while resolving or parsing an import.
    summary: Hosts raise this type for user-actionable import failures.
      Unexpected resolver exceptions cross the IRx boundary unchanged
      so compiler bugs are not mislabeled as source diagnostics.
    attributes:
      source: Optional location inside the imported source.
    """

    def __init__(
        self, message: str, *, source: SourceLocation | None = None
    ) -> None:
        """
        title: Preserve the physical location of an imported declaration.
        parameters:
          message: Host error message.
          source: Physical location inside the imported module.
        """
        super().__init__(message)
        self.source: SourceLocation | None = source


@public
@typechecked
@dataclass(frozen=True)
class ParsedModule:
    """
    title: One parsed module supplied by the host compiler.
    summary: Bundle a host-owned module key with the parsed AST and optional
      human- facing origin metadata.
    attributes:
      key: Key selecting the entry.
      ast: AST.
      display_name: Name of display.
      origin: Origin.
      native_file_class: Native file class.
      native_features: Native features.
      native_bindings: Native bindings.
      weak_class_type: Whether the host exports the weak type constructor.
      native_record_batch_class: Native record batch class.
      lazy_declarations: Whether to use lazy declarations.
      temporal_storage_casts: Allow the bundled implementation to convert
        between validated temporal values and their physical integers.
      native_arrow_classes: Native arrow classes.
      exception_classes: Explicit declaration identities for one complete
        builtin exception hierarchy. IRx validates its nominal bases and
        native storage schema; matching source names alone never register
        an exception capability.
      class_bindings: Class representation providers registered by the host.
    """

    key: ModuleKey
    ast: astx.Module
    display_name: str | None = None
    origin: str | None = None
    native_file_class: astx.ClassDefStmt | None = None
    native_features: tuple[NativeFeature, ...] = ()
    native_bindings: tuple[NativeBinding, ...] = ()
    native_record_batch_class: astx.ClassDefStmt | None = None
    lazy_declarations: bool = False
    native_arrow_classes: tuple[astx.ClassDefStmt, ...] = ()
    exception_classes: tuple[astx.ClassDefStmt, ...] = ()
    weak_class_type: bool = False
    temporal_storage_casts: bool = False
    class_bindings: tuple[ClassImplementationBinding, ...] = ()

    def __post_init__(self) -> None:
        """
        title: Validate an explicit host capability against its parsed module.
        """
        declarations: set[int] = set()
        families: set[str] = set()
        for binding in self.class_bindings:
            interface_decl = binding.declaration
            if not any(node is interface_decl for node in self.ast.nodes):
                raise ValueError(
                    "class implementation must belong to its module"
                )
            if id(interface_decl) in declarations:
                raise ValueError("duplicate class implementation binding")
            declarations.add(id(interface_decl))
            if isinstance(binding, BuiltinClassBinding):
                if (
                    self.key != "builtins.collections"
                    or self.origin != "arx:builtins/collections.xi"
                ):
                    raise ValueError(
                        "builtin class requires its reserved resource"
                    )
                if binding.family in families:
                    raise ValueError("duplicate native collection family")
                families.add(binding.family)
            elif isinstance(binding, NativeHandleClassBinding):
                available = {f.name for f in self.native_features}
                if not set(binding.features) <= available:
                    raise ValueError(
                        "native class requires a declared module feature"
                    )
        validate_file_registration(self.native_file_class, self.ast)
        validate_exception_registration(self.exception_classes, self.ast)
        for declaration in self.native_arrow_classes:
            if not any(node is declaration for node in self.ast.nodes):
                raise ValueError(
                    "native Arrow class must belong to its module"
                )
        if self.native_record_batch_class is not None and not any(
            node is self.native_record_batch_class for node in self.ast.nodes
        ):
            raise ValueError("native RecordBatch must belong to its module")
        validate_native_registration(
            self.native_features, self.native_bindings, self.ast
        )


@private
@typechecked
def validate_exception_registration(
    declarations: tuple[astx.ClassDefStmt, ...], module: astx.Module
) -> None:
    """
    title: Validate all exception capability items and declaration membership.
    parameters:
      declarations: Declarations.
      module: Module to process.
    """
    if len({id(item) for item in declarations}) != len(declarations):
        raise ValueError("duplicate exception class registration")
    for declaration in declarations:
        if not any(node is declaration for node in module.nodes):
            raise ValueError("exception class must belong to its module")


@private
@typechecked
def validate_native_registration(
    features: tuple[NativeFeature, ...],
    bindings: tuple[NativeBinding, ...],
    module: astx.Module,
) -> None:
    """
    title: Validate capabilities against actual top-level extern identities.
    parameters:
      features: Features.
      bindings: Bindings.
      module: Module to process.
    """
    names = tuple(feature.name for feature in features)
    if len(names) != len(set(names)):
        raise ValueError("duplicate native feature declarations")
    declarations: set[int] = set()
    for binding in bindings:
        declaration = binding.declaration
        if not any(node is declaration for node in module.nodes):
            raise ValueError("native extern must belong to its module")
        if not getattr(declaration, "is_extern", False):
            raise ValueError("native binding requires an extern declaration")
        if id(declaration) in declarations:
            raise ValueError("duplicate native extern binding")
        declarations.add(id(declaration))
        if binding.table_io is not None:
            validate_table_io_registration(
                declaration, binding.table_io, allow_application=True
            )
        if binding.compute is not None:
            from irx.analysis.compute import (  # noqa: PLC0415
                validate_compute_registration,
            )

            validate_compute_registration(declaration)
        if binding.memory is not None:
            from irx.analysis.memory import (  # noqa: PLC0415
                validate_handle_registration,
            )

            if binding.memory != "copy":
                validate_handle_registration(declaration, binding.memory)


@private
@typechecked
def validate_table_io_registration(
    declaration: astx.FunctionPrototype,
    operation: TableIOOperation,
    *,
    allow_application: bool = False,
) -> None:
    """
    title: Reject malformed trusted prototypes before relaxing the
      FFI boundary.
    parameters:
      declaration: Declaration being processed.
      operation: Operation to resolve or execute.
      allow_application: Defer a frame application until annotation
        binding.
    """
    handle = astx.OpaqueHandleType(
        "IrxRbApiCsv" if operation.startswith("csv_") else "IrxRbApiParquet"
    )
    frame = astx.DataFrameType()
    specs = {
        "read_csv": (("path", astx.String()),),
        "read_parquet": (("path", astx.String()),),
        "write_csv": (("frame", frame), ("path", astx.String())),
        "write_parquet": (("frame", frame), ("path", astx.String())),
        "where": (("column", astx.String()), ("operation", astx.String())),
        "csv_frame": (("box", handle),),
        "parquet_frame": (("box", handle),),
        "csv_write_frame": (("box", handle), ("frame", frame)),
        "parquet_write_frame": (("box", handle), ("frame", frame)),
    }
    expected = specs[operation]
    args = declaration.args.nodes
    if len(args) != len(expected):
        raise ValueError("invalid table I/O capability parameters")
    for argument, (name, type_) in zip(args, expected):
        pending_frame = (
            allow_application
            and isinstance(type_, astx.DataFrameType)
            and isinstance(
                argument.type_,
                (astx.AnnotationApply, astx.AnnotationName, astx.ClassType),
            )
        )
        if argument.name != name or not (
            pending_frame or isinstance(argument.type_, type(type_))
        ):
            raise ValueError(
                "invalid table I/O capability parameter type/name"
            )
        if isinstance(type_, astx.OpaqueHandleType) and (
            not isinstance(argument.type_, astx.OpaqueHandleType)
            or argument.type_.handle_name != type_.handle_name
        ):
            raise ValueError("invalid table I/O capability handle")
        if isinstance(argument.type_, astx.DataFrameType) and (
            argument.type_.columns is not None
            or argument.type_.row_count is not None
        ):
            raise ValueError("table I/O capability requires a runtime schema")
    result = declaration.return_type
    if operation == "where":
        valid = isinstance(result, astx.ClassType)
    elif "write" in operation:
        valid = isinstance(result, astx.NoneType)
    else:
        valid = (
            isinstance(result, astx.DataFrameType)
            and result.columns is None
            and result.row_count is None
        ) or (
            allow_application
            and isinstance(
                result,
                (astx.AnnotationApply, astx.AnnotationName, astx.ClassType),
            )
        )
    if not valid:
        raise ValueError("invalid table I/O capability result")


@private
@typechecked
def validate_file_registration(
    declaration: astx.ClassDefStmt | None, module: astx.Module
) -> None:
    """
    title: Require native File privileges to reference a host-supplied node.
    parameters:
      declaration: Declaration being processed.
      module: Module to process.
    """
    if declaration is not None and not any(
        node is declaration for node in module.nodes
    ):
        raise ValueError("native File declaration must belong to its module")


@public
@runtime_checkable
class ImportResolver(Protocol):
    """
    title: Host callback that resolves imports to parsed modules.
    summary: Describe the host-owned callback IRx uses to turn import
      specifiers into already-parsed modules.
    """

    def __call__(
        self,
        requesting_module_key: ModuleKey,
        import_node: astx.ImportStmt | astx.ImportFromStmt,
        requested_specifier: str,
    ) -> ParsedModule:
        """
        title: Resolve one import request.
        summary: Return the parsed module selected by the host for one import
          edge. Raise ImportResolutionError for expected user-actionable
          failures; other exceptions are treated as internal resolver failures.
        parameters:
          requesting_module_key: Requesting module key.
          import_node: Import node.
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one import request.
        """
        _ = requesting_module_key
        _ = import_node
        _ = requested_specifier
        raise NotImplementedError


__all__ = [
    "ImportResolutionError",
    "ImportResolver",
    "ModuleKey",
    "ParsedModule",
]
