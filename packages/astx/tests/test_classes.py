"""
title: Tests for classes statements.
"""

import pytest

from typeguard import TypeCheckError

import astx

from astx.base import DataType
from astx.blocks import Block
from astx.callables import Arguments, FunctionDef, FunctionPrototype
from astx.classes import (
    ClassDeclStmt,
    ClassDefStmt,
    EnumDeclStmt,
    StructDeclStmt,
    StructDefStmt,
)
from astx.data import Variable, VariableDeclaration
from astx.literals import LiteralInt32
from astx.types.base import AnyType
from astx.viz import visualize_image


def test_class_decl() -> None:
    """
    title: Test `ClassDeclStmt` class.
    """
    # Decorators
    decorator1 = Variable(name="decorator_one")

    # Create a class declaration
    class_decl = ClassDeclStmt(
        name="MyClass",
        decorators=[decorator1],
        is_abstract=True,
    )

    assert str(class_decl)
    assert class_decl.get_struct()
    assert class_decl.get_struct(simplified=True)
    visualize_image(class_decl.get_struct())


def test_class_def() -> None:
    """
    title: Test `ClassDefStmt` class.
    """
    # class attribute
    var_decl = VariableDeclaration(
        name="my_variable",
        type_=DataType(),
        value=LiteralInt32(10),
    )

    # class method
    prototype = FunctionPrototype(
        name="my_method",
        args=Arguments(),
        return_type=AnyType(),
    )

    method = FunctionDef(
        prototype=prototype,
        body=Block(),
    )

    # Create a class definition
    class_def = ClassDefStmt(
        name="MyClass",
        attributes=[var_decl],
        methods=[method],
    )

    assert str(class_def)
    assert class_def.get_struct()
    assert class_def.get_struct(simplified=True)
    visualize_image(class_def.get_struct())


def test_enum_decl() -> None:
    """
    title: Test `EnumDeclStmt` class.
    """
    # Enum attributes
    var_r = VariableDeclaration(
        name="RED",
        type_=DataType(),
        value=LiteralInt32(1),
    )

    var_g = VariableDeclaration(
        name="GREEN",
        type_=DataType(),
        value=LiteralInt32(2),
    )

    var_b = VariableDeclaration(
        name="BLUE",
        type_=DataType(),
        value=LiteralInt32(3),
    )

    # Create an enum declaration
    enum_decl = EnumDeclStmt(
        name="Color",
        attributes=[var_r, var_g, var_b],
    )

    assert str(enum_decl)
    assert enum_decl.get_struct()
    assert enum_decl.get_struct(simplified=True)
    visualize_image(enum_decl.get_struct())


def test_struct_decl() -> None:
    """
    title: Test `StructDeclStmt` class.
    """
    # Define struct attributes
    attr1 = VariableDeclaration(name="id", type_=DataType())
    attr2 = VariableDeclaration(name="value", type_=DataType())

    # create decorator
    decorator1 = Variable(name="decorator_one")

    # Create struct declaration
    struct_decl = StructDeclStmt(
        name="DataPoint",
        attributes=[attr1, attr2],
        decorators=[decorator1],
    )

    assert str(struct_decl)
    assert struct_decl.get_struct()
    assert struct_decl.get_struct(simplified=True)
    visualize_image(struct_decl.get_struct())


def test_struct_def() -> None:
    """
    title: Test `StructDefStmt` class.
    """
    # Define struct fields
    attr1 = VariableDeclaration(name="id", type_=DataType())

    attr2 = VariableDeclaration(name="value", type_=DataType())

    # create decorator
    decorator1 = Variable(name="decorator_one")

    # Create struct declaration
    struct_def = StructDefStmt(
        name="DataPoint",
        attributes=[attr1, attr2],
        decorators=[decorator1],
    )

    assert str(struct_def)
    assert struct_def.get_struct()
    assert struct_def.get_struct(simplified=True)
    visualize_image(struct_def.get_struct())


def test_annotation_contract_structure() -> None:
    """
    title: Distinguish a class contract from its ordinary base classes.
    """
    loc = astx.SourceLocation(4, 2)
    ref = astx.AnnotationContractDecl(
        "Entry",
        (
            astx.AnnotationPattern(
                (astx.AnnotationSlot("LOCAL", "Any", "required", loc),)
            ),
        ),
        loc=loc,
    )
    cls = astx.ClassDefStmt(
        "Entry", annotation_contract=ref, bases=[astx.ClassType("Parent")]
    )
    structure = str(cls.get_struct(simplified=True))
    assert "LOCAL" in structure
    assert "Parent" in structure
    assert ref.loc is loc
    with pytest.raises(ValueError, match="nonempty path"):
        astx.AnnotationName((), loc=loc)


def test_nested_value_slot_structure() -> None:
    """
    title: Preserve nested slot constraints and cardinality in AST output.
    """
    loc = astx.SourceLocation(2, 1)
    dims = astx.AnnotationSlot("dims", "Value", "+", loc, (), astx.Int64())
    group = astx.AnnotationSlot(None, "Group", "required", loc, (dims,))
    pattern = astx.AnnotationPattern((group,))
    decl = astx.AnnotationContractDecl("Shape", (pattern,), loc=loc)
    text = str(decl.get_struct(simplified=True))
    assert group.render() in text
    assert "Value[Int64]+" in group.render()
    with pytest.raises(ValueError, match="aligned labels"):
        astx.AnnotationGroup((astx.Int64(),), (), loc=loc)


def test_application_preserves_field_names_and_ellipsis() -> None:
    """
    title: Keep field labels and literal ellipsis observable to AST consumers.
    """
    loc = astx.SourceLocation(1, 1)
    end = astx.SourceLocation(1, 16)
    target = astx.AnnotationName(("Shape",), loc=loc)
    marker = astx.AnnotationEllipsis(loc=loc)
    application = astx.AnnotationApply(
        target,
        (astx.Int32(), marker),
        loc=loc,
        labels=("id", None),
        end_loc=end,
    )
    structure = str(application.get_struct(simplified=True))
    assert "id" in structure and "..." in structure
    assert application.end_loc is end and marker.loc is loc
    with pytest.raises(ValueError, match="aligned labels"):
        astx.AnnotationApply(target, (marker,), loc=loc, labels=())


def test_class_parameters_require_declarations() -> None:
    """
    title: Reject contract selectors at both public class constructors.
    """
    loc = astx.SourceLocation(1, 1)
    selector = astx.AnnotationName(("Contract",), loc=loc)
    with pytest.raises(TypeCheckError):
        astx.ClassDefStmt("Body", annotation_contract=selector)  # type: ignore[arg-type]
    with pytest.raises(TypeCheckError):
        astx.ClassInterfaceDecl(
            "Interface", methods=(), annotation_contract=selector, loc=loc
        )  # type: ignore[arg-type]
