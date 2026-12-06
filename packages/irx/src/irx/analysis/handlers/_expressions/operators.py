"""
title: Expression operator visitors.
summary: Analyze unary, binary, cast, and print expressions plus
  their assignment-like operator behavior.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, cast

import astx

from astx.binary_op import (
    SPECIALIZED_BINARY_OP_EXTRA,
    specialize_binary_op,
)
from astx.types.temporal import Temporal
from public import private

from irx.analysis.arrow_conversion import (
    arrow_ownership,
    resolve_arrow_cast,
    resolve_arrow_store,
)
from irx.analysis.builtin_file import reject_native_file_cast
from irx.analysis.class_lifecycle import class_ownership, resolve_store
from irx.analysis.collection_base import collection_operand
from irx.analysis.handlers._expressions.lists import resolve_list_store
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.normalization import (
    normalize_flags,
    normalize_operator,
    numeric_operand_storage,
)
from irx.analysis.nullable import resolve_column_binary, resolve_column_unary
from irx.analysis.numeric_literals import (
    analyze_constant_cast,
    analyze_constant_operation,
    contextualize_literal,
    list_literal_projection,
)
from irx.analysis.numeric_policy import (
    classify_numeric_conversion,
    integer_bounds,
)
from irx.analysis.ownership import (
    resource_ownership,
    string_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    ImplicitConversion,
    OwnershipKind,
    ResolvedAugAssignment,
    ResolvedOperator,
)
from irx.analysis.sets import (
    COMPARISONS,
    analyze_set_operand,
    resolve_set_aug_assignment,
    resolve_set_binary,
    resolve_set_membership,
    set_comparison,
)
from irx.analysis.temporal import matches_temporal_storage
from irx.analysis.types import (
    class_resource_kind,
    common_numeric_type,
    display_type_name,
    is_assignable,
    is_boolean_type,
    is_float_type,
    is_integer_type,
    is_none_type,
    is_numeric_type,
    is_string_type,
    is_temporal_type,
    is_type_member,
    nullable_class_type,
    same_type,
    union_storage_type,
)
from irx.analysis.typing import (
    COMPARISON_OPERATORS,
    binary_result_type,
    unary_result_type,
)
from irx.analysis.validation import validate_assignment, validate_cast
from irx.builtins.collections.sets import set_element_type
from irx.diagnostics import (
    DiagnosticCodes,
    SourceLocation,
    source_location_from_loc,
)
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer


@typechecked
class ExpressionOperatorVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Expression visitors for unary, binary, cast, and print operations
    """

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.AugAssign) -> None:
        """
        title: Resolve checked compound mutation of one numeric target.
        summary: Accept +=, -=, *=, /=, and %= with lossless operand
          and store conversions. This internal value-producing operation
          does not imply expression-context support in a frontend. Reject
          other modeled opcodes and non-scalar domains before lowering.
          Addition also accepts writable instance fields and list elements.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        info = self._semantic(node)
        info.resolved_assignment = None
        info.resolved_aug_assignment = None
        info.resolved_set_operation = None
        info.resolved_list_store = None
        if resolve_set_aug_assignment(cast(SemanticAnalyzerCore, self), node):
            return
        if node.op_code not in {"+=", "-=", "*=", "/=", "%="}:
            self.context.diagnostics.add(
                f"unsupported compound assignment '{node.op_code}'",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        target_type: astx.DataType | None
        if isinstance(node.target, (astx.ListIndex, astx.SubscriptExpr)):
            if node.op_code != "+=" or not resolve_list_store(
                cast(SemanticAnalyzerCore, self), node
            ):
                self.context.diagnostics.add(
                    "indexed compound assignment requires += on a list "
                    "element",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
                )
                return
            if (
                info.resolved_list_store is None
                or info.resolved_assignment is None
            ):
                return
            symbol = info.resolved_assignment.target
            target_name = "list element"
            target_type = info.resolved_list_store.element_type
        else:
            self.visit(node.target)
            target_type = self._expr_type(node.target)
            if isinstance(target_type, FailedInferenceType):
                self.visit(node.value)
                self._set_type(node, target_type)
                return
            if isinstance(node.target, astx.FieldAccess) and (
                node.op_code != "+="
                or self._semantic(node.target).resolved_class_field_access
                is None
            ):
                self.context.diagnostics.add(
                    "compound field assignment requires += on a class "
                    "instance field",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
                )
                return
            resolved = self._resolve_mutation_target(
                node.target,
                node=node,
                action="assign to",
                invalid_message=(
                    "compound assignment requires a mutable variable or field"
                ),
            )
            if resolved is None:
                return
            symbol, target_name, target_type = resolved
            contextualize_literal(node.value, target_type)
            self.visit(node.value)
        if not self._require_value_expression(
            node.value, context="Compound assignment"
        ):
            return
        value_type = self._expr_type(node.value)
        if not (is_numeric_type(target_type) and is_numeric_type(value_type)):
            self.context.diagnostics.add(
                "compound assignment requires non-nullable numeric scalars",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        result_type = common_numeric_type(target_type, value_type)
        if result_type is None:
            self.context.diagnostics.add(
                "compound operands have no lossless common type; "
                "use an explicit cast",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        validate_assignment(
            self.context.diagnostics,
            target_name=target_name,
            target_type=target_type,
            value_type=result_type,
            node=node,
        )
        if (
            info.resolved_list_store is None and not symbol.is_mutable
        ) or not is_assignable(target_type, result_type):
            return
        flags = normalize_flags(
            node, lhs_type=target_type, rhs_type=value_type
        )
        operation = normalize_operator(
            node.op_code[0],
            result_type=result_type,
            lhs_type=target_type,
            rhs_type=value_type,
            flags=flags,
        )
        self._set_flags(node, flags)
        self._set_operator(node, operation)
        if info.resolved_list_store is None:
            self._set_assignment(node, symbol)
        self._set_type(node, target_type)
        info.resolved_aug_assignment = ResolvedAugAssignment(
            symbol, operation, ImplicitConversion(result_type, target_type)
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.UnaryOp) -> None:
        """
        title: Visit UnaryOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        expected = self._semantic(node).literal_context
        self._semantic(node).literal_context = None
        if expected is not None:
            contextualize_literal(node.operand, expected)
        self.visit(node.operand)
        operand_type = self._expr_type(node.operand)
        if isinstance(operand_type, FailedInferenceType):
            self._set_type(node, operand_type)
            return
        if not self._require_value_expression(
            node.operand,
            context=f"Unary operator '{node.op_code}'",
        ):
            self._set_type(node, None)
            return
        if node.op_code == "~" and (
            operand_type is None or integer_bounds(operand_type) is None
        ):
            self.context.diagnostics.add(
                "bitwise complement '~' requires a fixed-width integer scalar",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, FailedInferenceType())
            return
        if resolve_column_unary(cast(SemanticAnalyzerCore, self), node):
            return
        if node.op_code not in {"+", "-", "++", "--", "!", "~"}:
            self.context.diagnostics.add(
                f"unsupported unary operator '{node.op_code}'",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, FailedInferenceType())
            return
        if node.op_code in {"+", "-"} and not is_numeric_type(operand_type):
            self.context.diagnostics.add(
                "unary sign requires a numeric operand",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        if (
            node.op_code == "!"
            and operand_type is not None
            and not is_boolean_type(operand_type)
        ):
            self.context.diagnostics.add(
                "unary operator '!' requires Boolean operand",
                node=node,
            )
        if isinstance(operand_type, astx.FileType):
            self.context.diagnostics.add(
                "file operators are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        result_type = unary_result_type(node.op_code, operand_type)
        if node.op_code in {"++", "--"}:
            resolved_target = self._resolve_mutation_target(
                node.operand,
                node=node,
                action="mutate",
                invalid_message=(
                    "mutation target must be a variable or field"
                ),
            )
            if resolved_target is not None:
                target_symbol, _target_name, _target_type = resolved_target
                self._set_assignment(node, target_symbol)
        flags = normalize_flags(node, lhs_type=operand_type)
        self._set_flags(node, flags)
        self._set_operator(
            node,
            normalize_operator(
                node.op_code,
                result_type=result_type,
                lhs_type=operand_type,
                flags=flags,
            ),
        )
        self._set_type(node, result_type)
        analyze_constant_operation(node, self.context, result_type)

    @private
    def analyze_list_comparison_rhs(
        self, left: astx.AST, right: astx.AST
    ) -> None:
        """
        title: Keep a borrowed left descriptor valid while evaluating the RHS.
        parameters:
          left: Previously analyzed list value.
          right: Operand to analyze.
        """
        ownership = resource_ownership(left)
        if (
            ownership is not None
            and ownership.kind is OwnershipKind.BORROWED
            and ownership.source_symbol_id is not None
        ):
            with self.context.pin_list_store_root(
                ownership.source_symbol_id,
                evaluation="a list comparison operand",
            ):
                self.visit(right)
            return
        self.visit(right)

    @private
    def validate_comparison(
        self,
        node: astx.AST,
        plan: ResolvedOperator,
        *,
        source: SourceLocation | None = None,
    ) -> bool:
        """
        title: Validate operands under the shared comparison rules.
        parameters:
          node: Source node for diagnostics.
          plan: Normalized comparison and operand types.
          source: Location of the operator, when known.
        returns: Whether both operands can be compared.
        """
        if plan.list_equality is not None or plan.set_comparison is not None:
            return True
        operator, lhs_type, rhs_type = (
            plan.op_code,
            plan.lhs_type,
            plan.rhs_type,
        )
        lhs_storage = numeric_operand_storage(lhs_type)
        rhs_storage = numeric_operand_storage(rhs_type)
        numeric = is_numeric_type(lhs_storage) and is_numeric_type(rhs_storage)
        boolean_pair = is_boolean_type(lhs_type) and is_boolean_type(rhs_type)
        pointer_pair = isinstance(lhs_type, astx.PointerType) and same_type(
            lhs_type, rhs_type
        )
        equality_pair = operator in {"==", "!="} and (
            (is_none_type(lhs_type) and is_none_type(rhs_type))
            or (is_string_type(lhs_storage) and is_string_type(rhs_storage))
            or (
                isinstance(
                    lhs_type,
                    (
                        astx.ClassType,
                        astx.OpaqueHandleType,
                        astx.TypeDescriptorType,
                        astx.SchemaMapType,
                    ),
                )
                and same_type(lhs_type, rhs_type)
            )
        )
        if not (
            numeric
            or boolean_pair
            or pointer_pair
            or equality_pair
            or (is_temporal_type(lhs_type) and same_type(lhs_type, rhs_type))
        ):
            self.context.diagnostics.add(
                f"comparison '{operator}' does not support operands "
                f"of type {display_type_name(lhs_type)} and "
                f"{display_type_name(rhs_type)}",
                node=node,
                source=source,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return False
        if numeric and common_numeric_type(lhs_storage, rhs_storage) is None:
            self.context.diagnostics.add(
                "numeric operands have no lossless common type; use an "
                "explicit cast",
                node=node,
                source=source,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return False
        return True

    @private
    def collection_peer_uses_context(
        self,
        operand: astx.AST,
        collection_type: type[astx.ListType] | type[astx.RuntimeSetType],
    ) -> bool:
        """
        title: Identify a peer whose type can depend on the other operand.
        parameters:
          operand: Candidate peer expression.
          collection_type: Collection family of the comparison literal.
        returns: Whether the peer can use context before it is analyzed.
        """
        if collection_type is astx.ListType and isinstance(
            operand, (astx.SubscriptExpr, astx.ListIndex)
        ):
            base, _ = list_literal_projection(operand)
            return base is not None
        return (
            collection_type is astx.RuntimeSetType
            and isinstance(operand, astx.FunctionCall)
            and (binding := self.bindings.resolve(operand.fn)) is not None
            and binding.builtin_class is not None
            and binding.builtin_class.family == "set"
            and not astx.get_template_args(operand)
            and self.context.scopes.resolve(operand.fn) is None
        )

    @private
    def contextualize_comparison_collection(
        self,
        left: astx.ListExpr | astx.SetExpr,
        operators: Sequence[str],
        rights: Sequence[astx.AST],
        start: int = 0,
    ) -> int:
        """
        title: Type a run of collection literals from its typed peer.
        summary: Analyze the peer once and keep constant diagnostics subject
          to its position in the chain. Pure-literal comparisons still infer
          from the left, with a nonempty peer as context for an empty literal.
        parameters:
          left: Collection literal that has no type context yet.
          operators: Comparison spellings in source order.
          rights: Right operands corresponding to the comparison spellings.
          start: Index of its first comparison to the right.
        returns: Index of the peer already analyzed, or -1.
        """
        collection_type: type[astx.ListType] | type[astx.RuntimeSetType]
        supported: set[str] | frozenset[str]
        if isinstance(left, astx.ListExpr):
            collection_type = astx.ListType
            supported = {"==", "!="}
        else:
            collection_type = astx.RuntimeSetType
            supported = COMPARISON_OPERATORS

        peer_index = -1
        for index in range(start, len(operators)):
            if operators[index] not in supported:
                break
            operand = rights[index]
            if not isinstance(operand, type(left)):
                if left.elements and self.collection_peer_uses_context(
                    operand, collection_type
                ):
                    continue
                peer_index = index
                break
            if peer_index == -1 and not left.elements and operand.elements:
                peer_index = index
        if peer_index != -1:
            peer = rights[peer_index]
            with self.context.constant_diagnostics(peer_index == 0):
                self.visit(peer)
            target = self._expr_type(peer)
            if isinstance(target, collection_type):
                contextualize_literal(left, target)
        return peer_index

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.CompareOp) -> None:
        """
        title: Resolve each adjacent comparison in a Boolean chain.
        parameters:
          node: Comparison chain to analyze.
        """
        boolean = astx.Boolean()
        self._set_type(node, boolean)
        info = self._semantic(node)
        info.comparison_chain = ()
        if (
            not node.ops
            or len(node.ops) != len(node.comparators)
            or len(node.ops) != len(node.operator_locations)
        ):
            self.context.diagnostics.add(
                "comparison chain requires one operand per operator",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return

        analyzer = cast(SemanticAnalyzerCore, self)
        first = node.comparators[0]
        source_literal = (astx.LiteralInteger, astx.LiteralFloat)
        left_literal = isinstance(node.left, source_literal)
        visited_peer = -1
        if isinstance(node.left, (astx.ListExpr, astx.SetExpr)):
            visited_peer = self.contextualize_comparison_collection(
                node.left, node.ops, node.comparators
            )
        first_visited = left_literal and not isinstance(first, source_literal)
        if first_visited:
            if node.ops[0] in {"in", "not in"} and isinstance(
                first, astx.SetExpr
            ):
                visited_peer = self.contextualize_comparison_collection(
                    first, node.ops, node.comparators, 1
                )
            self.visit(first)
            expected = self._expr_type(
                collection_operand(analyzer, first, sets_only=True)
            )
            if node.ops[0] in {"in", "not in"}:
                expected = set_element_type(expected)
            contextualize_literal(node.left, expected)
        self.visit(node.left)
        lhs_operand = collection_operand(analyzer, node.left, sets_only=True)
        lhs_type = self._expr_type(lhs_operand)
        lhs_valid = isinstance(
            node.left, astx.LiteralNone
        ) or self._require_value_expression(
            node.left, context="Comparison chain", fallback=node
        )
        plans: list[ResolvedOperator] = []
        for index, (operator, source_operand) in enumerate(
            zip(node.ops, node.comparators)
        ):
            if index != visited_peer and (index != 0 or not first_visited):
                if operator in {"in", "not in"} and isinstance(
                    source_operand, astx.SetExpr
                ):
                    visited_peer = self.contextualize_comparison_collection(
                        source_operand, node.ops, node.comparators, index + 1
                    )
                else:
                    contextualize_literal(source_operand, lhs_type)
                # Only the first comparison is guaranteed to be evaluated.
                with self.context.constant_diagnostics(index == 0):
                    if isinstance(lhs_type, astx.RuntimeSetType):
                        analyze_set_operand(
                            cast(SemanticAnalyzerCore, self),
                            lhs_operand,
                            source_operand,
                        )
                    elif isinstance(lhs_type, astx.ListType) and operator in {
                        "==",
                        "!=",
                    }:
                        self.analyze_list_comparison_rhs(
                            lhs_operand, source_operand
                        )
                    else:
                        self.visit(source_operand)
            operand = collection_operand(
                analyzer, source_operand, sets_only=True
            )
            rhs_type = self._expr_type(operand)
            rhs_valid = isinstance(
                operand, astx.LiteralNone
            ) or self._require_value_expression(
                operand, context="Comparison chain", fallback=node
            )
            if (
                lhs_valid
                and rhs_valid
                and not isinstance(lhs_type, FailedInferenceType)
                and not isinstance(rhs_type, FailedInferenceType)
            ):
                plan = normalize_operator(
                    operator,
                    result_type=boolean,
                    lhs_type=lhs_type,
                    rhs_type=rhs_type,
                    flags=normalize_flags(
                        node, lhs_type=lhs_type, rhs_type=rhs_type
                    ),
                )
                left_key = set_element_type(lhs_type)
                right_key = set_element_type(rhs_type)
                if (
                    left_key is not None
                    and right_key is not None
                    and same_type(left_key, right_key)
                    and operator in COMPARISONS
                ):
                    plan = replace(
                        plan,
                        set_comparison=set_comparison(
                            operator, left_key, lhs_operand, operand
                        ),
                    )
                if operator in {"in", "not in"}:
                    membership = resolve_set_membership(
                        cast(SemanticAnalyzerCore, self),
                        node,
                        operator,
                        lhs_operand,
                        operand,
                    )
                    if membership is not None:
                        plans.append(replace(plan, set_comparison=membership))
                elif self.validate_comparison(
                    node,
                    plan,
                    source=source_location_from_loc(
                        node.operator_locations[index]
                    ),
                ):
                    plans.append(plan)
            lhs_operand = operand
            lhs_type = rhs_type
            lhs_valid = rhs_valid
        if len(plans) == len(node.ops):
            info.comparison_chain = tuple(plans)

    @private
    def analyze_integer_shift(
        self, node: astx.BinaryOp, expected: astx.DataType | None
    ) -> None:
        """
        title: Resolve an integer shift with independent operand types.
        parameters:
          node: Integer shift expression.
          expected: Context for an untyped left operand.
        """
        contextualize_literal(node.lhs, expected)
        self.visit(node.lhs)
        self.visit(node.rhs)
        lhs_type = self._expr_type(node.lhs)
        rhs_type = self._expr_type(node.rhs)
        self._set_operator(node, None)
        if isinstance(lhs_type, FailedInferenceType) or isinstance(
            rhs_type, FailedInferenceType
        ):
            self._set_type(node, FailedInferenceType())
            return
        if (
            lhs_type is None
            or rhs_type is None
            or integer_bounds(lhs_type) is None
            or integer_bounds(rhs_type) is None
            or node.mode is not astx.NumericMode.CHECKED
        ):
            self.context.diagnostics.add(
                f"shift '{node.op_code}' requires fixed-width integer scalars "
                "in checked mode",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, FailedInferenceType())
            return
        flags = normalize_flags(node, lhs_type=lhs_type)
        self._set_flags(node, flags)
        self._set_type(node, lhs_type)
        self._set_operator(
            node,
            ResolvedOperator(
                node.op_code,
                lhs_type=lhs_type,
                rhs_type=rhs_type,
                result_type=lhs_type,
                computation_type=lhs_type,
                flags=flags,
            ),
        )
        self._semantic(node).extras[SPECIALIZED_BINARY_OP_EXTRA] = (
            specialize_binary_op(node)
        )
        analyze_constant_operation(node, self.context, lhs_type)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BinaryOp) -> None:
        """
        title: Visit BinaryOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        self._semantic(node).resource_ownership = None
        self._semantic(node).resolved_set_operation = None
        self._semantic(node).resolved_resource_store = None
        self._semantic(node).resolved_list_store = None
        self._semantic(node).lifecycle_field_store = False
        expected = self._semantic(node).literal_context
        self._semantic(node).literal_context = None
        if node.op_code in {"<<", ">>"}:
            self.analyze_integer_shift(node, expected)
            return
        if (
            node.op_code == "="
            and isinstance(node.lhs, (astx.ListIndex, astx.SubscriptExpr))
            and resolve_list_store(cast(SemanticAnalyzerCore, self), node)
        ):
            specialized = specialize_binary_op(node)
            if specialized is not node:
                setattr(specialized, "semantic", self._semantic(node))
            self._semantic(node).extras[SPECIALIZED_BINARY_OP_EXTRA] = (
                specialized
            )
            return
        if expected is not None:
            contextualize_literal(node.lhs, expected)
            contextualize_literal(node.rhs, expected)
        source_literal = (astx.LiteralInteger, astx.LiteralFloat)
        rhs_visited = False
        if (
            expected is None
            and node.op_code in COMPARISON_OPERATORS
            and isinstance(node.lhs, (astx.ListExpr, astx.SetExpr))
        ):
            rhs_visited = (
                self.contextualize_comparison_collection(
                    node.lhs, (node.op_code,), (node.rhs,)
                )
                == 0
            )
        elif isinstance(node.lhs, source_literal) and not isinstance(
            node.rhs, source_literal
        ):
            self.visit(node.rhs)
            rhs_visited = True
            if expected is None:
                target = self._expr_type(node.rhs)
                if node.op_code in {"in", "not in"}:
                    target = set_element_type(target)
                contextualize_literal(node.lhs, target)
        explicit = (
            astx.get_template_args(node)
            if node.mode is astx.NumericMode.WRAPPING
            else None
        )
        if explicit is not None and len(explicit) == 1:
            contextualize_literal(node.lhs, explicit[0])
            contextualize_literal(node.rhs, explicit[0])
        if node.op_code == "=" and isinstance(
            node.lhs, (astx.FieldAccess, astx.BaseFieldAccess)
        ):
            with self.context.list_field_use(node.lhs):
                self.visit(node.lhs)
        else:
            self.visit(node.lhs)
        if node.op_code == "=" and isinstance(
            node.lhs, (astx.SubscriptExpr, astx.FieldAccess)
        ):
            access = self._semantic(node.lhs).normalized_collection
            if (
                isinstance(access, astx.FieldAccess)
                and access.value is node.lhs.value
            ):
                node.lhs = access
            elif (
                isinstance(access, astx.FieldAccess)
                and isinstance(access.value, astx.MethodCall)
                and access.value.method_name == "__columns__"
            ) or (
                isinstance(access, astx.MethodCall)
                and access.method_name in {"__project__", "__slice__"}
            ):
                self.context.diagnostics.add(
                    "cannot assign to a column selection",
                    node=node.lhs,
                    code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
                )
                return
        target = self._expr_type(node.lhs)
        if (
            not rhs_visited
            and expected is None
            and not isinstance(node.lhs, source_literal)
        ):
            contextualize_literal(node.rhs, target)
        if (
            node.op_code == "="
            and isinstance(target, astx.NullableType)
            and isinstance(node.rhs, astx.LiteralNone)
        ):
            node.rhs = astx.Cast(node.rhs, target)
            node.rhs.loc = node.rhs.value.loc
        if not rhs_visited:
            with self.context.constant_diagnostics(
                node.op_code not in {"&&", "and", "||", "or"}
                or (
                    isinstance(node.lhs, astx.LiteralBoolean)
                    and node.lhs.value == (node.op_code in {"&&", "and"})
                )
            ):
                if (
                    isinstance(target, astx.RuntimeSetType)
                    and node.op_code != "="
                ):
                    analyze_set_operand(
                        cast(SemanticAnalyzerCore, self), node.lhs, node.rhs
                    )
                elif isinstance(target, astx.ListType) and node.op_code in {
                    "==",
                    "!=",
                }:
                    self.analyze_list_comparison_rhs(node.lhs, node.rhs)
                else:
                    self.visit(node.rhs)
        lhs_type = self._expr_type(node.lhs)
        rhs_type = self._expr_type(node.rhs)
        if isinstance(lhs_type, FailedInferenceType) or isinstance(
            rhs_type, FailedInferenceType
        ):
            self._set_type(node, FailedInferenceType())
            self._set_operator(node, None)
            return
        if (
            isinstance(lhs_type, astx.FileType)
            or isinstance(rhs_type, astx.FileType)
        ) and not (
            node.op_code == "=" and isinstance(node.lhs, astx.FieldAccess)
        ):
            self.context.diagnostics.add(
                "file operators and reassignment are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if (
            node.op_code == "="
            and isinstance(node.lhs, (astx.SubscriptExpr, astx.FieldAccess))
            and self._semantic(node.lhs).metadata_query
        ):
            self.context.diagnostics.add(
                "schema metadata is read-only", node=node.lhs
            )
            return
        if (
            node.op_code == "="
            and isinstance(node.lhs, astx.SubscriptExpr)
            and isinstance(self._expr_type(node.lhs.value), astx.SeriesType)
        ):
            if (
                self._resolve_mutation_target(
                    node.lhs.value,
                    node=node,
                    action="update",
                    invalid_message=(
                        "Series updates require a mutable variable or field"
                    ),
                )
                is None
            ):
                return
        if node.mode is astx.NumericMode.WRAPPING:
            chosen = (
                explicit[0]
                if explicit is not None and len(explicit) == 1
                else lhs_type
            )
            valid = (
                node.op_code in {"+", "-", "*"}
                and chosen is not None
                and integer_bounds(chosen) is not None
                and lhs_type is not None
                and integer_bounds(lhs_type) is not None
                and rhs_type is not None
                and integer_bounds(rhs_type) is not None
                and (explicit is None or len(explicit) == 1)
                and (
                    same_type(lhs_type, rhs_type)
                    if explicit is None
                    else is_assignable(chosen, lhs_type)
                    and is_assignable(chosen, rhs_type)
                )
            )
            if not valid:
                self.context.diagnostics.add(
                    "wrapping arithmetic requires one concrete integer type; "
                    "use "
                    "an explicit lossless specialization",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            assert chosen is not None
            flags = normalize_flags(node, lhs_type=chosen, rhs_type=chosen)
            plan = normalize_operator(
                node.op_code,
                result_type=chosen,
                lhs_type=lhs_type,
                rhs_type=rhs_type,
                flags=flags,
                mode=node.mode,
            )

            plan = replace(
                plan,
                computation_type=chosen,
                lhs_conversion=ImplicitConversion(lhs_type, chosen),
                rhs_conversion=ImplicitConversion(rhs_type, chosen),
            )
            self._set_flags(node, flags)
            self._set_operator(node, plan)
            self._set_type(node, chosen)
            analyze_constant_operation(node, self.context, chosen)
            return
        if (
            node.op_code in {"in", "not in"}
            or isinstance(lhs_type, astx.RuntimeSetType)
            or isinstance(rhs_type, astx.RuntimeSetType)
            or (
                node.op_code
                in {"|", "&", "-", "^", "==", "!=", "<", "<=", ">", ">="}
                and isinstance(lhs_type, astx.ClassType)
            )
        ) and resolve_set_binary(cast(SemanticAnalyzerCore, self), node):
            return
        if node.op_code == "%" and not (
            is_numeric_type(lhs_type) and is_numeric_type(rhs_type)
        ):
            self.context.diagnostics.add(
                "remainder '%' requires non-nullable numeric scalars; "
                "collection and vector remainder is unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, None)
            return
        if node.op_code in {"&", "|", "^"} and not (
            (
                lhs_type is not None
                and rhs_type is not None
                and integer_bounds(lhs_type) is not None
                and integer_bounds(rhs_type) is not None
            )
            or (
                isinstance(lhs_type, astx.SetType)
                and isinstance(rhs_type, astx.SetType)
            )
        ):
            self.context.diagnostics.add(
                f"bitwise operator '{node.op_code}' requires fixed-width "
                "integer scalars",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, None)
            return
        if resolve_column_binary(cast(SemanticAnalyzerCore, self), node):
            return
        flags = normalize_flags(node, lhs_type=lhs_type, rhs_type=rhs_type)
        self._set_flags(node, flags)
        specialized = specialize_binary_op(node)
        if specialized is not node:
            setattr(specialized, "semantic", self._semantic(node))
        self._semantic(node).extras[SPECIALIZED_BINARY_OP_EXTRA] = specialized

        if node.op_code == "=":
            resolved_target = self._resolve_mutation_target(
                node.lhs,
                node=node,
                action="assign to",
                invalid_message=(
                    "assignment target must be a variable or field"
                ),
            )
            if resolved_target is None:
                return
            assignment_symbol, target_name, target_type = resolved_target
            managed_store = resolve_arrow_store(
                cast(SemanticAnalyzerCore, self), node, assignment_symbol
            ) or resolve_store(
                cast(SemanticAnalyzerCore, self), node, assignment_symbol
            )
            if self._require_value_expression(
                node.rhs,
                context=f"Assignment to '{target_name}'",
            ):
                validate_assignment(
                    self.context.diagnostics,
                    target_name=target_name,
                    target_type=target_type,
                    value_type=rhs_type,
                    node=node,
                )
            self._set_assignment(node, assignment_symbol)
            if isinstance(node.lhs, astx.Identifier):
                self._set_symbol(node.lhs, assignment_symbol)
            self._set_type(node, target_type)
            self._set_operator(
                node,
                normalize_operator(
                    node.op_code,
                    result_type=target_type,
                    lhs_type=target_type,
                    rhs_type=rhs_type,
                    flags=flags,
                ),
            )
            if managed_store:
                return
            self._resolve_list_assignment_ownership(
                node,
                node.rhs,
                assignment_symbol,
                target_name=target_name,
                target_type=target_type,
                is_local=isinstance(node.lhs, astx.Identifier),
            )
            self._resolve_string_assignment_ownership(
                node,
                node.rhs,
                assignment_symbol,
                target_name=target_name,
                target_type=target_type,
                is_local=isinstance(node.lhs, astx.Identifier),
            )
            return

        is_comparison = node.op_code in COMPARISON_OPERATORS
        context = f"Operator '{node.op_code}'"
        if not (
            (
                (is_comparison and isinstance(node.lhs, astx.LiteralNone))
                or self._require_value_expression(
                    node.lhs, context=context, fallback=node
                )
            )
            and (
                (is_comparison and isinstance(node.rhs, astx.LiteralNone))
                or self._require_value_expression(
                    node.rhs, context=context, fallback=node
                )
            )
        ):
            self._set_type(node, None)
            self._set_operator(
                node,
                normalize_operator(
                    node.op_code,
                    result_type=None,
                    lhs_type=lhs_type,
                    rhs_type=rhs_type,
                    flags=flags,
                ),
            )
            return

        if flags.fma and flags.fma_rhs is None:
            self.context.diagnostics.add(
                "FMA requires a third operand (fma_rhs)",
                node=node,
            )
        if flags.fma and flags.fma_rhs is not None:
            self.visit(flags.fma_rhs)

        if (
            node.op_code in {"&&", "and", "||", "or"}
            and lhs_type is not None
            and rhs_type is not None
            and not (is_boolean_type(lhs_type) and is_boolean_type(rhs_type))
        ):
            self.context.diagnostics.add(
                f"logical operator '{node.op_code}' requires Boolean operands",
                node=node,
            )

        if node.op_code in {"+", "-", "*", "/", "%"} and not (
            (is_numeric_type(lhs_type) and is_numeric_type(rhs_type))
            or (
                node.op_code == "+"
                and is_string_type(lhs_type)
                and is_string_type(rhs_type)
            )
        ):
            self.context.diagnostics.add(
                f"Invalid operator '{node.op_code}' for operand types",
                node=node,
            )

        result_type = binary_result_type(node.op_code, lhs_type, rhs_type)
        operation = normalize_operator(
            node.op_code,
            result_type=result_type,
            lhs_type=lhs_type,
            rhs_type=rhs_type,
            flags=flags,
        )
        if is_comparison:
            # Keep the Boolean result for error recovery in enclosing contexts.
            self._set_type(node, result_type)
            self._set_operator(node, None)
            if not self.validate_comparison(node, operation):
                return
        elif (
            is_numeric_type(lhs_type)
            and is_numeric_type(rhs_type)
            and common_numeric_type(lhs_type, rhs_type) is None
        ):
            self.context.diagnostics.add(
                "numeric operands have no lossless common type; use an "
                "explicit cast",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        self._set_type(node, result_type)
        analyze_constant_operation(node, self.context, result_type)
        self._set_operator(node, operation)
        if node.op_code == "+" and is_string_type(result_type):
            self._set_resource_ownership(
                node,
                string_resource_ownership(OwnershipKind.OWNED),
            )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.Cast) -> None:
        """
        title: Visit Cast nodes.
        parameters:
          node: Syntax node to process.
        """
        self._semantic(node).resource_ownership = None
        self._semantic(node).checked_class_unwrap = False
        self._semantic(node).temporal_storage_cast = False
        if node.mode is astx.NumericMode.CHECKED and not (
            isinstance(node.value, astx.LiteralInteger)
            and is_float_type(
                node.target_type.value_type
                if isinstance(node.target_type, astx.NullableType)
                else node.target_type
            )
        ):
            contextualize_literal(node.value, node.target_type)
        self.visit(node.value)
        source = self._expr_type(node.value)
        target = node.target_type
        if isinstance(source, FailedInferenceType):
            self._set_type(node, source)
            return
        if isinstance(source, astx.Bytes) or isinstance(target, astx.Bytes):
            self.context.diagnostics.add(
                "bytes casts are unsupported; "
                "use bytes(input) for a checked copy",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, target)
            return
        source_scalar = (
            source.value_type
            if isinstance(source, astx.NullableType)
            else source
        )
        target_scalar = (
            target.value_type
            if isinstance(target, astx.NullableType)
            else target
        )
        if isinstance(source_scalar, astx.UnionType):
            source_scalar = union_storage_type(source_scalar)
        if isinstance(target_scalar, astx.UnionType):
            target_scalar = union_storage_type(target_scalar)
        if target_scalar is None:
            self.context.diagnostics.add(
                "union has no lossless scalar storage",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        self._semantic(node).numeric_mode = node.mode
        if source_scalar is not None:
            self._semantic(
                node
            ).numeric_conversion = classify_numeric_conversion(
                source_scalar, target_scalar
            )
        if (
            is_numeric_type(source_scalar)
            and is_numeric_type(target_scalar)
            and self._semantic(node).numeric_conversion is None
        ):
            self.context.diagnostics.add(
                "unsupported numeric conversion domain",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        analyze_constant_cast(node, self.context)
        if node.mode is astx.NumericMode.WRAPPING and (
            source_scalar is None
            or integer_bounds(source_scalar) is None
            or integer_bounds(target_scalar) is None
        ):
            self.context.diagnostics.add(
                "wrapping_cast requires integer source and destination types",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        if isinstance(
            node.target_type, (astx.NullableType, astx.WeakClassType)
        ) and isinstance(node.value, astx.LiteralNone):
            self._resolve_declared_type(node.target_type, node=node)
            self._set_type(node, node.target_type)
            return
        if not self._require_value_expression(
            node.value,
            context="Cast",
        ):
            self._set_type(node, cast(astx.DataType | None, node.target_type))
            return
        self._resolve_declared_type(node.target_type, node=node)
        if resolve_arrow_cast(cast(SemanticAnalyzerCore, self), node):
            return
        if reject_native_file_cast(cast(SemanticAnalyzerCore, self), node):
            return
        source_type = self._expr_type(node.value)
        target_type = cast(astx.DataType | None, node.target_type)
        if isinstance(source_type, Temporal) or isinstance(
            target_type, Temporal
        ):
            module = (
                self.session.modules.get(self._current_module_key())
                if self.session is not None
                else None
            )
            if (
                module is not None
                and module.temporal_storage_casts
                and (
                    matches_temporal_storage(source_type, target_type)
                    or matches_temporal_storage(target_type, source_type)
                )
            ):
                self._semantic(node).temporal_storage_cast = True
                self._set_type(node, target_type)
                return
        validate_cast(
            self.context.diagnostics,
            source_type=source_type,
            target_type=target_type,
            node=node,
        )
        self._set_type(node, target_type)
        class_kind = class_resource_kind(target_type)
        if class_kind is not None:
            self._semantic(node).checked_class_unwrap = (
                isinstance(target_type, astx.ClassType)
                and nullable_class_type(source_type) is not None
            )
            self._set_resource_ownership(
                node,
                class_ownership(OwnershipKind.BORROWED, resource=class_kind),
            )
        if isinstance(target_type, astx.DataFrameType | astx.SeriesType):
            self._set_resource_ownership(
                node, arrow_ownership(target_type, OwnershipKind.BORROWED)
            )
        if not is_string_type(target_type):
            return
        source_ownership = resource_ownership(node.value)
        if is_string_type(source_type):
            if source_ownership is None:
                self.context.diagnostics.add(
                    "string cast source is missing ownership metadata",
                    node=node.value,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return
            if source_ownership.kind is OwnershipKind.OWNED:
                self.context.diagnostics.add(
                    "identity casts of owned strings are not supported; "
                    "remove the redundant cast to preserve the owner",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            self._set_resource_ownership(node, source_ownership)
            return
        self._set_resource_ownership(
            node,
            string_resource_ownership(OwnershipKind.OWNED),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.IsInstanceExpr) -> None:
        """
        title: Visit IsInstanceExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        self.visit(node.value)
        self._resolve_declared_type(node.target_type, node=node)
        if not self._require_value_expression(
            node.value,
            context="IsInstanceExpr",
        ):
            self._set_type(node, astx.Boolean())
            setattr(node, "static_result", False)
            return
        value_type = self._expr_type(node.value)
        static_result = is_type_member(node.target_type, value_type)
        setattr(node, "static_result", static_result)
        self._set_type(node, astx.Boolean())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.PrintExpr) -> None:
        """
        title: Visit PrintExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        diagnostics = self.context.diagnostics
        checkpoint = diagnostics.checkpoint()
        self.visit(node.message)
        self._set_type(node, astx.Int32())
        if diagnostics.has_errors_since(checkpoint):
            return
        if isinstance(node.message, astx.LiteralNone):
            return
        if not self._require_value_expression(
            node.message,
            context="PrintExpr",
            fallback=node,
        ):
            return
        message_type = self._expr_type(node.message)
        if not (
            is_string_type(message_type)
            or is_integer_type(message_type)
            or is_float_type(message_type)
            or is_boolean_type(message_type)
        ):
            diagnostics.add(
                "unsupported PrintExpr message type "
                f"{display_type_name(message_type)}",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.TypeOfExpr) -> None:
        """
        title: Visit TypeOfExpr nodes.
        parameters:
          node: Syntax node to process.
        """
        self.visit(node.value)
        if not self._require_value_expression(
            node.value,
            context="TypeOfExpr",
        ):
            self._set_type(node, astx.String())
            self._set_resource_ownership(
                node,
                string_resource_ownership(OwnershipKind.STATIC),
            )
            return
        self._set_type(node, astx.String())
        self._set_resource_ownership(
            node,
            string_resource_ownership(OwnershipKind.STATIC),
        )
