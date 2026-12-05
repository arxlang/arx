"""
title: Typed constructor-call modeling independent of language semantics.
"""

import pytest

from typeguard import TypeCheckError

import astx


def test_constructor_arguments_and_location() -> None:
    """
    title: Constructors preserve supplied expressions and source location.
    """
    value = astx.LiteralInt32(7)
    keyword = astx.KeywordArgument("value", value)
    loc = astx.SourceLocation(line=8, col=3)
    call = astx.ClassConstruct(
        "Counter", (value,), keywords=(keyword,), loc=loc
    )
    assert call.args == (value,)
    assert call.keywords == (keyword,)
    assert call.loc == loc
    assert "args" in str(call.get_struct()).lower()
    assert call.get_struct(simplified=True)
    assert str(astx.ClassConstruct("Counter")) == "ClassConstruct[Counter]"


def test_constructor_checks_all_collection_items() -> None:
    """
    title: Invalid constructor arguments fail at the ASTx API boundary.
    """
    with pytest.raises(TypeCheckError):
        astx.ClassConstruct("Counter", (astx.LiteralInt32(1), "bad"))  # type: ignore[arg-type]
    with pytest.raises(TypeCheckError):
        astx.ClassConstruct("Counter", keywords=("bad",))  # type: ignore[arg-type]


def test_namespace_constructor_keyword_model() -> None:
    """
    title: Method syntax preserves constructor keywords without granting
      meaning.
    """
    keyword = astx.KeywordArgument("file", astx.LiteralString("x"))
    call = astx.MethodCall(
        astx.Identifier("io"), "File", [], keywords=(keyword,)
    )
    assert call.keywords == (keyword,)
    assert "keywords" in str(call.get_struct())
    assert call.get_struct(simplified=True)
    with pytest.raises(TypeCheckError):
        astx.MethodCall(
            astx.Identifier("io"),
            "File",
            [],
            keywords=(keyword, "bad"),  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("kind", ["static", "base"])
def test_static_and_base_keywords(kind: str) -> None:
    """
    title: Named values survive static/base model rendering and type
      validation.
    parameters:
      kind: Kind of value or operation.
    """
    keywords = (astx.KeywordArgument("value", astx.LiteralInt32(1)),)
    if kind == "static":
        call = astx.StaticMethodCall("C", "method", [], keywords=keywords)
        with pytest.raises(TypeCheckError):
            astx.StaticMethodCall("C", "method", [], keywords=(*keywords, 1))  # type: ignore[arg-type]
    else:
        call = astx.BaseMethodCall(
            astx.Identifier("self"), "C", "method", [], keywords=keywords
        )
        with pytest.raises(TypeCheckError):
            astx.BaseMethodCall(
                astx.Identifier("self"),
                "C",
                "method",
                [],
                keywords=(*keywords, 1),
            )  # type: ignore[arg-type]
    assert call.keywords == keywords
    assert "keywords" in str(call.get_struct())


def test_function_call_materializes_iterable_once() -> None:
    """
    title: Repeated analysis does not consume or lose generator operands.
    """
    value = astx.LiteralInt32(1)
    call = astx.FunctionCall("f", (item for item in (value,)))
    assert tuple(call.args) == (value,)
    assert tuple(call.args) == (value,)
    with pytest.raises(TypeCheckError):
        astx.FunctionCall("f", (item for item in (value, 1)))  # type: ignore[arg-type]


def test_specialized_base_and_constructor_keep_application() -> None:
    """
    title: Keep qualified static operands separate from runtime arguments.
    """
    loc = astx.SourceLocation(3, 5)
    end = astx.SourceLocation(3, 20)
    args = (astx.Int32(), astx.LiteralInteger(-3))
    application = astx.AnnotationApply(
        astx.AnnotationName(("pkg", "Box"), loc=loc),
        args,
        loc=loc,
        end_loc=end,
    )
    base = astx.SpecializedBase(application)
    assert (
        astx.ClassConstruct(
            "pkg.Box", specialization=application
        ).specialization
        is application
    )
    assert base.name == "pkg.Box"
    assert base.loc == loc
    assert base.get_struct() == application.get_struct()
    assert astx.ClassDefStmt("Child", bases=[base]).bases.nodes == [base]
    call = astx.FunctionCall("Alias", [astx.LiteralInteger(8)])
    astx.set_template_args(
        call, astx.AnnotationGroup(args, (None, None), loc=loc, end_loc=end)
    )
    assert astx.get_template_args(call) == args
    group = astx.get_template_group(call)
    assert group is not None and group.end_loc == end
    with pytest.raises(TypeCheckError):
        astx.SpecializedBase(astx.Int32())  # type: ignore[arg-type]
    named = astx.AnnotationGroup(args, (None, "label"), loc=loc, end_loc=end)
    astx.set_template_args(call, named)
    assert astx.get_template_group(call) is named
