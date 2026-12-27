"""
title: Test parser methods.
"""

from decimal import Decimal
from textwrap import dedent

import astx
import astx as irx_astx
import pytest

from arx.exceptions import ParserException
from arx.io import ArxIO
from arx.lexer import Lexer, TokenList
from arx.parser import Parser
from irx.analysis import SemanticError

from .file_support import analyze_arx


def _parse_module(code: str, module_name: str = "main") -> astx.Module:
    """
    title: Parse one module-sized source snippet.
    parameters:
      code: Source code or diagnostic identifier.
      module_name: Module name to resolve.
    returns: Parsed one module-sized source snippet.
    """
    ArxIO.string_to_buffer(code)
    tree = Parser().parse(Lexer().lex(), module_name)
    assert isinstance(tree, astx.Module)
    return tree


@pytest.mark.parametrize(
    "expression,arity",
    [
        ("(1)", None),
        ("()", 0),
        ("1,", 1),
        ("(1,)", 1),
        ("1, 2", 2),
        ("(1,\n    2,\n  )", 2),
    ],
)
def test_return_tuple_shape(expression: str, arity: int | None) -> None:
    """
    title: Preserve the difference between grouping and tuple construction.
    parameters:
      expression: Source expression following return.
      arity: Number of tuple positions, or None for a grouped scalar.
    """
    module = _parse_module(f"fn values() -> i32:\n  return {expression}\n")
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    statement = function.body.nodes[0]
    assert isinstance(statement, astx.FunctionReturn)
    if arity is None:
        assert isinstance(statement.value, astx.LiteralInteger)
    else:
        assert isinstance(statement.value, astx.TupleExpr)
        assert len(statement.value.elements) == arity
        assert statement.value.get_struct()


@pytest.mark.parametrize(
    "body,diagnostic",
    [
        ("return 1,", "expects TupleType"),
        ('return "wrong", 2', "expects TupleType"),
        ('p: auto = (1, "ok")\n  return p[i], "ok"', "constant integer index"),
        ('p: auto = (1, "ok")\n  return p[2], "ok"', "outside a tuple"),
        (
            'p: auto = (1, "ok")\n  p[0] = 3\n  return p',
            "tuple elements are immutable",
        ),
    ],
)
def test_tuple_rejections(body: str, diagnostic: str) -> None:
    """
    title: Reject return shape mismatches and invalid position access.
    parameters:
      body: Statements for a function returning two typed values.
      diagnostic: Expected semantic diagnostic.
    """
    module = _parse_module(
        f"fn values(i: i32) -> tuple[i32, str]:\n  {body}\n"
    )
    with pytest.raises(SemanticError, match=diagnostic):
        analyze_arx(module)


def test_multiline_expression_group_ignores_continuation_indent() -> None:
    """
    title: Keep nested expression groups and surrounding blocks distinct.
    """
    module = _parse_module(
        "fn choose() -> i32:\n"
        "  value: i32 = (\n"
        "    (1\n"
        "       + 2)\n"
        "    * 3\n"
        " )\n"
        "  if (\n"
        "    value == 9 or # continue the condition\n\n"
        "false\n"
        "  ):\n"
        "    return value\n"
        "  return 0\n"
        "fn sibling() -> i32:\n  return 1\n"
    )
    function, sibling = module.nodes
    assert isinstance(function, astx.FunctionDef)
    assert isinstance(sibling, astx.FunctionDef)
    declaration, branch, returned = function.body.nodes
    assert isinstance(declaration, astx.VariableDeclaration)
    assert isinstance(declaration.value, astx.BinaryOp)
    assert declaration.value.op_code == "*"
    assert isinstance(declaration.value.lhs, astx.BinaryOp)
    assert declaration.value.lhs.op_code == "+"
    assert isinstance(branch, astx.IfStmt)
    assert isinstance(branch.condition, astx.BinaryOp)
    assert branch.condition.op_code == "or"
    assert isinstance(returned, astx.FunctionReturn)


@pytest.mark.parametrize(
    "rest,column", [("    2\n  )\n", 5), ("  return 0\n", 3)]
)
def test_invalid_multiline_expression_group_restores_layout(
    rest: str, column: int
) -> None:
    """
    title: Point to an unexpected token and restore layout on failure.
    parameters:
      rest: Source following the first expression in the group.
      column: Column of the unexpected token.
    """
    ArxIO.string_to_buffer(
        f"fn compute() -> i32:\n  value: i32 = (\n    1\n{rest}"
    )
    tokens = Lexer().lex()
    with pytest.raises(
        ParserException, match=r"Expected operator '\)'"
    ) as error:
        Parser().parse(tokens)
    location = error.value.location
    assert location is not None
    assert (location.line, location.col) == (4, column)
    assert not tokens.ignore_indentation


@pytest.mark.parametrize("trailing_comma", ["", ","])
def test_multiline_list_ignores_continuation_indent(
    trailing_comma: str,
) -> None:
    """
    title: Continue list elements across lines and resume block indentation.
    parameters:
      trailing_comma: Optional final separator.
    """
    module = _parse_module(
        "fn collect() -> i32:\n"
        "  values: list[i32] = [\n"
        "     6, # first element\n\n"
        "1\n"
        f"    + 2{trailing_comma}\n"
        " ]\n"
        "  return values[1]\n"
        "fn sibling() -> i32:\n  return 0\n"
    )
    function, sibling = module.nodes
    assert isinstance(function, astx.FunctionDef)
    assert isinstance(sibling, astx.FunctionDef)
    declaration, returned = function.body.nodes
    assert isinstance(declaration, astx.VariableDeclaration)
    assert isinstance(declaration.value, astx.ListExpr)
    first, second = declaration.value.elements
    assert isinstance(first, astx.LiteralInteger)
    assert first.value == 6
    assert isinstance(second, astx.BinaryOp)
    assert second.op_code == "+"
    assert isinstance(returned, astx.FunctionReturn)


@pytest.mark.parametrize(
    "rest,column", [("    2\n  ]\n", 5), ("  return 0\n", 3)]
)
def test_invalid_multiline_list_restores_layout(
    rest: str, column: int
) -> None:
    """
    title: Reject a missing comma or bracket and restore the token policy.
    parameters:
      rest: Source following the first list element.
      column: Column of the unexpected token on the next line.
    """
    ArxIO.string_to_buffer(
        f"fn collect() -> i32:\n  values: list[i32] = [\n    1\n{rest}"
    )
    tokens = Lexer().lex()
    with pytest.raises(
        ParserException, match="Expected operator ','"
    ) as error:
        Parser().parse(tokens)
    location = error.value.location
    assert location is not None
    assert (location.line, location.col) == (4, column)
    assert not tokens.ignore_indentation


@pytest.mark.parametrize(
    "header",
    ["while true:", "for i: i32 = 0; i < 3; ++i:", "for i in [1, 2]:"],
)
def test_loop_transfers_are_statements(header: str) -> None:
    """
    title: Loop transfers retain semicolons and Unicode source locations.
    parameters:
      header: Header.
    """
    line = '    print("é"); break; continue # trailing comment'
    module = _parse_module(
        f"fn main() -> none:\n  {header}\n{line}\n  print(1)\n"
    )
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    loop = function.body.nodes[0]
    assert isinstance(
        loop, (astx.WhileStmt, astx.ForCountLoopStmt, astx.ForInLoopStmt)
    )
    assert len(function.body.nodes) == 2
    _, stop, advance = loop.body.nodes
    assert isinstance(stop, astx.BreakStmt)
    assert isinstance(advance, astx.ContinueStmt)
    for keyword, node in (("break", stop), ("continue", advance)):
        assert (node.loc.line, node.loc.col) == (3, line.index(keyword) + 1)


@pytest.mark.parametrize("keyword", ["break", "continue"])
@pytest.mark.parametrize("suffix", ["", "\n", " # comment", ";"])
def test_loop_transfer_statement_endings(keyword: str, suffix: str) -> None:
    """
    title: Bare loop transfers terminate at EOF, comments, or separators.
    parameters:
      keyword: Keyword.
      suffix: Suffix.
    """
    module = _parse_module(f"fn main() -> none:\n  {keyword}{suffix}")
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    node = function.body.nodes[0]
    assert type(node) is (
        astx.BreakStmt if keyword == "break" else astx.ContinueStmt
    )
    assert (node.loc.line, node.loc.col) == (2, 3)


@pytest.mark.parametrize("keyword", ["break", "continue"])
@pytest.mark.parametrize("suffix", [" 1", "()", " + 1"])
def test_loop_transfers_reject_operands(keyword: str, suffix: str) -> None:
    """
    title: Loop transfers never discard unexpected same-line input.
    parameters:
      keyword: Keyword.
      suffix: Suffix.
    """
    with pytest.raises(ParserException, match="takes no operand") as error:
        _parse_module(f"fn main() -> none:\n  {keyword}{suffix}")
    location = error.value.location
    assert location is not None
    assert (location.line, location.col) == (
        2,
        3 + len(keyword) + len(suffix) - len(suffix.lstrip()),
    )


@pytest.mark.parametrize(
    "source",
    [
        "value: i32 = break",
        "print(continue)",
        "for i: i32 = 0; i < 2; break:\n  print(i)",
    ],
)
def test_loop_transfers_reject_expression_positions(source: str) -> None:
    """
    title: Transfers cannot become initializer, call, or update values.
    parameters:
      source: Source input to process.
    """
    with pytest.raises(ParserException, match="not expression operands"):
        _parse_module(source)


@pytest.mark.parametrize("binding", ["", " as café"])
def test_resource_scope_syntax(binding: str) -> None:
    """
    title: Resource scopes preserve manager expressions and target locations.
    parameters:
      binding: Resolved binding for the operation.
    """
    line = f'  with factory("é"){binding}:'
    module = _parse_module(
        f"fn run() -> none:\n{line}\n    print(1)\n  print(2)\n"
    )
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    scope, following = function.body.nodes
    assert isinstance(scope, astx.WithStmt)
    assert isinstance(scope.manager, astx.FunctionCall)
    assert scope.manager.fn == "factory"
    assert (scope.loc.line, scope.loc.col) == (2, 3)
    assert len(scope.body.nodes) == 1
    assert following is not None
    if binding:
        assert isinstance(scope.target, astx.Identifier)
        assert scope.target.name == "café"
        assert (scope.target.loc.line, scope.target.loc.col) == (
            2,
            line.index("café") + 1,
        )
    else:
        assert scope.target is None


def test_resource_target_shadows_class_only_inside_body() -> None:
    """
    title: Entered names use value scope, not parser-owned type inference.
    """
    module = _parse_module(
        "class Alias:\n  value: i32\n"
        "fn run() -> none:\n"
        "  with Alias() as Alias:\n    Alias.work()\n"
        "  Alias.work()\n"
    )
    function = module.nodes[1]
    assert isinstance(function, astx.FunctionDef)
    scope, outside = function.body.nodes
    assert isinstance(scope, astx.WithStmt)
    assert isinstance(scope.body.nodes[0], astx.MethodCall)
    assert isinstance(outside, astx.StaticMethodCall)


@pytest.mark.parametrize(
    "source",
    [
        "with resource as:\n  print(1)",
        "with resource as (first, second):\n  print(1)",
        "with first, second:\n  print(1)",
        "with resource as value = 1:\n  print(1)",
        "with resource:\nprint(1)",
        "with:\n  print(1)",
    ],
)
def test_resource_scope_rejects_invalid_headers(source: str) -> None:
    """
    title: Resource headers require one expression and an indented body.
    parameters:
      source: Source input to process.
    """
    with pytest.raises(ParserException) as error:
        _parse_module(source)
    assert error.value.location is not None


def test_resource_scope_is_not_an_operand() -> None:
    """
    title: Resource scopes cannot appear as initializer expressions.
    """
    with pytest.raises(ParserException, match="not expression operands"):
        _parse_module("value: i32 = with resource:\n  print(1)")


def test_binop_precedence() -> None:
    """
    title: Test BinOp precedence.
    """
    lexer = Lexer()
    parser = Parser(lexer.lex())

    assert parser.bin_op_precedence["="] == 2
    assert parser.bin_op_precedence["<"] == 10
    assert parser.bin_op_precedence[">"] == 10
    assert parser.bin_op_precedence["<="] == 10
    assert parser.bin_op_precedence[">="] == 10
    assert parser.bin_op_precedence["=="] == 10
    assert parser.bin_op_precedence["!="] == 10
    assert parser.bin_op_precedence["+"] == 20
    assert parser.bin_op_precedence["-"] == 20
    assert parser.bin_op_precedence["*"] == 40
    assert parser.bin_op_precedence["/"] == 40
    assert parser.bin_op_precedence["%"] == 40


@pytest.mark.parametrize(
    "source,grouped",
    [
        ("not a == b", "!(a == b)"),
        ("not a < b < c", "!(a < b < c)"),
        ("not a < b + c", "!(a < (b + c))"),
        ("not a and b or c", "((!a) and b) or c"),
        ("a and not b == c", "a and (!(b == c))"),
        ("a or not b and c", "a or ((!b) and c)"),
        ("x >= a and a < x < b", "(x >= a) and (a < x < b)"),
        ("not not a", "!(!a)"),
        ("!a == b", "(!a) == b"),
        ("a = not b == c", "a = (!(b == c))"),
        ("a + b % c * d / e", "a + (((b % c) * d) / e)"),
        ("-a % b", "(-a) % b"),
        ("a * b % c", "(a * b) % c"),
        ("a + b ^ c == d", "((a + b) ^ c) == d"),
        ("a ^ b ^ c", "(a ^ b) ^ c"),
        ("a + b >> c ^ d >= e", "(((a + b) >> c) ^ d) >= e"),
        ("a >> b >> c", "(a >> b) >> c"),
        ("a << b >> c", "(a << b) >> c"),
        (
            "~a + b << c & d ^ e | f == g",
            "((((((~a) + b) << c) & d) ^ e) | f) == g",
        ),
        ("a + +b", "a + (+b)"),
        ("a - -b", "a - (-b)"),
        ("a + ++b", "a + (++b)"),
        ("a - --b", "a - (--b)"),
    ],
)
def test_scalar_operator_grouping(source: str, grouped: str) -> None:
    """
    title: Check precedence and left associativity of scalar operators.
    parameters:
      source: Source input to process.
      grouped: Grouped.
    """
    expressions: list[astx.AST] = []
    for code in (source, grouped):
        ArxIO.string_to_buffer(code)
        parser = Parser(Lexer().lex())
        parser.tokens.get_next_token()
        expressions.append(parser.parse_expression())
    assert expressions[0].get_struct(simplified=True) == expressions[
        1
    ].get_struct(simplified=True)


@pytest.mark.parametrize(
    "source,message",
    [
        ("a + not b", "Parenthesize 'not'"),
        ("a == not b", "Parenthesize 'not'"),
        ("!not b", "Parenthesize 'not'"),
        ("% a", "requires a left operand"),
        ("a % % b", "requires a left operand"),
        ("^ a", "requires a left operand"),
        ("a ^", "expecting an expression"),
        (">> a", "requires a left operand"),
        ("<< a", "requires a left operand"),
        ("| a", "requires a left operand"),
        ("a >>", "expecting an expression"),
        (
            "++return 0",
            "Unary operator '\\+\\+' requires an expression operand",
        ),
        ("--return 0", "Unary operator '--' requires an expression operand"),
    ],
)
def test_invalid_prefix_operand(source: str, message: str) -> None:
    """
    title: Reject misplaced word negation and missing binary operands.
    parameters:
      source: Source input to process.
      message: Diagnostic or output message.
    """
    ArxIO.string_to_buffer(source)
    parser = Parser(Lexer().lex())
    parser.tokens.get_next_token()
    with pytest.raises(ParserException, match=message):
        parser.parse_expression()


@pytest.mark.parametrize(
    "expression,operators",
    [
        ("1 < x < 10", ["<", "<"]),
        ("true == false == false", ["==", "=="]),
        ("x + 1 <= 2 * x != 3 > 0", ["<=", "!=", ">"]),
    ],
)
def test_chained_comparison_parses_adjacent_operands(
    expression: str, operators: list[str]
) -> None:
    """
    title: Parse one chain with each comparator represented once.
    parameters:
      expression: Source expression containing a chain.
      operators: Expected comparison operators in source order.
    """
    ArxIO.string_to_buffer(expression)
    parser = Parser(Lexer().lex())
    parser.tokens.get_next_token()
    chain = parser.parse_expression()
    assert isinstance(chain, astx.CompareOp)
    assert chain.ops == operators
    assert len(chain.comparators) == len(operators)


@pytest.mark.parametrize("operator", ["++", "--"])
@pytest.mark.parametrize(
    "source",
    [
        "x{operator}",
        "x{operator}\n",
        "x  {operator}",
        "print(x{operator})",
        "(x){operator}",
        "x{operator} + 1",
        "1 + x{operator}",
        "object.value{operator}",
        "values[0]{operator}",
        "object.method()[0].value{operator}",
        "café{operator}",
        "call(\nx\n){operator}",
        "for i: i32 = 0; i < 3; i{operator}:\n  print(i)\n",
        "fn main() -> i32:\n  x: i32 = 3\n  x{operator}\n  return x\n",
    ],
)
def test_postfix_mutation_reports_operator(source: str, operator: str) -> None:
    """
    title: Unsupported postfix mutation fails at its own operator token.
    parameters:
      source: Source input to process.
      operator: Operator to apply.
    """
    code = source.format(operator=operator)
    before_operator = code.split(operator, 1)[0]
    with pytest.raises(ParserException) as captured:
        _parse_module(code)

    error = captured.value
    assert error.code == "ARX-PARSE-001"
    assert f"Postfix '{operator}' is not supported" in error.message
    assert f"'{operator}x'" in error.message
    assert f"'x = x {operator[0]} 1'" in error.message
    assert error.location is not None
    assert error.location.line == before_operator.count("\n") + 1
    assert error.location.col == len(before_operator.rsplit("\n", 1)[-1]) + 1


@pytest.mark.parametrize("operator", ["++", "--"])
@pytest.mark.parametrize("separator", ["; ", "\n", " # comment\n\n"])
def test_prefix_mutation_after_statement_separator(
    operator: str, separator: str
) -> None:
    """
    title: A new statement's prefix is not the prior expression's postfix.
    parameters:
      operator: Operator to apply.
      separator: Separator.
    """
    tree = _parse_module(f"x{separator}{operator}y")
    assert len(tree.nodes) == 2
    assert isinstance(tree.nodes[0], astx.Identifier)
    mutation = tree.nodes[1]
    assert isinstance(mutation, astx.UnaryOp)
    assert mutation.op_code == operator
    assert isinstance(mutation.operand, astx.Identifier)
    assert mutation.operand.name == "y"


@pytest.mark.parametrize("operator", ["+=", "-=", "*=", "/=", "%="])
def test_compound_statement_locations_and_precedence(operator: str) -> None:
    """
    title: Compound statements retain operand locations and normal precedence.
    parameters:
      operator: Operator to apply.
    """
    tree = _parse_module(f"café {operator} 2 + 3 * 4\n")
    node = tree.nodes[0]
    assert isinstance(node, astx.AugAssign)
    assert node.op_code == operator
    assert isinstance(node.target, astx.Identifier)
    assert node.target.name == "café"
    assert (node.loc.line, node.loc.col) == (1, 6)
    assert (node.target.loc.line, node.target.loc.col) == (1, 1)
    assert isinstance(node.value, astx.BinaryOp)
    assert node.value.op_code == "+"
    assert node.value.lhs.loc.col == 9
    assert isinstance(node.value.rhs, astx.BinaryOp)
    assert node.value.rhs.op_code == "*"


def test_compound_field_target_preserves_receiver_and_location() -> None:
    """
    title: Field addition stores one receiver and the operator location.
    """
    tree = _parse_module("café().value += 2 * 3\n")
    node = tree.nodes[0]
    assert isinstance(node, astx.AugAssign)
    assert node.op_code == "+="
    assert isinstance(node.target, astx.FieldAccess)
    assert node.target.field_name == "value"
    assert isinstance(node.target.value, astx.FunctionCall)
    assert node.target.value.fn == "café"
    assert (node.target.loc.line, node.target.loc.col) == (1, 8)
    assert (node.loc.line, node.loc.col) == (1, 14)
    assert isinstance(node.value, astx.BinaryOp)
    assert node.value.op_code == "*"


def test_borrow_statement_spelling_and_comparison() -> None:
    """
    title: Keep borrow tokens out of less-than and prefix-sign expressions.
    """
    tree = _parse_module(
        "reader: auto=&value\n"
        "writer: &&i32 = &&value\n"
        "reader = &other\n"
        "writer=&&other\n"
        "check: bool = x<-y\n"
        "decrement: bool = x<--y\n"
        "x<-y\n"
    )
    reader, writer, read_retarget, write_retarget, check, decrement, bare = (
        tree.nodes
    )
    assert isinstance(bare, astx.BinaryOp)
    assert bare.op_code == "<"
    assert isinstance(reader, astx.BorrowDeclaration)
    assert reader.access is astx.BorrowAccess.read_only
    assert isinstance(writer, astx.BorrowDeclaration)
    assert writer.access is astx.BorrowAccess.exclusive
    assert isinstance(read_retarget, astx.BorrowRetarget)
    assert read_retarget.access is astx.BorrowAccess.read_only
    assert isinstance(write_retarget, astx.BorrowRetarget)
    assert write_retarget.access is astx.BorrowAccess.exclusive
    for declaration, sign in ((check, "-"), (decrement, "--")):
        assert isinstance(declaration, astx.VariableDeclaration)
        assert isinstance(declaration.value, astx.BinaryOp)
        assert declaration.value.op_code == "<"
        assert isinstance(declaration.value.rhs, astx.UnaryOp)
        assert declaration.value.rhs.op_code == sign


def test_count_loop_update_cannot_retarget_borrow() -> None:
    """
    title: Report a statement-only borrow retarget before constructing a loop.
    """
    with pytest.raises(
        ParserException, match="A count-loop update cannot retarget a borrow"
    ):
        _parse_module("for i: i32 = 0; i < 1; reader = &value:\n  print(i)\n")


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("ready: bool = a && b", "Use 'and' for logical AND"),
        ("ready: bool = a || b", "Use 'or' for logical OR"),
    ],
)
def test_symbolic_logical_operators_are_rejected(
    source: str, message: str
) -> None:
    """
    title: Report the replacement spelling for symbolic AND and OR.
    parameters:
      source: Arx source to parse.
      message: Expected diagnostic text.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(source)


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("r: &i32", "requires an explicit borrow initializer"),
        ("r: &&i32 = value", "requires an explicit borrow initializer"),
        ("r: &i32 = &&value", "must match the alias access mode"),
        ("r: i32 = &value", "Use an alias type"),
        ("r: &auto = &value", "Use 'auto' to infer the type"),
        ("r = &&", "requires a source place"),
        ("r: i32 = (&value)", "Borrow prefixes require a local alias"),
    ],
)
def test_borrow_syntax_requires_explicit_aliases(
    source: str, message: str
) -> None:
    """
    title: Diagnose invalid alias forms.
    parameters:
      source: Arx source to parse.
      message: Expected diagnostic text.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(source)


@pytest.mark.parametrize(
    "operand", ["values=&&items", "\n   values\n=&&items\n"]
)
def test_parse_call_borrow_modes(operand: str) -> None:
    """
    title: Preserve borrowed parameter and named operand access modes.
    parameters:
      operand: Inline or continued named borrow operand.
    """
    tree = _parse_module(
        "fn grow(values: &&list[i32]) -> none:\n"
        "  return none\n"
        f"grow({operand})\n"
    )
    function, call = tree.nodes
    assert isinstance(function, astx.FunctionDef)
    assert (
        function.prototype.args[0].borrow_access is astx.BorrowAccess.exclusive
    )
    assert isinstance(call, astx.FunctionCall)
    borrow = call.keywords[0].value
    assert isinstance(borrow, astx.BorrowArgument)
    assert borrow.access is astx.BorrowAccess.exclusive
    assert isinstance(borrow.source, astx.Identifier)
    assert borrow.source.name == "items"


@pytest.mark.parametrize(
    "call,contents,message,line",
    [
        ("count(", "    &items\n    2\n  )\n", "Expected operator ','", 4),
        ("count(", "    return 0\n", "Expected a call argument expression", 3),
        ("print(", "    return 0\n", "Expected a call argument expression", 3),
    ],
)
def test_invalid_multiline_call_restores_layout(
    call: str, contents: str, message: str, line: int
) -> None:
    """
    title: Diagnose malformed arguments and restore block layout.
    parameters:
      call: Call prefix through the opening parenthesis.
      contents: Source following the call's opening parenthesis.
      message: Expected diagnostic message.
      line: Line of the unexpected token.
    """
    ArxIO.string_to_buffer(f"fn read() -> i32:\n  {call}\n{contents}")
    tokens = Lexer().lex()
    with pytest.raises(ParserException, match=message) as error:
        Parser().parse(tokens)
    location = error.value.location
    assert location is not None
    assert (location.line, location.col) == (line, 5)
    assert not tokens.ignore_indentation


@pytest.mark.parametrize(
    "call", ["f(,)", "f(1,,)", "reader.read(1,,)", "print(1,,)"]
)
def test_empty_call_arguments_are_rejected(call: str) -> None:
    """
    title: A trailing comma requires an argument and can appear only once.
    parameters:
      call: Source call with an empty argument.
    """
    with pytest.raises(ParserException):
        _parse_module(f"fn read() -> none:\n  {call}\n")


@pytest.mark.parametrize("text", ["+=", ";", ":", "&", "&&", "|", "<<", ">>"])
def test_compound_operator_detection_ignores_literal_contents(
    text: str,
) -> None:
    """
    title: Literal text cannot be consumed as an operator or a missing operand.
    parameters:
      text: Text to process.
    """
    tree = _parse_module(f'x\n"{text}"\n')
    assert len(tree.nodes) == 2
    assert isinstance(tree.nodes[1], astx.LiteralString)
    literal = _parse_module(f'x: str = "{text}"\n').nodes[0]
    assert isinstance(literal, astx.VariableDeclaration)
    assert not isinstance(literal, astx.BorrowDeclaration)
    assert isinstance(literal.value, astx.LiteralString)
    tree = _parse_module(f'x += "{text}"\n')
    node = tree.nodes[0]
    assert isinstance(node, astx.AugAssign)
    assert isinstance(node.value, astx.LiteralString)


def test_compound_count_update_and_statement_separators() -> None:
    """
    title: Count updates and semicolon-separated statements admit AugAssign.
    """
    tree = _parse_module(
        "fn main() -> i32:\n"
        "  total: i32 = 0\n"
        "  for i: i32 = 0; i < 3; i += 1:\n"
        "    total += i; total *= 2\n"
        "  total %= 5\n"
        "  return total\n"
    )
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    loop = fn.body.nodes[1]
    assert isinstance(loop, astx.ForCountLoopStmt)
    assert isinstance(loop.update, astx.AugAssign)
    assert loop.update.target.name == "i"
    assert all(isinstance(node, astx.AugAssign) for node in loop.body.nodes)
    assert len(loop.body.nodes) == 2
    assert isinstance(fn.body.nodes[2], astx.AugAssign)


@pytest.mark.parametrize(
    "source",
    [
        "obj.field -= 1",
        "items[0] -= 1",
        "(items[0]) += 1",
        "(obj.field) += 1",
        "(x) += 1",
        "1 += 2",
        "x + y += 1",
        "f(x += 1)",
        "f(obj.field += 1)",
        "f(items[0] += 1)",
        "[x += 1]",
        "return x += 1",
        "if x += 1:\n  0",
        "y: i32 = x += 1",
        "x = y += 1",
        "x += y += 1",
        "x += y = 1",
        "x += (y = 1)",
        "x +=",
        "x +=\ny",
        "x\n+= 1",
        "obj.field\n+= 1",
        "items[0]\n+= 1",
        "x +=; y",
        "x += return 1",
        "+= 1",
        "for i: i32 = 0; i += 1; i + 1:\n  0",
    ],
)
def test_compound_assignment_rejects_invalid_surface_contexts(
    source: str,
) -> None:
    """
    title: Unsupported targets and expression contexts fail before analysis.
    parameters:
      source: Source input to process.
    """
    with pytest.raises(ParserException) as captured:
        _parse_module(source)
    assert "compound assignment" in captured.value.message.lower()
    assert captured.value.code == "ARX-PARSE-001"
    assert captured.value.location is not None


@pytest.mark.parametrize(
    "source",
    [
        "1.0 2.5",
        "3.25",
        "1e3 1.0E+3",
        "1.000000059604644830901776231257827021181583404541015625e0",
        "1e400 1e-1000000000",
        "1_000.2_5 1_0e-1_0",
    ],
)
def test_parse_float_expr(source: str) -> None:
    """
    title: Floating literals preserve exact decimal values and token locations.
    parameters:
      source: Numeric source spellings.
    """
    ArxIO.string_to_buffer(source)
    parser = Parser(Lexer().lex())
    parser.tokens.get_next_token()
    column = 1
    for text in source.split():
        expr = parser.parse_float_expr()
        assert isinstance(expr, astx.LiteralFloat)
        assert expr.value.as_tuple() == Decimal(text).as_tuple()
        assert (expr.loc.line, expr.loc.col) == (1, column)
        column += len(text) + 1


def test_parse_int_expr() -> None:
    """
    title: Test integer literal parsing.
    """
    ArxIO.string_to_buffer("7")
    lexer = Lexer()
    parser = Parser(lexer.lex())

    parser.tokens.get_next_token()
    expr = parser.parse_int_expr()
    assert isinstance(expr, astx.LiteralInteger)
    assert expr.value == 7


def test_parse() -> None:
    """
    title: Test gettok for main tokens.
    """
    ArxIO.string_to_buffer(
        "if 1 > 2:\n" + "  a = 1\n" + "else:\n" + "  a = 2\n"
    )
    lexer = Lexer()
    parser = Parser()

    expr = parser.parse(lexer.lex())
    assert expr
    assert isinstance(expr, astx.Module)


def test_parse_truncated_function_reports_located_parser_error() -> None:
    """
    title: Truncated signatures fail with a located parser diagnostic.
    """
    ArxIO.string_to_buffer("fn main( -> i32:\n  return 0\n")

    with pytest.raises(ParserException) as exc_info:
        Parser().parse(Lexer().lex())

    assert exc_info.value.code == "ARX-PARSE-001"
    assert exc_info.value.location is not None
    assert "Expected argument name" in str(exc_info.value)


def test_parse_empty_token_list_is_an_empty_module() -> None:
    """
    title: A manually empty token stream does not crash the parser.
    """
    module = Parser().parse(TokenList([]))
    assert isinstance(module, astx.Module)
    assert module.nodes == []


def test_parse_empty_source_is_an_empty_module() -> None:
    """
    title: Empty source is accepted deterministically rather than crashing.
    """
    module = _parse_module("")
    assert module.nodes == []


def test_parser_location_uses_unicode_code_point_columns() -> None:
    """
    title: Parser diagnostics preserve one-based Unicode lexer columns.
    """
    ArxIO.string_to_buffer("fn α( -> i32:\n  return 0\n")  # noqa: RUF001
    with pytest.raises(ParserException) as captured:
        Parser().parse(Lexer().lex())
    assert captured.value.location is not None
    assert captured.value.location.line == 1
    assert captured.value.location.col == 7


def test_parse_if_stmt() -> None:
    """
    title: Test gettok for main tokens.
    """
    ArxIO.string_to_buffer(
        "if 1 > 2:\n" + "  a = 1\n" + "else:\n" + "  a = 2\n"
    )

    lexer = Lexer()
    parser = Parser(lexer.lex())

    parser.tokens.get_next_token()
    expr = parser.parse_primary()
    assert expr
    assert isinstance(expr, astx.IfStmt)
    assert isinstance(expr.condition, astx.BinaryOp)
    assert isinstance(expr.then, astx.Block)
    assert isinstance(expr.then.nodes[0], astx.BinaryOp)
    assert isinstance(expr.else_, astx.Block)
    assert isinstance(expr.else_.nodes[0], astx.BinaryOp)


@pytest.mark.parametrize("with_else", [False, True])
def test_parse_elif_chain(with_else: bool) -> None:
    """
    title: Elif chains use nested IfStmt nodes with real keyword locations.
    parameters:
      with_else: Whether to use with else.
    """
    source = "if a:\n  first\nelif b:\n  second\nelif café:\n  third\n"
    if with_else:
        source += "else:\n  last\n"
    tree = _parse_module(source + "after\n")
    assert len(tree.nodes) == 2
    node = tree.nodes[0]
    for index, (condition, body) in enumerate(
        [("a", "first"), ("b", "second"), ("café", "third")]
    ):
        assert isinstance(node, astx.IfStmt)
        assert (node.loc.line, node.loc.col) == (index * 2 + 1, 1)
        assert isinstance(node.condition, astx.Identifier)
        assert node.condition.name == condition
        assert len(node.then.nodes) == 1
        assert isinstance(node.then.nodes[0], astx.Identifier)
        assert node.then.nodes[0].name == body
        assert node.else_ is not None
        if index < 2:
            assert len(node.else_.nodes) == 1
            node = node.else_.nodes[0]
    assert isinstance(node, astx.IfStmt)
    assert node.else_ is not None
    if with_else:
        assert len(node.else_.nodes) == 1
        assert isinstance(node.else_.nodes[0], astx.Identifier)
        assert node.else_.nodes[0].name == "last"
    else:
        assert node.else_.nodes == []
    assert isinstance(tree.nodes[1], astx.Identifier)
    assert tree.nodes[1].name == "after"


def test_long_elif_chain_parses_iteratively() -> None:
    """
    title: Sibling elif clauses do not consume recursive parser depth.
    """
    tree = _parse_module("if false:\n  0\n" + "elif false:\n  0\n" * 256)
    node = tree.nodes[0]
    for index in range(257):
        assert isinstance(node, astx.IfStmt)
        assert node.loc.line == 2 * index + 1
        assert node.else_ is not None
        if index < 256:
            assert len(node.else_.nodes) == 1
            node = node.else_.nodes[0]
        else:
            assert node.else_.nodes == []


def test_nested_elif_clauses_preserve_enclosing_blocks() -> None:
    """
    title: Nested chains and loops leave outer clauses and statements intact.
    """
    tree = _parse_module(
        "if outer:\n"
        "  while running:\n"
        "    if inner:\n"
        "      first\n"
        "    elif next:\n"
        "      second\n"
        "elif fallback:\n"
        "  third\n"
        "else:\n"
        "  last\n"
        "after\n"
    )
    assert len(tree.nodes) == 2
    outer = tree.nodes[0]
    assert isinstance(outer, astx.IfStmt)
    loop = outer.then.nodes[0]
    assert isinstance(loop, astx.WhileStmt)
    assert len(loop.body.nodes) == 1
    inner = loop.body.nodes[0]
    assert isinstance(inner, astx.IfStmt)
    assert inner.else_ is not None
    inner_elif = inner.else_.nodes[0]
    assert isinstance(inner_elif, astx.IfStmt)
    assert (inner_elif.loc.line, inner_elif.loc.col) == (5, 5)
    assert inner_elif.else_ is not None
    assert inner_elif.else_.nodes == []
    assert outer.else_ is not None
    outer_elif = outer.else_.nodes[0]
    assert isinstance(outer_elif, astx.IfStmt)
    assert (outer_elif.loc.line, outer_elif.loc.col) == (7, 1)
    assert outer_elif.else_ is not None
    assert isinstance(outer_elif.else_.nodes[0], astx.Identifier)
    assert outer_elif.else_.nodes[0].name == "last"


def test_elif_branch_bindings_do_not_leak() -> None:
    """
    title: Parser collection bindings remain local to each conditional body.
    """
    tree = _parse_module(
        "if first:\n"
        "  values: list[i32] = [1]\n"
        "  values.append(2)\n"
        "elif second:\n"
        "  values.append(3)\n"
        "else:\n"
        "  values.append(4)\n"
        "values.append(5)\n"
    )
    branch = tree.nodes[0]
    assert isinstance(branch, astx.IfStmt)
    assert isinstance(branch.then.nodes[1], astx.MethodCall)
    assert branch.else_ is not None
    alternative = branch.else_.nodes[0]
    assert isinstance(alternative, astx.IfStmt)
    assert isinstance(alternative.then.nodes[0], astx.MethodCall)
    assert alternative.else_ is not None
    assert isinstance(alternative.else_.nodes[0], astx.MethodCall)
    assert isinstance(tree.nodes[1], astx.MethodCall)


@pytest.mark.parametrize(
    "source, message, line, column",
    [
        ("elif true:\n  x\n", "same indentation", 1, 1),
        ("else:\n  x\n", "matching 'if' or 'try'", 1, 1),
        ("if true:\n  x\n  elif false:\n    y\n", "same indentation", 3, 3),
        ("if true:\n  x\n elif false:\n   y\n", "same indentation", 3, 2),
        ("if true:\n  x\nelif:\n  y\n", "Expected a condition", 3, 5),
        ("if true:\n  x\nelif\nfalse:\n  y\n", "Expected a condition", 4, 1),
        (
            "if true:\n  x\nelif return 1:\n  y\n",
            "Expected an expression condition",
            3,
            6,
        ),
        (
            "if true:\n  x\nelif false then\n  y\n",
            "Expected operator ':'",
            3,
            12,
        ),
        (
            "if true:\n  x\nelif false:\nelse:\n  y\n",
            "Expected indentation",
            4,
            1,
        ),
        ("if true:\n  x\nelif false:\n", "Expected indentation", 4, 1),
        ("if true:\n  x\nelse if false:\n  y\n", "use 'elif'", 3, 6),
        (
            "if true:\n  x\nelse:\n  y\nelif false:\n  z\n",
            "must be last",
            5,
            1,
        ),
        (
            "if true:\n  x\nelse:\n  y\nelse:\n  z\n",
            "must be last",
            5,
            1,
        ),
        ("var elif: i32 = 1\n", "Leading variable declaration keywords", 1, 1),
    ],
)
def test_invalid_elif_chain(
    source: str, message: str, line: int, column: int
) -> None:
    """
    title: Malformed clauses fail at the parser boundary with real locations.
    parameters:
      source: Source input to process.
      message: Diagnostic or output message.
      line: Source line coordinate.
      column: Column to process.
    """
    with pytest.raises(ParserException) as captured:
        _parse_module(source)
    error = captured.value
    assert error.code == "ARX-PARSE-001"
    assert message in error.message
    assert error.location is not None
    assert (error.location.line, error.location.col) == (line, column)


def test_parse_fn() -> None:
    """
    title: Test gettok for main tokens.
    """
    ArxIO.string_to_buffer(
        "fn math(x: i32) -> i32:\n"
        + "  if 1 > 2:\n"
        + "    a = 1\n"
        + "  else:\n"
        + "    a = 2\n"
        + "  return a\n"
    )

    lexer = Lexer()
    parser = Parser(lexer.lex())

    parser.tokens.get_next_token()
    expr = parser.parse_function()
    assert expr
    assert isinstance(expr, astx.FunctionDef)
    assert isinstance(expr.prototype, astx.FunctionPrototype)
    assert isinstance(expr.prototype.args[0], astx.Argument)
    assert isinstance(expr.prototype.args[0].type_, astx.Int32)
    assert isinstance(expr.body, astx.Block)
    assert isinstance(expr.body.nodes[0], astx.IfStmt)
    assert isinstance(expr.body.nodes[0].condition, astx.BinaryOp)
    assert isinstance(expr.body.nodes[0].then, astx.Block)
    assert isinstance(expr.body.nodes[0].then.nodes[0], astx.BinaryOp)
    assert isinstance(expr.body.nodes[0].else_, astx.Block)
    assert isinstance(expr.body.nodes[0].else_.nodes[0], astx.BinaryOp)
    assert isinstance(expr.body.nodes[1], astx.FunctionReturn)
    assert isinstance(expr.body.nodes[1].value, astx.Identifier)
    assert expr.body.nodes[1].value.name == "a"


def test_parse_assert_stmt() -> None:
    """
    title: Test parsing `assert <expr>` into astx.AssertStmt.
    """
    tree = _parse_module(
        dedent(
            """
            fn test_ok() -> none:
              assert 1 == 1
              return none
            """
        ).lstrip()
    )

    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    statement = fn.body.nodes[0]
    assert isinstance(statement, irx_astx.AssertStmt)
    assert isinstance(statement.condition, astx.BinaryOp)
    assert statement.message is None


def test_parse_assert_stmt_with_string_message() -> None:
    """
    title: Test parsing `assert <expr>, <string>` messages.
    """
    tree = _parse_module(
        dedent(
            """
            fn test_ok() -> none:
              assert 1 == 1, "still ok"
              return none
            """
        ).lstrip()
    )

    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    statement = fn.body.nodes[0]
    assert isinstance(statement, irx_astx.AssertStmt)
    assert isinstance(statement.message, astx.LiteralString)
    assert statement.message.value == "still ok"


def test_parse_assert_stmt_rejects_non_string_message() -> None:
    """
    title: Test assertion messages remain string-literal-only in Arx v1.
    """
    with pytest.raises(
        ParserException,
        match="Assertion messages must be string literals",
    ):
        _parse_module(
            dedent(
                """
                fn test_bad() -> none:
                  assert 1 == 1, 42
                  return none
                """
            ).lstrip()
        )


def test_parse_module_docstring() -> None:
    """
    title: Test module docstring placement and parser ignore behavior.
    """
    ArxIO.string_to_buffer(
        "```\n"
        "title: Module docs\n"
        "summary: Main module reference\n"
        "```\n"
        "fn main() -> i32:\n"
        "  return 1\n"
    )

    lexer = Lexer()
    parser = Parser()
    tree = parser.parse(lexer.lex())

    assert isinstance(tree, astx.Module)
    assert len(tree.nodes) == 1
    assert isinstance(tree.nodes[0], astx.FunctionDef)


def test_parse_module_docstring_must_start_first_line() -> None:
    """
    title: Test module docstring must start at line 1, column 1.
    """
    ArxIO.string_to_buffer(
        "  ```\n  title: module docs\n  ```\nfn main() -> i32:\n  return 1\n"
    )

    lexer = Lexer()
    parser = Parser()

    with pytest.raises(ParserException) as captured:
        parser.parse(lexer.lex())
    assert captured.value.code == "ARX-PARSE-DOCSTRING-001"


def test_parse_function_docstring() -> None:
    """
    title: Test function docstring as first body statement.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  ```\n"
        "  title: Function docs\n"
        "  summary: Function summary\n"
        "  ```\n"
        "  return 1\n"
    )

    lexer = Lexer()
    parser = Parser(lexer.lex())

    parser.tokens.get_next_token()
    expr = parser.parse_function()

    assert isinstance(expr, astx.FunctionDef)
    assert len(expr.body.nodes) == 1
    assert isinstance(expr.body.nodes[0], astx.FunctionReturn)


def test_parse_function_docstring_must_be_first_stmt() -> None:
    """
    title: Test function docstring invalid placement after expressions.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n  return 1\n  ```\n  title: Function docs\n  ```\n"
    )

    lexer = Lexer()
    parser = Parser()

    with pytest.raises(ParserException):
        parser.parse(lexer.lex())


def test_parse_module_docstring_invalid_douki_schema() -> None:
    """
    title: Test module docstring validation against Douki schema.
    """
    ArxIO.string_to_buffer(
        "```\nsummary: Missing required title\n```\n"
        "fn main() -> i32:\n"
        "  return 1\n"
    )

    lexer = Lexer()
    parser = Parser()

    with pytest.raises(
        ParserException,
        match="Invalid module docstring",
    ) as captured:
        parser.parse(lexer.lex())
    assert captured.value.code == "ARX-PARSE-DOCSTRING-001"


def test_parse_function_docstring_invalid_douki_schema() -> None:
    """
    title: Test function docstring validation against Douki schema.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  ```\n"
        "  bad_field: this is not allowed by schema\n"
        "  ```\n"
        "  return 1\n"
    )

    lexer = Lexer()
    parser = Parser()

    with pytest.raises(ParserException, match="Invalid function docstring"):
        parser.parse(lexer.lex())


def test_parse_typed_function_signature() -> None:
    """
    title: Test typed function signature parsing.
    """
    ArxIO.string_to_buffer(
        "fn main(arg1: i32, arg2: str) -> i32:\n  return arg1\n"
    )
    lexer = Lexer()
    parser = Parser(lexer.lex())

    parser.tokens.get_next_token()
    fn = parser.parse_function()

    assert isinstance(fn, astx.FunctionDef)
    assert isinstance(fn.prototype.args[0], astx.Argument)
    assert fn.prototype.args[0].name == "arg1"
    assert isinstance(fn.prototype.args[0].type_, astx.Int32)
    assert isinstance(fn.prototype.args[1].type_, astx.String)
    assert isinstance(fn.prototype.return_type, astx.Int32)


@pytest.mark.parametrize(
    (
        "code",
        "stmt_type",
        "expected_module",
        "expected_level",
        "expected_names",
    ),
    [
        (
            "import std.math\n",
            irx_astx.ImportStmt,
            None,
            0,
            [("std.math", "")],
        ),
        (
            "import std.math as math\n",
            irx_astx.ImportStmt,
            None,
            0,
            [("std.math", "math")],
        ),
        (
            "import sin from std.math\n",
            irx_astx.ImportFromStmt,
            "std.math",
            0,
            [("sin", "")],
        ),
        (
            "import sin as sine from std.math\n",
            irx_astx.ImportFromStmt,
            "std.math",
            0,
            [("sin", "sine")],
        ),
        (
            "import (sin, cos) from std.math\n",
            irx_astx.ImportFromStmt,
            "std.math",
            0,
            [("sin", ""), ("cos", "")],
        ),
        (
            "import (sin, cos, tan as tangent) from std.math\n",
            irx_astx.ImportFromStmt,
            "std.math",
            0,
            [("sin", ""), ("cos", ""), ("tan", "tangent")],
        ),
        (
            dedent(
                """
                import (
                  sin,
                  cos,
                  tan as tangent,
                ) from std.math
                """
            ).lstrip(),
            irx_astx.ImportFromStmt,
            "std.math",
            0,
            [("sin", ""), ("cos", ""), ("tan", "tangent")],
        ),
        (
            dedent(
                """
                import (
                  sin,
                  cos,
                ) from std.math.trig
                """
            ).lstrip(),
            irx_astx.ImportFromStmt,
            "std.math.trig",
            0,
            [("sin", ""), ("cos", "")],
        ),
        (
            "import sum2 from .stats\n",
            irx_astx.ImportFromStmt,
            "stats",
            1,
            [("sum2", "")],
        ),
        (
            "import (sum2, mean2) from ..math.stats\n",
            irx_astx.ImportFromStmt,
            "math.stats",
            2,
            [("sum2", ""), ("mean2", "")],
        ),
    ],
)
def test_parse_import_statements(
    code: str,
    stmt_type: type[astx.AST],
    expected_module: str | None,
    expected_level: int,
    expected_names: list[tuple[str, str]],
) -> None:
    """
    title: Import syntax should build the expected IRx AST nodes.
    parameters:
      code: Source code or diagnostic identifier.
      stmt_type: Type of stmt.
      expected_module: Expected module.
      expected_level: Expected level.
      expected_names: Expected names.
    """
    tree = _parse_module(code)

    assert len(tree.nodes) == 1
    node = tree.nodes[0]
    assert isinstance(node, stmt_type)
    assert isinstance(node, (irx_astx.ImportStmt, irx_astx.ImportFromStmt))
    assert [
        (alias.name, alias.asname) for alias in node.names
    ] == expected_names

    if isinstance(node, irx_astx.ImportFromStmt):
        assert node.module == expected_module
        assert node.level == expected_level
    else:
        assert expected_module is None
        assert expected_level == 0


@pytest.mark.parametrize(
    ("code", "match"),
    [
        (
            "import () from std.math\n",
            "empty grouped imports are not allowed",
        ),
        (
            "import from std.math\n",
            "Expected module path or imported name after 'import'.",
        ),
        (
            "import as x from std.math\n",
            "alias requires an import target before 'as'",
        ),
        (
            "import (sin as) from std.math\n",
            "Expected alias name after 'as'.",
        ),
        (
            "import (sin, )\n",
            "Grouped imports require 'from <module.path>'.",
        ),
        (
            "import sin, cos from std.math\n",
            "Grouped imports require parentheses.",
        ),
        (
            "import std.\n",
            "Expected identifier after '.' in module path.",
        ),
        (
            "import std.math from other.module\n",
            "Module imports do not use 'from'.",
        ),
        (
            "import sum2 from .\n",
            "Relative imports require a module path after leading '.'.",
        ),
        (
            "import sum2 from ..\n",
            "Relative imports require a module path after leading '.'.",
        ),
        (
            "fn main() -> i32:\n  import std.math\n  return 0\n",
            "Import statements are only allowed at module scope.",
        ),
    ],
)
def test_parse_invalid_import_syntax(code: str, match: str) -> None:
    """
    title: Invalid import syntax should raise clear parser errors.
    parameters:
      code: Source code or diagnostic identifier.
      match: Match.
    """
    with pytest.raises(ParserException, match=match):
        _parse_module(code)


def test_parse_module_namespace_member_reference() -> None:
    """
    title: Namespace-style member references parse as field access.
    """
    tree = _parse_module(
        dedent(
            """
            import samplepkg.stats as stats

            fn main() -> f64:
              return stats.sum2
            """
        ).lstrip()
    )

    assert isinstance(tree.nodes[0], irx_astx.ImportStmt)
    import_stmt = tree.nodes[0]
    assert import_stmt.names[0].name == "samplepkg.stats"
    assert import_stmt.names[0].asname == "stats"

    fn = tree.nodes[1]
    assert isinstance(fn, astx.FunctionDef)
    result = fn.body.nodes[0]
    assert isinstance(result, astx.FunctionReturn)
    assert isinstance(result.value, irx_astx.FieldAccess)
    assert isinstance(result.value.value, astx.Identifier)
    assert result.value.value.name == "stats"
    assert result.value.field_name == "sum2"


def test_parse_module_namespace_member_call() -> None:
    """
    title: Namespace-style member calls parse as method calls.
    """
    tree = _parse_module(
        dedent(
            """
            import samplepkg.stats as stats

            fn main() -> f64:
              return stats.sum2(1.0, 2.0)
            """
        ).lstrip()
    )

    assert isinstance(tree.nodes[0], irx_astx.ImportStmt)
    import_stmt = tree.nodes[0]
    assert import_stmt.names[0].name == "samplepkg.stats"
    assert import_stmt.names[0].asname == "stats"

    fn = tree.nodes[1]
    assert isinstance(fn, astx.FunctionDef)
    result = fn.body.nodes[0]
    assert isinstance(result, astx.FunctionReturn)
    assert isinstance(result.value, irx_astx.MethodCall)
    assert isinstance(result.value.receiver, astx.Identifier)
    assert result.value.receiver.name == "stats"
    assert result.value.method_name == "sum2"
    assert len(result.value.args) == 2
    assert isinstance(result.value.args[0], astx.LiteralFloat)
    assert isinstance(result.value.args[1], astx.LiteralFloat)


def test_parse_while_stmt() -> None:
    """
    title: Test while statement parsing.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  a: i32 = 0\n"
        "  while a < 10:\n"
        "    a = a + 1\n"
        "  return a\n"
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    assert isinstance(fn.body.nodes[1], astx.WhileStmt)


def test_parse_for_count_stmt() -> None:
    """
    title: Test count-style for parsing.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  for i: i32 = 0; i < 5; i = i + 1:\n"
        "    return i\n"
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    assert isinstance(fn.body.nodes[0], astx.ForCountLoopStmt)


def test_parse_for_range_builtin_call() -> None:
    """
    title: Test for-in parsing with builtin range calls.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n  for j in range(0, 5):\n    return j\n"
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    loop = fn.body.nodes[0]
    assert isinstance(loop, irx_astx.ForInLoopStmt)
    assert isinstance(loop.target, astx.Identifier)
    assert loop.target.name == "j"
    assert isinstance(loop.iterable, astx.FunctionCall)
    assert loop.iterable.fn == "range"
    assert isinstance(loop.body.nodes[0], astx.FunctionReturn)
    assert isinstance(loop.body.nodes[0].value, astx.Identifier)
    assert loop.body.nodes[0].value.name == "j"


def test_parse_for_in_list_variable() -> None:
    """
    title: Test generic for-in parsing with one list variable.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  xs: auto = range(0, 3)\n"
        "  for value in xs:\n"
        "    return value\n"
        "  return 0\n"
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    assert isinstance(fn.body.nodes[1], irx_astx.ForInLoopStmt)

    loop = fn.body.nodes[1]
    assert isinstance(loop, irx_astx.ForInLoopStmt)
    assert isinstance(loop.target, astx.Identifier)
    assert loop.target.name == "value"
    assert isinstance(loop.iterable, astx.Identifier)
    assert loop.iterable.name == "xs"
    assert isinstance(loop.body.nodes[0], astx.FunctionReturn)
    assert isinstance(loop.body.nodes[0].value, astx.Identifier)
    assert loop.body.nodes[0].value.name == "value"


def test_parse_builtin_cast_and_print() -> None:
    """
    title: Test builtin cast and print node generation.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n  a: i32 = 1\n  print(cast(a, str))\n  return a\n"
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    output = fn.body.nodes[1]
    assert isinstance(output, irx_astx.PrintExpr)
    assert (output.loc.line, output.loc.col) == (3, 3)


@pytest.mark.parametrize(
    "union",
    [
        "i32 | i64",
        "(i32 | i64)",
        "(\n  i32 | # wider alternative\n\n  i64\n)",
        "(\n  (i32)\n  | (\n    i64\n  )\n)",
    ],
)
def test_parse_type_alias_and_union_signature(union: str) -> None:
    """
    title: Type aliases should resolve in union signatures.
    parameters:
      union: Equivalent grouped or ungrouped union spelling.
    """
    tree = _parse_module(
        f"type Number = {union}\nfn widen(x: Number) -> {union}:\n  return x\n"
    )

    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    arg_type = fn.prototype.args[0].type_
    ret_type = fn.prototype.return_type
    assert isinstance(arg_type, astx.UnionType)
    assert arg_type.alias_name == "Number"
    assert [type(member) for member in arg_type.members] == [
        astx.Int32,
        astx.Int64,
    ]
    assert isinstance(ret_type, astx.UnionType)
    assert [type(member) for member in ret_type.members] == [
        astx.Int32,
        astx.Int64,
    ]
    assert len(fn.body.nodes) == 1


def test_grouped_type_annotations_preserve_block_layout() -> None:
    """
    title: Grouped fields, parameters and locals leave body and sibling layout.
    """
    tree = _parse_module(
        "class Holder:\n"
        "  first: (\n    i32\n  )\n"
        "  second: i32 = 2\n"
        "  fn read(self, values: &(\n"
        "    list[\n      (i32)\n    ]\n"
        "  )) -> (\n    i32\n  ):\n"
        "    result: (\n      i32\n    ) = values[0]\n"
        "    return result\n"
        "  fn next(self) -> i32:\n    return 0\n"
        "fn next() -> i32:\n  return 0\n"
    )
    holder, sibling = tree.nodes
    assert isinstance(holder, astx.ClassDefStmt)
    assert [field.name for field in holder.attributes] == ["first", "second"]
    assert [method.name for method in holder.methods] == ["read", "next"]
    read = holder.methods[0]
    argument = read.prototype.args.nodes[0]
    assert argument.borrow_access is astx.BorrowAccess.read_only
    parameter = argument.type_
    assert isinstance(parameter, astx.AnnotationApply)
    assert isinstance(parameter.arguments[0], astx.Int32)
    assert isinstance(read.prototype.return_type, astx.Int32)
    assert len(read.body.nodes) == 2
    assert isinstance(read.body.nodes[0].type_, astx.Int32)
    assert isinstance(sibling, astx.FunctionDef)
    assert sibling.name == "next"


@pytest.mark.parametrize(
    "annotation",
    [
        "nullable[i64]",
        "i64 | none",
        "none | i64",
        "(i64 | none)",
        "i64 | none | none",
        "(i64 | none) | none",
        "none | (none | i64)",
    ],
)
def test_nullable_scalar_annotations(annotation: str) -> None:
    """
    title: Normalize nullable scalar type spellings across declarations.
    parameters:
      annotation: Nullable type spelling.
    """
    tree = _parse_module(
        f"type Maybe = {annotation}\n"
        f"class Holder:\n  item: {annotation} = 42\n"
        f"fn keep(item: {annotation}) -> {annotation}:\n"
        f"  value: var :: {annotation} = item\n"
        f"  for cursor: {annotation} = none; false; cursor = none:\n"
        "    break\n"
        "  result: Maybe = value\n"
        "  return result\n"
    )
    holder, function = tree.nodes
    assert isinstance(holder, astx.ClassDefStmt)
    assert isinstance(function, astx.FunctionDef)
    value, loop, result, returned = function.body.nodes
    assert isinstance(value, astx.VariableDeclaration)
    assert isinstance(loop, astx.ForCountLoopStmt)
    assert isinstance(result, astx.VariableDeclaration)
    assert isinstance(returned, astx.FunctionReturn)
    for type_ in (
        holder.attributes[0].type_,
        function.prototype.args.nodes[0].type_,
        function.prototype.return_type,
        value.type_,
        loop.initializer.type_,
        result.type_,
    ):
        assert isinstance(type_, astx.NullableType)
        assert isinstance(type_.value_type, astx.Int64)


def test_nullable_alias_preserves_dataframe_column_nullability() -> None:
    """
    title: An aliased nullable column retains its Arrow type and validity.
    """
    tree = _parse_module(
        "type Label = str | none | none\n"
        'fn read() -> i32:\n  frame: auto = dataframe(schema={"label": '
        "Label})\n"
        "  return 0\n"
    )
    function = analyze_arx(tree).nodes[-1]
    assert isinstance(function, astx.FunctionDef)
    frame = function.body.nodes[0].value.type_
    assert isinstance(frame, astx.DataFrameType)
    assert frame.columns is not None
    (column,) = frame.columns
    assert isinstance(column.type_, astx.String)
    assert column.nullable


def test_nullable_union_alias_remains_a_membership_domain() -> None:
    """
    title: A nullable union alias still models a template membership bound.
    """
    tree = _parse_module(
        "type Maybe = i64 | none | none\n"
        "@<T: Maybe>\n"
        "fn check(value: @{T}) -> bool:\n"
        "  return true\n"
    )
    (function,) = tree.nodes
    assert isinstance(function, astx.FunctionDef)
    (parameter,) = astx.get_template_params(function.prototype)
    assert isinstance(parameter.bound, astx.UnionType)
    assert tuple(map(type, parameter.bound.members)) == (
        astx.Int64,
        astx.NoneType,
    )


def test_ungrouped_variable_union_preserves_members() -> None:
    """
    title: Pass all members of an ungrouped variable union to analysis.
    """
    tree = _parse_module("total: i32 | i64 = 0\n")
    (declaration,) = tree.nodes
    assert isinstance(declaration, astx.VariableDeclaration)
    assert isinstance(declaration.type_, astx.UnionType)
    assert tuple(map(type, declaration.type_.members)) == (
        astx.Int32,
        astx.Int64,
    )


@pytest.mark.parametrize("annotation", ["i32", "i32 | none"])
def test_variable_annotation_does_not_consume_next_line_pipe(
    annotation: str,
) -> None:
    """
    title: A top-level expression on the next line stays a separate node.
    parameters:
      annotation: Variable type annotation.
    """
    with pytest.raises(
        ParserException, match="requires a left operand"
    ) as error:
        _parse_module(f"value: {annotation}\n|1\n")
    location = error.value.location
    assert location is not None
    expected_line = 2
    assert location.line == expected_line
    assert location.col == 1


def test_grouped_type_lookahead_preserves_column_parameters() -> None:
    """
    title: Lookahead skips layout inside nested parameterized type groups.
    """
    tree = _parse_module(
        'type When = (\n  timestamp\n    ["us", "UTC"]\n)\n'
        "fn inspect() -> i32:\n"
        '  frame: auto = dataframe(schema={"when": When, "count": i32})\n'
        "  return 0\n"
    )
    frame = analyze_arx(tree).nodes[-1].body.nodes[0].value.type_
    assert isinstance(frame, astx.DataFrameType)
    assert frame.columns is not None
    timestamp = frame.columns[0].type_
    assert isinstance(timestamp, astx.ColumnType)
    assert timestamp.column_kind == "timestamp"
    assert timestamp.arguments == ("us", "UTC")
    assert isinstance(frame.columns[1].type_, astx.Int32)


@pytest.mark.parametrize(
    "source,message",
    [
        ("type Bad = ()", "Expected a type name"),
        ("type Bad = (i32", "Expected '\\)' after parenthesized type"),
        ("type Bad = (\n  i32 |\n)", "Expected a type name"),
        ("type Bad = (i32,)", "Expected '\\)' after parenthesized type"),
        ("type Bad = (i32 str)", "Expected '\\)' after parenthesized type"),
        ("type Bad = (auto)", "only allowed on initialized"),
        (
            "fn bad(value: (auto)) -> i32:\n  return 0",
            "only allowed on initialized",
        ),
        (
            "fn bad(value: (list[tensor[i32, ...]])) -> i32:\n  return 0",
            "only supported in function parameter annotations",
        ),
        (
            "fn bad() -> i32:\n  return cast(1, (i32 | i64))",
            "does not support union target types",
        ),
    ],
)
def test_invalid_grouped_types_restore_layout(
    source: str, message: str
) -> None:
    """
    title: Invalid groups fail closed without leaking continuation layout.
    parameters:
      source: Invalid grouped type program.
      message: Expected parser diagnostic.
    """
    ArxIO.string_to_buffer(source)
    tokens = Lexer().lex()
    stored = list(tokens.tokens)
    with pytest.raises((ParserException, SemanticError), match=message):
        analyze_arx(Parser().parse(tokens))
    assert not tokens.ignore_indentation
    assert tokens.tokens == stored


@pytest.mark.parametrize(
    "source,marker",
    [
        ("type Café = (i32, i64)", ","),
        ("type Café = (\n  i32 | 42\n)", "42"),
        ("type Café = (Unknown)", "Unknown"),
    ],
)
def test_grouped_type_error_location(source: str, marker: str) -> None:
    """
    title: Group errors retain real Unicode-aware token locations.
    parameters:
      source: Invalid grouped type program.
      marker: Source token that causes the diagnostic.
    """
    with pytest.raises(ParserException) as error:
        _parse_module(source)
    location = error.value.location
    assert location is not None
    position = source.index(marker)
    assert location.line == source[:position].count("\n") + 1
    assert location.col == position - source.rfind("\n", 0, position)


def test_parse_type_alias_with_cast_isinstance_and_typeof() -> None:
    """
    title: Type aliases should work with type-aware builtins.
    """
    tree = _parse_module(
        "type Int = i32\n"
        "fn main() -> i32:\n"
        "  x: Int = cast(0.0, Int)\n"
        "  ok: bool = isinstance(x, Int)\n"
        "  name: str = type(x)\n"
        "  return x\n"
    )

    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    cast_decl = fn.body.nodes[0]
    assert isinstance(cast_decl, astx.VariableDeclaration)
    assert isinstance(cast_decl.value, irx_astx.Cast)
    isinstance_decl = fn.body.nodes[1]
    assert isinstance(isinstance_decl, astx.VariableDeclaration)
    assert isinstance(isinstance_decl.value, irx_astx.IsInstanceExpr)
    type_decl = fn.body.nodes[2]
    assert isinstance(type_decl, astx.VariableDeclaration)
    assert isinstance(type_decl.value, irx_astx.TypeOfExpr)


def test_parse_type_alias_rejects_builtin_shadowing() -> None:
    """
    title: Type aliases should not shadow parser-level builtins.
    """
    with pytest.raises(ParserException, match="shadows a built-in"):
        _parse_module("type cast = i32\n")


def test_parse_cast_rejects_union_target() -> None:
    """
    title: Cast should reject union target types until runtime unions exist.
    """
    with pytest.raises(ParserException, match="union target types"):
        _parse_module(
            "type Number = i32 | i64\n"
            "fn main() -> i32:\n"
            "  x: Number = cast(0.0, Number)\n"
            "  return 0\n"
        )


def test_cast_result_can_participate_in_binary_expression() -> None:
    """
    title: Cast results are value expressions accepted by binary operators.
    """
    tree = _parse_module(
        "fn main() -> bool:\n"
        "  return cast(2147483648, i32) == cast(2147483648, i32)\n"
    )
    function = tree.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    return_node = function.body.nodes[0]
    assert isinstance(return_node, astx.FunctionReturn)
    assert isinstance(return_node.value, astx.BinaryOp)


@pytest.mark.parametrize("suffix", ["", "\n  ", "\n      # final comment"])
def test_parse_block_with_comment_and_blank_lines(suffix: str) -> None:
    """
    title: Trivia cannot change block or clause attachment, including at EOF.
    parameters:
      suffix: Suffix.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n"
        "  # section A\n"
        "\n"
        "  a: i32 = 1\n"
        "  if true:\n"
        "    a = 2\n"
        "# dedented comment\n"
        "      # over-indented comment\n"
        "  elif false:\n"
        "    a = 4\n"
        "\n"
        "# comment before final else\n"
        "  else:\n"
        "    a = 3\n"
        "  # section B\n"
        "  return a\n" + suffix
    )
    lexer = Lexer()
    parser = Parser()

    tree = parser.parse(lexer.lex())
    assert len(tree.nodes) == 1
    fn = tree.nodes[0]
    assert isinstance(fn, astx.FunctionDef)
    assert len(fn.body.nodes) == 3
    assert isinstance(fn.body.nodes[0], astx.VariableDeclaration)
    branch = fn.body.nodes[1]
    assert isinstance(branch, astx.IfStmt)
    assert len(branch.then.nodes) == 1
    assert branch.else_ is not None
    assert len(branch.else_.nodes) == 1
    alternative = branch.else_.nodes[0]
    assert isinstance(alternative, astx.IfStmt)
    assert len(alternative.then.nodes) == 1
    assert alternative.else_ is not None
    assert len(alternative.else_.nodes) == 1
    assert isinstance(fn.body.nodes[2], astx.FunctionReturn)


@pytest.mark.parametrize(
    ("body", "token", "line", "column"),
    [
        ("  return 1 + 2 3", "3", 2, 16),
        ("  x: i32 = 1 2\n  return x\n", "2", 2, 14),
        ("  x: (\n    i32\n  ) = 1 2\n  return x\n", "2", 4, 9),
    ],
)
def test_parse_block_rejects_trailing_statement_tokens(
    body: str, token: str, line: int, column: int
) -> None:
    """
    title: Report extra input at the token that follows a block statement.
    parameters:
      body: Function body with trailing input.
      token: Unexpected token spelling.
      line: Expected source line.
      column: Expected source column.
    """
    with pytest.raises(
        ParserException, match=f"Unexpected token '{token}' after statement"
    ) as error:
        _parse_module(f"fn main() -> i32:\n{body}")

    location = error.value.location
    assert location is not None
    assert (location.line, location.col) == (line, column)


@pytest.mark.parametrize("modifier", ["", "var :: ", "const :: "])
def test_name_first_binding_modifiers(modifier: str) -> None:
    """
    title: Explicit and implicit binding policies map to reusable ASTx nodes.
    parameters:
      modifier: Modifier.
    """
    module = _parse_module(f"value: {modifier}i32 = 1\n")
    declaration = module.nodes[0]
    assert isinstance(declaration, astx.VariableDeclaration)
    expected = (
        astx.MutabilityKind.constant
        if modifier.startswith("const")
        else astx.MutabilityKind.mutable
    )
    assert declaration.mutability is expected
    function = _parse_module(
        f"fn apply(value: {modifier}i32) -> i32:\n  return value\n"
    ).nodes[0]
    assert isinstance(function, astx.FunctionDef)
    assert function.prototype.args.nodes[0].mutability is expected
    external = _parse_module(
        f"extern apply(value: {modifier}i32) -> i32\n"
    ).nodes[0]
    assert isinstance(external, astx.FunctionPrototype)
    assert external.args.nodes[0].mutability is expected
    class_ = _parse_module(
        "class Operations:\n"
        f"  fn apply(value: {modifier}i32) -> public static :: i32:\n"
        "    return value\n"
        f"  fn abstract_apply(self, value: {modifier}i32) -> abstract :: i32\n"
        f"  fn external_apply(self, value: {modifier}i32) -> extern :: i32\n"
    ).nodes[0]
    assert isinstance(class_, astx.ClassDefStmt)
    for method in class_.methods:
        assert method.prototype.args.nodes[0].mutability is expected
    assert getattr(class_.methods[0].prototype, "is_static", False) is True
    assert getattr(class_.methods[1].prototype, "is_abstract", False) is True
    assert getattr(class_.methods[2].prototype, "is_extern", False) is True


@pytest.mark.parametrize(
    "source, message",
    [
        ("value: const :: i32\n", "requires an explicit initializer"),
        ("value: var const :: i32 = 1\n", "conflicting mutability"),
        ("value: var var :: i32 = 1\n", "duplicate modifier"),
        ("value: typo :: i32 = 1\n", "unknown modifier"),
        ("value: readonly :: i32 = 1\n", "unknown modifier"),
        ("value: const i32 = 1\n", "Expected '::'"),
        ("value: :: i32 = 1\n", "Empty modifier group"),
        ("value: static :: i32 = 1\n", "variable cannot use 'static'"),
        (
            "apply: var :: fn() -> i32:\n  return 0\n",
            "Function declarations use",
        ),
        (
            "extern apply() -> i32:\n  return 0\n",
            "cannot define a body",
        ),
        (
            "fn outer() -> i32:\n  fn inner() -> i32:\n    return 0\n",
            "Nested functions",
        ),
        ("var value: i32 = 1\n", "Leading variable declaration keywords"),
        ("apply: fn() -> i32:\n  return 0\n", "Function declarations use"),
        (
            "apply: const :: fn() -> i32:\n  return 0\n",
            "Function declarations use",
        ),
        ("apply: extern :: fn() -> i32\n", "Function declarations use"),
        (
            "class C:\n  apply: fn(self) -> i32:\n    return 0\n",
            "Method declarations use",
        ),
        (
            "fn apply(value: static :: i32) -> i32:\n  return value\n",
            "parameter cannot use 'static'",
        ),
        ("class C :: static:\n  value: i32 = 1\n", "invalid class modifier"),
        (
            "class C:\n  @[public]\n  value: i32 = 1\n",
            "Expected '<' or a decorator name",
        ),
    ],
)
def test_name_first_declaration_errors(source: str, message: str) -> None:
    """
    title: Malformed and obsolete declaration forms fail closed.
    parameters:
      source: Source input to process.
      message: Diagnostic or output message.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(source)


@pytest.mark.parametrize(
    "source", ["x: auto", "x: const :: auto", "class C:\n  x: auto"]
)
def test_inferred_declaration_requires_initializer(source: str) -> None:
    """
    title: An inference request cannot be default-initialized.
    parameters:
      source: Source input to process.
    """
    with pytest.raises(
        ParserException, match="requires an explicit initializer"
    ):
        _parse_module(source)


@pytest.mark.parametrize(
    "source",
    [
        "fn apply(x: auto) -> i32:\n  return 0",
        "fn apply() -> auto:\n  return 0",
        "x: list[auto] = []",
        "type Unknown = auto",
    ],
)
def test_auto_is_not_a_general_type(source: str) -> None:
    """
    title: Inference markers cannot appear in general type expressions.
    parameters:
      source: Source input to process.
    """
    with pytest.raises(ParserException, match="only allowed on initialized"):
        _parse_module(source)


def test_contextual_modifier_names_remain_usable_as_types() -> None:
    """
    title: Only a double-colon group interprets contextual names as modifiers.
    """
    module = _parse_module(
        "type static = i32\n"
        "type public = i32\n"
        "fn apply(value: public) -> static:\n"
        "  result: static = value\n"
        "  return result\n"
    )
    function = module.nodes[0]
    assert isinstance(function, astx.FunctionDef)
    assert isinstance(function.prototype.args.nodes[0].type_, astx.Int32)
    assert isinstance(function.prototype.return_type, astx.Int32)
    declaration = function.body.nodes[0]
    assert isinstance(declaration, astx.VariableDeclaration)
    assert isinstance(declaration.type_, astx.Int32)


@pytest.mark.parametrize("spacing", ["", " "])
def test_function_head_preserves_name_and_optional_spacing(
    spacing: str,
) -> None:
    """
    title: Function syntax stays keyword-first while arguments accept
      modifiers.
    parameters:
      spacing: Spacing.
    """
    function = _parse_module(
        f"fn distance{spacing}(record: const :: str) -> i64:\n"
        "  return len(record)\n"
    ).nodes[0]
    assert isinstance(function, astx.FunctionDef)
    assert function.prototype.name == "distance"
    assert function.prototype.args.nodes[0].name == "record"
    assert (
        function.prototype.args.nodes[0].mutability
        is astx.MutabilityKind.constant
    )


@pytest.mark.parametrize(
    "source, target, line, column",
    [
        ("class auto:\n  value: i32 = 0\n", "class", 1, 7),
        ("type auto = i32\n", "type alias", 1, 6),
        (
            "@<auto: i32>\nfn identity(value: i32) -> i32:\n  return value\n",
            "template parameter",
            1,
            3,
        ),
        (
            "@<Té: i32, auto: i32>\n"
            "fn identity(value: Té) -> Té:\n  return value\n",
            "template parameter",
            1,
            12,
        ),
    ],
)
def test_inference_marker_cannot_name_a_type(
    source: str, target: str, line: int, column: int
) -> None:
    """
    title: Type declarations cannot shadow inference, even when never used.
    parameters:
      source: Source input to process.
      target: Destination of the operation.
      line: Source line coordinate.
      column: Column to process.
    """
    with pytest.raises(
        ParserException, match=f"cannot name a {target}"
    ) as err:
        _parse_module(source)
    assert err.value.code == "ARX-PARSE-TYPE-NAME-001"
    assert err.value.location is not None
    assert (err.value.location.line, err.value.location.col) == (line, column)


def test_auto_remains_a_value_identifier_and_inference_marker() -> None:
    """
    title: Restrict type names without reserving auto in value positions.
    """
    module = _parse_module(
        "class Auto:\n  auto: auto = 1\n"
        "type auto_type = i32\n"
        "@<auto_T: auto_type>\n"
        "fn identity(auto: @{auto_T}) -> @{auto_T}:\n  return auto\n"
        "fn auto(value: auto_type) -> auto_type:\n  return value\n"
        "fn apply() -> i32:\n  auto: auto = auto(1)\n  return auto\n"
    )
    class_ = module.nodes[0]
    assert isinstance(class_, astx.ClassDefStmt)
    assert class_.name == "Auto"
    assert class_.attributes[0].name == "auto"
    assert isinstance(class_.attributes[0].type_, astx.InferredType)
    identity = module.nodes[1]
    assert isinstance(identity, astx.FunctionDef)
    assert identity.prototype.args.nodes[0].name == "auto"
    assert isinstance(
        identity.prototype.args.nodes[0].type_, astx.TemplateTypeVar
    )
    function = module.nodes[2]
    assert isinstance(function, astx.FunctionDef)
    assert function.prototype.name == "auto"
    apply = module.nodes[3]
    assert isinstance(apply, astx.FunctionDef)
    declaration = apply.body.nodes[0]
    assert isinstance(declaration, astx.VariableDeclaration)
    assert declaration.name == "auto"
    assert isinstance(declaration.type_, astx.InferredType)


@pytest.mark.parametrize("modifier", ["", "public :: ", "private :: "])
def test_callable_declaration_modifiers(modifier: str) -> None:
    """
    title: Callable visibility is independent of arguments and return types.
    parameters:
      modifier: Modifier.
    """
    module = _parse_module(
        f"fn calculate(value: const :: i32) -> {modifier}i32:\n"
        "  return value\n"
        f"extern external(value: i32) -> {modifier}i32\n"
    )
    expected = (
        astx.VisibilityKind.private
        if modifier.startswith("private")
        else astx.VisibilityKind.public
    )
    definition, external = module.nodes
    assert isinstance(definition, astx.FunctionDef)
    assert isinstance(external, astx.FunctionPrototype)
    for prototype in (definition.prototype, external):
        assert prototype.visibility is expected
        assert isinstance(prototype.return_type, astx.Int32)
    assert (
        definition.prototype.args.nodes[0].mutability
        is astx.MutabilityKind.constant
    )


def test_multiline_callable_headers_keep_body_and_sibling_boundaries() -> None:
    """
    title: Wrapped headers do not redefine body indentation or swallow
      siblings.
    """
    module = _parse_module(
        "class Calculator :: abstract:\n"
        "  @<T: i32 | i64>\n"
        "  fn calculate(\n"
        "    value: const ::\n      @{T},\n"
        "    other: var :: @{T} =\n      value,\n"
        "  )\n  ->\n"
        "    public\n    static\n    ::\n    @{T}\n  :\n"
        "    ```\n    title: Calculate\n    ```\n"
        "    return other\n"
        "  fn abstract_read(\n    self,\n  ) ->\n"
        "    abstract :: (\n      i32\n    )\n"
        "  fn native(\n    self\n  ) -> extern :: i32\n"
        "  fn read(self) -> i32:\n    return 1\n"
        "extern external(\n  value: i32,\n) ->\n  private ::\n  i32\n"
        "fn main(\n) ->\n  public ::\n  i32\n:\n"
        "  return 0\n"
    )
    class_, external, main = module.nodes
    assert isinstance(class_, astx.ClassDefStmt)
    assert [method.prototype.name for method in class_.methods] == [
        "calculate",
        "abstract_read",
        "native",
        "read",
    ]
    calculate = class_.methods[0]
    assert getattr(calculate.prototype, "is_static", False)
    assert len(calculate.prototype.args.nodes) == 2
    assert len(calculate.body.nodes) == 1
    assert astx.is_template_node(calculate)
    assert isinstance(external, astx.FunctionPrototype)
    assert external.visibility is astx.VisibilityKind.private
    assert isinstance(main, astx.FunctionDef)
    assert len(main.body.nodes) == 1


@pytest.mark.parametrize(
    "source, message",
    [
        (
            "fn f() -> static :: i32:\n  return 0",
            "function cannot use 'static'",
        ),
        (
            "fn f() -> protected :: i32:\n  return 0",
            "function cannot use 'protected'",
        ),
        ("fn f() -> const :: i32:\n  return 0", "function cannot use 'const'"),
        ("fn f() -> extern :: i32", "function cannot use 'extern'"),
        ("fn f() -> public public :: i32:\n  return 0", "duplicate modifier"),
        (
            "fn f() -> public private :: i32:\n  return 0",
            "conflicting visibility",
        ),
        ("fn f() -> unknown :: i32:\n  return 0", "unknown modifier"),
        ("fn f() -> :: i32:\n  return 0", "Empty modifier group"),
        ("fn f() -> private ::\n:\n  return 0", "Expected a type name"),
        (
            "fn f() -> private :: auto:\n  return 0",
            "only allowed on initialized",
        ),
        (
            "fn f(\n  value: i32\n -> i32:\n  return value",
            "Expected operator '\\)'",
        ),
        (
            "fn f() ->\n  private ::\n  i32\nfn next() -> i32:\n  return 0",
            "Expected operator ':'",
        ),
        (
            "class C:\n  fn f(self) -> static :: i32:\n    return 0",
            "static method cannot declare implicit receiver",
        ),
        (
            "class C:\n  fn f(self) -> extern :: i32:\n    return 0",
            "extern method cannot define a body",
        ),
        (
            "class C:\n  fn f(self) -> var :: i32:\n    return 0",
            "method cannot use 'var'",
        ),
        (
            "class C:\n  @[private]\n  fn f(self) -> i32:\n    return 0",
            "Expected '<' or a decorator name",
        ),
        (
            "class C:\n  @<T: i32>\n  fn f(self) -> abstract :: @{T}",
            "template methods must define a body",
        ),
        (
            "extern f() ->\n  private :: i32\n:\n  return 0",
            "extern function cannot define a body",
        ),
    ],
)
def test_callable_modifiers_and_layout_fail_closed(
    source: str, message: str
) -> None:
    """
    title: Invalid header policies and incomplete continuations fail
      in parsing.
    parameters:
      source: Source input to process.
      message: Diagnostic or output message.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(source)


def test_callable_modifier_location_after_unicode_and_continuation() -> None:
    """
    title: A continued modifier group retains its actual Unicode source column.
    """
    with pytest.raises(
        ParserException, match="function cannot use 'static'"
    ) as err:
        _parse_module(
            "fn café(\n  value: i32\n) ->\n  static :: i32:\n  return value"
        )
    assert err.value.location is not None
    assert (err.value.location.line, err.value.location.col) == (4, 3)
