"""
title: Materialize package handle classes using ordinary Arx ownership.
attributes:
  SCALARS: Canonical fixed-width integer constructors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import astx

from public import private

from irx.analysis.context import SemanticContext
from irx.analysis.facts import FactKey, SemanticFact
from irx.native import NativeClassSpecialization, NativeHandleClassBinding
from irx.typecheck import typechecked

SCALARS: dict[str, type[astx.DataType]] = {
    "i8": astx.Int8,
    "i16": astx.Int16,
    "i32": astx.Int32,
    "i64": astx.Int64,
    "u8": astx.UInt8,
    "u16": astx.UInt16,
    "u32": astx.UInt32,
    "u64": astx.UInt64,
}
SCALAR_NAMES = {cls: name for name, cls in SCALARS.items()}


@private
@typechecked
@dataclass(frozen=True)
class NativeHandleOperation(SemanticFact):
    """
    title: Checked scalar ABI of a package adapter operation.
    attributes:
      role: Ownership and status convention of this operation.
      symbol: Validated exported C name.
      features: Package features supplying the native adapter.
      parameters: Canonical scalar inputs in C calling order.
      result: Scalar output type, if the operation produces a value.
    """

    role: Literal["create", "method", "release"]
    symbol: str
    features: tuple[str, ...]
    parameters: tuple[str, ...]
    result: str | None

    def dependencies(self) -> tuple[astx.AST, ...]:
        """
        title: The adapter ABI contains scalar names only.
        returns: Empty dependency tuple.
        """
        return ()

    def validate(self) -> None:
        """
        title: Require a resolved scalar adapter ABI.
        """
        if (
            not self.features
            or not all(self.features)
            or not self.symbol
            or any(p not in SCALARS for p in self.parameters)
            or (self.result is not None and self.result not in SCALARS)
            or (self.role == "create" and self.result != "i64")
            or (
                self.role == "release"
                and (self.parameters != ("i64",) or self.result is not None)
            )
        ):
            raise ValueError("native handle operation requires a provider")


NATIVE_HANDLE = FactKey("irx.native_handle", NativeHandleOperation)


@private
@typechecked
class NativeHandleCall(astx.FunctionCall):
    """
    title: Internal call in the checked body of a native class method.
    """


@private
@typechecked
def materialize_handle(
    binding: NativeHandleClassBinding,
    spec: NativeClassSpecialization,
    prototypes: tuple[astx.FunctionPrototype, ...],
    symbols: dict[str, tuple[str, ...]],
    operations: dict[int, NativeHandleOperation],
    context: SemanticContext,
) -> astx.ClassDefStmt:
    """
    title: Build methods around a private token field.
    parameters:
      binding: Provider for this interface declaration.
      spec: Concrete manifest specialization.
      prototypes: Interface methods with concrete scalar types.
      symbols: ABI signatures already claimed in this compilation.
      context: Semantic analysis and diagnostics for the declaring module.
      operations: Compilation-local registry of generated adapter calls.
    returns: Ordinary class declaration with generated adapter calls.
    """
    source = binding.declaration
    field = astx.VariableDeclaration(
        "$token",
        astx.Int64(),
        mutability=astx.MutabilityKind.mutable,
        visibility=astx.VisibilityKind.private,
        loc=source.loc,
    )
    methods = []
    names = [p.name for p in prototypes]
    if (
        len(names) != len(set(names))
        or "__init__" not in names
        or "__del__" in names
        or set(spec.method_symbols) != set(names) - {"__init__"}
    ):
        context.diagnostics.add(
            "native class requires one __init__ and exact method coverage",
            node=source,
        )
    destructor = astx.FunctionPrototype(
        "__del__", astx.Arguments(), astx.NoneType(), loc=source.loc
    )
    destructor.receiver_name = "self"
    for proto in (*prototypes, destructor):
        role: Literal["create", "method", "release"]
        role = (
            "create"
            if proto.name == "__init__"
            else "release"
            if proto is destructor
            else "method"
        )
        args = tuple(proto.args)
        inputs = tuple(SCALAR_NAMES.get(type(arg.type_), "") for arg in args)
        output = SCALAR_NAMES.get(type(proto.return_type))
        if (
            proto.receiver_name != "self"
            or proto.visibility is not astx.VisibilityKind.public
            or any(
                getattr(proto, flag, False)
                for flag in ("is_static", "is_extern", "is_abstract")
            )
            or astx.get_template_params(proto)
            or any(not name for name in inputs)
            or any(arg.pack or arg.borrow_access for arg in args)
            or (
                not isinstance(proto.return_type, astx.NoneType)
                and (role != "method" or not output)
            )
        ):
            context.diagnostics.add(
                f"unsupported native class signature for {source.name}."
                f"{proto.name}: expected self, fixed-width integer parameters "
                "and an integer or none result",
                node=proto,
            )
            continue
        operands: tuple[astx.DataType, ...] = tuple(
            astx.Identifier(a.name, loc=a.loc) for a in args
        )
        token = astx.FieldAccess(
            astx.Identifier("self", loc=proto.loc), "$token"
        )
        token.loc = proto.loc
        if role == "create":
            symbol = spec.create_symbol
            output = "i64"
        else:
            symbol = (
                spec.release_symbol
                if role == "release"
                else spec.method_symbols.get(proto.name, "")
            )
            if not symbol:
                continue
            operands = (token, *operands)
            inputs = ("i64", *inputs)
        abi = (
            "void" if role == "release" else "i32",
            *inputs,
            *((output + "*",) if output else ()),
        )
        if symbols.setdefault(symbol, abi) != abi:
            context.diagnostics.add(
                f"conflicting native ABI for symbol '{symbol}'", node=proto
            )
        plan = NativeHandleOperation(
            role, symbol, binding.features, inputs, output
        )
        call = NativeHandleCall(
            symbol,
            operands,
            SCALARS[output]() if output else astx.NoneType(),
            loc=proto.loc,
        )
        operations[id(call)] = plan
        body = astx.Block(loc=proto.loc)
        if role == "create":
            body.append(astx.BinaryOp("=", token, call, loc=proto.loc))
        elif output:
            body.append(astx.FunctionReturn(call, loc=proto.loc))
        else:
            body.append(call)
        if role == "create" or not output:
            body.append(astx.FunctionReturn(astx.LiteralNone(), loc=proto.loc))
        methods.append(astx.FunctionDef(proto, body, loc=proto.loc))
    return astx.ClassDefStmt(
        source.name, attributes=(field,), methods=methods, loc=source.loc
    )
