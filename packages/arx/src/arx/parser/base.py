"""
title: Shared parser mixin base.
summary: Declare parser state and cross-mixin method contracts so the parser
  can be split by concern while keeping the public Parser API stable.
"""

from __future__ import annotations

import astx

from irx.typecheck import typechecked
from public import private

from arx.exceptions import ParserException
from arx.lexer import Token, TokenKind, TokenList
from arx.parser.state import (
    ModuleHeaders,
    ParsedAnnotation,
    ParsedDeclarationPrefixes,
    TypeUseContext,
)


class ParserMixinBase:
    """
    title: Shared parser mixin contract.
    attributes:
      bin_op_precedence: Bin op precedence.
      indent_level: Indent level.
      known_class_names: Known class names.
      imported_type_names: Imported type names.
      weak_type_names: Local spellings of the memory type constructor.
      namespace_roots: Namespace roots.
      builtin_type_bindings: Builtin type bindings.
      template_type_scopes: Template type scopes.
      type_aliases: Type aliases.
      value_scopes: Value scopes.
      tokens: Tokens in source order.
      headers: '...'
      class_binders: Names declared by the current class header.
      in_annotation_scope: Whether unresolved names may refer to contract
        slots.
      forward_aliases: Alias names visible before their definitions.
      dataframe_names: Visible builtin dataframe constructor names.
    """

    forward_aliases: set[str]
    class_binders: frozenset[str] = frozenset()
    in_annotation_scope: bool = False
    bin_op_precedence: dict[str, int]
    indent_level: int
    known_class_names: set[str]
    dataframe_names: set[str]
    imported_type_names: set[str]
    weak_type_names: set[str]
    namespace_roots: set[str]
    builtin_type_bindings: dict[str, astx.DataType]
    template_type_scopes: list[dict[str, astx.DataType]]
    type_aliases: dict[str, astx.DataType]
    value_scopes: list[set[str]]
    tokens: TokenList
    headers: ModuleHeaders | None

    def validate_type_declaration_name(self, target: str) -> None:
        """
        title: Reject inference markers as names of declared types.
        parameters:
          target: Destination of the operation.
        """
        del target
        raise NotImplementedError

    def parse_statement(self) -> astx.AST:
        """
        title: Parse a statement without admitting it as an expression operand.
        returns: Parsed a statement without admitting it as an expression
          operand.
        """
        raise NotImplementedError

    def parse_loop_transfer(self) -> astx.BreakStmt | astx.ContinueStmt:
        """
        title: Parse a statement-only transfer to the enclosing loop.
        returns: Parsed a statement-only transfer to the enclosing loop.
        """
        raise NotImplementedError

    def parse_with_stmt(self) -> astx.WithStmt:
        """
        title: Parse a resource scope with an optional entered-value
          binding.
        returns: Parsed a resource scope with an optional entered-value
          binding.
        """
        raise NotImplementedError

    def parse_assignment_or_expression(self) -> astx.AST:
        """
        title: Parse a compound statement or ordinary count-loop expression.
        returns: Parsed a compound statement or ordinary count-loop expression.
        """
        raise NotImplementedError

    def match_clause(self, kind: TokenKind, indentation: int) -> bool:
        """
        title: Match a clause without consuming an unrelated line marker.
        parameters:
          kind: Kind of value or operation.
          indentation: Indentation.
        returns: 'Result of this operation: match a clause without consuming
          an unrelated line marker.'
        """
        del kind
        del indentation
        raise NotImplementedError

    def _push_value_scope(
        self,
        declared_names: tuple[str, ...] = (),
    ) -> None:
        """
        title: Push one visible-name scope.
        parameters:
          declared_names: Declared names.
        """
        del declared_names
        raise NotImplementedError

    def _pop_value_scope(self) -> None:
        """
        title: Pop the most recent visible-name scope.
        """
        raise NotImplementedError

    def _declare_value_name(self, name: str) -> None:
        """
        title: Record one visible value name in the current scope.
        parameters:
          name: Name identifying the declaration or operation.
        """
        del name
        raise NotImplementedError

    def _name_is_shadowed(self, name: str) -> bool:
        """
        title: Return whether one visible value name shadows one class name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: Whether one visible value name shadows one class name.
        """
        del name
        raise NotImplementedError

    def _push_template_scope(
        self,
        template_params: tuple[astx.TemplateParam, ...] = (),
    ) -> None:
        """
        title: Push one template-type scope.
        parameters:
          template_params: Template parameters declared by the callable.
        """
        del template_params
        raise NotImplementedError

    def _pop_template_scope(self) -> None:
        """
        title: Pop the most recent template-type scope.
        """
        raise NotImplementedError

    def _lookup_template_bound(self, name: str) -> astx.DataType | None:
        """
        title: Look up one visible template bound by name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: 'Result of this operation: look up one visible template
          bound by name.'
        """
        del name
        raise NotImplementedError

    def _class_name_from_expr(self, expr: astx.AST) -> str | None:
        """
        title: Return one class name for a static access candidate.
        parameters:
          expr: Expression to process.
        returns: One class name for a static access candidate.
        """
        del expr
        raise NotImplementedError

    def _is_operator(self, value: str) -> bool:
        """
        title: Return whether the current token matches one operator.
        parameters:
          value: Value to process.
        returns: Whether the current token matches one operator.
        """
        del value
        raise NotImplementedError

    def _consume_operator(self, value: str) -> None:
        """
        title: Consume one expected operator token.
        parameters:
          value: Value to process.
        """
        del value
        raise NotImplementedError

    def _is_identifier_value(self, value: str) -> bool:
        """
        title: Return whether the current token matches one identifier value.
        parameters:
          value: Value to process.
        returns: Whether the current token matches one identifier value.
        """
        del value
        raise NotImplementedError

    def _consume_identifier_value(self, value: str) -> None:
        """
        title: Consume one expected contextual identifier.
        parameters:
          value: Value to process.
        """
        del value
        raise NotImplementedError

    def _skip_import_layout(self) -> None:
        """
        title: Consume indentation tokens used only for grouped imports.
        """
        raise NotImplementedError

    def _peek_token(self, offset: int = 0) -> Token:
        """
        title: Peek one token ahead without consuming it.
        parameters:
          offset: Offset within the data.
        returns: 'Result of this operation: peek one token ahead without
          consuming it.'
        """
        del offset
        raise NotImplementedError

    def _token_starts_expression(self, token: Token) -> bool:
        """
        title: Return whether one token can start one expression.
        parameters:
          token: Token being processed.
        returns: Whether one token can start one expression.
        """
        del token
        raise NotImplementedError

    def _parse_template_args_for_call(
        self,
    ) -> astx.AnnotationGroup | None:
        """
        title: Parse explicit template arguments only for call syntax.
        returns: Parsed explicit template arguments only for call syntax.
        """
        raise NotImplementedError

    def pending_binary_operator(self) -> str:
        """
        title: Return an infix operator, including contextual membership.
        returns: Operator spelling or an empty string.
        """
        token = self.tokens.cur_tok
        if token.kind is TokenKind.kw_in:
            return "in"
        if token.kind is not TokenKind.operator or not isinstance(
            token.value, str
        ):
            return ""
        if (
            token.value == "not"
            and self._peek_token().kind is TokenKind.kw_in
            and self._peek_token().location.line == token.location.line
        ):
            return "not in"
        return token.value

    def get_tok_precedence(self) -> int:
        """
        title: Get the precedence of the pending binary operator token.
        returns: The precedence of the pending binary operator token.
        """
        raise NotImplementedError

    def parse_expression(
        self, *, allow_projected_compound: bool = False
    ) -> astx.AST:
        """
        title: Parse one expression.
        parameters:
          allow_projected_compound: Allow field or index addition
            in a statement.
        returns: Parsed one expression.
        """
        del allow_projected_compound
        raise NotImplementedError

    def parse_block(
        self,
        allow_docstring: bool = False,
        declared_names: tuple[str, ...] = (),
    ) -> astx.Block:
        """
        title: Parse one block of nodes.
        parameters:
          allow_docstring: Whether to use allow docstring.
          declared_names: Declared names.
        returns: Parsed one block of nodes.
        """
        del (
            allow_docstring,
            declared_names,
        )
        raise NotImplementedError

    def parse_type(
        self,
        *,
        allow_template_vars: bool = True,
        allow_union: bool = False,
        allow_nullable_union: bool = True,
        type_context: TypeUseContext = TypeUseContext.GENERAL,
    ) -> astx.DataType:
        """
        title: Parse one type annotation.
        parameters:
          allow_template_vars: Whether to use allow template vars.
          allow_union: Whether to consume unparenthesized union members.
          allow_nullable_union: Whether to handle declaration unions and
            normalize nullable shorthand.
          type_context: Type context.
        returns: Parsed one type annotation.
        """
        del (
            allow_template_vars,
            allow_union,
            allow_nullable_union,
            type_context,
        )
        raise NotImplementedError

    def is_type_alias_decl_start(self) -> bool:
        """
        title: Return whether the current token starts a type alias.
        returns: Whether the current token starts a type alias.
        """
        raise NotImplementedError

    @private
    @typechecked
    def parse_binder_reference(
        self, span: astx.SourceLocation | None = None
    ) -> str:
        """
        title: Consume an explicitly marked template name.
        parameters:
          span: Source span to extend through the closing brace.
        returns: Declared binder name.
        """
        reference = self.parse_template_reference(span)
        if isinstance(reference, astx.AnnotationApply):
            raise ParserException(
                "expected a whole template parameter", reference.loc
            )
        return reference.parts[0]

    @private
    @typechecked
    def parse_template_reference(
        self, span: astx.SourceLocation | None = None
    ) -> astx.AnnotationName | astx.AnnotationApply:
        """
        title: Consume a braced template reference and optional static key.
        parameters:
          span: Source span to extend through the closing brace.
        returns: Located binder name or single-key projection.
        """
        del span
        raise NotImplementedError

    def unmarked_binder(self, name: str, loc: astx.SourceLocation) -> None:
        """
        title: Diagnose implicit template lookup at the identifier.
        parameters:
          name: Declared template parameter.
          loc: Source coordinates of its use.
        """
        raise ParserException(
            f"template parameter '{name}' requires @{{{name}}}",
            loc,
            code="ARX-PARSE-TEMPLATE-REF",
        )

    def parse_annotation_name(self) -> astx.AnnotationName:
        """
        title: Read a qualified annotation name.
        returns: Located annotation path.
        """
        raise NotImplementedError

    @private
    @typechecked
    def parse_annotation_application(
        self, target: astx.AnnotationName
    ) -> astx.AnnotationApply:
        """
        title: Parse complete type arguments between brackets.
        parameters:
          target: Qualified target of the application.
        returns: Located type arguments in source order.
        """
        raise NotImplementedError

    @private
    @typechecked
    def consume_ellipsis(self) -> None:
        """
        title: Consume a literal ellipsis.
        """
        raise NotImplementedError

    def parse_annotation_contract(self) -> astx.AnnotationContractDecl:
        """
        title: Read an annotation contract declaration.
        returns: Contract declaration with ordered slots.
        """
        raise NotImplementedError

    def parse_type_alias_decl(self) -> None:
        """
        title: Parse one top-level type alias declaration.
        """
        raise NotImplementedError

    def parse_pack_callable(
        self, prefixes: ParsedDeclarationPrefixes, *, method: bool = False
    ) -> astx.FunctionDef:
        """
        title: Parse a callable with a grouped template declaration.
        parameters:
          prefixes: Header containing the local parameter pattern.
          method: Whether the declaration is inside a class.
        returns: Function definition with its local pattern.
        """
        del prefixes, method
        raise NotImplementedError

    def parse_function(
        self,
        template_params: tuple[astx.TemplateParam, ...] = (),
    ) -> astx.FunctionDef:
        """
        title: Parse a function definition.
        parameters:
          template_params: Template parameters declared by the callable.
        returns: Parsed a function definition.
        """
        del template_params
        raise NotImplementedError

    def parse_import_stmt(
        self,
    ) -> astx.ImportStmt | astx.ImportFromStmt:
        """
        title: Parse one import statement.
        returns: Parsed one import statement.
        """
        raise NotImplementedError

    def parse_class_decl(
        self,
        prefixes: ParsedDeclarationPrefixes | None = None,
        *,
        interface: bool = False,
    ) -> astx.ClassDefStmt | astx.ClassInterfaceDecl:
        """
        title: Parse one class declaration.
        parameters:
          prefixes: Local parameter declarations, if present.
          interface: Whether to parse bodyless interface methods.
        returns: Parsed one class declaration.
        """
        del prefixes, interface
        raise NotImplementedError

    def parse_declaration_prefixes(
        self,
        *,
        body_indent: int | None = None,
    ) -> ParsedDeclarationPrefixes:
        """
        title: Parse declaration prefixes before one declaration.
        parameters:
          body_indent: Body indent.
        returns: Parsed declaration prefixes before one declaration.
        """
        del body_indent
        raise NotImplementedError

    def parse_shape_argument(self, *, angle: bool = False) -> astx.DataType:
        """
        title: Parse one static argument or located pack expansion.
        parameters:
          angle: Whether the argument belongs to an explicit call.
        returns: Parsed type, value or pack expansion.
        """
        del angle
        raise NotImplementedError

    def parse_static_arguments(self, close: str) -> astx.AnnotationGroup:
        """
        title: Parse one explicit template-argument list.
        parameters:
          close: Closing delimiter.
        returns: Parsed one explicit template-argument list.
        """
        del close
        raise NotImplementedError

    def parse_if_stmt(self) -> astx.IfStmt:
        """
        title: Parse an if statement.
        returns: Parsed an if statement.
        """
        raise NotImplementedError

    def parse_while_stmt(self) -> astx.WhileStmt:
        """
        title: Parse a while statement.
        returns: Parsed a while statement.
        """
        raise NotImplementedError

    def parse_for_stmt(self) -> astx.AST:
        """
        title: Parse a for statement.
        returns: Parsed a for statement.
        """
        raise NotImplementedError

    def parse_var_expr(
        self, name_token: Token, modifiers: ParsedAnnotation | None
    ) -> astx.VariableDeclaration:
        """
        title: Parse typed variable declarations.
        parameters:
          name_token: Name token.
          modifiers: Modifiers.
        returns: Parsed typed variable declarations.
        """
        del name_token, modifiers
        raise NotImplementedError

    def parse_assert_stmt(self) -> astx.AssertStmt:
        """
        title: Parse one fatal assertion statement.
        returns: Parsed one fatal assertion statement.
        """
        raise NotImplementedError

    def parse_tuple_tail(
        self, first: astx.AST, loc: astx.SourceLocation, *, grouped: bool
    ) -> astx.TupleExpr:
        """
        title: Finish a comma-separated tuple in parentheses or a return.
        parameters:
          first: Already parsed first element.
          loc: Start of the tuple.
          grouped: Whether parentheses allow continuation lines.
        returns: Tuple with its elements in source order.
        """
        del first, loc, grouped
        raise NotImplementedError

    def parse_return_function(self) -> astx.FunctionReturn:
        """
        title: Parse a return statement.
        returns: Parsed a return statement.
        """
        raise NotImplementedError

    def parse_prototype(self, expect_colon: bool) -> astx.FunctionPrototype:
        """
        title: Parse function/extern prototypes.
        parameters:
          expect_colon: Whether to use expect colon.
        returns: Parsed function/extern prototypes.
        """
        del expect_colon
        raise NotImplementedError

    def _default_value_for_type(
        self,
        data_type: astx.DataType,
    ) -> astx.Expr:
        """
        title: Build one default initializer for one typed declaration.
        parameters:
          data_type: Declared data type.
        returns: Constructed one default initializer for one typed declaration.
        """
        del data_type
        raise NotImplementedError

    def is_declaration_start(self) -> bool:
        """
        title: Recognize a same-line name-first declaration.
        returns: 'Result of this operation: recognize a same-line name-first
          declaration.'
        """
        raise NotImplementedError

    def parse_inline_modifiers(
        self, *, allow_layout: bool = False
    ) -> ParsedAnnotation | None:
        """
        title: Parse optional whitespace-separated declaration modifiers.
        summary: Keep declaration policy outside the type. Reject unknown,
          repeated, conflicting, and unterminated groups without accepting
          ignored flags.
        parameters:
          allow_layout: Whether to use allow layout.
        returns: Parsed optional whitespace-separated declaration modifiers.
        """
        del allow_layout
        raise NotImplementedError

    def parse_declaration_head(self) -> tuple[Token, ParsedAnnotation | None]:
        """
        title: Consume a declaration name, colon, and optional modifier group.
        returns: 'Result of this operation: consume a declaration name, colon,
          and optional modifier group.'
        """
        raise NotImplementedError

    def parse_named_declaration(self) -> astx.VariableDeclaration:
        """
        title: Parse a name-first variable declaration without function syntax.
        returns: Parsed a name-first variable declaration without function
          syntax.
        """
        raise NotImplementedError

    def _validate_modifier_target(
        self,
        modifiers: ParsedAnnotation | None,
        allowed: frozenset[str],
        target: str,
    ) -> None:
        """
        title: Validate one modifier list against a declaration target.
        parameters:
          modifiers: Modifiers.
          allowed: Allowed.
          target: Destination of the operation.
        """
        del modifiers, allowed, target
        raise NotImplementedError

    def _has_modifier(
        self,
        modifiers: ParsedAnnotation | None,
        expected: str,
    ) -> bool:
        """
        title: Return whether one modifier is present.
        parameters:
          modifiers: Modifiers.
          expected: Expected result for this case.
        returns: Whether one modifier is present.
        """
        del modifiers, expected
        raise NotImplementedError

    def resolve_binding_mutability(
        self,
        modifiers: ParsedAnnotation | None,
    ) -> astx.MutabilityKind:
        """
        title: Resolve Arx binding mutability for variables, fields, and
          parameters.
        parameters:
          modifiers: Modifiers.
        returns: Resolved arx binding mutability for variables, fields, and
          parameters.
        """
        del modifiers
        raise NotImplementedError

    @private
    @typechecked
    def parse_interface_function(
        self, template_params: tuple[astx.TemplateParam, ...] = ()
    ) -> astx.FunctionPrototype:
        """
        title: Parse a package interface declaration.
        parameters:
          template_params: Template parameters on the declaration.
        returns: The foreign prototype requiring a provider.
        """
        raise NotImplementedError

    def parse_extern(
        self, template_params: tuple[astx.TemplateParam, ...] = ()
    ) -> astx.FunctionPrototype:
        """
        title: Parse an extern declaration.
        parameters:
          template_params: Template parameters declared by the callable.
        returns: Parsed an extern declaration.
        """
        raise NotImplementedError
