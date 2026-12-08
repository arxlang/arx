"""
title: Tests for annotation-based class parsing.
"""

from textwrap import dedent

import astx
import pytest

from arx.exceptions import ParserException
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.lexer.syntax import load_syntax_manifest
from arx.parser import Parser
from arx.parser.state import SourceKind
from irx.analysis.class_lifecycle import LIFECYCLE_HOOKS


def _parse_module(code: str) -> astx.Module:
    """
    title: Parse one snippet into an AST module.
    parameters:
      code: Source code or diagnostic identifier.
    returns: Parsed one snippet into an AST module.
    """
    ArxIO.string_to_buffer(code)
    return Parser().parse(Lexer().lex())


def test_parse_dunder_hooks_preserves_protocol_names() -> None:
    """
    title: Parse protocol methods without imposing semantic hook rules.
    """
    tree = _parse_module("""class Value:
  fn __init__(self, value: i32 = 1) -> none:
    return none
  fn __del__(self) -> none:
    return none
  fn __inti__(self) -> none:
    return none
""")
    declaration = tree.block[0]
    assert isinstance(declaration, astx.ClassDefStmt)
    assert [method.name for method in declaration.methods] == [
        "__init__",
        "__del__",
        "__inti__",
    ]
    initializer = declaration.methods[0]
    assert [arg.name for arg in initializer.prototype.args.nodes] == ["value"]
    assert isinstance(
        initializer.prototype.args.nodes[0].default, astx.LiteralInteger
    )


def test_class_hook_manifest_matches_semantic_registry() -> None:
    """
    title: Editor-facing hook spellings stay aligned with semantic support.
    """
    syntax = load_syntax_manifest().data["structural_forms"][
        "class_constructor"
    ]
    assert set(syntax["hooks"]) == set(LIFECYCLE_HOOKS)
    assert syntax["reserved_method_pattern"] == "__name__"


def test_parse_complex_class_module_with_irx_class_nodes() -> None:
    """
    title: Parse complex class syntax directly into IRx-owned nodes.
    """
    tree = _parse_module(
        dedent(
            """
            class Shape :: public abstract:
              ```
              title: Shape
              summary: Declares one abstract area protocol for shape types.
              ```
              fn area(self) -> public :: int32:
                ```
                title: area
                summary: >-
                    Returns one placeholder area value for parser coverage.
                ```
                return 0

            class BaseCounter:
              ```
              title: BaseCounter
              summary: Stores one inherited seed value for derived counters.
              ```
              value: public var :: int32 = 41

              fn read_seed(self) -> protected :: int32:
                ```
                title: read_seed
                summary: Returns the inherited seed value.
                ```
                return self.value

            class Counter(BaseCounter):
              ```
              title: Counter
              summary: Extends BaseCounter with private state and helpers.
              ```
              version: public static const :: int32 = 3

              internal: private var :: int32 = 5

              fn internal_total(self) -> protected :: int32:
                ```
                title: internal_total
                summary: Combines private and inherited counter state.
                ```
                return self.internal + self.value

              fn get(self) -> public :: int32:
                ```
                title: get
                summary: Returns the inherited public counter value.
                ```
                return self.value

              fn read_internal(self) -> public :: int32:
                ```
                title: read_internal
                summary: Exposes the protected internal helper result.
                ```
                return self.internal_total()

            class CounterFactory:
              ```
              title: CounterFactory
              summary: Builds counters and exposes static metadata.
              ```
              fn make() -> public static :: Counter:
                ```
                title: make
                summary: Constructs one default Counter instance.
                ```
                return Counter()

              fn version_value() -> public static :: int32:
                ```
                title: version_value
                summary: Returns the static Counter version constant.
                ```
                return Counter.version

            fn take_counter(counter: Counter) -> int32:
              ```
              title: take_counter
              summary: Combines method and attribute access on one counter.
              ```
              return counter.get() + counter.value + counter.read_internal()

            fn main() -> int32:
              ```
              title: main
              summary: Exercises class construction and static member access.
              ```
              direct: Counter = Counter()
              built: Counter = CounterFactory.make()
              total: int32 = take_counter(direct) + built.get()
              return total + CounterFactory.version_value() + Counter.version
            """
        ).lstrip()
    )

    assert len(tree.nodes) == 6

    shape = tree.nodes[0]
    assert isinstance(shape, astx.ClassDefStmt)
    assert shape.name == "Shape"
    assert shape.visibility is astx.VisibilityKind.public
    assert getattr(shape, "explicit_visibility") is (
        astx.VisibilityKind.public
    )
    assert getattr(shape, "is_abstract", False) is True
    area = shape.methods.nodes[0]
    assert isinstance(area, astx.FunctionDef)
    assert area.prototype.name == "area"
    assert area.prototype.args.nodes == []
    assert isinstance(area.prototype.return_type, astx.Int32)
    assert getattr(area.prototype, "is_abstract", False) is False
    area_return = area.body.nodes[0]
    assert isinstance(area_return, astx.FunctionReturn)
    assert isinstance(area_return.value, astx.LiteralInteger)
    assert area_return.value.value == 0

    base_counter = tree.nodes[1]
    assert isinstance(base_counter, astx.ClassDefStmt)
    assert base_counter.name == "BaseCounter"
    assert [base.name for base in base_counter.bases.nodes] == []
    assert [field.name for field in base_counter.attributes.nodes] == ["value"]
    value = base_counter.attributes.nodes[0]
    assert value.visibility is astx.VisibilityKind.public
    assert value.mutability is astx.MutabilityKind.mutable
    assert getattr(value, "explicit_visibility") is (
        astx.VisibilityKind.public
    )
    assert getattr(value, "explicit_mutability") is (
        astx.MutabilityKind.mutable
    )
    assert not getattr(value, "is_static", False)
    read_seed = base_counter.methods.nodes[0]
    assert isinstance(read_seed, astx.FunctionDef)
    assert read_seed.prototype.visibility is astx.VisibilityKind.protected
    seed_return = read_seed.body.nodes[0]
    assert isinstance(seed_return, astx.FunctionReturn)
    assert isinstance(seed_return.value, astx.FieldAccess)
    assert isinstance(seed_return.value.value, astx.Identifier)
    assert seed_return.value.value.name == "self"
    assert seed_return.value.field_name == "value"

    counter = tree.nodes[2]
    assert isinstance(counter, astx.ClassDefStmt)
    assert counter.name == "Counter"
    assert [base.name for base in counter.bases.nodes] == ["BaseCounter"]
    assert [field.name for field in counter.attributes.nodes] == [
        "version",
        "internal",
    ]
    assert [method.name for method in counter.methods.nodes] == [
        "internal_total",
        "get",
        "read_internal",
    ]

    version = counter.attributes.nodes[0]
    assert version.visibility is astx.VisibilityKind.public
    assert version.mutability is astx.MutabilityKind.constant
    assert getattr(version, "explicit_visibility") is (
        astx.VisibilityKind.public
    )
    assert getattr(version, "explicit_mutability") is (
        astx.MutabilityKind.constant
    )
    assert getattr(version, "is_static", False) is True
    assert isinstance(version.type_, astx.Int32)
    assert isinstance(version.value, astx.LiteralInteger)

    internal = counter.attributes.nodes[1]
    assert internal.visibility is astx.VisibilityKind.private
    assert internal.mutability is astx.MutabilityKind.mutable
    assert getattr(internal, "explicit_visibility") is (
        astx.VisibilityKind.private
    )
    assert getattr(internal, "explicit_mutability") is (
        astx.MutabilityKind.mutable
    )
    assert not getattr(internal, "is_static", False)
    assert isinstance(internal.type_, astx.Int32)
    assert isinstance(internal.value, astx.LiteralInteger)

    internal_total = counter.methods.nodes[0]
    assert isinstance(internal_total, astx.FunctionDef)
    assert internal_total.prototype.visibility is (
        astx.VisibilityKind.protected
    )
    protected_return = internal_total.body.nodes[0]
    assert isinstance(protected_return, astx.FunctionReturn)
    assert isinstance(protected_return.value, astx.BinaryOp)
    assert protected_return.value.op_code == "+"
    assert isinstance(protected_return.value.lhs, astx.FieldAccess)
    assert protected_return.value.lhs.field_name == "internal"
    assert isinstance(protected_return.value.rhs, astx.FieldAccess)
    assert protected_return.value.rhs.field_name == "value"

    read_internal = counter.methods.nodes[2]
    assert isinstance(read_internal, astx.FunctionDef)
    read_internal_return = read_internal.body.nodes[0]
    assert isinstance(read_internal_return, astx.FunctionReturn)
    assert isinstance(read_internal_return.value, astx.MethodCall)
    assert isinstance(read_internal_return.value.receiver, astx.Identifier)
    assert read_internal_return.value.receiver.name == "self"
    assert read_internal_return.value.method_name == "internal_total"
    assert read_internal_return.value.args == ()

    factory = tree.nodes[3]
    assert isinstance(factory, astx.ClassDefStmt)
    assert factory.name == "CounterFactory"
    assert factory.attributes.nodes == []
    assert [method.name for method in factory.methods.nodes] == [
        "make",
        "version_value",
    ]
    make = factory.methods.nodes[0]
    assert isinstance(make, astx.FunctionDef)
    assert getattr(make.prototype, "is_static", False) is True
    assert make.prototype.args.nodes == []
    assert isinstance(make.prototype.return_type, astx.ClassType)
    assert make.prototype.return_type.name == "Counter"
    make_return = make.body.nodes[0]
    assert isinstance(make_return, astx.FunctionReturn)
    assert isinstance(make_return.value, astx.ClassConstruct)
    assert make_return.value.class_name == "Counter"

    version_value = factory.methods.nodes[1]
    assert isinstance(version_value, astx.FunctionDef)
    assert getattr(version_value.prototype, "is_static", False) is True
    version_return = version_value.body.nodes[0]
    assert isinstance(version_return, astx.FunctionReturn)
    assert isinstance(version_return.value, astx.StaticFieldAccess)
    assert version_return.value.class_name == "Counter"
    assert version_return.value.field_name == "version"

    take_counter = tree.nodes[4]
    assert isinstance(take_counter, astx.FunctionDef)
    assert take_counter.prototype.name == "take_counter"
    assert len(take_counter.prototype.args.nodes) == 1
    counter_arg = take_counter.prototype.args.nodes[0]
    assert counter_arg.name == "counter"
    assert isinstance(counter_arg.type_, astx.ClassType)
    assert counter_arg.type_.name == "Counter"
    assert isinstance(take_counter.prototype.return_type, astx.Int32)
    take_counter_return = take_counter.body.nodes[0]
    assert isinstance(take_counter_return, astx.FunctionReturn)
    assert isinstance(take_counter_return.value, astx.BinaryOp)
    assert take_counter_return.value.op_code == "+"
    assert isinstance(take_counter_return.value.lhs, astx.BinaryOp)
    assert isinstance(take_counter_return.value.lhs.lhs, astx.MethodCall)
    assert take_counter_return.value.lhs.lhs.method_name == "get"
    assert isinstance(take_counter_return.value.lhs.rhs, astx.FieldAccess)
    assert take_counter_return.value.lhs.rhs.field_name == "value"
    assert isinstance(take_counter_return.value.rhs, astx.MethodCall)
    assert take_counter_return.value.rhs.method_name == "read_internal"

    main_fn = tree.nodes[5]
    assert isinstance(main_fn, astx.FunctionDef)
    assert main_fn.prototype.name == "main"
    assert len(main_fn.body.nodes) == 4

    direct = main_fn.body.nodes[0]
    assert isinstance(direct, astx.VariableDeclaration)
    assert direct.name == "direct"
    assert isinstance(direct.type_, astx.ClassType)
    assert direct.type_.name == "Counter"
    assert isinstance(direct.value, astx.ClassConstruct)
    assert direct.value.class_name == "Counter"

    built = main_fn.body.nodes[1]
    assert isinstance(built, astx.VariableDeclaration)
    assert built.name == "built"
    assert isinstance(built.type_, astx.ClassType)
    assert built.type_.name == "Counter"
    assert isinstance(built.value, astx.StaticMethodCall)
    assert built.value.class_name == "CounterFactory"
    assert built.value.method_name == "make"
    assert built.value.args == ()

    total = main_fn.body.nodes[2]
    assert isinstance(total, astx.VariableDeclaration)
    assert total.name == "total"
    assert isinstance(total.type_, astx.Int32)
    assert isinstance(total.value, astx.BinaryOp)
    assert isinstance(total.value.lhs, astx.FunctionCall)
    assert total.value.lhs.fn == "take_counter"
    assert isinstance(total.value.lhs.args[0], astx.Identifier)
    assert total.value.lhs.args[0].name == "direct"
    assert isinstance(total.value.rhs, astx.MethodCall)
    assert total.value.rhs.method_name == "get"
    assert isinstance(total.value.rhs.receiver, astx.Identifier)
    assert total.value.rhs.receiver.name == "built"

    main_return = main_fn.body.nodes[3]
    assert isinstance(main_return, astx.FunctionReturn)
    assert isinstance(main_return.value, astx.BinaryOp)
    assert isinstance(main_return.value.lhs, astx.BinaryOp)
    assert isinstance(main_return.value.lhs.lhs, astx.Identifier)
    assert main_return.value.lhs.lhs.name == "total"
    assert isinstance(main_return.value.lhs.rhs, astx.StaticMethodCall)
    assert main_return.value.lhs.rhs.class_name == "CounterFactory"
    assert main_return.value.lhs.rhs.method_name == "version_value"
    assert isinstance(main_return.value.rhs, astx.StaticFieldAccess)
    assert main_return.value.rhs.class_name == "Counter"
    assert main_return.value.rhs.field_name == "version"


def test_parse_visible_local_names_shadow_class_expressions() -> None:
    """
    title: Visible locals prevent class-name parsing in expression position.
    """
    tree = _parse_module(
        dedent(
            """
            class Counter:
              ```
              title: Counter
              summary: Defines one simple counter type for expression tests.
              ```
              version: public static const :: int32 = 3

              value: int32 = 0

            fn main() -> int32:
              ```
              title: main
              summary: Checks that visible locals shadow class expressions.
              ```
              Counter: int32 = 1
              next: int32 = Counter()
              return Counter.version
            """
        ).lstrip()
    )

    main_fn = tree.nodes[1]
    assert isinstance(main_fn, astx.FunctionDef)

    next_decl = main_fn.body.nodes[1]
    assert isinstance(next_decl, astx.VariableDeclaration)
    assert isinstance(next_decl.value, astx.FunctionCall)
    assert next_decl.value.fn == "Counter"

    result = main_fn.body.nodes[2]
    assert isinstance(result, astx.FunctionReturn)
    assert isinstance(result.value, astx.FieldAccess)
    assert isinstance(result.value.value, astx.Identifier)
    assert result.value.value.name == "Counter"
    assert result.value.field_name == "version"
    assert not isinstance(result.value, astx.StaticFieldAccess)


@pytest.mark.parametrize(
    ("code", "message"),
    [
        (
            dedent(
                """
                @[ ]
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one invalid annotation form for parser checks.
                  ```
                  value: int32 = 0
                """
            ).lstrip(),
            "use @<...>",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one duplicate-visibility field declaration.
                  ```
                  value: public public :: int32 = 0
                """
            ).lstrip(),
            "duplicate modifier 'public'",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one conflicting-visibility field declaration.
                  ```
                  value: public private :: int32 = 0
                """
            ).lstrip(),
            "conflicting visibility modifiers",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one conflicting-mutability field declaration.
                  ```
                  value: const var :: int32 = 0
                """
            ).lstrip(),
            "conflicting mutability modifiers",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one invalid abstract field declaration.
                  ```
                  value: abstract :: int32 = 0
                """
            ).lstrip(),
            "field cannot use 'abstract'",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: >-
                    Holds one field declaration with an unknown modifier.
                  ```
                  value: override :: int32 = 0
                """
            ).lstrip(),
            "unknown modifier 'override'",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one dangling annotation without a declaration.
                  ```
                  @[public]
                """
            ).lstrip(),
            "use @<...>",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one inline annotation that should be rejected.
                  ```
                  @[public] value: int32 = 0
                """
            ).lstrip(),
            "use @<...>",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one non-abstract method missing a body.
                  ```
                  fn area(self) -> float64
                """
            ).lstrip(),
            "method declaration without a body requires "
            "'abstract' or 'extern'",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: >-
                    Holds one abstract method with an invalid statement body.
                  ```
                  fn area(self) -> abstract :: float64:
                    ```
                    title: area
                    summary: >-
                        Declares one abstract method with a non-docstring body.
                    ```
                    return 1
                """
            ).lstrip(),
            "abstract method body may only contain a docstring",
        ),
        (
            dedent(
                """
                class Bad:
                  ```
                  title: Bad
                  summary: Holds one invalid static helper method declaration.
                  ```
                  fn helper(self) -> static :: int32:
                    ```
                    title: helper
                    summary: Returns one constant while violating static rules.
                    ```
                    return 1
                """
            ).lstrip(),
            "static method cannot declare implicit receiver 'self'",
        ),
        (
            dedent(
                """
                class Counter:
                  ```
                  title: Counter
                  summary: Defines one class used by construction error tests.
                  ```
                  value: int32 = 0

                fn main() -> int32:
                  ```
                  title: main
                  summary: Triggers one invalid class-construction call.
                  ```
                  counter: Counter = Counter(value=1, 2)
                  return 0
                """
            ).lstrip(),
            "Positional arguments cannot follow keywords",
        ),
        (
            dedent(
                """
                fn main() -> int32:
                  ```
                  title: main
                  summary: Triggers one missing-type parser error.
                  ```
                  counter: Missing = 0
                  return 0
                """
            ).lstrip(),
            "Parser: Unknown type 'Missing'",
        ),
    ],
)
def test_parse_class_modifier_errors(code: str, message: str) -> None:
    """
    title: Reject invalid annotation and class-member modifier combinations.
    parameters:
      code: Source code or diagnostic identifier.
      message: Diagnostic or output message.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(code)


def test_annotation_arguments_preserve_shape_and_location() -> None:
    """
    title: Keep a union inside one slot and separate class bases.
    """
    tree = _parse_module(
        "@<first, second>\ntype Pair\n"
        "@<FIRST, SECOND,>\nclass Sample(Parent):\n  value: SECOND\n"
        "fn read(x: Sample[\n  list[i32],\n  i64 | none,\n]) -> i32:\n"
        "  return 0\n"
    )
    contract, cls, fn = tree.nodes
    assert isinstance(contract, astx.AnnotationContractDecl)
    assert [(s.name, s.kind) for s in contract.alternatives[0].slots] == [
        ("first", "Any"),
        ("second", "Any"),
    ]
    assert isinstance(cls, astx.ClassDefStmt)
    assert isinstance(cls.annotation_contract, astx.AnnotationContractDecl)
    assert cls.annotation_contract.name == "Sample"
    assert [
        slot.name for slot in cls.annotation_contract.alternatives[0].slots
    ] == ["FIRST", "SECOND"]
    assert cls.bases[0].name == "Parent"
    assert isinstance(fn, astx.FunctionDef)
    use = fn.prototype.args.nodes[0].type_
    assert isinstance(use, astx.AnnotationApply)
    assert isinstance(use.arguments[0], astx.AnnotationApply)
    assert use.arguments[0].target.parts == ("list",)
    assert isinstance(use.arguments[1], astx.UnionType)
    assert (use.arguments[1].loc.line, use.arguments[1].loc.col) == (8, 3)


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("@Shape\nclass C:\n  value: i32", "decorators require"),
        ("@{Shape}\nfn f() -> i32:\n  return 1", "requires a class"),
        ("@{Shape}\ntype Another", "requires a class"),
        ("@<T>\n@{Shape}\nclass C:", "only class header"),
        ("@{Shape}\n@{Other}\nclass C:", "only class header"),
    ],
)
def test_distinguish_contracts_from_other_prefixes(
    source: str, message: str
) -> None:
    """
    title: Keep contract references distinct from decorators and declarations.
    parameters:
      source: Source with a misplaced class or function prefix.
      message: Expected parser diagnostic.
    """
    with pytest.raises(ParserException, match=message):
        _parse_module(source)


def test_legacy_contract_reports_header_migration() -> None:
    """
    title: Point legacy bracket declarations to the shared template header.
    """
    with pytest.raises(ParserException, match="declare contract slots"):
        _parse_module("type Shape[element]\n")


def test_legacy_constructor_reports_angle_arguments() -> None:
    """
    title: Point a square-bracket class constructor at the explicit call form.
    """
    with pytest.raises(ParserException, match="use Box<") as caught:
        _parse_module(
            "@<T>\nclass Box:\n  item: T\n"
            "fn main() -> i32:\n  box: auto = Box[i32]()\n  return 0"
        )
    assert caught.value.location is not None
    assert caught.value.location.col == 18


def test_located_class_application() -> None:
    """
    title: Keep class constraints and locate nested and signed operands.
    """
    module = _parse_module("""@<T: Type, S: i16 | i32, N: Value[i8]>
class Child(pkg.Base<Box[S], -2, T>):
  size: i32

fn main() -> i32:
  obj: auto = Child<i64, i32, -1>(7)
  return 0
""")
    child, main = module.nodes
    assert isinstance(child, astx.ClassDefStmt)
    contract = child.annotation_contract
    assert isinstance(contract, astx.AnnotationContractDecl)
    t, s, n = contract.alternatives[0].slots
    assert isinstance(t.bound, astx.UniversalTypeBound)
    assert isinstance(s.bound, astx.UnionType)
    assert isinstance(n.value_type, astx.Int8)
    base = child.bases.nodes[0]
    assert isinstance(base, astx.SpecializedBase)
    assert base.application.target.parts == ("pkg", "Base")
    nested, number, _ = base.application.arguments
    assert isinstance(nested, astx.AnnotationApply)
    assert isinstance(number, astx.LiteralInteger) and number.value == -2
    assert number.loc.col == 30
    call = main.body.nodes[0].value
    assert isinstance(call, astx.ClassConstruct)
    assert isinstance(call.specialization, astx.AnnotationApply)
    assert len(call.specialization.arguments) == 3
    assert len(call.args) == 1


@pytest.mark.parametrize(
    "kind", [SourceKind.IMPLEMENTATION, SourceKind.INTERFACE]
)
@pytest.mark.parametrize(
    "header",
    [
        "@[T: Any]",
        "@[family.Pair]",
        "@[[Args: Any*]]",
        "@ [T]",
        "@<type Contract>",
        "@<pkg.Contract>",
        "@<T> | <U>",
        "@<DTYPE, *DIMS: Value[i64]+> | <DTYPE, ...>",
        "@<**COLUMNS+> | <...>",
        "@<T, ...>",
        "@<T | ...>",
        "@<*DIMS: Value[i64] | ...>",
        "@<**COLUMNS+ | OTHER>",
        "@<**COLUMNS+ | ..>",
        "@<**COLUMNS+ | ..., T>",
        "@<**COLUMNS+, | ...>",
        "@<[*DIMS: Value[i64]+ | ...]>",
        "@<**>",
        "@<*>",
        "@<T+>",
        "@<**COLUMNS+ | ...>\n@<U>",
        "@<T>\n@<*ARGS>",
    ],
)
def test_reject_obsolete_or_malformed_class_header(
    header: str, kind: SourceKind
) -> None:
    """
    title: Reject retired selectors and malformed local parameter declarations.
    parameters:
      header: Invalid declaration prefix.
      kind: Grammar of the module containing the class.
    """
    body = "..." if kind is SourceKind.INTERFACE else "value: i32"
    ArxIO.string_to_buffer(
        f"```\ntitle: Header\n```\n{header}\nclass Example:\n  {body}\n"
    )
    with pytest.raises(ParserException):
        Parser().parse(Lexer().lex(), source_kind=kind)


def test_located_interface_layouts() -> None:
    """
    title: Preserve the entire local header and its constrained value pack.
    """
    ArxIO.string_to_buffer("""```
title: Header
```
@<
  ELEMENT: i32 | i64,
  *SIZES: Value[i64]+ |
    ...,
>
class Tensor:
  ...
""")
    module = Parser().parse(Lexer().lex(), source_kind=SourceKind.INTERFACE)
    (cls,) = module.nodes
    assert isinstance(cls, astx.ClassInterfaceDecl)
    local = cls.annotation_contract
    assert isinstance(local, astx.AnnotationContractDecl)
    assert local.name == "Tensor"
    assert (local.loc.line, local.loc.end_line, local.loc.end_col) == (4, 8, 2)
    static, dynamic = local.alternatives
    elem, dims = static.slots
    assert elem.name == "ELEMENT" and isinstance(elem.bound, astx.UnionType)
    assert [type(t) for t in elem.bound.members] == [astx.Int32, astx.Int64]
    assert (dims.name, dims.kind, dims.cardinality) == ("SIZES", "Value", "+")
    assert isinstance(dims.value_type, astx.Int64)
    assert dims.loc.line == 6
    shared, marker = dynamic.slots
    assert shared is elem
    assert marker.kind == "..."
    assert (marker.loc.line, marker.loc.col) == (7, 5)
