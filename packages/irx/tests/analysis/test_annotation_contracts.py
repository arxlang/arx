"""
title: Class annotation definitions in host-supplied ASTx modules.
"""

from __future__ import annotations

from itertools import product
from typing import Literal, cast

import astx
import pytest

from irx.analysis import ParsedModule, SemanticError, analyze, analyze_modules
from irx.analysis.annotations import (
    BOUND_ANNOTATION,
    match_slots,
    pattern_prefix,
    patterns_overlap,
)
from irx.analysis.context import SemanticContext
from irx.analysis.resolved_nodes import SemanticInfo
from irx.builder import Builder
from irx.native import BuiltinClassBinding, NativeBinding
from llvmlite import binding as llvm

from ..conftest import StaticImportResolver, make_module, make_parsed_module

DECL = astx.SourceLocation(3, 1, source_name="shapes.xi")
USE = astx.SourceLocation(7, 9, source_name="app.x")


def name(*parts: str) -> astx.AnnotationName:
    """
    title: Reference an annotation in the use module.
    parameters:
      parts:
        variadic: positional
        description: Qualified name components.
    returns: Located reference.
    """
    return astx.AnnotationName(parts, loc=USE)


def contract(
    label: str, *slots: astx.AnnotationSlot
) -> astx.AnnotationContractDecl:
    """
    title: Build a declaration with one bracket pattern.
    parameters:
      label: Declaration name.
      slots:
        variadic: positional
        description: Slots in source order.
    returns: Located definition.
    """
    return astx.AnnotationContractDecl(
        label, (astx.AnnotationPattern(slots),), loc=DECL
    )


def alias(
    label: str, target: astx.AnnotationName, *args: astx.DataType
) -> astx.TypeAliasDecl:
    """
    title: Request a concrete class at a use site.
    parameters:
      label: Local alias name.
      target: Class reference.
      args:
        variadic: positional
        description: Concrete annotation arguments.
    returns: Named application of the annotation definition.
    """
    return astx.TypeAliasDecl(
        label, astx.AnnotationApply(target, args, loc=USE), loc=USE
    )


def value_slot(label: str) -> astx.AnnotationSlot:
    """
    title: Declare a signed eight-bit constant parameter.
    parameters:
      label: Parameter name in the class body.
    returns: Required constant slot.
    """
    return astx.AnnotationSlot(
        label, "Value", "required", DECL, value_type=astx.Int8()
    )


def returning(
    label: str, parameters: astx.Arguments, result: astx.DataType
) -> astx.FunctionDef:
    """
    title: Build an i8 function with a single return statement.
    parameters:
      label: Function name.
      parameters: Declared parameters.
      result: Returned expression.
    returns: Function definition.
    """
    body = astx.Block()
    body.append(astx.FunctionReturn(result))
    return astx.FunctionDef(
        astx.FunctionPrototype(label, parameters, astx.Int8()), body
    )


def test_imported_value_contract_specializes_inherited_method() -> None:
    """
    title: Share aliased class identities and bind a base's own value name.
    """
    base = astx.ClassDefStmt(
        "Window",
        annotation_contract=contract("Window", value_slot("N")),
        methods=[
            returning("width", astx.Arguments(), astx.TemplateValueRef("N"))
        ],
    )
    library = make_parsed_module("windows", base)
    shape = contract("View", value_slot("SIZE"))
    derived = astx.ClassDefStmt(
        "View",
        annotation_contract=shape,
        bases=[
            astx.SpecializedBase(
                astx.AnnotationApply(name("Base"), (name("SIZE"),), loc=USE)
            )
        ],
    )
    root = make_parsed_module(
        "app",
        astx.ImportFromStmt(
            module="windows", names=[astx.AliasExpr("Window", "Base")]
        ),
        derived,
    )
    root.ast.type_aliases = (
        alias("Low", name("View"), astx.LiteralInteger(-128)),
        alias("High", name("View"), astx.LiteralInteger(127)),
        alias("Again", name("Base"), astx.LiteralInteger(127)),
    )
    session = analyze_modules(root, StaticImportResolver({"windows": library}))
    assert session.visible_bindings["app"]["View"].type_def is shape
    layouts: dict[str, int] = {}
    for cls in session.modules["windows"].ast.nodes:
        if not isinstance(cls, astx.ClassDefStmt):
            continue
        binding = cast(SemanticInfo, cls.semantic).facts.require(
            BOUND_ANNOTATION
        )
        assert binding.contract_key == ("windows", "Window")
        label, value = binding.arguments[0]
        assert label == "N" and isinstance(value, astx.LiteralInt8)
        statement = cls.methods[0].body.nodes[0]
        assert isinstance(statement, astx.FunctionReturn)
        assert isinstance(statement.value, astx.LiteralInt8)
        assert statement.value.value == value.value
        layouts[cls.name] = value.value
    assert sorted(layouts.values()) == [-128, 127]
    assert {
        cls.bases[0].name
        for cls in session.root.ast.nodes
        if isinstance(cls, astx.ClassDefStmt)
    } == set(layouts)


def test_forward_heterogeneous_method_packs() -> None:
    """
    title: Expand typed forwarding operands and preserve keyword-only names.
    """
    positional = astx.AnnotationSlot("Args", "Any", "*", DECL)
    named = astx.AnnotationSlot("Keywords", "Field", "*", DECL)
    shape = contract(
        "Mapper",
        astx.AnnotationSlot(None, "Group", "required", DECL, (positional,)),
        astx.AnnotationSlot(None, "Group", "required", DECL, (named,)),
    )
    args = astx.Argument("args", name("Args"))
    args.pack = "*"
    keywords = astx.Argument("kwargs", name("Keywords"))
    keywords.pack = "**"
    call = astx.FunctionCall(
        "target",
        [astx.PackExpansion("args", loc=USE)],
        keywords=(
            astx.KeywordArgument("**", astx.PackExpansion("kwargs", loc=USE)),
        ),
    )
    cls = astx.ClassDefStmt(
        "Mapper",
        annotation_contract=shape,
        methods=[returning("invoke", astx.Arguments(args, keywords), call)],
    )
    target = returning(
        "target",
        astx.Arguments(
            astx.Argument("x", astx.Int32()),
            astx.Argument("y", astx.Boolean()),
            astx.Argument("code", astx.Int8()),
        ),
        astx.Identifier("code"),
    )
    module = make_module("app", cls, target)
    module.type_aliases = (
        alias(
            "Op",
            name("Mapper"),
            astx.AnnotationGroup(
                (astx.Int32(), astx.Boolean()), (None, None), loc=USE
            ),
            astx.AnnotationGroup((astx.Int8(),), ("code",), loc=USE),
        ),
    )
    view = analyze(module)
    assert isinstance(view, astx.Module)
    (concrete,) = (n for n in view.nodes if isinstance(n, astx.ClassDefStmt))
    method = concrete.methods[0]
    params = method.prototype.args.nodes
    assert [(type(p.type_), p.keyword_only) for p in params] == [
        (astx.Int32, False),
        (astx.Boolean, False),
        (astx.Int8, True),
    ]
    statement = method.body.nodes[0]
    assert isinstance(statement, astx.FunctionReturn)
    forwarded = statement.value
    assert isinstance(forwarded, astx.FunctionCall)
    assert [
        arg.name for arg in forwarded.args if isinstance(arg, astx.Identifier)
    ] == [p.name for p in params[:2]]
    (kw,) = forwarded.keywords
    assert isinstance(kw.value, astx.Identifier)
    assert kw.value.name == params[2].name
    assert kw.name == params[2].keyword_label == "code"
    assert [p.positional_only for p in params] == [True, True, False]
    assert isinstance(call.args[0], astx.PackExpansion)


@pytest.mark.parametrize(
    ("slot", "argument", "message"),
    [
        (
            astx.AnnotationSlot(
                "T", "Any", "required", DECL, bound=astx.UniversalTypeBound()
            ),
            astx.UniversalTypeBound(loc=USE),
            "requires a concrete type argument",
        ),
        *[
            (
                astx.AnnotationSlot("F", "Field", "*", DECL),
                astx.AnnotationGroup(
                    (astx.Int32(loc=USE),), (label,), loc=USE
                ),
                message,
            )
            for label, message in [
                ("x\0y", "NUL"),
                ("\ud800", "valid Unicode"),
            ]
        ],
        (value_slot("N"), astx.LiteralInteger(128, loc=USE), "expected Value"),
        (value_slot("N"), astx.Int8(loc=USE), "expected Value"),
        (
            astx.AnnotationSlot("T", "Any", "required", DECL),
            astx.LiteralInteger(5, loc=USE),
            "expected Any",
        ),
        (
            astx.AnnotationSlot("K", "Field", "+", DECL),
            astx.AnnotationGroup((), (), loc=USE),
            "expects at least 1",
        ),
        (
            astx.AnnotationSlot("K", "Field", "*", DECL),
            astx.AnnotationGroup(
                (astx.Int32(), astx.Boolean()), ("x", "x"), loc=USE
            ),
            "duplicate keyword",
        ),
    ],
)
def test_reject_wrong_annotation_arguments(
    slot: astx.AnnotationSlot, argument: astx.DataType, message: str
) -> None:
    """
    title: Report kind, range, cardinality and field-name errors at use sites.
    parameters:
      slot: Constraint applied to the argument.
      argument: Located argument in the consuming module.
      message: Expected diagnostic detail.
    """
    if slot.kind == "Field":
        slot = astx.AnnotationSlot(None, "Group", "required", DECL, (slot,))
    cls = astx.ClassDefStmt("Box", annotation_contract=contract("Box", slot))
    module = make_module("app", cls)
    module.type_aliases = (alias("Attempt", name("Box"), argument),)
    with pytest.raises(SemanticError, match=message) as raised:
        analyze(module)
    assert "app.x:7:9" in str(raised.value)


@pytest.mark.parametrize(
    ("slots", "message"),
    [
        ((), "nonempty type pattern"),
        ((value_slot("N"), value_slot("N")), "duplicate annotation slot"),
        (
            (astx.AnnotationSlot("T", "Any", "*", DECL), value_slot("N")),
            "must end its bracket group",
        ),
        (
            (astx.AnnotationSlot(None, "Group", "required", DECL),),
            "empty declaration group",
        ),
        (
            (
                astx.AnnotationSlot(
                    "N", "Value", "required", DECL, value_type=astx.Float32()
                ),
            ),
            "Value requires an integer type",
        ),
    ],
)
def test_validate_unused_annotation_contract(
    slots: tuple[astx.AnnotationSlot, ...], message: str
) -> None:
    """
    title: Reject invalid host-supplied definitions before specialization.
    parameters:
      slots: Pattern supplied by the host frontend.
      message: Expected diagnostic detail.
    """
    with pytest.raises(SemanticError, match=message) as raised:
        analyze(make_module("library", contract("Shape", *slots)))
    assert "shapes.xi:3:1" in str(raised.value)


def test_invalid_definition_provider() -> None:
    """
    title: Reject a selector injected by a host after construction.
    """
    derived = astx.ClassDefStmt("Derived")
    setattr(derived, "annotation_contract", name("Other"))
    with pytest.raises(SemanticError, match="declared locally"):
        analyze(make_module("app", derived))


def test_explicit_mapping_keeps_base_value_bindings() -> None:
    """
    title: Bind compatible declarations by position in each class scope.
    """
    base = astx.ClassDefStmt(
        "Base",
        annotation_contract=contract("Base", value_slot("size")),
        methods=[
            returning(
                "length", astx.Arguments(), astx.TemplateValueRef("size")
            )
        ],
    )
    derived = astx.ClassDefStmt(
        "Derived",
        bases=[
            astx.SpecializedBase(
                astx.AnnotationApply(name("Base"), (name("count"),), loc=USE)
            )
        ],
        annotation_contract=contract("Derived", value_slot("count")),
        methods=[
            returning(
                "capacity", astx.Arguments(), astx.TemplateValueRef("count")
            )
        ],
    )
    module = make_module("app", base, derived)
    module.type_aliases = (
        alias("Small", name("Derived"), astx.LiteralInteger(3)),
    )
    view = analyze(module)
    assert isinstance(view, astx.Module)
    bindings = {}
    for cls in view.nodes:
        if isinstance(cls, astx.ClassDefStmt):
            bound = cast(SemanticInfo, cls.semantic).facts.require(
                BOUND_ANNOTATION
            )
            label, value = bound.arguments[0]
            assert isinstance(value, astx.LiteralInt8)
            bindings[cls.methods[0].name] = (
                label,
                value.value,
                bound.contract_key,
            )
    assert bindings == {
        "length": ("size", 3, ("app", "Base")),
        "capacity": ("count", 3, ("app", "Derived")),
    }


def test_alias_and_nominal_type_select_the_same_specialization() -> None:
    """
    title: Canonicalize a nominal type argument through source aliases.
    """
    record = astx.ClassDefStmt("Record")
    box = astx.ClassDefStmt(
        "Box",
        annotation_contract=contract(
            "Box", astx.AnnotationSlot("T", "Any", "required", DECL)
        ),
    )
    module = make_module("storage", record, box)
    module.type_aliases = (
        astx.TypeAliasDecl("Row", name("Record"), loc=USE),
        alias("Direct", name("Box"), astx.ClassType("Record")),
        alias("ViaRow", name("Box"), name("Row")),
    )
    view = analyze(module)
    assert isinstance(view, astx.Module)
    (concrete,) = (
        cls
        for cls in view.nodes
        if isinstance(cls, astx.ClassDefStmt) and cls.name != "Record"
    )
    bound = cast(SemanticInfo, concrete.semantic).facts.require(
        BOUND_ANNOTATION
    )
    label, arg = bound.arguments[0]
    assert label == "T" and isinstance(arg, astx.ClassType)
    assert (arg.module_key, arg.name) == ("storage", "Record")


@pytest.mark.parametrize(
    ("marker", "message"),
    [
        ("*", "parameter pack kind does not match"),
        ("**", "unknown or incompatible forwarded pack"),
    ],
)
def test_empty_named_pack_retains_its_kind(marker: str, message: str) -> None:
    """
    title: Reject positional binding or forwarding of an empty keyword pack.
    parameters:
      marker: Expansion marker on the declared parameter.
      message: Diagnostic from signature binding or body substitution.
    """
    fields = astx.AnnotationSlot("K", "Field", "*", DECL)
    group = astx.AnnotationSlot(None, "Group", "required", DECL, (fields,))
    param = astx.Argument("options", name("K"))
    param.pack = marker
    call = astx.FunctionCall(
        "consume", [astx.PackExpansion("options", loc=USE)]
    )
    mapper = astx.ClassDefStmt(
        "Mapper",
        annotation_contract=contract("Mapper", group),
        methods=[returning("apply", astx.Arguments(param), call)],
    )
    target = returning("consume", astx.Arguments(), astx.LiteralInt8(0))
    module = make_module("app", target, mapper)
    module.type_aliases = (
        alias("Empty", name("Mapper"), astx.AnnotationGroup((), (), loc=USE)),
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)


def test_nested_alternatives_retain_distinct_nominal_identity() -> None:
    """
    title: Distinguish nested patterns even when they bind the same values.
    """
    element = astx.AnnotationSlot("T", "Any", "required", DECL)
    grouped = astx.AnnotationSlot(None, "Group", "required", DECL, (element,))
    shape = astx.AnnotationContractDecl(
        "Shape",
        (
            astx.AnnotationPattern((element,)),
            astx.AnnotationPattern((grouped,)),
        ),
        loc=DECL,
    )
    cls = astx.ClassDefStmt("Box", annotation_contract=shape)
    module = make_module("app", cls)
    module.type_aliases = (
        alias("Flat", name("Box"), astx.Int32()),
        alias(
            "Grouped",
            name("Box"),
            astx.AnnotationGroup((astx.Int32(),), (None,), loc=USE),
        ),
    )
    view = analyze(module)
    assert isinstance(view, astx.Module)
    assert {
        cast(SemanticInfo, node.semantic)
        .facts.require(BOUND_ANNOTATION)
        .alternative_index
        for node in view.nodes
        if isinstance(node, astx.ClassDefStmt)
    } == {0, 1}


def test_nested_overlap_including_empty_pack_is_rejected() -> None:
    """
    title: Reject alternatives that both accept an empty inner group.
    """
    alternatives = []
    kinds: tuple[Literal["Any", "Field"], ...] = ("Any", "Field")
    for kind in kinds:
        tail = astx.AnnotationSlot(None, kind, "*", DECL)
        group = astx.AnnotationSlot(None, "Group", "required", DECL, (tail,))
        alternatives.append(astx.AnnotationPattern((group,)))
    shape = astx.AnnotationContractDecl(
        "Ambiguous", tuple(alternatives), loc=DECL
    )
    with pytest.raises(
        SemanticError, match="overlapping annotation alternatives"
    ):
        analyze(make_module("app", shape))


def test_host_tensor_contract_checks_declared_layout_before_lowering() -> None:
    """
    title: A registered host interface carries checked shapes across module
      aliases.
    """
    dtype = astx.AnnotationSlot("dtype", "Any", "required", DECL)
    dims = astx.AnnotationSlot(
        "dims", "Value", "+", DECL, value_type=astx.Int64()
    )
    marker = astx.AnnotationSlot(None, "...", "required", DECL)
    shape = astx.AnnotationContractDecl(
        "Tensor",
        (
            astx.AnnotationPattern((dtype, dims)),
            astx.AnnotationPattern((dtype, marker)),
        ),
        loc=DECL,
    )
    interface = astx.ClassInterfaceDecl(
        "tensor", methods=(), annotation_contract=shape, loc=DECL
    )
    key = "builtins.collections"
    builtin = ParsedModule(
        key,
        make_module(key, interface),
        origin="arx:builtins/collections.xi",
        class_bindings=(BuiltinClassBinding(interface, "tensor"),),
    )
    parameter = astx.Argument(
        "input",
        astx.AnnotationApply(
            name("Grid"),
            (astx.Int32(), astx.AnnotationEllipsis(loc=USE)),
            loc=USE,
        ),
    )
    static = astx.AnnotationApply(
        name("Grid"), (astx.Float32(), astx.LiteralInteger(2)), loc=USE
    )
    fn = returning("read", astx.Arguments(parameter), astx.LiteralInt8(1))
    fn.body.nodes.insert(
        0,
        astx.VariableDeclaration(
            "empty", static, mutability=astx.MutabilityKind.mutable
        ),
    )
    root = make_parsed_module(
        "app",
        astx.ImportFromStmt(
            module=key, names=[astx.AliasExpr("tensor", "Grid")]
        ),
        fn,
    )
    imports = StaticImportResolver({key: builtin})
    checked = analyze_modules(root, imports).root.ast.nodes[-1]
    assert isinstance(checked, astx.FunctionDef)
    runtime = checked.prototype.args[0].type_
    assert isinstance(runtime, astx.TensorType) and runtime.shape is None
    local = checked.body.nodes[0]
    assert isinstance(local, astx.VariableDeclaration) and isinstance(
        local.value, astx.TensorLiteral
    )
    assert local.value.shape == (2,) and all(
        isinstance(v, astx.LiteralFloat32) for v in local.value.values
    )
    static.arguments = (astx.Float32(), astx.LiteralInteger(-1, loc=USE))
    with pytest.raises(SemanticError, match="non-negative"):
        analyze_modules(root, imports)


@pytest.mark.parametrize("write", [False, True])
def test_table_io_rejects_nominal_frame_after_binding(write: bool) -> None:
    """
    title: Recheck native table signatures when a host supplies an application.
    parameters:
      write: Exercise the input frame of a writer or the output of a reader.
    """
    fields = astx.AnnotationSlot("columns", "Field", "+", DECL)
    cls = astx.ClassDefStmt("Frame", annotation_contract=contract("F", fields))
    frame = astx.AnnotationApply(
        name("Frame"), (astx.Int32(),), labels=("id",), loc=USE
    )
    path = astx.Argument("path", astx.String())
    proto = astx.FunctionPrototype(
        "table_io",
        astx.Arguments(astx.Argument("frame", frame), path)
        if write
        else astx.Arguments(path),
        astx.NoneType() if write else frame,
    )
    setattr(proto, "is_extern", True)
    module = ParsedModule(
        "host",
        make_module("host", cls, proto),
        native_bindings=(
            NativeBinding(
                proto,
                ("record_batch",),
                table_io="write_csv" if write else "read_csv",
            ),
        ),
    )
    with pytest.raises(SemanticError, match="invalid table I/O capability"):
        analyze_modules(module, StaticImportResolver({}))


def test_explicit_base_interns_canonical_layout_in_owner() -> None:
    """
    title: A fixed base and an alias share one layout across repeated sessions.
    """
    shape = contract("Window", value_slot("N"))
    base = astx.ClassDefStmt("Window", annotation_contract=shape)
    library = make_parsed_module("lib", base)
    mapping = astx.SpecializedBase(
        astx.AnnotationApply(
            name("lib", "Window"), (astx.LiteralInteger(-128),), loc=USE
        )
    )
    child = astx.ClassDefStmt("Small", bases=[mapping])
    root = make_parsed_module(
        "app", astx.ImportStmt([astx.AliasExpr("lib")]), child
    )
    root.ast.type_aliases = (
        alias("Again", name("lib", "Window"), astx.LiteralInteger(-128)),
    )
    for _ in range(2):
        session = analyze_modules(root, StaticImportResolver({"lib": library}))
        layouts = [
            n
            for n in session.modules["lib"].ast.nodes
            if isinstance(n, astx.ClassDefStmt)
        ]
        assert len(layouts) == 1
        decl = next(
            n
            for n in session.modules["app"].ast.nodes
            if isinstance(n, astx.ClassDefStmt)
        )
        applied = decl.bases.nodes[0]
        assert applied.module_key == "lib"
        assert applied.name == layouts[0].name
        assert child.bases.nodes[0] is mapping
        assert base.name == "Window"


@pytest.mark.parametrize(
    ("slot", "message"),
    [
        (
            astx.AnnotationSlot(
                "T",
                "Any",
                "required",
                DECL,
                bound=astx.UnionType([astx.Int32(), astx.String()]),
            ),
            "does not satisfy bound",
        ),
        (astx.AnnotationSlot("T", "Any", "*", DECL), "pack forwarding"),
        (value_slot("T"), "expected Any"),
    ],
)
def test_unused_derived_class_checks_entire_forwarded_domain(
    slot: astx.AnnotationSlot, message: str
) -> None:
    """
    title: Check the kind and every possible type before any instantiation.
    parameters:
      slot: Local declaration forwarded as a single type.
      message: Expected failure at the mapping.
    """
    required = astx.AnnotationSlot(
        "ITEM", "Any", "required", DECL, bound=astx.Int32()
    )
    base = astx.ClassDefStmt(
        "Base", annotation_contract=contract("Base", required)
    )
    use = astx.AnnotationApply(name("Base"), (name("T"),), loc=USE)
    child = astx.ClassDefStmt(
        "Child",
        annotation_contract=contract("Child", slot),
        bases=[astx.SpecializedBase(use)],
    )
    with pytest.raises(SemanticError, match=message) as raised:
        analyze(make_module("app", child, base))
    assert "app.x:7:9" in str(raised.value)


def test_method_parameter_must_exist_in_every_alternative() -> None:
    """
    title: Check a nested method annotation before choosing an alternative.
    """
    item = astx.AnnotationSlot("ITEM", "Any", "required", DECL)
    dynamic = astx.AnnotationSlot(None, "...", "required", DECL)
    header = astx.AnnotationContractDecl(
        "Box",
        (astx.AnnotationPattern((item,)), astx.AnnotationPattern((dynamic,))),
        loc=DECL,
    )
    method = returning(
        "read",
        astx.Arguments(astx.Argument("value", name("ITEM"))),
        astx.LiteralInt8(1),
    )
    box = astx.ClassDefStmt(
        "Box", annotation_contract=header, methods=[method]
    )
    with pytest.raises(
        SemanticError, match="'ITEM' is not bound on every alternative"
    ) as raised:
        analyze(make_module("app", box))
    assert "app.x:7:9" in str(raised.value)


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("callee", ["Left", "Right"])
def test_constructor_specialization_must_belong_to_named_class(
    explicit: bool, callee: str
) -> None:
    """
    title: Check nominal identity for explicit and contextual construction.
    parameters:
      explicit: Attach the specialization to the host constructor.
      callee: Class named in the constructor call.
    """
    slot = astx.AnnotationSlot("T", "Any", "required", DECL)
    left = astx.ClassDefStmt(
        "Left", annotation_contract=contract("Left", slot)
    )
    right = astx.ClassDefStmt(
        "Right", annotation_contract=contract("Right", slot)
    )
    target = astx.AnnotationApply(name("Right"), (astx.Int32(),), loc=USE)
    call = astx.ClassConstruct(
        callee, specialization=target if explicit else None, loc=USE
    )
    fn = returning("check", astx.Arguments(), astx.LiteralInt8(1))
    fn.body.nodes.insert(
        0, astx.VariableDeclaration("item", target, value=call)
    )
    module = make_module("app", left, right, fn)
    if callee == "Right":
        view = analyze(module)
        assert isinstance(view, astx.Module)
        checked = next(
            n for n in view.nodes if isinstance(n, astx.FunctionDef)
        )
        item = checked.body.nodes[0]
        assert isinstance(item, astx.VariableDeclaration)
        assert isinstance(item.type_, astx.ClassType)
        assert isinstance(item.value, astx.ClassConstruct)
        plan = cast(
            SemanticInfo, item.value.semantic
        ).resolved_class_construction
        assert plan is not None and plan.class_.name == item.type_.name
        return
    message = (
        "specialization does not match constructor"
        if explicit
        else "requires a matching annotated destination"
    )
    with pytest.raises(SemanticError, match=message) as raised:
        analyze(module)
    assert "app.x:7:9" in str(raised.value)


def test_diamond_rejects_distinct_values_for_one_ancestor() -> None:
    """
    title: Keep integer arguments in nominal identity through both branches.
    """
    shape = contract("Window", value_slot("N"))
    base = astx.ClassDefStmt("Window", annotation_contract=shape)
    module = make_module("app", base)
    bases = []
    for label, width in (("Left", 1), ("Right", 2)):
        use = astx.AnnotationApply(
            name("Window"), (astx.LiteralInteger(width),), loc=USE
        )
        branch = astx.ClassDefStmt(label, bases=[astx.SpecializedBase(use)])
        module.block.append(branch)
        bases.append(astx.ClassType(label))
    module.block.append(astx.ClassDefStmt("Diamond", bases=bases, loc=USE))
    with pytest.raises(
        SemanticError, match="conflicting specializations of ancestor 'Window'"
    ) as raised:
        analyze(module)
    assert "app.x:7:9" in str(raised.value)


@pytest.mark.parametrize(
    ("parameter", "argument", "message"),
    [
        ("ITEM", None, "requires explicit arguments"),
        ("ITEM", name("RESULT"), "unknown annotation name 'RESULT'"),
        ("ITEM", astx.ClassType("Base"), "requires a concrete class type"),
        ("Base", astx.Int32(), "shadows base"),
    ],
)
def test_base_arguments_use_the_derived_parameter_scope(
    parameter: str, argument: astx.DataType | None, message: str
) -> None:
    """
    title: Require an explicit mapping in the scope of the derived template.
    parameters:
      parameter: Name introduced by the derived class.
      argument: Type supplied to the base or None for a bare base.
      message: Expected error in the derived header.
    """
    result = astx.AnnotationSlot("RESULT", "Any", "required", DECL)
    base = astx.ClassDefStmt(
        "Base", annotation_contract=contract("Base", result)
    )
    local = astx.AnnotationSlot(parameter, "Any", "required", USE)
    parent = astx.ClassType("Base")
    if argument is not None:
        use = astx.AnnotationApply(name("Base"), (argument,), loc=USE)
        parent = astx.SpecializedBase(use)
    cls = astx.ClassDefStmt(
        "Child", bases=[parent], annotation_contract=contract("Child", local)
    )
    with pytest.raises(SemanticError, match=message):
        analyze(make_module("app", base, cls))


def test_explicit_arguments_cannot_break_an_inheritance_cycle() -> None:
    """
    title: Reject an unused template that names itself as a fixed base.
    """
    header = contract("Loop", value_slot("N"))
    use = astx.AnnotationApply(name("Loop"), (astx.LiteralInt8(1),), loc=USE)
    cls = astx.ClassDefStmt(
        "Loop", annotation_contract=header, bases=[astx.SpecializedBase(use)]
    )
    with pytest.raises(SemanticError, match="inheritance: Loop -> Loop"):
        analyze(make_module("app", cls))


def test_small_pack_languages() -> None:
    """
    title: Compare matching and overlap to independent finite languages.
    summary: Each shape below has at most two required entries. Three positions
      include their shortest shared words and an excess entry.
    """
    fixed = astx.AnnotationSlot("T", "Any", "required", DECL)
    many = astx.AnnotationSlot("A", "Any", "*", DECL)
    plus = astx.AnnotationSlot("A", "Any", "+", DECL)
    fields = astx.AnnotationSlot("K", "Field", "*", DECL)
    required = astx.AnnotationSlot("K", "Field", "+", DECL)
    nested = astx.AnnotationSlot(
        None, "Group", "required", DECL, (many, fields)
    )
    patterns = [
        (),
        (fixed,),
        (many,),
        (plus,),
        (fields,),
        (required,),
        (many, fields),
        (plus, required),
        (fixed, many, fields),
        (nested, fixed),
        (value_slot("N"), fields),
    ]
    pos = {"t" * i for i in range(4)}
    named = {"k" * i for i in range(4)}
    mixed = {a + b for a in pos for b in named}
    languages = [
        {""},
        {"t"},
        pos,
        pos - {""},
        named,
        named - {""},
        mixed,
        {a + b for a in pos if a for b in named if b},
        {"t" + s for s in mixed},
        {"et", "gt"},
        {"v" + s for s in named},
    ]
    entries: dict[str, astx.DataType] = {
        "t": astx.Int8(),
        "k": astx.Boolean(),
        "v": astx.LiteralInteger(2),
        "e": astx.AnnotationGroup((), (), loc=USE),
        "g": astx.AnnotationGroup(
            (astx.Int8(), astx.Boolean()), (None, "flag"), loc=USE
        ),
        "b": astx.AnnotationGroup(
            (astx.Boolean(), astx.Int8()), ("flag", None), loc=USE
        ),
    }
    context = SemanticContext()
    for slots, language in zip(patterns, languages, strict=True):
        shape = contract("Example", *slots)
        for size in range(4):
            for word in product(entries, repeat=size):
                args = tuple(entries[s] for s in word)
                labels = tuple(
                    str(i) if s == "k" else None for i, s in enumerate(word)
                )
                group = astx.AnnotationGroup(args, labels, loc=USE)
                expected = "".join(word) in language
                assert (
                    match_slots(shape, slots, group, [], context) == expected
                )
                score = pattern_prefix(shape.alternatives[0], group)
                assert (score == (size + 1,)) == expected
        for other, words in zip(patterns, languages, strict=True):
            assert patterns_overlap(slots, other) == bool(language & words)


def test_callable_pack_specialization() -> None:
    """
    title: Combine class and method bindings and forward to a free function.
    """
    pos = astx.AnnotationSlot("P", "Any", "*", DECL)
    fields = astx.AnnotationSlot("K", "Field", "*", DECL)
    first = astx.Argument("args", name("P"))
    first.pack = "*"
    second = astx.Argument("row", name("K"))
    second.pack = "**"
    target = returning(
        "target", astx.Arguments(first, second), astx.LiteralInt8(1)
    )
    target.prototype.template_contract = contract("target", pos, fields)
    forwarded = astx.FunctionCall(
        "target",
        [astx.PackExpansion("args", loc=USE)],
        keywords=(
            astx.KeywordArgument("**", astx.PackExpansion("row", loc=USE)),
        ),
    )
    astx.set_template_args(
        forwarded,
        (
            astx.AnnotationSpread("P", False, loc=USE),
            astx.AnnotationSpread("K", True, loc=USE),
        ),
    )
    method = returning("relay", astx.Arguments(first, second), forwarded)
    method.prototype.template_contract = contract("relay", pos)
    cls = astx.ClassDefStmt(
        "Relay",
        annotation_contract=contract("Relay", fields),
        methods=[method],
    )
    call = astx.MethodCall(
        astx.Identifier("r"),
        "relay",
        [astx.LiteralInt32(3)],
        keywords=(astx.KeywordArgument("flag", astx.LiteralInt8(4)),),
    )
    astx.set_template_args(call, (astx.Int32(),))
    receiver = astx.AnnotationApply(
        name("Relay"), (astx.Int8(),), labels=("flag",), loc=USE
    )
    invoke = returning(
        "invoke", astx.Arguments(astx.Argument("r", receiver)), call
    )
    module = make_module("app", cls, target, invoke)
    for _ in range(2):
        view = analyze(module)
        assert isinstance(view, astx.Module)
        generated = astx.generated_template_nodes(view)
        assert len(generated) == len((target, method))
        for function in generated:
            assert isinstance(function, astx.FunctionDef)
            arg, kw = function.prototype.args.nodes
            assert arg.positional_only and isinstance(arg.type_, astx.Int32)
            assert kw.keyword_only and kw.keyword_label == "flag"
            assert isinstance(kw.type_, astx.Int8)
    assert first.pack == "*" and second.pack == "**"


def test_specialization_distinguishes_schema_order_and_group_boundaries() -> (
    None
):
    """
    title: Reuse identical named groups while distinguishing order
      and partition.
    """
    left = astx.AnnotationSlot("L", "Field", "*", DECL)
    right = astx.AnnotationSlot("R", "Field", "*", DECL)
    shape = contract(
        "read",
        *(
            astx.AnnotationSlot(None, "Group", "required", DECL, (s,))
            for s in (left, right)
        ),
    )
    function = returning("read", astx.Arguments(), astx.LiteralInt8(1))
    function.prototype.template_contract = shape
    module = make_module("app", function)
    for i, (a, b) in enumerate(
        [("xy", ""), ("yx", ""), ("", "xy"), ("x", "y"), ("xy", "")]
    ):
        call = astx.FunctionCall("read", [])
        astx.set_template_args(
            call,
            tuple(
                astx.AnnotationGroup(
                    tuple(
                        astx.UnionType([astx.String(), astx.Int8()])
                        for _ in labels
                    ),
                    tuple(labels),
                    loc=USE,
                )
                for labels in (a, b)
            ),
        )
        module.append(returning(f"use{i}", astx.Arguments(), call))
    view = analyze(module)
    assert isinstance(view, astx.Module)
    unique_schemas = 4
    assert len(astx.generated_template_nodes(view)) == unique_schemas


@pytest.mark.parametrize(
    ("width", "minimum", "spread", "message"),
    [
        (8, "*", "*", ""),
        (16, "*", "*", "range of Int8"),
        (8, "+", "*", "may be empty"),
        (8, "*", "**", "incompatible static spread"),
    ],
)
def test_symbolic_pack_forwarding(
    width: int, minimum: Literal["*", "+"], spread: str, message: str
) -> None:
    """
    title: Validate width and cardinality before specializing a derived class.
    parameters:
      width: Source integer width in bits.
      minimum: Cardinality required by the receiving pack.
      spread: Spread operator used in the mapping.
      message: Expected diagnostic.
    """
    slot = astx.AnnotationSlot(
        "D", "Value", minimum, DECL, value_type=astx.Int8()
    )
    source = astx.AnnotationSlot(
        "S",
        "Value",
        "*",
        DECL,
        value_type={8: astx.Int8(), 16: astx.Int16()}[width],
    )
    call = astx.FunctionCall(
        "identity", [astx.PackExpansion("D", loc=USE, template=True)]
    )
    base = astx.ClassDefStmt(
        "Base",
        annotation_contract=contract("Base", slot),
        methods=[returning("size", astx.Arguments(), call)],
    )
    use = astx.AnnotationApply(
        name("Base"),
        (astx.AnnotationSpread("S", spread == "**", loc=USE),),
        loc=USE,
    )
    child = astx.ClassDefStmt(
        "Child",
        annotation_contract=contract("Child", source),
        bases=[astx.SpecializedBase(use)],
    )
    target = returning(
        "identity",
        astx.Arguments(astx.Argument("x", astx.Int8())),
        astx.Identifier("x"),
    )
    module = make_module("app", child, base, target)
    if message:
        with pytest.raises(SemanticError, match=message) as raised:
            analyze(module)
        assert "app.x:7:9" in str(raised.value)
    else:
        module.type_aliases = (
            alias("One", name("Child"), astx.LiteralInteger(7)),
        )
        analyze(module)


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        (None, "requires explicit"),
        (("x", "x"), "duplicate keyword"),
        (("taken",), "collides"),
        ((None,), "expected Field"),
        (("other",), "missing required"),
    ],
)
def test_named_callable_failures(
    labels: tuple[str | None, ...] | None, message: str
) -> None:
    """
    title: Diagnose invalid static labels and value operands at their own
      boundary.
    parameters:
      labels: Written labels or None for an inferred call.
      message: Expected diagnostic.
    """
    fields = astx.AnnotationSlot("K", "Field", "*", DECL)
    row = astx.Argument("row", name("K"))
    row.pack = "**"
    fn = returning(
        "accept",
        astx.Arguments(astx.Argument("taken", astx.Int8()), row),
        astx.LiteralInt8(1),
    )
    fn.prototype.template_contract = contract("accept", fields)
    call = astx.FunctionCall("accept", [astx.LiteralInt8(1)])
    if labels is not None:
        group = astx.AnnotationGroup(
            tuple(astx.Int8() for _ in labels), labels, loc=USE
        )
        astx.set_template_args(call, group)
    with pytest.raises(SemanticError, match=message):
        analyze(
            make_module("app", fn, returning("invoke", astx.Arguments(), call))
        )


@pytest.mark.parametrize("binder", ["SCHEMA", "Schema"])
def test_imported_schema_projection(binder: str) -> None:
    """
    title: Project an imported nullable nominal type through a literal schema
      label.
    parameters:
      binder: Equivalent spellings of the named type pack.
    """
    fields = astx.AnnotationSlot(binder, "Field", "*", DECL)
    result = astx.AnnotationApply(
        name(binder), (astx.LiteralString("café", loc=USE),), loc=USE
    )
    frame = astx.ClassDefStmt(
        "Frame",
        annotation_contract=contract("Frame", fields),
        attributes=[
            astx.VariableDeclaration(
                "selected", result, mutability=astx.MutabilityKind.mutable
            )
        ],
    )
    lib = make_parsed_module("models", astx.ClassDefStmt("Record"), frame)
    root = make_parsed_module(
        "client",
        astx.ClassDefStmt("Record"),
        astx.ImportFromStmt(
            module="models",
            names=[
                astx.AliasExpr("Frame", "Info"),
                astx.AliasExpr("Record", "Remote"),
            ],
        ),
    )
    use = astx.AnnotationApply(
        name("Info"),
        (
            astx.NullableType(name("Remote")),
            name("Record"),
        ),
        labels=("café", "local"),
        loc=USE,
    )
    root.ast.type_aliases = (astx.TypeAliasDecl("Selected", use, loc=USE),)
    session = analyze_modules(root, StaticImportResolver({"models": lib}))
    (layout,) = (
        node
        for node in session.modules["models"].ast.nodes
        if isinstance(node, astx.ClassDefStmt)
        and node.name.startswith("Frame$")
    )
    selected = layout.attributes[0].type_
    assert isinstance(selected, astx.NullableType)
    assert isinstance(selected.value_type, astx.ClassType)
    assert selected.value_type.module_key == "models"
    use.labels = ("absent", "local")
    with pytest.raises(SemanticError, match="unknown schema key 'café'"):
        analyze_modules(root, StaticImportResolver({"models": lib}))


def test_metadata_lowering_uses_static_storage() -> None:
    """
    title: Verify constant schemas, runtime lookup and allocation-free
      static projection.
    """
    fields = astx.AnnotationSlot("F", "Field", "*", DECL)
    schema = returning("schema", astx.Arguments(), astx.TemplateValueRef("F"))
    schema.prototype.return_type = astx.SchemaMapType()
    schema.prototype.template_contract = contract("schema", fields)
    key = astx.LiteralString("δ", loc=USE)
    dtype = returning(
        "dtype",
        astx.Arguments(),
        astx.SubscriptExpr(astx.TemplateValueRef("F"), key),
    )
    dtype.prototype.return_type = astx.TypeDescriptorType()
    dtype.prototype.template_contract = contract("dtype", fields)
    args = astx.AnnotationGroup(
        (astx.NullableType(astx.Int32()),), ("δ",), loc=USE
    )
    body = astx.Block()
    metadata = astx.FunctionCall("schema", [])
    static = astx.FunctionCall("dtype", [])
    for call in (metadata, static):
        astx.set_template_args(call, args)
    body.append(
        astx.VariableDeclaration("m", astx.SchemaMapType(), value=metadata)
    )
    body.append(astx.VariableDeclaration("key", astx.String(), value=key))
    entry = astx.SubscriptExpr(astx.Identifier("m"), astx.Identifier("key"))
    body.append(astx.AssertStmt(astx.BinaryOp("==", entry, static)))
    body.append(astx.AssertStmt(astx.FieldAccess(entry, "nullable")))
    body.append(
        astx.FunctionReturn(
            astx.Cast(
                astx.CollectionLength(astx.Identifier("m")), astx.Int32()
            )
        )
    )
    module = make_module(
        "main",
        schema,
        dtype,
        astx.FunctionDef(
            astx.FunctionPrototype("main", astx.Arguments(), astx.Int32()),
            body,
        ),
    )
    builder = Builder()
    ir = llvm.parse_assembly(builder.translate(module))
    ir.verify()
    (projection,) = (
        fn
        for fn in ir.functions
        if "dtype" in fn.name and not fn.is_declaration
    )
    assert "call " not in str(projection)
    assert (
        sum(g.name.startswith(".irx.type.") for g in ir.global_variables) == 1
    )
    assert (
        sum(g.name.startswith(".irx.schema.") for g in ir.global_variables)
        == 1
    )


def test_mapped_layout_uses_imported_template_identity() -> None:
    """
    title: Store concrete fields from an aliased template in schema order.
    """
    mutable = astx.MutabilityKind.mutable
    fields = astx.AnnotationSlot("F", "Field", "*", DECL)
    item = astx.AnnotationSlot("T", "Any", "required", DECL)
    series = astx.ClassDefStmt(
        "Column",
        annotation_contract=contract("Column", item),
        attributes=[
            astx.VariableDeclaration("value", name("T"), mutability=mutable)
        ],
    )
    record = astx.ClassDefStmt(
        "Record",
        annotation_contract=contract(
            "Record",
            astx.AnnotationSlot(None, "Group", "required", DECL, (fields,)),
        ),
        attributes=[
            astx.VariableDeclaration(
                label,
                astx.AnnotationApply(
                    name("F"), (astx.LiteralString(label, loc=USE),), loc=USE
                ),
                mutability=mutable,
            )
            for label in ("score", "id")
        ],
    )
    mapped = astx.AnnotationApply(
        name("MapTypes"), (name("F"), name("Remote")), loc=USE
    )
    frame = astx.ClassDefStmt(
        "Frame",
        annotation_contract=contract("Frame", fields),
        attributes=[
            astx.VariableDeclaration(
                "columns",
                astx.AnnotationApply(name("Record"), (mapped,), loc=USE),
                mutability=mutable,
            )
        ],
    )
    root = make_parsed_module(
        "app",
        astx.ImportFromStmt(
            module="lib", names=[astx.AliasExpr("Column", "Remote")]
        ),
        astx.ClassDefStmt("Column"),
        record,
        frame,
    )
    use = astx.AnnotationApply(
        name("Frame"),
        (astx.Float32(), astx.Int64()),
        labels=("score", "id"),
        loc=USE,
    )
    root.ast.type_aliases = (astx.TypeAliasDecl("Scores", use, loc=USE),)
    session = analyze_modules(
        root, StaticImportResolver({"lib": make_parsed_module("lib", series)})
    )
    (layout,) = (
        node
        for node in session.root.ast.nodes
        if isinstance(node, astx.ClassDefStmt)
        and node.name.startswith("Record$")
    )
    attrs = layout.attributes.nodes
    assert [field.name for field in attrs] == ["score", "id"]
    for field, scalar in zip(attrs, (astx.Float32, astx.Int64), strict=True):
        column = field.type_
        assert (
            isinstance(column, astx.ClassType) and column.module_key == "lib"
        )
        concrete = next(
            node
            for node in session.modules["lib"].ast.nodes
            if isinstance(node, astx.ClassDefStmt) and node.name == column.name
        )
        assert isinstance(concrete.attributes[0].type_, scalar)


@pytest.mark.parametrize("root", ["template", "ordinary", "standalone"])
def test_reject_pack_as_class_field(root: str) -> None:
    """
    title: Reject field synthesis from host ASTs before specialization.
    parameters:
      root: Class supplied as a module member or a standalone AST.
    """
    shape = contract("Test", astx.AnnotationSlot("F", "Field", "*", DECL))
    spread = astx.AnnotationSpread("F", True, loc=USE)
    cls = astx.ClassDefStmt(
        "Test",
        annotation_contract=shape if root == "template" else None,
        attributes=[
            astx.VariableDeclaration(
                "F", spread, mutability=astx.MutabilityKind.mutable
            )
        ],
    )
    with pytest.raises(
        SemanticError, match="pack expansions cannot declare class fields"
    ) as raised:
        analyze(cls if root == "standalone" else make_module("app", cls))
    assert "app.x:7:9" in str(raised.value)


@pytest.mark.parametrize("cycle", [False, True])
def test_dependent_field_diagnostic(cycle: bool) -> None:
    """
    title: Locate unknown fields and cycles at the concrete field query.
    parameters:
      cycle: Whether the dependent field refers back to itself.
    """
    field = astx.FieldTypeQuery("value" if cycle else "missing", loc=USE)
    declaration = astx.ClassDefStmt(
        "Box", attributes=[astx.VariableDeclaration("value", field)]
    )
    with pytest.raises(SemanticError) as raised:
        analyze(make_module("app", declaration))
    assert "app.x:7:9" in str(raised.value)
    expected = "cyclic field-type query" if cycle else "unknown receiver field"
    assert expected in str(raised.value)
