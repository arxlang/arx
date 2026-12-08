"""
title: Declaration parser mixin.
summary: Parse functions, classes, templates, modifiers, and related
  declaration constructs.
"""

from __future__ import annotations

from typing import Literal, cast

import astx

from astx import SourceLocation
from astx.types import AnyType
from irx.typecheck import typechecked
from public import private

from arx.docstrings import validate_docstring
from arx.exceptions import ParserException
from arx.lexer import Token, TokenKind
from arx.parser.base import ParserMixinBase
from arx.parser.state import (
    BINDING_MUTABILITY_MODIFIERS,
    BORROW_OPERATORS,
    CLASS_ALLOWED_MODIFIERS,
    FIELD_ALLOWED_MODIFIERS,
    FUNCTION_ALLOWED_MODIFIERS,
    METHOD_ALLOWED_MODIFIERS,
    MUTABILITY_NAME_MAP,
    SUPPORTED_MODIFIERS,
    VISIBILITY_MODIFIERS,
    VISIBILITY_NAME_MAP,
    ParsedAnnotation,
    ParsedDeclarationPrefixes,
    TypeUseContext,
)


class DeclarationParserMixin(ParserMixinBase):
    """
    title: Declaration parser mixin.
    """

    def is_declaration_start(self) -> bool:
        """
        title: Recognize a same-line name-first declaration.
        returns: 'Result of this operation: recognize a same-line name-first
          declaration.'
        """
        token = self.tokens.cur_tok
        following = self._peek_token()
        return (
            token.kind == TokenKind.identifier
            and following == Token(TokenKind.operator, ":")
            and following.location.line == token.location.line
        )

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
        first = self.tokens.cur_tok
        if self._is_operator("::"):
            raise ParserException(
                "Empty modifier group before '::'.", first.location
            )
        index = self.tokens.position - 1
        tokens = self.tokens.tokens
        names: list[str] = []
        while index < len(tokens):
            token = tokens[index]
            if not allow_layout and token.location.line != first.location.line:
                break
            if allow_layout and token.kind == TokenKind.indent:
                index += 1
                continue
            if token == Token(TokenKind.operator, "::"):
                break
            if token.kind not in {
                TokenKind.identifier,
                TokenKind.kw_var,
                TokenKind.kw_const,
                TokenKind.kw_extern,
            }:
                break
            names.append(cast(str, token.value))
            index += 1
        found_separator = (
            index < len(tokens)
            and tokens[index] == Token(TokenKind.operator, "::")
            and (
                allow_layout
                or tokens[index].location.line == first.location.line
            )
        )
        if not found_separator:
            if first.kind in {
                TokenKind.kw_var,
                TokenKind.kw_const,
                TokenKind.kw_extern,
            }:
                raise ParserException(
                    "Expected '::' after declaration modifiers.",
                    first.location,
                )
            return None
        modifiers: list[str] = []
        for name in names:
            if allow_layout:
                self.skip_callable_layout()
            token = self.tokens.cur_tok
            if name not in SUPPORTED_MODIFIERS:
                raise ParserException(
                    f"unknown modifier '{name}'", token.location
                )
            if name in modifiers:
                raise ParserException(
                    f"duplicate modifier '{name}'", token.location
                )
            modifiers.append(name)
            self.tokens.get_next_token()
        if allow_layout:
            self.skip_callable_layout()
        self._consume_operator("::")
        self._validate_modifier_conflicts(modifiers)
        return ParsedAnnotation(tuple(modifiers), first.location)

    def parse_declaration_head(self) -> tuple[Token, ParsedAnnotation | None]:
        """
        title: Consume a declaration name, colon, and optional modifier group.
        returns: 'Result of this operation: consume a declaration name, colon,
          and optional modifier group.'
        """
        name = self.tokens.cur_tok
        if not self.is_declaration_start():
            raise ParserException(
                "Expected 'name: [modifiers ::] type'.", name.location
            )
        self.tokens.get_next_token()
        self._consume_operator(":")
        return name, self.parse_inline_modifiers()

    def parse_named_declaration(self) -> astx.VariableDeclaration:
        """
        title: Parse a name-first variable declaration without function syntax.
        returns: Parsed a name-first variable declaration without function
          syntax.
        """
        name, modifiers = self.parse_declaration_head()
        if self.tokens.cur_tok.kind == TokenKind.kw_function:
            raise ParserException(
                "Function declarations use 'fn name(...) -> type:'; "
                "put binding modifiers on parameters, not the function name.",
                name.location,
            )
        self._validate_modifier_target(
            modifiers, frozenset({"var", "const"}), "variable"
        )
        return self.parse_var_expr(name, modifiers)

    def _append_argument(
        self,
        args: astx.Arguments,
        arg_name: str,
        arg_type: astx.DataType,
        arg_loc: SourceLocation,
        mutability: astx.MutabilityKind,
        borrow_access: astx.BorrowAccess | None,
    ) -> None:
        """
        title: Append one parsed argument, including an optional default.
        parameters:
          args: Arguments supplied to the operation.
          arg_name: Name of arg.
          arg_type: Type of arg.
          arg_loc: Arg loc.
          mutability: Mutability.
          borrow_access: Explicit parameter borrow mode.
        """
        default = None
        if self._is_operator("="):
            self._consume_operator("=")
            self.skip_callable_layout()
            default = cast(astx.Expr, self.parse_expression())
        if default is None:
            args.append(
                astx.Argument(
                    arg_name,
                    arg_type,
                    mutability=mutability,
                    loc=arg_loc,
                    borrow_access=borrow_access,
                )
            )
            return

        args.append(
            astx.Argument(
                arg_name,
                arg_type,
                default=default,
                mutability=mutability,
                loc=arg_loc,
                borrow_access=borrow_access,
            )
        )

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
        self.tokens.get_next_token()  # eat fn
        self._push_template_scope(template_params)
        try:
            proto = self.parse_prototype(expect_colon=True)
            if template_params:
                astx.set_template_params(proto, template_params)
            body = self.parse_block(
                allow_docstring=True,
                declared_names=tuple(arg.name for arg in proto.args.nodes),
            )
        finally:
            self._pop_template_scope()

        function = astx.FunctionDef(proto, body)
        if template_params:
            astx.set_template_params(function, template_params)
        return function

    def parse_extern(
        self, template_params: tuple[astx.TemplateParam, ...] = ()
    ) -> astx.FunctionPrototype:
        """
        title: Parse an extern declaration.
        parameters:
          template_params: Template parameters declared by the callable.
        returns: Parsed an extern declaration.
        """
        return self.parse_foreign_prototype(template_params, "extern")

    @private
    @typechecked
    def parse_interface_function(
        self, template_params: tuple[astx.TemplateParam, ...] = ()
    ) -> astx.FunctionPrototype:
        """
        title: Parse one bodyless function backed by its package provider.
        parameters:
          template_params: Template parameters on the declaration.
        returns: The foreign prototype requiring a provider.
        """
        prototype = self.parse_foreign_prototype(template_params, "interface")
        prototype.requires_native_provider = True
        return prototype

    @private
    @typechecked
    def parse_foreign_prototype(
        self, template_params: tuple[astx.TemplateParam, ...], kind: str
    ) -> astx.FunctionPrototype:
        """
        title: Parse the common ABI signature after its declaration keyword.
        parameters:
          template_params: Template parameters on the declaration.
          kind: Declaration spelling for diagnostics.
        returns: The parsed foreign prototype.
        """
        self.tokens.get_next_token()
        self._push_template_scope(template_params)
        try:
            prototype = self.parse_prototype(expect_colon=False)
        finally:
            self._pop_template_scope()
        if template_params:
            astx.set_template_params(prototype, template_params)
        if self._is_operator(":"):
            raise ParserException(
                f"{kind} function cannot define a body",
                self.tokens.cur_tok.location,
            )
        setattr(prototype, "is_extern", True)
        return prototype

    def parse_annotation_contract(
        self, prefixes: ParsedDeclarationPrefixes
    ) -> astx.AnnotationContractDecl:
        """
        title: Name the parameter pattern in the preceding template header.
        parameters:
          prefixes: Declared template slots.
        returns: Importable contract with the same slots as a class header.
        """
        loc = self.tokens.cur_tok.location
        self._consume_identifier_value("type")
        self.validate_type_declaration_name("annotation contract")
        name = str(self.tokens.cur_tok.value)
        self._validate_type_alias_name(name)
        self.tokens.get_next_token()
        if (
            self.tokens.cur_tok.kind != TokenKind.eof
            and self.tokens.cur_tok.location.line == loc.line
        ):
            raise ParserException(
                "a named parameter contract ends after its name",
                self.tokens.cur_tok.location,
            )
        return self.parameter_contract(name, prefixes, loc)

    def parameter_contract(
        self,
        name: str,
        prefixes: ParsedDeclarationPrefixes,
        loc: SourceLocation,
    ) -> astx.AnnotationContractDecl:
        """
        title: Bind a declaration name to its header.
        parameters:
          name: Name of the declaration.
          prefixes: Template parameters or alternative patterns.
          loc: Declaration location.
        returns: Reusable or class-local contract.
        """
        patterns = prefixes.patterns or (
            self.class_pattern(prefixes.template_params),
        )
        return astx.AnnotationContractDecl(name, patterns, loc=loc)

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
        class_loc = self.tokens.cur_tok.location
        self.tokens.get_next_token()  # eat class

        if self.tokens.cur_tok.kind != TokenKind.identifier:
            raise ParserException("Parser: Expected class name after 'class'.")

        self.validate_type_declaration_name("class")
        class_name = cast(str, self.tokens.cur_tok.value)
        self.tokens.get_next_token()  # eat class name

        contract: astx.AnnotationContractDecl | astx.AnnotationName | None = (
            None
        )
        if prefixes is not None:
            contract = prefixes.contract or self.parameter_contract(
                class_name, prefixes, prefixes.loc or class_loc
            )
        bases: list[astx.ClassType] = []
        if self._is_operator("("):
            self._consume_operator("(")
            if self._is_operator(")"):
                raise ParserException("Parser: Expected base class name.")

            while True:
                if self.tokens.cur_tok.kind != TokenKind.identifier:
                    raise ParserException("Parser: Expected base class name.")
                target = self.parse_annotation_name()
                if self._is_operator("<"):
                    self.in_annotation_scope = True
                    try:
                        group = self.parse_static_arguments(">")
                    finally:
                        self.in_annotation_scope = False
                    bases.append(
                        astx.SpecializedBase(
                            astx.AnnotationApply(
                                target,
                                group.arguments,
                                labels=group.labels,
                                label_locs=group.label_locs,
                                loc=target.loc,
                                end_loc=group.end_loc,
                            )
                        )
                    )
                else:
                    base = astx.ClassType(".".join(target.parts))
                    base.loc = target.loc
                    bases.append(base)

                if self._is_operator(")"):
                    break

                self._consume_operator(",")

            self._consume_operator(")")

        annotations = (
            self.parse_class_modifiers() if self._is_operator("::") else None
        )
        self._consume_operator(":")
        self.in_annotation_scope = contract is not None or bool(bases)
        try:
            if interface:
                if annotations is not None or bases:
                    raise ParserException(
                        "class interfaces do not support bases or modifiers",
                        class_loc,
                    )
                return self.parse_interface_class(
                    class_name, contract, class_loc
                )
            attributes, methods = self.parse_class_body()
        finally:
            self.in_annotation_scope = False
        declaration = astx.ClassDefStmt(
            class_name,
            bases=bases,
            annotation_contract=contract,
            attributes=attributes,
            methods=methods,
            visibility=self._resolve_visibility(annotations),
            loc=class_loc,
        )
        self._apply_class_modifiers(declaration, annotations)
        return declaration

    @private
    @typechecked
    def parse_interface_class(
        self,
        name: str,
        contract: astx.AnnotationContractDecl | astx.AnnotationName | None,
        loc: SourceLocation,
    ) -> astx.ClassInterfaceDecl:
        """
        title: Read bodyless method declarations at one class indentation.
        parameters:
          name: Class name.
          contract: Local parameter declarations.
          loc: Class declaration location.
        returns: Located class interface.
        """
        token = self.tokens.cur_tok
        if token.kind != TokenKind.indent or token.value <= self.indent_level:
            raise ParserException("expected indented interface methods", loc)
        indent = token.value
        methods: list[astx.FunctionPrototype] = []
        while self.tokens.cur_tok.kind == TokenKind.indent:
            if self.tokens.cur_tok.value < indent:
                break
            if self.tokens.cur_tok.value != indent:
                raise ParserException(
                    "unexpected indentation in class interface"
                )
            self.tokens.get_next_token()
            if not methods and self._is_operator("."):
                self.consume_ellipsis()
                break
            methods.append(self.parse_interface_method())
        return astx.ClassInterfaceDecl(
            name, methods=tuple(methods), annotation_contract=contract, loc=loc
        )

    @private
    @typechecked
    def parse_interface_method(self) -> astx.FunctionPrototype:
        """
        title: Parse one member signature without providing an implementation.
        returns: Method prototype with its receiver and visibility.
        """
        if self.tokens.cur_tok.kind != TokenKind.kw_function:
            raise ParserException(
                "class interfaces accept only bodyless methods"
            )
        self.tokens.get_next_token()
        prototype, receiver, _ = self.parse_callable_signature(is_method=True)
        if self._is_operator(":"):
            raise ParserException(
                "interface methods cannot define bodies", prototype.loc
            )
        prototype.receiver_name = str(receiver.value) if receiver else None
        return prototype

    def parse_class_body(
        self,
    ) -> tuple[list[astx.VariableDeclaration], list[astx.FunctionDef]]:
        """
        title: Parse a class body.
        returns: Parsed a class body.
        """
        start_token = self.tokens.cur_tok
        if start_token.kind != TokenKind.indent:
            raise ParserException(
                "Expected indentation to start a class body."
            )

        cur_indent = start_token.value
        prev_indent = self.indent_level

        if cur_indent <= prev_indent:
            raise ParserException("There is no new class body to be parsed.")

        self.indent_level = cur_indent
        self.tokens.get_next_token()  # eat indentation

        attributes: list[astx.VariableDeclaration] = []
        methods: list[astx.FunctionDef] = []

        while True:
            if self.tokens.cur_tok.kind == TokenKind.indent:
                new_indent = self.tokens.cur_tok.value
                if new_indent < cur_indent:
                    break
                if new_indent > cur_indent:
                    raise ParserException("Indentation not allowed here.")
                self.tokens.get_next_token()
                continue

            if self.tokens.cur_tok.kind == TokenKind.docstring:
                try:
                    validate_docstring(cast(str, self.tokens.cur_tok.value))
                except ValueError as err:
                    raise ParserException(
                        f"Invalid class or member docstring: {err}",
                        code="ARX-PARSE-DOCSTRING-001",
                    ) from err
                self.tokens.get_next_token()
                # Docstrings may be the entire body of a nominal subclass.
                # Unlike declarations they do not consume a trailing newline.
                next_kind = cast(TokenKind, self.tokens.cur_tok.kind)
                if next_kind == TokenKind.eof or (
                    next_kind != TokenKind.indent
                    and self.tokens.cur_tok.location.col <= cur_indent
                ):
                    break
                continue

            prefixes = ParsedDeclarationPrefixes()
            if self._is_operator("@"):
                prefixes = self.parse_declaration_prefixes(
                    body_indent=cur_indent
                )

            if prefixes.decorators:
                raise ParserException(
                    "decorators require a top-level function", prefixes.loc
                )
            if prefixes.patterns:
                if self.tokens.cur_tok.kind != TokenKind.kw_function:
                    raise ParserException(
                        "expected a method after template header", prefixes.loc
                    )
                methods.append(self.parse_pack_callable(prefixes, method=True))
            elif self.tokens.cur_tok.kind == TokenKind.kw_function:
                methods.append(
                    self.parse_method_decl(prefixes.template_params)
                )
            elif self._is_operator("*"):
                spread = self.parse_shape_argument()
                if not (
                    self.in_annotation_scope
                    and isinstance(spread, astx.AnnotationSpread)
                    and spread.named
                ):
                    raise ParserException(
                        "class field expansion requires a named schema pack",
                        spread.loc,
                    )
                attributes.append(
                    astx.VariableDeclaration(
                        spread.name,
                        spread,
                        loc=spread.loc,
                        mutability=astx.MutabilityKind.mutable,
                    )
                )
            elif self.is_declaration_start():
                if prefixes.template_params:
                    raise ParserException(
                        "template parameter blocks are only allowed "
                        "before functions or methods"
                    )
                name_token, modifiers = self.parse_declaration_head()
                if (
                    cast(TokenKind, self.tokens.cur_tok.kind)
                    == TokenKind.kw_function
                ):
                    raise ParserException(
                        "Method declarations use 'fn name(...) -> type:'.",
                        name_token.location,
                    )
                attributes.append(self.parse_field_decl(name_token, modifiers))
            else:
                raise ParserException(
                    "Expected a field or 'fn name(...)' method declaration "
                    "in class body.",
                    self.tokens.cur_tok.location,
                )

            while self._is_operator(";"):
                self.tokens.get_next_token()

            if cast(TokenKind, self.tokens.cur_tok.kind) != TokenKind.indent:
                break

        self.indent_level = prev_indent
        return attributes, methods

    def parse_field_decl(
        self,
        name_token: Token,
        modifiers: ParsedAnnotation | None = None,
    ) -> astx.VariableDeclaration:
        """
        title: Parse one class field declaration.
        parameters:
          name_token: Name token.
          modifiers: Modifiers.
        returns: Parsed one class field declaration.
        """
        field_loc = name_token.location
        self._validate_modifier_target(
            modifiers, FIELD_ALLOWED_MODIFIERS, "field"
        )
        name = cast(str, name_token.value)
        field_type = self.parse_type(type_context=TypeUseContext.FIELD)

        initializer: astx.Expr | None = None
        if self._is_operator("="):
            self._consume_operator("=")
            initializer = cast(astx.Expr, self.parse_expression())

        if isinstance(field_type, astx.InferredType) and initializer is None:
            raise ParserException(
                f"Inferred field '{name}' requires an explicit initializer.",
                field_loc,
            )
        mutability = self.resolve_binding_mutability(modifiers)
        visibility = self._resolve_visibility(modifiers)
        if initializer is None:
            field = astx.VariableDeclaration(
                name,
                field_type,
                mutability=mutability,
                visibility=visibility,
                loc=field_loc,
            )
        else:
            field = astx.VariableDeclaration(
                name,
                field_type,
                mutability=mutability,
                visibility=visibility,
                value=initializer,
                loc=field_loc,
            )
        self._apply_field_modifiers(field, modifiers)
        return field

    def parse_pack_callable(
        self, prefixes: ParsedDeclarationPrefixes, *, method: bool = False
    ) -> astx.FunctionDef:
        """
        title: Parse a callable whose explicit template arguments follow
          one pattern.
        parameters:
          prefixes: Header containing the local parameter pattern.
          method: Whether the declaration is inside a class.
        returns: Function definition with its local pattern.
        """
        if len(prefixes.patterns) != 1:
            raise ParserException(
                "runtime alternatives require a class", prefixes.loc
            )
        params = astx.pattern_parameters(prefixes.patterns[0])
        previous = self.in_annotation_scope
        self.in_annotation_scope = True
        try:
            parse = self.parse_method_decl if method else self.parse_function
            function = parse(params)
        finally:
            self.in_annotation_scope = previous
        function.prototype.template_contract = astx.AnnotationContractDecl(
            function.name, prefixes.patterns, loc=prefixes.loc or function.loc
        )
        return function

    def parse_method_decl(
        self,
        template_params: tuple[astx.TemplateParam, ...] = (),
    ) -> astx.FunctionDef:
        """
        title: Parse one class method declaration.
        parameters:
          template_params: Template parameters declared by the callable.
        returns: Parsed one class method declaration.
        """
        method_loc = self.tokens.cur_tok.location
        self.tokens.get_next_token()  # eat fn
        self._push_template_scope(template_params)
        try:
            prototype, receiver, modifiers = self.parse_callable_signature(
                is_method=True
            )
            if template_params and (
                self._has_modifier(modifiers, "abstract")
                or self._has_modifier(modifiers, "extern")
            ):
                raise ParserException(
                    "template methods must define a body", prototype.loc
                )
            if template_params:
                astx.set_template_params(prototype, template_params)
            receiver_name = cast(str, receiver.value) if receiver else None
            prototype.receiver_name = receiver_name
            declared_names = tuple(arg.name for arg in prototype.args.nodes)
            if receiver_name is not None:
                declared_names = (receiver_name, *declared_names)

            if self._is_operator(":"):
                if self._has_modifier(modifiers, "extern"):
                    raise ParserException("extern method cannot define a body")
                self._consume_operator(":")
                if self._has_modifier(modifiers, "abstract"):
                    body = self.parse_block(
                        allow_docstring=True,
                        declared_names=declared_names,
                    )
                    if body.nodes:
                        raise ParserException(
                            "abstract method body may only contain a docstring"
                        )
                else:
                    body = self.parse_block(
                        allow_docstring=True,
                        declared_names=declared_names,
                    )
            elif not (
                self._has_modifier(modifiers, "abstract")
                or self._has_modifier(modifiers, "extern")
            ):
                raise ParserException(
                    "method declaration without a body requires "
                    "'abstract' or 'extern'"
                )
            else:
                body = astx.Block()
        finally:
            self._pop_template_scope()

        method = astx.FunctionDef(prototype, body, loc=method_loc)
        if template_params:
            astx.set_template_params(method, template_params)
        return method

    def parse_declaration_prefixes(
        self,
        *,
        body_indent: int | None = None,
    ) -> ParsedDeclarationPrefixes:
        """
        title: Parse declaration prefixes that precede one declaration.
        parameters:
          body_indent: Body indent.
        returns: Parsed declaration prefixes that precede one declaration.
        """
        prefixes = ParsedDeclarationPrefixes()

        while self._is_operator("@"):
            prefix = self.parse_declaration_prefix()
            if prefixes.loc is not None and (
                prefix.contract is not None or prefixes.contract is not None
            ):
                raise ParserException(
                    "a contract reference must be the only class header",
                    prefix.loc,
                )
            if prefix.contract is not None:
                prefixes.contract = prefix.contract
            if prefix.patterns or prefix.template_params:
                if prefixes.patterns or prefixes.template_params:
                    raise ParserException(
                        "duplicate template parameter block", prefix.loc
                    )
                prefixes.patterns = prefix.patterns
                prefixes.template_params = prefix.template_params

            if prefix.decorators:
                prefixes.decorators += prefix.decorators

            prefixes.loc = prefix.loc
            prefixes.description = prefix.description

            if self.tokens.cur_tok.kind == TokenKind.eof:
                raise ParserException(
                    f"{prefix.description} must be followed by a declaration"
                )
            if prefix.loc is not None and (
                self.tokens.cur_tok.location.line
                == (prefix.loc.end_line or prefix.loc.line)
            ):
                raise ParserException(
                    f"{prefix.description} must appear on its own line "
                    "before a declaration"
                )

            if body_indent is None or (
                self.tokens.cur_tok.kind != TokenKind.indent
            ):
                continue

            next_indent = self.tokens.cur_tok.value
            if next_indent < body_indent:
                raise ParserException(
                    f"{prefix.description} must be followed by a declaration"
                )
            if next_indent > body_indent:
                raise ParserException("Indentation not allowed here.")
            self.tokens.get_next_token()

        if prefixes.contract is not None and (
            body_indent is not None
            or self.tokens.cur_tok.kind != TokenKind.kw_class
        ):
            raise ParserException(
                "a contract reference requires a class declaration",
                prefixes.loc,
            )
        return prefixes

    def parse_declaration_prefix(self) -> ParsedDeclarationPrefixes:
        """
        title: Parse one declaration prefix.
        returns: Parsed one declaration prefix.
        """
        next_token = self._peek_token()
        if next_token == Token(TokenKind.operator, "["):
            raise ParserException(
                "use @<...> for template parameters or :: for modifiers",
                next_token.location,
            )
        if next_token == Token(TokenKind.operator, "<"):
            return self.parse_template_header()

        if next_token == Token(TokenKind.operator, "{"):
            location = self.tokens.cur_tok.location
            self.tokens.get_next_token()
            self._consume_operator("{")
            contract = self.parse_annotation_name()
            self._consume_operator("}")
            return ParsedDeclarationPrefixes(
                contract=contract,
                loc=location,
                description="contract reference",
            )

        if next_token.kind == TokenKind.identifier:
            location = self.tokens.cur_tok.location
            self.tokens.get_next_token()
            name = self.tokens.cur_tok
            self.tokens.get_next_token()
            return ParsedDeclarationPrefixes(
                decorators=(
                    astx.Identifier(cast(str, name.value), loc=name.location),
                ),
                loc=location,
                description="function decorator",
            )

        raise ParserException(
            "Expected '<', '{', or a decorator name after '@'.",
            next_token.location,
        )

    @typechecked
    def parse_template_header(self) -> ParsedDeclarationPrefixes:
        """
        title: Parse one template header with an optional runtime layout.
        returns: Declaration prefix with the full header location.
        """
        prefix = self.tokens.cur_tok.location
        header = astx.SourceLocation(
            prefix.line, prefix.col, source_name=prefix.source_name
        )
        self._consume_operator("@")
        previous = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        marker = None
        try:
            self._consume_operator("<")
            entries = self.parse_template_entries(header, ">")
            if self._is_operator("|"):
                self._consume_operator("|")
                loc = self.tokens.cur_tok.location
                self.consume_ellipsis()
                marker = astx.AnnotationSlot(None, "...", "required", loc)
                if self._is_operator(","):
                    self._consume_operator(",")
                if not self._is_operator(">"):
                    raise ParserException(
                        "'| ...' must end the template header",
                        self.tokens.cur_tok.location,
                    )
            end = self.tokens.cur_tok.location
        finally:
            self.tokens.ignore_indentation = previous
        self._consume_operator(">")
        if self._is_operator("|"):
            raise ParserException(
                "'|' must be inside a single template header",
                self.tokens.cur_tok.location,
            )
        header.end_line = end.line
        header.end_col = end.col + 1
        result = ParsedDeclarationPrefixes(
            loc=header, description="template parameter block"
        )
        if marker is not None:
            static = self.class_pattern(entries)
            runtime = astx.AnnotationPattern((*static.slots[:-1], marker))
            result.patterns = (static, runtime)
        elif all(isinstance(p, astx.TemplateParam) for p in entries):
            result.template_params = cast(
                tuple[astx.TemplateParam, ...], entries
            )
        else:
            result.patterns = (self.class_pattern(entries),)
        return result

    @private
    @typechecked
    def class_pattern(
        self, entries: tuple[astx.TemplateParam | astx.AnnotationSlot, ...]
    ) -> astx.AnnotationPattern:
        """
        title: Convert class parameters into a locally owned pattern.
        parameters:
          entries: Parameters and groups in declaration order.
        returns: Class annotation slots.
        """
        return astx.AnnotationPattern(
            tuple(
                self.class_slot(p) if isinstance(p, astx.TemplateParam) else p
                for p in entries
            )
        )

    @private
    @typechecked
    def class_slot(
        self,
        param: astx.TemplateParam,
        *,
        named: bool = False,
        cardinality: Literal["required", "*", "+"] = "required",
    ) -> astx.AnnotationSlot:
        """
        title: Classify a local parameter by kind and cardinality.
        parameters:
          param: Named parameter and its declared bound.
          named: Whether each entry requires a label.
          cardinality: Allowed number of arguments.
        returns: Located parameter slot.
        """
        bound = param.bound
        if isinstance(bound, astx.AnnotationApply) and bound.target.parts == (
            "Value",
        ):
            if named or len(bound.arguments) != 1 or bound.labels != (None,):
                raise ParserException(
                    "Value requires one type in a positional slot", param.loc
                )
            return astx.AnnotationSlot(
                param.name,
                "Value",
                cardinality,
                param.loc,
                value_type=bound.arguments[0],
                bound_loc=param.bound_loc,
            )
        return astx.AnnotationSlot(
            param.name,
            "Field" if named else "Any",
            cardinality,
            param.loc,
            bound=bound,
            bound_loc=param.bound_loc,
        )

    @private
    @typechecked
    def parse_template_entries(
        self, header: SourceLocation, close: Literal[">", "]"]
    ) -> tuple[astx.TemplateParam | astx.AnnotationSlot, ...]:
        """
        title: Parse local parameters in an angle header or nested group.
        parameters:
          header: Location shared by the parameter declarations.
          close: Closing delimiter of this group.
        returns: Local parameters and nested groups in order.
        """
        if self._is_operator(close):
            raise ParserException(
                "empty template parameter block is not allowed",
                self.tokens.cur_tok.location,
            )
        entries: list[astx.TemplateParam | astx.AnnotationSlot] = []
        seen: set[str] = set()
        while not self._is_operator(close):
            token = self.tokens.cur_tok
            if self._is_operator("["):
                self._consume_operator("[")
                pattern = self.class_pattern(
                    self.parse_template_entries(header, "]")
                )
                self._consume_operator("]")
                entries.append(
                    astx.AnnotationSlot(
                        None,
                        "Group",
                        "required",
                        token.location,
                        pattern.slots,
                    )
                )
            else:
                named = False
                pack = self._is_operator("*")
                if pack:
                    self._consume_operator("*")
                    named = self._is_operator("*")
                    if named:
                        self._consume_operator("*")
                if self.tokens.cur_tok.kind != TokenKind.identifier:
                    raise ParserException(
                        "Parser: Expected template parameter name.",
                        self.tokens.cur_tok.location,
                    )
                self.validate_type_declaration_name("template parameter")
                param_name = cast(str, self.tokens.cur_tok.value)
                param_loc = self.tokens.cur_tok.location
                if param_name in seen:
                    raise ParserException(
                        f"duplicate template parameter '{param_name}'",
                        param_loc,
                    )
                seen.add(param_name)
                self.tokens.get_next_token()
                bound_loc = None
                bound: astx.DataType
                if self._is_operator(":"):
                    self._consume_operator(":")
                    bound_loc = self.tokens.cur_tok.location
                    bound = self.parse_type(
                        allow_template_vars=False,
                        allow_union=True,
                        type_context=TypeUseContext.TEMPLATE_BOUND,
                    )
                else:
                    bound = astx.UniversalTypeBound()
                param = astx.TemplateParam(
                    param_name,
                    bound,
                    loc=param_loc,
                    header_loc=header,
                    bound_loc=bound_loc,
                )
                if pack:
                    minimum = self._is_operator("+")
                    if minimum:
                        self._consume_operator("+")
                    entries.append(
                        self.class_slot(
                            param,
                            named=named,
                            cardinality="+" if minimum else "*",
                        )
                    )
                    if minimum and close == ">" and self._is_operator("|"):
                        break
                else:
                    entries.append(param)
            if not self._is_operator(close):
                self._consume_operator(",")
        return tuple(entries)

    def parse_class_modifiers(self) -> ParsedAnnotation:
        """
        title: Parse a class modifier tail between the double and single colon.
        returns: Validated class modifiers in declaration order.
        """
        loc = self.tokens.cur_tok.location
        self._consume_operator("::")
        names: list[str] = []
        while not self._is_operator(":"):
            token = self.tokens.cur_tok
            name = str(token.value)
            if name not in CLASS_ALLOWED_MODIFIERS:
                raise ParserException(
                    f"invalid class modifier '{name}'", token.location
                )
            if name in names:
                raise ParserException(
                    f"duplicate modifier '{name}'", token.location
                )
            names.append(name)
            self.tokens.get_next_token()
        if not names:
            raise ParserException("empty class modifier group", loc)
        self._validate_modifier_conflicts(names)
        return ParsedAnnotation(tuple(names), loc)

    def _validate_modifier_conflicts(
        self,
        modifiers: list[str],
    ) -> None:
        """
        title: Validate duplicate-group modifier conflicts.
        parameters:
          modifiers: Modifiers.
        """
        visibility = [
            name for name in modifiers if name in VISIBILITY_MODIFIERS
        ]
        if len(visibility) > 1:
            raise ParserException(
                "conflicting visibility modifiers "
                f"'{visibility[0]}' and '{visibility[1]}'"
            )

        mutability = [
            name for name in modifiers if name in BINDING_MUTABILITY_MODIFIERS
        ]
        if len(mutability) > 1:
            raise ParserException(
                "conflicting mutability modifiers "
                f"'{mutability[0]}' and '{mutability[1]}'"
            )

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
        if modifiers is None:
            return

        for modifier in modifiers.modifiers:
            if modifier not in allowed:
                raise ParserException(
                    f"{target} cannot use '{modifier}'", modifiers.loc
                )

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
        if modifiers is None:
            return False
        return expected in modifiers.modifiers

    def _resolve_visibility(
        self,
        modifiers: ParsedAnnotation | None,
    ) -> astx.VisibilityKind:
        """
        title: Resolve class/member visibility defaults.
        parameters:
          modifiers: Modifiers.
        returns: Resolved class/member visibility defaults.
        """
        if modifiers is None:
            return astx.VisibilityKind.public
        for modifier in modifiers.modifiers:
            if modifier in VISIBILITY_MODIFIERS:
                return VISIBILITY_NAME_MAP[modifier]
        return astx.VisibilityKind.public

    def _explicit_visibility(
        self,
        modifiers: ParsedAnnotation | None,
    ) -> astx.VisibilityKind | None:
        """
        title: Return explicit visibility when one was written.
        parameters:
          modifiers: Modifiers.
        returns: Explicit visibility when one was written.
        """
        if modifiers is None:
            return None
        for modifier in modifiers.modifiers:
            if modifier in VISIBILITY_MODIFIERS:
                return VISIBILITY_NAME_MAP[modifier]
        return None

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
        if modifiers is None:
            return astx.MutabilityKind.mutable
        for modifier in modifiers.modifiers:
            if modifier in BINDING_MUTABILITY_MODIFIERS:
                return MUTABILITY_NAME_MAP[modifier]
        return astx.MutabilityKind.mutable

    def _explicit_field_mutability(
        self,
        modifiers: ParsedAnnotation | None,
    ) -> astx.MutabilityKind | None:
        """
        title: Return explicit field mutability when one was written.
        parameters:
          modifiers: Modifiers.
        returns: Explicit field mutability when one was written.
        """
        if modifiers is None:
            return None
        for modifier in modifiers.modifiers:
            if modifier in BINDING_MUTABILITY_MODIFIERS:
                return MUTABILITY_NAME_MAP[modifier]
        return None

    def _apply_class_modifiers(
        self,
        declaration: astx.ClassDefStmt,
        modifiers: ParsedAnnotation | None,
    ) -> None:
        """
        title: Attach explicit class modifier metadata to the IRx node.
        parameters:
          declaration: Declaration being processed.
          modifiers: Modifiers.
        """
        explicit_visibility = self._explicit_visibility(modifiers)
        if explicit_visibility is not None:
            setattr(declaration, "explicit_visibility", explicit_visibility)
        if self._has_modifier(modifiers, "abstract"):
            setattr(declaration, "is_abstract", True)
            setattr(declaration, "explicit_is_abstract", True)

    def _apply_field_modifiers(
        self,
        declaration: astx.VariableDeclaration,
        modifiers: ParsedAnnotation | None,
    ) -> None:
        """
        title: Attach explicit field modifier metadata to the IRx node.
        parameters:
          declaration: Declaration being processed.
          modifiers: Modifiers.
        """
        explicit_visibility = self._explicit_visibility(modifiers)
        if explicit_visibility is not None:
            setattr(declaration, "explicit_visibility", explicit_visibility)
        explicit_mutability = self._explicit_field_mutability(modifiers)
        if explicit_mutability is not None:
            setattr(declaration, "explicit_mutability", explicit_mutability)
        if self._has_modifier(modifiers, "static"):
            setattr(declaration, "is_static", True)
            setattr(declaration, "explicit_is_static", True)

    def apply_callable_modifiers(
        self,
        prototype: astx.FunctionPrototype,
        modifiers: ParsedAnnotation | None,
    ) -> None:
        """
        title: Attach callable declaration policies without qualifying the
          return type.
        parameters:
          prototype: Prototype.
          modifiers: Modifiers.
        """
        prototype.visibility = self._resolve_visibility(modifiers)
        explicit_visibility = self._explicit_visibility(modifiers)
        if explicit_visibility is not None:
            setattr(
                prototype,
                "explicit_visibility",
                explicit_visibility,
            )
        if self._has_modifier(modifiers, "static"):
            setattr(prototype, "is_static", True)
            setattr(prototype, "explicit_is_static", True)
        if self._has_modifier(modifiers, "abstract"):
            setattr(prototype, "is_abstract", True)
            setattr(prototype, "explicit_is_abstract", True)
        if self._has_modifier(modifiers, "extern"):
            setattr(prototype, "is_extern", True)
            setattr(prototype, "explicit_is_extern", True)

    def skip_callable_layout(self) -> None:
        """
        title: Consume continuation markers inside an unfinished signature.
        summary: Never change indent_level. Body indentation is relative
          to the fn declaration, not the last continuation line. Callers
          stop using this helper after the return type, except for a pending
          body colon.
        """
        while self.tokens.cur_tok.kind == TokenKind.indent:
            self.tokens.get_next_token()

    def parse_callable_signature(
        self, *, is_method: bool = False
    ) -> tuple[astx.FunctionPrototype, Token | None, ParsedAnnotation | None]:
        """
        title: Parse callable arguments, declaration modifiers, and return
          type.
        summary: Parenthesized parameters and the return tail may span lines.
          The modifier group belongs to the callable, not the returned value.
          Keep the next member's indentation intact for bodyless declarations.
        parameters:
          is_method: Whether is method.
        returns: Parsed callable arguments, declaration modifiers, and return
          type.
        """
        name_token = self.tokens.cur_tok
        if name_token.kind != TokenKind.identifier:
            target = "method" if is_method else "function"
            raise ParserException(
                f"Parser: Expected {target} name in prototype",
                name_token.location,
            )
        self.tokens.get_next_token()
        self.skip_callable_layout()
        self._consume_operator("(")
        self.skip_callable_layout()
        args = astx.Arguments()
        receiver: Token | None = None
        first = True
        seen_pack: str | None = None
        while not self._is_operator(")"):
            pack = None
            if self._is_operator("*"):
                self._consume_operator("*")
                pack = "*"
                if self._is_operator("*"):
                    self._consume_operator("*")
                    pack = "**"
                if not self.in_annotation_scope or seen_pack in ("**", pack):
                    raise ParserException(
                        "invalid parameter pack", self.tokens.cur_tok.location
                    )
                seen_pack = pack
            elif seen_pack is not None:
                raise ParserException(
                    "parameter packs must finish the signature",
                    self.tokens.cur_tok.location,
                )
            token = self.tokens.cur_tok
            if token.kind != TokenKind.identifier:
                raise ParserException(
                    "Parser: Expected argument name", token.location
                )
            self.tokens.get_next_token()
            self.skip_callable_layout()
            if (
                is_method
                and first
                and pack is None
                and token.value == "self"
                and not self._is_operator(":")
            ):
                receiver = token
            else:
                if not self._is_operator(":"):
                    raise ParserException(
                        "Parser: Expected type annotation for argument "
                        f"'{token.value}'.",
                        token.location,
                    )
                self._consume_operator(":")
                self.skip_callable_layout()
                arg_modifiers = self.parse_inline_modifiers(allow_layout=True)
                self._validate_modifier_target(
                    arg_modifiers, frozenset({"var", "const"}), "parameter"
                )
                self.skip_callable_layout()
                type_token = self.tokens.cur_tok
                borrow_access = (
                    BORROW_OPERATORS.get(cast(str, type_token.value))
                    if type_token.kind == TokenKind.operator
                    else None
                )
                if borrow_access is not None:
                    self.tokens.get_next_token()
                    self.skip_callable_layout()
                arg_type = self.parse_type(
                    allow_union=True, type_context=TypeUseContext.PARAMETER
                )
                self.skip_callable_layout()
                if borrow_access is not None and arg_modifiers is not None:
                    raise ParserException(
                        "Borrowed parameters have a fixed binding.",
                        arg_modifiers.loc,
                    )
                self._append_argument(
                    args,
                    cast(str, token.value),
                    arg_type,
                    token.location,
                    (
                        astx.MutabilityKind.constant
                        if borrow_access is not None
                        else self.resolve_binding_mutability(arg_modifiers)
                    ),
                    borrow_access,
                )
                if pack is not None:
                    arg = args.nodes[-1]
                    if (
                        not isinstance(
                            arg.type_,
                            (astx.AnnotationName, astx.TemplateTypeVar),
                        )
                        or arg.borrow_access is not None
                        or not isinstance(arg.default, astx.Undefined)
                    ):
                        raise ParserException(
                            "a pack requires a named annotation group",
                            token.location,
                        )
                    arg.pack = pack
            first = False
            self.skip_callable_layout()
            if not self._is_operator(","):
                break
            self._consume_operator(",")
            self.skip_callable_layout()
        self._consume_operator(")")
        self.skip_callable_layout()
        if not self._is_operator("->"):
            raise ParserException(
                "Parser: Expected return type annotation with '->'.",
                self.tokens.cur_tok.location,
            )
        self._consume_operator("->")
        self.skip_callable_layout()
        modifiers = self.parse_inline_modifiers(allow_layout=True)
        self._validate_modifier_target(
            modifiers,
            METHOD_ALLOWED_MODIFIERS
            if is_method
            else FUNCTION_ALLOWED_MODIFIERS,
            "method" if is_method else "function",
        )
        if receiver is not None and self._has_modifier(modifiers, "static"):
            raise ParserException(
                "static method cannot declare implicit receiver 'self'",
                receiver.location,
            )
        self.skip_callable_layout()
        return_type = self.parse_type(
            allow_union=True, type_context=TypeUseContext.RETURN
        )
        prototype = astx.FunctionPrototype(
            cast(str, name_token.value),
            args,
            cast(AnyType, return_type),
            loc=name_token.location,
        )
        self.apply_callable_modifiers(prototype, modifiers)
        # Only a colon may consume layout after the completed type. Otherwise
        # a bodyless method/extern must leave its next sibling's line marker.
        if (
            self.tokens.cur_tok.kind == TokenKind.indent
            and self._peek_token() == Token(TokenKind.operator, ":")
        ):
            self.tokens.get_next_token()
        return prototype, receiver, modifiers

    def parse_prototype(self, expect_colon: bool) -> astx.FunctionPrototype:
        """
        title: Parse function/extern prototypes with declaration modifiers.
        parameters:
          expect_colon: Whether to use expect colon.
        returns: Parsed function/extern prototypes with declaration modifiers.
        """
        prototype, _, _ = self.parse_callable_signature()
        if expect_colon:
            self._consume_operator(":")
        return prototype
