"""
title: Expression literal visitors.
summary: Handle literal expressions, list operations, and generic subscript
  expressions during semantic analysis.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Generator, cast

import astx

from public import private

from irx.analysis.arrow_conversion import contains_arrow
from irx.analysis.borrows import analyze_list_index_base, check_borrow_access
from irx.analysis.class_lifecycle import contains_class
from irx.analysis.collection_access import (
    attach_collection_operation,
    resolve_collection_access,
)
from irx.analysis.collection_base import (
    CollectionBaseAccess,
    collection_base_access,
)
from irx.analysis.collections import (
    collection_contains_types,
    collection_supports_sequence_search,
    is_collection_type,
)
from irx.analysis.handlers._expressions.lists import (
    borrow_list_projection,
    validate_nested_list_element,
)
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.iterables import (
    bind_iteration_target,
    resolve_iteration_capability,
)
from irx.analysis.normalization import normalize_flags, normalize_operator
from irx.analysis.nullable import resolve_column_index
from irx.analysis.numeric_literals import (
    contextualize_literal,
    numeric_constant,
    resolve_numeric_literal,
)
from irx.analysis.ownership import (
    list_resource_ownership,
    string_resource_ownership,
    symbol_resource_ownership,
)
from irx.analysis.ranges import resolve_range_index
from irx.analysis.resolved_nodes import (
    CollectionMethodKind,
    FailedInferenceType,
    OwnershipKind,
    ResolvedCollectionMethod,
    ResolvedGeneratorFunction,
    ResourceKind,
    ResourceOwnership,
    StaticMetadata,
    StaticValueSequence,
    TextOperationKind,
)
from irx.analysis.sequences import resolve_sequence_access
from irx.analysis.temporal import literal_temporal_value
from irx.analysis.text import (
    resolve_text_subscript,
    set_text_operation,
    text_error,
)
from irx.analysis.types import (
    class_resource_kind,
    common_numeric_type,
    display_type_name,
    is_assignable,
    is_boolean_type,
    is_integer_type,
    is_numeric_type,
    is_string_type,
    is_temporal_type,
    same_type,
    tuple_element_resource,
    tuple_element_supported,
)
from irx.analysis.validation import validate_assignment
from irx.builtins.collections.list import (
    list_element_type,
    list_has_concrete_element_type,
    list_supports_owned_element,
)
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer


@private
@typechecked
def collection_probe_matches(
    expected: astx.DataType, actual: astx.DataType | None
) -> bool:
    """
    title: Numeric searches use comparison domains, not assignment
      domains.
    parameters:
      expected: Expected result for this case.
      actual: Actual.
    returns: 'Result of this operation: numeric searches use comparison
      domains, not assignment domains.'
    """
    if is_numeric_type(expected) and is_numeric_type(actual):
        return common_numeric_type(expected, actual) is not None
    return is_assignable(expected, actual)


@typechecked
class ExpressionLiteralVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Expression visitors for literals, list operations, and subscripts
    """

    @SemanticAnalyzerCore.visit.dispatch
    def visit(
        self,
        node: astx.LiteralInteger
        | astx.LiteralFloat
        | astx.LiteralInt8
        | astx.LiteralInt16
        | astx.LiteralInt32
        | astx.LiteralInt64
        | astx.LiteralInt128
        | astx.LiteralUInt8
        | astx.LiteralUInt16
        | astx.LiteralUInt32
        | astx.LiteralUInt64
        | astx.LiteralUInt128
        | astx.LiteralFloat16
        | astx.LiteralFloat32
        | astx.LiteralFloat64
        | astx.LiteralBoolean
        | astx.LiteralNone,
    ) -> None:
        """
        title: Resolve supported scalar literals, including nominal subtypes.
        summary: Plain type annotations do not grant expression support.
          Contextual widths and unsupported numeric representations retain
          their existing semantic validation; specialized literals use their
          own handlers.
        parameters:
          node: Syntax node to process.
        """
        literal_type = resolve_numeric_literal(node, self.context.diagnostics)
        self._set_type(node, literal_type or node.type_)

    def _validate_comprehension_condition(
        self,
        condition: astx.AST,
    ) -> None:
        """
        title: Validate one comprehension filter expression.
        parameters:
          condition: Condition controlling the operation.
        """
        if not self._require_value_expression(
            condition,
            context="comprehension filter",
        ):
            return
        condition_type = self._expr_type(condition)
        if condition_type is None or is_boolean_type(condition_type):
            return
        self.context.diagnostics.add(
            "comprehension filter must be Boolean, got "
            f"{display_type_name(condition_type)}",
            node=condition,
            code=DiagnosticCodes.SEMANTIC_INVALID_CONDITION,
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.LiteralString) -> None:
        """
        title: Visit string literal nodes as immortal static storage.
        parameters:
          node: Syntax node to process.
        """
        if "\0" in node.value:
            text_error(
                cast(SemanticAnalyzerCore, self),
                node,
                "text literals cannot contain NUL; use binary data instead",
            )
        try:
            node.value.encode("utf-8")
        except UnicodeEncodeError:
            text_error(
                cast(SemanticAnalyzerCore, self),
                node,
                "text literals require valid Unicode scalar values",
            )
        self._set_type(node, node.type_)
        self._set_resource_ownership(
            node,
            string_resource_ownership(OwnershipKind.STATIC),
        )

    def analyze_comprehension_clause(
        self,
        clause: astx.ComprehensionClause,
        borrows: ExitStack,
    ) -> None:
        """
        title: Visit one comprehension clause in the active scope.
        parameters:
          clause: Clause.
          borrows: Borrows.
        """
        if clause.is_async:
            self.context.diagnostics.add(
                "async comprehensions are not supported",
                node=clause,
                code=DiagnosticCodes.SEMANTIC_INVALID_CONTROL_FLOW,
            )

        self.visit(clause.iterable)
        iterable_type = self._expr_type(clause.iterable)
        iteration = resolve_iteration_capability(
            clause.iterable,
            iterable_type,
            analyzer=cast(SemanticAnalyzerCore, self),
        )
        if iteration is None:
            self.context.diagnostics.add(
                "comprehension requires an iterable value, got "
                f"{display_type_name(iterable_type)}",
                node=clause.iterable,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_iteration(clause, None)
            self._set_type(clause, None)
            return

        symbol = self._declare_iteration_target(
            clause.target,
            iteration.element_type,
            kind="comprehension",
            iteration_kind=iteration.kind,
        )
        resolved_iteration = bind_iteration_target(
            cast(SemanticAnalyzerCore, self), iteration, clause.target, symbol
        )
        self._set_iteration(clause.iterable, resolved_iteration)
        self._set_iteration(clause, resolved_iteration)
        self._set_type(clause, iteration.element_type)

        borrows.enter_context(
            self.context.list_iteration(iteration.borrowed_owner_symbol_id)
        )
        for condition in clause.conditions.nodes:
            self.visit(condition)
            self._validate_comprehension_condition(condition)

    @contextmanager
    @typechecked
    def borrow_comprehension_clauses(
        self,
        clauses: list[astx.ComprehensionClause],
    ) -> Generator[None, None, None]:
        """
        title: Borrow iterable owners through dependent clauses and results.
        parameters:
          clauses: Clauses.
        returns: 'Result of this operation: borrow iterable owners through
          dependent clauses and results.'
        """
        with ExitStack() as borrows:
            for clause in clauses:
                self.analyze_comprehension_clause(clause, borrows)
            yield

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.AliasExpr) -> None:
        """
        title: Visit AliasExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        self._set_type(node, None)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(
        self,
        node: astx.LiteralDate
        | astx.LiteralTime
        | astx.LiteralTimestamp
        | astx.LiteralDateTime,
    ) -> None:
        """
        title: Validate a temporal literal and resolve its epoch value.
        parameters:
          node: Syntax node to process.
        """
        try:
            self._semantic(node).temporal_value = literal_temporal_value(node)
        except ValueError as exc:
            self.context.diagnostics.add(
                str(exc),
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        self._set_type(node, getattr(node, "type_", None))

    def reject_class_element(self, node: astx.AST) -> None:
        """
        title: Reject class references in aggregate storage without ownership.
        parameters:
          node: Syntax node to process.
        """
        if contains_class(self._expr_type(node)) or contains_arrow(
            self._expr_type(node)
        ):
            self.context.diagnostics.add(
                ("class" if contains_class(self._expr_type(node)) else "Arrow")
                + " references inside containers/generators are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.TupleExpr) -> None:
        """
        title: Resolve ordered tuple slots and their ownership.
        parameters:
          node: Tuple expression being constructed.
        """
        members: list[astx.ExprType] = []
        for element in node.elements:
            self.visit(element)
            if not self._require_value_expression(
                element, context="tuple element"
            ):
                return
            member = self._expr_type(element)
            if member is None:
                return
            if not tuple_element_supported(member):
                self.context.diagnostics.add(
                    "unsupported tuple element type "
                    f"{display_type_name(member)}",
                    node=element,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            members.append(member)
        type_ = astx.TupleType(members)
        self._set_type(node, type_)
        kind = class_resource_kind(type_)
        if kind is not None:
            self._set_resource_ownership(
                node, ResourceOwnership(kind, OwnershipKind.OWNED)
            )

    def analyze_element_sequence_literal(self, node: astx.AST) -> None:
        """
        title: Analyze the elements of a sequence literal.
        parameters:
          node: Syntax node to process.
        """
        for element in cast(list[astx.AST], getattr(node, "elements")):
            self.visit(element)
            self.reject_class_element(element)
        elements = cast(list[astx.AST], getattr(node, "elements"))
        types = [self._expr_type(element) for element in elements]
        concrete: list[astx.ExprType] = [
            type_ for type_ in types if type_ is not None
        ]
        if isinstance(node, astx.LiteralTuple):
            tuple_type = astx.TupleType(concrete)
            self._set_type(node, tuple_type)
            kind = class_resource_kind(tuple_type)
            if kind is not None:
                self._set_resource_ownership(
                    node, ResourceOwnership(kind, OwnershipKind.OWNED)
                )
        elif isinstance(node, astx.LiteralList):
            unique: list[astx.ExprType] = []
            for member in concrete:
                if not any(
                    same_type(
                        cast(astx.DataType, member),
                        cast(astx.DataType, previous),
                    )
                    for previous in unique
                ):
                    unique.append(member)
            self._set_type(node, astx.ListType(unique, size=len(elements)))

    def _has_compatible_collection_probe(
        self,
        expected_types: tuple[astx.DataType, ...],
        actual_type: astx.DataType | None,
    ) -> bool:
        """
        title: Return whether one collection probe type is compatible.
        parameters:
          expected_types: Types of expected.
          actual_type: Type of actual.
        returns: Whether one collection probe type is compatible.
        """
        if actual_type is None or not expected_types:
            return True
        return any(
            collection_probe_matches(expected_type, actual_type)
            for expected_type in expected_types
        )

    def _set_resolved_collection_method(
        self,
        node: astx.AST,
        *,
        base: astx.AST,
        method: CollectionMethodKind,
        return_type: astx.DataType,
        argument_types: tuple[astx.DataType, ...] = (),
    ) -> None:
        """
        title: Attach resolved collection method metadata.
        parameters:
          node: Syntax node to process.
          base: Base value or declaration.
          method: Method.
          return_type: Declared result type.
          argument_types: Types of argument.
        """
        receiver_type = self._expr_type(base)
        if receiver_type is None:
            self._set_collection_method(node, None)
            return
        probe = getattr(node, "value", None)
        probe_type = (
            self._expr_type(probe) if isinstance(probe, astx.AST) else None
        )
        entry_types = argument_types
        if isinstance(
            base,
            (
                astx.LiteralList,
                astx.LiteralTuple,
                astx.LiteralSet,
                astx.LiteralDict,
            ),
        ):
            entry_types = tuple(
                type_
                for entry in base.elements
                if (type_ := self._expr_type(entry)) is not None
            )
        if is_numeric_type(probe_type) and any(
            is_numeric_type(type_)
            and common_numeric_type(type_, probe_type) is None
            for type_ in entry_types
        ):
            self.context.diagnostics.add(
                "collection comparison has no lossless common numeric type; "
                "use an explicit cast",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        matching = tuple(
            type_
            for type_ in entry_types
            if collection_probe_matches(type_, probe_type)
        )
        comparisons = tuple(
            normalize_operator(
                "==",
                result_type=astx.Boolean(),
                lhs_type=type_,
                rhs_type=probe_type,
                flags=normalize_flags(
                    node, lhs_type=type_, rhs_type=probe_type
                ),
            )
            for type_ in matching
        )
        self._set_collection_method(
            node,
            ResolvedCollectionMethod(
                receiver_node=base,
                receiver_type=receiver_type,
                method=method,
                return_type=return_type,
                argument_types=argument_types,
                comparison_plans=comparisons,
                matching_types=matching,
            ),
        )

    def _validate_collection_query_base(
        self,
        node: astx.AST,
        base: astx.AST,
        *,
        context: str,
        analyzed: bool = False,
    ) -> astx.DataType | None:
        """
        title: Validate one collection query receiver.
        parameters:
          node: Syntax node to process.
          base: Base value or declaration.
          context: Context for the operation.
          analyzed: Whether to use analyzed.
        returns: 'Result of this operation: validate one collection query
          receiver.'
        """
        if not analyzed:
            self.visit(base)
        if not self._require_value_expression(base, context=context):
            return None
        base_type = self._expr_type(base)
        if is_collection_type(base_type):
            return base_type
        self.context.diagnostics.add(
            f"{context} requires a collection value, got "
            f"{display_type_name(base_type)}",
            node=base,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return None

    def _collection_method_supported_by_lowering(
        self,
        *,
        method: CollectionMethodKind,
        base: astx.AST,
        base_type: astx.DataType | None,
    ) -> bool:
        """
        title: Return whether the backend can lower a collection method.
        parameters:
          method: Method.
          base: Base value or declaration.
          base_type: Type of base.
        returns: Whether the backend can lower a collection method.
        """
        if base_type is None:
            return True
        if isinstance(base_type, astx.ListType):
            return True
        if isinstance(base_type, astx.TupleType):
            if method in (
                CollectionMethodKind.LENGTH,
                CollectionMethodKind.IS_EMPTY,
            ):
                return True
            return isinstance(base, astx.LiteralTuple)
        if isinstance(base_type, astx.RuntimeSetType):
            return method in (
                CollectionMethodKind.LENGTH,
                CollectionMethodKind.IS_EMPTY,
            )
        if isinstance(base_type, astx.SetType):
            return isinstance(base, astx.LiteralSet) and method in (
                CollectionMethodKind.LENGTH,
                CollectionMethodKind.IS_EMPTY,
                CollectionMethodKind.CONTAINS,
            )
        if isinstance(base_type, astx.DictType):
            return isinstance(base, astx.LiteralDict) and method in (
                CollectionMethodKind.LENGTH,
                CollectionMethodKind.IS_EMPTY,
                CollectionMethodKind.CONTAINS,
            )
        return False

    def _validate_collection_lowering_support(
        self,
        *,
        node: astx.AST,
        base: astx.AST,
        base_type: astx.DataType | None,
        method: CollectionMethodKind,
        context: str,
    ) -> bool:
        """
        title: Validate that one collection method is currently lowerable.
        parameters:
          node: Syntax node to process.
          base: Base value or declaration.
          base_type: Type of base.
          method: Method.
          context: Context for the operation.
        returns: 'Result of this operation: validate that one collection
          method is currently lowerable.'
        """
        if self._collection_method_supported_by_lowering(
            method=method,
            base=base,
            base_type=base_type,
        ):
            return True

        self.context.diagnostics.add(
            f"{context} currently supports literal collections, "
            "dynamic lists, and tuple length/emptiness only",
            node=base,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return False

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CollectionLength) -> None:
        """
        title: Visit CollectionLength nodes.
        parameters:
          node: Syntax node to process.
        """
        info = self._semantic(node)
        info.resolved_text_operation = None
        info.resolved_collection_method = None
        info.metadata_query = None
        info.range_access = False
        info.sequence_access = None
        with self.context.list_field_use(node.base):
            self.visit(node.base)
        analyzer = cast(SemanticAnalyzerCore, self)
        base = collection_base_access(
            analyzer, node.base, astx.BorrowAccess.read_only
        )
        if base is not None:
            attach_collection_operation(
                analyzer, node, astx.CollectionLength(base)
            )
            return
        if isinstance(self._expr_type(node.base), astx.SchemaMapType):
            info.metadata_query = "count"
            self._set_type(node, astx.Int64())
            return
        if isinstance(self._expr_type(node.base), astx.RangeType):
            info.range_access = True
            self._set_type(node, astx.Int64())
            return
        if is_string_type(self._expr_type(node.base)):
            set_text_operation(
                cast(SemanticAnalyzerCore, self),
                node,
                TextOperationKind.LENGTH,
                (node.base,),
                (0,),
            )
            return
        if isinstance(
            self._expr_type(node.base),
            (astx.SequenceType, astx.TensorType, astx.SeriesType, astx.Bytes),
        ):
            info.sequence_access = resolve_sequence_access(
                self._expr_type(node.base)
            )
            if info.sequence_access is None:
                self.context.diagnostics.add(
                    "len requires a numeric rank-one tensor or typed Series",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            self._set_type(node, astx.Int64())
            return
        return_type = astx.Int64()
        base_type = self._validate_collection_query_base(
            node,
            node.base,
            context="collection length",
            analyzed=True,
        )
        supported = self._validate_collection_lowering_support(
            node=node,
            base=node.base,
            base_type=base_type,
            method=CollectionMethodKind.LENGTH,
            context="collection length",
        )
        if base_type is not None and supported:
            borrow_list_projection(node.base)
            self._set_resolved_collection_method(
                node,
                base=node.base,
                method=CollectionMethodKind.LENGTH,
                return_type=return_type,
            )
        self._set_type(node, return_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CollectionIsEmpty) -> None:
        """
        title: Visit CollectionIsEmpty nodes.
        parameters:
          node: Syntax node to process.
        """
        return_type = astx.Boolean()
        base_type = self._validate_collection_query_base(
            node,
            node.base,
            context="collection emptiness",
        )
        supported = self._validate_collection_lowering_support(
            node=node,
            base=node.base,
            base_type=base_type,
            method=CollectionMethodKind.IS_EMPTY,
            context="collection emptiness",
        )
        if base_type is not None and supported:
            self._set_resolved_collection_method(
                node,
                base=node.base,
                method=CollectionMethodKind.IS_EMPTY,
                return_type=return_type,
            )
        self._set_type(node, return_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CollectionContains) -> None:
        """
        title: Visit CollectionContains nodes.
        parameters:
          node: Syntax node to process.
        """
        return_type = astx.Boolean()
        base_type = self._validate_collection_query_base(
            node,
            node.base,
            context="collection containment",
        )
        contexts = collection_contains_types(base_type)
        if len(contexts) == 1:
            contextualize_literal(node.value, contexts[0])
        self.visit(node.value)
        expected_types = collection_contains_types(base_type)
        actual_type = self._expr_type(node.value)
        if not self._has_compatible_collection_probe(
            expected_types,
            actual_type,
        ):
            self.context.diagnostics.add(
                "collection containment probe expects "
                + " or ".join(
                    display_type_name(expected_type)
                    for expected_type in expected_types
                )
                + f", got {display_type_name(actual_type)}",
                node=node.value,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        supported = self._validate_collection_lowering_support(
            node=node,
            base=node.base,
            base_type=base_type,
            method=CollectionMethodKind.CONTAINS,
            context="collection containment",
        )
        if base_type is not None and supported:
            self._set_resolved_collection_method(
                node,
                base=node.base,
                method=CollectionMethodKind.CONTAINS,
                return_type=return_type,
                argument_types=expected_types,
            )
        self._set_type(node, return_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CollectionIndex) -> None:
        """
        title: Visit CollectionIndex nodes.
        parameters:
          node: Syntax node to process.
        """
        return_type = astx.Int32()
        base_type = self._validate_collection_query_base(
            node,
            node.base,
            context="collection index",
        )
        contexts = collection_contains_types(base_type)
        if len(contexts) == 1:
            contextualize_literal(node.value, contexts[0])
        self.visit(node.value)
        expected_types = collection_contains_types(base_type)
        if base_type is not None and not collection_supports_sequence_search(
            base_type
        ):
            self.context.diagnostics.add(
                "collection index requires a list or tuple value",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        elif not self._has_compatible_collection_probe(
            expected_types,
            self._expr_type(node.value),
        ):
            self.context.diagnostics.add(
                "collection index probe expects "
                + " or ".join(
                    display_type_name(expected_type)
                    for expected_type in expected_types
                )
                + f", got {display_type_name(self._expr_type(node.value))}",
                node=node.value,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        supported = self._validate_collection_lowering_support(
            node=node,
            base=node.base,
            base_type=base_type,
            method=CollectionMethodKind.INDEX,
            context="collection index",
        )
        if (
            base_type is not None
            and collection_supports_sequence_search(base_type)
            and supported
        ):
            self._set_resolved_collection_method(
                node,
                base=node.base,
                method=CollectionMethodKind.INDEX,
                return_type=return_type,
                argument_types=expected_types,
            )
        self._set_type(node, return_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CollectionCount) -> None:
        """
        title: Visit CollectionCount nodes.
        parameters:
          node: Syntax node to process.
        """
        return_type = astx.Int32()
        base_type = self._validate_collection_query_base(
            node,
            node.base,
            context="collection count",
        )
        contexts = collection_contains_types(base_type)
        if len(contexts) == 1:
            contextualize_literal(node.value, contexts[0])
        self.visit(node.value)
        expected_types = collection_contains_types(base_type)
        if base_type is not None and not collection_supports_sequence_search(
            base_type
        ):
            self.context.diagnostics.add(
                "collection count requires a list or tuple value",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        elif not self._has_compatible_collection_probe(
            expected_types,
            self._expr_type(node.value),
        ):
            self.context.diagnostics.add(
                "collection count probe expects "
                + " or ".join(
                    display_type_name(expected_type)
                    for expected_type in expected_types
                )
                + f", got {display_type_name(self._expr_type(node.value))}",
                node=node.value,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        supported = self._validate_collection_lowering_support(
            node=node,
            base=node.base,
            base_type=base_type,
            method=CollectionMethodKind.COUNT,
            context="collection count",
        )
        if (
            base_type is not None
            and collection_supports_sequence_search(base_type)
            and supported
        ):
            self._set_resolved_collection_method(
                node,
                base=node.base,
                method=CollectionMethodKind.COUNT,
                return_type=return_type,
                argument_types=expected_types,
            )
        self._set_type(node, return_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: StaticMetadata) -> None:
        """
        title: Publish the immutable type or schema value selected
          at specialization.
        parameters:
          node: Materialized metadata expression.
        """
        assert isinstance(
            node.type_, (astx.TypeDescriptorType, astx.SchemaMapType)
        )
        self._set_type(node, node.type_)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: StaticValueSequence) -> None:
        """
        title: Expose the immutable shape through the read-only sequence ABI.
        parameters:
          node: Pack materialized at a concrete specialization.
        """
        assert isinstance(node.type_, astx.SequenceType)
        self._set_type(node, node.type_)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.LiteralList) -> None:
        """
        title: Visit LiteralList nodes.
        parameters:
          node: Syntax node to process.
        """
        self.analyze_element_sequence_literal(node)
        self._set_resource_ownership(
            node,
            list_resource_ownership(OwnershipKind.STATIC),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.LiteralTuple) -> None:
        """
        title: Visit LiteralTuple nodes.
        parameters:
          node: Syntax node to process.
        """
        self.analyze_element_sequence_literal(node)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.LiteralSet) -> None:
        """
        title: Visit LiteralSet nodes.
        parameters:
          node: Syntax node to process.
        """
        for element in node.elements:
            self.visit(element)
            self.reject_class_element(element)
        if node.elements and not all(
            isinstance(element, astx.Literal) for element in node.elements
        ):
            self.context.diagnostics.add(
                "LiteralSet: only integer constants are "
                "currently supported for lowering",
                node=node,
            )
        self._set_type(node, astx.LiteralSet(node.elements).type_)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.LiteralDict) -> None:
        """
        title: Visit LiteralDict nodes.
        parameters:
          node: Syntax node to process.
        """
        for key, value in node.elements.items():
            self.visit(key)
            self.visit(value)
            self.reject_class_element(key)
            self.reject_class_element(value)
        self._set_type(node, astx.LiteralDict(node.elements).type_)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListCreate) -> None:
        """
        title: Visit ListCreate nodes.
        parameters:
          node: Syntax node to process.
        """
        self._set_type(node, node.type_)
        if contains_class(node.element_type) or contains_arrow(
            node.element_type
        ):
            self.reject_class_element(node)
        if not list_supports_owned_element(node.element_type):
            self.context.diagnostics.add(
                "owned lists support numeric, Boolean, and string values "
                "and lists of supported elements",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        self._set_resource_ownership(
            node,
            list_resource_ownership(OwnershipKind.OWNED),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ComprehensionClause) -> None:
        """
        title: Visit ComprehensionClause nodes.
        parameters:
          node: Syntax node to process.
        """
        with (
            self.context.scope("comprehension-clause"),
            ExitStack() as borrows,
        ):
            self.analyze_comprehension_clause(node, borrows)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListComprehension) -> None:
        """
        title: Visit ListComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        with (
            self.context.scope("list-comprehension"),
            self.borrow_comprehension_clauses(list(node.generators.nodes)),
        ):
            self.visit(node.element)
            self.reject_class_element(node.element)
            element_type = self._expr_type(node.element)
        if element_type is None:
            self._set_type(node, None)
            return
        self._set_type(node, astx.ListType([element_type]))
        if isinstance(element_type, astx.ListType):
            validate_nested_list_element(
                self.context.diagnostics, node.element
            )
            borrow_list_projection(node.element)
        if not list_supports_owned_element(element_type):
            self.context.diagnostics.add(
                "owned lists support numeric, Boolean, and string values "
                "and lists of supported elements",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        self._set_resource_ownership(
            node,
            list_resource_ownership(OwnershipKind.OWNED),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.GeneratorExpr) -> None:
        """
        title: Visit GeneratorExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        with (
            self.context.scope("generator-expression"),
            self.borrow_comprehension_clauses(list(node.generators.nodes)),
        ):
            self.visit(node.element)
            self.reject_class_element(node.element)
            element_type = self._expr_type(node.element)
        if element_type is None:
            self._set_type(node, None)
            return
        self._set_type(node, astx.GeneratorType(element_type))

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.SetComprehension) -> None:
        """
        title: Visit SetComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        with (
            self.context.scope("set-comprehension"),
            self.borrow_comprehension_clauses(list(node.generators.nodes)),
        ):
            self.visit(node.element)
            self.reject_class_element(node.element)
            element_type = self._expr_type(node.element)
        if element_type is None:
            self._set_type(node, None)
            return
        self._set_type(node, astx.SetType(element_type))

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.DictComprehension) -> None:
        """
        title: Visit DictComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        with (
            self.context.scope("dict-comprehension"),
            self.borrow_comprehension_clauses(list(node.generators.nodes)),
        ):
            self.visit(node.key)
            self.visit(node.value)
            self.reject_class_element(node.key)
            self.reject_class_element(node.value)
            key_type = self._expr_type(node.key)
            value_type = self._expr_type(node.value)
        if key_type is None or value_type is None:
            self._set_type(node, None)
            return
        self._set_type(node, astx.DictType(key_type, value_type))

    @private
    def resolve_list_read(
        self,
        node: astx.ListIndex | astx.SubscriptExpr,
        base: astx.AST,
        element_type: astx.DataType | None,
    ) -> None:
        """
        title: Resolve direct list reads and any result ownership.
        parameters:
          node: Syntax node to process.
          base: List expression being indexed.
          element_type: Type of each element.
        """
        self._set_type(node, element_type)
        info = self._semantic(node)
        info.resource_ownership = None
        if isinstance(
            base, (astx.ListIndex, astx.SubscriptExpr)
        ) and isinstance(node.index, (astx.Identifier, astx.Literal)):
            borrow_list_projection(base)
        if isinstance(base, astx.ListExpr) and is_integer_type(element_type):
            constants: list[int] = []
            for item in base.elements:
                value = numeric_constant(item)
                if not isinstance(item, astx.Literal) or not isinstance(
                    value, int
                ):
                    break
                constants.append(value)
            else:
                info.constant_list_elements = tuple(constants)
        if isinstance(element_type, astx.CallableType):
            self._set_resource_ownership(
                node,
                ResourceOwnership(
                    ResourceKind.CALLABLE, OwnershipKind.BORROWED
                ),
            )
            return
        list_result = isinstance(element_type, astx.ListType)
        if not list_result and not is_string_type(element_type):
            return
        if list_result and isinstance(base, astx.LiteralList):
            self.context.diagnostics.add(
                "nested list reads require dynamic list storage",
                node=base,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        function = self.context.current_function
        if function is not None and isinstance(
            function.signature.metadata.get("generator"),
            ResolvedGeneratorFunction,
        ):
            self.context.diagnostics.add(
                "owned list items in generators require lifecycle cleanup"
                if list_result
                else "owned string list reads in generators require "
                "lifecycle cleanup",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        ownership = (
            list_resource_ownership(OwnershipKind.OWNED)
            if list_result
            else string_resource_ownership(OwnershipKind.OWNED)
        )
        self._set_resource_ownership(node, ownership)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListIndex) -> None:
        """
        title: Visit ListIndex nodes.
        parameters:
          node: Syntax node to process.
        """
        self._semantic(node).constant_list_elements = None
        source = analyze_list_index_base(
            cast(SemanticAnalyzerCore, self), node.base
        )
        self.visit(node.index)
        if source is not None:
            check_borrow_access(self.context, source, node, index=node.index)

        value_type = self._expr_type(node.base)
        if not isinstance(value_type, astx.ListType):
            self.context.diagnostics.add(
                "list indexing requires a list value",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, None)
            return

        index_type = self._expr_type(node.index)
        if not is_integer_type(index_type):
            self.context.diagnostics.add(
                "list indexing requires an integer index",
                node=node.index,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        if not list_has_concrete_element_type(value_type):
            self.context.diagnostics.add(
                "list indexing requires a single concrete list element type",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        self.resolve_list_read(node, node.base, list_element_type(value_type))

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListLength) -> None:
        """
        title: Visit ListLength nodes.
        parameters:
          node: Syntax node to process.
        """
        with self.context.list_field_use(node.base):
            self.visit(node.base)
        if not self._require_value_expression(
            node.base,
            context="list length",
        ):
            self._set_type(node, astx.Int64())
            return

        if not isinstance(self._expr_type(node.base), astx.ListType):
            self.context.diagnostics.add(
                "list length requires a list value",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        borrow_list_projection(node.base)
        self._set_type(node, astx.Int64())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ListAppend) -> None:
        """
        title: Visit ListAppend nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        self.visit(node.base)
        base_type = self._expr_type(node.base)
        contextualize_literal(
            node.value,
            list_element_type(base_type)
            if isinstance(base_type, astx.ListType)
            else None,
        )
        self.visit(node.value)
        if not isinstance(list_element_type(base_type), astx.CallableType):
            self.reject_class_element(node.value)

        resolved_target = self._resolve_mutation_target(
            node.base,
            node=node,
            action="append to",
            invalid_message="list append target must be a variable or field",
            require_reassignment=False,
        )
        if resolved_target is None:
            self._set_type(node, astx.Int32())
            return

        assignment_symbol, _target_name, target_type = resolved_target
        if not isinstance(target_type, astx.ListType):
            self.context.diagnostics.add(
                "list append requires a list target",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_assignment(node, assignment_symbol)
            self._set_type(node, astx.Int32())
            return

        element_type = list_element_type(target_type)
        if element_type is None:
            self.context.diagnostics.add(
                "list append requires a single concrete list element type",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_assignment(node, assignment_symbol)
            self._set_type(node, astx.Int32())
            return

        if isinstance(element_type, astx.ListType):
            validate_nested_list_element(self.context.diagnostics, node.value)
            borrow_list_projection(node.value)

        target_ownership = symbol_resource_ownership(assignment_symbol)
        if (
            isinstance(node.base, CollectionBaseAccess)
            and node.base.access is astx.BorrowAccess.exclusive
        ):
            pass
        elif target_ownership is None:
            self.context.diagnostics.add(
                "list append target is missing ownership metadata",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        elif target_ownership.kind is not OwnershipKind.OWNED and not (
            isinstance(assignment_symbol.declaration, astx.Argument)
            and assignment_symbol.declaration.borrow_access
            is astx.BorrowAccess.exclusive
        ):
            self.context.diagnostics.add(
                "list append requires locally owned dynamic storage; got "
                f"{target_ownership.kind.value} storage",
                node=node.base,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                notes=(
                    "borrowed parameters and static list literals cannot be "
                    "grown safely",
                ),
            )

        validate_assignment(
            self.context.diagnostics,
            target_name="list element",
            target_type=element_type,
            value_type=self._expr_type(node.value),
            node=node,
        )
        self._set_assignment(node, assignment_symbol)
        self._set_type(node, astx.Int32())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.SubscriptExpr) -> None:
        """
        title: Visit SubscriptExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        info = self._semantic(node)
        info.metadata_query = None
        info.range_access = False
        info.sequence_access = None
        info.normalized_collection = None
        info.tensor_index = None
        info.tuple_index = None
        info.constant_list_elements = None
        if info.resolved_text_operation is not None:
            info.resource_ownership = None
        info.resolved_text_operation = None
        source = analyze_list_index_base(
            cast(SemanticAnalyzerCore, self), node.value
        )
        value_type = self._expr_type(node.value)
        if isinstance(value_type, FailedInferenceType):
            indices = (
                (node.lower, node.upper, node.step)
                if node.is_slice
                else (node.index,)
            )
            for index in indices:
                if not isinstance(index, astx.LiteralNone):
                    self.visit(index)
            self._set_type(node, value_type)
            return
        if isinstance(value_type, astx.TupleType):
            self.visit(node.index)
            index = numeric_constant(node.index)
            if (
                node.is_slice
                or type(index) is not int
                or not is_integer_type(self._expr_type(node.index))
            ):
                self.context.diagnostics.add(
                    "tuple access requires a constant integer index",
                    node=node.index if not node.is_slice else node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            size = len(value_type.element_types)
            if not -size <= index < size:
                self.context.diagnostics.add(
                    f"tuple index {index} outside a tuple of length {size}",
                    node=node.index,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            info.tuple_index = index % size
            member = cast(
                astx.DataType, value_type.element_types[info.tuple_index]
            )
            self._set_type(node, member)
            kind = tuple_element_resource(member)
            if kind is not None:
                self._set_resource_ownership(
                    node, ResourceOwnership(kind, OwnershipKind.OWNED)
                )
            return
        if isinstance(value_type, astx.SchemaMapType):
            self.visit(node.index)
            if node.is_slice or not isinstance(
                self._expr_type(node.index), (astx.String, astx.UTF8String)
            ):
                self.context.diagnostics.add(
                    "schema lookup requires one string key", node=node
                )
            info.metadata_query = "lookup"
            self._set_type(node, astx.TypeDescriptorType())
            return
        if isinstance(value_type, astx.RangeType):
            resolve_range_index(
                cast(SemanticAnalyzerCore, self), node, value_type
            )
            return
        if resolve_collection_access(cast(SemanticAnalyzerCore, self), node):
            return
        if isinstance(self._expr_type(node.value), astx.TensorType):
            if node.is_slice:
                self.context.diagnostics.add(
                    "tensor slicing requires an explicit view",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            access = astx.TensorIndex(node.value, [node.index])
            access.loc = node.loc
            self.visit(access)
            info.tensor_index = access
            self._set_type(node, self._expr_type(access))
            return
        if isinstance(
            self._expr_type(node.value), (astx.SequenceType, astx.Bytes)
        ):
            self.visit(node.index)
            index_type = self._expr_type(node.index)
            if isinstance(index_type, FailedInferenceType):
                self._set_type(node, index_type)
                return
            info.sequence_access = resolve_sequence_access(
                self._expr_type(node.value)
            )
            if (
                node.is_slice
                or not is_integer_type(self._expr_type(node.index))
                or isinstance(self._expr_type(node.index), astx.UInt128)
            ):
                self.context.diagnostics.add(
                    "sequence access requires one integer index; slicing is "
                    "unsupported",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if info.sequence_access is not None:
                self._set_type(node, info.sequence_access.element_type)
            return
        if is_string_type(self._expr_type(node.value)):
            resolve_text_subscript(cast(SemanticAnalyzerCore, self), node)
            return
        if not node.is_slice:
            self.visit(node.index)
        if resolve_column_index(cast(SemanticAnalyzerCore, self), node):
            return
        if isinstance(value_type, astx.ListType):
            if node.is_slice:
                self.context.diagnostics.add(
                    "list slicing is not supported",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                self._set_type(node, None)
                return
            if source is not None:
                check_borrow_access(
                    self.context, source, node, index=node.index
                )
            index_type = self._expr_type(node.index)
            if isinstance(index_type, FailedInferenceType):
                self._set_type(node, index_type)
                return
            if not is_integer_type(index_type):
                self.context.diagnostics.add(
                    "list indexing requires an integer index",
                    node=node.index,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if not list_has_concrete_element_type(value_type):
                self.context.diagnostics.add(
                    "list indexing requires a single concrete list element "
                    "type",
                    node=node.value,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            self.resolve_list_read(
                node, node.value, list_element_type(value_type)
            )
            return
        if not isinstance(node.value, astx.LiteralDict):
            self.context.diagnostics.add(
                "subscript access is not supported for "
                f"{display_type_name(value_type)}",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, None)
            return
        if isinstance(node.value, astx.LiteralDict):
            if not node.value.elements:
                self.context.diagnostics.add(
                    "SubscriptExpr: key lookup on empty dict",
                    node=node,
                )
            elif (
                not isinstance(
                    node.index,
                    (
                        astx.LiteralInt8,
                        astx.LiteralInt16,
                        astx.LiteralInt32,
                        astx.LiteralInteger,
                        astx.LiteralInt64,
                        astx.LiteralUInt8,
                        astx.LiteralUInt16,
                        astx.LiteralUInt32,
                        astx.LiteralUInt64,
                        astx.LiteralFloat32,
                        astx.LiteralFloat,
                        astx.LiteralFloat64,
                        astx.Identifier,
                    ),
                )
                or is_temporal_type(self._expr_type(node.index))
                or any(
                    is_temporal_type(self._expr_type(key))
                    for key in node.value.elements
                )
            ):
                self.context.diagnostics.add(
                    "SubscriptExpr: only integer and floating-point "
                    "dict keys are supported",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
        self._set_type(
            node,
            cast(
                astx.DataType | None,
                getattr(value_type, "value_type", None),
            ),
        )
