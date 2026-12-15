"""
title: Pre-acceptance probes for ArxEP-0002.
summary: Only the native fixtures use the shipping grammar. The fragment
  recognizer consumes real lexer tokens without changing the parser.
"""

import shutil

from pathlib import Path

import pytest

from arx.io import ArxIO
from arx.lexer import Lexer, Token, TokenKind
from arxpy import ArtifactKind, CompileError, Compiler
from llvmlite import binding as llvm

FIXTURES = Path(__file__).parents[1] / "fixtures" / "arxep_0002"


@pytest.mark.parametrize("case", ["ownership", "forwarding", "registry"])
def test_native_contract(case: str, tmp_path: Path) -> None:
    """
    title: Verify generated LLVM and run the native caller with assertions.
    parameters:
      case: Experimental source stem.
      tmp_path: Directory for the linked program.
    """
    source = FIXTURES / f"{case}.x"
    compiler = Compiler()
    checked = compiler.check(compiler.parse_file(source))
    artifact = compiler.compile(checked, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    if shutil.which("clang") is None:
        pytest.skip("native contract tests require clang")
    program = compiler.compile(checked, output=tmp_path / case)
    result = compiler.run(program, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("  alias: Window[i32, 2] = wide\n  alias.fill = 9", "cannot assign"),
        ("  wide.same(narrow)", ".same' expects"),
        ("  preserve<SmallInt>(member)", "does not satisfy bound 'SmallInt'"),
    ],
)
def test_static_mismatch(body: str, message: str) -> None:
    """
    title: Reject mismatches while the complete type evidence is known.
    parameters:
      body: Invalid use of a declaration from the ownership fixture.
      message: Distinguishing part of the semantic diagnostic.
    """
    source = (FIXTURES / "ownership.x").read_text(encoding="utf-8")
    caller = """

fn mismatch(
  wide: Window[i32, 4], narrow: Window[i32, 2], member: SmallInt
) -> none:
"""
    compiler = Compiler()
    parsed = compiler.parse_string(source + caller + body + "\n")
    with pytest.raises(CompileError) as error:
        compiler.check(parsed)
    assert any(
        item.code == "S010" and message in item.message
        for item in error.value.diagnostics
    )


def recognize(source: str, position: str) -> str:
    """
    title: Distinguish the ambiguous fragments without consulting symbols.
    parameters:
      source: One fragment with simple value operands.
      position: Header, annotation or expression grammar position.
    returns: The outer production after consuming the complete fragment.
    """
    ArxIO.string_to_buffer(source)
    stream = Lexer().lex()
    stream.ignore_indentation = True
    tokens = iter(stream)
    current = next(tokens)

    def take(expected: str | TokenKind) -> Token:
        """
        title: Consume a spelling or token kind and retain its source location.
        parameters:
          expected: Required spelling or kind.
        returns: Consumed token.
        """
        nonlocal current
        if expected not in (current.value, current.kind):
            raise ValueError(f"expected {expected} at {current.location.col}")
        token = current
        current = next(tokens)
        return token

    def item() -> None:
        """
        title: Read one nested type including ordinary brackets and unions.
        """
        if current.value == "[":
            group("inputs")
        elif current.kind == TokenKind.int_literal:
            take(TokenKind.int_literal)
        else:
            take(TokenKind.identifier)
            if current.value == "!":
                raise ValueError(f"redundant marker at {current.location.col}")
            if current.value == "[":
                group("arguments")
        if current.value == "|":
            take("|")
            item()

    def group(role: str) -> None:
        """
        title: Parse the small fixed-slot and optional-label grammar.
        parameters:
          role: Syntactic owner of this bracket pair.
        """
        start = take("[").location
        while True:
            if role == "header":
                take(TokenKind.identifier)
                if current.value == ":":
                    take(":")
                    take("Literal")
                    take("[")
                    take(TokenKind.identifier)
                    take("]")
            else:
                item()
                if role == "inputs" and current.value == ":":
                    take(":")
                    item()
                    if current.value == "=":
                        take("=")
                        for _ in range(3):
                            take(".")
            if role == "anonymous" or current.value != ",":
                break
            take(",")
        if current.kind == TokenKind.eof:
            raise ValueError(f"unclosed bracket at {start.line},{start.col}")
        take("]")

    def context(role: str) -> None:
        """
        title: Check adjacency before opening an outer type context.
        parameters:
          role: Grammar for the contents.
        """
        marker = take("!").location
        start = current.location
        if start.line != marker.line or start.col != marker.col + 1:
            raise ValueError(f"split opener at {marker.col}")
        group(role)

    if position == "expression" and current.value == "!":
        take("!")
        take("[")
        take(TokenKind.bool_literal)
        while current.value == ",":
            take(",")
            take(TokenKind.bool_literal)
        take("]")
        take("[")
        take(TokenKind.identifier)
        take("]")
        result = "negation"
    elif position == "annotation" and current.value == "!":
        context("anonymous")
        result = "union"
    else:
        take(TokenKind.identifier)
        if position == "header":
            context("header")
            result = "declaration"
        elif position == "annotation":
            if current.value == "[":
                raise ValueError(f"missing marker at {current.location.col}")
            context("arguments")
            result = "application"
        else:
            if current.value == "!":
                context("arguments")
                result = "specialized call"
            elif current.value == "[":
                take("[")
                take(TokenKind.identifier)
                take("]")
                result = "indexed call"
            else:
                take("<")
                take(TokenKind.identifier)
                take(">")
                result = "comparison"
            take("(")
            take(
                TokenKind.int_literal
                if current.kind == TokenKind.int_literal
                else TokenKind.identifier
            )
            take(")")
    if current.kind != TokenKind.eof:
        raise ValueError("trailing input")
    return result


@pytest.mark.parametrize(
    ("position", "source", "production"),
    [
        ("header", "Window![T, N: Literal[i64]]", "declaration"),
        ("annotation", "![list[i16] | list[i32]]", "union"),
        ("annotation", "Window![i32, 4]", "application"),
        (
            "annotation",
            "list![\n  callable[[str, limit: i32 = ...], i32]\n]",
            "application",
        ),
        ("expression", "Box![i32](7)", "specialized call"),
        ("expression", "Box[Key](x)", "indexed call"),
        ("expression", "![true, false][j]", "negation"),
        ("expression", "a<b>(c)", "comparison"),
        ("expression", "a < b > (c)", "comparison"),
    ],
)
def test_type_context(position: str, source: str, production: str) -> None:
    """
    title: Choose by source placement and adjacency alone.
    parameters:
      position: Grammar position.
      source: Complete fragment.
      production: Expected parse.
    """
    assert recognize(source, position) == production


@pytest.mark.parametrize(
    ("position", "source", "message"),
    [
        ("expression", "Box! [i32](7)", "split opener at 4"),
        ("expression", "Box!\n[i32](7)", "split opener at 4"),
        ("expression", "Box!# gap\n[i32](7)", "split opener at 4"),
        ("expression", "Box![i32]", "expected ( at 10"),
        ("annotation", "list![callable![i32]]", "redundant marker at 15"),
        ("annotation", "list[i32]", "missing marker at 5"),
        ("annotation", "list![list[i32]", "unclosed bracket at 1,6"),
        ("annotation", "![i16, i32]", "expected ] at 6"),
        (
            "annotation",
            "callable![[str, limit: i32 = 5], i32]",
            "expected . at 30",
        ),
    ],
)
def test_invalid_context(position: str, source: str, message: str) -> None:
    """
    title: Reject malformed contexts at the responsible token.
    parameters:
      position: Grammar position.
      source: Rejected fragment.
      message: Expected failure and location.
    """
    with pytest.raises(ValueError) as error:
        recognize(source, position)
    assert str(error.value) == message
