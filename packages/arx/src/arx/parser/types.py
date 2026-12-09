"""
title: Type parser mixin.
summary: Parse type annotations and synthesize default values for
  typed declarations.
attributes:
  _BUILTIN_TYPE_MAP: Builtin type map.
"""

from __future__ import annotations

import copy

from typing import Literal, cast

import astx

from irx.analysis.types import normalize_nullable_shorthand
from irx.builtins.collections.column_types import column_arrow_type
from irx.typecheck import typechecked
from public import private

from arx import builtins
from arx.dataframe import (
    is_dataframe_type,
    series_type,
)
from arx.exceptions import ParserException
from arx.lexer import TokenKind
from arx.parser.base import ParserMixinBase
from arx.parser.state import TypeUseContext
from arx.tensor import (
    binding_from_type,
    default_value,
    is_tensor_type,
)

_BUILTIN_TYPE_MAP: dict[str, astx.DataType] = {
    "i8": astx.Int8(),
    "i16": astx.Int16(),
    "i32": astx.Int32(),
    "i64": astx.Int64(),
    "u8": astx.UInt8(),
    "u16": astx.UInt16(),
    "u32": astx.UInt32(),
    "u64": astx.UInt64(),
    "int8": astx.Int8(),
    "int16": astx.Int16(),
    "int32": astx.Int32(),
    "int64": astx.Int64(),
    "f16": astx.Float16(),
    "f32": astx.Float32(),
    "f64": astx.Float64(),
    "float16": astx.Float16(),
    "float32": astx.Float32(),
    "float64": astx.Float64(),
    "bool": astx.Boolean(),
    "boolean": astx.Boolean(),
    "none": astx.NoneType(),
    "file": astx.ClassType("File", module_key=builtins.BUILTIN_FILE_MODULE),
    "bytes": astx.Bytes(),
    "range": astx.RangeType(),
    "str": astx.String(),
    "string": astx.String(),
    "char": astx.Int8(),
    "datetime": astx.DateTime(),
    "timestamp": astx.Timestamp(),
    "date": astx.Date(),
    "time": astx.Time(),
}

COLUMN_TYPE_NAMES = {
    "decimal128",
    "decimal256",
    "arrow_list",
    "large_list",
    "fixed_list",
    "dictionary",
    "binary",
    "large_binary",
    "large_string",
    "arrow_struct",
    "arrow_map",
}

_BUILTIN_TYPE_NAMES = (
    frozenset(_BUILTIN_TYPE_MAP)
    | frozenset(COLUMN_TYPE_NAMES)
    | frozenset(
        {
            "Callable",
            "tuple",
            "sequence",
            "series",
            "nullable",
            "auto",
        }
    )
)


class TypeParserMixin(ParserMixinBase):
    """
    title: Type parser mixin.
    """

    def validate_type_declaration_name(self, target: str) -> None:
        """
        title: Reject contextual type names in declarations.
        summary: Auto remains a contextual value identifier, but cannot name
          a class, type alias, or template parameter because type positions
          interpret it as an inference request. Callable is a builtin type.
        parameters:
          target: Destination of the operation.
        """
        if self.tokens.cur_tok.value == "auto":
            raise ParserException(
                f"'auto' is reserved for type inference and cannot name "
                f"a {target}; choose another name.",
                self.tokens.cur_tok.location,
                code="ARX-PARSE-TYPE-NAME-001",
            )
        if self.tokens.cur_tok.value == "Callable":
            raise ParserException(
                f"Callable cannot name a {target}; it is a builtin type.",
                self.tokens.cur_tok.location,
            )

        if target == "template parameter" and (
            self.tokens.cur_tok.value in _BUILTIN_TYPE_NAMES
            or self.tokens.cur_tok.value in self.builtin_type_bindings
        ):
            raise ParserException(
                "template parameter conflicts with a builtin type",
                self.tokens.cur_tok.location,
            )

    def is_type_alias_decl_start(self) -> bool:
        """
        title: Return whether the current token starts a type alias.
        returns: Whether the current token starts a type alias.
        """
        return (
            self._is_identifier_value(builtins.BUILTIN_TYPE)
            and self._peek_token().kind == TokenKind.identifier
        )

    def _clone_type_for_alias(self, alias_name: str) -> astx.DataType:
        """
        title: Return a cloned target type for one alias reference.
        parameters:
          alias_name: Name of alias.
        returns: A cloned target type for one alias reference.
        """
        type_ = copy.deepcopy(self.type_aliases[alias_name])
        if isinstance(type_, astx.UnionType):
            type_.alias_name = type_.alias_name or alias_name
            return type_
        setattr(type_, "alias_name", alias_name)
        return type_

    def _validate_type_alias_name(self, alias_name: str) -> None:
        """
        title: Validate one type alias declaration name.
        parameters:
          alias_name: Name of alias.
        """
        if alias_name in self.type_aliases:
            raise ParserException(
                f"Parser: Duplicate type alias '{alias_name}'."
            )
        if alias_name in _BUILTIN_TYPE_NAMES:
            raise ParserException(
                f"Parser: Type alias '{alias_name}' shadows a built-in type."
            )
        if builtins.is_builtin(alias_name):
            raise ParserException(
                f"Parser: Type alias '{alias_name}' shadows a built-in."
            )
        if alias_name in self.known_class_names:
            raise ParserException(
                f"Parser: Type alias '{alias_name}' shadows a class."
            )

    @private
    @typechecked
    def parse_annotation_name(self) -> astx.AnnotationName:
        """
        title: Read a qualified annotation name.
        returns: Located annotation path.
        """
        loc = self.tokens.cur_tok.location
        parts: list[str] = []
        while True:
            if self.tokens.cur_tok.kind != TokenKind.identifier:
                raise ParserException(
                    "Expected an annotation name", self.tokens.cur_tok.location
                )
            parts.append(str(self.tokens.cur_tok.value))
            self.tokens.get_next_token()
            if not self._is_operator("."):
                return astx.AnnotationName(
                    tuple(parts), loc=loc, module_only=True
                )
            self._consume_operator(".")

    @private
    @typechecked
    def parse_annotation_application(
        self, target: astx.AnnotationName
    ) -> astx.AnnotationApply:
        """
        title: Preserve ordered arguments and the closing bracket.
        parameters:
          target: Qualified class name.
        returns: Located annotation application.
        """
        group = self.parse_static_arguments("]")
        return astx.AnnotationApply(
            target,
            group.arguments,
            labels=group.labels,
            label_locs=group.label_locs,
            loc=(
                group.loc
                if ".".join(target.parts) in self.dataframe_names
                and target.parts[0] not in self.known_class_names
                else target.loc
            ),
            end_loc=group.end_loc,
        )

    @typechecked
    def parse_static_arguments(self, close: str) -> astx.AnnotationGroup:
        """
        title: Parse static arguments for a type, base or call.
        parameters:
          close: Closing bracket or angle delimiter.
        returns: Located group with ordered names and arguments.
        """
        loc = self.tokens.cur_tok.location
        previous = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        arguments: list[astx.DataType] = []
        labels: list[str | None] = []
        locations = []
        try:
            self._consume_operator("<" if close == ">" else "[")
            while not self._is_operator(close):
                label = None
                start = self.tokens.cur_tok.location
                if (
                    self.tokens.cur_tok.kind == TokenKind.identifier
                    and self._peek_token().value == ":"
                ):
                    label = str(self.tokens.cur_tok.value)
                    self.tokens.get_next_token()
                    self._consume_operator(":")
                labels.append(label)
                item = self.parse_shape_argument(angle=close == ">")
                locations.append(start if label is not None else None)
                arguments.append(item)
                if self._is_operator(close):
                    break
                self._consume_operator(",")
        finally:
            self.tokens.ignore_indentation = previous
        end = self.tokens.cur_tok.location
        self._consume_operator(close)
        return astx.AnnotationGroup(
            tuple(arguments),
            tuple(labels),
            loc=loc,
            end_loc=end,
            label_locs=tuple(locations),
        )

    def parse_shape_argument(self, *, angle: bool = False) -> astx.DataType:
        """
        title: Read a type, group, compile-time integer or quoted projection
          key.
        parameters:
          angle: Whether this is an explicit call or base argument.
        returns: Argument at this position.
        """
        loc = self.tokens.cur_tok.location
        if self._is_operator("."):
            self.consume_ellipsis()
            return astx.AnnotationEllipsis(loc=loc)
        if self._is_operator("*"):
            self._consume_operator("*")
            named = self._is_operator("*")
            if named:
                self._consume_operator("*")
            loc = copy.copy(loc)
            name = self.parse_binder_reference(loc)
            return astx.AnnotationSpread(name, named, loc=loc)
        if not angle and self.tokens.cur_tok.kind == TokenKind.string_literal:
            literal = astx.LiteralString(
                str(self.tokens.cur_tok.value), loc=loc
            )
            self.tokens.get_next_token()
            return literal
        if self._is_operator("["):
            return self.parse_static_arguments("]")
        if (
            self.tokens.cur_tok.kind == TokenKind.int_literal
            or self._is_operator("-")
        ):
            sign = 1
            if self._is_operator("-"):
                self._consume_operator("-")
                sign = -1
            if self.tokens.cur_tok.kind != TokenKind.int_literal:
                raise ParserException("expected an integer literal", loc)
            number = sign * cast(int, self.tokens.cur_tok.value)
            self.tokens.get_next_token()
            return astx.LiteralInteger(number, loc=loc)
        item = self.parse_type(
            allow_union=True,
            type_context=TypeUseContext.TEMPLATE_ARGUMENT
            if angle
            else TypeUseContext.NESTED,
        )
        if isinstance(item, astx.FieldTypeQuery):
            return item
        item.loc = copy.copy(loc)
        previous = self.tokens.position - 2
        while self.tokens.tokens[previous].kind == TokenKind.indent:
            previous -= 1
        last = self.tokens.tokens[previous]
        if last.kind in (
            TokenKind.identifier,
            TokenKind.operator,
            TokenKind.none_literal,
        ):
            item.loc.end_line = last.location.line
            item.loc.end_col = last.location.col + len(
                str(last.value)
                if last.kind != TokenKind.none_literal
                else "none"
            )
        return item

    def parse_shape_slots(self) -> astx.AnnotationPattern:
        """
        title: Read the slots in a single bracket group.
        returns: Located slot pattern.
        """
        slots: list[astx.AnnotationSlot] = []
        self._consume_operator("[")
        while not self._is_operator("]"):
            slots.append(self.parse_shape_slot())
            if self._is_operator("]"):
                break
            self._consume_operator(",")
        self._consume_operator("]")
        return astx.AnnotationPattern(tuple(slots))

    def parse_shape_slot(self) -> astx.AnnotationSlot:
        """
        title: Read one contextual constraint with optional label
          and cardinality.
        returns: One declared slot.
        """
        token = self.tokens.cur_tok
        if self._is_operator("."):
            self.consume_ellipsis()
            return astx.AnnotationSlot(None, "...", "required", token.location)
        if self._is_operator("["):
            pattern = self.parse_shape_slots()
            return astx.AnnotationSlot(
                None, "Group", "required", token.location, pattern.slots
            )
        name = None
        if self._peek_token().value == ":":
            if token.kind != TokenKind.identifier:
                raise ParserException(
                    "expected a position name", token.location
                )
            name = str(token.value)
            self.tokens.get_next_token()
            self._consume_operator(":")
        constraint = self.tokens.cur_tok
        kind = constraint.value
        if kind not in ("Any", "Field", "Value"):
            raise ParserException(
                "expected Any, Value or Field constraint", constraint.location
            )
        self.tokens.get_next_token()
        value_type = None
        if kind == "Value":
            self._consume_operator("[")
            value_type = self.parse_type()
            self._consume_operator("]")
        cardinality: Literal["required", "*", "+"] = "required"
        if self._is_operator("*") or self._is_operator("+"):
            cardinality = cast(Literal["*", "+"], self.tokens.cur_tok.value)
            self.tokens.get_next_token()
        return astx.AnnotationSlot(
            name,
            cast(Literal["Any", "Field", "Value"], kind),
            cardinality,
            token.location,
            value_type=value_type,
        )

    def parse_annotation_contract(self) -> astx.AnnotationContractDecl:
        """
        title: Read an importable annotation pattern in implementation or
          interface source.
        returns: Named declaration with its pattern.
        """
        loc = self.tokens.cur_tok.location
        self._consume_identifier_value("type")
        self.validate_type_declaration_name("annotation contract")
        name = str(self.tokens.cur_tok.value)
        self._validate_type_alias_name(name)
        self.tokens.get_next_token()
        previous = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        try:
            patterns = [self.parse_shape_slots()]
            while self._is_operator("|"):
                self._consume_operator("|")
                patterns.append(self.parse_shape_slots())
        finally:
            self.tokens.ignore_indentation = previous
        return astx.AnnotationContractDecl(name, tuple(patterns), loc=loc)

    def parse_type_alias_decl(self) -> None:
        """
        title: Parse one top-level type alias declaration.
        """
        self._consume_identifier_value(builtins.BUILTIN_TYPE)
        if self.tokens.cur_tok.kind != TokenKind.identifier:
            raise ParserException("Parser: Expected type alias name.")

        self.validate_type_declaration_name("type alias")
        alias_name = cast(str, self.tokens.cur_tok.value)
        self._validate_type_alias_name(alias_name)
        self.tokens.get_next_token()  # eat alias name
        self._consume_operator("=")

        alias_type = self.parse_type(
            allow_template_vars=False,
            allow_union=True,
            type_context=TypeUseContext.TYPE_ALIAS,
        )
        if isinstance(alias_type, astx.UnionType):
            alias_type.alias_name = alias_name
        else:
            setattr(alias_type, "alias_name", alias_name)
        self.type_aliases[alias_name] = alias_type

    @private
    @typechecked
    def consume_ellipsis(self) -> None:
        """
        title: Consume the ellipsis used in a type annotation.
        """
        for _ in range(3):
            if not self._is_operator("."):
                raise ParserException(
                    "Runtime-layout marker must be '...'.",
                    self.tokens.cur_tok.location,
                )
            self._consume_operator(".")

    def _default_value_for_type(self, data_type: astx.DataType) -> astx.Expr:
        """
        title: Build a default initializer for typed declarations.
        parameters:
          data_type: Declared data type.
        returns: Constructed a default initializer for typed declarations.
        """
        if isinstance(data_type, (astx.NullableType, astx.WeakClassType)):
            return astx.Cast(astx.LiteralNone(), data_type)
        if isinstance(data_type, astx.Float16):
            return astx.LiteralFloat16(0.0)
        if isinstance(data_type, astx.Float32):
            return astx.LiteralFloat32(0.0)
        if isinstance(
            data_type, (astx.Int8, astx.Int16, astx.Int32, astx.Int64)
        ):
            return astx.LiteralInt32(0)
        if isinstance(data_type, astx.Boolean):
            return astx.LiteralBoolean(False)
        if isinstance(data_type, astx.String):
            return astx.LiteralString("")
        if isinstance(data_type, astx.NoneType):
            return astx.LiteralNone()
        if isinstance(data_type, astx.RuntimeSetType):
            return astx.SetExpr([])
        if isinstance(data_type, astx.ListType):
            if len(data_type.element_types) != 1:
                raise ParserException(
                    "Parser: List types accept exactly one element type."
                )
            return astx.ListCreate(
                cast(astx.DataType, data_type.element_types[0])
            )
        if isinstance(data_type, astx.DateTime):
            return astx.LiteralDateTime("1970-01-01T00:00:00")
        if isinstance(data_type, astx.Timestamp):
            return astx.LiteralTimestamp("1970-01-01T00:00:00")
        if isinstance(data_type, astx.Date):
            return astx.LiteralDate("1970-01-01")
        if isinstance(data_type, astx.Time):
            return astx.LiteralTime("00:00:00")
        if is_tensor_type(data_type):
            if binding_from_type(data_type) is None:
                raise ParserException(
                    "Parser: Tensor types require at least one static shape "
                    "dimension."
                )
            try:
                return default_value(data_type)
            except ValueError as err:
                raise ParserException(str(err)) from err
        if is_dataframe_type(data_type):
            raise ParserException(
                "Parser: DataFrame declarations require an explicit "
                "initializer."
            )
        if isinstance(data_type, astx.SeriesType):
            raise ParserException(
                "Parser: Series declarations require an explicit initializer."
            )

        raise ParserException(
            f"Parser: No default value defined for type "
            f"'{type(data_type).__name__}'. "
            f"An explicit initializer is required."
        )

    @private
    @typechecked
    def parse_callable_type(
        self, *, allow_template_vars: bool
    ) -> astx.CallableType:
        """
        title: Parse a positional, keyword-only or erased callable signature.
        parameters:
          allow_template_vars: Whether to permit enclosing type variables.
        returns: The function type annotation.
        """
        location = self.tokens.cur_tok.location
        self.tokens.get_next_token()
        previous_layout = self.tokens.ignore_indentation
        self.tokens.ignore_indentation = True
        parameters: tuple[astx.DataType, ...] | None = None
        labels: list[str | None] = []
        parameter_packs = None
        try:
            self._consume_operator("[")
            if self._is_operator("."):
                self.consume_ellipsis()
            else:
                self._consume_operator("[")
                if self._is_operator("*"):
                    self._consume_operator("*")
                    positional = self.parse_binder_reference()
                    self._consume_operator(",")
                    self._consume_operator("*")
                    self._consume_operator("*")
                    named = self.parse_binder_reference()
                    parameter_packs = (positional, named)
                else:
                    items: list[astx.DataType] = []
                    while not self._is_operator("]"):
                        label = None
                        if (
                            self.tokens.cur_tok.kind == TokenKind.identifier
                            and self._peek_token().value == ":"
                        ):
                            label = str(self.tokens.cur_tok.value)
                            if label in labels:
                                raise ParserException(
                                    f"duplicate callable keyword '{label}'"
                                )
                            self.tokens.get_next_token()
                            self._consume_operator(":")
                        elif any(labels):
                            raise ParserException(
                                "positional parameters must precede "
                                "named parameters"
                            )
                        labels.append(label)
                        items.append(
                            self.parse_type(
                                allow_template_vars=allow_template_vars,
                                type_context=TypeUseContext.NESTED,
                            )
                        )
                        if self._is_operator("]"):
                            break
                        self._consume_operator(",")
                    parameters = tuple(items)
                self._consume_operator("]")
            self._consume_operator(",")
            result = self.parse_type(
                allow_template_vars=allow_template_vars,
                type_context=TypeUseContext.NESTED,
            )
            if self._is_operator(","):
                self._consume_operator(",")
        finally:
            self.tokens.ignore_indentation = previous_layout
        self._consume_operator("]")
        return astx.CallableType(
            parameters,
            result,
            loc=location,
            keyword_labels=tuple(labels),
            parameter_packs=parameter_packs,
        )

    @private
    @typechecked
    def parse_template_reference(
        self, span: astx.SourceLocation | None = None
    ) -> astx.AnnotationName | astx.AnnotationApply:
        """
        title: Parse a template name and optional static index inside braces.
        parameters:
          span: Source span to extend through the closing brace.
        returns: Located binder name or single-key projection.
        """
        loc = self.tokens.cur_tok.location
        if span is None:
            span = copy.copy(loc)
        marked = self._is_operator("@")
        if marked:
            self._consume_operator("@")
        if not marked or not self._is_operator("{"):
            token = self.tokens.cur_tok
            if token.kind == TokenKind.identifier:
                self.unmarked_binder(str(token.value), token.location)
            raise ParserException("expected @{NAME}", loc)
        self._consume_operator("{")
        token = self.tokens.cur_tok
        if token.kind != TokenKind.identifier:
            raise ParserException("expected a template parameter name", loc)
        name = str(token.value)
        if (
            name not in self.class_binders
            and self._lookup_template_bound(name) is None
        ):
            raise ParserException(
                f"no template parameter named '{name}'",
                token.location,
                code="ARX-PARSE-TEMPLATE-REF",
            )
        self.tokens.get_next_token()
        target = astx.AnnotationName((name,), loc=span)
        reference: astx.AnnotationName | astx.AnnotationApply = target
        if self._is_operator("["):
            self._consume_operator("[")
            key_loc = self.tokens.cur_tok.location
            if self._is_operator("@"):
                key_loc = copy.copy(key_loc)
                key_name = self.parse_binder_reference(key_loc)
                key = astx.TemplateValueRef(key_name, loc=key_loc)
            elif self.tokens.cur_tok.kind in {
                TokenKind.string_literal,
                TokenKind.int_literal,
            } or self._is_operator("-"):
                key = self.parse_shape_argument()
            else:
                raise ParserException(
                    "template projection requires a static string or integer "
                    "key, or an explicit template value reference",
                    key_loc,
                    code="ARX-PARSE-TEMPLATE-REF",
                )
            reference = astx.AnnotationApply(
                target, (key,), loc=span, end_loc=self.tokens.cur_tok.location
            )
            self._consume_operator("]")
        close = self.tokens.cur_tok.location
        self._consume_operator("}")
        span.end_line = close.line
        span.end_col = close.col + 1
        if self._is_operator("["):
            raise ParserException(
                f"put the index inside the braces: @{{{name}[...]}}",
                self.tokens.cur_tok.location,
                code="ARX-PARSE-TEMPLATE-REF",
            )
        return reference

    def parse_type(
        self,
        *,
        allow_template_vars: bool = True,
        allow_union: bool = False,
        allow_nullable_union: bool = True,
        type_context: TypeUseContext = TypeUseContext.GENERAL,
    ) -> astx.DataType:
        """
        title: Parse a type annotation.
        summary: Parentheses group a complete type with multiline layout
          while preserving template-variable and type-use restrictions.
          They do not introduce tuple types or additional runtime union
          support.
        parameters:
          allow_template_vars: Whether to use allow template vars.
          allow_union: Whether to consume unparenthesized union members.
          allow_nullable_union: Whether to handle declaration unions and
            normalize nullable shorthand.
          type_context: Type context.
        returns: Parsed a type annotation.
        """
        type_: astx.DataType
        type_location = self.tokens.cur_tok.location
        if self._is_operator("("):
            previous_layout = self.tokens.ignore_indentation
            self.tokens.ignore_indentation = True
            try:
                self._consume_operator("(")
                type_ = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    allow_union=True,
                    # Normalize after collecting the enclosing union.
                    allow_nullable_union=False,
                    type_context=type_context,
                )
                if not self._is_operator(")"):
                    raise ParserException(
                        "Expected ')' after parenthesized type",
                        self.tokens.cur_tok.location,
                        code="ARX-PARSE-TYPE-GROUP-001",
                    )
            finally:
                # The token after ')' may be a body's or sibling's indentation.
                self.tokens.ignore_indentation = previous_layout
            self._consume_operator(")")
        elif self._is_operator("@") and allow_template_vars:
            if (
                self._peek_token().value == "{"
                and self._peek_token(1).value == "self"
                and self._peek_token(2).value == "."
            ):
                self._consume_operator("@")
                self._consume_operator("{")
                self.tokens.get_next_token()
                self._consume_operator(".")
                member = self.tokens.cur_tok
                if member.kind != TokenKind.identifier:
                    raise ParserException(
                        "expected a receiver field name", member.location
                    )
                self.tokens.get_next_token()
                self._consume_operator(".")
                if self.tokens.cur_tok.value != "type":
                    raise ParserException(
                        "expected .type in a field query",
                        self.tokens.cur_tok.location,
                    )
                self.tokens.get_next_token()
                self._consume_operator("}")
                type_ = astx.FieldTypeQuery(
                    str(member.value), loc=member.location
                )
                if self._is_operator("["):
                    raise ParserException(
                        "a field type is already complete", member.location
                    )
            else:
                type_ = self.parse_template_reference()
                if isinstance(type_, astx.AnnotationName):
                    name = type_.parts[0]
                    bound = self._lookup_template_bound(name)
                    if bound is not None:
                        variable = astx.TemplateTypeVar(name, bound=bound)
                        variable.loc = type_.loc
                        type_ = variable
        elif self.tokens.cur_tok.kind == TokenKind.none_literal:
            self.tokens.get_next_token()  # eat none
            type_ = astx.NoneType(loc=type_location)
        else:
            if self.tokens.cur_tok.kind not in {
                TokenKind.identifier,
                TokenKind.binary_op,
            }:
                raise ParserException("Parser: Expected a type name")

            type_name = cast(str, self.tokens.cur_tok.value)
            if type_name == "auto":
                if type_context not in {
                    TypeUseContext.VARIABLE,
                    TypeUseContext.INLINE_VARIABLE,
                    TypeUseContext.FIELD,
                }:
                    raise ParserException(
                        "'auto' is only allowed on initialized "
                        "variable or field declarations.",
                        self.tokens.cur_tok.location,
                    )
                self.tokens.get_next_token()
                return astx.InferredType()
            template_bound = None
            if allow_template_vars:
                template_bound = self._lookup_template_bound(type_name)

            if (
                template_bound is not None or type_name in self.class_binders
            ) and not (
                type_name in self.known_class_names
                or type_name in self.type_aliases
                or type_name in self.imported_type_names
            ):
                self.unmarked_binder(type_name, type_location)
            descriptor_name = (
                type_name == "Type"
                and self._peek_token().value not in (".", "[")
            )
            descriptor_visible = descriptor_name and not (
                type_name in self.known_class_names
                or type_name in self.imported_type_names
                or type_name in self.type_aliases
                or type_name in self.forward_aliases
                or template_bound is not None
            )
            if (
                descriptor_name
                and type_context is TypeUseContext.TEMPLATE_BOUND
            ):
                if not descriptor_visible:
                    raise ParserException(
                        "ambiguous bound 'Type', omit the bound or rename "
                        "the conflicting declaration",
                        type_location,
                    )
                self.tokens.get_next_token()
                type_ = astx.UniversalTypeBound(loc=type_location)
            elif descriptor_visible:
                self.tokens.get_next_token()
                type_ = astx.TypeDescriptorType(loc=type_location)
            elif type_name == "tuple":
                self.tokens.get_next_token()
                self._consume_operator("[")
                previous = self.tokens.ignore_indentation
                self.tokens.ignore_indentation = True
                members: list[astx.ExprType] = []
                try:
                    self._skip_import_layout()
                    while not self._is_operator("]"):
                        members.append(
                            self.parse_type(
                                allow_template_vars=allow_template_vars,
                                allow_union=True,
                                type_context=TypeUseContext.NESTED,
                            )
                        )
                        if self._is_operator("]"):
                            break
                        self._consume_operator(",")
                finally:
                    self.tokens.ignore_indentation = previous
                self._consume_operator("]")
                type_ = astx.TupleType(members)
                type_.loc = type_location
            elif type_name == "Callable":
                type_ = self.parse_callable_type(
                    allow_template_vars=allow_template_vars
                )
            elif (
                type_name in self.weak_type_names
                and type_name not in _BUILTIN_TYPE_NAMES
            ):
                self.tokens.get_next_token()
                self._consume_operator("[")
                target = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    type_context=TypeUseContext.NESTED,
                )
                self._consume_operator("]")
                type_ = astx.WeakClassType(target, constructor=type_name)
                type_.loc = type_location
            elif type_name in COLUMN_TYPE_NAMES or (
                type_name in {"timestamp", "time"}
                and self._peek_token().value == "["
            ):
                self.tokens.get_next_token()
                arguments: list[astx.DataType | int | str] = []
                if self._is_operator("["):
                    self._consume_operator("[")
                    while not self._is_operator("]"):
                        token = self.tokens.cur_tok
                        if type_name == "arrow_struct":
                            if token.kind != TokenKind.identifier:
                                raise ParserException(
                                    "Struct column fields require names"
                                )
                            arguments.append(cast(str, token.value))
                            self.tokens.get_next_token()
                            self._consume_operator(":")
                            arguments.append(
                                self.parse_type(
                                    type_context=TypeUseContext.NESTED
                                )
                            )
                        elif token.kind == TokenKind.string_literal:
                            arguments.append(cast(str, token.value))
                            self.tokens.get_next_token()
                        elif (
                            token.kind == TokenKind.int_literal
                            or self._is_operator("-")
                        ):
                            sign = 1
                            if self._is_operator("-"):
                                sign = -1
                                self._consume_operator("-")
                            if (
                                cast(TokenKind, self.tokens.cur_tok.kind)
                                != TokenKind.int_literal
                            ):
                                raise ParserException(
                                    "Expected an integer column parameter"
                                )
                            arguments.append(
                                sign * cast(int, self.tokens.cur_tok.value)
                            )
                            self.tokens.get_next_token()
                        else:
                            arguments.append(
                                self.parse_type(
                                    type_context=TypeUseContext.NESTED
                                )
                            )
                        if not self._is_operator(","):
                            break
                        self._consume_operator(",")
                    self._consume_operator("]")
                type_ = astx.ColumnType(type_name, tuple(arguments))
                try:
                    column_arrow_type(type_)
                except (ValueError, TypeError) as error:
                    raise ParserException(str(error)) from error
            elif type_name == "nullable":
                self.tokens.get_next_token()
                self._consume_operator("[")
                inner = self.parse_type(
                    allow_union=True,
                    type_context=TypeUseContext.NESTED,
                )
                self._consume_operator("]")
                type_ = astx.NullableType(inner)
            elif (
                type_name in {"iterable", "iterator"}
                and self._peek_token().value == "["
            ):
                if type_context is not TypeUseContext.TEMPLATE_BOUND:
                    raise ParserException(
                        f"{type_name}[T] is a template bound"
                    )
                self.tokens.get_next_token()
                self._consume_operator("[")
                element = self.parse_type(type_context=TypeUseContext.NESTED)
                self._consume_operator("]")
                type_ = astx.IterationConstraint(
                    element, requires_iterator=type_name == "iterator"
                )
            elif type_name == "range" and self._peek_token().value == "[":
                self.tokens.get_next_token()
                self._consume_operator("[")
                element = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    type_context=TypeUseContext.NESTED,
                )
                self._consume_operator("]")
                type_ = astx.RangeType(element)
            elif type_name == "sequence":
                self.tokens.get_next_token()
                self._consume_operator("[")
                elem_type = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    allow_union=allow_union,
                    type_context=TypeUseContext.NESTED,
                )
                if self._is_operator(","):
                    raise ParserException(
                        f"{type_name} types accept exactly one element type."
                    )
                self._consume_operator("]")
                type_ = astx.SequenceType(elem_type)
            elif type_name == "series":
                self.tokens.get_next_token()  # eat series
                self._consume_operator("[")
                elem_type = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    allow_union=True,
                    type_context=TypeUseContext.NESTED,
                )
                if self._is_operator(","):
                    raise ParserException(
                        "Series types accept exactly one element type."
                    )
                self._consume_operator("]")
                try:
                    type_ = series_type(elem_type)
                except ValueError as err:
                    raise ParserException(str(err)) from err
            elif (
                self._peek_token().value in ("[", ".")
                and type_name not in _BUILTIN_TYPE_NAMES
            ):
                target = self.parse_annotation_name()
                if self._is_operator("["):
                    type_ = self.parse_annotation_application(target)
                else:
                    type_ = target
            else:
                self.tokens.get_next_token()  # eat type identifier
                if type_name in self.builtin_type_bindings:
                    type_ = copy.deepcopy(
                        self.builtin_type_bindings[type_name]
                    )
                elif type_name in _BUILTIN_TYPE_MAP:
                    type_ = copy.deepcopy(_BUILTIN_TYPE_MAP[type_name])
                elif (
                    self.in_annotation_scope
                    and type_name != builtins.BUILTIN_FILE
                    and type_name not in builtins.EXCEPTION_BUILTIN_NAMES
                ):
                    type_ = astx.AnnotationName(
                        (type_name,), loc=type_location, module_only=True
                    )
                elif (
                    self.headers is not None
                    and self.headers.alias_lookup is not None
                    and (
                        resolved_alias := self.headers.alias_lookup(type_name)
                    )
                    is not None
                ):
                    type_ = copy.deepcopy(resolved_alias)
                    type_.loc = type_location
                elif type_name in self.dataframe_names and (
                    type_name not in self.known_class_names
                    and type_name not in self.type_aliases
                ):
                    type_ = astx.AnnotationName(
                        (type_name,), loc=type_location, module_only=True
                    )
                elif type_name in self.type_aliases:
                    type_ = self._clone_type_for_alias(type_name)
                    if isinstance(type_, astx.UnionType | astx.NoneType):
                        type_.loc = type_location
                elif (
                    type_name in self.known_class_names
                    or type_name in self.imported_type_names
                    or type_name == builtins.BUILTIN_FILE
                    or type_name in builtins.EXCEPTION_BUILTIN_NAMES
                ):
                    type_ = astx.ClassType(type_name)
                elif type_name in self.forward_aliases:
                    type_ = astx.AnnotationName(
                        (type_name,), loc=type_location, module_only=True
                    )
                else:
                    raise ParserException(
                        f"Parser: Unknown type '{type_name}'.", type_location
                    )

        nullable_annotation = allow_nullable_union and type_context in {
            TypeUseContext.VARIABLE,
            TypeUseContext.INLINE_VARIABLE,
            TypeUseContext.FIELD,
            TypeUseContext.TEMPLATE_ARGUMENT,
            TypeUseContext.PARAMETER,
            TypeUseContext.RETURN,
        }
        if not (allow_union or nullable_annotation):
            return type_
        # Unindented statements have no indentation marker of their own.
        if self._is_operator("|") and (
            allow_union or self.tokens.cur_tok.location.col > 1
        ):
            members: list[astx.DataType] = []
            seen_none = False
            while True:
                group = (
                    type_.members
                    if isinstance(type_, astx.UnionType)
                    else (type_,)
                )
                for member in group:
                    if isinstance(member, astx.NoneType):
                        if seen_none:
                            continue
                        seen_none = True
                    members.append(member)
                if not self._is_operator("|") or (
                    not allow_union and self.tokens.cur_tok.location.col <= 1
                ):
                    break
                self._consume_operator("|")
                type_ = self.parse_type(
                    allow_template_vars=allow_template_vars,
                    allow_union=False,
                    allow_nullable_union=False,
                    type_context=type_context,
                )
            if seen_none and len(members) == 1:
                return astx.NoneType(loc=type_location)
            type_ = astx.UnionType(members)
            type_.loc = type_location

        # Union aliases can also describe template bounds and column types.
        # Normalize their scalar uses here.
        if nullable_annotation:
            return normalize_nullable_shorthand(type_)
        return type_
