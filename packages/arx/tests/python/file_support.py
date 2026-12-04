"""
title: Host-supplied builtin dependencies for Arx semantic regression tests.
"""

import astx

from arx.main import FileImportResolver, inject_ambient_builtin_imports
from irx.analysis import analyze_modules
from irx.analysis.module_interfaces import ParsedModule


def analyze_arx(module: astx.Module) -> astx.Module:
    """
    title: Analyze Arx source through its owning builtin-module host.
    parameters:
      module: Module to process.
    returns: 'Result of this operation: analyze Arx source through its
      owning builtin-module host.'
    """
    session = analyze_modules(
        ParsedModule(module.name, inject_ambient_builtin_imports(module)),
        FileImportResolver(input_files=()),
    )
    return session.root.ast
