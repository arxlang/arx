"""
title: Class ownership, constructor binding, and bounded lifecycle validity.
attributes:
  INITIALIZER_HOOK: Initializer hook.
  FINALIZER_HOOK: Finalizer hook.
  CONTEXT_ENTER_HOOK: Context enter hook.
  CONTEXT_EXIT_HOOK: Context exit hook.
  COPY_HOOK: Class copy protocol hook.
  ITER_HOOK: Iterator acquisition hook.
  NEXT_HOOK: Iterator advancement hook.
  CLASS_HOOKS: Class hooks.
  LIFECYCLE_HOOKS: Lifecycle hooks.
  DUNDER_MIN_LENGTH: Dunder min length.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final, cast

import astx

from public import private

from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import (
    ClassLifecyclePhase,
    OwnershipEscapeKind,
    OwnershipKind,
    OwnershipTransferKind,
    ParameterPassingKind,
    ResourceKind,
    ResourceOwnership,
    SemanticClass,
    SemanticClassInitialization,
    SemanticInfo,
    SemanticSymbol,
)
from irx.analysis.types import (
    CLASS_RESOURCES,
    class_resource_kind,
    is_assignable,
    is_string_type,
    nullable_class_type,
    same_type,
)
from irx.builtins.collections.list import (
    list_element_type,
    list_supports_owned_element,
)
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
@dataclass(frozen=True)
class ClassHookSpec:
    """
    title: One language-defined class protocol, not a private method.
    attributes:
      name: Name identifying this declaration.
      accepts_parameters: Whether to use accepts parameters.
      is_lifecycle: Whether is lifecycle.
    """

    name: str
    accepts_parameters: bool
    is_lifecycle: bool = True

    def __init__(
        self,
        name: str,
        accepts_parameters: bool,
        is_lifecycle: bool = True,
    ) -> None:
        """
        title: Validate hook specification inputs before freezing them.
        parameters:
          name: Name identifying the declaration or operation.
          accepts_parameters: Whether to use accepts parameters.
          is_lifecycle: Whether is lifecycle.
        """
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "accepts_parameters", accepts_parameters)
        object.__setattr__(self, "is_lifecycle", is_lifecycle)


INITIALIZER_HOOK: Final = ClassHookSpec("__init__", accepts_parameters=True)
FINALIZER_HOOK: Final = ClassHookSpec("__del__", accepts_parameters=False)
CONTEXT_ENTER_HOOK: Final = ClassHookSpec(
    "__enter__", accepts_parameters=True, is_lifecycle=False
)
CONTEXT_EXIT_HOOK: Final = ClassHookSpec(
    "__exit__", accepts_parameters=True, is_lifecycle=False
)
COPY_HOOK: Final = ClassHookSpec(
    "__copy__", accepts_parameters=False, is_lifecycle=False
)
ITER_HOOK: Final = ClassHookSpec(
    "__iter__", accepts_parameters=False, is_lifecycle=False
)
NEXT_HOOK: Final = ClassHookSpec(
    "__next__", accepts_parameters=False, is_lifecycle=False
)
CLASS_HOOKS: Final[Mapping[str, ClassHookSpec]] = MappingProxyType(
    {
        hook.name: hook
        for hook in (
            INITIALIZER_HOOK,
            FINALIZER_HOOK,
            CONTEXT_ENTER_HOOK,
            CONTEXT_EXIT_HOOK,
            COPY_HOOK,
            ITER_HOOK,
            NEXT_HOOK,
            ClassHookSpec("__columns__", False, is_lifecycle=False),
            ClassHookSpec("__project__", False, is_lifecycle=False),
            ClassHookSpec("__slice__", True, is_lifecycle=False),
            ClassHookSpec("__call__", True, is_lifecycle=False),
        )
    }
)
LIFECYCLE_HOOKS: Final[Mapping[str, ClassHookSpec]] = MappingProxyType(
    {name: hook for name, hook in CLASS_HOOKS.items() if hook.is_lifecycle}
)
DUNDER_MIN_LENGTH: Final = 4


@private
@typechecked
def reject_hook_call(
    analyzer: SemanticAnalyzerCore, node: astx.AST, name: str
) -> bool:
    """
    title: Reject explicit calls to compiler-only lifecycle entry points.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      name: Name identifying the declaration or operation.
    returns: 'Result of this operation: reject explicit calls to compiler-only
      lifecycle entry points.'
    """
    if name not in LIFECYCLE_HOOKS:
        return False
    lifecycle_error(
        analyzer,
        node,
        f"lifecycle hook '{name}' cannot be called explicitly; "
        "construct with Class(...) and let ownership release the object",
    )
    return True


@private
@typechecked
def lifecycle_error(
    analyzer: SemanticAnalyzerCore, node: astx.AST, message: str
) -> None:
    """
    title: Reject an unsupported or unsafe lifecycle operation.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      message: Diagnostic or output message.
    """
    analyzer.context.diagnostics.add(
        message, node=node, code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP
    )


@private
@typechecked
def field_resource(type_: astx.DataType | None) -> ResourceKind | None:
    """
    title: Classify supported owned instance storage during analysis.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: classify supported owned instance
      storage during analysis.'
    """
    kind = class_resource_kind(type_)
    if kind is not None:
        return kind
    if isinstance(type_, astx.ListType):
        element = list_element_type(type_)
        if list_supports_owned_element(element) and not isinstance(
            element, (astx.CallableType, astx.ListType)
        ):
            return ResourceKind.LIST
    if isinstance(type_, astx.FileType):
        return ResourceKind.FILE
    if is_string_type(type_):
        return ResourceKind.STRING
    return None


@private
@typechecked
def unsupported_class_field(type_: astx.DataType) -> bool:
    """
    title: Preserve scalar unions while rejecting unmodeled field resources.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: preserve scalar unions while rejecting
      unmodeled field resources.'
    """
    if isinstance(type_, astx.UnionType):
        return any(
            field_resource(member) is not None
            or unsupported_class_field(member)
            for member in type_.members
        )
    return isinstance(
        type_,
        (
            astx.ListType,
            astx.Bytes,
            astx.TensorType,
            astx.DataFrameType,
            astx.SeriesType,
            astx.GeneratorType,
            astx.BufferOwnerType,
            astx.BufferViewType,
        ),
    )


@private
@typechecked
def contains_class(type_: astx.DataType | None) -> bool:
    """
    title: Detect class references hidden in unsupported aggregate types.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: detect class references hidden in
      unsupported aggregate types.'
    """
    if isinstance(type_, astx.CallableType):
        return False
    if class_resource_kind(type_) is not None:
        return True
    for name in (
        "element_types",
        "value_type",
        "members",
        "element_type",
        "key_type",
        "yield_type",
        "pointee_type",
        "bound",
    ):
        value = getattr(type_, name, None)
        if isinstance(value, astx.DataType) and contains_class(value):
            return True
        if isinstance(value, (tuple, list)) and any(
            isinstance(item, astx.DataType) and contains_class(item)
            for item in value
        ):
            return True
    return False


@private
@typechecked
def class_ownership(
    kind: OwnershipKind,
    *,
    symbol: str | None = None,
    transfer: OwnershipTransferKind = OwnershipTransferKind.NONE,
    escape: OwnershipEscapeKind = OwnershipEscapeKind.NONE,
    resource: ResourceKind = ResourceKind.CLASS,
) -> ResourceOwnership:
    """
    title: Describe one owned reference, not a unique object.
    parameters:
      kind: Kind of value or operation.
      symbol: Resolved symbol for the operation.
      transfer: Transfer.
      escape: Escape.
      resource: Strong or weak class resource category.
    returns: 'Result of this operation: describe one owned reference, not
      a unique object.'
    """
    return ResourceOwnership(
        resource,
        kind,
        owner_symbol_id=symbol if kind is OwnershipKind.OWNED else None,
        source_symbol_id=symbol,
        transfer_kind=transfer,
        escape_kind=escape,
    )


@private
@typechecked
def acquire_class(
    analyzer: SemanticAnalyzerCore,
    node: astx.AST,
    value: astx.AST | None,
    symbol: str | None = None,
    *,
    resource: ResourceKind = ResourceKind.CLASS,
) -> None:
    """
    title: Resolve an owned reference acquired by a binding, store, or return.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      value: Value to process.
      symbol: Resolved symbol for the operation.
      resource: Strong or weak class resource category.
    """
    ownership = resource_ownership(value)
    operation = OwnershipTransferKind.COPY
    if (
        value is not None
        and ownership is not None
        and ownership.kind is OwnershipKind.OWNED
    ):
        operation = OwnershipTransferKind.MOVE
        analyzer._set_resource_ownership(
            value, replace(ownership, transfer_kind=operation)
        )
    analyzer._set_resource_ownership(
        node,
        class_ownership(
            OwnershipKind.OWNED,
            symbol=symbol,
            transfer=operation,
            resource=resource,
        ),
    )


@private
@typechecked
def class_local(
    analyzer: SemanticAnalyzerCore,
    node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
    symbol: SemanticSymbol,
) -> None:
    """
    title: Resolve a class reference owner without changing alias semantics.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      symbol: Resolved symbol for the operation.
    """
    function = analyzer.context.current_function
    if (
        function is None
        or function.signature.metadata.get("generator") is not None
    ):
        lifecycle_error(
            analyzer,
            node,
            "owned class globals and generator locals are unsupported",
        )
        return
    kind = class_resource_kind(symbol.type_)
    assert kind is not None
    acquire_class(analyzer, node, node.value, symbol.symbol_id, resource=kind)


@private
@typechecked
def lifecycle_plan(
    class_: SemanticClass, initialization: SemanticClassInitialization
) -> SemanticClassInitialization:
    """
    title: Resolve base-first phases from canonical field storage order.
    parameters:
      class_: Class being processed.
      initialization: Initialization.
    returns: Resolved base-first phases from canonical field storage order.
    """
    owners: list[SemanticClass] = []

    def append(owner: SemanticClass) -> None:
        """
        title: Deduplicate shared ancestors in existing storage order.
        parameters:
          owner: Owner keeping the resource alive.
        """
        for base in owner.bases:
            append(base)
        if not any(
            item.qualified_name == owner.qualified_name for item in owners
        ):
            owners.append(owner)

    append(class_)
    phases = []
    for owner in owners:
        hooks = {
            member.name: member.lowered_function
            for member in owner.declared_members
            if member.name in LIFECYCLE_HOOKS
        }
        phases.append(
            ClassLifecyclePhase(
                owner.qualified_name,
                tuple(
                    item
                    for item in initialization.instance_initializers
                    if item.owner_qualified_name == owner.qualified_name
                ),
                hooks.get(INITIALIZER_HOOK.name),
                hooks.get(FINALIZER_HOOK.name),
            )
        )
    return replace(initialization, phases=tuple(phases))


@private
@typechecked
def constructor_arguments(
    analyzer: SemanticAnalyzerCore,
    node: astx.ClassConstruct | astx.FunctionCall | astx.MethodCall,
    class_: SemanticClass,
) -> tuple[
    tuple[astx.DataType, ...], tuple[int, ...], tuple[astx.DataType, ...]
]:
    """
    title: Bind constructor names while preserving supplied evaluation order.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      class_: Class being processed.
    returns: 'Result of this operation: bind constructor names while preserving
      supplied evaluation order.'
    """
    from irx.analysis.borrows import (  # noqa: PLC0415
        analyze_call_borrow_operand,
        check_call_borrows,
        validate_call_operand_mode,
    )

    assert class_.initialization is not None
    function = analyzer.context.current_function
    if (
        function is not None
        and function.signature.metadata.get("generator") is not None
    ):
        lifecycle_error(
            analyzer, node, "class construction in generators is unsupported"
        )
    if function is None:
        lifecycle_error(
            analyzer,
            node,
            "class construction requires a non-generator function",
        )
    phases = class_.initialization.phases
    initializer = phases[-1].initializer if phases else None
    params = list(initializer.prototype.args.nodes) if initializer else []
    positional = list(node.args)
    evaluations = list(positional)
    supplied: dict[str, int] = {}
    if len(positional) > len(params):
        lifecycle_error(analyzer, node, "too many constructor arguments")
    keyword_names = {
        param.keyword_label or param.name
        for param in params
        if not param.positional_only
    }
    for index, param in enumerate(params[: len(positional)]):
        if param.keyword_only:
            lifecycle_error(
                analyzer,
                positional[index],
                "keyword-only constructor argument supplied positionally",
            )
        supplied[param.keyword_label or param.name] = index
    for item in node.keywords:
        if item.name == "self" or item.name not in keyword_names:
            lifecycle_error(
                analyzer, item, f"unknown constructor argument '{item.name}'"
            )
        elif item.name in supplied:
            lifecycle_error(
                analyzer, item, f"duplicate constructor argument '{item.name}'"
            )
        supplied[item.name] = len(evaluations)
        evaluations.append(item.value)
    for param in params:
        label = param.keyword_label or param.name
        if label in supplied:
            contextualize_literal(evaluations[supplied[label]], param.type_)
    for value in evaluations:
        if isinstance(value, astx.BorrowArgument):
            analyze_call_borrow_operand(analyzer, value)
        else:
            analyzer.visit(value)
    indices: list[int] = []
    for param in params:
        label = param.keyword_label or param.name
        if label not in supplied:
            if isinstance(param.default, astx.Undefined):
                lifecycle_error(
                    analyzer,
                    node,
                    f"missing constructor argument '{label}'",
                )
                continue
            supplied[label] = len(evaluations)
            evaluations.append(cast(astx.DataType, param.default))
            contextualize_literal(param.default, param.type_)
            analyzer.visit(param.default)
        index = supplied[label]
        indices.append(index)
        operand = evaluations[index]
        passing = ParameterPassingKind.from_access(param.borrow_access)
        validate_call_operand_mode(
            analyzer.context.diagnostics,
            operand,
            passing,
            label=f"constructor argument '{label}'",
        )
        actual = analyzer._expr_type(operand)
        compatible = (
            is_assignable(param.type_, actual)
            if passing is ParameterPassingKind.BY_VALUE
            else same_type(param.type_, actual)
        )
        if not compatible:
            lifecycle_error(
                analyzer,
                operand,
                f"constructor argument '{label}' has incompatible type",
            )
    check_call_borrows(analyzer.context.diagnostics, tuple(evaluations))
    for phase in phases[:-1]:
        if phase.initializer and any(
            isinstance(arg.default, astx.Undefined)
            for arg in phase.initializer.prototype.args.nodes
        ):
            lifecycle_error(
                analyzer,
                node,
                "base constructor requires explicit arguments; "
                "forwarding is unsupported",
            )
    return (
        tuple(evaluations),
        tuple(indices),
        tuple(param.type_ for param in params),
    )


@private
@typechecked
def lifecycle_children(node: astx.AST) -> Iterator[astx.AST]:
    """
    title: Traverse source children without semantic/parent backreferences.
    parameters:
      node: Syntax node to process.
    returns: 'Result of this operation: traverse source children without
      semantic/parent backreferences.'
    """
    for name, value in vars(node).items():
        if name in {"semantic", "parent", "type_", "loc"}:
            continue
        if isinstance(value, astx.AST):
            yield value
        elif isinstance(value, (tuple, list)):
            for item in value:
                if isinstance(item, astx.AST):
                    yield item


@private
@typechecked
def validate_hook(
    analyzer: SemanticAnalyzerCore,
    declaration: astx.FunctionDef,
    owner: SemanticClass,
) -> None:
    """
    title: Check reserved method names and lifecycle restrictions.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      declaration: Declaration being processed.
      owner: Class declaring the method.
    """
    hook = CLASS_HOOKS.get(declaration.name)
    if hook is None:
        if (
            len(declaration.name) >= DUNDER_MIN_LENGTH
            and declaration.name.startswith("__")
            and declaration.name.endswith("__")
        ):
            analyzer.context.diagnostics.add(
                f"unsupported class hook '{declaration.name}'; "
                "dunder method names are reserved for language protocols; "
                f"supported hooks: {', '.join(CLASS_HOOKS)}",
                node=declaration,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
        return
    # A call hook is an instance protocol, not a lifecycle entry point.
    if hook.name == "__call__" and getattr(
        declaration.prototype, "is_static", False
    ):
        analyzer.context.diagnostics.add(
            "__call__ requires an instance method",
            node=declaration,
            code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
        )
    # Each ordinary protocol validates its own signature.
    if not hook.is_lifecycle:
        return
    prototype = declaration.prototype
    if (
        getattr(prototype, "is_static", False)
        or getattr(prototype, "is_abstract", False)
        or getattr(prototype, "is_extern", False)
        or astx.is_template_node(prototype)
        or not isinstance(prototype.return_type, astx.NoneType)
        or (not hook.accepts_parameters and prototype.args.nodes)
    ):
        lifecycle_error(
            analyzer,
            declaration,
            f"invalid lifecycle hook signature for '{hook.name}'",
        )
    for arg in prototype.args.nodes:
        if not isinstance(arg.default, astx.Undefined) and not isinstance(
            arg.default, (astx.Literal, astx.UnaryOp)
        ):
            lifecycle_error(
                analyzer, arg, "constructor defaults must be literals"
            )

    resolver = analyzer.context.annotations
    fields = (
        resolver.record_fields.get((owner.module_key, owner.name), frozenset())
        if resolver
        else frozenset()
    )

    def inspect(node: astx.AST, parent: astx.AST | None = None) -> None:
        """
        title: Allow the receiver only as the base of a field access.
        parameters:
          node: Syntax node to process.
          parent: Parent node or enclosing scope.
        """
        if isinstance(node, astx.Identifier) and node.name == "self":
            if not (
                (isinstance(parent, astx.FieldAccess) and parent.value is node)
                or (
                    isinstance(parent, astx.SubscriptExpr)
                    and parent.value is node
                    and isinstance(parent.index, astx.LiteralString)
                    and parent.index.value in fields
                )
                # Method lookup later distinguishes native descriptor access
                # from dispatch on a partially constructed or dying object.
                or (
                    isinstance(parent, astx.MethodCall)
                    and parent.receiver is node
                )
                or (
                    isinstance(parent, astx.BaseFieldAccess)
                    and parent.receiver is node
                )
            ):
                lifecycle_error(
                    analyzer,
                    node,
                    "lifecycle self cannot escape or receive method calls",
                )
        for child in lifecycle_children(node):
            inspect(child, node)

    inspect(declaration.body)


@private
@typechecked
def validate_class_graph(analyzer: SemanticAnalyzerCore) -> None:
    """
    title: Reject strong ownership cycles including assignable subtypes.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
    """
    classes = tuple(analyzer.context.classes.values())
    edges: dict[str, set[str]] = {}
    for owner in classes:
        targets: set[str] = set()
        if owner.layout is not None:
            for field in owner.layout.instance_fields:
                type_ = field.member.type_
                nullable = nullable_class_type(type_)
                if nullable is not None:
                    type_ = nullable
                if isinstance(type_, astx.ClassType):
                    for candidate in classes:
                        if any(
                            ancestor.qualified_name == type_.qualified_name
                            for ancestor in candidate.mro
                        ):
                            targets.add(candidate.qualified_name)
        edges[owner.qualified_name] = targets

    def cyclic(name: str, active: frozenset[str]) -> bool:
        """
        title: Detect a cycle without accepting subtype-hidden back edges.
        parameters:
          name: Name identifying the declaration or operation.
          active: Active.
        returns: 'Result of this operation: detect a cycle without accepting
          subtype-hidden back edges.'
        """
        if name in active:
            return True
        return any(
            cyclic(target, active | {name}) for target in edges.get(name, ())
        )

    for owner in classes:
        if cyclic(owner.qualified_name, frozenset()):
            with analyzer.context.in_module(owner.module_key):
                lifecycle_error(
                    analyzer,
                    owner.declaration,
                    "cyclic class-field ownership is unsupported "
                    "(including subtypes)",
                )


@private
@typechecked
def is_plain_function_reference(value: astx.AST | None) -> bool:
    """
    title: Prove that a callable stored in an object has no receiver edge.
    parameters:
      value: Source value being captured or stored.
    returns: Whether the expression names a free function without captures.
    """
    info = getattr(value, "semantic", None)
    return (
        isinstance(value, (astx.Identifier, astx.FieldAccess))
        and isinstance(info, SemanticInfo)
        and info.resolved_function is not None
        and info.resolved_call is None
    )


@private
@typechecked
def resolve_store(
    analyzer: SemanticAnalyzerCore, node: astx.BinaryOp, symbol: SemanticSymbol
) -> bool:
    """
    title: Resolve managed storage before ordinary assignment validation.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      symbol: Resolved symbol for the operation.
    returns: Resolved managed storage before ordinary assignment validation.
    """
    analyzer._semantic(node).resolved_resource_store = None
    analyzer._semantic(node).lifecycle_field_store = False
    target_type = analyzer._expr_type(node.lhs)
    kind = field_resource(target_type)
    info = analyzer._semantic(node.lhs)
    field = (
        info.resolved_class_field_access
        or info.resolved_base_class_field_access
    )
    if kind is ResourceKind.LIST:
        # Named moves and fresh transfers share the list assignment plan.
        return False
    if field is not None and kind is not None:
        if kind is ResourceKind.CALLABLE and not is_plain_function_reference(
            node.rhs
        ):
            lifecycle_error(
                analyzer,
                node.rhs,
                "storing a captured callable in a class field can create "
                "an ownership cycle",
            )
            return True
        analyzer._semantic(node).lifecycle_field_store = True
        value_info = resource_ownership(node.rhs)
        operation = OwnershipTransferKind.COPY
        if value_info and value_info.kind is OwnershipKind.OWNED:
            operation = OwnershipTransferKind.MOVE
            analyzer._set_resource_ownership(
                node.rhs, replace(value_info, transfer_kind=operation)
            )
        if kind is ResourceKind.FILE:
            function = analyzer.context.current_function
            if (
                function is None
                or not function.signature.metadata.get("is_class_initializer")
                or not isinstance(node.lhs, astx.FieldAccess)
                or not isinstance(node.lhs.value, astx.Identifier)
                or node.lhs.value.name != "self"
                or (
                    analyzer.context.current_class is not None
                    and field.member.owner_qualified_name
                    != analyzer.context.current_class.qualified_name
                )
                or analyzer._semantic(node.rhs).resolved_file_open is None
            ):
                lifecycle_error(
                    analyzer,
                    node,
                    "file fields require a fresh open in their owning "
                    f"{INITIALIZER_HOOK.name}; "
                    "replacement is unsupported",
                )
        analyzer._set_resource_ownership(
            node,
            ResourceOwnership(
                kind, OwnershipKind.OWNED, transfer_kind=operation
            ),
        )
        analyzer._semantic(node).resolved_resource_store = resource_ownership(
            node
        )
        analyzer._set_resource_ownership(
            node,
            ResourceOwnership(
                kind,
                OwnershipKind.BORROWED,
                transfer_kind=OwnershipTransferKind.BORROW,
            ),
        )
        return True
    if kind in CLASS_RESOURCES:
        assert kind is not None
        if not isinstance(node.lhs, astx.Identifier):
            lifecycle_error(
                analyzer, node, "owning class statics are unsupported"
            )
        acquire_class(
            analyzer, node, node.rhs, symbol.symbol_id, resource=kind
        )
        analyzer._semantic(node).resolved_resource_store = resource_ownership(
            node
        )
        analyzer._set_resource_ownership(
            node, class_ownership(OwnershipKind.BORROWED, resource=kind)
        )
        return True
    return False


@private
@typechecked
def validate_file_fields(
    analyzer: SemanticAnalyzerCore, class_: SemanticClass
) -> None:
    """
    title: Prove exactly-once initialization of native file fields.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      class_: Class being processed.
    """
    from irx.analysis.builtin_file import (  # noqa: PLC0415
        is_native_file_class,
        validate_native_file_class,
    )

    if is_native_file_class(analyzer, class_):
        validate_native_file_class(analyzer, class_)
        return
    if class_.initialization is None:
        return
    phase = class_.initialization.phases[-1]
    required = {
        item.field.member.name
        for item in phase.fields
        if item.field.resource_kind is ResourceKind.FILE
    }
    initialized = {
        item.field.member.name
        for item in phase.fields
        if item.field.resource_kind is ResourceKind.FILE
        and item.value is not None
    }
    ready: set[str] = set()

    def initial_reads(node: astx.AST) -> None:
        """
        title: Reject reads of later fields during setup.
        parameters:
          node: Syntax node to process.
        """
        if (
            isinstance(node, astx.FieldAccess)
            and isinstance(node.value, astx.Identifier)
            and node.value.name == "self"
        ):
            resolution = analyzer._semantic(node).resolved_class_field_access
            if (
                resolution is not None
                and resolution.field.owner_qualified_name
                == class_.qualified_name
                and node.field_name not in ready
            ):
                lifecycle_error(
                    analyzer, node, "field read before initialization"
                )
        for child in lifecycle_children(node):
            initial_reads(child)

    for item in phase.fields:
        if (
            item.field.resource_kind is ResourceKind.FILE
            and item.value is not None
            and analyzer._semantic(item.value).resolved_file_open is None
        ):
            lifecycle_error(
                analyzer,
                item.value,
                "file fields require a fresh open initializer",
            )
        if item.value is not None:
            if (
                item.field.resource_kind is ResourceKind.CALLABLE
                and not is_plain_function_reference(item.value)
            ):
                lifecycle_error(
                    analyzer,
                    item.value,
                    "a callable field initializer requires a plain function "
                    "to prevent ownership cycles",
                )
            initial_reads(item.value)
        if (
            item.value is not None
            or item.field.resource_kind is not ResourceKind.FILE
        ):
            ready.add(item.field.member.name)
    if not required:
        return

    def field_name(node: astx.AST) -> str | None:
        """
        title: Identify this phase's direct receiver file slots.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: identify this phase''s direct
          receiver file slots.'
        """
        if (
            isinstance(node, astx.FieldAccess)
            and isinstance(node.value, astx.Identifier)
            and node.value.name == "self"
            and node.field_name in required
        ):
            return node.field_name
        return None

    def reads(node: astx.AST, state: set[str]) -> None:
        """
        title: Reject a file read before initialization.
        parameters:
          node: Syntax node to process.
          state: Current processing state.
        """
        name = field_name(node)
        if name is not None and name not in state:
            lifecycle_error(
                analyzer,
                node,
                f"file field '{name}' read before initialization",
            )
        for child in lifecycle_children(node):
            reads(child, state)

    def exits(node: astx.AST, state: set[str]) -> None:
        """
        title: Check normal constructor exits separately.
        parameters:
          node: Syntax node to process.
          state: Current processing state.
        """
        if required - state:
            lifecycle_error(
                analyzer,
                node,
                "file fields must initialize on every constructor exit",
            )

    def written_fields(node: astx.AST) -> set[str]:
        """
        title: Conservatively collect file fields published within a subtree.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: conservatively collect file
          fields published within a subtree.'
        """
        names: set[str] = set()
        if isinstance(node, astx.BinaryOp) and node.op_code == "=":
            name = field_name(node.lhs)
            if name is not None:
                names.add(name)
        for child in lifecycle_children(node):
            names.update(written_fields(child))
        return names

    def flow(node: astx.AST, state: set[str]) -> set[str] | None:
        """
        title: Merge definite initialization over supported branches.
        parameters:
          node: Syntax node to process.
          state: Current processing state.
        returns: 'Result of this operation: merge definite initialization
          over supported branches.'
        """
        if isinstance(node, astx.Block):
            for child in node.nodes:
                result = flow(child, state)
                if result is None:
                    return None
                state = result
            return state
        if isinstance(node, astx.IfStmt):
            reads(node.condition, state)
            left = flow(node.then, set(state))
            right = (
                flow(node.else_, set(state))
                if node.else_ is not None
                else set(state)
            )
            if left is None:
                return right
            if right is None:
                return left
            return left & right
        if isinstance(node, astx.ThrowStmt):
            reads(node, state)
            return None
        if isinstance(node, astx.ExceptionHandlerStmt):
            normal = flow(node.body, set(state))
            if normal is not None and node.else_body is not None:
                normal = flow(node.else_body, normal)
            alternatives = [normal] if normal is not None else []
            try_writes = written_fields(node.body)
            for handler in node.handlers:
                if written_fields(handler.body) & try_writes:
                    lifecycle_error(
                        analyzer,
                        handler,
                        "file-field replacement after partial try "
                        "is unsupported",
                    )
                result = flow(handler.body, set(state))
                if result is not None:
                    alternatives.append(result)
            if node.finally_handler is not None:
                prior_writes = set(try_writes)
                for handler in node.handlers:
                    prior_writes.update(written_fields(handler.body))
                if node.else_body is not None:
                    prior_writes.update(written_fields(node.else_body))
                if written_fields(node.finally_handler.body) & prior_writes:
                    lifecycle_error(
                        analyzer,
                        node.finally_handler,
                        "file-field replacement in finalizers is unsupported",
                    )
                # Failure can occur before the first try initializer. A
                # finalizer must not assume a field was published after it.
                final = flow(node.finally_handler.body, set(state))
                if final is None:
                    return None
                alternatives = [item | final for item in alternatives]
            if not alternatives:
                return None
            return set.intersection(*alternatives)
        if isinstance(node, astx.FunctionReturn):
            exits(node, state)
            return None
        if isinstance(node, astx.BinaryOp) and node.op_code == "=":
            name = field_name(node.lhs)
            if name is not None:
                reads(node.rhs, state)
                if name in state:
                    lifecycle_error(
                        analyzer, node, "file-field replacement is unsupported"
                    )
                return state | {name}

        def file_writes(child: astx.AST) -> bool:
            """
            title: Detect initialization hidden in loops or expressions.
            parameters:
              child: Child.
            returns: 'Result of this operation: detect initialization hidden
              in loops or expressions.'
            """
            if (
                isinstance(child, astx.BinaryOp)
                and child.op_code == "="
                and field_name(child.lhs) is not None
            ):
                return True
            return any(file_writes(item) for item in lifecycle_children(child))

        if file_writes(node):
            lifecycle_error(
                analyzer, node, "file initialization in loops is unsupported"
            )
        reads(node, state)
        return state

    if phase.initializer is None or phase.initializer.definition is None:
        exits(class_.declaration, initialized)
    else:
        remaining = flow(phase.initializer.definition.body, initialized)
        if remaining is not None:
            exits(phase.initializer.definition, remaining)
