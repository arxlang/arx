"""
title: Compiler bindings for the Arx standard library.
"""

from collections.abc import Iterator

import astx

from irx.typecheck import typechecked
from public import private


@private
@typechecked
def interface_functions(
    module: astx.Module,
) -> Iterator[astx.FunctionPrototype]:
    """
    title: Select the parsed interface prototypes for a bundled provider.
    parameters:
      module: Combined module loaded from the reserved standard library.
    returns: Original function declarations from its interface.
    """
    for node in module.nodes:
        if (
            isinstance(node, astx.FunctionPrototype)
            and node.requires_native_provider
        ):
            yield node
