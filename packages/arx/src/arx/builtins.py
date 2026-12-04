"""
title: Compiler builtin helpers and bundled builtin-module loader.
attributes:
  Traversable: Traversable.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files
from typing import Any, TypeAlias, cast

import astx
import astx as irx_astx

from irx.analysis.exception_types import EXCEPTION_HIERARCHY
from irx.native import BuiltinClassBinding
from irx.typecheck import typechecked
from public import private

Traversable: TypeAlias = Any

BUILTIN_NAMESPACE = "builtins"
BUILTIN_SOURCE_EXTENSION = ".x"
_ARX_RESOURCE_PACKAGE = "arx"
_BUILTIN_RESOURCE_DIR = "builtins"

BUILTIN_CAST = "cast"
BUILTIN_DATAFRAME = "dataframe"
BUILTIN_ISINSTANCE = "isinstance"
BUILTIN_OPEN = "open"
BUILTIN_FILE = "File"
BUILTIN_COLLECTION_MODULE = "builtins.collections"
BUILTIN_FILE_MODULE = "builtins.files"
BUILTIN_EXCEPTION_MODULE = "builtins.exceptions"
EXCEPTION_BUILTIN_NAMES = tuple(name for name, _ in EXCEPTION_HIERARCHY)

BUILTIN_PRINT = "print"
BUILTIN_RANGE = "range"
BUILTIN_TYPE = "type"


@dataclass(frozen=True)
class BuiltinModuleAsset:
    """
    title: One bundled builtin module asset.
    attributes:
      logical_name: Name of logical.
      specifier: Specifier.
      origin: Origin.
      source: Source input to process.
      is_package: Whether is package.
      companion: Optional interface resource origin and source text.
    """

    logical_name: str
    specifier: str
    origin: str
    source: str
    is_package: bool
    companion: tuple[str, str] | None = None


@dataclass(frozen=True)
class AmbientBuiltinBinding:
    """
    title: One compiler-injected builtin binding.
    attributes:
      name: Name identifying this declaration.
      module: Module to process.
    """

    name: str
    module: str


_AMBIENT_BUILTIN_BINDINGS = (
    AmbientBuiltinBinding(name=BUILTIN_FILE, module=BUILTIN_FILE_MODULE),
    *(
        AmbientBuiltinBinding(name=name, module=BUILTIN_EXCEPTION_MODULE)
        for name in EXCEPTION_BUILTIN_NAMES
    ),
    AmbientBuiltinBinding("list", BUILTIN_COLLECTION_MODULE),
    AmbientBuiltinBinding("set", BUILTIN_COLLECTION_MODULE),
    AmbientBuiltinBinding("tensor", BUILTIN_COLLECTION_MODULE),
    AmbientBuiltinBinding("dataframe", BUILTIN_COLLECTION_MODULE),
)

__all__ = [
    "BUILTIN_CAST",
    "BUILTIN_COLLECTION_MODULE",
    "BUILTIN_DATAFRAME",
    "BUILTIN_EXCEPTION_MODULE",
    "BUILTIN_FILE",
    "BUILTIN_FILE_MODULE",
    "BUILTIN_ISINSTANCE",
    "BUILTIN_NAMESPACE",
    "BUILTIN_OPEN",
    "BUILTIN_PRINT",
    "BUILTIN_RANGE",
    "BUILTIN_SOURCE_EXTENSION",
    "BUILTIN_TYPE",
    "EXCEPTION_BUILTIN_NAMES",
    "AmbientBuiltinBinding",
    "BuiltinModuleAsset",
    "build_cast",
    "build_isinstance",
    "build_print",
    "build_type_of",
    "get_ambient_builtin_imports",
    "get_builtin_source",
    "is_builtin",
    "is_builtin_module_specifier",
    "list_builtin_modules",
    "load_builtin_module",
    "needs_exception_builtin",
    "resolve_builtin_resource",
]


def is_builtin(name: str) -> bool:
    """
    title: Check whether a function name is a parser-level built-in.
    parameters:
      name: Name identifying the declaration or operation.
    returns: Whether a function name is a parser-level built-in.
    """
    return name in {
        "is_null",
        "fill_null",
        "series_sum",
        "series_min",
        "series_max",
        "series_mean",
        "series_count",
        "series_any",
        "series_all",
        BUILTIN_CAST,
        "wrapping_cast",
        "wrapping_add",
        "wrapping_sub",
        "wrapping_mul",
        BUILTIN_DATAFRAME,
        BUILTIN_ISINSTANCE,
        BUILTIN_PRINT,
        BUILTIN_TYPE,
    }


def build_cast(
    value: astx.DataType, target_type: astx.DataType
) -> irx_astx.Cast:
    """
    title: Build an IRx Cast node.
    parameters:
      value: Value to process.
      target_type: Destination type for the conversion.
    returns: Constructed an IRx Cast node.
    """
    return irx_astx.Cast(value=value, target_type=target_type)


def build_isinstance(
    value: astx.Expr,
    target_type: astx.DataType,
) -> irx_astx.IsInstanceExpr:
    """
    title: Build an IRx IsInstanceExpr node.
    parameters:
      value: Value to process.
      target_type: Destination type for the conversion.
    returns: Constructed an IRx IsInstanceExpr node.
    """
    return irx_astx.IsInstanceExpr(value=value, target_type=target_type)


def build_print(message: astx.Expr) -> irx_astx.PrintExpr:
    """
    title: Build an IRx PrintExpr node.
    parameters:
      message: Diagnostic or output message.
    returns: Constructed an IRx PrintExpr node.
    """
    return irx_astx.PrintExpr(message=message)


def build_type_of(value: astx.Expr) -> irx_astx.TypeOfExpr:
    """
    title: Build an IRx TypeOfExpr node.
    parameters:
      value: Value to process.
    returns: Constructed an IRx TypeOfExpr node.
    """
    return irx_astx.TypeOfExpr(value=value)


def is_builtin_module_specifier(specifier: str) -> bool:
    """
    title: Return whether one specifier targets the bundled builtins.
    parameters:
      specifier: Specifier.
    returns: Whether one specifier targets the bundled builtins.
    """
    return specifier == BUILTIN_NAMESPACE or specifier.startswith(
        f"{BUILTIN_NAMESPACE}."
    )


def list_builtin_modules() -> tuple[str, ...]:
    """
    title: List bundled builtin module names.
    returns: 'Result of this operation: list bundled builtin module names.'
    """
    module_names: list[str] = []
    seen: set[str] = set()

    for module_name in _iter_builtin_modules(_builtin_root()):
        if module_name in seen:
            raise LookupError(
                f"ambiguous builtin module '{module_name}' in package data"
            )
        seen.add(module_name)
        module_names.append(module_name)

    return tuple(module_names)


def resolve_builtin_resource(module_name: str) -> Traversable:
    """
    title: Resolve one builtin logical module name to a packaged resource.
    parameters:
      module_name: Module name to resolve.
    returns: Resolved one builtin logical module name to a packaged resource.
    """
    entries, _ = _resolve_builtin_module_entry(module_name)
    return entries[0][0]


def get_builtin_source(module_name: str) -> str:
    """
    title: Return the bundled source text for one builtin module.
    parameters:
      module_name: Module name to resolve.
    returns: The bundled source text for one builtin module.
    """
    return cast(
        str,
        resolve_builtin_resource(module_name).read_text(encoding="utf-8"),
    )


def load_builtin_module(specifier: str) -> BuiltinModuleAsset:
    """
    title: Load one builtin module from packaged resources.
    parameters:
      specifier: Specifier.
    returns: Loaded one builtin module from packaged resources.
    """
    if not is_builtin_module_specifier(specifier):
        raise LookupError(specifier)
    logical_name = (
        ""
        if specifier == BUILTIN_NAMESPACE
        else specifier.removeprefix(f"{BUILTIN_NAMESPACE}.")
    )
    entries, is_package = _resolve_builtin_module_entry(logical_name)
    resources = [
        (
            f"{_ARX_RESOURCE_PACKAGE}:{relative}",
            cast(str, resource.read_text(encoding="utf-8")),
        )
        for resource, relative in entries
    ]
    origin, source = resources[0]
    return BuiltinModuleAsset(
        logical_name=logical_name,
        specifier=specifier,
        origin=origin,
        source=source,
        is_package=is_package,
        companion=resources[1] if len(resources) == 2 else None,
    )


@private
@typechecked
def collection_bindings(
    module: astx.Module,
) -> tuple[BuiltinClassBinding, ...]:
    """
    title: Bind the declarations loaded from the bundled collection resource.
    parameters:
      module: Module parsed from the reserved resource.
    returns: Implementation bindings by declaration identity.
    """
    by_name = {
        node.name: node
        for node in module.nodes
        if isinstance(node, astx.ClassInterfaceDecl)
    }
    if set(by_name) != {"list", "set", "tensor", "dataframe"}:
        raise ValueError("invalid bundled collection declarations")
    return (
        BuiltinClassBinding(by_name["list"], "list"),
        BuiltinClassBinding(by_name["set"], "set"),
        BuiltinClassBinding(by_name["tensor"], "tensor"),
        BuiltinClassBinding(by_name["dataframe"], "dataframe"),
    )


def get_ambient_builtin_imports(
    module_key: str,
) -> tuple[irx_astx.ImportFromStmt, ...]:
    """
    title: Build the implicit builtin imports for one module.
    parameters:
      module_key: Canonical module identity.
    returns: Constructed the implicit builtin imports for one module.
    """
    grouped_aliases: dict[str, list[irx_astx.AliasExpr]] = {}

    for binding in _AMBIENT_BUILTIN_BINDINGS:
        if module_key == binding.module:
            continue
        aliases = grouped_aliases.setdefault(binding.module, [])
        aliases.append(irx_astx.AliasExpr(binding.name))

    imports: list[irx_astx.ImportFromStmt] = []
    for module_name, aliases in grouped_aliases.items():
        imports.append(irx_astx.ImportFromStmt(aliases, module=module_name))

    return tuple(imports)


def _builtin_root() -> Traversable:
    """
    title: Return the resource root for bundled builtin assets.
    returns: The resource root for bundled builtin assets.
    """
    return files(_ARX_RESOURCE_PACKAGE).joinpath(_BUILTIN_RESOURCE_DIR)


def _iter_builtin_modules(
    directory: Traversable,
    prefix: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """
    title: Recursively collect bundled builtin module names.
    parameters:
      directory: Directory.
      prefix: Prefix.
    returns: 'Result of this operation: recursively collect bundled builtin
      module names.'
    """
    module_names: list[str] = []

    stems: set[str] = set()
    for child in sorted(directory.iterdir(), key=lambda entry: entry.name):
        if child.name.startswith(".") or child.name == "__pycache__":
            continue

        child_prefix = (*prefix, child.name)
        if child.is_dir():
            package_name = ".".join(child_prefix)
            if any(
                child.joinpath("__init__" + suffix).is_file()
                for suffix in (".x", ".xi")
            ):
                module_names.append(package_name)
            module_names.extend(_iter_builtin_modules(child, child_prefix))
            continue

        stem, _, extension = child.name.rpartition(".")
        if stem == "__init__" or extension not in ("x", "xi") or stem in stems:
            continue
        stems.add(stem)
        module_names.append(".".join((*prefix, stem)))

    return tuple(module_names)


def _resolve_builtin_module_entry(
    module_name: str,
) -> tuple[list[tuple[Traversable, str]], bool]:
    """
    title: Resolve one builtin logical module entry.
    parameters:
      module_name: Module name to resolve.
    returns: Resolved one builtin logical module entry.
    """
    parts = _split_module_name(module_name) if module_name else ()
    root = _builtin_root()
    candidates = []
    for is_package, stem in ((False, parts), (True, (*parts, "__init__"))):
        if not stem:
            continue
        entries = []
        for suffix in (".x", ".xi"):
            path = (*stem[:-1], stem[-1] + suffix)
            resource = _join_resource(root, *path)
            if resource.is_file():
                entries.append(
                    (resource, "/".join((_BUILTIN_RESOURCE_DIR, *path)))
                )
        if entries:
            candidates.append((entries, is_package))
    if len(candidates) > 1:
        raise LookupError(
            f"ambiguous builtin module '{module_name}' in package data"
        )
    if not candidates:
        raise LookupError(module_name)
    return candidates[0]


def _join_resource(root: Traversable, *parts: str) -> Traversable:
    """
    title: Join one package resource path from traversable parts.
    parameters:
      root: Root module or resource.
      parts:
        variadic: positional
        description: Parts.
    returns: 'Result of this operation: join one package resource path from
      traversable parts.'
    """
    resource = root
    for part in parts:
        resource = resource.joinpath(part)
    return resource


def _split_module_name(module_name: str) -> tuple[str, ...]:
    """
    title: Validate and split one dotted builtin module name.
    parameters:
      module_name: Module name to resolve.
    returns: 'Result of this operation: validate and split one dotted builtin
      module name.'
    """
    if (
        not module_name
        or module_name.startswith(".")
        or module_name.endswith(".")
        or ".." in module_name
    ):
        raise LookupError(module_name)
    return tuple(module_name.split("."))


def needs_exception_builtin(module: astx.Module) -> bool:
    """
    title: Require canonical exception identities for generated runtime guards.
    parameters:
      module: Module to process.
    returns: 'Result of this operation: require canonical exception identities
      for generated runtime guards.'
    """
    return module.name != BUILTIN_EXCEPTION_MODULE
