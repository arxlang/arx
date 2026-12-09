"""
title: Module for callable ASTx.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional, cast

from public import private, public

from astx.annotations import AnnotationContractDecl
from astx.base import (
    NO_SOURCE_LOCATION,
    ASTKind,
    ASTNodes,
    DataType,
    DictDataTypesStruct,
    Expr,
    ReprStruct,
    SourceLocation,
    StatementType,
    Undefined,
)
from astx.blocks import Block
from astx.borrows import BorrowAccess
from astx.data import Identifier, Variable
from astx.modifiers import MutabilityKind, ScopeKind, VisibilityKind
from astx.tools.typing import typechecked
from astx.types import AnyType, NoneType

UNDEFINED = Undefined()


@public
@typechecked
class Argument(Variable):
    """
    title: AST class for argument definition.
    attributes:
      kind: Kind of value or operation.
      mutability: Mutability.
      name: Name identifying this declaration.
      type_: Type associated with this expression.
      default: Default used when no value is supplied.
      borrow_access: Access mode for an explicitly borrowed parameter.
      pack: Expansion marker for a declared method parameter pack.
      keyword_only: Whether callers must supply this parameter by name.
      positional_only: Whether callers must supply this operand by position.
      keyword_label: Public name of a generated keyword parameter.
    """

    kind: ASTKind

    mutability: MutabilityKind
    name: str
    type_: DataType
    default: Expr
    borrow_access: BorrowAccess | None

    def __init__(
        self,
        name: str,
        type_: DataType,
        mutability: MutabilityKind = MutabilityKind.constant,
        default: Expr = UNDEFINED,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
        *,
        borrow_access: BorrowAccess | None = None,
    ) -> None:
        """
        title: Initialize the VarExprAST instance.
        parameters:
          name: Name identifying the declaration or operation.
          type_: Type expression to process.
          mutability: Mutability.
          default: Default used when no value is supplied.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
          borrow_access: Access mode for an explicitly borrowed parameter.
        """
        super().__init__(name=name, loc=loc, parent=parent)
        self.mutability = mutability
        self.type_ = type_
        self.default = default
        self.borrow_access = borrow_access
        self.pack: str | None = None
        self.keyword_only: bool = False
        self.positional_only: bool = False
        self.keyword_label: str | None = None
        self.kind = ASTKind.ArgumentKind

    def __str__(self) -> str:
        """
        title: Return a string that represents the object.
        returns: String representation of this instance.
        """
        type_ = self.type_.__class__.__name__
        return f"Argument[{self.name}, {type_}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        type_name = str(self.type_)
        if self.borrow_access is BorrowAccess.read_only:
            type_name = "&" + type_name
        elif self.borrow_access is BorrowAccess.exclusive:
            type_name = "&&" + type_name
        name = (self.pack or "") + self.name
        if self.keyword_only:
            name += " (keyword-only)"
        key = f"Argument[{name}, {type_name}] = {self.default}"
        value = self.default.get_struct()
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class Arguments(ASTNodes[Argument]):
    """
    title: AST class for argument definition.
    """

    def __init__(self, *args: Argument, **kwargs: Any) -> None:
        """
        title: Initialize the arguments collection.
        parameters:
          args:
            variadic: positional
            description: Positional arguments.
          kwargs:
            variadic: keyword
            description: Keyword arguments.
        """
        super().__init__(**kwargs)
        for arg in args:
            self.append(arg)

    def __str__(self) -> str:
        """
        title: Return a string that represents the object.
        returns: String representation of this instance.
        """
        return f"Arguments({len(self.nodes)})"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        args_nodes = []

        for node in self.nodes:
            args_nodes.append(node.get_struct(simplified))

        key = str(self)
        value = cast(ReprStruct, args_nodes)
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class PackExpansion(Identifier):
    """
    title: A reference to a method parameter pack in a forwarding call.
    attributes:
      kind: Structural node kind.
      template: Whether the source is a static template pack.
    """

    def __init__(
        self, name: str, *, loc: SourceLocation, template: bool = False
    ) -> None:
        """
        title: Locate a reference to a positional or named pack.
        parameters:
          name: Source name of the pack parameter.
          loc: Start of the expansion.
          template: Whether expansion uses the template namespace.
        """
        super().__init__(name, loc=loc)
        self.template: bool = template
        self.kind: ASTKind = ASTKind.PackExpansionKind


@public
@typechecked
class KeywordArgument(Expr):
    """
    title: One named call argument, preserving its source expression.
    attributes:
      name: Name identifying this declaration.
      value: Stored value.
    """

    name: str
    value: DataType

    def __init__(
        self,
        name: str,
        value: DataType,
        loc: SourceLocation = NO_SOURCE_LOCATION,
    ) -> None:
        """
        title: Initialize a named argument.
        parameters:
          name: Name identifying the declaration or operation.
          value: Value to process.
          loc: Source coordinates associated with the node.
        """
        super().__init__(loc=loc)
        self.name = name
        self.value = value

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render the named argument and its value.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            f"KEYWORD[{self.name}]",
            self.value.get_struct(simplified),
            simplified,
        )


@private
@typechecked
def materialize_call_operands(
    args: Iterable[DataType],
) -> tuple[DataType, ...]:
    """
    title: Snapshot and validate iterable call operands, including generators.
    parameters:
      args: Arguments supplied to the operation.
    returns: 'Result of this operation: snapshot and validate iterable call
      operands, including generators.'
    """
    return tuple(args)


@public
@typechecked
class CallableType(AnyType):
    """
    title: The ordered binding signature of a callable value.
    attributes:
      kind: Kind of value or operation.
      parameter_types: Ordered parameter types or none for an ellipsis.
      return_type: The result type.
      keyword_labels: Public keyword labels, with none for positional slots.
      parameter_packs: Positional and named binders for one parameter list.
      captured_slots: Concrete names, binding modes and requiredness in order.
    """

    kind: ASTKind
    parameter_types: tuple[DataType, ...] | None
    keyword_labels: tuple[str | None, ...]
    parameter_packs: tuple[str, str] | None
    captured_slots: tuple[tuple[str, str, bool], ...] | None
    return_type: DataType

    def __init__(
        self,
        parameter_types: tuple[DataType, ...] | None,
        return_type: DataType,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        *,
        keyword_labels: tuple[str | None, ...] | None = None,
        parameter_packs: tuple[str, str] | None = None,
        captured_slots: tuple[tuple[str, str, bool], ...] | None = None,
    ) -> None:
        """
        title: Construct a function type.
        parameters:
          parameter_types: Ordered parameter types or none for an ellipsis.
          return_type: The result type.
          loc: Source coordinates associated with the type.
          keyword_labels: Public keyword labels, with none for positional
            slots.
          parameter_packs: Unresolved positional and named pack binders.
          captured_slots: Ordered public name, mode and requiredness per
            slot.
        """
        super().__init__(loc=loc)
        self.kind = ASTKind.CallableTypeKind
        labels = (
            keyword_labels
            if keyword_labels is not None
            else ((None,) * len(parameter_types or ()))
        )
        if len(labels) != len(parameter_types or ()):
            raise ValueError(
                "each callable parameter requires one binding mode"
            )
        names = [name for name in labels if name is not None]
        if any(not name for name in names):
            raise ValueError("callable keyword labels must be nonempty")
        if len(names) != len(set(names)):
            raise ValueError("duplicate callable keyword label")
        if any(name is None for name in labels[len(labels) - len(names) :]):
            raise ValueError(
                "positional callable parameters must precede named ones"
            )
        if parameter_packs is not None and (
            parameter_types is not None or captured_slots is not None
        ):
            raise ValueError("an unresolved parameter list has no fixed slots")
        if captured_slots is not None and (
            parameter_types is None
            or len(captured_slots) != len(parameter_types)
        ):
            raise ValueError(
                "captured parameter metadata must match its types"
            )
        if captured_slots is not None:
            if any(labels):
                raise ValueError(
                    "captured slots supply their own binding modes"
                )
            visible = set()
            previous = 0
            modes = {"positional": 0, "either": 1, "keyword": 2}
            for name, mode, _ in captured_slots:
                if not name or mode not in modes or modes[mode] < previous:
                    raise ValueError("invalid captured parameter name or mode")
                if mode != "positional" and name in visible:
                    raise ValueError("duplicate captured parameter label")
                previous = modes[mode]
                if mode != "positional":
                    visible.add(name)
        self.parameter_packs = parameter_packs
        self.captured_slots = captured_slots
        self.keyword_labels = labels
        self.parameter_types = parameter_types
        self.return_type = return_type

    def binding_parameters(self) -> tuple[Argument, ...]:
        """
        title: Describe the required positional and keyword-only slots.
        returns: Ordered parameters for call-site binding.
        """
        parameters: list[Argument] = []
        for index, (type_, label) in enumerate(
            zip(self.parameter_types or (), self.keyword_labels, strict=True)
        ):
            parameter = Argument(label or str(index + 1), type_)
            parameter.positional_only = label is None
            parameter.keyword_only = label is not None
            if self.captured_slots is not None:
                name, mode, required = self.captured_slots[index]
                parameter.name = name
                parameter.positional_only = mode == "positional"
                parameter.keyword_only = mode == "keyword"
                if not required:
                    # Presence only. The target owns the executable default.
                    parameter.default = NoneType()
            parameters.append(parameter)
        return tuple(parameters)

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Represent the ordered parameter types and result type.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of the type.
        """
        return self._prepare_struct(
            "CALLABLE-TYPE",
            {
                "parameters": (
                    "..."
                    if self.parameter_types is None
                    else [
                        item.get_struct(simplified)
                        for item in self.parameter_types
                    ]
                ),
                **(
                    {
                        "keyword_labels": [
                            label or "" for label in self.keyword_labels
                        ]
                    }
                    if any(self.keyword_labels)
                    else {}
                ),
                **(
                    {"parameter_packs": list(self.parameter_packs)}
                    if self.parameter_packs
                    else {}
                ),
                **(
                    {"captured_slots": list(self.captured_slots)}
                    if self.captured_slots is not None
                    else {}
                ),
                "return_type": self.return_type.get_struct(simplified),
            },
            simplified,
        )


@public
@typechecked
class FunctionCall(DataType):
    """
    title: AST class for function call.
    attributes:
      kind: Kind of value or operation.
      keywords: Keywords.
      fn: Function to process.
      args: Declared or supplied call arguments.
      type_: Type associated with this expression.
      callee: Expression supplying the callable for an indirect call.
    """

    kind: ASTKind

    keywords: tuple[KeywordArgument, ...]
    fn: str
    args: Iterable[DataType]
    type_: DataType = AnyType()

    def __init__(
        self,
        fn: FunctionDef | str,
        args: Iterable[DataType],
        type_: DataType = AnyType(),
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
        *,
        keywords: tuple[KeywordArgument, ...] = (),
    ) -> None:
        """
        title: Initialize the Call instance.
        parameters:
          fn: Function to process.
          args: Arguments supplied to the operation.
          type_: Type expression to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
          keywords: Keywords.
        """
        super().__init__(loc=loc, parent=parent)
        self.callee: DataType | None = None
        self.fn = fn if not isinstance(fn, FunctionDef) else fn.name
        self.args = materialize_call_operands(args)
        self.keywords = keywords
        self.kind = ASTKind.CallKind
        self.type_ = type_

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        args = [str(arg) for arg in self.args]
        args.extend(f"{item.name}={item.value}" for item in self.keywords)
        return f"Call[{self.fn}: {', '.join(args)}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        call_params = []

        for node in self.args:
            call_params.append(node.get_struct(simplified))

        key = f"FUNCTION-CALL[{self.fn}]"
        value = cast(
            ReprStruct,
            {
                f"Parameters ({len(call_params)})": {
                    f"param({idx})": param
                    for idx, param in enumerate(call_params)
                }
            },
        )

        if self.callee is not None and isinstance(value, dict):
            value["Callee"] = self.callee.get_struct(simplified)
        if self.keywords and isinstance(value, dict):
            value["Keywords"] = [
                item.get_struct(simplified) for item in self.keywords
            ]
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class FunctionPrototype(StatementType):
    """
    title: AST class for function prototype declaration.
    attributes:
      loc: Source coordinates attached to this node.
      kind: Kind of value or operation.
      name: Name identifying this declaration.
      args: Declared or supplied call arguments.
      return_type: Declared result type.
      scope: Scope used to resolve names.
      visibility: Visibility.
      requires_native_provider: Whether this declaration requires a registered
        package feature.
      receiver_name: Instance receiver on a bodyless method prototype.
      template_contract: Local shape of explicit static arguments.
    """

    loc: SourceLocation
    kind: ASTKind

    name: str
    args: Arguments
    return_type: AnyType
    scope: ScopeKind
    visibility: VisibilityKind

    template_contract: AnnotationContractDecl | None = None
    receiver_name: str | None = None
    requires_native_provider: bool = False

    def __init__(
        self,
        name: str,
        args: Arguments,
        return_type: AnyType,
        scope: ScopeKind = ScopeKind.global_,
        visibility: VisibilityKind = VisibilityKind.public,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the FunctionPrototype instance.
        parameters:
          name: Name identifying the declaration or operation.
          args: Arguments supplied to the operation.
          return_type: Declared result type.
          scope: Scope used to resolve names.
          visibility: Visibility.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.name = name
        self.args = args
        self.return_type = return_type
        self.loc = loc
        self.kind = ASTKind.PrototypeKind
        self.scope = scope
        self.visibility = visibility

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Get the AST structure that represent the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        raise Exception("Visitor method not necessary")


@public
@typechecked
class FunctionReturn(StatementType):
    """
    title: AST class for function `return` statement.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
    """

    kind: ASTKind

    value: DataType

    def __init__(
        self,
        value: DataType,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the Return instance.
        parameters:
          value: Value to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.value = value
        self.kind = ASTKind.ReturnKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        return f"Return[{self.value}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = "RETURN"
        value = self.value.get_struct(simplified)
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class FunctionDef(StatementType):
    """
    title: AST class for function definition.
    attributes:
      kind: Kind of value or operation.
      prototype: Prototype.
      body: Statements forming the body.
      decorators: Named decorators in source order.
      name: Name identifying this declaration.
    """

    kind: ASTKind

    prototype: FunctionPrototype
    body: Block
    decorators: tuple[Identifier, ...]

    def __init__(
        self,
        prototype: FunctionPrototype,
        body: Block,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
        *,
        decorators: tuple[Identifier, ...] = (),
    ) -> None:
        """
        title: Initialize the Function instance.
        parameters:
          prototype: Prototype.
          body: Statements forming the body.
          decorators: Named decorators in source order.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.prototype = prototype
        self.body = body
        self.decorators = decorators
        self.kind = ASTKind.FunctionDefKind

    @property
    def name(self) -> str:
        """
        title: Return the function prototype name.
        returns: The function prototype name.
        """
        return self.prototype.name

    def __str__(self) -> str:
        """
        title: Return a string that represent the object.
        returns: String representation of this instance.
        """
        return f"FunctionDef[{self.name}]"

    def __call__(
        self,
        args: tuple[DataType, ...],
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> FunctionCall:
        """
        title: Initialize the Call instance.
        parameters:
          args: Arguments supplied to the operation.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        returns: 'Result of this operation: initialize the Call instance.'
        """
        return FunctionCall(fn=self, args=args, loc=loc, parent=parent)

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Get the AST structure that represent the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        fn_args = self.prototype.args.get_struct(simplified)
        fn_body = self.body.get_struct(simplified)

        key = f"FUNCTION-DEF[{self.prototype.name}]"
        value: DictDataTypesStruct = {"args": fn_args, "body": fn_body}
        from astx.templates import get_template_params

        if params := get_template_params(self.prototype):
            value["template_params"] = [
                {param.name: param.bound.get_struct(simplified)}
                for param in params
            ]
        if self.decorators:
            value["decorators"] = [
                decorator.get_struct(simplified)
                for decorator in self.decorators
            ]
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class ModuleInitializer(FunctionDef):
    """
    title: A module startup block lowered as a private zero-argument function.
    attributes:
      kind: The underlying function definition kind.
      prototype: Private startup signature used by the backend.
      body: Statements forming the initializer body.
      name: Internal function name reserved for startup.
      decorators: '...'
    """

    def __init__(
        self, body: Block, loc: SourceLocation = NO_SOURCE_LOCATION
    ) -> None:
        """
        title: Construct a module initializer.
        parameters:
          body: Statements executed at startup.
          loc: Location of the initializer declaration.
        """
        super().__init__(
            FunctionPrototype(
                "$module_init",
                Arguments(),
                NoneType(),
                visibility=VisibilityKind.private,
                loc=loc,
            ),
            body,
            loc=loc,
        )

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return a startup block in the module structure.
        parameters:
          simplified: Whether to request the compact representation.
        returns: The structured initializer body.
        """
        return self._prepare_struct(
            "MODULE-INITIALIZER",
            self.body.get_struct(simplified),
            simplified,
        )


@public
@typechecked
class LambdaExpr(Expr):
    """
    title: AST class for lambda expressions.
    attributes:
      kind: Kind of value or operation.
      params: Params.
      body: Statements forming the body.
    """

    kind: ASTKind

    params: Arguments = Arguments()
    body: Expr

    def __init__(
        self,
        body: Expr,
        params: Arguments = Arguments(),
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the lambda expression.
        parameters:
          body: Statements forming the body.
          params: Params.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.params = params
        self.body = body
        self.kind = ASTKind.LambdaExprKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the lambda expression.
        returns: String representation of this instance.
        """
        params_str = ", ".join(param.name for param in self.params)
        return f"lambda {params_str}: {self.body}"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the lambda expression.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = "LambdaExpr"
        value: ReprStruct = {
            "params": self.params.get_struct(simplified),
            "body": self.body.get_struct(simplified),
        }
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class FunctionAsyncDef(FunctionDef):
    """
    title: AST class for async function definition.
    attributes:
      kind: Kind of value or operation.
      prototype: Prototype.
      body: Statements forming the body.
      name: Name identifying this declaration.
      decorators: '...'
    """

    kind: ASTKind

    prototype: FunctionPrototype
    body: Block

    def __init__(
        self,
        prototype: FunctionPrototype,
        body: Block,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the FunctionAsync instance.
        parameters:
          prototype: Prototype.
          body: Statements forming the body.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(
            loc=loc, parent=parent, body=body, prototype=prototype
        )
        self.kind = ASTKind.FunctionAsyncDefKind

    def __str__(self) -> str:
        """
        title: Return a string that represent the object.
        returns: String representation of this instance.
        """
        return f"FunctionAsyncDef[{self.name}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Get the AST structure that represent the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        fn_args = self.prototype.args.get_struct(simplified)
        fn_body = self.body.get_struct(simplified)

        key = f"FUNCTIONASYNC-DEF[{self.prototype.name}]"
        args_struct = {"args": fn_args}
        body_struct = {"body": fn_body}

        value: ReprStruct = {**args_struct, **body_struct}
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class AwaitExpr(Expr):
    """
    title: AST class for AwaitExpr.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
    """

    kind: ASTKind

    value: Optional[Expr]

    def __init__(
        self,
        value: Optional[Expr],
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the AwaitExpr instance.
        parameters:
          value: Value to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.value = value
        self.kind = ASTKind.AwaitExprKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        return f"AwaitExpr[{self.value}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = "AWAIT-EXPR"
        value = {} if self.value is None else self.value.get_struct(simplified)
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class YieldExpr(Expr):
    """
    title: AST class for YieldExpr.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
    """

    kind: ASTKind

    value: Optional[Expr]

    def __init__(
        self,
        value: Optional[Expr],
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the YieldExpr instance.
        parameters:
          value: Value to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.value = value
        self.kind = ASTKind.YieldExprKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        return f"YieldExpr[{self.value}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = "YIELD-EXPR"
        value = {} if self.value is None else self.value.get_struct(simplified)
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class YieldStmt(StatementType):
    """
    title: AST class for yield statement.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
    """

    kind: ASTKind

    value: Optional[Expr]

    def __init__(
        self,
        value: Optional[Expr] = None,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the YieldStmt instance.
        summary: >2-

          value: The expression to yield (optional)

          loc: Source location of the statement

          parent: Parent AST node
        parameters:
          value: Value to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.value = value
        self.kind = ASTKind.YieldStmtKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        return (
            f"YieldStmt[{self.value}]"
            if self.value is not None
            else "YieldStmt"
        )

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = f"YIELD-STMT[{id(self)}]" if simplified else "YIELD-STMT"
        value = (
            self.value.get_struct(simplified) if self.value is not None else {}
        )
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class YieldFromExpr(Expr):
    """
    title: AST class for YieldFromExpr.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
    """

    kind: ASTKind

    value: Expr

    def __init__(
        self,
        value: Expr,
        loc: SourceLocation = NO_SOURCE_LOCATION,
        parent: Optional[ASTNodes] = None,
    ) -> None:
        """
        title: Initialize the YieldFromExpr instance.
        parameters:
          value: Value to process.
          loc: Source coordinates associated with the node.
          parent: Parent node or enclosing scope.
        """
        super().__init__(loc=loc, parent=parent)
        self.value = value
        self.kind = ASTKind.YieldFromExprKind

    def __str__(self) -> str:
        """
        title: Return a string representation of the object.
        returns: String representation of this instance.
        """
        return f"YieldFromExpr[{self.value}]"

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the AST structure of the object.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = "YIELDFROM-EXPR"
        value = self.value.get_struct(simplified)
        return self._prepare_struct(key, value, simplified)
