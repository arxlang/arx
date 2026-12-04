"""
title: Shared parser core.
summary: Hold parser state, scope bookkeeping, token helpers, and module-level
  orchestration for the concern-grouped parser mixins.
"""

from __future__ import annotations

import copy

from typing import cast

import astx

from irx.typecheck import typechecked
from public import private

from arx.dataframe import DataFrameBinding
from arx.docstrings import validate_docstring
from arx.exceptions import ParserException
from arx.lexer import Token, TokenKind, TokenList
from arx.parser.base import ParserMixinBase
from arx.parser.state import ModuleHeaders, SourceKind
from arx.tensor import TensorBinding


class ParserCore(ParserMixinBase):
    """
    title: Shared parser state and orchestration.
    attributes:
      bin_op_precedence: Bin op precedence.
      indent_level: Indent level.
      list_scopes: List scopes.
      known_class_names: Known class names.
      imported_type_names: Imported type names.
      weak_type_names: Local spellings of the memory type constructor.
      namespace_roots: Namespace roots.
      builtin_type_bindings: Builtin type bindings.
      tensor_scopes: Tensor scopes.
      dataframe_scopes: Dataframe scopes.
      return_type_scopes: Return type scopes.
      template_type_scopes: Template type scopes.
      type_aliases: Type aliases.
      value_scopes: Value scopes.
      tokens: Tokens in source order.
      headers: Shared annotation declarations for a paired module.
      forward_aliases: Alias names visible before their definitions.
    """

    bin_op_precedence: dict[str, int] = {}
    indent_level: int = 0
    list_scopes: list[set[str]]
    known_class_names: set[str]
    imported_type_names: set[str]
    weak_type_names: set[str]
    namespace_roots: set[str]
    builtin_type_bindings: dict[str, astx.DataType]
    tensor_scopes: list[dict[str, TensorBinding | None]]
    dataframe_scopes: list[dict[str, DataFrameBinding | None]]
    return_type_scopes: list[astx.DataType]
    template_type_scopes: list[dict[str, astx.DataType]]
    type_aliases: dict[str, astx.DataType]
    value_scopes: list[set[str]]
    tokens: TokenList

    def __init__(
        self,
        tokens: TokenList = TokenList([]),
        *,
        headers: ModuleHeaders | None = None,
    ) -> None:
        """
        title: Instantiate the Parser object.
        parameters:
          tokens: Tokens in source order.
          headers: Declarations shared by the physical sources.
        """
        self.headers: ModuleHeaders | None = headers
        self.bin_op_precedence = {
            "=": 2,
            "or": 5,
            "and": 6,
            "==": 10,
            "!=": 10,
            "in": 10,
            "not in": 10,
            "<": 10,
            ">": 10,
            "<=": 10,
            ">=": 10,
            "|": 14,
            "^": 15,
            "&": 16,
            "<<": 17,
            ">>": 17,
            "+": 20,
            "-": 20,
            "*": 40,
            "/": 40,
            "%": 40,
        }
        self.indent_level = 0
        self.list_scopes = [set()]
        self.known_class_names = set()
        self.imported_type_names = set()
        self.weak_type_names = set()
        self.namespace_roots = set()
        self.builtin_type_bindings = {}
        self.tensor_scopes = [{}]
        self.dataframe_scopes = [{}]
        self.return_type_scopes = []
        self.template_type_scopes = []
        self.type_aliases = {}
        self.forward_aliases: set[str] = set()
        self.value_scopes = [set()]
        self.tokens = tokens

    def clean(self) -> None:
        """
        title: Reset the Parser static variables.
        """
        self.indent_level = 0
        self.list_scopes = [set()]
        self.known_class_names = set()
        self.forward_aliases.clear()
        self.imported_type_names = set()
        self.weak_type_names = set()
        self.namespace_roots = set()
        self.builtin_type_bindings = {}
        self.tensor_scopes = [{}]
        self.dataframe_scopes = [{}]
        self.return_type_scopes = []
        self.template_type_scopes = []
        self.type_aliases = {}
        self.value_scopes = [set()]
        self.tokens = TokenList([])

    def parse(
        self,
        tokens: TokenList,
        module_name: str = "main",
        *,
        builtin_types: dict[str, astx.DataType] | None = None,
        source_kind: SourceKind = SourceKind.IMPLEMENTATION,
    ) -> astx.Module:
        """
        title: Parse the input code.
        parameters:
          tokens: Tokens in source order.
          module_name: Module name to resolve.
          builtin_types: Types of builtin.
          source_kind: Grammar of the physical source.
        returns: Parsed the input code.
        """
        self.clean()
        self.builtin_type_bindings = dict(builtin_types or {})
        if "WeakClass" in self.builtin_type_bindings:
            self.weak_type_names.add("weak")
        if self.headers is None:
            self.known_class_names = self._collect_class_names(tokens)
        else:
            self.apply_module_headers(self.headers)
        self.tokens = tokens

        tree: astx.Module = astx.Module(module_name)
        self.tokens.get_next_token()

        if self.tokens.cur_tok.kind == TokenKind.not_initialized:
            self.tokens.get_next_token()

        interface = source_kind is SourceKind.INTERFACE
        if interface and self.tokens.cur_tok.kind != TokenKind.docstring:
            raise ParserException(
                "An interface requires a module docstring at line 1"
            )
        aliases: list[astx.TypeAliasDecl] = []
        allow_module_docstring = True
        while True:
            if self.tokens.cur_tok.kind == TokenKind.eof:
                break
            if self.tokens.cur_tok.kind == TokenKind.docstring:
                if (
                    allow_module_docstring
                    and self.tokens.cur_tok.location.line == 1
                    and self.tokens.cur_tok.location.col == 1
                ):
                    try:
                        validate_docstring(self.tokens.cur_tok.value)
                    except ValueError as err:
                        raise ParserException(
                            f"Invalid module docstring: {err}",
                            code="ARX-PARSE-DOCSTRING-001",
                        ) from err
                    self.tokens.get_next_token()
                    allow_module_docstring = False
                    continue
                raise ParserException(
                    "Module docstrings are only allowed as the first "
                    "statement starting at line 1, column 1.",
                    code="ARX-PARSE-DOCSTRING-001",
                )

            if (
                interface
                and self.tokens.cur_tok.kind
                not in (
                    TokenKind.kw_import,
                    TokenKind.kw_function,
                )
                and not self.is_type_alias_decl_start()
            ):
                raise ParserException(
                    "Interfaces accept imports, type aliases, annotation "
                    "contracts and bodyless functions"
                )
            if self._is_operator(";"):
                self.tokens.get_next_token()
                allow_module_docstring = False
                continue

            if self._is_operator("@"):
                prefixes = self.parse_declaration_prefixes()
                if prefixes.decorators:
                    if (
                        self.tokens.cur_tok.kind != TokenKind.kw_function
                        or prefixes.contract is not None
                        or prefixes.template_params
                    ):
                        raise ParserException(
                            "decorators require an ordinary "
                            "top-level function",
                            prefixes.loc,
                        )
                    function = self.parse_function()
                    function.decorators = prefixes.decorators
                    tree.nodes.append(function)
                    allow_module_docstring = False
                    continue
                if self.tokens.cur_tok.kind == TokenKind.kw_class:
                    if prefixes.template_params:
                        raise ParserException(
                            "template parameter blocks are only allowed "
                            "before functions or methods"
                        )
                    tree.nodes.append(self.parse_class_decl(prefixes.contract))
                    allow_module_docstring = False
                    continue

                if prefixes.contract is not None:
                    raise ParserException(
                        "annotation must be followed by a declaration"
                    )
                if prefixes.template_params:
                    if self.tokens.cur_tok.kind == TokenKind.kw_extern:
                        tree.nodes.append(
                            self.parse_extern(prefixes.template_params)
                        )
                        allow_module_docstring = False
                        continue
                    if self.tokens.cur_tok.kind != TokenKind.kw_function:
                        raise ParserException(
                            "template parameter blocks are only allowed "
                            "before functions or methods"
                        )
                    tree.nodes.append(
                        self.parse_function(prefixes.template_params)
                    )
                    allow_module_docstring = False
                    continue

                raise ParserException(
                    "annotation must be followed by a declaration"
                )

            if self.tokens.cur_tok.kind == TokenKind.kw_import:
                if (
                    self.headers is None
                    or id(self.tokens.cur_tok) not in self.headers.imports
                ):
                    import_node = self.parse_import_stmt()
                else:
                    import_node, position = self.headers.imports[
                        id(self.tokens.cur_tok)
                    ]
                    self.tokens.position = position
                    self.tokens.get_next_token()
                tree.nodes.append(import_node)
                self.record_import_names(import_node)
                allow_module_docstring = False
                continue

            if self.is_type_alias_decl_start():
                if self._peek_token(1).value == "[":
                    tree.nodes.append(self.parse_annotation_contract())
                    allow_module_docstring = False
                    continue
                if self.headers is None:
                    token = self._peek_token()
                    self.parse_type_alias_decl()
                    name = str(token.value)
                    aliases.append(
                        astx.TypeAliasDecl(
                            name, self.type_aliases[name], loc=token.location
                        )
                    )
                else:
                    alias_end = self.headers.alias_ends.get(
                        id(self.tokens.cur_tok)
                    )
                    if alias_end is None:
                        raise ParserException(
                            "Type aliases must begin at module scope"
                        )
                    self.tokens.position = alias_end
                    self.tokens.get_next_token()
                allow_module_docstring = False
                continue

            if self.tokens.cur_tok.kind == TokenKind.kw_function:
                tree.nodes.append(
                    self.parse_interface_function()
                    if interface
                    else self.parse_function()
                )
                allow_module_docstring = False
                continue

            if self.tokens.cur_tok.kind == TokenKind.kw_extern:
                tree.nodes.append(self.parse_extern())
                allow_module_docstring = False
                continue

            if self.is_declaration_start():
                tree.nodes.append(self.parse_named_declaration())
                allow_module_docstring = False
                continue

            if self.tokens.cur_tok.kind == TokenKind.kw_class:
                tree.nodes.append(self.parse_class_decl())
                allow_module_docstring = False
                continue

            tree.nodes.append(self.parse_statement())
            allow_module_docstring = False

        tree.type_aliases = tuple(aliases)
        return tree

    @private
    @typechecked
    def apply_module_headers(self, headers: ModuleHeaders) -> None:
        """
        title: Use one annotation environment for all parts of the module.
        parameters:
          headers: Declarations shared by the physical sources.
        """
        self.known_class_names.update(headers.classes)
        self.type_aliases.update(headers.aliases)
        for node, _ in headers.imports.values():
            self.record_import_names(node)

    @private
    @typechecked
    def record_import_names(
        self, import_node: astx.ImportStmt | astx.ImportFromStmt
    ) -> None:
        """
        title: Register imported namespaces and type spellings.
        parameters:
          import_node: Parsed import declaration.
        """
        for alias in import_node.names:
            local = alias.asname or alias.name.split(".")[0]
            if isinstance(import_node, astx.ImportFromStmt):
                self.imported_type_names.add(local)
                if (
                    import_node.module == "stdlib.memory"
                    and import_node.level == 0
                    and alias.name == "weak"
                ):
                    self.weak_type_names.add(local)
            self.namespace_roots.add(local)
            if isinstance(import_node, astx.ImportStmt):
                self.namespace_roots.add(alias.asname or alias.name)

    def match_clause(self, kind: TokenKind, indentation: int) -> bool:
        """
        title: Consume line markers only when a same-level clause follows.
        parameters:
          kind: Kind of value or operation.
          indentation: Indentation.
        returns: 'Result of this operation: consume line markers only when
          a same-level clause follows.'
        """
        token = self.tokens.cur_tok
        position = self.tokens.position
        while token.kind == TokenKind.indent:
            if token.value != indentation:
                return False
            if position >= len(self.tokens.tokens):
                return False
            token = self.tokens.tokens[position]
            position += 1
        if token.location.col != indentation + 1 or token.kind != kind:
            return False
        while self.tokens.cur_tok.kind == TokenKind.indent:
            self.tokens.get_next_token()
        return True

    def _push_value_scope(
        self,
        declared_names: tuple[str, ...] = (),
        declared_lists: tuple[str, ...] = (),
        declared_tensors: dict[str, TensorBinding | None] | None = None,
        declared_dataframes: (
            dict[str, DataFrameBinding | None] | None
        ) = None,
    ) -> None:
        """
        title: Push one visible-name scope for expression disambiguation.
        parameters:
          declared_names: Declared names.
          declared_lists: Declared lists.
          declared_tensors: Declared tensors.
          declared_dataframes: Declared dataframes.
        """
        self.value_scopes.append(set(declared_names))
        self.list_scopes.append(set(declared_lists))
        self.tensor_scopes.append(dict(declared_tensors or {}))
        self.dataframe_scopes.append(dict(declared_dataframes or {}))

    def _pop_value_scope(self) -> None:
        """
        title: Pop the most recent visible-name scope.
        """
        self.value_scopes.pop()
        self.list_scopes.pop()
        self.tensor_scopes.pop()
        self.dataframe_scopes.pop()

    def _declare_value_name(self, name: str) -> None:
        """
        title: Record one visible value name in the current scope.
        parameters:
          name: Name identifying the declaration or operation.
        """
        self.value_scopes[-1].add(name)

    def _name_is_shadowed(self, name: str) -> bool:
        """
        title: Return whether a visible value binding shadows a class name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: Whether a visible value binding shadows a class name.
        """
        for value_scope in reversed(self.value_scopes):
            if name in value_scope:
                return True
        return False

    def _declare_tensor_name(
        self,
        name: str,
        binding: TensorBinding | None,
    ) -> None:
        """
        title: Record one visible tensor binding in the current scope.
        parameters:
          name: Name identifying the declaration or operation.
          binding: Resolved binding for the operation.
        """
        self.tensor_scopes[-1][name] = binding

    def _is_tensor_name(self, name: str) -> bool:
        """
        title: Return whether one visible name is declared as a tensor.
        parameters:
          name: Name identifying the declaration or operation.
        returns: Whether one visible name is declared as a tensor.
        """
        for value_scope, tensor_scope in zip(
            reversed(self.value_scopes),
            reversed(self.tensor_scopes),
            strict=True,
        ):
            if name in tensor_scope:
                return True
            if name in value_scope:
                return False
        return False

    def _declare_dataframe_name(
        self,
        name: str,
        binding: DataFrameBinding | None,
    ) -> None:
        """
        title: Record one visible DataFrame binding in the current scope.
        parameters:
          name: Name identifying the declaration or operation.
          binding: Resolved binding for the operation.
        """
        self.dataframe_scopes[-1][name] = binding

    def _is_dataframe_name(self, name: str) -> bool:
        """
        title: Return whether one visible name is declared as a DataFrame.
        parameters:
          name: Name identifying the declaration or operation.
        returns: Whether one visible name is declared as a DataFrame.
        """
        for value_scope, dataframe_scope in zip(
            reversed(self.value_scopes),
            reversed(self.dataframe_scopes),
            strict=True,
        ):
            if name in dataframe_scope:
                return True
            if name in value_scope:
                return False
        return False

    def _declare_list_name(self, name: str) -> None:
        """
        title: Record one visible list binding in the current scope.
        parameters:
          name: Name identifying the declaration or operation.
        """
        self.list_scopes[-1].add(name)

    def _is_list_name(self, name: str) -> bool:
        """
        title: Return whether one visible name is declared as a list.
        parameters:
          name: Name identifying the declaration or operation.
        returns: Whether one visible name is declared as a list.
        """
        for value_scope, list_scope in zip(
            reversed(self.value_scopes),
            reversed(self.list_scopes),
            strict=True,
        ):
            if name in list_scope:
                return True
            if name in value_scope:
                return False
        return False

    def _lookup_tensor_binding(self, name: str) -> TensorBinding | None:
        """
        title: Return one visible tensor binding by name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: One visible tensor binding by name.
        """
        for value_scope, tensor_scope in zip(
            reversed(self.value_scopes),
            reversed(self.tensor_scopes),
            strict=True,
        ):
            if name in tensor_scope:
                return tensor_scope[name]
            if name in value_scope:
                return None
        return None

    def _lookup_dataframe_binding(
        self,
        name: str,
    ) -> DataFrameBinding | None:
        """
        title: Return one visible DataFrame binding by name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: One visible DataFrame binding by name.
        """
        for value_scope, dataframe_scope in zip(
            reversed(self.value_scopes),
            reversed(self.dataframe_scopes),
            strict=True,
        ):
            if name in dataframe_scope:
                return dataframe_scope[name]
            if name in value_scope:
                return None
        return None

    def _push_template_scope(
        self,
        template_params: tuple[astx.TemplateParam, ...] = (),
    ) -> None:
        """
        title: Push one template-type scope.
        parameters:
          template_params: Template parameters declared by the callable.
        """
        self.template_type_scopes.append(
            {
                param.name: copy.deepcopy(param.bound)
                for param in template_params
            }
        )

    def _pop_template_scope(self) -> None:
        """
        title: Pop the most recent template-type scope.
        """
        self.template_type_scopes.pop()

    def _lookup_template_bound(self, name: str) -> astx.DataType | None:
        """
        title: Look up one visible template-type bound by name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: 'Result of this operation: look up one visible template-type
          bound by name.'
        """
        for scope in reversed(self.template_type_scopes):
            bound = scope.get(name)
            if bound is not None:
                return copy.deepcopy(bound)
        return None

    def _push_return_type_scope(self, return_type: astx.DataType) -> None:
        """
        title: Push one active function return type.
        parameters:
          return_type: Declared result type.
        """
        self.return_type_scopes.append(return_type)

    def _pop_return_type_scope(self) -> None:
        """
        title: Pop the most recent active function return type.
        """
        self.return_type_scopes.pop()

    def _current_return_type(self) -> astx.DataType | None:
        """
        title: Return the active function return type when one exists.
        returns: The active function return type when one exists.
        """
        if not self.return_type_scopes:
            return None
        return self.return_type_scopes[-1]

    def _collect_class_names(self, tokens: TokenList) -> set[str]:
        """
        title: Collect declared class names from the token stream.
        parameters:
          tokens: Tokens in source order.
        returns: Collected declared class names from the token stream.
        """
        class_names: set[str] = set()
        for index, token in enumerate(tokens.tokens[:-1]):
            if (
                token.kind == TokenKind.identifier
                and token.value == "type"
                and token.location.col == 1
                and index + 2 < len(tokens.tokens)
                and tokens.tokens[index + 2].value == "="
            ):
                self.forward_aliases.add(str(tokens.tokens[index + 1].value))
            if token.kind != TokenKind.kw_class:
                continue
            next_token = tokens.tokens[index + 1]
            if next_token.kind == TokenKind.identifier:
                class_names.add(cast(str, next_token.value))
        return class_names

    def _class_name_from_expr(self, expr: astx.AST) -> str | None:
        """
        title: Return the referenced class name for static access candidates.
        parameters:
          expr: Expression to process.
        returns: The referenced class name for static access candidates.
        """
        if not isinstance(expr, astx.Identifier):
            return None
        if expr.name not in self.known_class_names:
            return None
        if self._name_is_shadowed(expr.name):
            return None
        return expr.name

    def _is_operator(self, value: str) -> bool:
        """
        title: Check whether the current token matches an operator.
        parameters:
          value: Value to process.
        returns: Whether the current token matches an operator.
        """
        return self.tokens.cur_tok == Token(
            kind=TokenKind.operator, value=value
        )

    def _consume_operator(self, value: str) -> None:
        """
        title: Consume the expected operator token.
        parameters:
          value: Value to process.
        """
        if not self._is_operator(value):
            raise ParserException(
                f"Expected operator '{value}', got '{self.tokens.cur_tok}'."
            )
        self.tokens.get_next_token()

    def _is_identifier_value(self, value: str) -> bool:
        """
        title: Return whether the current token matches one identifier value.
        parameters:
          value: Value to process.
        returns: Whether the current token matches one identifier value.
        """
        return (
            self.tokens.cur_tok.kind == TokenKind.identifier
            and self.tokens.cur_tok.value == value
        )

    def _consume_identifier_value(self, value: str) -> None:
        """
        title: Consume one contextual identifier token.
        parameters:
          value: Value to process.
        """
        if not self._is_identifier_value(value):
            raise ParserException(
                f"Expected '{value}', got '{self.tokens.cur_tok}'."
            )
        self.tokens.get_next_token()

    def _skip_import_layout(self) -> None:
        """
        title: Consume indentation tokens used only for grouped imports.
        """
        while self.tokens.cur_tok.kind == TokenKind.indent:
            self.tokens.get_next_token()

    def _skip_template_layout(self) -> None:
        """
        title: Consume indentation tokens used only inside template blocks.
        """
        while self.tokens.cur_tok.kind == TokenKind.indent:
            self.tokens.get_next_token()

    def _peek_token(self, offset: int = 0) -> Token:
        """
        title: Peek one token ahead without consuming it.
        summary: Respect the active token stream indentation policy.
        parameters:
          offset: Offset within the data.
        returns: 'Result of this operation: peek one token ahead without
          consuming it.'
        """
        index = self.tokens.position + offset
        if self.tokens.ignore_indentation:
            index = self.tokens.position
            for lookahead in range(offset + 1):
                while (
                    index < len(self.tokens.tokens)
                    and self.tokens.tokens[index].kind == TokenKind.indent
                ):
                    index += 1
                if lookahead < offset:
                    index += 1
        if index >= len(self.tokens.tokens):
            return Token(TokenKind.eof, "")
        return self.tokens.tokens[index]

    def _token_starts_expression(self, token: Token) -> bool:
        """
        title: Return whether one token can start an expression.
        parameters:
          token: Token being processed.
        returns: Whether one token can start an expression.
        """
        if token.kind in {
            TokenKind.identifier,
            TokenKind.int_literal,
            TokenKind.float_literal,
            TokenKind.string_literal,
            TokenKind.char_literal,
            TokenKind.bool_literal,
            TokenKind.none_literal,
            TokenKind.kw_if,
            TokenKind.kw_while,
            TokenKind.kw_for,
            TokenKind.kw_var,
            TokenKind.kw_assert,
            TokenKind.kw_return,
        }:
            return True

        return token.kind == TokenKind.operator and token.value in {
            "(",
            "[",
            "{",
            "+",
            "-",
            "!",
            "~",
            "++",
            "--",
            ";",
        }

    def _lookahead_template_argument_call(
        self,
    ) -> tuple[tuple[astx.DataType, ...], Token] | None:
        """
        title: Speculatively parse one explicit template-argument
          list.
        returns: 'Result of this operation: speculatively parse one
          explicit template-argument list.'
        """
        if not self._is_operator("<"):
            return None

        saved_position = self.tokens.position
        saved_token = self.tokens.cur_tok
        try:
            template_args = self.parse_template_argument_list()
            return template_args, self.tokens.cur_tok
        except ParserException:
            return None
        finally:
            self.tokens.position = saved_position
            self.tokens.cur_tok = saved_token

    def _parse_template_args_for_call(
        self,
    ) -> tuple[astx.DataType, ...] | None:
        """
        title: Parse explicit template arguments only for call syntax.
        returns: Parsed explicit template arguments only for call syntax.
        """
        lookahead = self._lookahead_template_argument_call()
        if lookahead is None:
            return None

        _, follow_token = lookahead
        if follow_token != Token(TokenKind.operator, "("):
            if self._token_starts_expression(follow_token):
                return None
            raise ParserException(
                "explicit template arguments are only allowed on call "
                "expressions"
            )
        return self.parse_template_argument_list()

    def get_tok_precedence(self) -> int:
        """
        title: Get the precedence of the pending binary operator token.
        returns: The precedence of the pending binary operator token.
        """
        token = self.tokens.cur_tok
        if token.kind is TokenKind.kw_in:
            return self.bin_op_precedence["in"]
        if token.kind is not TokenKind.operator:
            return -1
        spelling = token.value
        if spelling == "not":
            spelling = self.pending_binary_operator()
        return self.bin_op_precedence.get(spelling, -1)
