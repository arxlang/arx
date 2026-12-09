"""
title: Tests for Arx dataframe helpers and parser paths.
"""

from __future__ import annotations

from textwrap import dedent

import astx
import pytest

from arx.exceptions import ParserException
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.parser import Parser
from irx.analysis import SemanticError

from .file_support import analyze_arx


def _parse_module(code: str) -> astx.Module:
    """
    title: Parse one Arx module snippet.
    parameters:
      code: Source code or diagnostic identifier.
    returns: Parsed one Arx module snippet.
    """
    ArxIO.string_to_buffer(dedent(code).lstrip())
    return Parser().parse(Lexer().lex())


def test_parse_dataframe_type_constructor_and_column_access() -> None:
    """
    title: Parse DataFrame types, constructor calls, and both access styles.
    """
    tree = _parse_module(
        """
        fn main() -> i32:
          rows: dataframe = dataframe({
            id: [1, 2, 3],
            score: [0.5, 0.8, 1.0],
          }, schema={"id": i32, "score": f64})
          score: series[f64] = rows.score
          ids: series[i32] = rows["id"]
          return cast(rows.nrows(), i32)
        """
    )

    function = tree.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    rows = function.body.nodes[0]
    assert isinstance(rows, astx.VariableDeclaration)
    assert isinstance(rows.type_, astx.AnnotationName)
    assert isinstance(rows.value, astx.DataFrameLiteral)
    assert [col.name for col in rows.value.type_.columns] == ["id", "score"]

    score = function.body.nodes[1]
    assert isinstance(score, astx.VariableDeclaration)
    assert isinstance(score.type_, astx.SeriesType)
    assert isinstance(score.value, astx.FieldAccess)
    assert score.value.field_name == "score"

    ids = function.body.nodes[2]
    assert isinstance(ids, astx.VariableDeclaration)
    assert isinstance(ids.type_, astx.SeriesType)
    assert isinstance(ids.value, astx.SubscriptExpr)
    assert isinstance(ids.value.index, astx.LiteralString)
    assert ids.value.index.value == "id"


@pytest.mark.parametrize(
    "operation, positional, keywords, templated",
    [
        ("nrows()", 0, 0, False),
        ("ncols(1)", 1, 0, False),
        ("nrows(ignored=1)", 0, 1, False),
        ("ncols<i32>()", 0, 0, True),
    ],
)
def test_metadata_calls_preserve_generic_syntax(
    operation: str, positional: int, keywords: int, templated: bool
) -> None:
    """
    title: Metadata signature validity never depends on a parser type guess.
    parameters:
      operation: Operation to resolve or execute.
      positional: Positional.
      keywords: Keywords.
      templated: Whether to use templated.
    """
    source = (
        f"fn frame() -> dataframe:\n"
        f'  return dataframe({{x:[1]}}, schema={{"x": i32}})\n'
        f"fn main() -> i32:\n"
        f"  typed: dataframe = frame()\n"
        f"  inferred: auto = frame()\n"
        f"  typed.{operation}\n"
        f"  inferred.{operation}\n"
        f"  return 0\n"
    )
    module = _parse_module(source)
    function = module.nodes[-1]
    assert isinstance(function, astx.FunctionDef)
    method = operation.partition("(")[0].partition("<")[0]
    for line, receiver, call in zip(
        (6, 7), ("typed", "inferred"), function.body.nodes[2:4]
    ):
        assert isinstance(call, astx.MethodCall)
        assert isinstance(call.receiver, astx.Identifier)
        assert call.receiver.name == receiver
        assert call.method_name == method
        assert len(call.args) == positional
        assert len(call.keywords) == keywords
        if positional:
            assert isinstance(call.args[0], astx.LiteralInteger)
            assert call.args[0].value == 1
        if keywords:
            assert call.keywords[0].name == "ignored"
            assert isinstance(call.keywords[0].value, astx.LiteralInteger)
            assert call.keywords[0].value.value == 1
        arguments = astx.get_template_args(call)
        if templated:
            assert arguments is not None and len(arguments) == 1
            assert isinstance(arguments[0], astx.Int32)
        else:
            assert arguments is None
        assert call.loc.line == line
        assert (
            call.loc.col
            == source.splitlines()[line - 1].index(call.method_name) + 1
        )


def test_parse_runtime_schema_dataframe_annotations() -> None:
    """
    title: Runtime schemas support owned conversions but not untyped literals.
    """
    tree = _parse_module(
        """
        extern sink(rows: dataframe) -> none

        fn accept(rows: dataframe) -> i32:
          return cast(rows.nrows(), i32)
        """
    )

    extern = tree.nodes[0]
    assert isinstance(extern, astx.FunctionPrototype)
    extern_type = extern.args.nodes[0].type_
    assert isinstance(extern_type, astx.AnnotationName)
    assert extern_type.parts == ("dataframe",)

    function = tree.nodes[1]
    assert isinstance(function, astx.FunctionDef)
    arg_type = function.prototype.args.nodes[0].type_
    assert isinstance(arg_type, astx.AnnotationName)
    assert arg_type.parts == ("dataframe",)
    returned = function.body.nodes[0]
    assert isinstance(returned, astx.FunctionReturn)
    assert isinstance(returned.value, astx.Cast)
    assert isinstance(returned.value.value, astx.MethodCall)
    assert returned.value.value.method_name == "nrows"


def test_metadata_names_remain_columns_when_not_called() -> None:
    """
    title: Metadata method names do not steal non-call column access.
    """
    module = _parse_module(
        "fn main() -> i32:\n"
        "  frame: dataframe = dataframe({nrows:[1], ncols:[2]}, "
        'schema={"nrows": i32, "ncols": i32})\n'
        "  frame.nrows\n"
        "  frame.ncols\n"
        "  frame.nrows()\n"
        "  return 0\n"
    )
    main = module.nodes[0]
    assert isinstance(main, astx.FunctionDef)
    for name, access in zip(("nrows", "ncols"), main.body.nodes[1:3]):
        assert isinstance(access, astx.FieldAccess)
        assert access.field_name == name
    assert isinstance(main.body.nodes[3], astx.MethodCall)


@pytest.mark.parametrize(
    "call", ["frame.nrows(", "frame.nrows(ignored=1, 2)", "frame.ncols<i32>("]
)
def test_malformed_metadata_call_syntax_still_fails_in_parser(
    call: str,
) -> None:
    """
    title: Routing signature policy to IRx does not admit malformed call
      syntax.
    parameters:
      call: Call being processed.
    """
    with pytest.raises(ParserException):
        _parse_module(
            f"fn main() -> i32:\n"
            f'  frame: dataframe = dataframe({{x:[1]}}, schema={{"x": i32}})\n'
            f"  {call}\n"
            f"  return 0\n"
        )


@pytest.mark.parametrize(
    ("constructor", "value", "kind"),
    [
        ("date", "2026-01-01", astx.LiteralDate),
        ("time", "01:02:03", astx.LiteralTime),
    ],
)
def test_parse_temporal_constructors(
    constructor: str, value: str, kind: type[astx.AST]
) -> None:
    """
    title: Temporal constructors emit existing reusable ASTx nodes.
    parameters:
      constructor: Constructor.
      value: Value to process.
      kind: Kind of value or operation.
    """
    tree = _parse_module(f'fn main() -> none:\n  {constructor}("{value}")\n')
    function = tree.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    assert isinstance(function.body.nodes[0], kind)


def test_reject_untyped_dataframe_literal() -> None:
    """
    title: A runtime schema does not infer heterogeneous literal columns.
    """

    with pytest.raises(ParserException, match="requires schema"):
        analyze_arx(
            _parse_module(
                """
            fn bad() -> none:
              rows: dataframe = dataframe({id: [1]})
              return none
            """
            )
        )


def test_dataframe_constructor_requires_declared_columns() -> None:
    """
    title: DataFrame literals are checked against the declared static schema.
    """
    with pytest.raises(SemanticError, match="missing columns: score"):
        analyze_arx(
            _parse_module(
                """
            fn bad() -> none:
              rows: dataframe = dataframe({
                id: [1, 2, 3],
              }, schema={"id": i32, "score": f64})
              return none
            """
            )
        )


def test_dataframe_name_tracking_respects_inner_scope_shadowing() -> None:
    """
    title: Inner non-DataFrame variables shadow outer DataFrame bindings.
    """
    tree = _parse_module(
        """
        fn main() -> i32:
          rows: dataframe = dataframe({id: [1]}, schema={"id": i32})
          if true:
            rows: i32 = 1
            return rows.nrows()
          return 0
        """
    )

    function = tree.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    branch = function.body.nodes[1]
    assert isinstance(branch, astx.IfStmt)
    result = branch.then.nodes[1]
    assert isinstance(result, astx.FunctionReturn)
    assert isinstance(result.value, astx.MethodCall)
    assert not isinstance(result.value, astx.DataFrameRowCount)


def test_dataframe_string_and_nullable_columns() -> None:
    """
    title: DataFrame annotations model strings and nullable columns directly.
    """
    tree = _parse_module(
        """
        fn good() -> none:
          rows: dataframe = dataframe({name: [none]},\
              schema={"name": str | none})
          return none
        """
    )
    function = analyze_arx(tree).nodes[-1]
    assert isinstance(function, astx.FunctionDef)
    rows = function.body.nodes[0]
    assert isinstance(rows, astx.VariableDeclaration)
    assert isinstance(rows.type_, astx.DataFrameType)
    assert rows.type_.columns is not None
    assert rows.type_.columns[0].nullable
    assert isinstance(rows.type_.columns[0].type_, astx.String)
    _parse_module("fn good(value: series[str]) -> none:\n  return none")


def test_dataframe_invalid_nullable_union() -> None:
    """
    title: Reject arbitrary unions rather than pretending they are nullable
      fields.
    """
    with pytest.raises(SemanticError, match=r"type \| none"):
        analyze_arx(
            _parse_module(
                'fn bad() -> none:\n  rows: auto = dataframe(schema={"x": '
                "i64 | str})\n  return none"
            )
        )


@pytest.mark.parametrize(
    "annotation",
    [
        "decimal128[12, -2]",
        "decimal256[60, 3]",
        'timestamp["ns", "UTC"]',
        'time["ms"]',
        "binary[8]",
        "large_string",
        "large_binary",
        "arrow_list[nullable[i32]]",
        "large_list[i32]",
        "fixed_list[i64, 2]",
        "dictionary[i8, str]",
        "arrow_map[str, nullable[i32]]",
        "arrow_struct[x:nullable[i32], label:str]",
    ],
)
def test_parse_parameterized_columns(annotation: str) -> None:
    """
    title: Parse storage parameters without treating them as expressions.
    parameters:
      annotation: Annotation.
    """
    tree = _parse_module(
        "fn accept() -> i32:\n"
        f'  frame: auto = dataframe(schema={{"x": {annotation} | none}})\n'
        "  return 0\n"
    )
    function = analyze_arx(tree).nodes[-1]
    assert isinstance(function, astx.FunctionDef)
    frame = function.body.nodes[0].value.type_
    assert isinstance(frame, astx.DataFrameType) and frame.columns is not None
    assert isinstance(frame.columns[0].type_, astx.ColumnType)
    assert frame.columns[0].nullable


@pytest.mark.parametrize(
    "annotation",
    [
        'timestamp["hours"]',
        "decimal128[39, 0]",
        "fixed_list[i32, 0]",
        "arrow_struct[x:i32, x:i32]",
        "series[i32 | f32]",
        "binary[-1]",
        "decimal128[1099511627776, 0]",
        "binary[1099511627776]",
        "fixed_list[i32, 1099511627776]",
    ],
)
def test_reject_invalid_column_parameters(annotation: str) -> None:
    """
    title: Invalid column syntax and physical parameters fail actionably.
    parameters:
      annotation: Annotation.
    """
    with pytest.raises(ParserException):
        _parse_module(
            "fn accept() -> i32:\n"
            f'  frame: auto = dataframe(schema={{"x": {annotation}}})\n'
            "  return 0\n"
        )


def test_native_and_nominal_schema_specializations() -> None:
    """
    title: Preserve column order and nullable types across aliases and class
      shadowing.
    """
    source = """
    import dataframe as Frame from builtins.collections
    @<**COLUMNS+>
    class dataframe:
      count: i32 = 1
    type Label = str | none
    fn schemas(a: Frame,
               b: dataframe[id:i64, label:Label],
               c: dataframe[label:Label, id:i64]) -> i32:
      other: dataframe[id:i64] = dataframe()
      return b.count + c.count + other.count
    """
    module = analyze_arx(_parse_module(source))
    function = next(n for n in module.nodes if isinstance(n, astx.FunctionDef))
    native, first, reordered = (arg.type_ for arg in function.prototype.args)
    assert isinstance(native, astx.DataFrameType) and native.columns is None
    assert isinstance(first, astx.ClassType) and isinstance(
        reordered, astx.ClassType
    )
    assert first.name != reordered.name


@pytest.mark.parametrize(
    ("declaration", "message"),
    [
        ("type Shape[x: Any] | [x: Any]", "overlapping"),
        ("type Shape[x: Any*, y: Any]", "end its bracket"),
        ("type Shape[x: Any, x: Any]", "duplicate annotation slot"),
        ("type Shape[x: Any] | [x: Value[i64]]", "disagree"),
        (
            "@<**COLUMNS+ | ...>\nclass Row:\n"
            "  fn record(self, **values: @{COLUMNS}) -> none:\n"
            "    return none",
            "every alternative",
        ),
        (
            "fn f(x: dataframe[a:i32]) -> none:\n  return none",
            "use bare dataframe",
        ),
        (
            "fn f(x: dataframe[...]) -> none:\n  return none",
            "use bare dataframe",
        ),
    ],
)
def test_invalid_schema_contracts(declaration: str, message: str) -> None:
    """
    title: Reject ambiguous declarations and ill-shaped field applications.
    parameters:
      declaration: Source containing an invalid pattern or application.
      message: Expected diagnostic text.
    """
    with pytest.raises(SemanticError, match=message):
        analyze_arx(_parse_module(declaration))


@pytest.mark.parametrize(
    "imports, name",
    [
        ("import dataframe as Frame from builtins.collections", "Frame"),
        ("type Frame = dataframe", "Frame"),
        ("import builtins.collections as tables", "tables.dataframe"),
    ],
)
def test_imported_dataframe_constructor(imports: str, name: str) -> None:
    """
    title: Resolve annotations and schema constructors through the same import.
    parameters:
      imports: Arx import statement.
      name: Imported spelling of the builtin.
    """
    source = (
        f"{imports}\nfn empty() -> {name}:\n"
        f'  return {name}(schema={{"id": i64}})\n'
    )
    function = analyze_arx(_parse_module(source)).nodes[-1]
    assert isinstance(function.prototype.return_type, astx.DataFrameType)
    assert function.prototype.return_type.columns is None


@pytest.mark.parametrize("old", ["dataframe[id: i64]", "dataframe[...]"])
def test_dataframe_migration_location(old: str) -> None:
    """
    title: Report the rejected annotation at the bracket.
    parameters:
      old: Legacy dataframe annotation.
    """
    source = f"fn identity(rows: {old}) -> dataframe:\n  return rows\n"
    with pytest.raises(SemanticError) as error:
        analyze_arx(_parse_module(source))
    diagnostic = error.value.diagnostics.diagnostics[0]
    assert "dataframe(schema={...})" in diagnostic.message
    location = diagnostic.resolved_source()
    assert location is not None and location.col == source.index("[") + 1


def test_reassigned_frame_discards_original_column_information() -> None:
    """
    title: A conditional replacement cannot reuse the original column ordinal.
    """
    with pytest.raises(SemanticError, match="requires a static schema"):
        analyze_arx(
            _parse_module(
                "fn get(flag: bool) -> i32:\n"
                '  rows: dataframe = dataframe(schema={"x": i32})\n'
                "  if flag:\n"
                '    rows = dataframe(schema={"y": i64})\n'
                "  return rows.x[0]\n"
            )
        )


@pytest.mark.parametrize(
    "schema, message",
    [('{"id": i64, "id": f32}', "duplicate"), ("{}", "at least one")],
)
def test_dataframe_schema_labels(schema: str, message: str) -> None:
    """
    title: Reject duplicate labels and empty schemas during construction.
    parameters:
      schema: Constructor schema.
      message: Expected parser diagnostic.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(
            f"fn empty() -> dataframe:\n  return dataframe(schema={schema})"
        )
