"""
title: Resolve owned list expressions and explicitly contextual tensor storage.
"""

from __future__ import annotations

from typing import cast

import astx

from public import private

from irx.analysis.borrows import (
    LIST_INDEX_WIDTH,
    analyze_list_index_base,
    check_borrow_access,
)
from irx.analysis.collection_base import collection_base_access
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.numeric_literals import (
    contextualize_literal,
    literal_semantic,
)
from irx.analysis.ownership import (
    list_resource_ownership,
    resource_ownership,
    symbol_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    OwnershipKind,
    ResolvedGeneratorFunction,
    ResolvedListStore,
    ResourceKind,
)
from irx.analysis.sets import resolve_set_expr
from irx.analysis.types import (
    bit_width,
    is_assignable,
    is_integer_type,
    is_numeric_type,
    is_string_type,
    same_type,
)
from irx.analysis.validation import validate_assignment
from irx.builtins.collections.list import (
    list_element_type,
    list_supports_owned_element,
)
from irx.diagnostics import DiagnosticBag, DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
def flatten_collection(
    node: astx.ListExpr,
) -> tuple[tuple[int, ...], list[astx.Expr]]:
    """
    title: Flatten rectangular syntax only under an explicit tensor context.
    parameters:
      node: Syntax node to process.
    returns: 'Result of this operation: flatten rectangular syntax only under
      an explicit tensor context.'
    """
    shapes: list[tuple[int, ...]] = []
    values: list[astx.Expr] = []
    for item in node.elements:
        if isinstance(item, astx.ListExpr):
            shape, children = flatten_collection(item)
            shapes.append(shape)
            values.extend(children)
        else:
            shapes.append(())
            values.append(item)
    if shapes and any(shape != shapes[0] for shape in shapes):
        raise ValueError("tensor initializer must have a rectangular shape")
    return (len(node.elements), *(shapes[0] if shapes else ())), values


@private
@typechecked
def infer_list_element(types: list[astx.DataType]) -> astx.DataType | None:
    """
    title: Choose an order-independent lossless domain for all elements.
    parameters:
      types: Types.
    returns: 'Result of this operation: choose an order-independent lossless
      domain for all elements.'
    """
    if not types:
        return None
    if all(same_type(types[0], item) for item in types):
        return types[0]
    if all(is_string_type(item) for item in types):
        return astx.String()
    if not all(is_numeric_type(item) for item in types):
        return None
    for candidate in (
        astx.Int8(),
        astx.UInt8(),
        astx.Int16(),
        astx.UInt16(),
        astx.Int32(),
        astx.UInt32(),
        astx.Int64(),
        astx.UInt64(),
        astx.Float16(),
        astx.Float32(),
        astx.Float64(),
    ):
        if all(is_assignable(candidate, item) for item in types):
            return candidate
    return None


@private
@typechecked
def validate_nested_list_element(
    diagnostics: DiagnosticBag, node: astx.AST
) -> None:
    """
    title: Require an addressable dynamic list descriptor for recursive copy.
    parameters:
      diagnostics: Collected structured diagnostics.
      node: Analyzed child list expression.
    """
    ownership = resource_ownership(node)
    if ownership is None or ownership.kind is OwnershipKind.STATIC:
        diagnostics.add(
            "nested list elements require dynamic list storage",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
        )


@private
@typechecked
def borrow_list_projection(node: astx.AST) -> None:
    """
    title: Avoid copying a child list consumed before its owner can change.
    summary: Call only for an immediate read or immediately before insertion
      copies the child into its own storage.
    parameters:
      node: Analyzed list-valued operand.
    """
    if isinstance(node, (astx.ListIndex, astx.SubscriptExpr)):
        ownership = resource_ownership(node)
        if (
            ownership is not None
            and ownership.resource_kind is ResourceKind.LIST
        ):
            literal_semantic(
                node
            ).resource_ownership = list_resource_ownership(
                OwnershipKind.BORROWED
            )


@private
@typechecked
def resolve_list_store(
    analyzer: SemanticAnalyzerCore, node: astx.BinaryOp | astx.AugAssign
) -> bool:
    """
    title: Analyze an indexed assignment to a named list or list parameter.
    summary: For a plain store, analyze the value before the indices. For
      a compound store, analyze the target first and protect its address
      while analyzing the RHS. Check write permission separately from reads.
    parameters:
      analyzer: Active analyzer.
      node: Source assignment.
    returns: Whether the assignment uses a named list projection.
    """
    target: astx.AST
    if isinstance(node, astx.AugAssign):
        compound = True
        target, value = node.target, node.value
    else:
        compound = False
        target, value = node.lhs, node.rhs
    root: astx.AST = target
    projections: list[astx.ListIndex | astx.SubscriptExpr] = []
    while isinstance(root, (astx.ListIndex, astx.SubscriptExpr)):
        if isinstance(root, astx.SubscriptExpr) and root.is_slice:
            return False
        projections.append(root)
        root = root.base if isinstance(root, astx.ListIndex) else root.value
    if not projections or not isinstance(root, astx.Identifier):
        return False
    context = analyzer.context
    symbol = context.scopes.resolve(root.name)
    if symbol is None:
        return False
    storage: astx.Identifier | astx.FieldAccess = root
    storage_type: astx.DataType | None = symbol.type_
    if isinstance(storage_type, astx.TupleType):
        context.diagnostics.add(
            "tuple elements are immutable",
            node=target,
            code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
        )
        return True
    if isinstance(storage_type, astx.ClassType):
        analyzer.visit(root)
        base = collection_base_access(
            analyzer, root, astx.BorrowAccess.exclusive
        )
        if base is not None:
            storage = base
            storage_type = analyzer._expr_type(base)
    if not isinstance(storage_type, astx.ListType):
        return False
    projections.reverse()
    element_type: astx.DataType | None = storage_type
    for projection in projections:
        element_type = list_element_type(element_type)
        analyzer._set_type(projection, element_type)
        analyzer._semantic(projection).resource_ownership = None

    if not compound:
        analyzer._set_type(node, astx.NoneType())
        contextualize_literal(value, element_type)
        analyzer.visit(value)
    if storage is root:
        analyze_list_index_base(analyzer, root)

    indices = tuple(projection.index for projection in projections)
    analyzer.visit(indices[0])
    if len(indices) > 1:
        with context.pin_list_store_root(symbol.symbol_id):
            for index in indices[1:]:
                analyzer.visit(index)
    for index in indices:
        index_type = analyzer._expr_type(index)
        if isinstance(index_type, FailedInferenceType):
            continue
        if (
            not is_integer_type(index_type)
            or bit_width(index_type) > LIST_INDEX_WIDTH
        ):
            context.diagnostics.add(
                "a list assignment requires an integer index up to 64 bits",
                node=index,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )

    if element_type is None or not list_supports_owned_element(element_type):
        context.diagnostics.add(
            "assignment requires a path through lists to a supported element",
            node=target,
            code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
        )
        return True
    ownership = symbol_resource_ownership(symbol)
    declaration = symbol.declaration
    if storage is not root:
        writable = True
    elif isinstance(declaration, astx.Argument):
        writable = declaration.borrow_access is astx.BorrowAccess.exclusive
    else:
        writable = (
            symbol.is_mutable
            and ownership is not None
            and ownership.kind is OwnershipKind.OWNED
        )
    if not writable:
        context.diagnostics.add(
            f"cannot assign through '{symbol.name}': list assignment requires "
            "a mutable owner or exclusive list parameter",
            node=root,
            code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
        )
        return True
    if not check_borrow_access(
        context, symbol, target, write=True, index=indices[0]
    ):
        return True

    if compound:
        contextualize_literal(value, element_type)
        with context.pin_list_store_root(
            symbol.symbol_id, evaluation="an indexed compound assignment RHS"
        ):
            analyzer.visit(value)
        analyzer._set_assignment(node, symbol)
        analyzer._semantic(node).resolved_list_store = ResolvedListStore(
            storage, indices, element_type
        )
        return True

    if analyzer._require_value_expression(
        value, context="list element assignment"
    ):
        validate_assignment(
            context.diagnostics,
            target_name="list element",
            target_type=element_type,
            value_type=analyzer._expr_type(value),
            node=value,
        )
    kind = None
    if isinstance(element_type, astx.ListType):
        kind = ResourceKind.LIST
        validate_nested_list_element(context.diagnostics, value)
        borrow_list_projection(value)
    elif isinstance(element_type, astx.CallableType):
        kind = ResourceKind.CALLABLE
    elif is_string_type(element_type):
        kind = ResourceKind.STRING
    function = context.current_function
    if (
        kind is not None
        and function is not None
        and isinstance(
            function.signature.metadata.get("generator"),
            ResolvedGeneratorFunction,
        )
    ):
        context.diagnostics.add(
            "owned list item assignments in generators require "
            "lifecycle cleanup",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
        )
    analyzer._semantic(node).resolved_list_store = ResolvedListStore(
        storage, indices, element_type, kind
    )
    return True


@private
@typechecked
class ExpressionListVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Resolve list element domains and ownership before lowering.
    """

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.SetExpr) -> None:
        """
        title: Analyze runtime set construction.
        parameters:
          node: Ordered set input expressions.
        """
        resolve_set_expr(cast(SemanticAnalyzerCore, self), node)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListExpr) -> None:
        """
        title: Analyze elements in evaluation order.
        parameters:
          node: Syntax node to process.
        """
        info = self._semantic(node)
        info.collection_tensor = None
        info.tensor_temporary_owner = False
        info.resource_ownership = None
        self._set_type(node, None)
        target = info.literal_context
        info.literal_context = None
        if isinstance(target, astx.TensorType):
            if target.element_type is None:
                self.context.diagnostics.add(
                    "tensor initializer needs a concrete element type",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            try:
                shape, values = flatten_collection(node)
                if target.shape is None:
                    raise ValueError(
                        "tensor initialization needs a fixed-shape target"
                    )
                if shape != target.shape:
                    raise ValueError(
                        f"tensor initializer has shape {shape}, "
                        f"expected {target.shape}"
                    )
            except ValueError as error:
                self.context.diagnostics.add(
                    str(error),
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            tensor = astx.TensorLiteral(
                values,
                element_type=target.element_type,
                shape=shape,
            )
            tensor.loc = node.loc
            self.visit(tensor)
            info.collection_tensor = tensor
            info.tensor_temporary_owner = True
            self._set_type(node, self._expr_type(tensor))
            return
        element_type = list_element_type(target)
        types: list[astx.DataType] = []
        for item in node.elements:
            contextualize_literal(item, element_type)
            self.visit(item)
            self._require_value_expression(item, context="list element")
            item_type = self._expr_type(item)
            if item_type is not None:
                types.append(item_type)
        if element_type is None:
            element_type = infer_list_element(types)
        if element_type is None:
            self.context.diagnostics.add(
                "list expression needs a concrete element type; "
                "annotate empty "
                "lists or explicitly cast incompatible elements",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        if not list_supports_owned_element(element_type):
            self.context.diagnostics.add(
                "owned lists support numeric, Boolean, and string values "
                "and lists of supported elements",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        for item in node.elements:
            if isinstance(element_type, astx.ListType):
                validate_nested_list_element(self.context.diagnostics, item)
                borrow_list_projection(item)
            validate_assignment(
                self.context.diagnostics,
                target_name="list element",
                target_type=element_type,
                value_type=self._expr_type(item),
                node=item,
            )
        function = self.context.current_function
        if function is not None and isinstance(
            function.signature.metadata.get("generator"),
            ResolvedGeneratorFunction,
        ):
            self.context.diagnostics.add(
                "owned list expressions in generators require "
                "generator lifecycle cleanup",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        self._set_type(node, astx.ListType([element_type]))
        self._set_resource_ownership(
            node, list_resource_ownership(OwnershipKind.OWNED)
        )
