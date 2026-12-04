"""
title: Resolve native package metadata at the Arx host boundary.
"""

from __future__ import annotations

import tomllib

from pathlib import Path, PureWindowsPath

import astx

from irx.analysis.module_interfaces import ParsedModule
from irx.native import (
    NativeArtifact,
    NativeBinding,
    NativeClassSpecialization,
    NativeFeature,
    NativeHandleClassBinding,
)
from packaging.utils import canonicalize_name

from arx import settings
from arx.module_sources import ModuleSources, find_module_sources
from arx.native_config import NativeFeatureConfig


def package_path(root: Path, value: str, *, directory: bool = False) -> Path:
    """
    title: Resolve a contained package file or directory, including
      symlinks.
    parameters:
      root: Root module or resource.
      value: Value to process.
      directory: Whether to use directory.
    returns: Resolved a contained package file or directory, including
      symlinks.
    """
    path = Path(value)
    if path.is_absolute() or PureWindowsPath(value).is_absolute():
        raise settings.ArxProjectError("native paths must be package-relative")
    if "\x00" in value or "\\" in value or ".." in path.parts:
        raise settings.ArxProjectError("invalid native package path")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise settings.ArxProjectError("native path escapes its package root")
    exists = resolved.is_dir() if directory else resolved.is_file()
    if not exists:
        raise settings.ArxProjectError(
            f"native package input not found: {value}"
        )
    return resolved


def resolve_feature(
    name: str, config: NativeFeatureConfig, root: Path
) -> NativeFeature:
    """
    title: Convert validated configuration to resolved IRx native inputs.
    parameters:
      name: Name identifying the declaration or operation.
      config: Config.
      root: Root module or resource.
    returns: Converted validated configuration to resolved IRx native inputs.
    """
    return NativeFeature(
        name,
        artifacts=tuple(
            NativeArtifact(
                kind=artifact.kind,
                path=package_path(root, artifact.path),
                include_dirs=tuple(
                    package_path(root, path, directory=True)
                    for path in artifact.include_dirs
                ),
            )
            for artifact in config.artifacts
        ),
        linker_flags=tuple(f"-l{library}" for library in config.libraries),
    )


def native_project(manifest: Path) -> settings.ArxProject | None:
    """
    title: Load native settings without changing legacy source-only
      manifests.
    parameters:
      manifest: Manifest.
    returns: Loaded native settings without changing legacy source-only
      manifests.
    """
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Legacy import-root probing tolerates invalid non-native manifests.
        return None
    if "native" not in data:
        return None
    return settings.load_settings(manifest)


def prepare_module(
    module: astx.Module,
    key: str,
    origin: Path,
    *,
    manifest: Path | None = None,
    owner: str | None = None,
    package_name: str | None = None,
    source_root: Path | None = None,
    sources: ModuleSources | None = None,
) -> ParsedModule:
    """
    title: Attach native capabilities only to a module's actual package origin.
    parameters:
      module: Module to process.
      key: Key selecting the entry.
      origin: Origin.
      manifest: Manifest.
      owner: Owner keeping the resource alive.
      package_name: Name of package.
      source_root: Source root.
      sources: Physical sources selected together for this module.
    returns: 'Result of this operation: attach native capabilities only to
      a module''s actual package origin.'
    """
    manifest = manifest or settings.find_config_file(origin.parent)
    project = native_project(manifest) if manifest is not None else None
    if project is None or project.native is None or manifest is None:
        return ParsedModule(key, module, key, str(origin))
    native = project.native
    package_name = package_name or (
        project.build.package
        if project.build is not None and project.build.package is not None
        else project.project.name.replace("-", "_")
    )
    if any(
        name != package_name and not name.startswith(f"{package_name}.")
        for name in native.modules
    ):
        raise settings.ArxProjectError(
            "native modules must belong to their declaring package "
            f"'{package_name}'"
        )
    features = native.modules.get(key)
    if features is None:
        return ParsedModule(key, module, key, str(origin))
    if source_root is None:
        root = settings.resolve_source_root(project)
        candidate = root / package_name
        source_root = candidate if candidate.is_dir() else root
    if not source_root.resolve().is_relative_to(manifest.parent.resolve()):
        raise settings.ArxProjectError(
            "native source root escapes its package"
        )
    parts = key.split(".")[1:]
    expected = find_module_sources(source_root, Path(*parts))
    if expected is None or origin.absolute() not in (
        expected.implementation,
        expected.interface,
    ):
        raise settings.ArxProjectError(
            f"native module '{key}' origin does not match its package mapping"
        )
    if sources is not None and sources != expected:
        raise settings.ArxProjectError(
            f"native module '{key}' source pair differs from its mapping"
        )
    for path in (expected.implementation, expected.interface):
        if path is None:
            continue
        if not path.resolve().is_relative_to(source_root.resolve()):
            raise settings.ArxProjectError(
                "native module escapes its source root"
            )
        if path.resolve() != source_root.resolve() / path.relative_to(
            source_root
        ):
            raise settings.ArxProjectError(
                "native module origin redirects to another source"
            )
    identity = canonicalize_name(owner or project.project.name)
    qualified = tuple(
        f"package:{identity}:{package_name}:{name}" for name in features
    )
    declarations = tuple(
        node
        for node in module.nodes
        if isinstance(node, astx.FunctionPrototype)
        and getattr(node, "is_extern", False)
    )
    interfaces = {
        node.name: node
        for node in module.nodes
        if isinstance(node, astx.ClassInterfaceDecl)
    }
    classes: list[NativeHandleClassBinding] = []
    for full_name, entries in native.classes.items():
        module_name, _, name = full_name.rpartition(".")
        if module_name != key:
            continue
        interface = interfaces.get(name)
        if interface is None or expected.interface is None:
            raise settings.ArxProjectError(
                f"native class '{full_name}' requires its .xi declaration"
            )
        try:
            classes.append(
                NativeHandleClassBinding(
                    interface,
                    qualified,
                    tuple(
                        NativeClassSpecialization(
                            e.arguments, e.create, e.release, e.methods
                        )
                        for e in entries
                    ),
                )
            )
        except ValueError as error:
            raise settings.ArxProjectError(str(error)) from error
    if not declarations and not classes:
        raise settings.ArxProjectError(
            f"native module '{key}' has no extern declarations"
        )
    return ParsedModule(
        key,
        module,
        key,
        str(origin),
        class_bindings=tuple(classes),
        native_features=tuple(
            resolve_feature(
                qualified_name, native.features[name], manifest.parent
            )
            for name, qualified_name in zip(features, qualified)
        ),
        native_bindings=tuple(
            NativeBinding(node, qualified) for node in declarations
        ),
    )
