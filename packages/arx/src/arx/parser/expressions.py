"""
title: Expression parser mixin.
summary: Parse primary, postfix, unary, and binary expressions plus literal
  and call syntax.
"""

from __future__ import annotations

import copy

from typing import cast

import astx

from astx.operators import OpCodeAugAssign, OpCodeCompare
from irx.typecheck import typechecked
from public import private

from arx import builtins
from arx.exceptions import ParserException
from arx.lexer import Token, TokenKind
from arx.lexer.core import COMPARISON_OPERATORS
from arx.parser.base import ParserMixinBase
from arx.parser.state import BORROW_OPERATORS, TypeUseContext

NOT_PRECEDENCE = 7
PREFIX_PRECEDENCE = 50
COMPOUND_OPERATORS = {"+=", "-=", "*=", "/=", "%=", "&=", "|=", "^="}


class ExpressionParserMixin(ParserMixinBase):
    """
    title: Expression parser mixin.
    """

    def parse_primary(self) -> astx.AST:
        """
        title: Parse the primary expression.
        returns: Parsed the primary expression.
        """
        if self._is_operator("@"):
            reference = self.parse_template_reference()
            if isinstance(reference, astx.AnnotationApply):
                pack = astx.TemplateValueRef(
                    reference.target.parts[0], loc=reference.target.loc
                )
                return astx.SubscriptExpr(
                    pack, reference.arguments[0], loc=reference.loc
                )
            return astx.TemplateValueRef(reference.parts[0], loc=reference.loc)
        if self.tokens.cur_tok.kind == TokenKind.kw_class:
            raise ParserException(
                "Class declarations are only allowed at module scope."
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_import:
            raise ParserException(
                "Import statements are only allowed at module scope."
            )
        if self.tokens.cur_tok.kind == TokenKind.identifier:
            return self.parse_identifier_expr()
        if self.tokens.cur_tok.kind == TokenKind.int_literal:
            return self.parse_int_expr()
        if self.tokens.cur_tok.kind == TokenKind.float_literal:
            return self.parse_float_expr()
        if self.tokens.cur_tok.kind == TokenKind.string_literal:
            return self.parse_string_expr()
        if self.tokens.cur_tok.kind == TokenKind.char_literal:
            return self.parse_char_expr()
        if self.tokens.cur_tok.kind == TokenKind.bool_literal:
            return self.parse_bool_expr()
        if self.tokens.cur_tok.kind == TokenKind.none_literal:
            return self.parse_none_expr()
        if self._is_operator("("):
            return self.parse_paren_expr()
        if self._is_operator("["):
            return self.parse_array_expr()
        if self._is_operator("{"):
            location = self.tokens.cur_tok.location
            return astx.SetExpr(
                self.parse_collection_items("{", "}"), loc=location
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_if:
            return self.parse_if_stmt()
        if self.tokens.cur_tok.kind == TokenKind.kw_elif:
            raise ParserException(
                "'elif' requires a preceding 'if' or 'elif' "
                "at the same indentation.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_else:
            raise ParserException(
                "'else' requires a matching 'if' or 'try' "
                "at the same indentation.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_while:
            return self.parse_while_stmt()
        if self.tokens.cur_tok.kind == TokenKind.kw_for:
            return self.parse_for_stmt()
        if self.tokens.cur_tok.kind == TokenKind.kw_with:
            raise ParserException(
                "Resource scopes are statements, not expression operands.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind in {
            TokenKind.kw_break,
            TokenKind.kw_continue,
        }:
            raise ParserException(
                "Loop transfers are statements, not expression operands.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_function:
            raise ParserException(
                "Nested functions and closures are not supported.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_extern:
            raise ParserException(
                "Extern declarations are only allowed at module scope.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind in {TokenKind.kw_var, TokenKind.kw_const}:
            raise ParserException(
                "Leading variable declaration keywords were removed; "
                "use 'name: [var|const ::] type'.",
                self.tokens.cur_tok.location,
            )
        if self.tokens.cur_tok.kind == TokenKind.kw_assert:
            return self.parse_assert_stmt()
        if self._is_operator(";"):
            self.tokens.get_next_token()
            return self.parse_primary()
        if self.tokens.cur_tok.kind == TokenKind.kw_return:
            return self.parse_return_function()
        if self.tokens.cur_tok.kind == TokenKind.indent:
            return self.parse_block()
        if self.tokens.cur_tok.kind == TokenKind.docstring:
            raise ParserException(
                "Docstrings are only allowed at module start or as the "
                "first statement inside a function body.",
                code="ARX-PARSE-DOCSTRING-001",
            )

        msg = (
            "Parser: Unknown token when expecting an expression: "
            f"'{self.tokens.cur_tok.get_name()}'."
        )
        if self.tokens.cur_tok.kind != TokenKind.eof:
            self.tokens.get_next_token()
        raise ParserException(msg)

    @private
    @typechecked
    def parse_call_operand(self) -> astx.DataType:
        """
        title: Parse an ordinary or explicitly borrowed call operand.
        returns: The operand expression.
        """
        token = self.tokens.cur_tok
        if token.kind == TokenKind.operator:
            access = BORROW_OPERATORS.get(cast(str, token.value))
            if access is not None:
                self.tokens.get_next_token()
                source = self.parse_expression()
                if not isinstance(source, astx.DataType):
                    raise ParserException(
                        "A borrow requires a source place.", token.location
                    )
                return astx.BorrowArgument(source, access, loc=token.location)
        return self.parse_call_data_value()

    @private
    @typechecked
    def parse_call_value(self) -> astx.Expr:
        """
        title: Require an expression where a call needs a value.
        returns: The argument expression.
        """
        location = self.tokens.cur_tok.location
        operand = self.parse_expression()
        if not isinstance(operand, astx.Expr):
            raise ParserException(
                "Expected a call argument expression.", location
            )
        return operand

    @private
    @typechecked
    def parse_call_data_value(self) -> astx.DataType:
        """
        title: Require a data value as a call argument.
        returns: The argument expression.
        """
        location = self.tokens.cur_tok.location
        operand = self.parse_expression()
        if not isinstance(operand, astx.DataType):
            raise ParserException(
                "Expected a call argument expression.", location
            )
        return operand

    def parse_call_arguments(
        self,
    ) -> tuple[list[astx.DataType], list[astx.KeywordArgument]]:
        """
        title: Parse source-ordered operands up to the closing parenthesis.
        returns: Positional and keyword operands in source order.
        """
        args: list[astx.DataType] = []
        keywords: list[astx.KeywordArgument] = []
        while not self._is_operator(")"):
            if self._is_operator("*"):
                loc = self.tokens.cur_tok.location
                self._consume_operator("*")
                keyword_pack = self._is_operator("*")
                if keyword_pack:
                    self._consume_operator("*")
                token = self.tokens.cur_tok
                marked = self._is_operator("@")
                if marked:
                    loc = copy.copy(loc)
                    name = self.parse_binder_reference(loc)
                else:
                    if (
                        token.kind != TokenKind.identifier
                        or not self.in_annotation_scope
                    ):
                        raise ParserException(
                            "expected a local parameter pack", loc
                        )
                    name = str(token.value)
                    if not self._name_is_shadowed(name) and (
                        name in self.class_binders
                        or self._lookup_template_bound(name) is not None
                    ):
                        self.unmarked_binder(name, token.location)
                    self.tokens.get_next_token()
                expansion = astx.PackExpansion(name, loc=loc, template=marked)
                if keyword_pack:
                    keywords.append(
                        astx.KeywordArgument("**", expansion, loc=loc)
                    )
                elif keywords:
                    raise ParserException(
                        "positional arguments cannot follow keywords", loc
                    )
                else:
                    args.append(expansion)
            elif (
                self.tokens.cur_tok.kind == TokenKind.identifier
                and self._peek_token().value == "="
            ):
                token = self.tokens.cur_tok
                self.tokens.get_next_token()
                self._consume_operator("=")
                keywords.append(
                    astx.KeywordArgument(
                        cast(str, token.value),
                        self.parse_call_operand(),
                        loc=token.location,
                    )
                )
            else:
                if keywords:
                    raise ParserException(
                        "Positional arguments cannot follow keywords."
                    )
                args.append(self.parse_call_operand())
            if self._is_operator(")"):
                break
            self._consume_operator(",")
        return args, keywords

    def parse_postfix_arguments(
        self,
    ) -> tuple[list[astx.DataType], list[astx.KeywordArgument]]:
        """
        title: Parse the operands of a postfix construction or indexed call.
        returns: Specialization arguments in declaration order.
        """
        previous = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        try:
            self._consume_operator("(")
            args = self.parse_call_arguments()
        finally:
            self.tokens.ignore_indentation = previous
        self._consume_operator(")")
        return args

    def constructor_path(self, expr: astx.AST) -> tuple[str, ...] | None:
        """
        title: Recognize a class or imported name followed by brackets and
          a call.
        parameters:
          expr: Expression preceding the opening brackets.
        returns: Qualified constructor candidate, if visible.
        """
        if isinstance(expr, astx.Identifier):
            parts = tuple(expr.name.split("."))
            if (
                expr.name not in self.known_class_names
                and expr.name not in self.imported_type_names
                and expr.name not in {"list", "set"}
                and len(parts) == 1
            ):
                return None
        elif isinstance(expr, astx.FieldAccess) and isinstance(
            expr.value, astx.Identifier
        ):
            parts = (expr.value.name, expr.field_name)
        else:
            return None
        if self._name_is_shadowed(parts[0]):
            return None
        depth = 1
        for index in range(self.tokens.position, len(self.tokens.tokens) - 1):
            token = self.tokens.tokens[index]
            if token.value == "[":
                depth += 1
            elif token.value == "]":
                depth -= 1
                if depth == 0:
                    return (
                        parts
                        if self.tokens.tokens[index + 1].value == "("
                        else None
                    )
        return None

    def parse_postfix(self) -> astx.AST:
        """
        title: Parse member access, method calls, and subscripts.
        summary: Reject same-line postfix increment and decrement at
          their operator token; prefix mutation in a following statement
          remains valid. DataFrame metadata calls retain ordinary method-call
          arguments and locations; receiver-type and signature validation
          belong to IRx.
        returns: Parsed member access, method calls, and subscripts.
        """
        expr = self.parse_primary()

        while (
            self._is_operator("[")
            or self._is_operator(".")
            or self._is_operator("(")
        ):
            if self._is_operator("("):
                loc = self.tokens.cur_tok.location
                args, keywords = self.parse_postfix_arguments()
                call = astx.FunctionCall(
                    "<indexed value>", args, keywords=tuple(keywords), loc=loc
                )
                call.callee = cast(astx.DataType, expr)
                expr = call
                continue
            if self._is_operator("["):
                parts = self.constructor_path(expr)
                if parts is not None:
                    target = astx.AnnotationName(parts, loc=expr.loc)
                    application = self.parse_annotation_application(target)
                    args, keywords = self.parse_postfix_arguments()
                    construct = astx.ClassConstruct(
                        ".".join(parts),
                        tuple(args),
                        keywords=tuple(keywords),
                        loc=expr.loc,
                    )
                    construct.specialization = application
                    expr = construct
                    continue
                expr = self.parse_subscript_expr(expr)
                continue

            self._consume_operator(".")

            if self.tokens.cur_tok.kind != TokenKind.identifier:
                raise ParserException(
                    "Parser: Expected member name after '.'."
                )

            member_loc = self.tokens.cur_tok.location
            member_name = cast(str, self.tokens.cur_tok.value)
            self.tokens.get_next_token()

            template_args = self._parse_template_args_for_call()

            if self._is_operator("("):
                previous_layout = self.tokens.ignore_indentation
                self.tokens.ignore_indentation = True
                try:
                    self._consume_operator("(")
                    args, keywords = self.parse_call_arguments()
                finally:
                    self.tokens.ignore_indentation = previous_layout
                self._consume_operator(")")
                class_name = self._class_name_from_expr(expr)
                if class_name is not None:
                    expr = astx.StaticMethodCall(
                        class_name,
                        member_name,
                        args,
                        keywords=tuple(keywords),
                    )
                else:
                    expr = astx.MethodCall(
                        expr,
                        member_name,
                        args,
                        keywords=tuple(keywords),
                    )
                expr.loc = member_loc
                if template_args is not None:
                    astx.set_template_args(expr, template_args)
                continue

            class_name = self._class_name_from_expr(expr)
            if class_name is not None:
                expr = astx.StaticFieldAccess(class_name, member_name)
            else:
                expr = astx.FieldAccess(expr, member_name)
                expr.loc = member_loc

        token = self.tokens.cur_tok
        if (
            isinstance(expr, astx.Expr)
            and token.kind == TokenKind.operator
            and token.value in {"++", "--"}
        ):
            # Position follows the current lookahead. Use the preceding token
            # rather than expr.loc, which may precede a multiline call.
            previous = self.tokens.tokens[self.tokens.position - 2]
            if token.location.line == previous.location.line:
                operator = cast(str, token.value)
                raise ParserException(
                    f"Postfix '{operator}' is not supported; use prefix "
                    f"mutation (e.g. '{operator}x') or assignment "
                    f"(e.g. 'x = x {operator[0]} 1').",
                    token.location,
                )

        return expr

    def parse_expression(
        self, *, allow_projected_compound: bool = False
    ) -> astx.AST:
        """
        title: Parse an expression.
        parameters:
          allow_projected_compound: Allow field or index addition
            in a statement.
        returns: Parsed an expression.
        """
        lhs = self.parse_unary()
        expression = self.parse_bin_op_rhs(0, lhs)
        if (
            self.tokens.cur_tok.kind == TokenKind.operator
            and self.tokens.cur_tok.value in COMPOUND_OPERATORS
        ):
            operator = self.tokens.cur_tok
            if (
                allow_projected_compound
                and operator.value == "+="
                and isinstance(
                    expression, (astx.FieldAccess, astx.SubscriptExpr)
                )
            ):
                end = self.tokens.tokens[self.tokens.position - 2]
                if end.location.line == operator.location.line and (
                    end.kind == TokenKind.identifier
                    if isinstance(expression, astx.FieldAccess)
                    else end == Token(TokenKind.operator, "]")
                ):
                    if isinstance(expression, astx.FieldAccess):
                        expression.loc = end.location
                    self.tokens.get_next_token()
                    return astx.AugAssign(
                        expression,
                        "+=",
                        self.parse_assignment_value(operator),
                        loc=operator.location,
                    )
            raise ParserException(
                "Compound assignment requires a valid assignment target "
                "in a statement or count-loop update.",
                self.tokens.cur_tok.location,
            )
        if self._is_operator("&&"):
            raise ParserException(
                "Use 'and' for logical AND.",
                self.tokens.cur_tok.location,
            )
        return expression

    def parse_assignment_or_expression(self) -> astx.AST:
        """
        title: Parse a standalone assignment or an ordinary expression.
        summary: Only statement and count-loop dispatch may enter this path.
          Preserve target, operator, and RHS locations without duplicating
          evaluations; IRx validates mutability, numeric types, and loop
          binding identity.
        returns: Parsed a standalone assignment or an ordinary expression.
        """
        target = self.tokens.cur_tok
        following = self._peek_token()
        if (
            target.kind != TokenKind.identifier
            or following.kind != TokenKind.operator
            or following.location.line != target.location.line
        ):
            return self.parse_expression(allow_projected_compound=True)

        access = None
        prefix = self._peek_token(1)
        if (
            following.value == "="
            and prefix.kind == TokenKind.operator
            and prefix.location.line == following.location.line
        ):
            access = BORROW_OPERATORS.get(cast(str, prefix.value))
        if access is None and following.value not in COMPOUND_OPERATORS:
            return self.parse_expression(allow_projected_compound=True)

        self.tokens.get_next_token()
        self.tokens.get_next_token()
        operator = following
        if access is not None:
            operator = prefix
            self.tokens.get_next_token()
        value = self.parse_assignment_value(
            operator, borrow=access is not None
        )
        identifier = astx.Identifier(
            cast(str, target.value), loc=target.location
        )
        if access is not None:
            return astx.BorrowRetarget(
                identifier, value, access, loc=operator.location
            )
        return astx.AugAssign(
            identifier,
            cast(OpCodeAugAssign, operator.value),
            value,
            loc=operator.location,
        )

    @private
    @typechecked
    def parse_assignment_value(
        self, operator: Token, *, borrow: bool = False
    ) -> astx.DataType:
        """
        title: Parse the RHS of a compound assignment or borrow retargeting.
        parameters:
          operator: Token that introduces the value.
          borrow: Whether the RHS must be a borrow source.
        returns: The parsed value expression.
        """
        value_token = self.tokens.cur_tok
        if (
            value_token.kind in {TokenKind.eof, TokenKind.indent}
            or value_token.location.line > operator.location.line
            or (
                value_token.kind == TokenKind.operator
                and value_token.value in {";", ":", ")", "]", ","}
            )
        ):
            raise ParserException(
                (
                    "A borrow requires a source place."
                    if borrow
                    else "Expected a value after compound assignment."
                ),
                value_token.location,
            )
        value = self.parse_expression()
        if not isinstance(value, astx.DataType) or (
            isinstance(value, astx.BinaryOp) and value.op_code == "="
        ):
            raise ParserException(
                (
                    "A borrow requires a source place."
                    if borrow
                    else "Compound assignment requires a value, not a "
                    "statement or chained assignment."
                ),
                value_token.location,
            )
        return value

    def parse_int_expr(self) -> astx.LiteralInteger:
        """
        title: Parse the integer expression.
        returns: Parsed the integer expression.
        """
        result = astx.LiteralInteger(
            self.tokens.cur_tok.value, loc=self.tokens.cur_tok.location
        )
        self.tokens.get_next_token()
        return result

    def parse_float_expr(self) -> astx.LiteralFloat:
        """
        title: Parse the float expression.
        returns: Parsed the float expression.
        """
        result = astx.LiteralFloat(
            self.tokens.cur_tok.source_text or str(self.tokens.cur_tok.value),
            loc=self.tokens.cur_tok.location,
        )
        self.tokens.get_next_token()
        return result

    def parse_string_expr(self) -> astx.LiteralString:
        """
        title: Parse the string expression.
        returns: Parsed the string expression.
        """
        result = astx.LiteralString(
            self.tokens.cur_tok.value, loc=self.tokens.cur_tok.location
        )
        self.tokens.get_next_token()
        return result

    def parse_char_expr(self) -> astx.LiteralUTF8Char:
        """
        title: Parse the char expression.
        returns: Parsed the char expression.
        """
        result = astx.LiteralUTF8Char(self.tokens.cur_tok.value)
        self.tokens.get_next_token()
        return result

    def parse_bool_expr(self) -> astx.LiteralBoolean:
        """
        title: Parse the bool expression.
        returns: Parsed the bool expression.
        """
        result = astx.LiteralBoolean(
            self.tokens.cur_tok.value, loc=self.tokens.cur_tok.location
        )
        self.tokens.get_next_token()
        return result

    def parse_none_expr(self) -> astx.LiteralNone:
        """
        title: Parse the none expression.
        returns: Parsed the none expression.
        """
        result = astx.LiteralNone(loc=self.tokens.cur_tok.location)
        self.tokens.get_next_token()
        return result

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
        elements = [cast(astx.Expr, first)]
        while self._is_operator(","):
            comma = self.tokens.cur_tok.location
            self._consume_operator(",")
            token = self.tokens.cur_tok
            if grouped and self._is_operator(")"):
                break
            if not grouped and (
                token.kind in (TokenKind.indent, TokenKind.eof)
                or token.location.line != comma.line
                or self._is_operator(";")
            ):
                break
            elements.append(cast(astx.Expr, self.parse_expression()))
        return astx.TupleExpr(tuple(elements), loc=loc)

    def parse_paren_expr(self) -> astx.AST:
        """
        title: Parse a grouped expression across continuation lines.
        returns: Parsed expression inside the parentheses.
        """
        previous_layout = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        try:
            loc = self.tokens.cur_tok.location
            self._consume_operator("(")
            if self._is_operator(")"):
                expr: astx.AST = astx.TupleExpr((), loc=loc)
            else:
                expr = self.parse_expression()
                if self._is_operator(","):
                    expr = self.parse_tuple_tail(expr, loc, grouped=True)
        finally:
            # The token after ')' belongs to the surrounding layout.
            self.tokens.ignore_indentation = previous_layout
        self._consume_operator(")")
        return expr

    def parse_array_expr(self) -> astx.ListExpr:
        """
        title: Parse ordered lists without selecting storage or types.
        summary: Ignore continuation indentation within the brackets.
        returns: Parsed ordered lists without selecting storage or types.
        """
        location = self.tokens.cur_tok.location
        return astx.ListExpr(
            self.parse_collection_items("[", "]"), loc=location
        )

    @private
    @typechecked
    def parse_collection_items(
        self, opening: str, closing: str
    ) -> list[astx.Expr]:
        """
        title: Parse comma-separated expressions within matching delimiters.
        parameters:
          opening: Opening delimiter for this collection.
          closing: Closing delimiter for this collection.
        returns: Elements in source order.
        """
        location = self.tokens.cur_tok.location
        elements: list[astx.Expr] = []
        previous_layout = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        try:
            self._consume_operator(opening)
            while not self._is_operator(closing):
                element = self.parse_expression()
                if not isinstance(element, astx.Expr):
                    raise ParserException(
                        "Collection elements must be expressions.", location
                    )
                elements.append(element)
                if self._is_operator(closing):
                    break
                self._consume_operator(",")
        finally:
            # The token after ']' may mark the next statement's indentation.
            self.tokens.ignore_indentation = previous_layout
        self._consume_operator(closing)
        return elements

    def parse_imported_namespace_name(self, name: str) -> str:
        """
        title: Match a dotted import's complete binding before member access.
        parameters:
          name: Name identifying the declaration or operation.
        returns: 'Result of this operation: match a dotted import''s complete
          binding before member access.'
        """
        if self._name_is_shadowed(name):
            return name
        candidates = sorted(
            (
                item
                for item in self.namespace_roots | self.dataframe_names
                if item.startswith(name + ".")
            ),
            key=len,
            reverse=True,
        )
        start = self.tokens.position - 1
        for candidate in candidates:
            expected = [
                value
                for part in candidate[len(name) + 1 :].split(".")
                for value in (".", part)
            ]
            actual = self.tokens.tokens[start : start + len(expected)]
            if len(actual) != len(expected) or not all(
                token.value == value
                and token.kind
                is (
                    TokenKind.operator
                    if value == "."
                    else TokenKind.identifier
                )
                for token, value in zip(actual, expected)
            ):
                continue
            for _ in expected:
                self.tokens.get_next_token()
            return candidate
        return name

    def parse_identifier_expr(self) -> astx.AST:
        """
        title: Parse the identifier expression.
        returns: Parsed the identifier expression.
        """
        id_name = cast(str, self.tokens.cur_tok.value)
        id_loc = self.tokens.cur_tok.location

        if (
            id_name in self.class_binders
            or self._lookup_template_bound(id_name) is not None
        ) and not self._name_is_shadowed(id_name):
            self.unmarked_binder(id_name, id_loc)
        self.tokens.get_next_token()
        id_name = self.parse_imported_namespace_name(id_name)  # eat identifier

        template_args = self._parse_template_args_for_call()

        if not self._is_operator("("):
            return astx.Identifier(id_name, loc=id_loc)

        previous_layout = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        try:
            self._consume_operator("(")
            call = self.parse_named_call(id_name, id_loc, template_args)
            # Special builtin parsers leave the final separator here.
            if self._is_operator(","):
                self.tokens.get_next_token()
        finally:
            # The token after ')' belongs to the surrounding layout.
            self.tokens.ignore_indentation = previous_layout
        self._consume_operator(")")
        return call

    @private
    @typechecked
    def parse_named_call(
        self,
        id_name: str,
        id_loc: astx.SourceLocation,
        template_args: astx.AnnotationGroup | None,
    ) -> astx.AST:
        """
        title: Parse an identifier-led call up to the closing parenthesis.
        parameters:
          id_name: Resolved name of the callee.
          id_loc: Source location of the callee.
          template_args: Explicit template arguments, when present.
        returns: Parsed call expression.
        """
        alias = self.type_aliases.get(id_name)
        constructor = id_name
        if isinstance(alias, astx.AnnotationName):
            constructor = ".".join(alias.parts)
        elif isinstance(alias, astx.ClassType):
            constructor = alias.name
        if (
            constructor in self.dataframe_names
            and constructor not in self.known_class_names
            and id_name not in self.known_class_names
            and not self._name_is_shadowed(id_name)
        ):
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            frame = self.parse_dataframe_constructor()
            frame.loc = id_loc
            return frame

        if id_name in {
            "series_sum",
            "series_min",
            "series_max",
            "series_mean",
            "series_count",
            "series_any",
            "series_all",
        }:
            if template_args is not None:
                raise ParserException("Series reductions reject templates.")
            value = self.parse_call_value()
            return astx.SeriesReduction(
                id_name.removeprefix("series_"), value, loc=id_loc
            )

        if id_name in {"is_null", "fill_null"}:
            if template_args is not None:
                raise ParserException(
                    "Null operations reject template arguments."
                )
            value = self.parse_call_value()
            if id_name == "is_null":
                return astx.NullCheck(value, loc=id_loc)
            self._consume_operator(",")
            replacement = self.parse_call_value()
            return astx.NullFill(value, replacement, loc=id_loc)

        if id_name in {"wrapping_add", "wrapping_sub", "wrapping_mul"}:
            lhs = self.parse_call_data_value()
            self._consume_operator(",")
            rhs = self.parse_call_data_value()
            operation = astx.BinaryOp(
                {
                    "wrapping_add": "+",
                    "wrapping_sub": "-",
                    "wrapping_mul": "*",
                }[id_name],
                lhs,
                rhs,
                loc=id_loc,
                mode=astx.NumericMode.WRAPPING,
            )
            if template_args is not None:
                astx.set_template_args(operation, template_args)
            return operation

        if id_name in {builtins.BUILTIN_CAST, "wrapping_cast"}:
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            source = self.parse_call_data_value()
            self._consume_operator(",")
            target_type = self.parse_type(
                allow_union=True, type_context=TypeUseContext.EXPRESSION
            )
            if isinstance(target_type, astx.UnionType):
                raise ParserException(
                    "Builtin 'cast' does not support union target types yet."
                )
            result = astx.Cast(
                source,
                target_type,
                mode=(
                    astx.NumericMode.WRAPPING
                    if id_name == "wrapping_cast"
                    else astx.NumericMode.CHECKED
                ),
            )
            result.loc = id_loc
            return result

        if id_name == builtins.BUILTIN_ISINSTANCE:
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            value_expr = self.parse_call_value()
            self._consume_operator(",")
            target_type = self.parse_type(
                allow_union=True,
                type_context=TypeUseContext.EXPRESSION,
            )
            return builtins.build_isinstance(
                value_expr,
                target_type,
            )

        if id_name == builtins.BUILTIN_PRINT:
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            message = self.parse_call_value()
            output = builtins.build_print(message)
            output.loc = id_loc
            return output

        if id_name == builtins.BUILTIN_TYPE:
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            value_expr = self.parse_call_value()
            return builtins.build_type_of(value_expr)

        if id_name in {"date", "time", "datetime", "timestamp"}:
            if template_args is not None:
                raise ParserException(
                    f"Builtin '{id_name}' does not accept template arguments."
                )
            arg = self.parse_expression()
            if not isinstance(arg, astx.LiteralString):
                raise ParserException(
                    f"Builtin '{id_name}' expects a string literal argument."
                )
            if id_name == "datetime":
                return astx.LiteralDateTime(arg.value, loc=id_loc)
            if id_name == "date":
                return astx.LiteralDate(arg.value, loc=id_loc)
            if id_name == "time":
                return astx.LiteralTime(arg.value, loc=id_loc)
            return astx.LiteralTimestamp(arg.value, loc=id_loc)

        args, keywords = self.parse_call_arguments()
        if id_name in self.known_class_names and not self._name_is_shadowed(
            id_name
        ):
            construct = astx.ClassConstruct(
                id_name, tuple(args), keywords=tuple(keywords), loc=id_loc
            )
            if template_args is not None:
                construct.specialization = astx.AnnotationApply(
                    astx.AnnotationName((id_name,), loc=id_loc),
                    template_args.arguments,
                    labels=template_args.labels,
                    label_locs=template_args.label_locs,
                    loc=id_loc,
                    end_loc=template_args.end_loc,
                )
            return construct

        call = astx.FunctionCall(
            id_name, args, loc=id_loc, keywords=tuple(keywords)
        )
        if template_args is not None:
            astx.set_template_args(call, template_args)
        return call

    def parse_subscript_expr(self, base: astx.AST) -> astx.AST:
        """
        title: Parse one postfix subscript or tensor index expression.
        parameters:
          base: Base value or declaration.
        returns: Parsed one postfix subscript or tensor index expression.
        """
        subscript_loc = self.tokens.cur_tok.location
        self._consume_operator("[")

        if self._is_operator("]"):
            raise ParserException("Expected one index inside '[' and ']'.")

        indices: list[astx.Expr] = []
        while True:
            first = (
                astx.LiteralNone()
                if (self._is_operator(":") or self._is_operator("::"))
                else cast(astx.Expr, self.parse_expression())
            )
            if self._is_operator(":") or self._is_operator("::"):
                if indices:
                    raise ParserException(
                        "Multidimensional slices are unsupported."
                    )
                if self._is_operator("::"):
                    self._consume_operator("::")
                    stride = (
                        astx.LiteralNone()
                        if self._is_operator("]")
                        else cast(astx.Expr, self.parse_expression())
                    )
                    self._consume_operator("]")
                    return astx.SubscriptExpr(
                        cast(astx.Expr, base),
                        lower=first,
                        upper=astx.LiteralNone(),
                        step=stride,
                        loc=subscript_loc,
                    )
                self._consume_operator(":")
                stop = (
                    astx.LiteralNone()
                    if self._is_operator(":") or self._is_operator("]")
                    else cast(astx.Expr, self.parse_expression())
                )
                step: astx.Expr = astx.LiteralNone()
                if self._is_operator(":"):
                    self._consume_operator(":")
                    if not self._is_operator("]"):
                        step = cast(astx.Expr, self.parse_expression())
                self._consume_operator("]")
                return astx.SubscriptExpr(
                    cast(astx.Expr, base),
                    lower=first,
                    upper=stop,
                    step=step,
                    loc=subscript_loc,
                )
            indices.append(first)
            if self._is_operator("]"):
                break
            self._consume_operator(",")

        self._consume_operator("]")

        if len(indices) == 1:
            return astx.SubscriptExpr(
                cast(astx.Expr, base),
                indices[0],
                loc=subscript_loc,
            )

        result = astx.TensorIndex(base, indices)
        result.loc = subscript_loc
        return result

    def parse_dataframe_constructor(self) -> astx.DataType:
        """
        title: Parse column data and the required ordered schema.
        returns: A table literal or a checked table conversion.
        """
        columns = None
        source = None
        if self._is_operator(")"):
            raise ParserException(
                "dataframe requires schema={...}", self.tokens.cur_tok.location
            )
        if self._is_operator("{"):
            columns = self.parse_dataframe_columns()
            if not self._is_operator(","):
                raise ParserException(
                    "dataframe requires schema={...}",
                    self.tokens.cur_tok.location,
                )
            self._consume_operator(",")
        elif (
            self.tokens.cur_tok.value != "schema"
            or self._peek_token().value != "="
        ):
            source = self.parse_expression()
            self._consume_operator(",")
        if self.tokens.cur_tok.value != "schema":
            raise ParserException(
                "dataframe requires schema={...}", self.tokens.cur_tok.location
            )
        self.tokens.get_next_token()
        self._consume_operator("=")
        self._consume_operator("{")
        schema: list[astx.DataFrameColumn] = []
        seen: set[str] = set()
        while not self._is_operator("}"):
            token = self.tokens.cur_tok
            if token.kind != TokenKind.string_literal:
                raise ParserException(
                    "expected a string column label", token.location
                )
            label = cast(str, token.value)
            if label in seen or "\x00" in label:
                raise ParserException(
                    f"invalid or duplicate column label '{label}'",
                    token.location,
                )
            seen.add(label)
            self.tokens.get_next_token()
            self._consume_operator(":")
            item = self.parse_type(
                allow_union=True, type_context=TypeUseContext.NESTED
            )
            schema.append(astx.DataFrameColumn(label, item))
            if not self._is_operator(","):
                break
            self._consume_operator(",")
        self._consume_operator("}")
        if not schema:
            raise ParserException(
                "dataframe schema requires at least one column",
                self.tokens.cur_tok.location,
            )
        target = astx.DataFrameType(schema)
        if source is not None:
            return astx.Cast(cast(astx.DataType, source), target)
        if columns is None:
            columns = [astx.DataFrameLiteralColumn(c.name, ()) for c in schema]
        return astx.DataFrameLiteral(columns, type_=target)

    def parse_dataframe_columns(self) -> list[astx.DataFrameLiteralColumn]:
        """
        title: Preserve the source order of populated dataframe columns.
        returns: Named sequences of cell expressions.
        """
        self._consume_operator("{")

        columns: list[astx.DataFrameLiteralColumn] = []
        seen: set[str] = set()
        if self._is_operator("}"):
            raise ParserException(
                "DataFrame constructor requires at least one column."
            )

        while True:
            if self.tokens.cur_tok.kind not in {
                TokenKind.identifier,
                TokenKind.string_literal,
            }:
                raise ParserException(
                    "DataFrame column names must be identifiers or strings."
                )
            column_name = cast(str, self.tokens.cur_tok.value)
            if column_name in seen:
                raise ParserException(
                    f"duplicate dataframe column '{column_name}'"
                )
            seen.add(column_name)
            self.tokens.get_next_token()

            self._consume_operator(":")
            value = self.parse_expression()
            if not isinstance(value, astx.ListExpr):
                raise ParserException(
                    "DataFrame constructor column values must be list "
                    "literals."
                )
            columns.append(
                astx.DataFrameLiteralColumn(
                    column_name,
                    tuple(value.elements),
                )
            )
            if self._is_operator("}"):
                break

            self._consume_operator(",")
            if self._is_operator("}"):
                break

        self._consume_operator("}")
        return columns

    def parse_unary(self, min_precedence: int = 0) -> astx.AST:
        """
        title: Parse prefix expressions with comparison-binding word negation.
        summary: Word not binds below comparisons but above and/or and
          emits the existing Boolean ! operation. Symbolic prefixes retain
          their higher precedence; parenthesize not when used in a tighter
          operand.
        parameters:
          min_precedence: Min precedence.
        returns: Parsed prefix expressions with comparison-binding word
          negation.
        """
        if self._is_operator("@"):
            if self._peek_token().value == "<":
                raise ParserException(
                    "Declaration prefixes are only allowed "
                    "before declarations."
                )
            return self.parse_postfix()

        if (
            self.tokens.cur_tok.kind != TokenKind.operator
            or self.tokens.cur_tok.value
            in ("(", "[", "{", ",", ":", ")", "]", "}", ";")
        ):
            return self.parse_postfix()

        op_code = cast(str, self.tokens.cur_tok.value)
        op_loc = self.tokens.cur_tok.location
        if op_code in BORROW_OPERATORS:
            raise ParserException(
                "Borrow prefixes require a local alias initializer, "
                "retargeting assignment, or call operand.",
                op_loc,
            )
        if op_code == "::":
            raise ParserException(
                "'::' is only valid in a declaration modifier group or slice.",
                op_loc,
            )
        if op_code in COMPOUND_OPERATORS:
            raise ParserException(
                "Compound assignment is not an expression; "
                "provide a valid target in a statement or count-loop update.",
                op_loc,
            )
        if op_code == "%":
            raise ParserException(
                "Remainder '%' requires a left operand.", op_loc
            )
        if op_code == "^":
            raise ParserException(
                "Bitwise XOR '^' requires a left operand.", op_loc
            )
        if op_code in {"<<", ">>", "|"}:
            raise ParserException(
                f"Operator '{op_code}' requires a left operand.", op_loc
            )
        if op_code not in {"+", "-", "++", "--", "!", "~", "not"}:
            raise ParserException(
                f"Expected an expression, got '{op_code}'.", op_loc
            )
        if op_code == "not" and min_precedence > NOT_PRECEDENCE:
            raise ParserException(
                "Parenthesize 'not' in this operator's operand.", op_loc
            )
        self.tokens.get_next_token()
        operand = self.parse_unary(
            NOT_PRECEDENCE if op_code == "not" else PREFIX_PRECEDENCE
        )
        if op_code == "not":
            operand = self.parse_bin_op_rhs(NOT_PRECEDENCE, operand)
            op_code = "!"
        if not isinstance(operand, astx.DataType):
            raise ParserException(
                f"Unary operator '{op_code}' requires an expression operand.",
                op_loc,
            )
        if op_code in {"+", "-"} and isinstance(operand, astx.LiteralInteger):
            return astx.LiteralInteger(
                -operand.value if op_code == "-" else operand.value, loc=op_loc
            )
        if op_code in {"+", "-"} and isinstance(operand, astx.LiteralFloat):
            value = operand.value
            if op_code == "-":
                value = value.copy_negate()
            return astx.LiteralFloat(value, loc=op_loc)
        unary = astx.UnaryOp(op_code, operand, loc=op_loc)
        unary.type_ = cast(
            astx.ExprType,
            getattr(operand, "type_", astx.ExprType()),
        )
        return unary

    def parse_bin_op_rhs(self, expr_prec: int, lhs: astx.AST) -> astx.AST:
        """
        title: Parse a binary expression rhs.
        parameters:
          expr_prec: Expr prec.
          lhs: Left operand.
        returns: Parsed a binary expression rhs.
        """
        while True:
            cur_prec = self.get_tok_precedence()
            if cur_prec < expr_prec:
                return lhs

            bin_op = cast(str, self.tokens.cur_tok.value)
            if bin_op == "not":
                bin_op = "not in"
            bin_loc = self.tokens.cur_tok.location
            self.tokens.get_next_token()
            if bin_op == "not in":
                self.tokens.get_next_token()

            if bin_op == "|" and self._is_operator("|"):
                following_loc = self.tokens.cur_tok.location
                if (
                    following_loc.line == bin_loc.line
                    and following_loc.col == bin_loc.col + 1
                ):
                    raise ParserException("Use 'or' for logical OR.", bin_loc)
            rhs = self.parse_unary(cur_prec + 1)

            next_prec = self.get_tok_precedence()
            if cur_prec < next_prec:
                rhs = self.parse_bin_op_rhs(cur_prec + 1, rhs)

            if not isinstance(lhs, astx.DataType) or not isinstance(
                rhs,
                astx.DataType,
            ):
                raise ParserException(
                    f"Binary operator '{bin_op}' requires expression "
                    "operands.",
                    bin_loc,
                )
            if (
                bin_op in COMPARISON_OPERATORS
                and self.pending_binary_operator() in COMPARISON_OPERATORS
            ):
                lhs = self.parse_comparison_chain(
                    lhs,
                    cast(OpCodeCompare, bin_op),
                    rhs,
                    bin_loc,
                    cur_prec,
                )
                continue
            lhs = astx.BinaryOp(
                bin_op,
                lhs,
                rhs,
                loc=bin_loc,
            )

    @private
    @typechecked
    def parse_comparison_chain(
        self,
        left: astx.DataType,
        operator: OpCodeCompare,
        right: astx.DataType,
        loc: astx.SourceLocation,
        precedence: int,
    ) -> astx.CompareOp:
        """
        title: Read adjacent comparisons at the current expression level.
        parameters:
          left: First operand.
          operator: First comparison operator.
          right: Second operand, already parsed at tighter precedence.
          loc: Source location of the first comparison operator.
          precedence: Shared precedence of the comparison operators.
        returns: One chain with each operand represented once.
        """
        operators = [operator]
        comparators = [right]
        locations = [loc]
        token = self.tokens.cur_tok
        while (
            spelling := self.pending_binary_operator()
        ) in COMPARISON_OPERATORS:
            self.tokens.get_next_token()
            if spelling == "not in":
                self.tokens.get_next_token()
            operand = self.parse_unary(precedence + 1)
            if precedence < self.get_tok_precedence():
                operand = self.parse_bin_op_rhs(precedence + 1, operand)
            if not isinstance(operand, astx.DataType):
                raise ParserException(
                    f"Binary operator '{token.value}' requires expression "
                    "operands.",
                    token.location,
                )
            operators.append(cast(OpCodeCompare, spelling))
            comparators.append(operand)
            locations.append(token.location)
            token = self.tokens.cur_tok
        return astx.CompareOp(
            left, operators, comparators, loc=loc, operator_locations=locations
        )
