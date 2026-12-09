"""
title: Declaration class-member resolution helpers.
summary: Resolve declared and effective class members, then finish
  class-definition analysis from the normalized declaration metadata.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, cast

import astx

from public import private

from irx.analysis.annotations import validate_explicit_fields
from irx.analysis.class_lifecycle import (
    COPY_HOOK,
    INITIALIZER_HOOK,
    ITER_HOOK,
    LIFECYCLE_HOOKS,
    NEXT_HOOK,
    field_resource,
    unsupported_class_field,
    validate_file_fields,
    validate_hook,
)
from irx.analysis.collection_base import CollectionBaseField
from irx.analysis.handlers._declarations.class_methods import (
    IMPLICIT_METHOD_RECEIVER_NAME,
    DeclarationClassMethodVisitorMixin,
)
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.inference import resolve_initializer_type
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import (
    ClassMemberKind,
    ClassMemberResolutionKind,
    FailedInferenceType,
    FunctionSignature,
    OwnershipKind,
    OwnershipTransferKind,
    ResourceKind,
    SemanticClass,
    SemanticClassMember,
    SemanticClassMemberResolution,
)
from irx.analysis.types import CLASS_RESOURCES
from irx.analysis.validation import validate_assignment
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer


@typechecked
class DeclarationClassMemberVisitorMixin(DeclarationClassMethodVisitorMixin):
    """
    title: Declaration class-member resolution helpers.
    """

    def _resolve_declared_class_members(
        self,
        class_: SemanticClass,
        mro: tuple[SemanticClass, ...],
    ) -> tuple[SemanticClassMember, ...]:
        """
        title: Resolve the declared member set for one class.
        parameters:
          class_: Class being processed.
          mro: Mro.
        returns: Resolved the declared member set for one class.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        if not validate_explicit_fields(
            class_.declaration, self.context, class_.module_key
        ):
            return ()
        attribute_names: set[str] = set()
        method_groups: dict[str, list[SemanticClassMember]] = {}
        members: list[SemanticClassMember] = []
        ancestor_attributes = self._ancestor_declared_attributes(mro)
        ancestor_methods = self._ancestor_declared_method_groups(mro)

        for attribute in class_.declaration.attributes:
            if attribute.name in LIFECYCLE_HOOKS:
                self.context.diagnostics.add(
                    f"class member '{attribute.name}' is reserved for a "
                    "lifecycle method, not a field",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
                )
                continue
            if attribute.name in {
                COPY_HOOK.name,
                ITER_HOOK.name,
                NEXT_HOOK.name,
            }:
                self.context.diagnostics.add(
                    f"{attribute.name} is reserved for a method",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
                )
                continue
            if (
                attribute.name in attribute_names
                or attribute.name in method_groups
            ):
                self.context.diagnostics.add(
                    (
                        f"Class member '{attribute.name}' already defined "
                        f"in '{class_.name}'"
                    ),
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            attribute_names.add(attribute.name)
            if isinstance(attribute, astx.BorrowDeclaration):
                self.context.diagnostics.add(
                    "borrow bindings are supported only as local variables",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                continue
            inferred = isinstance(attribute.type_, astx.InferredType)
            attribute_type: astx.DataType | None
            if inferred:
                # Layout precedes the constructor's locals and ownership scope.
                # Runtime inference needs a separate initializer-typing pass.
                if not isinstance(attribute.value, astx.Literal):
                    self.context.diagnostics.add(
                        "Field inference requires a literal initializer; "
                        "provide an explicit field type for "
                        "runtime initialization",
                        node=attribute,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                    attribute_type = FailedInferenceType()
                else:
                    with self.context.in_class(class_):
                        attribute_type = resolve_initializer_type(
                            cast(SemanticAnalyzerCore, self), attribute
                        )
                    if attribute_type is None:
                        continue
                self._set_type(attribute, attribute_type)
            else:
                attribute_type = self._resolve_declared_type(
                    attribute.type_,
                    node=attribute,
                    unknown_message="Unknown attribute type '{name}'",
                )
            is_constant = attribute.mutability == astx.MutabilityKind.constant
            has_storage_type = not isinstance(
                attribute_type, FailedInferenceType
            )
            if isinstance(
                attribute_type, (astx.TypeDescriptorType, astx.SchemaMapType)
            ) and (
                attribute.value is None
                or isinstance(attribute.value, astx.Undefined)
            ):
                self.context.diagnostics.add(
                    "metadata fields require an explicit initializer",
                    node=attribute,
                )
            resource = field_resource(attribute_type)
            if self._attribute_is_static(attribute) and resource in {
                ResourceKind.FILE,
                ResourceKind.LIST,
                *CLASS_RESOURCES,
            }:
                self.context.diagnostics.add(
                    "owning static class fields are unsupported",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            if (
                isinstance(attribute, CollectionBaseField)
                or resource is ResourceKind.LIST
            ):
                pass
            elif isinstance(
                attribute_type,
                (astx.ListType, astx.Bytes, astx.RuntimeSetType),
            ):
                self.context.diagnostics.add(
                    f"class field '{class_.name}.{attribute.name}' cannot "
                    "own dynamic list storage in this lifecycle subset",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            elif unsupported_class_field(attribute_type):
                self.context.diagnostics.add(
                    "this resource kind has no class-field ownership ABI",
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            if (
                has_storage_type
                and self._attribute_is_static(attribute)
                and attribute.value is not None
                and not isinstance(
                    attribute.value,
                    astx.Undefined,
                )
            ):
                with self.context.in_class(class_):
                    if not inferred:
                        contextualize_literal(attribute.value, attribute_type)
                        self.visit(attribute.value)
                if self._require_value_expression(
                    attribute.value,
                    context=(
                        f"Initializer for '{class_.name}.{attribute.name}'"
                    ),
                ):
                    validate_assignment(
                        self.context.diagnostics,
                        target_name=f"{class_.name}.{attribute.name}",
                        target_type=attribute_type,
                        value_type=self._expr_type(attribute.value),
                        node=attribute,
                    )
                initializer_ownership = resource_ownership(attribute.value)
                if (
                    self._attribute_is_static(attribute)
                    and initializer_ownership is not None
                    and initializer_ownership.kind is OwnershipKind.OWNED
                ):
                    self.context.diagnostics.add(
                        f"class field '{class_.name}.{attribute.name}' "
                        "cannot own static runtime-managed storage",
                        node=attribute.value,
                        code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    )
            if (
                has_storage_type
                and not self._attribute_is_static(attribute)
                and attribute.value is not None
            ):
                owned = resource_ownership(attribute.value)
                if owned is not None and owned.kind is OwnershipKind.OWNED:
                    self._set_resource_ownership(
                        attribute.value,
                        replace(
                            owned, transfer_kind=OwnershipTransferKind.MOVE
                        ),
                    )
            if (
                has_storage_type
                and is_constant
                and (
                    attribute.value is None
                    or isinstance(attribute.value, astx.Undefined)
                )
            ):
                self.context.diagnostics.add(
                    (
                        "Constant attribute "
                        f"'{class_.name}.{attribute.name}' "
                        "requires an initializer"
                    ),
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
                )
            if (
                has_storage_type
                and self._attribute_is_static(attribute)
                and not self._static_initializer_is_supported(attribute.value)
            ):
                self.context.diagnostics.add(
                    (
                        "Static attribute "
                        f"'{class_.name}.{attribute.name}' requires "
                        "a literal initializer or default construction"
                    ),
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if (
                attribute.name in ancestor_attributes
                or attribute.name in ancestor_methods
            ):
                self.context.diagnostics.add(
                    (
                        f"Class '{class_.name}' cannot redeclare inherited "
                        f"member '{attribute.name}'"
                    ),
                    node=attribute,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            members.append(
                self.factory.make_class_member(
                    class_,
                    name=attribute.name,
                    kind=ClassMemberKind.ATTRIBUTE,
                    declaration=attribute,
                    visibility=attribute.visibility,
                    is_static=self._attribute_is_static(attribute),
                    is_constant=is_constant,
                    is_mutable=not is_constant,
                    type_=attribute_type,
                )
            )

        for method in class_.declaration.methods:
            validate_hook(cast(SemanticAnalyzerCore, self), method, class_)
            if method.name in LIFECYCLE_HOOKS and method_groups.get(
                method.name
            ):
                self.context.diagnostics.add(
                    "lifecycle hooks cannot be overloaded",
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            if method.name in attribute_names:
                self.context.diagnostics.add(
                    (
                        f"Class member '{method.name}' already defined in "
                        f"'{class_.name}'"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            template_params = astx.get_template_params(method.prototype)
            for parameter in template_params:
                self._resolve_declared_type(
                    parameter.bound, node=method, storage_required=False
                )
            if method.prototype.template_contract is None:
                for argument in method.prototype.args.nodes:
                    if argument.pack is not None:
                        self.context.diagnostics.add(
                            "method pack requires a matching class annotation",
                            node=argument,
                        )
                    self._resolve_declared_type(argument.type_, node=argument)
                self._resolve_declared_type(
                    method.prototype.return_type,
                    node=method,
                )
            signature = self._normalize_class_method_signature(class_, method)
            is_static = self._method_is_static(method)
            is_abstract = self._method_is_abstract(method)
            if method.name == COPY_HOOK.name and not self.valid_copy_hook(
                class_, method, signature, is_static=is_static
            ):
                continue
            if method.name in {ITER_HOOK.name, NEXT_HOOK.name}:
                if not self.valid_iteration_hook(
                    method, signature, is_static=is_static
                ):
                    continue
            call_key = self._method_call_key_from_signature(
                method.name,
                signature,
                is_static=is_static,
                template_params=template_params,
            )
            signature_key = self._method_signature_key(
                method.name, signature, call_key=call_key
            )
            keyword_only = [
                f"{index}:{arg.keyword_label or arg.name}"
                for index, arg in enumerate(method.prototype.args)
                if arg.keyword_only
            ]
            positional_only = [
                str(i)
                for i, arg in enumerate(method.prototype.args)
                if arg.positional_only
            ]
            if positional_only:
                signature_key += "/" + ",".join(positional_only)
            if keyword_only:
                signature_key += "[" + ",".join(keyword_only) + "]"
            if not is_static and any(
                argument.name == IMPLICIT_METHOD_RECEIVER_NAME
                for argument in method.prototype.args.nodes
            ):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot declare parameter '"
                        f"{IMPLICIT_METHOD_RECEIVER_NAME}'"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            if is_abstract and (
                method.prototype.visibility is astx.VisibilityKind.private
            ):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot be both abstract and private"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if is_abstract and astx.is_template_node(method.prototype):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot be both abstract and templated"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if is_abstract and len(method.body.nodes) > 0:
                self.context.diagnostics.add(
                    (
                        f"Abstract class method "
                        f"'{class_.name}.{method.name}' must not declare "
                        "a body"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            local_group = method_groups.setdefault(method.name, [])
            if any(
                existing.is_static != is_static for existing in local_group
            ):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot mix static and instance overloads"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            if any(
                self._member_call_key(existing) == call_key
                for existing in local_group
            ):
                if any(
                    existing.signature_key == signature_key
                    for existing in local_group
                ):
                    self.context.diagnostics.add(
                        (
                            f"Class method '{class_.name}.{method.name}' "
                            "already defines this exact signature"
                        ),
                        node=method,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                else:
                    self.context.diagnostics.add(
                        (
                            f"Class method '{class_.name}.{method.name}' "
                            "cannot overload only by return type"
                        ),
                        node=method,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                continue
            if method.name in ancestor_attributes:
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot override inherited attribute "
                        f"'{method.name}'"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            inherited_methods = (
                ()
                if method.name in LIFECYCLE_HOOKS
                else ancestor_methods.get(method.name, ())
            )
            if any(
                inherited.is_static != is_static
                for inherited in inherited_methods
            ):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "changes static/instance status across "
                        "inheritance"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            inherited_same_call = tuple(
                inherited
                for inherited in inherited_methods
                if self._member_call_key(inherited) == call_key
            )
            inherited_same_signature = tuple(
                inherited
                for inherited in inherited_same_call
                if inherited.signature_key == signature_key
            )
            if inherited_same_call and not inherited_same_signature:
                detail = (
                    "cannot overload inherited methods only by return type"
                )
                if keyword_only or any(
                    isinstance(candidate.declaration, astx.FunctionDef)
                    and any(
                        arg.keyword_only
                        for arg in candidate.declaration.prototype.args
                    )
                    for candidate in inherited_same_call
                ):
                    detail = (
                        "must preserve the inherited return type and "
                        "keyword-only parameters"
                    )
                self.context.diagnostics.add(
                    (f"Class method '{class_.name}.{method.name}' {detail}"),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            if any(
                self._visibility_rank(method.prototype.visibility)
                < self._visibility_rank(inherited.visibility)
                for inherited in inherited_same_signature
            ):
                self.context.diagnostics.add(
                    (
                        f"Class method '{class_.name}.{method.name}' "
                        "cannot reduce visibility when overriding "
                        f"'{method.name}'"
                    ),
                    node=method,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            lowered_function = self._make_lowered_method_function(
                class_,
                method,
                signature,
                is_static=is_static,
                signature_key=signature_key,
            )
            member = self.factory.make_class_member(
                class_,
                name=method.name,
                kind=ClassMemberKind.METHOD,
                declaration=method,
                visibility=method.prototype.visibility,
                is_static=is_static,
                is_abstract=is_abstract,
                is_constant=True,
                is_mutable=False,
                signature=signature,
                signature_key=signature_key,
                overrides=(
                    inherited_same_signature[0].qualified_name
                    if inherited_same_signature
                    else None
                ),
                lowered_function=lowered_function,
            )
            self._set_class(method.prototype, class_)
            self._set_class(method, class_)
            self._set_function(method.prototype, lowered_function)
            self._set_function(method, lowered_function)
            self._set_type(method.prototype, None)
            self._set_type(method, None)
            local_group.append(member)
            members.append(member)

        return tuple(members)

    @private
    def valid_copy_hook(
        self,
        class_: SemanticClass,
        method: astx.FunctionDef,
        signature: FunctionSignature,
        *,
        is_static: bool,
    ) -> bool:
        """
        title: Require an instance copy hook with its own nominal return type.
        parameters:
          class_: Class declaring the hook.
          method: Copy hook declaration.
          signature: Resolved visible signature.
          is_static: Whether the hook lacks an instance receiver.
        returns: Whether the declaration satisfies the copy protocol.
        """
        result = signature.return_type
        if (
            not is_static
            and not signature.parameters
            and not signature.is_extern
            and not signature.is_variadic
            and not astx.is_template_node(method.prototype)
            and isinstance(result, astx.ClassType)
            and result.qualified_name == class_.qualified_name
        ):
            return True
        self.context.diagnostics.add(
            f"copy hook must be an instance method "
            f"'__copy__(self) -> {class_.name}' without additional "
            "parameters, templates, or an extern declaration",
            node=method,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return False

    @private
    def valid_iteration_hook(
        self,
        method: astx.FunctionDef,
        signature: FunctionSignature,
        *,
        is_static: bool,
    ) -> bool:
        """
        title: Validate the public instance shape of an iteration hook.
        parameters:
          method: Hook declaration.
          signature: Visible signature without the receiver.
          is_static: Whether the hook lacks an instance receiver.
        returns: Whether the declaration satisfies the protocol.
        """
        result = signature.return_type
        if (
            not is_static
            and not signature.parameters
            and not signature.is_extern
            and not signature.is_variadic
            and not astx.is_template_node(method.prototype)
            and method.prototype.visibility is astx.VisibilityKind.public
            and (
                isinstance(result, astx.ClassType)
                if method.name == ITER_HOOK.name
                else not isinstance(result, astx.NoneType)
            )
        ):
            return True
        expected = (
            "an iterator class"
            if method.name == ITER_HOOK.name
            else "an item type"
        )
        self.context.diagnostics.add(
            f"'{method.name}' must be a public instance method with only "
            f"self, returning {expected}",
            node=method,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return False

    def _resolve_effective_class_members(
        self,
        class_: SemanticClass,
        mro: tuple[SemanticClass, ...],
        declared_member_table: dict[str, SemanticClassMember],
        declared_method_groups: dict[str, tuple[SemanticClassMember, ...]],
    ) -> tuple[
        dict[str, SemanticClassMember],
        dict[str, tuple[SemanticClassMember, ...]],
        dict[str, SemanticClassMemberResolution],
        dict[str, tuple[SemanticClassMemberResolution, ...]],
    ]:
        """
        title: Resolve the effective class members for one class.
        parameters:
          class_: Class being processed.
          mro: Mro.
          declared_member_table: Declared member table.
          declared_method_groups: Declared method groups.
        returns: Resolved the effective class members for one class.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        ancestor_attributes = self._ancestor_declared_attributes(mro)
        ancestor_methods = self._ancestor_declared_method_groups(mro)
        effective_member_table: dict[str, SemanticClassMember] = {}
        effective_method_groups: dict[
            str, tuple[SemanticClassMember, ...]
        ] = {}
        member_resolution: dict[str, SemanticClassMemberResolution] = {}
        method_resolution: dict[
            str, tuple[SemanticClassMemberResolution, ...]
        ] = {}

        for name, member in declared_member_table.items():
            if member.kind is not ClassMemberKind.ATTRIBUTE:
                continue
            inherited_candidates = ancestor_attributes.get(name, ())
            member_resolution[name] = SemanticClassMemberResolution(
                name=name,
                kind=ClassMemberResolutionKind.DECLARED,
                selected=member,
                candidates=(member, *inherited_candidates),
            )
            effective_member_table[name] = member

        for name, candidates in ancestor_attributes.items():
            if (
                name in effective_member_table
                or name in declared_method_groups
            ):
                continue
            if name in ancestor_methods:
                owner_names = ", ".join(
                    member.owner_name
                    for member in (*candidates, *ancestor_methods[name])
                )
                self.context.diagnostics.add(
                    (
                        f"Class '{class_.name}' inherits conflicting "
                        f"members named '{name}' from {owner_names}"
                    ),
                    node=class_.declaration,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            if len(candidates) != 1:
                owner_names = ", ".join(
                    member.owner_name for member in candidates
                )
                self.context.diagnostics.add(
                    (
                        f"Class '{class_.name}' inherits ambiguous "
                        f"attribute '{name}' from {owner_names}"
                    ),
                    node=class_.declaration,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            effective_member_table[name] = candidates[0]
            member_resolution[name] = SemanticClassMemberResolution(
                name=name,
                kind=ClassMemberResolutionKind.INHERITED,
                selected=candidates[0],
                candidates=candidates,
            )

        method_name_order = list(declared_method_groups)
        for name in ancestor_methods:
            if name not in method_name_order:
                method_name_order.append(name)

        for name in method_name_order:
            if name in LIFECYCLE_HOOKS:
                continue
            local_group = declared_method_groups.get(name, ())
            inherited_candidates = ancestor_methods.get(name, ())
            if not local_group and not inherited_candidates:
                continue
            if name in ancestor_attributes and not local_group:
                owner_names = ", ".join(
                    member.owner_name
                    for member in (
                        *ancestor_attributes[name],
                        *inherited_candidates,
                    )
                )
                self.context.diagnostics.add(
                    (
                        f"Class '{class_.name}' inherits conflicting "
                        f"members named '{name}' from {owner_names}"
                    ),
                    node=class_.declaration,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue
            staticness = {
                member.is_static
                for member in (*local_group, *inherited_candidates)
            }
            if len(staticness) > 1:
                self.context.diagnostics.add(
                    (
                        f"Class '{class_.name}' inherits incompatible "
                        f"static and instance methods named '{name}'"
                    ),
                    node=class_.declaration,
                    code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                )
                continue

            inherited_by_call: dict[str, list[SemanticClassMember]] = {}
            inherited_call_order: list[str] = []
            for member in inherited_candidates:
                call_key = self._member_call_key(member)
                if call_key not in inherited_by_call:
                    inherited_call_order.append(call_key)
                    inherited_by_call[call_key] = []
                inherited_by_call[call_key].append(member)

            selected_group: list[SemanticClassMember] = []
            resolutions: list[SemanticClassMemberResolution] = []
            local_call_keys: set[str] = set()
            for member in local_group:
                call_key = self._member_call_key(member)
                local_call_keys.add(call_key)
                inherited_same_call = tuple(
                    inherited_by_call.get(call_key, ())
                )
                if inherited_same_call and any(
                    candidate.signature_key != member.signature_key
                    for candidate in inherited_same_call
                ):
                    self.context.diagnostics.add(
                        (
                            f"Class method '{class_.name}.{member.name}' "
                            "conflicts with inherited call signatures"
                        ),
                        node=member.declaration,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                    continue
                resolution_kind = (
                    ClassMemberResolutionKind.OVERRIDE
                    if inherited_same_call
                    else ClassMemberResolutionKind.DECLARED
                )
                resolutions.append(
                    SemanticClassMemberResolution(
                        name=name,
                        kind=resolution_kind,
                        selected=member,
                        candidates=(member, *inherited_same_call),
                        signature_key=member.signature_key,
                    )
                )
                selected_group.append(member)

            for call_key in inherited_call_order:
                if call_key in local_call_keys:
                    continue
                candidates = tuple(inherited_by_call[call_key])
                if (
                    len({candidate.signature_key for candidate in candidates})
                    > 1
                ):
                    owner_names = ", ".join(
                        candidate.owner_name for candidate in candidates
                    )
                    self.context.diagnostics.add(
                        (
                            f"Class '{class_.name}' inherits conflicting "
                            f"methods named '{name}' from {owner_names}"
                        ),
                        node=class_.declaration,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                    continue
                dominant = self._dominant_inherited_method(candidates)
                if dominant is None:
                    owner_names = ", ".join(
                        candidate.owner_name for candidate in candidates
                    )
                    self.context.diagnostics.add(
                        (
                            f"Class '{class_.name}' inherits conflicting "
                            f"methods named '{name}' from {owner_names}"
                        ),
                        node=class_.declaration,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                    continue
                resolutions.append(
                    SemanticClassMemberResolution(
                        name=name,
                        kind=ClassMemberResolutionKind.INHERITED,
                        selected=dominant,
                        candidates=candidates,
                        signature_key=dominant.signature_key,
                    )
                )
                selected_group.append(dominant)

            if not selected_group:
                continue
            effective_method_groups[name] = tuple(selected_group)
            method_resolution[name] = tuple(resolutions)
            if len(selected_group) == 1:
                effective_member_table[name] = selected_group[0]
                member_resolution[name] = resolutions[0]

        return (
            effective_member_table,
            effective_method_groups,
            member_resolution,
            method_resolution,
        )

    def _resolve_class_structure(
        self,
        class_: SemanticClass,
    ) -> SemanticClass:
        """
        title: Resolve one class declaration up to structural metadata.
        parameters:
          class_: Class being processed.
        returns: Resolved one class declaration up to structural metadata.
        """
        with self.context.in_module(class_.module_key):
            return self.resolve_class_structure_in_module(class_)

    def resolve_class_structure_in_module(
        self, class_: SemanticClass
    ) -> SemanticClass:
        """
        title: Resolve structural members in the declaring module's
          namespace.
        parameters:
          class_: Class being processed.
        returns: Resolved structural members in the declaring module's
          namespace.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        current = self.context.get_class(class_.module_key, class_.name)
        if current is None:
            current = class_
            self.context.register_class(current)
        if current.is_structurally_resolved:
            return current

        active_stack = self._class_resolution_stack()
        if any(
            item.qualified_name == current.qualified_name
            for item in active_stack
        ):
            cycle_names = " -> ".join(
                [item.name for item in active_stack] + [current.name]
            )
            self.context.diagnostics.add(
                f"inheritance cycle is invalid: {cycle_names}",
                node=current.declaration,
                code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
            )
            return current

        active_stack.append(current)
        try:
            bases = self._resolve_class_bases(current)
            from irx.analysis.builtin_file import (  # noqa: PLC0415
                is_native_file_class,
            )

            if any(
                is_native_file_class(cast(SemanticAnalyzerCore, self), base)
                for base in bases
            ):
                self.context.diagnostics.add(
                    "subclassing builtin File is unsupported",
                    node=current.declaration,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            raw_mro = self._compute_class_mro(current, bases)
            resolver = self.context.annotations
            if resolver is not None and len(bases) > 1:
                ancestors: dict[tuple[str, str], str] = {}
                for ancestor in raw_mro[1:]:
                    origin = resolver.origins.get(
                        (ancestor.module_key, ancestor.name)
                    )
                    if (
                        origin
                        and ancestors.setdefault(origin, ancestor.name)
                        != ancestor.name
                    ):
                        self.context.diagnostics.add(
                            "conflicting specializations of ancestor "
                            f"'{origin[1]}'",
                            node=current.declaration,
                            related=resolver.related(origin),
                            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                        )
            mro = (
                current,
                *tuple(
                    self.context.get_class(item.module_key, item.name) or item
                    for item in raw_mro[1:]
                ),
            )
            declared_members = self._resolve_declared_class_members(
                current,
                mro,
            )
            declared_member_table, declared_method_groups = (
                self._declared_member_tables(declared_members)
            )
            updated = replace(
                current,
                bases=bases,
                declared_members=declared_members,
                declared_member_table=declared_member_table,
                declared_method_groups=declared_method_groups,
                inheritance_graph=tuple(
                    ancestor.qualified_name for ancestor in mro[1:]
                ),
                shared_ancestors=self._shared_class_ancestors(bases, mro),
                mro=(current, *mro[1:]),
                is_structurally_resolved=True,
            )
            updated = replace(updated, mro=(updated, *updated.mro[1:]))
            self.context.register_class(updated)
            self.bindings.bind_class(
                updated.name,
                updated,
                node=updated.declaration,
                module_key=updated.module_key,
            )
            self._set_class(updated.declaration, updated)
            return updated
        finally:
            active_stack.pop()

    def _resolve_class_definition(
        self,
        class_: SemanticClass,
    ) -> SemanticClass:
        """
        title: Resolve one class declaration into normalized semantic metadata.
        parameters:
          class_: Class being processed.
        returns: Resolved one class declaration into normalized semantic
          metadata.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        current = self.context.get_class(class_.module_key, class_.name)
        if current is None:
            current = class_
            self.context.register_class(current)
        if current.is_resolved:
            return current

        current = self._resolve_class_structure(current)
        self._finalize_registered_class_layouts()
        return (
            self.context.get_class(current.module_key, current.name) or current
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ClassDefStmt) -> None:
        """
        title: Visit ClassDefStmt nodes.
        parameters:
          node: Syntax node to process.
        """
        class_ = self.registry.register_class(node)
        self.bindings.bind_class(node.name, class_, node=node)
        with self.context.in_class(class_):
            class_ = self._resolve_class_definition(class_)
            if class_.initialization is not None:
                body = astx.Block()
                definition = astx.FunctionDef(
                    astx.FunctionPrototype(
                        INITIALIZER_HOOK.name,
                        astx.Arguments(),
                        astx.NoneType(),
                    ),
                    body,
                )
                signature = self.registry.normalize_function_signature(
                    definition.prototype,
                    definition=definition,
                    validate_ffi=False,
                    validate_main=False,
                )
                context = self._make_lowered_method_function(
                    class_,
                    definition,
                    signature,
                    is_static=False,
                    signature_key="field-initializers",
                )
                with self.context.in_function(context):
                    with self.context.scope("instance_initializers"):
                        self.context.scopes.declare(context.args[0])
                        for (
                            initializer
                        ) in class_.initialization.instance_initializers:
                            if (
                                initializer.owner_qualified_name
                                != class_.qualified_name
                                or initializer.value is None
                            ):
                                continue
                            value = initializer.value
                            body.append(value)
                            contextualize_literal(
                                value, initializer.field.member.type_
                            )
                            self.visit(value)
                            self._semantic(
                                value
                            ).initializer_receiver = context.args[0]
                            validate_assignment(
                                self.context.diagnostics,
                                target_name=initializer.field.member.name,
                                target_type=initializer.field.member.type_,
                                value_type=self._expr_type(value),
                                node=initializer.field.member.declaration,
                            )
                            ownership = resource_ownership(value)
                            if (
                                initializer.field.resource_kind
                                is ResourceKind.LIST
                                and (
                                    ownership is None
                                    or ownership.kind
                                    is not OwnershipKind.OWNED
                                )
                            ):
                                self.context.diagnostics.add(
                                    "list field initializer requires "
                                    "an owned list",
                                    node=value,
                                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                                )
                            if (
                                ownership is not None
                                and ownership.kind is OwnershipKind.OWNED
                            ):
                                self._set_resource_ownership(
                                    value,
                                    replace(
                                        ownership,
                                        transfer_kind=OwnershipTransferKind.MOVE,
                                    ),
                                )
                validate_hook(
                    cast(SemanticAnalyzerCore, self), definition, class_
                )
        with self.context.in_class(class_):
            for member in class_.declared_members:
                if member.kind is not ClassMemberKind.METHOD:
                    continue
                self._analyze_class_method_body(class_, member)
        validate_file_fields(cast(SemanticAnalyzerCore, self), class_)
        self._set_class(node, class_)
        self._set_type(node, None)
