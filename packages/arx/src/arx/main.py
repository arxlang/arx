"""
title: Arx main module.
"""

import importlib
import os
import signal
import subprocess
import sys

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import astx

from irx.analysis.module_interfaces import ImportResolutionError, ParsedModule

from arx import builtins as arx_builtins
from arx import native_packages, package_index
from arx import settings as arx_settings
from arx.bindings.stdlib import arrow, memory, socket, temporal
from arx.codegen import ArxBuilder
from arx.exceptions import ArxError
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.parser import Parser

BUILTIN_NAMESPACE = arx_builtins.BUILTIN_NAMESPACE
STDLIB_NAMESPACE = "stdlib"


def get_bundled_stdlib_root() -> Path:
    """
    title: Return the bundled stdlib root shipped inside the arx package.
    returns: The bundled stdlib root shipped inside the arx package.
    """
    return (Path(__file__).resolve().parent / STDLIB_NAMESPACE).resolve()


def _is_stdlib_specifier(requested_specifier: str) -> bool:
    """
    title: Return whether one import specifier targets the bundled stdlib.
    parameters:
      requested_specifier: Import specifier requested by the source module.
    returns: Whether one import specifier targets the bundled stdlib.
    """
    return (
        requested_specifier == STDLIB_NAMESPACE
        or requested_specifier.startswith(f"{STDLIB_NAMESPACE}.")
    )


def _is_builtin_specifier(requested_specifier: str) -> bool:
    """
    title: Return whether one import specifier targets bundled builtins.
    parameters:
      requested_specifier: Import specifier requested by the source module.
    returns: Whether one import specifier targets bundled builtins.
    """
    return arx_builtins.is_builtin_module_specifier(requested_specifier)


def _has_imported_name(
    module: astx.Module,
    module_name: str,
    binding_name: str,
) -> bool:
    """
    title: Return whether one module already imports a binding by name.
    parameters:
      module: Module to process.
      module_name: Module name to resolve.
      binding_name: Name of binding.
    returns: Whether one module already imports a binding by name.
    """
    for node in module.nodes:
        if not isinstance(node, astx.ImportFromStmt):
            continue
        if node.level != 0 or node.module != module_name:
            continue
        for alias in node.names:
            local_name = alias.asname or alias.name
            if alias.name == binding_name and local_name == binding_name:
                return True
    return False


def _has_top_level_binding_name(
    module: astx.Module,
    binding_name: str,
) -> bool:
    """
    title: Return whether one module already binds a top-level name.
    parameters:
      module: Module to process.
      binding_name: Name of binding.
    returns: Whether one module already binds a top-level name.
    """
    for node in module.nodes:
        if isinstance(node, (astx.ImportStmt, astx.ImportFromStmt)):
            for alias in node.names:
                if alias.name == "*":
                    continue
                local_name = alias.asname or alias.name
                if local_name == binding_name:
                    return True
            continue

        if isinstance(node, astx.FunctionPrototype):
            if node.name == binding_name:
                return True
            continue

        if isinstance(node, astx.FunctionDef):
            if node.prototype.name == binding_name:
                return True
            continue

        if (
            isinstance(
                node,
                (
                    astx.StructDefStmt,
                    astx.ClassDefStmt,
                    astx.VariableDeclaration,
                ),
            )
            and node.name == binding_name
        ):
            return True

    return False


def inject_ambient_builtin_imports(module: astx.Module) -> astx.Module:
    """
    title: Inject compiler-provided builtin bindings into one module AST.
    parameters:
      module: Module to process.
    returns: 'Result of this operation: inject compiler-provided builtin
      bindings into one module AST.'
    """
    from arx.builtin_files import needs_file_builtin  # noqa: PLC0415

    if module.name == arx_builtins.BUILTIN_EXCEPTION_MODULE:
        return module
    needs_file = needs_file_builtin(module)
    implicit_imports = arx_builtins.get_ambient_builtin_imports(module.name)
    missing_imports: list[astx.ImportFromStmt] = []

    for import_node in implicit_imports:
        module_name = import_node.module
        if module_name is None:
            continue
        if module_name == arx_builtins.BUILTIN_FILE_MODULE and not needs_file:
            continue
        names = tuple(
            alias.name
            for alias in import_node.names
            if not _has_imported_name(module, module_name, alias.name)
            and not _has_top_level_binding_name(module, alias.name)
        )
        if not names:
            if module_name not in {
                arx_builtins.BUILTIN_FILE_MODULE,
                arx_builtins.BUILTIN_EXCEPTION_MODULE,
            }:
                continue
            if any(
                (
                    isinstance(node, astx.ImportFromStmt)
                    and node.module == module_name
                )
                or (
                    isinstance(node, astx.ImportStmt)
                    and any(alias.name == module_name for alias in node.names)
                )
                for node in module.nodes
            ):
                continue
        # Empty imports retain native type capabilities even when user
        # declarations shadow every ambient binding from the builtin module.
        aliases = [astx.AliasExpr(name) for name in names]
        missing_imports.append(
            astx.ImportFromStmt(
                names=aliases,
                module=module_name,
                level=import_node.level,
            )
        )

    if missing_imports:
        module.nodes[:0] = missing_imports

    return module


def _find_project_source_root(start: Path) -> Path | None:
    """
    title: Find the configured project source root for a path.
    parameters:
      start: Starting position.
    returns: 'Result of this operation: find the configured project source
      root for a path.'
    """
    config = arx_settings.find_config_file(start=start)
    if config is None:
        return None

    try:
        project = arx_settings.load_settings(config)
        return arx_settings.resolve_source_root(project)
    except arx_settings.ArxProjectError:
        return None


def _module_name_from_source_root(
    filepath: Path, source_root: Path
) -> str | None:
    """
    title: Derive one dotted module name relative to a source root.
    parameters:
      filepath: Filepath.
      source_root: Source root.
    returns: 'Result of this operation: derive one dotted module name relative
      to a source root.'
    """
    resolved = filepath.resolve()
    try:
        relative_path = resolved.relative_to(source_root)
    except ValueError:
        return None

    if relative_path.suffix != ".x":
        return None

    module_path = relative_path.with_suffix("")
    if module_path.name == "__init__":
        module_path = module_path.parent

    if not module_path.parts:
        return None

    return ".".join(module_path.parts)


def get_module_name_from_file_path(filepath: str) -> str:
    """
    title: Return the module name from the source file name.
    parameters:
      filepath: Filepath.
    returns: The module name from the source file name.
    """
    file_path = Path(filepath)
    source_root = _find_project_source_root(file_path.parent)
    if source_root is not None:
        module_name = _module_name_from_source_root(file_path, source_root)
        if module_name is not None:
            return module_name
    return file_path.stem


@dataclass
class FileImportResolver:
    """
    title: Resolve import specifiers to Arx source files on disk.
    attributes:
      input_files: Input files.
      cache: Whether to cache generated artifacts.
      _source_root_cache: Source root cache.
      _installed_package_index: Index selecting installed package.
    """

    input_files: tuple[str, ...]
    cache: dict[str, ParsedModule] = field(default_factory=dict)
    _source_root_cache: dict[Path, Path | None] = field(default_factory=dict)
    _installed_package_index: package_index.InstalledArxPackageIndex | None = (
        None
    )

    def _project_source_root(self, directory: Path) -> Path | None:
        """
        title: Look up the effective project source root from a manifest.
        parameters:
          directory: Directory.
        returns: 'Result of this operation: look up the effective project
          source root from a manifest.'
        """
        if directory in self._source_root_cache:
            return self._source_root_cache[directory]

        config = directory / ".arxproject.toml"
        result: Path | None = None
        if config.is_file():
            settings_module = importlib.import_module("arx.settings")
            try:
                project = settings_module.load_settings(config)
                result = settings_module.resolve_source_root(project)
            except settings_module.ArxProjectError:
                result = None

        self._source_root_cache[directory] = result
        return result

    def prepare_module(
        self, module: astx.Module, key: str, origin: str | None
    ) -> ParsedModule:
        """
        title: Preserve native metadata for actual local or installed origins.
        parameters:
          module: Module to process.
          key: Key selecting the entry.
          origin: Origin.
        returns: 'Result of this operation: preserve native metadata for
          actual local or installed origins.'
        """
        if origin is None:
            return ParsedModule(key, module, key)
        path = Path(origin).resolve()
        head = key.split(".", maxsplit=1)[0]
        package = self._installed_packages().packages.get(head)
        if (
            package is not None
            and package.manifest_path is not None
            and path.is_relative_to(package.source_root)
        ):
            return native_packages.prepare_module(
                module,
                key,
                path,
                manifest=package.manifest_path,
                owner=package.distribution_name,
                package_name=package.module_name,
                source_root=package.source_root,
            )
        return native_packages.prepare_module(module, key, path)

    def _candidate_roots(self) -> tuple[Path, ...]:
        """
        title: Build the ordered search roots for module resolution.
        returns: Constructed the ordered search roots for module resolution.
        """
        roots: list[Path] = []
        seen: set[Path] = set()

        def add_root(path: Path) -> None:
            """
            title: Build the ordered search roots for module resolution.
            parameters:
              path: Path to the input or output resource.
            """
            resolved = path.resolve()
            if resolved in seen:
                return
            seen.add(resolved)
            roots.append(resolved)

            source_root = self._project_source_root(resolved)
            if source_root is not None and source_root not in seen:
                seen.add(source_root)
                roots.append(source_root)

        add_root(Path.cwd())
        for input_file in self.input_files:
            current = Path(input_file).resolve().parent
            while True:
                add_root(current)
                if current == current.parent:
                    break
                current = current.parent

        return tuple(roots)

    def _reserved_namespace_shadow_roots(self) -> tuple[Path, ...]:
        """
        title: Build the local roots that may validly shadow reserved modules.
        returns: Constructed the local roots that may validly shadow reserved
          modules.
        """
        roots: list[Path] = []
        seen: set[Path] = set()

        def add_root(path: Path) -> None:
            """
            title: Add one unique root for reserved-namespace shadow checks.
            parameters:
              path: Path to the input or output resource.
            """
            resolved = path.resolve()
            if resolved in seen:
                return
            seen.add(resolved)
            roots.append(resolved)

        add_root(Path.cwd())
        for input_file in self.input_files:
            input_root = Path(input_file).resolve().parent
            add_root(input_root)

            config = arx_settings.find_config_file(start=input_root)
            if config is None:
                continue

            project_root = config.resolve().parent
            current = input_root
            while current != project_root:
                current = current.parent
                add_root(current)

            try:
                project = arx_settings.load_settings(config)
                add_root(arx_settings.resolve_source_root(project))
            except arx_settings.ArxProjectError:
                continue

        return tuple(roots)

    def _resolve_module_file(self, requested_specifier: str) -> Path:
        """
        title: Resolve one dotted module specifier to a source file.
        parameters:
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one dotted module specifier to a source file.
        """
        if _is_stdlib_specifier(requested_specifier):
            return self._resolve_stdlib_module_file(requested_specifier)

        package_path = Path(*requested_specifier.split("."))
        file_candidate = package_path.with_suffix(".x")
        init_candidate = package_path / "__init__.x"
        for root in self._candidate_roots():
            init_path = (root / init_candidate).resolve()
            file_path = (root / file_candidate).resolve()
            has_init = init_path.is_file()
            has_file = file_path.is_file()
            if has_init and has_file:
                raise LookupError(
                    "ambiguous module specifier "
                    f"'{requested_specifier}': both "
                    f"'{file_path}' and '{init_path}' exist"
                )
            if has_init:
                return init_path
            if has_file:
                return file_path
        installed_path = self._resolve_installed_module_file(
            requested_specifier
        )
        if installed_path is not None:
            return installed_path
        raise LookupError(requested_specifier)

    def _installed_package_start(self) -> Path:
        """
        title: Return the manifest search start for installed dependencies.
        returns: The manifest search start for installed dependencies.
        """
        if not self.input_files:
            return Path.cwd()

        input_root = Path(self.input_files[0]).resolve().parent
        if arx_settings.find_config_file(start=input_root) is not None:
            return input_root
        return Path.cwd()

    def _installed_packages(
        self,
    ) -> package_index.InstalledArxPackageIndex:
        """
        title: Lazily discover installed Arx package dependencies.
        returns: 'Result of this operation: lazily discover installed Arx
          package dependencies.'
        """
        if self._installed_package_index is None:
            self._installed_package_index = (
                package_index.discover_installed_arx_packages(
                    start=self._installed_package_start()
                )
            )
        return self._installed_package_index

    def _resolve_installed_module_file(
        self,
        requested_specifier: str,
    ) -> Path | None:
        """
        title: Resolve one module specifier from installed Arx packages.
        parameters:
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one module specifier from installed Arx packages.
        """
        specifier_parts = tuple(
            part for part in requested_specifier.split(".") if part
        )
        if not specifier_parts:
            return None

        index = self._installed_packages()
        package_name = specifier_parts[0]
        conflicts = index.conflicts.get(package_name)
        if conflicts is not None:
            locations = ", ".join(
                f"{package.distribution_name} at {package.source_root}"
                for package in conflicts
            )
            raise LookupError(
                "ambiguous installed Arx package module "
                f"'{package_name}': provided by {locations}"
            )

        package = index.packages.get(package_name)
        if package is None:
            missing_distribution = index.missing_distribution_for_module(
                package_name
            )
            if missing_distribution is None:
                return None
            raise LookupError(
                "declared Arx dependency "
                f"'{missing_distribution}' is not installed in the "
                "current Python environment"
            )

        if len(specifier_parts) == 1:
            init_path = (package.source_root / "__init__.x").resolve()
            if init_path.is_file():
                return init_path
            return None

        relative_path = Path(*specifier_parts[1:])
        file_path = (
            (package.source_root / relative_path).with_suffix(".x").resolve()
        )
        init_path = (
            package.source_root / relative_path / "__init__.x"
        ).resolve()
        has_init = init_path.is_file()
        has_file = file_path.is_file()
        if has_init and has_file:
            raise LookupError(
                "ambiguous module specifier "
                f"'{requested_specifier}': both "
                f"'{file_path}' and '{init_path}' exist"
            )
        if has_init:
            return init_path
        if has_file:
            return file_path
        return None

    def _shadowing_reserved_path(
        self,
        requested_specifier: str,
    ) -> Path | None:
        """
        title: Return one local path that attempts to shadow a reserved module.
        parameters:
          requested_specifier: Import specifier requested by the source module.
        returns: One local path that attempts to shadow a reserved module.
        """
        specifier_parts = tuple(
            part for part in requested_specifier.split(".") if part
        )

        for prefix_length in range(1, len(specifier_parts) + 1):
            package_path = Path(*specifier_parts[:prefix_length])
            file_candidate = package_path.with_suffix(".x")
            init_candidate = package_path / "__init__.x"
            for root in self._reserved_namespace_shadow_roots():
                init_path = (root / init_candidate).resolve()
                file_path = (root / file_candidate).resolve()
                if init_path.is_file():
                    return init_path
                if file_path.is_file():
                    return file_path
        return None

    def _resolve_stdlib_module_file(self, requested_specifier: str) -> Path:
        """
        title: Resolve one stdlib module specifier from bundled package data.
        parameters:
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one stdlib module specifier from bundled package
          data.
        """
        shadowing_path = self._shadowing_reserved_path(requested_specifier)
        if shadowing_path is not None:
            raise ValueError(
                "reserved stdlib namespace 'stdlib' cannot be shadowed by "
                f"local source file '{shadowing_path}'"
            )

        stdlib_root = get_bundled_stdlib_root()
        relative_parts = requested_specifier.split(".")[1:]
        if not relative_parts:
            init_path = (stdlib_root / "__init__.x").resolve()
            if init_path.is_file():
                return init_path
            raise LookupError(requested_specifier)

        package_path = Path(*relative_parts)
        file_path = (stdlib_root / package_path).with_suffix(".x").resolve()
        init_path = (stdlib_root / package_path / "__init__.x").resolve()
        has_init = init_path.is_file()
        has_file = file_path.is_file()
        if has_init and has_file:
            raise LookupError(
                "ambiguous module specifier "
                f"'{requested_specifier}': both "
                f"'{file_path}' and '{init_path}' exist"
            )
        if has_init:
            return init_path
        if has_file:
            return file_path
        raise LookupError(requested_specifier)

    def _load_builtin_module(self, requested_specifier: str) -> ParsedModule:
        """
        title: Resolve one builtin module specifier from packaged resources.
        parameters:
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one builtin module specifier from packaged resources.
        """
        shadowing_path = self._shadowing_reserved_path(requested_specifier)
        if shadowing_path is not None:
            raise ValueError(
                "reserved builtin namespace 'builtins' cannot be shadowed by "
                f"local source file '{shadowing_path}'"
            )

        builtin_asset = arx_builtins.load_builtin_module(requested_specifier)
        ArxIO.string_to_buffer(builtin_asset.source)
        file_builtin = requested_specifier == arx_builtins.BUILTIN_FILE_MODULE
        exception_builtin = (
            requested_specifier == arx_builtins.BUILTIN_EXCEPTION_MODULE
        )
        builtin_types: dict[str, astx.DataType] = {}
        if file_builtin:
            builtin_types["NativeFileHandle"] = astx.FileType()
        if exception_builtin:
            builtin_types["NativeExceptionRecord"] = astx.OpaqueHandleType(
                "irx_exception_info"
            )
        module_ast = Parser().parse(
            Lexer().lex(),
            requested_specifier,
            builtin_types=builtin_types or None,
        )
        module_ast = inject_ambient_builtin_imports(module_ast)
        return ParsedModule(
            key=requested_specifier,
            ast=module_ast,
            display_name=requested_specifier,
            origin=builtin_asset.origin,
            exception_classes=tuple(
                node
                for node in module_ast.nodes
                if exception_builtin and isinstance(node, astx.ClassDefStmt)
            ),
            native_file_class=(
                next(
                    node
                    for node in module_ast.nodes
                    if isinstance(node, astx.ClassDefStmt)
                )
                if file_builtin
                else None
            ),
            lazy_declarations=file_builtin,
        )

    def _current_package_parts(
        self, requesting_module_key: str
    ) -> tuple[str, ...]:
        """
        title: Resolve the current package path for relative imports.
        parameters:
          requesting_module_key: Requesting module key.
        returns: Resolved the current package path for relative imports.
        """
        parts = tuple(
            part for part in requesting_module_key.split(".") if part
        )
        if _is_builtin_specifier(requesting_module_key):
            is_package = arx_builtins.load_builtin_module(
                requesting_module_key
            ).is_package
        else:
            module_file = self._resolve_module_file(requesting_module_key)
            is_package = module_file.name == "__init__.x"

        if is_package:
            return parts

        if len(parts) > 1:
            return parts[:-1]
        raise LookupError(
            "relative imports require the requesting module to live inside "
            "a package"
        )

    def _normalize_module_specifier(
        self,
        requesting_module_key: str,
        requested_specifier: str,
    ) -> str:
        """
        title: Normalize one requested module specifier to a dotted key.
        parameters:
          requesting_module_key: Requesting module key.
          requested_specifier: Import specifier requested by the source module.
        returns: Normalized one requested module specifier to a dotted key.
        """
        if not requested_specifier.startswith("."):
            return requested_specifier

        level = len(requested_specifier) - len(requested_specifier.lstrip("."))
        module_path = requested_specifier[level:]
        if not module_path:
            raise LookupError(
                "relative imports require a module path after the leading dots"
            )

        package_parts = self._current_package_parts(requesting_module_key)
        if level > len(package_parts):
            raise LookupError(
                "relative import climbs beyond the top-level package for "
                f"module '{requesting_module_key}'"
            )

        base_parts = package_parts[: len(package_parts) - (level - 1)]
        if not base_parts:
            raise LookupError(
                "relative import climbs beyond the top-level package for "
                f"module '{requesting_module_key}'"
            )

        return ".".join([*base_parts, *module_path.split(".")])

    def __call__(
        self,
        requesting_module_key: str,
        import_node: astx.ImportStmt | astx.ImportFromStmt,
        requested_specifier: str,
    ) -> ParsedModule:
        """
        title: Resolve one import request to a parsed source module.
        parameters:
          requesting_module_key: Requesting module key.
          import_node: Import node.
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one import request to a parsed source module.
        """
        try:
            return self.resolve(
                requesting_module_key,
                import_node,
                requested_specifier,
            )
        except ImportResolutionError:
            raise
        except (ArxError, ValueError, arx_settings.ArxProjectError) as error:
            raise ImportResolutionError(str(error)) from error

    def resolve(
        self,
        requesting_module_key: str,
        import_node: astx.ImportStmt | astx.ImportFromStmt,
        requested_specifier: str,
    ) -> ParsedModule:
        """
        title: Resolve one import and let expected host failures be wrapped.
        parameters:
          requesting_module_key: Requesting module key.
          import_node: Import node.
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one import and let expected host failures be wrapped.
        """
        _ = import_node

        resolved_specifier = self._normalize_module_specifier(
            requesting_module_key,
            requested_specifier,
        )

        cached = self.cache.get(resolved_specifier)
        if cached is not None:
            return cached

        if _is_builtin_specifier(resolved_specifier):
            parsed_module = self._load_builtin_module(resolved_specifier)
            self.cache[resolved_specifier] = parsed_module
            return parsed_module

        module_file = self._resolve_module_file(resolved_specifier)
        ArxIO.file_to_buffer(str(module_file))
        builtin_types = None
        if resolved_specifier in arrow.MODULE_NAMES:
            builtin_types = arrow.type_bindings(resolved_specifier)
        elif resolved_specifier == "stdlib.memory":
            builtin_types = memory.type_bindings()
        elif resolved_specifier == "stdlib.socket":
            builtin_types = socket.type_bindings()
        module_ast = Parser().parse(
            Lexer().lex(), resolved_specifier, builtin_types=builtin_types
        )
        module_ast = inject_ambient_builtin_imports(module_ast)
        if resolved_specifier in arrow.MODULE_NAMES:
            parsed_module = arrow.prepare_module(
                module_ast, str(module_file), resolved_specifier
            )
        elif resolved_specifier == "stdlib.memory":
            parsed_module = memory.prepare_memory_module(
                module_ast, str(module_file)
            )
        elif resolved_specifier == "stdlib.socket":
            parsed_module = socket.prepare_socket_module(
                module_ast, str(module_file)
            )
        elif resolved_specifier == "stdlib.temporal":
            parsed_module = temporal.prepare_temporal_module(
                module_ast, str(module_file)
            )
        elif _is_stdlib_specifier(resolved_specifier):
            parsed_module = ParsedModule(
                resolved_specifier,
                module_ast,
                resolved_specifier,
                str(module_file),
                lazy_declarations=True,
            )
        else:
            parsed_module = self.prepare_module(
                module_ast, resolved_specifier, str(module_file)
            )
        self.cache[resolved_specifier] = parsed_module
        return parsed_module


@dataclass
class ArxMain:
    """
    title: The main class for calling Arx compiler.
    attributes:
      input_files: Input files.
      output_file: Destination file for generated output.
      is_lib: Whether is lib.
      link_mode: Link mode.
    """

    input_files: list[str] = field(default_factory=list)
    output_file: str = ""
    is_lib: bool = False
    link_mode: Literal["auto", "pie", "no-pie"] = "auto"

    def _format_ast_fallback(self, node: object) -> str:
        """
        title: Format a fallback AST representation.
        parameters:
          node: Syntax node to process.
        returns: Formatted a fallback AST representation.
        """
        lines: list[str] = []
        seen: set[int] = set()
        self._walk_ast_node(node, lines, depth=0, seen=seen)
        return "\n".join(lines)

    def _walk_ast_node(
        self, node: object, lines: list[str], depth: int, seen: set[int]
    ) -> None:
        """
        title: Walk one AST node for fallback formatting.
        parameters:
          node: Syntax node to process.
          lines: Source or output lines.
          depth: Depth.
          seen: Seen.
        """
        prefix = "  " * depth
        if not isinstance(node, astx.AST):
            lines.append(f"{prefix}{node!r}")
            return

        node_id = id(node)
        if node_id in seen:
            lines.append(f"{prefix}{node.__class__.__name__} (cycle)")
            return
        seen.add(node_id)

        lines.append(f"{prefix}{node.__class__.__name__}")
        for key, value in vars(node).items():
            if key in {
                "kind",
                "loc",
                "ref",
                "comment",
                "parent",
                "position",
            }:
                continue
            self._walk_ast_field(key, value, lines, depth + 1, seen)

    def _walk_ast_field(
        self,
        key: str,
        value: object,
        lines: list[str],
        depth: int,
        seen: set[int],
    ) -> None:
        """
        title: Walk one AST field for fallback formatting.
        parameters:
          key: Key selecting the entry.
          value: Value to process.
          lines: Source or output lines.
          depth: Depth.
          seen: Seen.
        """
        prefix = "  " * depth
        if isinstance(value, astx.AST):
            lines.append(f"{prefix}{key}:")
            self._walk_ast_node(value, lines, depth + 1, seen)
            return

        if isinstance(value, list):
            lines.append(f"{prefix}{key}:")
            for item in value:
                self._walk_ast_node(item, lines, depth + 1, seen)
            return

        if isinstance(value, (str, int, float, bool)) or value is None:
            lines.append(f"{prefix}{key}: {value!r}")
            return

        lines.append(f"{prefix}{key}: {type(value).__name__}")

    def _resolve_output_file(self) -> str:
        """
        title: Resolve the final compiler output path.
        returns: Resolved the final compiler output path.
        """
        if self.output_file:
            return self.output_file
        if not self.input_files:
            return "a.out"
        return Path(self.input_files[0]).stem or "a.out"

    def _get_astx(self) -> astx.AST:
        """
        title: Build the parsed AST for the current input files.
        returns: Constructed the parsed AST for the current input files.
        """
        lexer = Lexer()
        parser = Parser()
        modules: list[astx.Module] = []

        for input_file in self.input_files:
            ArxIO.file_to_buffer(input_file)
            module_name = get_module_name_from_file_path(input_file)
            module_ast = parser.parse(lexer.lex(), module_name)
            modules.append(module_ast)

        if len(modules) == 1:
            return modules[0]

        tree_ast = astx.Block()
        tree_ast.nodes.extend(modules)
        return tree_ast

    def _get_codegen_astx(self) -> astx.AST:
        """
        title: Build the AST used for code generation.
        returns: Constructed the AST used for code generation.
        """
        tree_ast = self._get_astx()
        if (
            isinstance(tree_ast, astx.Block)
            and not isinstance(tree_ast, astx.Module)
            and len(tree_ast.nodes) > 1
        ):
            raise ValueError(
                "Compiling multiple input files in a single invocation "
                "is not supported yet."
            )
        if isinstance(tree_ast, astx.Module):
            return inject_ambient_builtin_imports(tree_ast)
        return tree_ast

    def _module_has_imports(self, module: astx.Module) -> bool:
        """
        title: Return whether one module contains import statements.
        parameters:
          module: Module to process.
        returns: Whether one module contains import statements.
        """
        if any(
            isinstance(node, (astx.ImportStmt, astx.ImportFromStmt))
            for node in module.nodes
        ):
            return True
        if not self.input_files:
            return False
        config = arx_settings.find_config_file(
            Path(self.input_files[0]).resolve().parent
        )
        if config is None:
            return False
        try:
            return native_packages.native_project(config) is not None
        except arx_settings.ArxProjectError as error:
            raise ArxError(
                str(error), code="ARX-PACKAGE-NATIVE-001"
            ) from error

    def _build_multimodule_context(
        self,
        module: astx.Module,
    ) -> tuple[ParsedModule, FileImportResolver]:
        """
        title: Build the IRx multi-module compilation context.
        parameters:
          module: Module to process.
        returns: Constructed the IRx multi-module compilation context.
        """
        origin = self.input_files[0] if self.input_files else None
        resolver = FileImportResolver(tuple(self.input_files))
        try:
            root = resolver.prepare_module(module, module.name, origin)
        except arx_settings.ArxProjectError as error:
            raise ArxError(
                str(error), code="ARX-PACKAGE-NATIVE-001"
            ) from error
        return root, resolver

    def _has_main_entry(self, node: astx.AST) -> bool:
        """
        title: Check whether the AST contains a main entry point.
        parameters:
          node: Syntax node to process.
        returns: Whether the AST contains a main entry point.
        """
        modules: list[astx.Module] = []

        if isinstance(node, astx.Module):
            modules = [node]
        elif isinstance(node, astx.Block):
            modules = [
                mod_node
                for mod_node in node.nodes
                if isinstance(mod_node, astx.Module)
            ]

        for module in modules:
            for module_node in module.nodes:
                if (
                    isinstance(module_node, astx.FunctionDef)
                    and module_node.prototype.name == "main"
                ):
                    return True
        return False

    def run(self, **kwargs: Any) -> None:
        """
        title: Compile the given source code.
        parameters:
          kwargs:
            variadic: keyword
            description: Keyword arguments.
        """
        self.input_files = kwargs.get("input_files", [])
        output_file = kwargs.get("output_file")
        self.output_file = output_file.strip() if output_file else ""
        self.is_lib = kwargs.get("is_lib", False)
        link_mode = str(kwargs.get("link_mode", "auto")).strip().lower()
        if link_mode not in {"auto", "pie", "no-pie"}:
            raise ValueError(
                "Invalid link mode. Expected one of: auto, pie, no-pie."
            )
        self.link_mode = cast(
            Literal["auto", "pie", "no-pie"],
            link_mode,
        )

        if kwargs.get("show_ast"):
            return self.show_ast()

        if kwargs.get("show_tokens"):
            return self.show_tokens()

        if kwargs.get("show_llvm_ir"):
            return self.show_llvm_ir()

        emits_executable = self.compile()
        if kwargs.get("run"):
            if emits_executable is False:
                raise ValueError(
                    "`--run` requires `fn main` (or disable `--lib`)."
                )
            self.run_binary(no_traceback=kwargs.get("no_traceback", False))

    def run_tests(self, **kwargs: Any) -> int:
        """
        title: Collect and execute compiled tests from configured paths.
        parameters:
          kwargs:
            variadic: keyword
            description: Keyword arguments.
        returns: Collected and execute compiled tests from configured paths.
        """
        name_filter = str(kwargs.get("name_filter", "")).strip()
        fail_fast = bool(kwargs.get("fail_fast", False))
        keep_artifacts = bool(kwargs.get("keep_artifacts", False))
        list_only = bool(kwargs.get("list_only", False))

        link_mode = str(kwargs.get("link_mode", "auto")).strip().lower()
        if link_mode not in {"auto", "pie", "no-pie"}:
            raise ValueError(
                "Invalid link mode. Expected one of: auto, pie, no-pie."
            )
        self.link_mode = cast(
            Literal["auto", "pie", "no-pie"],
            link_mode,
        )

        testing_module = importlib.import_module("arx.testing")
        runner_cls = testing_module.ArxTestRunner
        settings_module = importlib.import_module("arx.settings")
        try:
            runner_kwargs = self._build_test_runner_kwargs(kwargs)
        except settings_module.ArxProjectError as err:
            print(
                f"ERROR: invalid [tests] configuration: {err}",
                file=sys.stderr,
            )
            return 2

        runner = runner_cls(
            **runner_kwargs,
            name_filter=name_filter,
            fail_fast=fail_fast,
            keep_artifacts=keep_artifacts,
            list_only=list_only,
            link_mode=self.link_mode,
        )
        summary = runner.run()
        return int(summary.exit_code)

    def _build_test_runner_kwargs(
        self,
        cli_kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        """
        title: Layer runner defaults, [tests] settings, and CLI args.
        parameters:
          cli_kwargs: CLI kwargs.
        returns: 'Result of this operation: layer runner defaults, [tests]
          settings, and CLI args.'
        """
        testing_module = importlib.import_module("arx.testing")
        resolved: dict[str, Any] = {
            "paths": testing_module.DEFAULT_TEST_PATHS,
            "exclude": (),
            "file_pattern": testing_module.DEFAULT_TEST_FILE_PATTERN,
            "function_pattern": testing_module.DEFAULT_TEST_FUNCTION_PATTERN,
        }

        tests_settings = self._load_tests_settings()
        if tests_settings is not None:
            if tests_settings.paths is not None:
                resolved["paths"] = tuple(tests_settings.paths)
            if tests_settings.exclude is not None:
                resolved["exclude"] = tuple(tests_settings.exclude)
            if tests_settings.file_pattern is not None:
                resolved["file_pattern"] = tests_settings.file_pattern
            if tests_settings.function_pattern is not None:
                resolved["function_pattern"] = tests_settings.function_pattern

        cli_paths = cli_kwargs.get("paths")
        if cli_paths:
            resolved["paths"] = tuple(cli_paths)

        cli_exclude = cli_kwargs.get("exclude")
        if cli_exclude is not None:
            resolved["exclude"] = tuple(cli_exclude)

        cli_file_pattern = cli_kwargs.get("file_pattern")
        if cli_file_pattern is not None:
            resolved["file_pattern"] = cli_file_pattern

        cli_function_pattern = cli_kwargs.get("function_pattern")
        if cli_function_pattern is not None:
            resolved["function_pattern"] = cli_function_pattern

        return resolved

    def _load_tests_settings(self) -> Any:
        """
        title: Load ``[tests]`` from ``.arxproject.toml`` if present.
        returns: Loaded ``[tests]`` from ``.arxproject.toml`` if present.
        """
        try:
            settings_module = importlib.import_module("arx.settings")
        except ImportError:
            return None

        config_path = settings_module.find_config_file()
        if config_path is None:
            return None
        project = settings_module.load_settings(config_path)
        return project.tests

    def show_ast(self) -> None:
        """
        title: Print the AST for the given input file.
        """
        tree_ast = self._get_astx()
        try:
            print(repr(tree_ast))
        except Exception:
            try:
                if hasattr(tree_ast, "to_json"):
                    print(tree_ast.to_json())
                    return
            except Exception:
                pass

            if isinstance(tree_ast, astx.AST):
                print(self._format_ast_fallback(tree_ast))
                return

            # Fallback for nodes whose repr visualizer path is not supported.
            print(str(tree_ast))

    def show_tokens(self) -> None:
        """
        title: Print the AST for the given input file.
        """
        lexer = Lexer()

        for input_file in self.input_files:
            ArxIO.file_to_buffer(input_file)
            tokens = lexer.lex()
            for token in tokens:
                print(token)

    def show_llvm_ir(self) -> None:
        """
        title: Compile into LLVM IR the given input file.
        """
        tree_ast = self._get_codegen_astx()
        ir = ArxBuilder()

        if isinstance(tree_ast, astx.Module) and self._module_has_imports(
            tree_ast
        ):
            root, resolver = self._build_multimodule_context(tree_ast)
            print(ir.translate_modules(root, resolver))
            return

        print(ir.translate(tree_ast))

    def run_binary(self, *, no_traceback: bool = False) -> None:
        """
        title: Run the generated binary.
        summary: Preserve child output and ordinary exit codes. On POSIX,
          report signal termination without inventing a source location and
          exit with 128 plus the signal number.
        parameters:
          no_traceback: Omit runtime call sites from an unhandled exception.
        """
        binary_path = Path(self.output_file)
        if not binary_path.is_absolute():
            binary_path = Path.cwd() / binary_path
        env = {**os.environ, "ARX_TRACEBACK": "0"} if no_traceback else None
        result = subprocess.run([str(binary_path)], check=False, env=env)
        if result.returncode < 0 and sys.platform != "win32":
            number = -result.returncode
            try:
                name = signal.Signals(number).name
            except ValueError:
                name = "unknown signal"
            print(
                f"[ARX-RUNTIME-SIGNAL-001] '{binary_path}' terminated by "
                f"{name} (signal {number})",
                file=sys.stderr,
            )
            raise SystemExit(128 + number)
        if result.returncode != 0:
            raise SystemExit(result.returncode)

    def compile(self, show_llvm_ir: bool = False) -> bool:
        """
        title: Compile the given input file.
        parameters:
          show_llvm_ir: Whether to use show LLVM IR.
        returns: 'Result of this operation: compile the given input file.'
        """
        _ = show_llvm_ir
        tree_ast = self._get_codegen_astx()
        ir = ArxBuilder()
        self.output_file = self._resolve_output_file()
        emits_executable = not self.is_lib and self._has_main_entry(tree_ast)

        if isinstance(tree_ast, astx.Module) and self._module_has_imports(
            tree_ast
        ):
            root, resolver = self._build_multimodule_context(tree_ast)
            ir.build_modules(
                root,
                resolver,
                output_file=self.output_file,
                link=emits_executable,
                link_mode=self.link_mode,
            )
            return emits_executable

        ir.build(
            tree_ast,
            output_file=self.output_file,
            link=emits_executable,
            link_mode=self.link_mode,
        )
        return emits_executable
