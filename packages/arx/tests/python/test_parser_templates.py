"""
title: Tests for template parsing.
"""

from __future__ import annotations

from textwrap import dedent

import astx
import pytest

from arx.exceptions import ParserException
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.parser import Parser
from irx.analysis import SemanticError, analyze
from irx.diagnostics import DiagnosticCodes


def test_parse_template_extern_requires_semantic_capability() -> None:
    """
    title: Parse extern type variables without granting arbitrary native calls.
    """
    tree = _parse("@<T: f64>\nextern sqrt(value: @{T}) -> @{T}\n")
    prototype = tree.nodes[0]
    assert isinstance(prototype, astx.FunctionPrototype)
    assert prototype.is_extern
    assert astx.get_template_params(prototype)[0].name == "T"
    assert isinstance(prototype.args.nodes[0].type_, astx.TemplateTypeVar)
    with pytest.raises(SemanticError, match="must have a definition"):
        analyze(tree)


def _parse(code: str) -> astx.Module:
    """
    title: Parse one source snippet into a module.
    parameters:
      code: Source code or diagnostic identifier.
    returns: Parsed one source snippet into a module.
    """
    ArxIO.string_to_buffer(code)
    tree = Parser().parse(Lexer().lex())
    assert isinstance(tree, astx.Module)
    return tree


@pytest.mark.parametrize("explicit_type", ["f64", "(f64)", "(\n    f64\n  )"])
def test_parse_template_function_metadata_and_calls(
    explicit_type: str,
) -> None:
    """
    title: Parse one template function plus inferred and explicit calls.
    parameters:
      explicit_type: Plain or parenthesized explicit specialization type.
    """
    tree = _parse(
        dedent(
            """
            @<
              T: i32 | f64
            >
            fn add(lhs: @{T}, rhs: @{T}) -> @{T}:
              return lhs + rhs

            fn main() -> i32:
              whole: i32 = add(1, 2)
              decimal: f64 = add<f64>(1.5, 2.5)
              print(decimal)
              return whole
            """
        )
        .lstrip()
        .replace("add<f64>", f"add<{explicit_type}>")
    )

    function = tree.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    assert astx.is_template_node(function)
    assert astx.is_template_node(function.prototype)

    template_params = astx.get_template_params(function.prototype)
    assert len(template_params) == 1
    assert template_params[0].name == "T"
    assert isinstance(template_params[0].bound, astx.UnionType)
    assert [type(member) for member in template_params[0].bound.members] == [
        astx.Int32,
        astx.Float64,
    ]

    lhs = function.prototype.args.nodes[0]
    rhs = function.prototype.args.nodes[1]
    assert isinstance(lhs.type_, astx.TemplateTypeVar)
    assert isinstance(rhs.type_, astx.TemplateTypeVar)
    assert lhs.type_.name == "T"
    assert rhs.type_.name == "T"
    assert isinstance(function.prototype.return_type, astx.TemplateTypeVar)
    assert function.prototype.return_type.name == "T"

    main = tree.nodes[1]
    assert isinstance(main, astx.FunctionDef)
    assert len(main.body.nodes) == 4
    whole_decl = main.body.nodes[0]
    assert isinstance(whole_decl, astx.VariableDeclaration)
    inferred_call = whole_decl.value
    assert isinstance(inferred_call, astx.FunctionCall)
    assert astx.get_template_args(inferred_call) is None

    decimal_decl = main.body.nodes[1]
    assert isinstance(decimal_decl, astx.VariableDeclaration)
    explicit_call = decimal_decl.value
    assert isinstance(explicit_call, astx.FunctionCall)
    explicit_args = astx.get_template_args(explicit_call)
    assert explicit_args is not None
    assert len(explicit_args) == 1
    assert isinstance(explicit_args[0], astx.Float64)


def test_parse_composed_alias_bounds() -> None:
    """
    title: Flatten reusable named numeric groups into concrete template bounds.
    """
    tree = _parse(
        "```\ntitle: Composed numeric bounds\n```\n"
        "type SignedInteger = i8 | i16 | (\n  i32 | i64\n)\n"
        "type UnsignedInteger = u8 | u16 | u32 | u64\n"
        "type Integer = SignedInteger | UnsignedInteger\n"
        "type Float = f32 | f64\n"
        "type Real = Integer | Float\n"
        "@<T: Integer>\n"
        "fn whole(value: @{T}) -> @{T}:\n"
        "  return value\n"
        "@<T: Real>\n"
        "fn number(value: @{T}) -> @{T}:\n"
        "  return value\n"
    )
    integers = [
        astx.Int8,
        astx.Int16,
        astx.Int32,
        astx.Int64,
        astx.UInt8,
        astx.UInt16,
        astx.UInt32,
        astx.UInt64,
    ]
    assert len(tree.nodes) == 2
    for function, members in zip(
        tree.nodes,
        [integers, [*integers, astx.Float32, astx.Float64]],
        strict=True,
    ):
        assert isinstance(function, astx.FunctionDef)
        params = astx.get_template_params(function.prototype)
        assert len(params) == 1
        assert isinstance(params[0].bound, astx.UnionType)
        assert [type(member) for member in params[0].bound.members] == members


def test_template_bound_diagnostic_keeps_nullable_series() -> None:
    """
    title: Template diagnostics show four distinct scalar and Series choices.
    """
    module = _parse(
        "```\ntitle: Nullable Series template bound\n```\n"
        "@<T: (\n  f64 | nullable[f64]\n  | series[f64]\n"
        "  | series[nullable[f64]]\n)>\n"
        "fn identity(value: @{T}) -> @{T}:\n  return value\n"
        "fn main() -> i32:\n  identity(true)\n  return 0\n"
    )
    with pytest.raises(SemanticError) as error:
        analyze(module)
    (diagnostic,) = error.value.diagnostics.diagnostics
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    assert diagnostic.message == (
        "Template argument 'Boolean' does not satisfy bound "
        "'Float64 | nullable[Float64] | SeriesType[Float64] | "
        "SeriesType[nullable[Float64]]' for parameter 'T' in 'identity'"
    )


def test_parse_template_method_with_inline_modifiers() -> None:
    """
    title: Parse one template method with modifiers and explicit call args.
    """
    tree = _parse(
        dedent(
            """
            class Math:
              @<T: i32 | f64>
              fn identity(value: @{T}) -> public static :: @{T}:
                return value

            fn main() -> i32:
              decimal: f64 = Math.identity<f64>(1.5)
              print(decimal)
              return 0
            """
        ).lstrip()
    )

    class_def = tree.nodes[0]
    assert isinstance(class_def, astx.ClassDefStmt)
    method = class_def.methods.nodes[0]
    assert isinstance(method, astx.FunctionDef)
    assert astx.is_template_node(method)
    assert astx.is_template_node(method.prototype)
    assert getattr(method.prototype, "is_static", False) is True

    template_params = astx.get_template_params(method.prototype)
    assert len(template_params) == 1
    assert template_params[0].name == "T"
    assert isinstance(template_params[0].bound, astx.UnionType)
    assert isinstance(
        method.prototype.args.nodes[0].type_,
        astx.TemplateTypeVar,
    )
    assert isinstance(method.prototype.return_type, astx.TemplateTypeVar)

    main = tree.nodes[1]
    assert isinstance(main, astx.FunctionDef)
    decimal_decl = main.body.nodes[0]
    assert isinstance(decimal_decl, astx.VariableDeclaration)
    call = decimal_decl.value
    assert isinstance(call, astx.StaticMethodCall)
    template_args = astx.get_template_args(call)
    assert template_args is not None
    assert len(template_args) == 1
    assert isinstance(template_args[0], astx.Float64)


@pytest.mark.parametrize(
    "code, expected",
    [
        (
            "@<>\nfn add(value: i32) -> i32:\n  return value\n",
            "empty template parameter block",
        ),
        (
            "@<T: i32 | f64> fn add(value: @{T}) -> @{T}:\n  return value\n",
            "template parameter block must appear on its own line",
        ),
        (
            dedent(
                """
                class Math:
                  @<T: i32 | f64>
                  value: int32 = 1
                """
            ).lstrip(),
            "template parameter blocks are only allowed "
            "before functions or methods",
        ),
        (
            "fn main() -> i32:\n  foo<i32>\n",
            "explicit template arguments are only allowed on call expressions",
        ),
        (
            "fn main() -> i32:\n  value.method<i32>\n",
            "explicit template arguments are only allowed on call expressions",
        ),
        (
            "fn main() -> i32:\n  Math.identity<f64>\n",
            "explicit template arguments are only allowed on call expressions",
        ),
    ],
)
def test_parse_template_error_paths(code: str, expected: str) -> None:
    """
    title: Reject unsupported template syntax placements and forms.
    parameters:
      code: Source code or diagnostic identifier.
      expected: Expected result for this case.
    """
    with pytest.raises(ParserException, match=expected):
        _parse(code)


def test_parse_incomplete_template_call_syntax_raises_parser_error() -> None:
    """
    title: Incomplete explicit template-call syntax must fail cleanly.
    """
    with pytest.raises(ParserException):
        _parse("fn main() -> i32:\n  foo<\n")


def test_parse_comparisons_do_not_trigger_template_call_handling() -> None:
    """
    title: Comparison operators should not be mistaken for template calls.
    """
    tree = _parse(
        dedent(
            """
            fn main() -> i32:
              a32: i32 = 32
              ok: bool = (a32 > 0) and (a32 < 100)
              return 0
            """
        ).lstrip()
    )

    assert isinstance(tree.nodes[0], astx.FunctionDef)


@pytest.mark.parametrize("suffix", ["", ": Type"])
def test_universal_parameter_locations(suffix: str) -> None:
    """
    title: Preserve written locations while normalizing both spellings.
    parameters:
      suffix: Optional explicit constraint.
    """
    module = _parse(
        f"@<\n  Item{suffix}, # comment\n>\n"
        "fn identity(value: @{Item}) -> @{Item}:\n  return value\n"
    )
    (param,) = astx.get_template_params(module.nodes[0])
    assert isinstance(param.bound, astx.UniversalTypeBound)
    assert param.name == "Item"
    assert (param.loc.line, param.loc.col) == (2, 3)
    header = param.header_loc
    assert header is not None
    assert (header.line, header.col, header.end_line, header.end_col) == (
        1,
        1,
        3,
        2,
    )
    if suffix:
        assert param.bound_loc is not None
        assert (param.bound_loc.line, param.bound_loc.col) == (2, 9)
    else:
        assert param.bound_loc is None


def test_union_argument_identity() -> None:
    """
    title: Reuse one specialization across nested aliases and member order.
    """
    module = _parse(
        "type Small = i8 | i16\ntype Width = Small | i32\n"
        "@<T>\nfn identity(value: @{T}) -> @{T}:\n  return value\n"
        "fn main() -> i32:\n  item: Width = 500\n"
        "  identity(item)\n  identity<Width>(item)\n"
        "  identity<\n    i32 | (i16 | i8),\n  >(item)\n"
        "  identity<i32>(7)\n  return 0\n"
    )
    analyze(module)
    first, second = astx.generated_template_nodes(module)
    assert isinstance(first, astx.FunctionDef)
    assert isinstance(second, astx.FunctionDef)
    assert isinstance(first.prototype.return_type, astx.UnionType)
    assert isinstance(second.prototype.return_type, astx.Int32)


@pytest.mark.parametrize(
    ("bound", "argument"),
    [("i32", "i64"), ("i8 | i32", "i8 | i32")],
)
def test_exact_bound_diagnostic(bound: str, argument: str) -> None:
    """
    title: Anchor a failed constraint at the type argument and its declaration.
    parameters:
      bound: Declared singleton or finite domain.
      argument: Explicit argument outside the domain.
    """
    module = _parse(
        f"@<T: {bound}>\nfn identity(x: @{{T}}) -> @{{T}}:\n  return x\n"
        f"fn main() -> i32:\n  identity<{argument}>(7)\n  return 0\n"
    )
    with pytest.raises(SemanticError, match="does not satisfy bound") as err:
        analyze(module)
    (diagnostic,) = err.value.diagnostics.diagnostics
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    site = diagnostic.resolved_source()
    declaration = diagnostic.related[0].resolved_source()
    assert site and (site.line, site.col) == (5, 12)
    assert declaration and (declaration.line, declaration.col) == (1, 6)


@pytest.mark.parametrize(
    ("header", "body", "call", "message"),
    [
        ("T", "x", "f<i8>(128)", "not representable"),
        ("T", "x", "f<i64 | f64>(1)", "no lossless scalar storage"),
        ("T", "x", 'f<str>("a")', "cannot return a borrowed string"),
        ("T", "x + x", "f(true)", "invalid for T = Boolean"),
        ("T, U: i32", "x", "f(1)", "Cannot infer template argument"),
        ("T, U", "x", "f<i32>(1)", "template arguments but expects 2"),
        ("T: Type | i32", "x", "f(1)", "use 'Type' alone"),
        ("T", "f<nullable[@{T}]>(x)", "f(1)", "recursive universal template"),
    ],
)
def test_universal_bound_rejections(
    header: str, body: str, call: str, message: str
) -> None:
    """
    title: Check argument inference, storage and operations at specialization.
    parameters:
      header: Template parameter list.
      body: Expression returned from the template.
      call: Invocation to check.
      message: Required diagnostic.
    """
    module = _parse(
        f"@<{header}>\nfn f(x: @{{T}}) -> @{{T}}:\n  return {body}\n"
        f"fn main() -> i32:\n  {call}\n  return 0\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)


def test_type_is_contextual() -> None:
    """
    title: Preserve ordinary uses of Type and report ambiguous bound names.
    """
    analyze(_parse("type Type = i32\nfn f(x: Type) -> Type:\n  return x\n"))
    with pytest.raises(ParserException, match="ambiguous bound 'Type'"):
        _parse(
            "import Type from lib\n@<T: Type>\nfn f(x: @{T}) -> @{T}:\n"
            "  return x\n"
        )


def test_angle_comparisons_with_type_spelling() -> None:
    """
    title: Preserve a comparison when a value also names a local type.
    """
    module = _parse(
        "type Width = i32\nfn f(x: i32, Width: i32) -> bool:\n"
        "  return x < Width > (1)\n"
    )
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    statement = function.body.nodes[0]
    assert isinstance(statement, astx.FunctionReturn)
    assert isinstance(statement.value, astx.CompareOp)


@pytest.mark.parametrize("header", ["@<T:>", "@<T, T>", "@<T: Type", "@<i32>"])
def test_malformed_template_header(header: str) -> None:
    """
    title: Reject malformed or conflicting template declarations.
    parameters:
      header: Invalid template header.
    """
    with pytest.raises(ParserException):
        _parse(f"{header}\nfn f() -> i32:\n  return 0\n")


def test_invalid_concrete_parameter_borrow() -> None:
    """
    title: Reject an unsupported borrow after selecting a universal parameter.
    """
    module = _parse(
        "@<T>\nfn f(value: &@{T}) -> i32:\n  return 0\n"
        "fn main() -> i32:\n  value: i32 = 1\n  return f<str>(&value)\n"
    )
    with pytest.raises(SemanticError, match="borrowed parameters require"):
        analyze(module)


def test_static_and_value_spreads_are_distinct() -> None:
    """
    title: Retain static labels, nested types, and both kinds of spread.
    """
    function = _parse(
        "@<[*A, **K: i32 | i64], R>\n"
        "fn forward(*args: @{A}, **row: @{K}) -> @{R}:\n"
        "  return send<[*@{A}, **@{K}], extra: i32 | i64>(*args, **row)\n"
    ).nodes[0]
    assert isinstance(function, astx.FunctionDef)
    contract = function.prototype.template_contract
    assert contract is not None
    (shape,) = contract.alternatives
    group, result = shape.slots
    assert result.name == "R"
    a, k = group.children
    assert (a.name, a.kind, a.cardinality) == ("A", "Any", "*")
    assert (k.name, k.kind, k.cardinality) == ("K", "Field", "*")
    assert isinstance(k.bound, astx.UnionType)
    statement = function.body.nodes[0]
    assert isinstance(statement, astx.FunctionReturn)
    call = statement.value
    assert isinstance(call, astx.FunctionCall)
    static = astx.get_template_group(call)
    assert static is not None
    assert static.labels == (None, "extra")
    inner, field = static.arguments
    assert isinstance(inner, astx.AnnotationGroup)
    assert isinstance(field, astx.UnionType)
    first, second = inner.arguments
    assert isinstance(first, astx.AnnotationSpread) and not first.named
    assert isinstance(second, astx.AnnotationSpread) and second.named
    assert (first.loc.line, first.loc.col, second.loc.col) == (3, 16, 23)
    location = static.label_locs[1]
    assert location is not None
    assert (location.col, field.loc.col) == (32, 39)
    assert isinstance(call.args[0], astx.PackExpansion)
    assert isinstance(call.keywords[0].value, astx.PackExpansion)


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("f.advance(true)", "argument|overload|matching"),
        ('alias["id"] = alias["id"]', "read-only"),
        ('alias["id"].nullable = true', "read-only"),
        ("n: Type = alias[42]", "one string key"),
    ],
)
def test_schema_rejections(expression: str, message: str) -> None:
    """
    title: Reject incompatible arguments and mutation through metadata aliases.
    parameters:
      expression: Operation on a concrete frame or its metadata alias.
      message: Diagnostic for the violated contract.
    """
    module = _parse(
        "@<**FIELDS>\nclass Frame:\n"
        "  schema: const :: Map[str, Type] = @{FIELDS}\n"
        '  fn advance(self, x: @{FIELDS["id"]}) -> none:\n    return\n'
        "fn main() -> i32:\n  f: Frame[id: i32] = Frame()\n"
        "  alias: Map[str, Type] = f.schema\n"
        f"  {expression}\n  return 0\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)


@pytest.mark.parametrize("prefix", ["x: ", "return "])
@pytest.mark.parametrize(
    ("reference", "message", "at"),
    [
        ('@{FIELDS}["retries"]', "put the index inside", "["),
        ("@{FIELDS[key]}", "requires a static", "key"),
    ],
)
def test_invalid_template_projection(
    prefix: str, reference: str, message: str, at: str
) -> None:
    """
    title: Locate invalid projections in type and value positions.
    parameters:
      prefix: Source position for a type or value.
      reference: Invalid lookup of the template pack.
      message: Expected diagnostic.
      at: Token where the parser should report the error.
    """
    line = f"    {prefix}{reference}"
    with pytest.raises(ParserException, match=message) as raised:
        _parse(
            "@<**FIELDS>\nclass Frame:\n"
            "  fn use(self, key: str) -> Type:\n" + line + "\n"
        )
    assert raised.value.code == "ARX-PARSE-TEMPLATE-REF"
    assert raised.value.location is not None
    assert (raised.value.location.line, raised.value.location.col) == (
        4,
        line.index(at) + 1,
    )


@pytest.mark.parametrize("spread", ["*@{FIELDS}", "**@{FIELDS}"])
def test_standalone_schema_spread(spread: str) -> None:
    """
    title: Require an argument list to receive a pack expansion.
    parameters:
      spread: Standalone expansion used as a field initializer.
    """
    with pytest.raises(ParserException, match="Expected an expression"):
        _parse("@<**FIELDS>\nclass Info:\n  value: Type = " + spread + "\n")


@pytest.mark.parametrize("stars", ["*", "**"])
def test_class_body_rejects_pack_fields(stars: str) -> None:
    """
    title: Reject pack-generated attributes at the first star.
    parameters:
      stars: Positional or named expansion in a class body.
    """
    with pytest.raises(
        ParserException, match="pack expansions cannot declare class fields"
    ) as raised:
        _parse(f"@<{stars}FIELDS>\nclass Test:\n  {stars}@{{FIELDS}}\n")
    location = raised.value.location
    assert location is not None and (location.line, location.col) == (3, 3)


def test_empty_positional_type_projection() -> None:
    """
    title: Reject indexing a statically empty positional type pack.
    """
    module = _parse(
        "@<*ARGS>\nfn dtype() -> Type:\n  return @{ARGS[0]}\n"
        "fn main() -> i32:\n  t: Type = dtype<>()\n  return 0\n"
    )
    with pytest.raises(SemanticError, match="type pack index out of bounds"):
        analyze(module)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('v: i64 = f["missing"]', "unknown column"),
        ("v: i64 = f[key]", "literal string labels"),
        ('f[["id", "id"]]', "duplicate column"),
        ("f[[]]", "at least one label"),
        ('f[["id"]]', "selected schema in order"),
        ("f.id", "record with the selected field"),
        ("f[1:2]", "preserve the receiver type"),
        ("f.append(id=true, score=1.0)", "argument|overload"),
        ("f.append(id=1)", "argument|overload"),
    ],
)
def test_frame_selection_contract(body: str, message: str) -> None:
    """
    title: Reject invalid labels, row arguments and incorrect selection hooks.
    parameters:
      body: User operation against the same two-column frame.
      message: Diagnostic expected from semantic analysis.
    """
    module = _parse(
        "@<**F+>\nclass Frame:\n"
        "  @<**S>\n  fn __project__(self) -> Frame[**@{F}]:\n    return self\n"
        "  @<**S>\n  fn __columns__(self) -> Frame[**@{F}]:\n    return self\n"
        "  fn __slice__(self, start: i64 = 0, stop: i64 = 0, "
        "step: i64 = 1) -> bool:\n"
        "    return true\n"
        "  fn append(self, **row: @{F}) -> none:\n    return\n"
        "fn use(f: Frame[id: i64, score: f32], key: str) -> none:\n"
        f"  {body}\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)


@pytest.mark.parametrize("start", ["start: i64", "start: i32 = 0"])
def test_slice_hook_bounds(start: str) -> None:
    """
    title: Reject slice hooks without three defaulted signed 64-bit bounds.
    parameters:
      start: Invalid first parameter supplied by the hook author.
    """
    module = _parse(
        "class Window:\n"
        f"  fn __slice__(self, {start}, stop: i64 = 0, step: i64 = 1) "
        "-> Window:\n    return self\n"
        "fn use(w: Window) -> Window:\n  return w[1:2]\n"
    )
    with pytest.raises(SemanticError, match="defaulted i64 bounds"):
        analyze(module)


@pytest.mark.parametrize(
    ("storage", "message"),
    [
        ("Record[MapTypes[@{F}, Binary]]", "unary type template"),
        ("Record[MapTypes[@{F}, Numeric]]", "bound|constraint"),
        ("Record[MapTypes[i32, Unary]]", "named schema"),
    ],
)
def test_mapped_schema_constraints(storage: str, message: str) -> None:
    """
    title: Check arity and each individual field against the mapped template.
    parameters:
      storage: Record field annotation to specialize.
      message: Failure expected for the selected schema.
    """
    module = _parse(
        '@<[**F]>\nclass Record:\n  a: @{F["a"]}\n'
        "@<T>\nclass Unary:\n  data: @{T}\n"
        "@<T: i32>\nclass Numeric:\n  data: @{T}\n"
        "@<T, U>\nclass Binary:\n  data: @{T}\n"
        f"@<**F>\nclass Test:\n  data: {storage}\n"
        "fn use(t: Test[a: i32, b: bool]) -> none:\n  return\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)


@pytest.mark.parametrize(
    ("declaration", "body", "message"),
    [
        (
            "@<**F+>\nclass Frame:\n  schema: const :: Map[str, Type] = @{F}",
            "f: Frame[] = Frame()",
            "at least",
        ),
        (
            '@<**F>\nclass Record:\n  id: @{F["id"]}',
            "r: Record[id: i32] = Record()\n  r.id = true",
            "mismatch|Cannot assign|cannot assign",
        ),
        (
            '@<**F>\nclass Record:\n  id: @{F["id"]}',
            "r: Record[id: i32, hidden: bool] = Record()\n  r.hidden",
            "has no attribute 'hidden'",
        ),
        (
            '@<**F>\nclass Record:\n  id: @{F["id"]}\n'
            "  fn __init__(self, **items: @{F}) -> none:\n    return",
            "r: Record[id: i32] = Record(1)",
            "keyword-only constructor",
        ),
        (
            "@<**F>\nclass Record:\n  fn read(self) -> none:\n"
            "    while true:\n      for key in @{F}:\n        break",
            "r: Record[id: i32] = Record()",
            "cannot target a static schema loop",
        ),
    ],
)
def test_record_rejections(declaration: str, body: str, message: str) -> None:
    """
    title: Diagnose invalid layouts, writes, constructor modes and loop exits.
    parameters:
      declaration: Frame or record declaration to check.
      body: Located client code.
      message: Expected semantic diagnostic.
    """
    with pytest.raises(SemanticError, match=message):
        analyze(_parse(f"{declaration}\nfn use() -> none:\n  {body}\n"))


@pytest.mark.parametrize("target", ["frame.score", 'frame["score"]'])
def test_column_snapshot_is_not_assignable(target: str) -> None:
    """
    title: Reject assignment to the result of single-column selection.
    parameters:
      target: Ordinary selection of a snapshotted field.
    """
    module = _parse(
        "class Score:\n  score: f32\n"
        "@<**F>\nclass Frame:\n"
        "  @<**S>\n  fn __columns__(self) -> Score:\n"
        "    return Score()\n"
        "fn use(frame: Frame[score: f32]) -> none:\n"
        f"  {target} = 1.5\n"
    )
    with pytest.raises(SemanticError, match="cannot assign to a column"):
        analyze(module)


@pytest.mark.parametrize(
    ("statement", "identifier"),
    [
        ("return T", "T"),
        ("return @T", "T"),
        ("value: T = 0", "T"),
        ("return helper<T>()", "T"),
        ("return helper<**T>()", "T"),
        ("@{missing}", "missing"),
        ("return helper<**@{missing}>()", "missing"),
    ],
)
def test_explicit_reference_diagnostics(
    statement: str, identifier: str
) -> None:
    """
    title: Locate stale and undeclared references at the offending name.
    parameters:
      statement: Statement in a generic function.
      identifier: Source name responsible for the diagnostic.
    """
    source = "@<T>\nfn f() -> Type:\n  " + statement + "\n"
    with pytest.raises(ParserException) as raised:
        _parse(source)
    error = raised.value
    assert error.code == "ARX-PARSE-TEMPLATE-REF"
    assert error.location is not None
    assert (error.location.line, error.location.col) == (
        3,
        statement.index(identifier) + 3,
    )
    if identifier == "T":
        assert "@{T}" in error.message


def test_explicit_reference_spans_and_shadowing() -> None:
    """
    title: Preserve the explicit reference span alongside ordinary bindings.
    """
    module = _parse(
        "@<T>\nfn sample(x: i32, T: i32) -> Type:\n"
        "  @{T}\n  flag: bool = x<T\n  return @{T}\n"
    )
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    reference = function.body.nodes[0]
    assert isinstance(reference, astx.TemplateValueRef)
    assert (reference.loc.line, reference.loc.col, reference.loc.end_col) == (
        3,
        3,
        7,
    )
    analyze(module)


def test_runtime_argument_cannot_name_a_static_result() -> None:
    """
    title: Diagnose a parameter used as a static return type at its name.
    """
    with pytest.raises(ParserException) as raised:
        _parse("fn bad(key: i32) -> @{key}:\n  return key\n")
    assert "no template parameter named 'key'" in raised.value.message
    assert raised.value.location is not None
    assert raised.value.location.col == 23


@pytest.mark.parametrize(
    ("declaration", "message"),
    [
        (
            "class Box:\n  x: static :: i32 = 7\n"
            "  fn get(self) -> @{self.x.type}:\n    return 0\n",
            "static field",
        ),
        (
            "class Box:\n  x: i32\n"
            "  fn get() -> static :: @{self.x.type}:\n    return 0\n",
            "instance receiver",
        ),
        (
            "class Parent:\n  x: private :: i32\nclass Box(Parent):\n"
            "  fn get(self) -> @{self.x.type}:\n    return 0\n",
            "private field",
        ),
    ],
)
def test_field_query_access(declaration: str, message: str) -> None:
    """
    title: Apply instance field visibility and storage rules to queries.
    parameters:
      declaration: Class and method using a receiver field query.
      message: Reason the field is inaccessible through this receiver.
    """
    with pytest.raises(SemanticError, match=message):
        analyze(_parse(declaration))


def test_field_query_through_plain_intermediate_class() -> None:
    """
    title: Retain inherited substitutions across an ordinary subclass.
    """
    source = (
        "@<T>\nclass Base:\n  payload: @{T}\n"
        "class IntegerBox(Base<i64>):\n  count: auto = 4\n"
        "class Child(IntegerBox):\n"
        "  fn payload_value(self) -> @{self.payload.type}:\n"
        "    return self.payload\n"
        "  fn size(self) -> @{self.count.type}:\n    return self.count\n"
        "fn main() -> i32:\n  child: Child = Child()\n"
        "  child.payload = 4294967296\n  n: i64 = child.payload_value()\n"
        "  return child.size()\n"
    )
    analyze(_parse(source))


def test_same_name_for_nominal_type_and_template_parameter() -> None:
    """
    title: Resolve module types and template parameters by written spelling.
    """
    module = _parse(
        "class T:\n  flag: bool\n"
        "@<T>\nclass Box:\n  ordinary: T\n  bound: @{T}\n"
        "fn main() -> i32:\n  box: Box[i32] = Box()\n"
        "  box.ordinary = T()\n  box.bound = 7\n  return box.bound\n"
    )
    analyze(module)
