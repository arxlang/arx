"""
title: Module for handling the lexer analysis.
attributes:
  MAP_KW_TOKEN_TO_NAME: Map kw token to name.
  COMPARISON_OPERATORS: Comparison operators from the syntax manifest.
"""

from __future__ import annotations

import copy

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, cast

from astx import SourceLocation

from arx.exceptions import ArxError
from arx.io import ArxIO
from arx.lexer.syntax import load_syntax_manifest

EOF = ""
MAX_NESTING_DEPTH = 256
MAX_NUMERIC_LITERAL_CHARS = 4096
MAX_TOKEN_COUNT = 250_000

_MANIFEST = load_syntax_manifest()
WORD_OPERATORS = _MANIFEST.word_operators
COMPARISON_OPERATORS: frozenset[str] = frozenset(
    _MANIFEST.data["operators"]["comparison"]
)


class TokenKind(Enum):
    """
    title: TokenKind enumeration for known variables returned by the lexer.
    """

    eof = -1

    # function
    kw_function = -2
    kw_extern = -3
    kw_return = -4
    kw_class = -5
    kw_import = -6
    kw_assert = -7

    # data types
    identifier = -10
    float_literal = -11
    int_literal = -12
    string_literal = -13
    char_literal = -14
    bool_literal = -15
    none_literal = -16
    docstring = -17

    # control flow
    kw_elif = -19
    kw_if = -20
    kw_then = -21
    kw_else = -22
    kw_for = -23
    kw_in = -24
    kw_while = -25
    kw_try = -26
    kw_except = -27
    kw_finally = -28
    kw_raise = -29
    kw_break = -33
    kw_continue = -34
    kw_with = -35

    # operators
    binary_op = -30
    unary_op = -31
    operator = -32

    # variables
    kw_var = -40
    kw_const = -41

    # flow and structure control
    indent = -50
    dedent = -51

    # generic control
    not_initialized = -9999


MAP_NAME_TO_KW_TOKEN = {
    "fn": TokenKind.kw_function,
    "return": TokenKind.kw_return,
    "extern": TokenKind.kw_extern,
    "class": TokenKind.kw_class,
    "import": TokenKind.kw_import,
    "if": TokenKind.kw_if,
    "elif": TokenKind.kw_elif,
    "else": TokenKind.kw_else,
    "for": TokenKind.kw_for,
    "in": TokenKind.kw_in,
    "while": TokenKind.kw_while,
    "break": TokenKind.kw_break,
    "continue": TokenKind.kw_continue,
    "with": TokenKind.kw_with,
    "try": TokenKind.kw_try,
    "except": TokenKind.kw_except,
    "finally": TokenKind.kw_finally,
    "raise": TokenKind.kw_raise,
    "assert": TokenKind.kw_assert,
    "binary": TokenKind.binary_op,
    "unary": TokenKind.unary_op,
    "var": TokenKind.kw_var,
    "const": TokenKind.kw_const,
    "then": TokenKind.kw_then,
}

MAP_KW_TOKEN_TO_NAME: dict[TokenKind, str] = {
    TokenKind.eof: "eof",
    TokenKind.kw_function: "function",
    TokenKind.kw_return: "return",
    TokenKind.kw_class: "class",
    TokenKind.kw_extern: "extern",
    TokenKind.kw_import: "import",
    TokenKind.kw_assert: "assert",
    TokenKind.identifier: "identifier",
    TokenKind.indent: "indent",
    TokenKind.float_literal: "float",
    TokenKind.int_literal: "int",
    TokenKind.string_literal: "string",
    TokenKind.char_literal: "char",
    TokenKind.bool_literal: "bool",
    TokenKind.none_literal: "none",
    TokenKind.docstring: "docstring",
    TokenKind.kw_if: "if",
    TokenKind.kw_elif: "elif",
    TokenKind.kw_then: "then",
    TokenKind.kw_else: "else",
    TokenKind.kw_for: "for",
    TokenKind.kw_in: "in",
    TokenKind.kw_while: "while",
    TokenKind.kw_break: "break",
    TokenKind.kw_continue: "continue",
    TokenKind.kw_with: "with",
    TokenKind.kw_try: "try",
    TokenKind.kw_except: "except",
    TokenKind.kw_finally: "finally",
    TokenKind.kw_raise: "raise",
    TokenKind.kw_var: "var",
    TokenKind.kw_const: "const",
}


@dataclass
class Token:
    """
    title: Token class store the kind and the value of the token.
    attributes:
      kind: Kind of value or operation.
      value: Stored value.
      location: Source location attached to this record.
      source_text: Source text.
    """

    kind: TokenKind
    value: Any
    location: SourceLocation
    source_text: str | None

    def __init__(
        self,
        kind: TokenKind,
        value: Any,
        location: SourceLocation = SourceLocation(0, 0),
        source_text: str | None = None,
    ) -> None:
        """
        title: Initialize Token.
        parameters:
          kind: Kind of value or operation.
          value: Value to process.
          location: Source coordinates associated with the operation.
          source_text: Source text.
        """
        self.source_text = source_text
        self.kind = kind
        self.value = value
        self.location = copy.deepcopy(location)

    def __hash__(self) -> int:
        """
        title: Implement hash method for Token.
        returns: Hash of this instance.
        """
        return hash(f"{self.kind}{self.value}")

    def get_name(self) -> str:
        """
        title: Get the name of the specified token.
        returns: Name of the token.
        """
        return MAP_KW_TOKEN_TO_NAME.get(self.kind, str(self.value))

    def get_display_value(self) -> str:
        """
        title: Return the string representation of a token value.
        returns: The string representation of the token value.
        """
        if self.kind == TokenKind.identifier:
            return "(" + str(self.value) + ")"
        if self.kind == TokenKind.indent:
            return "(" + str(self.value) + ")"
        elif self.kind == TokenKind.float_literal:
            return "(" + str(self.value) + ")"
        elif self.kind == TokenKind.int_literal:
            return "(" + str(self.value) + ")"
        elif self.kind == TokenKind.string_literal:
            return "(...)"
        elif self.kind == TokenKind.char_literal:
            return "(" + str(self.value) + ")"
        elif self.kind == TokenKind.bool_literal:
            return "(" + str(self.value) + ")"
        elif self.kind == TokenKind.none_literal:
            return ""
        elif self.kind == TokenKind.docstring:
            return "(...)"
        return ""

    def __eq__(self, other: object) -> bool:
        """
        title: Overload __eq__ operator.
        parameters:
          other: Other value participating in the operation.
        returns: Whether the values are equal.
        """
        tok_other = cast(Token, other)
        return (self.kind, self.value) == (tok_other.kind, tok_other.value)

    def __str__(self) -> str:
        """
        title: Display the token in a readable way.
        returns: String representation of this instance.
        """
        return f"{self.get_name()}{self.get_display_value()}"


class TokenList:
    """
    title: Class for handle a List of tokens.
    attributes:
      tokens: Tokens in source order.
      position: Position.
      cur_tok: Cur tok.
      ignore_indentation: Whether a parser scope ignores indentation markers.
    """

    tokens: list[Token]
    position: int = 0
    cur_tok: Token
    ignore_indentation: bool

    def __init__(self, tokens: list[Token]) -> None:
        """
        title: Instantiate a TokenList object.
        parameters:
          tokens: Tokens in source order.
        """
        self.tokens = tokens
        self.position = 0
        self.cur_tok: Token = Token(kind=TokenKind.not_initialized, value="")
        self.ignore_indentation = False

    def __iter__(self) -> TokenList:
        """
        title: Overload the iterator operation.
        returns: Iterator over the contained items.
        """
        self.position = 0
        return self

    def __next__(self) -> Token:
        """
        title: Overload the next method used by the iteration.
        returns: Next item from the iterator.
        """
        if self.position == len(self.tokens):
            raise StopIteration
        return self.get_token()

    def get_token(self) -> Token:
        """
        title: Get the next token.
        summary: Parser scopes may skip indentation markers without changing
          the stored tokens or their source locations.
        returns: The next token from standard input.
        """
        while (
            self.ignore_indentation
            and self.position < len(self.tokens)
            and self.tokens[self.position].kind == TokenKind.indent
        ):
            self.position += 1
        if self.position >= len(self.tokens):
            location = self.cur_tok.location
            return Token(TokenKind.eof, "", location)

        tok = self.tokens[self.position]
        self.position += 1
        return tok

    def get_next_token(self) -> Token:
        """
        title: Provide a simple token buffer.
        returns: The current token the parser is looking at. Reads another
          token from the lexer and updates cur_tok with its results.
        """
        self.cur_tok = self.get_token()
        return self.cur_tok


class LexerError(ArxError):
    """
    title: Custom exception for lexer errors.
    """

    def __init__(
        self,
        message: str,
        location: SourceLocation,
        code: str = "ARX-LEX-001",
    ) -> None:
        """
        title: Initialize LexerError.
        parameters:
          message: Diagnostic or output message.
          location: Source coordinates associated with the operation.
          code: Source code or diagnostic identifier.
        """
        super().__init__(
            f"{message} at line {location.line}, col {location.col}",
            code=code,
            location=location,
        )


class Lexer:
    """
    title: Lexer class for tokenizing known variables.
    attributes:
      lex_loc: Source location for lexer.
      last_char: Last char.
      initialized: Whether to use initialized.
      new_line: Whether to use new line.
      _keyword_map: Keyword map.
      _line_comment_delims: Line comment delims.
      _multi_char_ops: Multi char ops.
      _literal_keywords: Literal keywords.
      _keyword_token_map: Keyword token map.
      source_name: Physical source attributed to new tokens.
    """

    lex_loc: SourceLocation = SourceLocation(1, 0)
    last_char: str = ""
    initialized: bool = False
    new_line: bool = True
    _keyword_map: dict[str, TokenKind]

    # Manifest-driven shared tables.
    _line_comment_delims: tuple[str, ...] = _MANIFEST.line_comment_delimiters
    _multi_char_ops: set[str] = _MANIFEST.multi_char_operators
    _literal_keywords: dict[str, Any] = _MANIFEST.literal_keywords

    # Compiler-facing token mapping remains explicit.
    _keyword_token_map: dict[str, TokenKind] = {
        "fn": TokenKind.kw_function,
        "extern": TokenKind.kw_extern,
        "class": TokenKind.kw_class,
        "import": TokenKind.kw_import,
        "return": TokenKind.kw_return,
        "if": TokenKind.kw_if,
        "elif": TokenKind.kw_elif,
        "then": TokenKind.kw_then,
        "else": TokenKind.kw_else,
        "for": TokenKind.kw_for,
        "in": TokenKind.kw_in,
        "while": TokenKind.kw_while,
        "break": TokenKind.kw_break,
        "continue": TokenKind.kw_continue,
        "with": TokenKind.kw_with,
        "try": TokenKind.kw_try,
        "except": TokenKind.kw_except,
        "finally": TokenKind.kw_finally,
        "raise": TokenKind.kw_raise,
        "assert": TokenKind.kw_assert,
        "var": TokenKind.kw_var,
        "const": TokenKind.kw_const,
        "binary": TokenKind.binary_op,
        "unary": TokenKind.unary_op,
    }

    def __init__(self, *, source_name: str | None = None) -> None:
        """
        title: Initialize Lexer.
        parameters:
          source_name: Physical filename or resource name when available.
        """
        self.source_name: str | None = source_name
        self.lex_loc = SourceLocation(1, 0, source_name=self.source_name)
        self.last_char = ""
        self.initialized = False
        self.new_line = True
        self._keyword_map = copy.deepcopy(self._keyword_token_map)

    def clean(self) -> None:
        """
        title: Reset the Lexer attributes.
        """
        self.lex_loc = SourceLocation(1, 0, source_name=self.source_name)
        self.last_char = ""
        self.initialized = False
        self.new_line = True

    def get_token(self) -> Token:
        """
        title: Get the next token.
        summary: Skip blank and comment-only lines before emitting indentation.
          Trailing whitespace or comments produce only EOF, not indentation.
          Numeric literals retain exact values and source spelling, including
          digit separators; malformed exponents and separators fail before
          parsing.
        returns: The next token from standard input.
        """
        buffer_was_replaced = (
            self.last_char == EOF
            and ArxIO.buffer.position == 0
            and bool(ArxIO.buffer.buffer)
        )
        if not self.initialized or buffer_was_replaced:
            if buffer_was_replaced:
                self.lex_loc = SourceLocation(
                    1, 0, source_name=self.source_name
                )
            self.new_line = True
            self.last_char = self.advance()
            self.initialized = True

        indent = 0
        while True:
            while self.last_char.isspace():
                if self.last_char == "\t":
                    raise LexerError(
                        "Tab characters are not allowed in Arx source",
                        self.lex_loc,
                        code="ARX-LEX-INDENT-001",
                    )
                if self.last_char == "\n":
                    self.new_line = True
                    indent = 0
                elif self.new_line:
                    indent += 1

                self.last_char = self.advance()

            if self.last_char not in self._line_comment_delims:
                break
            while self.last_char not in (EOF, "\n", "\r"):
                self.last_char = self.advance()

        if indent and self.last_char != EOF:
            token = Token(
                kind=TokenKind.indent,
                value=indent,
                location=self.lex_loc,
            )
            self.new_line = False
            return token

        self.new_line = False
        token_location = copy.deepcopy(self.lex_loc)

        if self.last_char.isalpha() or self.last_char == "_":
            identifier = self.last_char
            self.last_char = self.advance()

            while self.last_char.isalnum() or self.last_char == "_":
                identifier += self.last_char
                self.last_char = self.advance()

            if identifier in WORD_OPERATORS:
                return Token(
                    kind=TokenKind.operator,
                    value=identifier,
                    location=token_location,
                )

            if identifier in self._literal_keywords:
                value = self._literal_keywords[identifier]
                if isinstance(value, bool):
                    return Token(
                        kind=TokenKind.bool_literal,
                        value=value,
                        location=token_location,
                    )
                return Token(
                    kind=TokenKind.none_literal,
                    value=value,
                    location=token_location,
                )

            if identifier in self._keyword_map:
                return Token(
                    kind=self._keyword_map[identifier],
                    value=identifier,
                    location=token_location,
                )

            return Token(
                kind=TokenKind.identifier,
                value=identifier,
                location=token_location,
            )

        if self.last_char.isdigit() or self.last_char == ".":
            num_str = ""
            dot_count = 0
            has_exponent = False

            if self.last_char == ".":
                next_char = self.advance()
                if not next_char.isdigit():
                    self.last_char = next_char
                    return Token(
                        kind=TokenKind.operator,
                        value=".",
                        location=token_location,
                    )
                num_str = "."
                dot_count = 1
                self.last_char = next_char

            while self.last_char.isdigit() or self.last_char in {
                ".",
                "_",
                "e",
                "E",
            }:
                if self.last_char == ".":
                    if has_exponent:
                        raise LexerError(
                            "Invalid number exponent: decimal points are "
                            "not allowed",
                            token_location,
                            code="ARX-LEX-NUMBER-EXPONENT-001",
                        )
                    dot_count += 1
                    if dot_count > 1:
                        raise LexerError(
                            "Invalid number format: multiple decimal points",
                            self.lex_loc,
                        )
                elif self.last_char in {"e", "E"}:
                    if has_exponent:
                        raise LexerError(
                            "Invalid number exponent: multiple markers",
                            token_location,
                            code="ARX-LEX-NUMBER-EXPONENT-001",
                        )
                    has_exponent = True
                    num_str += self.last_char
                    self.last_char = self.advance()
                    if self.last_char in {"+", "-"}:
                        num_str += self.last_char
                        self.last_char = self.advance()
                    if not self.last_char.isdigit():
                        raise LexerError(
                            "Invalid number exponent: expected at least "
                            "one digit",
                            token_location,
                            code="ARX-LEX-NUMBER-EXPONENT-001",
                        )
                elif self.last_char == "_":
                    follows_digit = num_str[-1].isdigit()
                    num_str += self.last_char
                    self.last_char = self.advance()
                    if not follows_digit or not self.last_char.isdigit():
                        raise LexerError(
                            "Invalid number separator: '_' must be between "
                            "two digits",
                            token_location,
                            code="ARX-LEX-NUMBER-SEPARATOR-001",
                        )
                num_str += self.last_char
                if len(num_str) > MAX_NUMERIC_LITERAL_CHARS:
                    raise LexerError(
                        "Numeric literal exceeds the maximum length of "
                        f"{MAX_NUMERIC_LITERAL_CHARS} characters",
                        token_location,
                        code="ARX-LEX-NUMBER-SIZE-001",
                    )
                self.last_char = self.advance()

            if dot_count == 0 and not has_exponent:
                return Token(
                    kind=TokenKind.int_literal,
                    value=int(num_str),
                    source_text=num_str,
                    location=token_location,
                )

            try:
                exact = Decimal(num_str)
            except InvalidOperation as error:
                raise LexerError(
                    "Invalid number exponent: outside the supported "
                    "decimal range",
                    token_location,
                    code="ARX-LEX-NUMBER-EXPONENT-001",
                ) from error
            if not exact.is_finite():
                raise LexerError(
                    "Invalid number exponent: outside the supported "
                    "decimal range",
                    token_location,
                    code="ARX-LEX-NUMBER-EXPONENT-001",
                )
            return Token(
                kind=TokenKind.float_literal,
                value=exact,
                source_text=num_str,
                location=token_location,
            )

        if self.last_char in ('"', "'"):
            return self._parse_quoted_literal()

        if self.last_char == "`":
            return self._parse_docstring()

        if self.last_char in {op[0] for op in self._multi_char_ops}:
            return self._parse_operator()

        if self.last_char:
            this_char = self.last_char
            self.last_char = self.advance()
            return Token(
                kind=TokenKind.operator,
                value=this_char,
                location=token_location,
            )

        return Token(kind=TokenKind.eof, value="", location=self.lex_loc)

    def _parse_docstring(self) -> Token:
        """
        title: Parse docstrings delimited by triple backticks.
        returns: Parsed docstrings delimited by triple backticks.
        """
        doc_loc = copy.deepcopy(self.lex_loc)

        self.last_char = self.advance()
        if self.last_char != "`":
            raise LexerError(
                "Invalid docstring delimiter. Expected ```", doc_loc
            )

        self.last_char = self.advance()
        if self.last_char != "`":
            raise LexerError(
                "Invalid docstring delimiter. Expected ```", doc_loc
            )

        self.last_char = self.advance()
        content = ""

        while True:
            if self.last_char == EOF:
                raise LexerError("Unterminated docstring block", doc_loc)

            if self.last_char != "`":
                content += self.last_char
                self.last_char = self.advance()
                continue

            self.last_char = self.advance()
            if self.last_char != "`":
                content += "`"
                continue

            self.last_char = self.advance()
            if self.last_char != "`":
                content += "``"
                continue

            self.last_char = self.advance()
            return Token(
                kind=TokenKind.docstring,
                value=content,
                location=doc_loc,
            )

    def _parse_quoted_literal(self) -> Token:
        """
        title: Parse quoted string or character literals.
        returns: Parsed quoted string or character literals.
        """
        literal_loc = copy.deepcopy(self.lex_loc)
        quote = self.last_char
        self.last_char = self.advance()
        content = ""

        while self.last_char not in (quote, EOF, "\n", "\r"):
            if self.last_char == "\\":
                self.last_char = self.advance()
                escapes = {
                    "n": "\n",
                    "t": "\t",
                    "r": "\r",
                    "\\": "\\",
                    "'": "'",
                    '"': '"',
                }
                content += escapes.get(self.last_char, self.last_char)
                self.last_char = self.advance()
                continue

            content += self.last_char
            self.last_char = self.advance()

        if self.last_char != quote:
            raise LexerError("Unterminated quoted literal", literal_loc)

        literal_loc.end_line = self.lex_loc.line
        literal_loc.end_col = self.lex_loc.col + 1
        self.last_char = self.advance()

        if quote == "'":
            if len(content) != 1:
                raise LexerError(
                    "Character literals must contain exactly one character",
                    literal_loc,
                )
            return Token(
                kind=TokenKind.char_literal,
                value=content,
                location=literal_loc,
            )

        return Token(
            kind=TokenKind.string_literal,
            value=content,
            location=literal_loc,
        )

    def advance(self) -> str:
        """
        title: Advance the token from the buffer.
        returns: TokenKind in integer form.
        """
        last_char = ArxIO.get_char()
        if last_char in ("\n", "\r"):
            self.lex_loc.line += 1
            self.lex_loc.col = 0
        else:
            self.lex_loc.col += 1
        return last_char

    def lex(self) -> TokenList:
        """
        title: Create a list of tokens from input source.
        returns: Created a list of tokens from input source.
        """
        self.clean()
        cur_tok = Token(kind=TokenKind.not_initialized, value="")
        tokens: list[Token] = []
        nesting_depth = 0

        while cur_tok.kind != TokenKind.eof:
            cur_tok = self.get_token()
            if cur_tok.kind == TokenKind.operator:
                if cur_tok.value in {"(", "[", "{"}:
                    nesting_depth += 1
                    if nesting_depth > MAX_NESTING_DEPTH:
                        raise LexerError(
                            "Source nesting exceeds the maximum depth of "
                            f"{MAX_NESTING_DEPTH}",
                            cur_tok.location,
                            code="ARX-LEX-NESTING-001",
                        )
                elif cur_tok.value in {")", "]", "}"}:
                    nesting_depth = max(0, nesting_depth - 1)
            if (
                cur_tok.kind != TokenKind.eof
                and len(tokens) >= MAX_TOKEN_COUNT
            ):
                raise LexerError(
                    "Source exceeds the maximum token count of "
                    f"{MAX_TOKEN_COUNT}",
                    cur_tok.location,
                    code="ARX-LEX-TOKEN-LIMIT-001",
                )
            tokens.append(cur_tok)

        return TokenList(tokens)

    def _parse_operator(self) -> Token:
        """
        title: Parse multi-character operators.
        returns: Parsed multi-character operators.
        """
        location = copy.deepcopy(self.lex_loc)
        op = self.last_char
        self.last_char = self.advance()

        if op + self.last_char in self._multi_char_ops:
            full_op = op + self.last_char
            self.last_char = self.advance()
            return Token(
                kind=TokenKind.operator,
                value=full_op,
                location=location,
            )

        return Token(kind=TokenKind.operator, value=op, location=location)
