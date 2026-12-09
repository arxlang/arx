"""
title: Correlated parameter-list capture and source-order forwarding.
"""

from __future__ import annotations

from copy import copy
from typing import cast

import astx

from public import private

from irx.analysis.call_arguments import bind_parameter_slots
from irx.analysis.resolved_nodes import SemanticFunction
from irx.diagnostics import DiagnosticBag
from irx.typecheck import typechecked


@private
@typechecked
def pack_reference(type_: astx.DataType) -> str | None:
    """
    title: Extract a local binder name from a pack parameter.
    parameters:
      type_: Written annotation on a starred value parameter.
    returns: Unqualified name when the reference can bind locally.
    """
    if (
        isinstance(type_, astx.AnnotationName)
        and not type_.module_only
        and len(type_.parts) == 1
    ):
        return type_.parts[0]
    if isinstance(type_, astx.TemplateTypeVar):
        return type_.name
    return None


@private
@typechecked
def validate_capture_binders(
    prototype: astx.FunctionPrototype, diagnostics: DiagnosticBag
) -> None:
    """
    title: Resolve signature references in their declaration scope.
    parameters:
      prototype: Declared parameter and result types.
      diagnostics: Source diagnostics.
    """
    contract = prototype.template_contract
    pairs = set()
    if contract is not None:
        for pattern in contract.alternatives:
            for group in pattern.slots:
                match group.children:
                    case (
                        astx.AnnotationSlot(
                            name=a, kind="Any", cardinality="*"
                        ),
                        astx.AnnotationSlot(
                            name=k, kind="Field", cardinality="*"
                        ),
                    ):
                        pairs.add((a, k))
    pending = [prototype.return_type, *(p.type_ for p in prototype.args)]
    seen: set[int] = set()
    while pending:
        value = pending.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        if (
            isinstance(value, astx.CallableType)
            and value.parameter_packs is not None
            and value.parameter_packs not in pairs
        ):
            diagnostics.add(
                "callable packs must come from the same declared group",
                node=value,
            )
        for key in (
            "parameter_types",
            "return_type",
            "element_types",
            "element_type",
            "members",
            "arguments",
            "value_type",
            "key_type",
        ):
            child = getattr(value, key, None)
            if isinstance(child, astx.DataType):
                pending.append(child)
            elif isinstance(child, tuple | list):
                pending.extend(
                    t for t in child if isinstance(t, astx.DataType)
                )


@private
@typechecked
def slot_contract(
    parameters: tuple[astx.Argument, ...],
) -> tuple[tuple[str, str, bool], ...]:
    """
    title: Describe slots without copying their defaults.
    parameters:
      parameters: Parameters on the originating declaration.
    returns: Ordered callable slots.
    """
    return tuple(
        (
            p.keyword_label or p.name,
            "keyword"
            if p.keyword_only
            else "positional"
            if p.positional_only
            else "either",
            isinstance(p.default, astx.Undefined),
        )
        for p in parameters
    )


@private
@typechecked
class CapturedParams(astx.AnnotationGroup):
    """
    title: One parameter list and its supplied operands.
    attributes:
      slots: Declared names, modes and requiredness.
      supplied: Supplied slots with keyword slots in declaration order.
      positional: Number of supplied positional operands.
    """

    slots: tuple[tuple[str, str, bool], ...]
    supplied: tuple[int, ...]
    positional: int

    def __init__(
        self,
        parameters: tuple[astx.Argument, ...],
        supplied: tuple[int, ...],
        positional: int,
        loc: astx.SourceLocation,
    ) -> None:
        """
        title: Bind both projections to one ordered declaration.
        parameters:
          parameters: Parameters of the callable supplying this capture.
          supplied: Original slots in source evaluation order.
          positional: Number of supplied positional operands.
          loc: Source location of the capture.
        """
        super().__init__(
            tuple(p.type_ for p in parameters),
            tuple(p.keyword_label or p.name for p in parameters),
            loc=loc,
        )
        self.slots = slot_contract(parameters)
        self.supplied = (
            *supplied[:positional],
            *sorted(supplied[positional:]),
        )
        self.positional = positional

    def projection(self, named: bool) -> astx.AnnotationGroup:
        """
        title: Expand only the arguments actually supplied in this mode.
        parameters:
          named: Whether this is the keyword projection.
        returns: A typed group for the ordinary pack-expansion machinery.
        """
        indices = (
            self.supplied[self.positional :]
            if named
            else self.supplied[: self.positional]
        )
        group = CapturedPack(
            tuple(self.arguments[i] for i in indices),
            tuple(self.labels[i] if named else None for i in indices),
            loc=self.loc,
        )
        group.capture = self
        group.entry_kind = "Field" if named else "Any"
        return group


@private
@typechecked
class CapturedPack(astx.AnnotationGroup):
    """
    title: Supplied operands from one side of a captured signature.
    attributes:
      capture: Complete callable signature shared by the two packs.
    """

    capture: CapturedParams


@private
@typechecked
def bind_capture(
    function: SemanticFunction,
    node: astx.AST,
    binder: tuple[str, str],
    source: astx.CallableType,
    origin: SemanticFunction | None,
    diagnostics: DiagnosticBag | None,
) -> CapturedParams | None:
    """
    title: Bind both projections against their original callable.
    parameters:
      function: Forwarding template.
      node: Application supplying the callable and its operands.
      binder: Parameter list supplied by this target.
      source: Static type of the operand.
      origin: Named declaration when available.
      diagnostics: Diagnostic destination during non-speculative matching.
    returns: Parameter slots and supplied operands.
    """
    formals = tuple(function.prototype.args)
    prefix = tuple(p for p in formals if p.pack is None)
    if source.parameter_types is None:
        if diagnostics is not None:
            diagnostics.add(
                "cannot capture an unspecified callable parameter list",
                node=node,
            )
        return None
    parameters = (
        tuple(origin.prototype.args) if origin else source.binding_parameters()
    )
    projected = any(
        p.pack is not None and pack_reference(p.type_) in binder
        for p in formals
    )
    if projected and any(
        not p.positional_only
        and (p.keyword_label or p.name) in {q.name for q in prefix}
        for p in parameters
    ):
        if diagnostics is not None:
            diagnostics.add(
                "captured parameter collides with an adapter parameter",
                node=node,
            )
        return None
    args = tuple(getattr(node, "args", ()))
    keywords = tuple(getattr(node, "keywords", ()))
    prefix_names = {p.name for p in prefix}
    tail = astx.FunctionCall(
        function.name,
        args[len(prefix) :],
        loc=node.loc,
        keywords=tuple(k for k in keywords if k.name not in prefix_names),
    )
    slots = (
        bind_parameter_slots(
            parameters, function.name, False, tail, diagnostics
        )
        if projected
        else ()
    )
    if slots is None:
        return None
    return CapturedParams(
        parameters, slots, len(tuple(tail.args)) if projected else 0, node.loc
    )


@private
@typechecked
def clone_default(value: object, earlier: dict[str, str]) -> object:
    """
    title: Clone default syntax and rename references to earlier parameters.
    parameters:
      value: Original declaration syntax.
      earlier: Effective ABI names visible at this default.
    returns: Fresh syntax without prior analysis state.
    """
    if isinstance(value, tuple):
        return tuple(clone_default(v, earlier) for v in value)
    if isinstance(value, list):
        return [clone_default(v, earlier) for v in value]
    if not isinstance(value, astx.AST):
        return value
    result = copy(value)
    for name, item in vars(value).items():
        if name in {"semantic", "irx_owner_module"}:
            delattr(result, name)
        elif name == "parent":
            result.parent = None
        elif isinstance(item, (astx.AST, tuple, list)):
            setattr(result, name, clone_default(item, earlier))
    if isinstance(result, astx.Identifier):
        result.name = earlier.get(result.name, result.name)
    elif isinstance(result, astx.FunctionCall):
        result.fn = earlier.get(result.fn, result.fn)
    return result


@private
@typechecked
def default_adapter_definitions(
    function: SemanticFunction,
) -> tuple[astx.FunctionDef, ...]:
    """
    title: Supply omitted arguments in declaration order.
    summary: Each branch passes its selected value directly to the next entry.
      Borrowed inputs are never stored or overwritten. The final entry invokes
      the original declaration.
    parameters:
      function: Function whose lexical scope owns the defaults.
    returns: The presence entry followed by its remaining default stages.
    """
    params = function.prototype.args.nodes
    optional = [
        i
        for i, p in enumerate(params)
        if not isinstance(p.default, astx.Undefined)
    ]
    names = [f"$value{i}" for i in range(len(params))]
    entries = [
        f"{function.name}$defaults"
        if pos == 0
        else f"{function.name}$defaults{index}"
        for pos, index in enumerate(optional)
    ]
    definitions = []
    for pos, index in enumerate(optional):
        flags = [f"$present{i}" for i in optional[pos:]]
        args = astx.Arguments(
            *(
                astx.Argument(n, p.type_, loc=p.loc)
                for n, p in zip(names, params, strict=True)
            ),
            *(astx.Argument(flag, astx.Boolean()) for flag in flags),
        )
        prototype = astx.FunctionPrototype(
            entries[pos],
            args,
            function.prototype.return_type,
            loc=function.prototype.loc,
        )
        supplied = astx.Block()
        omitted = astx.Block()
        final = pos + 1 == len(optional)
        for block in (supplied, omitted):
            positional: list[astx.DataType] = []
            keywords: list[astx.KeywordArgument] = []
            for i, p in enumerate(params):
                operand: astx.DataType = astx.Identifier(names[i], loc=p.loc)
                if i == index and block is omitted:
                    earlier = {
                        q.name: n
                        for q, n in zip(params[:i], names[:i], strict=True)
                    }
                    operand = cast(
                        astx.DataType, clone_default(p.default, earlier)
                    )
                if final and p.keyword_only:
                    keywords.append(
                        astx.KeywordArgument(
                            p.keyword_label or p.name, operand
                        )
                    )
                else:
                    positional.append(operand)
            positional.extend(astx.Identifier(flag) for flag in flags[1:])
            target = function.name if final else entries[pos + 1]
            call = astx.FunctionCall(
                target,
                positional,
                keywords=tuple(keywords),
                loc=function.prototype.loc,
            )
            block.append(
                call
                if isinstance(function.return_type, astx.NoneType)
                else astx.FunctionReturn(call)
            )
        body = astx.Block()
        body.append(
            astx.IfStmt(
                astx.Identifier(flags[0]),
                supplied,
                omitted,
                loc=params[index].loc,
            )
        )
        definitions.append(astx.FunctionDef(prototype, body))
    return tuple(definitions)
