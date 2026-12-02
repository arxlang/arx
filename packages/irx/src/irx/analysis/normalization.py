"""
title: Semantic normalization helpers.
summary: Normalize raw AST operator and flag information into the structured
  semantic records used by later analysis and codegen.
"""

from __future__ import annotations

from dataclasses import replace

import astx

from public import private

from irx.analysis.resolved_nodes import (
    ImplicitConversion,
    ResolvedListEquality,
    ResolvedOperator,
    SemanticFlags,
)
from irx.analysis.types import (
    common_numeric_type,
    is_boolean_type,
    is_none_type,
    is_numeric_type,
    is_string_type,
    is_temporal_type,
    is_unsigned_type,
    same_type,
    union_storage_type,
)
from irx.analysis.typing import COMPARISON_OPERATORS
from irx.builtins.collections.list import (
    list_element_type,
    list_supports_owned_element,
)
from irx.typecheck import typechecked


@private
@typechecked
def resolve_list_equality(
    lhs: astx.ListType, rhs: astx.ListType
) -> ResolvedListEquality | None:
    """
    title: Match list nesting and scalar types independently of list lengths.
    parameters:
      lhs: Resolved left list type.
      rhs: Resolved right list type.
    returns: Elementwise comparison plan for compatible storage.
    """
    left: astx.DataType | None = lhs
    right: astx.DataType | None = rhs
    depth = 0
    while isinstance(left, astx.ListType) and isinstance(right, astx.ListType):
        left = list_element_type(left)
        right = list_element_type(right)
        depth += 1
    if (
        left is None
        or isinstance(left, astx.ListType)
        or not same_type(left, right)
        or not list_supports_owned_element(left)
    ):
        return None
    return ResolvedListEquality(depth, left, is_string_type(left))


@private
@typechecked
def numeric_operand_storage(
    type_: astx.DataType | None,
) -> astx.DataType | None:
    """
    title: Resolve the current scalar representation of a numeric
      union operand.
    summary: Numeric union comparisons already use a shared untagged
      storage type. Record that type during analysis rather than
      asking LLVM operand widths to choose the comparison domain.
      This does not enable union arithmetic.
    parameters:
      type_: Type expression to process.
    returns: Resolved the current scalar representation of a numeric
      union operand.
    """
    if not isinstance(type_, astx.UnionType):
        return type_
    return union_storage_type(type_)


@typechecked
def normalize_flags(
    node: astx.AST,
    *,
    lhs_type: astx.DataType | None = None,
    rhs_type: astx.DataType | None = None,
) -> SemanticFlags:
    """
    title: Normalize semantic flags from the raw AST node.
    parameters:
      node: Syntax node to process.
      lhs_type: Type of left operand.
      rhs_type: Type of right operand.
    returns: Normalized semantic flags from the raw AST node.
    """
    promoted_type = common_numeric_type(
        numeric_operand_storage(lhs_type), numeric_operand_storage(rhs_type)
    )
    unsigned = is_unsigned_type(promoted_type or lhs_type)
    return SemanticFlags(
        unsigned=unsigned,
        fast_math=bool(getattr(node, "fast_math", False)),
        fma=bool(getattr(node, "fma", False)),
        fma_rhs=getattr(node, "fma_rhs", None),
    )


@typechecked
def normalize_operator(
    op_code: str,
    *,
    result_type: astx.DataType | None,
    lhs_type: astx.DataType | None = None,
    rhs_type: astx.DataType | None = None,
    flags: SemanticFlags | None = None,
    mode: astx.NumericMode = astx.NumericMode.CHECKED,
) -> ResolvedOperator:
    """
    title: Create a normalized operator record.
    parameters:
      op_code: Operator spelling.
      result_type: Resolved result type.
      lhs_type: Type of left operand.
      rhs_type: Type of right operand.
      flags: Flags.
      mode: Selected processing mode.
    returns: Created a normalized operator record.
    """
    lhs_storage = numeric_operand_storage(lhs_type)
    rhs_storage = numeric_operand_storage(rhs_type)
    computation_type = (
        common_numeric_type(lhs_storage, rhs_storage)
        if rhs_type is not None
        else lhs_storage
        if is_numeric_type(lhs_storage)
        else None
    )
    if op_code == "=":
        computation_type = None
    elif (
        computation_type is None
        and op_code in COMPARISON_OPERATORS
        and is_temporal_type(lhs_type)
        and same_type(lhs_type, rhs_type)
    ):
        computation_type = lhs_storage = lhs_type
        rhs_storage = rhs_type
    elif is_boolean_type(lhs_type) and is_boolean_type(rhs_type):
        computation_type = lhs_type
        if op_code in {"<", "<=", ">", ">="}:
            # LLVM i1 orders false before true only as an unsigned bit.
            flags = replace(flags or SemanticFlags(), unsigned=True)
    return ResolvedOperator(
        op_code=op_code,
        mode=mode,
        result_type=result_type,
        lhs_type=lhs_type,
        rhs_type=rhs_type,
        flags=flags or SemanticFlags(),
        computation_type=computation_type,
        lhs_conversion=(
            ImplicitConversion(lhs_storage, computation_type)
            if computation_type is not None and lhs_storage is not None
            else None
        ),
        rhs_conversion=(
            ImplicitConversion(rhs_storage, computation_type)
            if computation_type is not None and rhs_storage is not None
            else None
        ),
        string_comparison=(
            op_code in {"==", "!="}
            and is_string_type(lhs_storage)
            and is_string_type(rhs_storage)
        ),
        constant_result=(
            op_code == "=="
            if op_code in {"==", "!="}
            and is_boolean_type(result_type)
            and is_none_type(lhs_type)
            and is_none_type(rhs_type)
            else None
        ),
        list_equality=(
            resolve_list_equality(lhs_type, rhs_type)
            if op_code in {"==", "!="}
            and isinstance(lhs_type, astx.ListType)
            and isinstance(rhs_type, astx.ListType)
            else None
        ),
    )
