"""
title: Tests for `arx`.`lexer`.
"""

from decimal import Decimal, InvalidOperation, localcontext

import arx.lexer.core as lexer_core
import pytest

from arx.io import ArxIO
from arx.lexer import Lexer, LexerError, Token, TokenKind, TokenList
from arx.lexer.syntax import SyntaxManifest, load_syntax_manifest
from astx import SourceLocation


@pytest.mark.parametrize(
    "name", ["__init__", "__del__", "__inti__", "init", "deinit"]
)
def test_class_hook_spellings_are_identifiers(name: str) -> None:
    """
    title: Lifecycle names use existing identifiers, not new lexer keywords.
    parameters:
      name: Name identifying the declaration or operation.
    """
    ArxIO.string_to_buffer(name)
    assert Lexer().get_token() == Token(kind=TokenKind.identifier, value=name)


def test_auto_is_contextual_not_a_reserved_token() -> None:
    """
    title: Auto remains an identifier despite its type-name restriction.
    """
    manifest = load_syntax_manifest()
    assert "auto" in manifest.contextual_keywords
    assert "auto" not in manifest.reserved_keywords
    assert manifest.data["structural_forms"]["declarations"][
        "inferred_type_reserved_in"
    ] == ["class_name", "type_alias_name", "template_parameter_name"]
    ArxIO.string_to_buffer("auto auto_type Auto")
    assert [token.value for token in Lexer().lex()][:-1] == [
        "auto",
        "auto_type",
        "Auto",
    ]
    ArxIO.string_to_buffer("auto")
    assert Lexer().get_token() == Token(TokenKind.identifier, "auto")


def test_operator_lexes_as_identifier() -> None:
    """
    title: Allow operator as an identifier in ordinary declarations.
    """
    ArxIO.string_to_buffer("operator")
    assert Lexer().get_token() == Token(TokenKind.identifier, "operator")


def test_type_group_layout_tokens() -> None:
    """
    title: Type grouping retains lexical layout and permits scoped skipping.
    """
    ArxIO.string_to_buffer(
        "type Number = (\n  i32 |\n  i64\n)\nfn main() -> i32:\n  return 0\n"
    )
    tokens = Lexer().lex()
    stored = list(tokens.tokens)
    assert [
        (token.location.line, token.location.col, token.value)
        for token in stored
        if token.kind is TokenKind.indent
    ] == [(2, 3, 2), (3, 3, 2), (6, 3, 2)]
    assert not tokens.ignore_indentation
    tokens.ignore_indentation = True
    assert all(token.kind is not TokenKind.indent for token in tokens)
    assert tokens.tokens == stored
    assert load_syntax_manifest().data["structural_forms"]["type_group"] == {
        "form": "(type)",
        "multiline": True,
    }


def test_token_name() -> None:
    """
    title: Test token name.
    """
    assert Token(kind=TokenKind.eof, value="").get_name() == "eof"
    assert Token(kind=TokenKind.kw_function, value="").get_name() == "function"
    assert Token(kind=TokenKind.kw_return, value="").get_name() == "return"
    assert Token(kind=TokenKind.kw_class, value="").get_name() == "class"
    assert Token(kind=TokenKind.kw_import, value="").get_name() == "import"
    assert Token(kind=TokenKind.kw_assert, value="").get_name() == "assert"
    assert (
        Token(kind=TokenKind.identifier, value="").get_name() == "identifier"
    )
    assert Token(kind=TokenKind.kw_if, value="").get_name() == "if"
    assert Token(kind=TokenKind.kw_elif, value="").get_name() == "elif"
    assert Token(kind=TokenKind.kw_for, value="").get_name() == "for"
    assert Token(kind=TokenKind.operator, value="+").get_name() == "+"
    assert Token(kind=TokenKind.operator, value="+").get_name() == "+"


@pytest.mark.parametrize("value", ["123", "234", "345"])
def test_advance(value: str) -> None:
    """
    title: Test advance lexer method.
    parameters:
      value: Value to process.
    """
    ArxIO.string_to_buffer(value)
    lexer = Lexer()
    assert lexer.advance() == value[0]
    assert lexer.advance() == value[1]
    assert lexer.advance() == value[2]


def test_elif_keyword_preserves_identifier_boundaries() -> None:
    """
    title: Elif is reserved without splitting longer or Unicode identifiers.
    """
    assert "elif" in load_syntax_manifest().reserved_keywords
    assert lexer_core.MAP_NAME_TO_KW_TOKEN["elif"] == TokenKind.kw_elif
    ArxIO.string_to_buffer("elif elif_value elifé elif2")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.kw_elif, "elif")
    for name in ("elif_value", "elifé", "elif2"):
        assert lexer.get_token() == Token(TokenKind.identifier, name)
    assert lexer.get_token().kind == TokenKind.eof


@pytest.mark.parametrize(
    "word,kind",
    [("break", TokenKind.kw_break), ("continue", TokenKind.kw_continue)],
)
def test_loop_transfer_keywords(word: str, kind: TokenKind) -> None:
    """
    title: Loop keywords preserve identifier boundaries and Unicode columns.
    parameters:
      word: Word.
      kind: Kind of value or operation.
    """
    manifest = load_syntax_manifest()
    assert word in manifest.reserved_keywords
    assert lexer_core.MAP_NAME_TO_KW_TOKEN[word] is kind
    ArxIO.string_to_buffer(f"é {word} {word}_value {word}é {word}2")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.identifier, "é")
    token = lexer.get_token()
    assert token.kind is kind
    assert token.get_name() == word
    assert (token.location.line, token.location.col) == (1, 3)
    for name in (f"{word}_value", f"{word}é", f"{word}2"):
        assert lexer.get_token() == Token(TokenKind.identifier, name)
    assert lexer.get_token().kind is TokenKind.eof


def test_with_keyword_and_contextual_as() -> None:
    """
    title: With is reserved while as and longer names remain identifiers.
    """
    assert "with" in load_syntax_manifest().reserved_keywords
    assert "as" in load_syntax_manifest().contextual_keywords
    ArxIO.string_to_buffer("é with as with_value withé")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.identifier, "é")
    keyword = lexer.get_token()
    assert keyword.kind is TokenKind.kw_with
    assert keyword.get_name() == "with"
    assert (keyword.location.line, keyword.location.col) == (1, 3)
    for name in ("as", "with_value", "withé"):
        assert lexer.get_token() == Token(TokenKind.identifier, name)


def test_get_tok_simple() -> None:
    """
    title: Test get_token.
    """
    ArxIO.string_to_buffer("11")
    lexer = Lexer()
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=11)

    ArxIO.string_to_buffer("21")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=21)

    ArxIO.string_to_buffer("31")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=31)


def test_get_next_token_simple() -> None:
    """
    title: Test get_next_token.
    """
    lexer = Lexer()
    ArxIO.string_to_buffer("11")
    tokens = lexer.lex()
    assert tokens.get_next_token() == Token(
        kind=TokenKind.int_literal, value=11
    )

    ArxIO.string_to_buffer("21")
    tokens = lexer.lex()
    assert tokens.get_next_token() == Token(
        kind=TokenKind.int_literal, value=21
    )

    ArxIO.string_to_buffer("31")
    tokens = lexer.lex()
    assert tokens.get_next_token() == Token(
        kind=TokenKind.int_literal, value=31
    )


def test_get_tok() -> None:
    """
    title: Test gettok for main tokens.
    """
    ArxIO.string_to_buffer(
        "fn math(x):\n"
        "  if x > 10:\n"
        "    return x + 1\n"
        "  else:\n"
        "    return x * 20\n"
        "math(1)\n"
    )
    lexer = Lexer()
    assert lexer.get_token() == Token(kind=TokenKind.kw_function, value="fn")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="math")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="(")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="x")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=")")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=":")
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=2)
    assert lexer.get_token() == Token(kind=TokenKind.kw_if, value="if")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="x")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=">")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=10)
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=":")
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=4)
    assert lexer.get_token() == Token(kind=TokenKind.kw_return, value="return")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="x")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="+")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=1)
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=2)
    assert lexer.get_token() == Token(kind=TokenKind.kw_else, value="else")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=":")
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=4)
    assert lexer.get_token() == Token(kind=TokenKind.kw_return, value="return")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="x")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="*")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=20)
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="math")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="(")
    assert lexer.get_token() == Token(kind=TokenKind.int_literal, value=1)
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=")")


def test_get_tok_module_docstring() -> None:
    """
    title: Test tokenization of module docstrings.
    """
    ArxIO.string_to_buffer(
        "```\nmodule docs\n```\nfn main() -> i32:\n  return 1\n"
    )
    lexer = Lexer()

    assert lexer.get_token().kind == TokenKind.docstring
    assert lexer.get_token() == Token(kind=TokenKind.kw_function, value="fn")


def test_get_tok_function_docstring() -> None:
    """
    title: Test tokenization of function docstrings.
    """
    ArxIO.string_to_buffer(
        "fn main() -> i32:\n  ```\n  function docs\n  ```\n  return 1\n"
    )
    lexer = Lexer()

    assert lexer.get_token() == Token(kind=TokenKind.kw_function, value="fn")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="main")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="(")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=")")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value="->")
    assert lexer.get_token() == Token(kind=TokenKind.identifier, value="i32")
    assert lexer.get_token() == Token(kind=TokenKind.operator, value=":")
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=2)
    assert lexer.get_token().kind == TokenKind.docstring
    assert lexer.get_token() == Token(kind=TokenKind.indent, value=2)
    assert lexer.get_token() == Token(kind=TokenKind.kw_return, value="return")


def test_get_tok_class_annotation_line() -> None:
    """
    title: Test tokenization for class annotation lines.
    """
    ArxIO.string_to_buffer(
        "@<T: Type>\nclass Math :: public abstract:\n  value: int32 = 1\n"
    )
    lexer = Lexer()

    expected = [
        Token(TokenKind.operator, "@"),
        Token(TokenKind.operator, "<"),
        Token(TokenKind.identifier, "T"),
        Token(TokenKind.operator, ":"),
        Token(TokenKind.identifier, "Type"),
        Token(TokenKind.operator, ">"),
        Token(TokenKind.kw_class, "class"),
        Token(TokenKind.identifier, "Math"),
        Token(TokenKind.operator, "::"),
        Token(TokenKind.identifier, "public"),
        Token(TokenKind.identifier, "abstract"),
        Token(TokenKind.operator, ":"),
        Token(TokenKind.indent, 2),
        Token(TokenKind.identifier, "value"),
    ]

    for token in expected:
        assert lexer.get_token() == token


def test_get_tok_template_parameter_block() -> None:
    """
    title: Test tokenization for template parameter blocks.
    """
    ArxIO.string_to_buffer(
        "@<T: i32 | f64>\nfn add(value: @{T}) -> @{T}:\n  return value\n"
    )
    lexer = Lexer()

    expected = [
        Token(TokenKind.operator, "@"),
        Token(TokenKind.operator, "<"),
        Token(TokenKind.identifier, "T"),
        Token(TokenKind.operator, ":"),
        Token(TokenKind.identifier, "i32"),
        Token(TokenKind.operator, "|"),
        Token(TokenKind.identifier, "f64"),
        Token(TokenKind.operator, ">"),
        Token(TokenKind.kw_function, "fn"),
        Token(TokenKind.identifier, "add"),
    ]

    for token in expected:
        assert lexer.get_token() == token


def test_get_tok_multi_char_operators() -> None:
    """
    title: Tokenize multi-character operators and separate adjacent bars.
    """
    ArxIO.string_to_buffer("a == b != c <= d >= e &&f || g -> &h ++i --j")
    lexer = Lexer()

    expected = [
        Token(TokenKind.identifier, "a"),
        Token(TokenKind.operator, "=="),
        Token(TokenKind.identifier, "b"),
        Token(TokenKind.operator, "!="),
        Token(TokenKind.identifier, "c"),
        Token(TokenKind.operator, "<="),
        Token(TokenKind.identifier, "d"),
        Token(TokenKind.operator, ">="),
        Token(TokenKind.identifier, "e"),
        Token(TokenKind.operator, "&&"),
        Token(TokenKind.identifier, "f"),
        Token(TokenKind.operator, "|"),
        Token(TokenKind.operator, "|"),
        Token(TokenKind.identifier, "g"),
        Token(TokenKind.operator, "->"),
        Token(TokenKind.operator, "&"),
        Token(TokenKind.identifier, "h"),
        Token(TokenKind.operator, "++"),
        Token(TokenKind.identifier, "i"),
        Token(TokenKind.operator, "--"),
        Token(TokenKind.identifier, "j"),
    ]

    for token in expected:
        assert lexer.get_token() == token


@pytest.mark.parametrize("operator", ["+=", "-=", "*=", "/=", "%="])
def test_compound_operator_tokens(operator: str) -> None:
    """
    title: Compound spellings are single tokens without merging spaced symbols.
    parameters:
      operator: Operator to apply.
    """
    manifest = load_syntax_manifest()
    assert operator in manifest.multi_char_operators
    assert operator in manifest.data["operators"]["assignment"]
    ArxIO.string_to_buffer(f"x{operator}1 x {operator[0]} = 2")
    lexer = Lexer()
    for kind, value in [
        (TokenKind.identifier, "x"),
        (TokenKind.operator, operator),
        (TokenKind.int_literal, 1),
        (TokenKind.identifier, "x"),
        (TokenKind.operator, operator[0]),
        (TokenKind.operator, "="),
        (TokenKind.int_literal, 2),
    ]:
        assert lexer.get_token() == Token(kind, value)


def test_multi_character_inventory_comes_from_manifest() -> None:
    """
    title: Manifest contents, not a fallback inventory, define operator pairs.
    """
    manifest = SyntaxManifest({"operators": {"multi_char": ["**"]}})
    assert manifest.multi_char_operators == {"**"}


def test_get_tok_literals_and_keywords() -> None:
    """
    title: Test tokenization for string/char/bool/none and while keyword.
    """
    ArxIO.string_to_buffer(
        "while true:\n  x = none\n  y = \"hello\"\n  z = 'A'\n"
    )
    lexer = Lexer()

    assert lexer.get_token() == Token(TokenKind.kw_while, "while")
    assert lexer.get_token() == Token(TokenKind.bool_literal, True)
    assert lexer.get_token() == Token(TokenKind.operator, ":")
    assert lexer.get_token() == Token(TokenKind.indent, 2)
    assert lexer.get_token() == Token(TokenKind.identifier, "x")
    assert lexer.get_token() == Token(TokenKind.operator, "=")
    assert lexer.get_token() == Token(TokenKind.none_literal, None)
    assert lexer.get_token() == Token(TokenKind.indent, 2)
    assert lexer.get_token() == Token(TokenKind.identifier, "y")
    assert lexer.get_token() == Token(TokenKind.operator, "=")
    assert lexer.get_token() == Token(TokenKind.string_literal, "hello")
    assert lexer.get_token() == Token(TokenKind.indent, 2)
    assert lexer.get_token() == Token(TokenKind.identifier, "z")
    assert lexer.get_token() == Token(TokenKind.operator, "=")
    assert lexer.get_token() == Token(TokenKind.char_literal, "A")


def test_get_tok_assert_keyword() -> None:
    """
    title: Test tokenization of the assert keyword and string message.
    """
    ArxIO.string_to_buffer('assert x == 1, "ok"\n')
    lexer = Lexer()

    assert lexer.get_token() == Token(TokenKind.kw_assert, "assert")
    assert lexer.get_token() == Token(TokenKind.identifier, "x")
    assert lexer.get_token() == Token(TokenKind.operator, "==")
    assert lexer.get_token() == Token(TokenKind.int_literal, 1)
    assert lexer.get_token() == Token(TokenKind.operator, ",")
    assert lexer.get_token() == Token(TokenKind.string_literal, "ok")


def test_get_tok_multiline_grouped_import() -> None:
    """
    title: Test tokenization for multiline grouped import syntax.
    """
    ArxIO.string_to_buffer(
        "import (\n  sin,\n  cos as cosine,\n) from std.math\n"
    )
    lexer = Lexer()

    expected = [
        Token(TokenKind.kw_import, "import"),
        Token(TokenKind.operator, "("),
        Token(TokenKind.indent, 2),
        Token(TokenKind.identifier, "sin"),
        Token(TokenKind.operator, ","),
        Token(TokenKind.indent, 2),
        Token(TokenKind.identifier, "cos"),
        Token(TokenKind.identifier, "as"),
        Token(TokenKind.identifier, "cosine"),
        Token(TokenKind.operator, ","),
        Token(TokenKind.operator, ")"),
        Token(TokenKind.identifier, "from"),
        Token(TokenKind.identifier, "std"),
        Token(TokenKind.operator, "."),
        Token(TokenKind.identifier, "math"),
    ]

    for token in expected:
        assert lexer.get_token() == token


def test_get_tok_relative_from_import() -> None:
    """
    title: Test tokenization for relative from-import syntax.
    """
    ArxIO.string_to_buffer("import sum2 from ..math.stats\n")
    lexer = Lexer()

    expected = [
        Token(TokenKind.kw_import, "import"),
        Token(TokenKind.identifier, "sum2"),
        Token(TokenKind.identifier, "from"),
        Token(TokenKind.operator, "."),
        Token(TokenKind.operator, "."),
        Token(TokenKind.identifier, "math"),
        Token(TokenKind.operator, "."),
        Token(TokenKind.identifier, "stats"),
    ]

    for token in expected:
        assert lexer.get_token() == token


def test_skip_hash_comments() -> None:
    """
    title: Test that hash comments are ignored by lexer.
    """
    ArxIO.string_to_buffer(
        "a = 1  # comment\n"
        "    # comment-only indentation is insignificant\n"
        "  \n"
        "b = 2\n"
    )
    lexer = Lexer()

    assert lexer.get_token() == Token(TokenKind.identifier, "a")
    assert lexer.get_token() == Token(TokenKind.operator, "=")
    assert lexer.get_token() == Token(TokenKind.int_literal, 1)
    assert lexer.get_token() == Token(TokenKind.identifier, "b")
    assert lexer.get_token() == Token(TokenKind.operator, "=")
    assert lexer.get_token() == Token(TokenKind.int_literal, 2)


def test_token_hash_and_display_value() -> None:
    """
    title: Token is stable for hashing and get_display_value branches.
    """
    loc = SourceLocation(0, 0)
    int_tok = Token(TokenKind.int_literal, 7, location=loc)
    assert hash(int_tok) == hash(f"{TokenKind.int_literal}{7}")
    assert int_tok.get_display_value() == "(7)"

    ident = Token(TokenKind.identifier, "id", location=loc)
    assert ident.get_display_value() == "(id)"

    ind = Token(TokenKind.indent, 4, location=loc)
    assert ind.get_display_value() == "(4)"

    fl = Token(TokenKind.float_literal, 1.5, location=loc)
    assert fl.get_display_value() == "(1.5)"

    st = Token(TokenKind.string_literal, "x", location=loc)
    assert st.get_display_value() == "(...)"

    ch = Token(TokenKind.char_literal, "Z", location=loc)
    assert ch.get_display_value() == "(Z)"

    bl = Token(TokenKind.bool_literal, False, location=loc)
    assert bl.get_display_value() == "(False)"

    nl = Token(TokenKind.none_literal, None, location=loc)
    assert nl.get_display_value() == ""

    doc = Token(TokenKind.docstring, "d", location=loc)
    assert doc.get_display_value() == "(...)"

    op = Token(TokenKind.operator, "+", location=loc)
    assert op.get_display_value() == ""
    assert str(op) == "+"


def test_token_list_iteration() -> None:
    """
    title: TokenList supports iteration and StopIteration.
    """
    items = [
        Token(TokenKind.identifier, "a"),
        Token(TokenKind.eof, ""),
    ]
    token_list = TokenList(items)
    assert list(token_list) == items

    again = TokenList([Token(TokenKind.int_literal, 1)])
    it = iter(again)
    assert next(it) == Token(TokenKind.int_literal, 1)
    with pytest.raises(StopIteration):
        next(it)


def test_lexer_error_message_includes_location() -> None:
    """
    title: LexerError formats line and column into the message.
    """
    loc = SourceLocation(3, 12)
    err = LexerError("bad token", loc)
    assert "at line 3, col 12" in str(err)
    assert err.location.line == loc.line and err.location.col == loc.col
    assert err.code == "ARX-LEX-001"


def test_token_list_exhaustion_returns_stable_eof() -> None:
    """
    title: TokenList exhaustion remains a stable EOF instead of IndexError.
    """
    token_list = TokenList([])

    first = token_list.get_next_token()
    second = token_list.get_next_token()

    assert first.kind == TokenKind.eof
    assert second.kind == TokenKind.eof


@pytest.mark.parametrize("body", ["\treturn 0\n", "\t", "  \t# comment"])
def test_lexer_rejects_tab_indentation(body: str) -> None:
    """
    title: Arx rejects tab indentation at the lexer boundary.
    parameters:
      body: Statements forming the body.
    """
    ArxIO.string_to_buffer("fn main() -> i32:\n" + body)

    with pytest.raises(LexerError) as exc_info:
        Lexer().lex()

    assert exc_info.value.code == "ARX-LEX-INDENT-001"
    assert "Tab characters are not allowed" in str(exc_info.value)
    assert exc_info.value.location.line == 2
    assert exc_info.value.location.col == body.index("\t") + 1


def test_lexer_locations_are_one_based_unicode_columns() -> None:
    """
    title: Token starts use one-based Unicode code-point columns.
    """
    ArxIO.string_to_buffer("fn café(\n")
    tokens = Lexer().lex().tokens
    assert [
        (token.value, token.location.line, token.location.col)
        for token in tokens[:3]
    ] == [
        ("fn", 1, 1),
        ("café", 1, 4),
        ("(", 1, 8),
    ]


@pytest.mark.parametrize(
    "source,identifiers,line,col",
    [
        ("x", ("x",), 1, 2),
        ("", (), 1, 1),
        ("  ", (), 1, 3),
        ("\n    ", (), 2, 5),
        ("  # café", (), 1, 9),
        ("x\n  ", ("x",), 2, 3),
        ("x\n    ", ("x",), 2, 5),
        ("x\n  \n", ("x",), 3, 1),
        ("x\n  # café", ("x",), 2, 9),
        ("x # café", ("x",), 1, 9),
    ],
)
def test_lexer_eof_location_does_not_drift(
    source: str, identifiers: tuple[str, ...], line: int, col: int
) -> None:
    """
    title: Trailing trivia yields only stable EOF, never indentation.
    parameters:
      source: Source input to process.
      identifiers: Identifiers.
      line: Source line coordinate.
      col: Source column or column selector.
    """
    ArxIO.string_to_buffer(source)
    lexer = Lexer()
    for identifier in identifiers:
        assert lexer.get_token() == Token(TokenKind.identifier, identifier)
    first_eof = lexer.get_token()
    second_eof = lexer.get_token()
    assert first_eof.kind == TokenKind.eof
    assert second_eof.kind == TokenKind.eof
    assert first_eof.location.line == second_eof.location.line == line
    assert first_eof.location.col == second_eof.location.col == col
    assert ArxIO.buffer.buffer == source


def test_lexer_rejects_excessive_nesting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    title: Lexical nesting has a stable resource-limit diagnostic.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
    """
    monkeypatch.setattr(lexer_core, "MAX_NESTING_DEPTH", 3)
    ArxIO.string_to_buffer("((((1))))")
    with pytest.raises(LexerError) as captured:
        Lexer().lex()
    assert captured.value.code == "ARX-LEX-NESTING-001"
    assert captured.value.location.line == 1
    assert captured.value.location.col == 4


@pytest.mark.parametrize(
    "source",
    ["12345", ".1234", "1.234", "1e123", "1E+12", "1e-12", "1_234"],
)
def test_lexer_rejects_oversized_numeric_literal(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """
    title: Numeric token size includes every character of its spelling.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      source: Numeric source spelling.
    """
    monkeypatch.setattr(lexer_core, "MAX_NUMERIC_LITERAL_CHARS", 4)
    ArxIO.string_to_buffer(source)
    with pytest.raises(LexerError) as captured:
        Lexer().lex()
    assert captured.value.code == "ARX-LEX-NUMBER-SIZE-001"
    assert (captured.value.location.line, captured.value.location.col) == (
        1,
        1,
    )


def test_lexer_rejects_excessive_token_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    title: Token creation is bounded by a stable resource-limit diagnostic.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
    """
    monkeypatch.setattr(lexer_core, "MAX_TOKEN_COUNT", 3)
    ArxIO.string_to_buffer("a b c d")
    with pytest.raises(LexerError) as captured:
        Lexer().lex()
    assert captured.value.code == "ARX-LEX-TOKEN-LIMIT-001"


def test_lexer_boolean_false_and_logical_operators() -> None:
    """
    title: Word operators follow the manifest without splitting identifiers.
    """
    manifest = load_syntax_manifest()
    assert manifest.word_operators == {"and", "or", "not"}
    assert "%" in manifest.data["operators"]["arithmetic"]
    assert "%" in manifest.data["operators"]["single_char"]
    ArxIO.string_to_buffer("false and x or not y % 2 notice not_é\n")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.bool_literal, False)
    assert lexer.get_token() == Token(TokenKind.operator, "and")
    assert lexer.get_token() == Token(TokenKind.identifier, "x")
    assert lexer.get_token() == Token(TokenKind.operator, "or")
    negation = lexer.get_token()
    assert negation == Token(TokenKind.operator, "not")
    assert (negation.location.line, negation.location.col) == (1, 16)
    assert lexer.get_token() == Token(TokenKind.identifier, "y")
    assert lexer.get_token() == Token(TokenKind.operator, "%")
    assert lexer.get_token() == Token(TokenKind.int_literal, 2)
    assert lexer.get_token() == Token(TokenKind.identifier, "notice")
    assert lexer.get_token() == Token(TokenKind.identifier, "not_é")


def test_lexer_dot_as_operator_alone() -> None:
    """
    title: A lone dot is an operator token, not a float.
    """
    ArxIO.string_to_buffer(". +\n")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.operator, ".")
    assert lexer.get_token() == Token(TokenKind.operator, "+")


def test_lexer_integer_xor_operator() -> None:
    """
    title: Expose XOR as an operator in the syntax manifest and the lexer.
    """
    operators = load_syntax_manifest().data["operators"]
    assert "^" in operators["single_char"]
    assert "^" in operators["bitwise"]
    ArxIO.string_to_buffer("^")
    assert Lexer().get_token() == Token(TokenKind.operator, "^")


def test_lexer_bitwise_operators() -> None:
    """
    title: Tokenize bitwise operators alongside comparisons and borrows.
    """
    operators = load_syntax_manifest().data["operators"]
    assert {"<<", ">>"} <= set(operators["multi_char"])
    assert set(operators["bitwise"]) == {"&", "|", "^", "~", "<<", ">>"}
    ArxIO.string_to_buffer("<< <= >> > >= > > ~ & && |")
    lexer = Lexer()
    expected = ("<<", "<=", ">>", ">", ">=", ">", ">", "~", "&", "&&", "|")
    for operator in expected:
        assert lexer.get_token() == Token(TokenKind.operator, operator)


def test_lexer_rejects_multiple_decimal_points() -> None:
    """
    title: Multiple dots in one numeric lexeme raise LexerError.
    """
    ArxIO.string_to_buffer("3.14.15\n")
    lexer = Lexer()
    with pytest.raises(LexerError, match="multiple decimal points"):
        lexer.get_token()


def test_lexer_docstring_bad_opening_delimiter() -> None:
    """
    title: Docstring must open with triple backticks.
    """
    ArxIO.string_to_buffer("` \n")
    lexer = Lexer()
    with pytest.raises(LexerError, match="Invalid docstring delimiter"):
        lexer.get_token()


def test_lexer_docstring_only_two_ticks_before_content() -> None:
    """
    title: Opening fence requires three consecutive backticks.
    """
    ArxIO.string_to_buffer("``x\n")
    lexer = Lexer()
    with pytest.raises(LexerError, match="Invalid docstring delimiter"):
        lexer.get_token()


@pytest.mark.parametrize(
    "source",
    [
        "0.25",
        "3.14",
        ".5",
        "5.",
        "1e3",
        "1E3",
        "1.5e3",
        "1.5e-3",
        "1.5E+3",
        ".5e2",
        "5.e2",
        "1e400",
        "1e-1000000000",
        "1.000000059604644830901776231257827021181583404541015625e0",
        "1_000.2_5",
        ".5_0",
        "1_0.",
        "1_0e-1_0",
    ],
)
def test_lexer_float_literal_round_trip(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """
    title: Decimal and scientific tokens preserve exact values and spelling.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      source: Numeric source spelling.
    """
    monkeypatch.setattr(lexer_core, "MAX_NUMERIC_LITERAL_CHARS", len(source))
    ArxIO.string_to_buffer(f"é {source}\n")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.identifier, "é")
    token = lexer.get_token()
    assert token.kind is TokenKind.float_literal
    assert isinstance(token.value, Decimal)
    assert token.value.as_tuple() == Decimal(source).as_tuple()
    assert token.source_text == source
    assert (token.location.line, token.location.col) == (1, 3)
    assert lexer.get_token().kind is TokenKind.eof


@pytest.mark.parametrize(
    "source",
    [
        "1e",
        "1e+",
        "1e-",
        "1E",
        "1E+",
        "1E-",
        "1e_5",
        ".5e",
        "5.e+",
        "1.5e-",
        "1e2e3",
        "1e2.3",
        "1e9999999999999999999",
    ],
)
def test_lexer_rejects_invalid_exponents(source: str) -> None:
    """
    title: Malformed exponents fail lexically at the offending numeric token.
    parameters:
      source: Numeric source spelling.
    """
    ArxIO.string_to_buffer(f"é\n  {source}")
    lexer = Lexer()
    assert lexer.get_token().kind is TokenKind.identifier
    assert lexer.get_token().kind is TokenKind.indent
    with pytest.raises(LexerError, match="Invalid number exponent") as error:
        lexer.get_token()
    assert error.value.code == "ARX-LEX-NUMBER-EXPONENT-001"
    assert (error.value.location.line, error.value.location.col) == (2, 3)


@pytest.mark.parametrize(
    "source,value",
    [("1_000", 1000), ("0_0", 0), ("9_223_372_036_854_775_808", 2**63)],
)
def test_lexer_integer_separators(source: str, value: int) -> None:
    """
    title: Separated integers keep their exact value and source spelling.
    parameters:
      source: Numeric source spelling.
      value: Expected integer payload.
    """
    ArxIO.string_to_buffer(f"_1 {source}")
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.identifier, "_1")
    token = lexer.get_token()
    assert token == Token(TokenKind.int_literal, value)
    assert token.source_text == source
    assert lexer.get_token().kind is TokenKind.eof
    assert load_syntax_manifest().data["numbers"]["underscores"] == {
        "allowed": True,
        "placement": "between_digits",
    }


@pytest.mark.parametrize(
    "source",
    ["1_", "1__0", "1_a", "1_.5", "1._5", "1.5_", ".5_", "1_e5", "1e5_"],
)
def test_lexer_rejects_misplaced_separators(source: str) -> None:
    """
    title: Separators outside two digits fail at the start of the literal.
    parameters:
      source: Numeric source spelling.
    """
    ArxIO.string_to_buffer(f"é {source}")
    lexer = Lexer()
    assert lexer.get_token().kind is TokenKind.identifier
    with pytest.raises(LexerError, match="Invalid number separator") as error:
        lexer.get_token()
    assert error.value.code == "ARX-LEX-NUMBER-SEPARATOR-001"
    assert (error.value.location.line, error.value.location.col) == (1, 3)


def test_lexer_decimal_range_error_without_decimal_trap() -> None:
    """
    title: Disabling Decimal traps cannot admit nonfinite exact literals.
    """
    ArxIO.string_to_buffer("1e9999999999999999999")
    with localcontext() as context:
        context.traps[InvalidOperation] = False
        with pytest.raises(LexerError, match="supported decimal range"):
            Lexer().get_token()


def test_lexer_exponent_sign_and_adjacent_operators() -> None:
    """
    title: Only the exponent sign belongs to a scientific numeric token.
    """
    ArxIO.string_to_buffer("-1e-3+2E+4-5*6/7")
    tokens = list(Lexer().lex())
    assert [(token.kind, token.value) for token in tokens] == [
        (TokenKind.operator, "-"),
        (TokenKind.float_literal, Decimal("1e-3")),
        (TokenKind.operator, "+"),
        (TokenKind.float_literal, Decimal("2E+4")),
        (TokenKind.operator, "-"),
        (TokenKind.int_literal, 5),
        (TokenKind.operator, "*"),
        (TokenKind.int_literal, 6),
        (TokenKind.operator, "/"),
        (TokenKind.int_literal, 7),
        (TokenKind.eof, ""),
    ]
    exponent = load_syntax_manifest().data["numbers"]["exponent"]
    assert exponent == {
        "allowed": True,
        "forms": ["e", "E"],
        "optional_sign": ["+", "-"],
        "digits_required": True,
    }


def test_lexer_docstring_unterminated() -> None:
    """
    title: Unterminated docstring raises LexerError.
    """
    ArxIO.string_to_buffer("```\nno closing fence\n")
    lexer = Lexer()
    with pytest.raises(LexerError, match="Unterminated docstring"):
        lexer.get_token()


def test_lexer_docstring_embedded_backticks_in_content() -> None:
    """
    title: Single and double backticks in body extend content correctly.
    """
    ArxIO.string_to_buffer("```\none` two`` tail\n```\n")
    lexer = Lexer()
    doc = lexer.get_token()
    assert doc.kind == TokenKind.docstring
    assert "`" in doc.value
    assert "``" in doc.value


def test_lexer_string_escape_sequences() -> None:
    """
    title: String literals honor common backslash escapes and pass-through.
    """
    ArxIO.string_to_buffer('"line\\n\\t\\\\\\"end"\n')
    lexer = Lexer()
    tok = lexer.get_token()
    assert tok == Token(TokenKind.string_literal, 'line\n\t\\"end')


def test_lexer_unknown_escape_passthrough_in_string() -> None:
    """
    title: Unknown escape sequences keep the escaped character.
    """
    ArxIO.string_to_buffer('"\\z"\n')
    lexer = Lexer()
    assert lexer.get_token() == Token(TokenKind.string_literal, "z")


def test_lexer_unterminated_double_quoted_string() -> None:
    """
    title: Missing closing quote before newline errors.
    """
    ArxIO.string_to_buffer('"hello\n')
    lexer = Lexer()
    with pytest.raises(LexerError, match="Unterminated quoted literal"):
        lexer.get_token()


def test_lexer_char_literal_empty_invalid() -> None:
    """
    title: Empty character literal is rejected.
    """
    ArxIO.string_to_buffer("''\n")
    lexer = Lexer()
    with pytest.raises(
        LexerError, match="Character literals must contain exactly one"
    ):
        lexer.get_token()


def test_lexer_none_is_none_literal() -> None:
    """
    title: The none keyword is tokenized as the none literal.
    """
    ArxIO.string_to_buffer("none\n")
    lexer = Lexer()
    tok = lexer.get_token()
    assert tok.kind == TokenKind.none_literal
    assert tok.value is None


@pytest.mark.parametrize("name", ["u8", "u16", "u32", "u64"])
def test_unsigned_type_aliases_are_identifiers(name: str) -> None:
    """
    title: Unsigned type aliases preserve the identifier-based type grammar.
    parameters:
      name: Name identifying the declaration or operation.
    """
    ArxIO.string_to_buffer(name)
    assert Lexer().get_token() == Token(kind=TokenKind.identifier, value=name)


@pytest.mark.parametrize(
    "name", ["nullable", "decimal128", "arrow_list", "is_null", "fill_null"]
)
def test_nullable_surface_names_remain_identifiers(name: str) -> None:
    """
    title: Column and null builtins use identifiers, not new lexer keywords.
    parameters:
      name: Name identifying the declaration or operation.
    """
    ArxIO.string_to_buffer(name)
    assert Lexer().get_token() == Token(kind=TokenKind.identifier, value=name)


def test_declaration_modifier_separator_locations() -> None:
    """
    title: Double colon preserves neighboring punctuation.
    """
    ArxIO.string_to_buffer("é: const::i32 = 1; x: i32 = 0")
    tokens = Lexer().lex().tokens
    separators = [token for token in tokens if token.value in {":", "::"}]
    assert [token.value for token in separators] == [":", "::", ":"]
    assert [
        (token.location.line, token.location.col) for token in separators
    ] == [(1, 2), (1, 9), (1, 21)]
