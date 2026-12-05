"""
title: Program-lifetime constants and checked lookup for explicit schema
  metadata.
"""

import hashlib
import json

import astx

from llvmlite import ir
from public import private

from irx.analysis.resolved_nodes import (
    SemanticInfo,
    StaticMetadata,
    TypeDescriptor,
)
from irx.builder.core import VisitorCore
from irx.builder.diagnostics import require_lowered_value
from irx.builder.runtime import safe_pop
from irx.typecheck import typechecked

BYTE = ir.IntType(8)
POINTER = BYTE.as_pointer()
COUNT = ir.IntType(64)
ENTRY = ir.LiteralStructType([POINTER, POINTER])
SCHEMA = ir.LiteralStructType([COUNT, ir.ArrayType(ENTRY, 0)])


@private
@typechecked
def intern(
    module: ir.Module, family: str, key: str, data: ir.Constant
) -> ir.Constant:
    """
    title: Share one immutable global for a canonical metadata identity.
    parameters:
      module: LLVM module owning the constants.
      family: Separate namespace for labels, types and ordered schemas.
      key: Complete resolved identity.
      data: Constant initializer.
    returns: Generic address with program lifetime.
    """
    name = f".irx.{family}." + hashlib.sha256(key.encode()).hexdigest()
    existing = module.globals.get(name)
    if existing is None:
        existing = ir.GlobalVariable(module, data.type, name)
        existing.linkage = "linkonce_odr"
        existing.global_constant = True
        existing.initializer = data
    return existing.gep([ir.Constant(COUNT, 0)]).bitcast(POINTER)


@private
@typechecked
def descriptor(module: ir.Module, value: TypeDescriptor) -> ir.Constant:
    """
    title: Use the interned address for identity and store outer nullability.
    parameters:
      module: Owning module.
      value: Semantic descriptor.
    returns: Address of the immutable type descriptor.
    """
    return intern(
        module, "type", value.identity, ir.Constant(BYTE, int(value.nullable))
    )


@private
@typechecked
def metadata_constant(module: ir.Module, node: StaticMetadata) -> ir.Constant:
    """
    title: Materialize a shared ordered schema without runtime initialization.
    parameters:
      module: Owning module.
      node: Resolved type or ordered named pack.
    returns: Address of the constant metadata.
    """
    fields = node.value
    if isinstance(fields, TypeDescriptor):
        return descriptor(module, fields)
    entries = []
    for name, item in fields:
        data = bytearray(name.encode() + b"\0")
        label = intern(
            module,
            "label",
            name,
            ir.Constant(ir.ArrayType(BYTE, len(data)), data),
        )
        entries.append(ir.Constant(ENTRY, [label, descriptor(module, item)]))
    key = json.dumps([(name, item.identity) for name, item in fields])
    table = ir.Constant(ir.ArrayType(ENTRY, len(entries)), entries)
    return intern(
        module,
        "schema",
        key,
        ir.Constant.literal_struct([ir.Constant(COUNT, len(entries)), table]),
    )


@private
@typechecked
def lower_metadata_query(
    visitor: VisitorCore,
    node: astx.CollectionLength | astx.SubscriptExpr | astx.FieldAccess,
) -> bool:
    """
    title: Read immutable metadata using the operation selected by analysis.
    parameters:
      visitor: Active LLVM visitor.
      node: Checked count, lookup or nullability query.
    returns: Whether this operation used schema metadata.
    """
    info = getattr(node, "semantic", None)
    if not isinstance(info, SemanticInfo) or info.metadata_query is None:
        return False
    base = node.base if isinstance(node, astx.CollectionLength) else node.value
    visitor.visit(base)
    pointer = require_lowered_value(
        safe_pop(visitor.result_stack), node=base, context="metadata"
    )
    builder = visitor._llvm.ir_builder
    if info.metadata_query == "nullable":
        flag = builder.load(builder.bitcast(pointer, POINTER))
        visitor.result_stack.append(
            builder.icmp_unsigned("!=", flag, ir.Constant(BYTE, 0))
        )
        return True
    schema = builder.bitcast(pointer, SCHEMA.as_pointer())
    zero = ir.Constant(ir.IntType(32), 0)
    count = builder.load(builder.gep(schema, [zero, zero]))
    if info.metadata_query == "count":
        visitor.result_stack.append(count)
        return True
    assert isinstance(node, astx.SubscriptExpr)
    visitor.visit(node.index)
    key = require_lowered_value(
        safe_pop(visitor.result_stack), node=node.index, context="schema key"
    )
    start = builder.block
    loop = builder.function.append_basic_block("schema.search")
    builder.branch(loop)
    builder.position_at_end(loop)
    index = builder.phi(COUNT)
    index.add_incoming(ir.Constant(COUNT, 0), start)
    visitor._guard_runtime_condition(
        node,
        builder.icmp_unsigned("<", index, count),
        code="ARX-RUNTIME-SCHEMA-001",
        message="unknown schema key",
        block_name="schema.lookup",
        exception_role="KeyError",
    )
    one = ir.Constant(ir.IntType(32), 1)
    entry = builder.gep(schema, [zero, one, index])
    label = builder.load(builder.gep(entry, [zero, zero]))
    equal = builder.call(
        visitor._create_string_equals_function(), [label, key]
    )
    next_index = builder.add(index, ir.Constant(COUNT, 1))
    index.add_incoming(next_index, builder.block)
    found = builder.function.append_basic_block("schema.found")
    builder.cbranch(equal, found, loop)
    builder.position_at_end(found)
    visitor.result_stack.append(builder.load(builder.gep(entry, [zero, one])))
    return True
