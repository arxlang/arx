"""
title: Discover installed Arx source packages.
summary: Build a scoped index of Arx packages installed as Python
  distributions.
"""

from __future__ import annotations

import re
import tomllib

from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement

from arx import builtins as arx_builtins
from arx import settings as arx_settings

_ARX_MODULE_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DEPENDENCY_NAME_PATTERN = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
)
_DISTRIBUTION_NORMALIZE_PATTERN = re.compile(r"[-_.]+")
_RESERVED_MODULE_NAMES = frozenset(
    {
        "stdlib",
        arx_builtins.BUILTIN_NAMESPACE,
    }
)
_SOURCE_SUFFIXES = frozenset({".x", ".xi"})


@dataclass(frozen=True)
class InstalledArxPackage:
    """
    title: One installed Arx source package.
    attributes:
      module_name: Module name to resolve.
      source_root: Source root.
      distribution_name: Name of distribution.
      manifest_path: Path to manifest.
    """

    module_name: str
    source_root: Path
    distribution_name: str
    manifest_path: Path | None = None


@dataclass(frozen=True)
class InstalledArxPackageIndex:
    """
    title: Indexed installed Arx source packages.
    attributes:
      packages: Packages.
      missing_distributions: Missing distributions.
      conflicts: Conflicts.
    """

    packages: dict[str, InstalledArxPackage] = field(default_factory=dict)
    missing_distributions: frozenset[str] = frozenset()
    conflicts: dict[str, tuple[InstalledArxPackage, ...]] = field(
        default_factory=dict
    )

    def missing_distribution_for_module(self, module_name: str) -> str | None:
        """
        title: Return a missing distribution matching one import head.
        parameters:
          module_name: Module name to resolve.
        returns: A missing distribution matching one import head.
        """
        normalized = normalize_distribution_name(module_name)
        for distribution_name in self.missing_distributions:
            if normalize_distribution_name(distribution_name) == normalized:
                return distribution_name
        return None


def normalize_distribution_name(name: str) -> str:
    """
    title: Normalize a Python distribution name for comparisons.
    parameters:
      name: Name identifying the declaration or operation.
    returns: Normalized a Python distribution name for comparisons.
    """
    return _DISTRIBUTION_NORMALIZE_PATTERN.sub("-", name).lower()


def extract_dependency_name(dependency: str) -> str | None:
    """
    title: Extract the distribution name from one dependency string.
    parameters:
      dependency: Dependency.
    returns: Extracted the distribution name from one dependency string.
    """
    try:
        return Requirement(dependency).name
    except InvalidRequirement:
        pass

    match = _DEPENDENCY_NAME_PATTERN.match(dependency)
    if match is None:
        return None
    return match.group("name")


def active_requirement_name(requirement_text: str) -> str | None:
    """
    title: Return the distribution name for an active metadata requirement.
    parameters:
      requirement_text: Requirement text.
    returns: The distribution name for an active metadata requirement.
    """
    try:
        requirement = Requirement(requirement_text)
    except InvalidRequirement:
        return None

    if requirement.marker is not None and not requirement.marker.evaluate():
        return None
    return requirement.name


def discover_installed_arx_packages(
    start: Path | None = None,
) -> InstalledArxPackageIndex:
    """
    title: Discover installed Arx packages from project dependencies.
    parameters:
      start: Starting position.
    returns: 'Result of this operation: discover installed Arx packages from
      project dependencies.'
    """
    config = arx_settings.find_config_file(start=start)
    if config is None:
        return InstalledArxPackageIndex()

    try:
        settings = arx_settings.load_settings(config)
    except arx_settings.ArxProjectError:
        return InstalledArxPackageIndex()

    return discover_installed_arx_packages_from_dependencies(
        settings.project.dependencies
    )


def discover_installed_arx_packages_from_dependencies(
    dependencies: Iterable[str],
) -> InstalledArxPackageIndex:
    """
    title: Discover installed Arx packages from dependency strings.
    parameters:
      dependencies: Dependencies.
    returns: 'Result of this operation: discover installed Arx packages from
      dependency strings.'
    """
    package_entries: dict[str, InstalledArxPackage] = {}
    conflict_entries: dict[str, tuple[InstalledArxPackage, ...]] = {}
    missing_distributions: set[str] = set()
    pending = [
        dependency_name
        for dependency in dependencies
        if (dependency_name := extract_dependency_name(dependency)) is not None
    ]
    visited: set[str] = set()

    while pending:
        dependency_name = pending.pop(0)
        normalized_name = normalize_distribution_name(dependency_name)
        if normalized_name in visited:
            continue
        visited.add(normalized_name)

        try:
            distribution = importlib_metadata.distribution(dependency_name)
        except importlib_metadata.PackageNotFoundError:
            missing_distributions.add(dependency_name)
            continue

        for package in _arx_packages_from_distribution(distribution):
            _add_package(package_entries, conflict_entries, package)

        for requirement in distribution.requires or ():
            requirement_name = active_requirement_name(requirement)
            if requirement_name is None:
                continue
            if normalize_distribution_name(requirement_name) in visited:
                continue
            pending.append(requirement_name)

    return InstalledArxPackageIndex(
        packages=package_entries,
        missing_distributions=frozenset(missing_distributions),
        conflicts=conflict_entries,
    )


def _add_package(
    packages: dict[str, InstalledArxPackage],
    conflicts: dict[str, tuple[InstalledArxPackage, ...]],
    package: InstalledArxPackage,
) -> None:
    """
    title: Add one package to the mutable package index.
    parameters:
      packages: Packages.
      conflicts: Conflicts.
      package: Package.
    """
    conflict = conflicts.get(package.module_name)
    if conflict is not None:
        conflicts[package.module_name] = (*conflict, package)
        return

    existing = packages.get(package.module_name)
    if existing is None:
        packages[package.module_name] = package
        return

    del packages[package.module_name]
    conflicts[package.module_name] = (existing, package)


def _arx_packages_from_distribution(
    distribution: importlib_metadata.Distribution,
) -> tuple[InstalledArxPackage, ...]:
    """
    title: Extract Arx package roots from one installed distribution.
    parameters:
      distribution: Distribution.
    returns: Extracted arx package roots from one installed distribution.
    """
    files = distribution.files
    if files is None:
        return ()

    packages: list[InstalledArxPackage] = []
    for distribution_file in files:
        if distribution_file.name != arx_settings.DEFAULT_CONFIG_FILENAME:
            continue

        manifest_path = Path(
            str(distribution.locate_file(distribution_file))
        ).resolve()
        if not manifest_path.is_file():
            continue

        package = _package_from_manifest(
            _distribution_name(distribution),
            manifest_path,
        )
        if package is None:
            continue

        packages.append(package)

    return tuple(packages)


def _distribution_name(
    distribution: importlib_metadata.Distribution,
) -> str:
    """
    title: Return the canonical display name for one distribution.
    parameters:
      distribution: Distribution.
    returns: The canonical display name for one distribution.
    """
    try:
        return str(distribution.metadata["Name"])
    except KeyError:
        return str(distribution)


def _has_arx_sources(source_root: Path) -> bool:
    """
    title: Return whether one package root contains Arx source files.
    parameters:
      source_root: Source root.
    returns: Whether one package root contains Arx source files.
    """
    for source_path in source_root.rglob("*"):
        if source_path.suffix in _SOURCE_SUFFIXES and source_path.is_file():
            return True
    return False


def _package_from_manifest(
    distribution_name: str,
    manifest_path: Path,
) -> InstalledArxPackage | None:
    """
    title: Build one installed Arx package entry from a manifest.
    parameters:
      distribution_name: Name of distribution.
      manifest_path: Path to manifest.
    returns: Constructed one installed Arx package entry from a manifest.
    """
    data = _load_manifest_data(manifest_path)
    if data is None:
        return None

    module_name = _manifest_package_name(data)
    source_root = _manifest_source_root(
        data,
        manifest_path.parent,
        module_name,
    )
    if source_root is None:
        return None

    if module_name is None:
        module_name = source_root.name

    if (
        _ARX_MODULE_NAME_PATTERN.fullmatch(module_name) is None
        or module_name in _RESERVED_MODULE_NAMES
    ):
        return None
    return InstalledArxPackage(
        module_name=module_name,
        source_root=source_root,
        distribution_name=distribution_name,
        manifest_path=manifest_path,
    )


def _load_manifest_data(manifest_path: Path) -> dict[str, Any] | None:
    """
    title: Load a packaged manifest without full project validation.
    parameters:
      manifest_path: Path to manifest.
    returns: Loaded a packaged manifest without full project validation.
    """
    try:
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None

    if not isinstance(data, dict):
        return None
    return data


def _manifest_package_name(data: dict[str, Any]) -> str | None:
    """
    title: Extract an optional ``[build].package`` value.
    parameters:
      data: Data to process.
    returns: Extracted an optional ``[build].package`` value.
    """
    build = data.get("build")
    if not isinstance(build, dict):
        return None

    package_name = build.get("package")
    if not isinstance(package_name, str):
        return None
    return package_name


def _manifest_src_dir(data: dict[str, Any]) -> str | None:
    """
    title: Extract an optional explicit ``[build].src_dir`` value.
    parameters:
      data: Data to process.
    returns: Extracted an optional explicit ``[build].src_dir`` value.
    """
    build = data.get("build")
    if not isinstance(build, dict):
        return None

    src_dir = build.get("src_dir")
    if not isinstance(src_dir, str):
        return None
    return src_dir


def _manifest_source_root(
    data: dict[str, Any],
    manifest_parent: Path,
    module_name: str | None,
) -> Path | None:
    """
    title: Resolve the installed source root for one manifest.
    parameters:
      data: Data to process.
      manifest_parent: Manifest parent.
      module_name: Module name to resolve.
    returns: Resolved the installed source root for one manifest.
    """
    candidates = _source_root_candidates(
        manifest_parent,
        _manifest_src_dir(data),
        module_name,
    )
    for candidate in candidates:
        source_root = candidate.resolve()
        if _has_arx_sources(source_root):
            return source_root
    return None


def _source_root_candidates(
    manifest_parent: Path,
    src_dir: str | None,
    module_name: str | None,
) -> tuple[Path, ...]:
    """
    title: Build candidate installed source roots in precedence order.
    parameters:
      manifest_parent: Manifest parent.
      src_dir: Src dir.
      module_name: Module name to resolve.
    returns: Constructed candidate installed source roots in precedence order.
    """
    if src_dir is not None:
        source_root = manifest_parent / src_dir
        if module_name is not None:
            return (source_root / module_name,)
        return (source_root,)

    candidates: list[Path] = []
    if module_name is not None:
        candidates.extend(
            (
                manifest_parent / "src" / module_name,
                manifest_parent / module_name,
            )
        )
    candidates.append(manifest_parent)
    return tuple(candidates)
