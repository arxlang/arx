"""
title: Discover native builtin dependencies in source syntax.
"""

from collections.abc import Iterator

import astx

from arx.builtins import BUILTIN_FILE, BUILTIN_FILE_MODULE, BUILTIN_OPEN


def source_children(node: astx.AST) -> Iterator[astx.AST]:
    """
    title: Traverse source nodes and types without revisiting semantic
      sidecars.
    parameters:
      node: Syntax node to process.
    returns: 'Result of this operation: traverse source nodes and types
      without revisiting semantic sidecars.'
    """
    pending = [node]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        for name, value in vars(current).items():
            if name in {"semantic", "parent"}:
                continue
            if isinstance(value, astx.AST):
                pending.append(value)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    if isinstance(item, astx.AST):
                        pending.append(item)
                    elif isinstance(item, astx.TemplateParam):
                        pending.append(item.bound)
                    elif isinstance(item, astx.DataFrameColumn):
                        pending.append(item.type_)


def native_builtin_names(module: astx.Module) -> set[str]:
    """
    title: Discover ambient native classes in a single syntax traversal.
    parameters:
      module: Parsed module.
    returns: Referenced builtin names.
    """
    declared = {
        node.name
        for node in module.nodes
        if isinstance(
            node, (astx.FunctionDef, astx.FunctionPrototype, astx.ClassDefStmt)
        )
    }
    needed: set[str] = set()
    for node in source_children(module):
        if isinstance(node, astx.AnnotationName):
            name = node.parts[0]
        elif isinstance(node, astx.DataFrameLiteral | astx.DataFrameType):
            name = "dataframe"
        elif isinstance(node, astx.FunctionCall):
            name = node.fn
        elif isinstance(node, astx.ClassType):
            name = node.name
        else:
            name = ""
        if name in {"list", "set", "tensor", "dataframe"}:
            needed.add(name)
        if module.name == BUILTIN_FILE_MODULE or BUILTIN_FILE in needed:
            continue
        if (
            isinstance(node, astx.ImportFromStmt)
            and node.module == BUILTIN_FILE_MODULE
        ):
            needed.add(BUILTIN_FILE)
        if isinstance(node, astx.ImportStmt) and any(
            alias.name == BUILTIN_FILE_MODULE for alias in node.names
        ):
            needed.add(BUILTIN_FILE)
        if isinstance(node, astx.ClassType) and (
            (node.name == BUILTIN_FILE and BUILTIN_FILE not in declared)
            or node.module_key == BUILTIN_FILE_MODULE
        ):
            needed.add(BUILTIN_FILE)
        if (
            isinstance(node, astx.FunctionCall)
            and node.fn
            in {
                BUILTIN_OPEN,
                BUILTIN_FILE,
            }
            and node.fn not in declared
        ):
            needed.add(BUILTIN_FILE)
        if (
            isinstance(node, astx.ClassConstruct)
            and node.class_name == BUILTIN_FILE
            and BUILTIN_FILE not in declared
        ):
            needed.add(BUILTIN_FILE)
    return needed
