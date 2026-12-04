"""
title: Validate native collection declarations against their intrinsic methods.
"""

import astx

from public import private

from irx.analysis.context import SemanticContext
from irx.analysis.sets import ALGEBRA, COMPARISONS, KEYED, UPDATES
from irx.native import BuiltinClassBinding
from irx.typecheck import typechecked


@private
@typechecked
def signature_type(type_: astx.DataType, family: str, element: str) -> str:
    """
    title: Identify the type roles supported by collection method intrinsics.
    parameters:
      type_: Declared method type.
      family: Class name in the declaration scope.
      element: Label of the contract's type slot.
    returns: The corresponding role or an invalid signature marker.
    """
    if isinstance(type_, astx.AnnotationName) and type_.parts == (element,):
        return "element"
    if (
        isinstance(type_, astx.AnnotationApply)
        and type_.target.parts == (family,)
        and len(type_.arguments) == 1
        and isinstance(type_.arguments[0], astx.AnnotationName)
        and type_.arguments[0].parts == (element,)
    ):
        return "self"
    scalar_roles: dict[type[astx.DataType], str] = {
        astx.NoneType: "none",
        astx.Boolean: "bool",
        astx.Int32: "i32",
    }
    return scalar_roles.get(type(type_), "invalid")


@private
@typechecked
def validate_collection_interface(
    binding: BuiltinClassBinding,
    contract: astx.AnnotationContractDecl,
    context: SemanticContext,
    module: str,
) -> bool:
    """
    title: Require an exact correspondence between prototypes and operations.
    parameters:
      binding: Trusted implementation selected by the host.
      contract: Resolved type definition.
      context: Diagnostics for this analysis.
      module: Owning module.
    returns: Whether the complete operation table matches the interface.
    """
    cls = binding.declaration
    slots = (
        contract.alternatives[0].slots
        if len(contract.alternatives) == 1
        else ()
    )
    if (
        len(slots) != 1
        or slots[0].kind != "Any"
        or slots[0].cardinality != "required"
        or not slots[0].name
    ):
        context.diagnostics.add(
            "collection requires one named type slot",
            node=cls,
            module_key=module,
        )
        return False
    element = slots[0].name
    expected = (
        {"append": (("element",), "i32")}
        if binding.family == "list"
        else {
            "clear": ((), "none"),
            "copy": ((), "self"),
            "pop": ((), "element"),
            "is_empty": ((), "bool"),
            **{
                name: (("element",), "bool" if name == "contains" else "none")
                for name in KEYED
            },
            **dict.fromkeys(ALGEBRA, (("&self",), "self")),
            **dict.fromkeys(UPDATES, (("&self",), "none")),
            **dict.fromkeys(
                (name for name in COMPARISONS if name.isidentifier()),
                (("&self",), "bool"),
            ),
        }
    )
    for method in cls.methods:
        parameters = tuple(
            (
                "&"
                if arg.borrow_access is astx.BorrowAccess.read_only
                else "&&"
                if arg.borrow_access
                else ""
            )
            + signature_type(arg.type_, cls.name, element)
            for arg in method.args
        )
        result = signature_type(method.return_type, cls.name, element)
        if (
            expected.pop(method.name, None) != (parameters, result)
            or method.receiver_name != "self"
            or astx.get_template_params(method)
            or method.visibility is not astx.VisibilityKind.public
            or any(
                arg.pack
                or arg.keyword_only
                or not isinstance(arg.default, astx.Undefined)
                for arg in method.args
            )
        ):
            context.diagnostics.add(
                f"invalid intrinsic signature for {cls.name}.{method.name}",
                node=method,
                module_key=module,
            )
            return False
    if expected:
        context.diagnostics.add(
            f"missing intrinsic methods: {', '.join(sorted(expected))}",
            node=cls,
            module_key=module,
        )
        return False
    return True
