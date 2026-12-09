"""
title: Drop feature facts before analyzing a reused syntax tree.
"""

from collections.abc import Iterator

import astx

from public import private

from irx.analysis.facts import SemanticFacts
from irx.analysis.resolved_nodes import SemanticInfo
from irx.typecheck import typechecked


@private
@typechecked
def source_nodes(root: astx.AST) -> Iterator[astx.AST | astx.DataFrameColumn]:
    """
    title: Walk source syntax without following parent or semantic references.
    parameters:
      root: Declaration or module to traverse.
    returns: Source nodes and embedded column annotations.
    """
    pending: list[object] = [root]
    seen: set[int] = set()
    while pending:
        value = pending.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, astx.AST):
            yield value
            pending.extend(
                child
                for name, child in vars(value).items()
                if name not in {"parent", "semantic", "irx_owner_module"}
            )
        elif isinstance(value, astx.TemplateParam):
            pending.append(value.bound)
        elif isinstance(value, astx.DataFrameColumn):
            yield value
            pending.append(value.type_)
        elif isinstance(value, (tuple, list, set, frozenset)):
            pending.extend(value)
        elif isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())


@private
@typechecked
def invalidate_facts(root: astx.AST) -> bool:
    """
    title: Clear one generation without following old semantic or parent edges.
    parameters:
      root: Root module or resource.
    returns: Whether this tree contains annotation syntax to resolve.
    """
    annotations = False
    for value in source_nodes(root):
        if isinstance(value, astx.AST):
            if not annotations and isinstance(
                value,
                (
                    astx.ClassInterfaceDecl,
                    astx.AnnotationContractDecl,
                    astx.AnnotationApply,
                    astx.AnnotationName,
                    astx.AnnotationSpread,
                    astx.FieldTypeQuery,
                ),
            ):
                annotations = True
            if not annotations and isinstance(value, astx.ClassDefStmt):
                annotations = any("." in b.name for b in value.bases)
            info = getattr(value, "semantic", None)
            if isinstance(info, SemanticInfo):
                info.facts.invalidate(value)
                info.facts = SemanticFacts()
        elif isinstance(value.type_, astx.UnionType | astx.NullableType):
            annotations = True
    return annotations
