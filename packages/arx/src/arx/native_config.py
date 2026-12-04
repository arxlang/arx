"""
title: Typed declarative native package configuration.
"""

from __future__ import annotations

import json

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, cast

from irx.native import NativeArtifactKind
from irx.typecheck import typechecked
from public import public


def toml_native_value(value: str | tuple[str, ...]) -> str:
    """
    title: Quote native TOML values without invalid Unicode surrogate escapes.
    parameters:
      value: Value to process.
    returns: 'Result of this operation: quote native TOML values without
      invalid Unicode surrogate escapes.'
    """
    return json.dumps(value, ensure_ascii=False)


@dataclass(frozen=True)
class NativeArtifactConfig:
    """
    title: One package-relative native build input.
    attributes:
      kind: Kind of value or operation.
      path: Path to the input or output resource.
      include_dirs: Include dirs.
    """

    kind: NativeArtifactKind
    path: str
    include_dirs: tuple[str, ...] = ()


@dataclass(frozen=True)
class NativeFeatureConfig:
    """
    title: Native artifacts and system libraries for one local feature.
    attributes:
      artifacts: Artifacts.
      libraries: Libraries.
    """

    artifacts: tuple[NativeArtifactConfig, ...] = ()
    libraries: tuple[str, ...] = ()


@public
@typechecked
@dataclass(frozen=True)
class NativeClassConfig:
    """
    title: Package-owned symbols for one native class specialization.
    attributes:
      arguments: Canonical scalar names in declaration order.
      create: C symbol that publishes a new token.
      release: C symbol that disposes of a live token.
      methods: C symbols keyed by interface method name.
    """

    arguments: tuple[str, ...]
    create: str
    release: str
    methods: Mapping[str, str]

    def __post_init__(self) -> None:
        """
        title: Snapshot the method mapping.
        """
        object.__setattr__(
            self, "methods", MappingProxyType(dict(self.methods))
        )

    def to_data(self) -> dict[str, object]:
        """
        title: Serialize the public package-manifest representation.
        returns: Manifest fields for this specialization.
        """
        return {
            "arguments": list(self.arguments),
            "create": self.create,
            "release": self.release,
            "methods": dict(self.methods),
        }


@dataclass(frozen=True)
class NativeConfig:
    """
    title: Versioned native features and exact module bindings.
    attributes:
      version: Package version metadata.
      features: Features.
      modules: Modules.
      classes: Adapters indexed by fully qualified package class name.
    """

    version: int
    features: Mapping[str, NativeFeatureConfig]
    modules: Mapping[str, tuple[str, ...]]

    classes: Mapping[str, tuple[NativeClassConfig, ...]] = field(
        default_factory=dict
    )

    @classmethod
    def from_data(cls, data: Mapping[str, object]) -> NativeConfig:
        """
        title: Build typed records after whole-manifest schema validation.
        parameters:
          data: Data to process.
        returns: Constructed typed records after whole-manifest schema
          validation.
        """
        features = cast(Mapping[str, Mapping[str, object]], data["features"])
        modules = cast(Mapping[str, Mapping[str, object]], data["modules"])
        result: dict[str, NativeFeatureConfig] = {}
        for name, feature in features.items():
            artifacts = cast(
                list[Mapping[str, object]], feature.get("artifacts", [])
            )
            result[name] = NativeFeatureConfig(
                artifacts=tuple(
                    NativeArtifactConfig(
                        kind=cast(NativeArtifactKind, artifact["kind"]),
                        path=cast(str, artifact["path"]),
                        include_dirs=tuple(
                            cast(list[str], artifact.get("include_dirs", []))
                        ),
                    )
                    for artifact in artifacts
                ),
                libraries=tuple(cast(list[str], feature.get("libraries", []))),
            )
        classes = cast(
            Mapping[str, list[Mapping[str, object]]], data.get("classes", {})
        )
        return cls(
            classes={
                name: tuple(
                    NativeClassConfig(
                        tuple(cast(list[str], item["arguments"])),
                        cast(str, item["create"]),
                        cast(str, item["release"]),
                        cast(Mapping[str, str], item["methods"]),
                    )
                    for item in entries
                )
                for name, entries in classes.items()
            },
            version=cast(int, data["version"]),
            features=result,
            modules={
                name: tuple(cast(list[str], module["features"]))
                for name, module in modules.items()
            },
        )

    def to_data(self) -> dict[str, object]:
        """
        title: Serialize native configuration for validation and persistence.
        returns: 'Result of this operation: serialize native configuration
          for validation and persistence.'
        """
        return {
            "version": self.version,
            **(
                {
                    "classes": {
                        name: [c.to_data() for c in entries]
                        for name, entries in self.classes.items()
                    }
                }
                if self.classes
                else {}
            ),
            "features": {
                name: {
                    "artifacts": [
                        {
                            "kind": artifact.kind,
                            "path": artifact.path,
                            "include_dirs": list(artifact.include_dirs),
                        }
                        for artifact in feature.artifacts
                    ],
                    "libraries": list(feature.libraries),
                }
                for name, feature in self.features.items()
            },
            "modules": {
                name: {"features": list(features)}
                for name, features in self.modules.items()
            },
        }

    def append_toml(self, lines: list[str]) -> None:
        """
        title: Write a canonical native table without build-script hooks.
        parameters:
          lines: Source or output lines.
        """
        lines.extend(["", "[native]", f"version = {self.version}"])
        for name, feature in self.features.items():
            prefix = f"native.features.{toml_native_value(name)}"
            lines.extend(
                [
                    "",
                    f"[{prefix}]",
                    f"libraries = {toml_native_value(feature.libraries)}",
                ]
            )
            for artifact in feature.artifacts:
                includes = toml_native_value(artifact.include_dirs)
                lines.extend(
                    [
                        "",
                        f"[[{prefix}.artifacts]]",
                        f"kind = {toml_native_value(artifact.kind)}",
                        f"path = {toml_native_value(artifact.path)}",
                        f"include_dirs = {includes}",
                    ]
                )
        for name, features in self.modules.items():
            lines.extend(
                [
                    "",
                    f"[native.modules.{toml_native_value(name)}]",
                    f"features = {toml_native_value(features)}",
                ]
            )
        for name, entries in self.classes.items():
            for entry in entries:
                methods = ", ".join(
                    f"{toml_native_value(k)} = {toml_native_value(v)}"
                    for k, v in entry.methods.items()
                )
                lines.extend(
                    [
                        "",
                        f"[[native.classes.{toml_native_value(name)}]]",
                        f"arguments = {toml_native_value(entry.arguments)}",
                        f"create = {toml_native_value(entry.create)}",
                        f"release = {toml_native_value(entry.release)}",
                        f"methods = {{ {methods} }}",
                    ]
                )
