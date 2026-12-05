"""
title: Module-level visitor mixins for llvmliteir.
"""

from typing import TYPE_CHECKING, cast

import astx

from llvmlite import ir

from irx.analysis.resolved_nodes import SemanticClass, StaticMetadata
from irx.builder.core import (
    VisitorCore,
    semantic_class_key,
    semantic_class_name,
    semantic_struct_key,
    semantic_struct_name,
)
from irx.builder.diagnostics import require_semantic_metadata
from irx.builder.lowering.classes import ClassVisitorMixin
from irx.builder.lowering.metadata import metadata_constant
from irx.builder.types import is_fp_type, is_int_type
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@typechecked
class ModuleVisitorMixin(ClassVisitorMixin):
    """
    title: Lower modules and imported declarations to LLVM.
    visibility: internal
    """

    def _default_global_initializer(self, llvm_type: ir.Type) -> ir.Constant:
        """
        title: Return one zero or null global initializer.
        parameters:
          llvm_type: Type of LLVM.
        returns: One zero or null global initializer.
        """
        if is_int_type(llvm_type):
            return ir.Constant(llvm_type, 0)
        if is_fp_type(llvm_type):
            return ir.Constant(llvm_type, 0.0)
        return ir.Constant(llvm_type, None)

    def _literal_global_initializer(
        self,
        value: astx.AST | None,
        llvm_type: ir.Type,
    ) -> ir.Constant:
        """
        title: Return one constant initializer for a static class attribute.
        parameters:
          value: Value to process.
          llvm_type: Type of LLVM.
        returns: One constant initializer for a static class attribute.
        """
        if value is None or isinstance(value, astx.Undefined):
            return self._default_global_initializer(llvm_type)
        if isinstance(value, StaticMetadata):
            return metadata_constant(self._llvm.module, value)
        if isinstance(value, (astx.LiteralInteger, astx.LiteralFloat)):
            semantic = require_semantic_metadata(
                getattr(value, "semantic", None),
                node=value,
                metadata="semantic",
                context="global numeric literal",
            )
            constant = require_semantic_metadata(
                semantic.numeric_constant,
                node=value,
                metadata="numeric_constant",
                context="global numeric literal",
            )
            return ir.Constant(llvm_type, constant)
        if isinstance(value, astx.LiteralBoolean):
            return ir.Constant(llvm_type, int(value.value))
        if isinstance(
            value,
            (
                astx.LiteralInt8,
                astx.LiteralInt16,
                astx.LiteralInt32,
                astx.LiteralInt64,
                astx.LiteralUInt8,
                astx.LiteralUInt16,
                astx.LiteralUInt32,
                astx.LiteralUInt64,
                astx.LiteralUInt128,
            ),
        ):
            return ir.Constant(llvm_type, int(value.value))
        if isinstance(
            value,
            (
                astx.LiteralFloat16,
                astx.LiteralFloat32,
                astx.LiteralFloat64,
            ),
        ):
            return ir.Constant(llvm_type, float(value.value))
        if isinstance(value, astx.LiteralNone):
            return ir.Constant(llvm_type, None)
        raise Exception(
            "codegen: static class attribute initializers must be literal "
            "constants in phase 6"
        )

    def _dispatch_table_initializer(
        self,
        node: astx.ClassDefStmt,
    ) -> tuple[ir.ArrayType, ir.Constant] | None:
        """
        title: Return one constant dispatch-table initializer when needed.
        parameters:
          node: Syntax node to process.
        returns: One constant dispatch-table initializer when needed.
        """
        semantic = getattr(node, "semantic", None)
        resolved_class = getattr(semantic, "resolved_class", None)
        layout = getattr(resolved_class, "layout", None)
        if layout is None or layout.dispatch_table_size == 0:
            return None
        dispatch_type = ir.ArrayType(
            self._llvm.OPAQUE_POINTER_TYPE,
            layout.dispatch_table_size,
        )
        entries: list[ir.Constant] = []
        for slot_index in range(layout.dispatch_table_size):
            entry = layout.dispatch_slots.get(slot_index)
            if entry is None:
                entries.append(
                    ir.Constant(self._llvm.OPAQUE_POINTER_TYPE, None)
                )
                continue
            function = self._declare_semantic_function(entry.function)
            entries.append(function.bitcast(self._llvm.OPAQUE_POINTER_TYPE))
        return dispatch_type, ir.Constant(dispatch_type, entries)

    def _ensure_identified_type(
        self,
        type_key: str,
        llvm_name: str,
        field_types: list[ir.Type],
    ) -> ir.IdentifiedStructType:
        """
        title: Ensure one identified LLVM type has a body.
        parameters:
          type_key: Type key.
          llvm_name: Name of LLVM.
          field_types: Types of field.
        returns: 'Result of this operation: ensure one identified LLVM type
          has a body.'
        """
        composite_type = self._llvm.module.context.get_identified_type(
            llvm_name
        )
        self.struct_types[type_key] = composite_type
        self.llvm_structs_by_qualified_name[type_key] = composite_type
        if composite_type.is_opaque:
            composite_type.set_body(*field_types)
        return composite_type

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.Module) -> None:
        """
        title: Visit Module nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        self._translate_modules([node])

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.StructDefStmt) -> None:
        """
        title: Visit StructDefStmt nodes.
        parameters:
          node: Syntax node to process.
        """
        struct_key = semantic_struct_key(node, node.name)
        semantic = getattr(node, "semantic", None)
        resolved_struct = getattr(semantic, "resolved_struct", None)
        fields = (
            resolved_struct.fields
            if resolved_struct is not None and resolved_struct.fields
            else ()
        )
        field_types: list[ir.Type] = []
        for field in fields:
            llvm_type = self._llvm_type_for_ast_type(field.type_)
            if llvm_type is None:
                raise Exception(
                    f"codegen: Unknown LLVM type for struct field "
                    f"'{field.name}'."
                )
            field_types.append(llvm_type)

        self._ensure_identified_type(
            struct_key,
            semantic_struct_name(node, node.name),
            field_types,
        )

    def declare_class(self, node: astx.ClassDefStmt) -> None:
        """
        title: Visit ClassDefStmt nodes.
        parameters:
          node: Syntax node to process.
        """
        class_key = semantic_class_key(node, node.name)
        semantic = getattr(node, "semantic", None)
        resolved_class = getattr(semantic, "resolved_class", None)
        layout = getattr(resolved_class, "layout", None)
        initialization = getattr(resolved_class, "initialization", None)
        if layout is None:
            raise Exception("codegen: unresolved class layout.")
        if initialization is None:
            raise Exception("codegen: unresolved class initialization.")

        field_types: list[ir.Type] = [
            self._llvm.OPAQUE_POINTER_TYPE for _ in layout.header_fields
        ]
        for field in layout.instance_fields:
            llvm_type = self._llvm_type_for_ast_type(field.member.type_)
            if llvm_type is None:
                raise Exception(
                    f"codegen: Unknown LLVM type for class field "
                    f"'{field.member.name}'."
                )
            field_types.append(llvm_type)

        self._ensure_identified_type(
            class_key,
            semantic_class_name(node, node.name),
            field_types,
        )

        self.class_field_function(cast(SemanticClass, resolved_class))

        for static_initializer in initialization.static_initializers:
            storage = static_initializer.storage
            llvm_type = self._llvm_type_for_ast_type(storage.member.type_)
            if llvm_type is None:
                raise Exception(
                    f"codegen: Unknown LLVM type for static class field "
                    f"'{storage.member.name}'."
                )
            initializer = self._literal_global_initializer(
                static_initializer.value,
                llvm_type,
            )
            existing = self._llvm.module.globals.get(storage.global_name)
            if existing is None:
                global_var = ir.GlobalVariable(
                    self._llvm.module,
                    llvm_type,
                    name=storage.global_name,
                )
            else:
                global_var = existing
            global_var.linkage = "internal"
            global_var.global_constant = storage.member.is_constant
            global_var.initializer = initializer

        dispatch_table = self._dispatch_table_initializer(node)
        if dispatch_table is not None:
            dispatch_type, dispatch_initializer = dispatch_table
            dispatch_global = self._llvm.module.globals.get(
                layout.dispatch_global_name
            )
            if dispatch_global is None:
                dispatch_global = ir.GlobalVariable(
                    self._llvm.module,
                    dispatch_type,
                    name=layout.dispatch_global_name,
                )
            dispatch_global.linkage = "internal"
            dispatch_global.global_constant = True
            dispatch_global.initializer = dispatch_initializer

    # Plum adds dispatch beyond the Callable type inferred for visit.
    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ClassDefStmt) -> None:
        """
        title: Lower methods after module object layouts are declared.
        parameters:
          node: Syntax node to process.
        """
        self.declare_class(node)
        for method in node.methods:
            if (
                astx.is_template_node(method.prototype)
                or bool(getattr(method.prototype, "is_abstract", False))
                or bool(getattr(method, "is_abstract", False))
            ):
                continue
            self.visit(method)
