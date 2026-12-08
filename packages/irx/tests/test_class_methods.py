"""
title: Stable class method lowering tests.
"""

from __future__ import annotations

from typing import cast

import astx
import pytest

from irx.analysis import analyze
from irx.analysis.module_symbols import (
    mangle_class_dispatch_name,
    mangle_class_method_name,
    mangle_class_static_name,
)
from irx.analysis.resolved_nodes import SemanticInfo
from irx.builder import Builder as LLVMBuilder
from irx.builder.base import Builder

from .conftest import (
    assert_ir_parses,
    assert_jit_int_main_result,
    make_module,
)

SINGLE_DISPATCH_ENTRY_COUNT = 1
CLASS_HEADER_SLOT_COUNT = 3
FIRST_INSTANCE_STORAGE_INDEX = CLASS_HEADER_SLOT_COUNT
BASE_METHOD_RESULT = 21
CHILD_METHOD_RESULT = 34
BASE_FIELD_VALUE = 13
STATIC_LITERAL_VALUE = 7
STATIC_ASSIGNED_VALUE = 19
INSTANCE_ASSIGNED_VALUE = 23
BASE_ASSIGNED_VALUE = 29
INCREMENTED_STATIC_VALUE = 8


def _semantic(node: astx.AST) -> SemanticInfo:
    """
    title: Return semantic sidecar information for a node.
    parameters:
      node: Syntax node to process.
    returns: Semantic sidecar information for a node.
    """
    return cast(SemanticInfo, getattr(node, "semantic"))


def _mangled_method_name(
    module: astx.Module,
    class_node: astx.ClassDefStmt,
    method_name: str,
) -> str:
    """
    title: Return the overload-aware LLVM symbol for one class method.
    parameters:
      module: Module to process.
      class_node: Class node.
      method_name: Name of method.
    returns: The overload-aware LLVM symbol for one class method.
    """
    analyze(module)
    resolved = _semantic(class_node).resolved_class
    assert resolved is not None
    member = resolved.declared_member_table[method_name]
    assert member.signature_key is not None
    return mangle_class_method_name(
        module.name,
        class_node.name,
        method_name,
        member.signature_key,
    )


def _class_type(name: str) -> astx.ClassType:
    """
    title: Build one named class type reference.
    parameters:
      name: Name identifying the declaration or operation.
    returns: Constructed one named class type reference.
    """
    return astx.ClassType(name)


def _attribute(
    name: str,
    type_: astx.DataType,
    *,
    mutability: astx.MutabilityKind = astx.MutabilityKind.mutable,
    is_static: bool = False,
    value: astx.AST | None = None,
) -> astx.VariableDeclaration:
    """
    title: Build one instance attribute declaration.
    parameters:
      name: Name identifying the declaration or operation.
      type_: Type expression to process.
      mutability: Mutability.
      is_static: Whether the member belongs to the class rather than
        an instance.
      value: Value to process.
    returns: Constructed one instance attribute declaration.
    """
    declaration = astx.VariableDeclaration(
        name=name,
        type_=type_,
        mutability=mutability,
        scope=(astx.ScopeKind.global_ if is_static else astx.ScopeKind.local),
        value=value if value is not None else astx.Undefined(),
    )
    if is_static:
        declaration.is_static = True
    return declaration


def _returning_method(
    name: str,
    return_value: astx.AST,
    *args: astx.Argument,
    return_type: astx.DataType | None = None,
    is_static: bool = False,
) -> astx.FunctionDef:
    """
    title: Build one class method definition with a single return.
    parameters:
      name: Name identifying the declaration or operation.
      return_value: Return value.
      return_type: Declared result type.
      is_static: Whether the member belongs to the class rather than
        an instance.
      args:
        variadic: positional
        description: Positional arguments.
    returns: Constructed one class method definition with a single
      return.
    """
    prototype = astx.FunctionPrototype(
        name,
        args=astx.Arguments(*args),
        return_type=return_type or astx.Int32(),
    )
    if is_static:
        prototype.is_static = True
    body = astx.Block()
    body.append(astx.FunctionReturn(return_value))
    return astx.FunctionDef(prototype=prototype, body=body)


def _abstract_method(
    name: str,
    *args: astx.Argument,
    return_type: astx.DataType | None = None,
) -> astx.FunctionDef:
    """
    title: Build one abstract class method declaration.
    parameters:
      name: Name identifying the declaration or operation.
      return_type: Declared result type.
      args:
        variadic: positional
        description: Positional arguments.
    returns: Constructed one abstract class method declaration.
    """
    prototype = astx.FunctionPrototype(
        name,
        args=astx.Arguments(*args),
        return_type=return_type or astx.Int32(),
    )
    prototype.is_abstract = True
    return astx.FunctionDef(prototype=prototype, body=astx.Block())


def _single_return_body(value: astx.AST) -> astx.Block:
    """
    title: Build one single-return block.
    parameters:
      value: Value to process.
    returns: Constructed one single-return block.
    """
    body = astx.Block()
    body.append(astx.FunctionReturn(value))
    return body


def _main_int32(*body_nodes: astx.AST) -> astx.FunctionDef:
    """
    title: Build a simple int32-returning main function.
    parameters:
      body_nodes:
        variadic: positional
        description: Body nodes.
    returns: Constructed a simple int32-returning main function.
    """
    body = astx.Block()
    for node in body_nodes:
        body.append(node)
    if not any(isinstance(node, astx.FunctionReturn) for node in body_nodes):
        body.append(astx.FunctionReturn(astx.LiteralInt32(0)))
    return astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=body,
    )


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_instance_method_definition_emits_hidden_receiver_and_dispatch_table(
    builder_class: type[Builder],
) -> None:
    """
    title: Instance methods lower to functions plus one class dispatch table.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    area = _returning_method("area", astx.LiteralInt32(1))
    shape = astx.ClassDefStmt(name="Shape", methods=[area])
    module = make_module("main", shape, _main_int32())

    ir_text = builder.translate(module)
    method_name = _mangled_method_name(module, shape, "area")
    dispatch_name = mangle_class_dispatch_name("main", "Shape")

    assert (
        f'define i32 @"{method_name}"(i8* %"context", '
        f'%"main__Shape"* %"self", i32* %"result_out")' in ir_text
    )
    assert (
        f'@"{dispatch_name}" = internal constant '
        f"[{SINGLE_DISPATCH_ENTRY_COUNT} x i8*] "
        f'[i8* bitcast (i32 (i8*, %"main__Shape"*, '
        f'i32*)* @"{method_name}" to i8*)]'
    ) in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_instance_method_call_uses_dispatch_lookup(
    builder_class: type[Builder],
) -> None:
    """
    title: Instance method calls lower through the dispatch-table slot.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    shape = astx.ClassDefStmt(
        name="Shape",
        methods=[_returning_method("area", astx.LiteralInt32(1))],
    )
    measure = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="measure",
            args=astx.Arguments(astx.Argument("shape", _class_type("Shape"))),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.Identifier("shape"), "area", [])
        ),
    )
    module = make_module("main", shape, measure, _main_int32())

    ir_text = builder.translate(module)

    assert "area_dispatch_addr" in ir_text
    assert "area_dispatch_ptr" in ir_text
    assert "area_slot" in ir_text
    assert "area_callee" in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_static_method_call_lowers_to_direct_call_without_receiver(
    builder_class: type[Builder],
) -> None:
    """
    title: Static method calls lower directly without a hidden receiver.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    identity = _returning_method(
        "identity",
        astx.Identifier("value"),
        astx.Argument("value", astx.Int32()),
        is_static=True,
    )
    math = astx.ClassDefStmt(name="Math", methods=[identity])
    module = make_module(
        "main",
        math,
        _main_int32(
            astx.FunctionReturn(
                astx.StaticMethodCall(
                    "Math",
                    "identity",
                    [astx.LiteralInt32(4)],
                )
            )
        ),
    )

    ir_text = builder.translate(module)
    method_name = _mangled_method_name(module, math, "identity")

    assert (
        f'define i32 @"{method_name}"(i8* %"context", '
        f'i32 %"value", i32* %"result_out")' in ir_text
    )
    assert f'call i32 @"{method_name}"(i8* %"context", i32 4,' in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_base_typed_method_dispatch_uses_upcast_and_shared_slot(
    builder_class: type[Builder],
) -> None:
    """
    title: Base-typed calls bitcast derived values and dispatch indirectly.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Base",
        methods=[_returning_method("area", astx.LiteralInt32(1))],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
        methods=[_returning_method("area", astx.LiteralInt32(2))],
    )
    measure = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="measure",
            args=astx.Arguments(astx.Argument("shape", _class_type("Base"))),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.Identifier("shape"), "area", [])
        ),
    )
    wrap = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="wrap",
            args=astx.Arguments(astx.Argument("shape", _class_type("Child"))),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.FunctionCall("measure", [astx.Identifier("shape")])
        ),
    )
    module = make_module("poly", base, child, measure, wrap, _main_int32())

    ir_text = builder.translate(module)

    assert 'bitcast %"poly__Child"*' in ir_text
    assert 'to %"poly__Base"*' in ir_text
    assert "area_slot" in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_abstract_base_method_dispatch_lowers_without_base_body(
    builder_class: type[Builder],
) -> None:
    """
    title: Abstract base method calls lower through subclass dispatch entries.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Shape",
        is_abstract=True,
        methods=[_abstract_method("area")],
    )
    child = astx.ClassDefStmt(
        name="Circle",
        bases=[_class_type("Shape")],
        methods=[_returning_method("area", astx.LiteralInt32(2))],
    )
    measure = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="measure",
            args=astx.Arguments(astx.Argument("shape", _class_type("Shape"))),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.Identifier("shape"), "area", [])
        ),
    )
    module = make_module(
        "abstract_poly",
        base,
        child,
        measure,
        _main_int32(
            astx.FunctionReturn(
                astx.FunctionCall(
                    "measure",
                    [astx.ClassConstruct("Circle")],
                )
            )
        ),
    )

    ir_text = builder.translate(module)
    resolved_base = _semantic(base).resolved_class

    assert resolved_base is not None
    base_area = resolved_base.declared_member_table["area"]
    assert base_area.signature_key is not None
    abstract_name = mangle_class_method_name(
        module.name,
        base.name,
        "area",
        base_area.signature_key,
    )
    assert f'define i32 @"{abstract_name}"' not in ir_text
    assert "area_slot" in ir_text
    assert "area_callee" in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_instance_method_body_reads_class_field_slot(
    builder_class: type[Builder],
) -> None:
    """
    title: Method bodies use the flattened class layout for self field reads.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    read = _returning_method(
        "read",
        astx.FieldAccess(astx.Identifier("self"), "value"),
    )
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[_attribute("value", astx.Int32())],
        methods=[read],
    )
    module = make_module("main", counter, _main_int32())

    ir_text = builder.translate(module)

    assert '"value_addr" = getelementptr inbounds %"main__Counter"' in ir_text
    assert f"i32 0, i32 {FIRST_INSTANCE_STORAGE_INDEX}" in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_inherited_base_method_call_on_derived_receiver_uses_upcast(
    builder_class: type[Builder],
) -> None:
    """
    title: Inherited base-method calls upcast derived receivers.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Base",
        methods=[_returning_method("area", astx.LiteralInt32(1))],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
    )
    probe = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="probe",
            args=astx.Arguments(astx.Argument("value", _class_type("Child"))),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.Identifier("value"), "area", [])
        ),
    )
    module = make_module("main", base, child, probe, _main_int32())

    ir_text = builder.translate(module)

    assert '%"classcast" = bitcast %"main__Child"*' in ir_text
    assert 'to %"main__Base"*' in ir_text
    assert "area_callee" in ir_text
    assert_ir_parses(ir_text)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_base_method_call_lowers_directly_to_selected_base(
    builder_class: type[Builder],
) -> None:
    """
    title: Base-qualified calls bypass override dispatch and call the base.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Base",
        methods=[
            _returning_method("area", astx.LiteralInt32(BASE_METHOD_RESULT))
        ],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
        methods=[
            _returning_method("area", astx.LiteralInt32(CHILD_METHOD_RESULT))
        ],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.BaseMethodCall(
                astx.ClassConstruct("Child"),
                "Base",
                "area",
                [],
            )
        ),
    )
    module = make_module("main", base, child, main_fn)

    ir_text = builder.translate(module)
    base_method_name = _mangled_method_name(module, base, "area")

    assert f'call i32 @"{base_method_name}"' in ir_text
    assert_jit_int_main_result(builder, module, BASE_METHOD_RESULT)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_base_field_access_reads_inherited_storage_from_receiver(
    builder_class: type[Builder],
) -> None:
    """
    title: Base-qualified field reads use the receiver's flattened storage.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Base",
        attributes=[
            _attribute(
                "value",
                astx.Int32(),
                value=astx.LiteralInt32(BASE_FIELD_VALUE),
            )
        ],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.BaseFieldAccess(
                astx.ClassConstruct("Child"),
                "Base",
                "value",
            )
        ),
    )
    module = make_module("main", base, child, main_fn)

    ir_text = builder.translate(module)

    assert '"value_addr" = getelementptr inbounds %"main__Child"' in ir_text
    assert_jit_int_main_result(builder, module, BASE_FIELD_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_static_field_assignment_updates_global_and_reads_back(
    builder_class: type[Builder],
) -> None:
    """
    title: Static field assignment stores through the emitted global.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[
            _attribute(
                "instances",
                astx.Int32(),
                is_static=True,
                value=astx.LiteralInt32(BASE_FIELD_VALUE),
            )
        ],
    )
    static_name = mangle_class_static_name("main", "Counter", "instances")
    main_fn = _main_int32(
        astx.BinaryOp(
            "=",
            astx.StaticFieldAccess("Counter", "instances"),
            astx.LiteralInt32(STATIC_ASSIGNED_VALUE),
        ),
        astx.FunctionReturn(astx.StaticFieldAccess("Counter", "instances")),
    )
    module = make_module("main", counter, main_fn)

    ir_text = builder.translate(module)

    assert (
        f'store i32 {STATIC_ASSIGNED_VALUE}, i32* @"{static_name}"' in ir_text
    )
    assert_jit_int_main_result(builder, module, STATIC_ASSIGNED_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_inherited_static_field_assignment_reuses_base_global(
    builder_class: type[Builder],
) -> None:
    """
    title: Derived static writes store through inherited base globals.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    base = astx.ClassDefStmt(
        name="Base",
        attributes=[
            _attribute(
                "instances",
                astx.Int32(),
                is_static=True,
                value=astx.LiteralInt32(BASE_FIELD_VALUE),
            )
        ],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
    )
    base_name = mangle_class_static_name("main", "Base", "instances")
    child_name = mangle_class_static_name("main", "Child", "instances")
    main_fn = _main_int32(
        astx.BinaryOp(
            "=",
            astx.StaticFieldAccess("Child", "instances"),
            astx.LiteralInt32(STATIC_ASSIGNED_VALUE),
        ),
        astx.FunctionReturn(astx.StaticFieldAccess("Child", "instances")),
    )
    module = make_module("main", base, child, main_fn)

    ir_text = builder.translate(module)

    assert child_name not in ir_text
    assert f'store i32 {STATIC_ASSIGNED_VALUE}, i32* @"{base_name}"' in ir_text
    assert_jit_int_main_result(builder, module, STATIC_ASSIGNED_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_instance_field_assignment_updates_value(
    builder_class: type[Builder],
) -> None:
    """
    title: Instance field assignment stores through the receiver layout slot.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    body = astx.Block()
    body.append(
        astx.BinaryOp(
            "=",
            astx.FieldAccess(astx.Identifier("self"), "value"),
            astx.LiteralInt32(INSTANCE_ASSIGNED_VALUE),
        )
    )
    body.append(
        astx.FunctionReturn(astx.FieldAccess(astx.Identifier("self"), "value"))
    )
    write = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="write",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=body,
    )
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[_attribute("value", astx.Int32())],
        methods=[write],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.ClassConstruct("Counter"), "write", [])
        ),
    )
    module = make_module("main", counter, main_fn)

    ir_text = builder.translate(module)

    assert (
        f'store i32 {INSTANCE_ASSIGNED_VALUE}, i32* %"value_addr"' in ir_text
    )
    assert_jit_int_main_result(builder, module, INSTANCE_ASSIGNED_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_base_field_assignment_updates_shared_receiver_storage(
    builder_class: type[Builder],
) -> None:
    """
    title: Base-qualified writes update the receiver's flattened storage.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    body = astx.Block()
    body.append(
        astx.BinaryOp(
            "=",
            astx.BaseFieldAccess(astx.Identifier("self"), "Base", "value"),
            astx.LiteralInt32(BASE_ASSIGNED_VALUE),
        )
    )
    body.append(
        astx.FunctionReturn(astx.FieldAccess(astx.Identifier("self"), "value"))
    )
    write = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="write",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=body,
    )
    base = astx.ClassDefStmt(
        name="Base",
        attributes=[_attribute("value", astx.Int32())],
    )
    child = astx.ClassDefStmt(
        name="Child",
        bases=[_class_type("Base")],
        methods=[write],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.ClassConstruct("Child"), "write", [])
        ),
    )
    module = make_module("main", base, child, main_fn)

    ir_text = builder.translate(module)

    assert f'store i32 {BASE_ASSIGNED_VALUE}, i32* %"value_addr"' in ir_text
    assert_jit_int_main_result(builder, module, BASE_ASSIGNED_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_static_field_increment_updates_global(
    builder_class: type[Builder],
) -> None:
    """
    title: Unary mutation stores the updated value back to static globals.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[
            _attribute(
                "instances",
                astx.Int32(),
                is_static=True,
                value=astx.LiteralInt32(STATIC_LITERAL_VALUE),
            )
        ],
    )
    main_fn = _main_int32(
        astx.UnaryOp(
            op_code="++",
            operand=astx.StaticFieldAccess("Counter", "instances"),
        ),
        astx.FunctionReturn(astx.StaticFieldAccess("Counter", "instances")),
    )
    module = make_module("main", counter, main_fn)

    ir_text = builder.translate(module)

    assert "llvm.sadd.with.overflow.i32" in ir_text
    assert_jit_int_main_result(builder, module, INCREMENTED_STATIC_VALUE)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_default_class_construction_initializes_fields_and_dispatch(
    builder_class: type[Builder],
) -> None:
    """
    title: Default construction allocates, initializes, and dispatches.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    read = _returning_method(
        "read",
        astx.FieldAccess(astx.Identifier("self"), "value"),
    )
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[
            _attribute("value", astx.Int32(), value=astx.LiteralInt32(7))
        ],
        methods=[read],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.ClassConstruct("Counter"), "read", [])
        ),
    )
    module = make_module("main", counter, main_fn)

    assert_jit_int_main_result(builder, module, 7)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_instance_method_call_uses_default_argument_bound_to_self(
    builder_class: type[Builder],
) -> None:
    """
    title: Omitted method arguments may lower through defaults that read self.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    read = _returning_method(
        "read",
        astx.Identifier("value"),
        astx.Argument(
            "value",
            astx.Int32(),
            default=astx.FieldAccess(astx.Identifier("self"), "value"),
        ),
    )
    counter = astx.ClassDefStmt(
        name="Counter",
        attributes=[
            _attribute("value", astx.Int32(), value=astx.LiteralInt32(7))
        ],
        methods=[read],
    )
    main_fn = astx.FunctionDef(
        prototype=astx.FunctionPrototype(
            name="main",
            args=astx.Arguments(),
            return_type=astx.Int32(),
        ),
        body=_single_return_body(
            astx.MethodCall(astx.ClassConstruct("Counter"), "read", [])
        ),
    )
    module = make_module("main", counter, main_fn)

    assert_jit_int_main_result(builder, module, 7)


def test_decorator_keeps_callable_receiver_with_function_field() -> None:
    """
    title: Invoke a decorated binding after its factory returns.
    """
    signature = astx.CallableType((astx.Int32(),), astx.Int32())
    identity = astx.FunctionDef(
        astx.FunctionPrototype(
            "identity",
            astx.Arguments(astx.Argument("x", astx.Int32())),
            astx.Int32(),
        ),
        _single_return_body(astx.Identifier("x")),
    )
    increment = astx.FunctionDef(
        astx.FunctionPrototype(
            "increment",
            astx.Arguments(astx.Argument("x", astx.Int32())),
            astx.Int32(),
        ),
        _single_return_body(astx.Identifier("x") + astx.LiteralInt32(1)),
    )
    projection = astx.MethodCall(
        astx.Identifier("self"), "callback", [astx.Identifier("x")]
    )
    handler = astx.ClassDefStmt(
        "Handler",
        attributes=[
            _attribute(
                "callback", signature, value=astx.Identifier("identity")
            )
        ],
        methods=[
            _returning_method(
                "__call__",
                projection,
                astx.Argument("x", astx.Int32()),
            )
        ],
    )
    wrap_body = astx.Block()
    wrap_body.append(
        astx.VariableDeclaration(
            "handler",
            _class_type("Handler"),
            mutability=astx.MutabilityKind.mutable,
            value=astx.ClassConstruct("Handler"),
        )
    )
    wrap_body.append(
        astx.BinaryOp(
            "=",
            astx.FieldAccess(astx.Identifier("handler"), "callback"),
            astx.Identifier("increment"),
        )
    )
    wrap_body.append(astx.FunctionReturn(astx.Identifier("handler")))
    wrap = astx.FunctionDef(
        astx.FunctionPrototype(
            "wrap",
            astx.Arguments(astx.Argument("original", signature)),
            signature,
        ),
        wrap_body,
    )
    route = astx.FunctionDef(
        astx.FunctionPrototype(
            "route",
            astx.Arguments(astx.Argument("x", astx.Int32())),
            astx.Int32(),
        ),
        _single_return_body(astx.LiteralInt32(0)),
        decorators=(astx.Identifier("wrap"),),
    )
    main = _main_int32(
        astx.FunctionReturn(
            astx.FunctionCall("route", [astx.LiteralInt32(40)])
        )
    )
    module = make_module(
        "decorated", identity, increment, handler, wrap, route, main
    )
    assert_jit_int_main_result(LLVMBuilder(), module, 41)
    call = _semantic(projection).field_invocation
    assert call is not None
    assert isinstance(call.callee, astx.FieldAccess)
    assert call.callee.field_name == "callback"
    resolved = _semantic(call).resolved_call
    assert resolved is not None and resolved.indirect_callee is call.callee


def test_callable_list_replacement_preserves_alias_and_keyword_slots() -> None:
    """
    title: A captured virtual method survives replacement by a free function.
    """
    x = astx.Argument("x", astx.Int32())
    y = astx.Argument("y", astx.Int32())
    base = astx.ClassDefStmt(
        "Base",
        methods=[_returning_method("__call__", astx.LiteralInt32(0), x, y)],
    )
    derived = astx.ClassDefStmt(
        "Derived",
        bases=[_class_type("Base")],
        attributes=[
            _attribute("bias", astx.Int32(), value=astx.LiteralInt32(2))
        ],
        methods=[
            _returning_method(
                "__call__",
                astx.BinaryOp(
                    "+",
                    astx.Identifier("x") - astx.Identifier("y"),
                    astx.FieldAccess(astx.Identifier("self"), "bias"),
                ),
                astx.Argument("x", astx.Int32()),
                astx.Argument("y", astx.Int32()),
            )
        ],
    )
    first = astx.FunctionDef(
        astx.FunctionPrototype(
            "first",
            astx.Arguments(
                astx.Argument("x", astx.Int32()),
                astx.Argument("y", astx.Int32()),
            ),
            astx.Int32(),
        ),
        _single_return_body(astx.Identifier("x")),
    )
    signature = astx.CallableType(
        (astx.Int32(), astx.Int32()), astx.Int32(), keyword_labels=("x", "y")
    )
    receiver = astx.VariableDeclaration(
        "receiver",
        _class_type("Base"),
        mutability=astx.MutabilityKind.mutable,
        value=astx.ClassConstruct("Derived"),
    )
    items = astx.VariableDeclaration(
        "items",
        astx.ListType([signature]),
        mutability=astx.MutabilityKind.mutable,
        value=astx.ListCreate(signature),
    )
    slot = astx.SubscriptExpr(astx.Identifier("items"), astx.LiteralInt32(0))
    alias = astx.VariableDeclaration("alias", signature, value=slot)
    replace = astx.BinaryOp(
        "=",
        astx.SubscriptExpr(astx.Identifier("items"), astx.LiteralInt32(0)),
        astx.Identifier("first"),
    )

    def call(name: str) -> astx.FunctionCall:
        """
        title: Supply keyword operands in reverse declaration order.
        parameters:
          name: Binding to invoke.
        returns: An indirect call with two distinguishable operands.
        """
        return astx.FunctionCall(
            name,
            [],
            keywords=(
                astx.KeywordArgument("y", astx.LiteralInt32(3)),
                astx.KeywordArgument("x", astx.LiteralInt32(11)),
            ),
        )

    retained_call = call("alias")
    replacement_call = call("items")
    replacement_call.callee = astx.SubscriptExpr(
        astx.Identifier("items"), astx.LiteralInt32(0)
    )
    main = _main_int32(
        receiver,
        items,
        astx.ListAppend(astx.Identifier("items"), astx.Identifier("receiver")),
        astx.BinaryOp(
            "=", astx.Identifier("receiver"), astx.ClassConstruct("Base")
        ),
        alias,
        replace,
        astx.FunctionReturn(
            astx.BinaryOp(
                "+",
                astx.BinaryOp("*", retained_call, astx.LiteralInt32(100)),
                replacement_call,
            )
        ),
    )
    module = make_module("callbacks", base, derived, first, main)
    assert_jit_int_main_result(LLVMBuilder(), module, 1011)
    resolution = _semantic(retained_call).resolved_call
    assert resolution is not None and resolution.arguments is not None
    assert resolution.arguments.indices == (1, 0)
