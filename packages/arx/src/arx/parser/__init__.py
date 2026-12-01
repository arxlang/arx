"""
title: parser module gather all functions and classes for parsing.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from types import MappingProxyType

import astx

from irx.typecheck import typechecked
from public import private

from arx.exceptions import ParserException
from arx.io import ArxBuffer
from arx.lexer import Lexer, TokenList
from arx.parser.control_flow import ControlFlowParserMixin
from arx.parser.core import ParserCore
from arx.parser.declarations import DeclarationParserMixin
from arx.parser.exceptions import ExceptionParserMixin
from arx.parser.expressions import ExpressionParserMixin
from arx.parser.imports import ImportParserMixin
from arx.parser.state import (
    INDENT_SIZE,
    TYPE_PRELUDE_MODULE,
    ParsedAnnotation,
    ParsedDeclarationPrefixes,
    TypeConstructor,
)
from arx.parser.types import TypeParserMixin
from arx.tensor import TensorBinding


class Parser(
    ExceptionParserMixin,
    ImportParserMixin,
    DeclarationParserMixin,
    ExpressionParserMixin,
    ControlFlowParserMixin,
    TypeParserMixin,
    ParserCore,
):
    """
    title: Parser class.
    attributes:
      bin_op_precedence: Bin op precedence.
      indent_level: Indent level.
      known_class_names: Known class names.
      imported_type_names: Imported type names.
      weak_type_names: Local spellings of the memory type constructor.
      namespace_roots: Namespace roots.
      builtin_type_bindings: Builtin type bindings.
      tensor_scopes: Tensor scopes.
      return_type_scopes: Return type scopes.
      template_type_scopes: Template type scopes.
      type_aliases: Type aliases.
      value_scopes: Value scopes.
      tokens: Tokens in source order.
    """

    bin_op_precedence: dict[str, int] = {}
    indent_level: int = 0
    known_class_names: set[str]
    imported_type_names: set[str]
    weak_type_names: set[str]
    namespace_roots: set[str]
    builtin_type_bindings: dict[str, astx.DataType]
    tensor_scopes: list[dict[str, TensorBinding | None]]
    return_type_scopes: list[astx.DataType]
    template_type_scopes: list[dict[str, astx.DataType]]
    type_aliases: dict[str, astx.DataType]
    value_scopes: list[set[str]]
    tokens: TokenList

    @typechecked
    def parse(
        self,
        tokens: TokenList,
        module_name: str = "main",
        *,
        builtin_types: dict[str, astx.DataType] | None = None,
        declare_type_constructors: bool = False,
    ) -> astx.Module:
        """
        title: Parse tokens and attach the active token location
          to failures.
        parameters:
          tokens: Tokens in source order.
          module_name: Module name to resolve.
          builtin_types: Types of builtin.
          declare_type_constructors: Parse the bundled type prelude.
        returns: Parsed tokens and attach the active token location
          to failures.
        """
        try:
            return super().parse(
                tokens,
                module_name,
                builtin_types=builtin_types,
                declare_type_constructors=declare_type_constructors,
            )
        except RecursionError:
            raise ParserException(
                "Source nesting exceeds the parser recursion limit",
                self.tokens.cur_tok.location,
                code="ARX-PARSE-DEPTH-001",
            ) from None
        except ParserException as err:
            raise err.attach_location(self.tokens.cur_tok.location) from None


@private
@cache
@typechecked
def load_type_prelude() -> Mapping[str, TypeConstructor]:
    """
    title: Read the packaged type constructors once per compiler process.
    returns: A read-only mapping from source names to compiler primitives.
    """
    directory, _, name = TYPE_PRELUDE_MODULE.rpartition(".")
    source = files("arx").joinpath(*directory.split("."), f"{name}.x")
    buffer = ArxBuffer()
    buffer.write(source.read_text(encoding="utf-8"))
    parser = Parser()
    parser.parse(
        Lexer(buffer=buffer).lex(),
        TYPE_PRELUDE_MODULE,
        declare_type_constructors=True,
    )
    return MappingProxyType(parser.type_constructors)


__all__ = [
    "INDENT_SIZE",
    "ParsedAnnotation",
    "ParsedDeclarationPrefixes",
    "Parser",
]
