"""
title: Resolve module type aliases once before callable signature
  normalization.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

import astx

from public import public

from irx.typecheck import typechecked


@public
@typechecked
@dataclass
class ModuleAliasResolver:
    """
    title: Resolve each alias once and diagnose cycles.
    attributes:
      load: Host callback for parsing an alias target.
      resolved: Declarations in dependency order.
      active: Aliases on the current resolution path.
    """

    load: Callable[[str], astx.TypeAliasDecl]
    resolved: dict[str, astx.TypeAliasDecl] = field(default_factory=dict)
    active: dict[str, None] = field(default_factory=dict)

    def resolve(self, name: str) -> astx.TypeAliasDecl:
        """
        title: Return the concrete declaration shared by all references.
        parameters:
          name: Declared name.
        returns: The resolved declaration.
        """
        if name in self.resolved:
            return self.resolved[name]
        if name in self.active:
            cycle = list(self.active)
            raise ValueError(
                "cyclic type alias: "
                + " -> ".join([*cycle[cycle.index(name) :], name])
            )
        self.active[name] = None
        try:
            declaration = self.load(name)
            self.resolved[name] = declaration
            return declaration
        finally:
            del self.active[name]
