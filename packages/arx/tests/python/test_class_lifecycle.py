"""
title: Constructors, references, and resource-owning class execution.
"""

import shutil
import subprocess

from pathlib import Path

import astx
import pytest

from arx.codegen import ArxBuilder
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.parser import Parser
from irx.analysis import SemanticError
from irx.builder.runtime.exceptions import (
    exception_record_env,
    parse_exception_output,
)
from llvmlite import binding as llvm

from .file_support import analyze_arx as analyze

COUNTER = """class Counter:
  value: i32 = 0
  fn __init__(self, value: i32 = 3) -> none:
    self.value = value
    return none
  fn __del__(self) -> none:
    print(self.value)
    return none
"""


def parsed(declarations: str, body: str) -> astx.Module:
    """
    title: Parse a documented lifecycle regression.
    parameters:
      declarations: Declarations.
      body: Statements forming the body.
    returns: Parsed a documented lifecycle regression.
    """
    ArxIO.string_to_buffer(
        "```\ntitle: Class lifecycle regression\n```\n"
        + declarations
        + "\nfn main() -> i32:\n"
        + "\n".join("  " + line for line in body.splitlines())
        + "\n  return 0\n"
    )
    return Parser().parse(Lexer().lex())


def run_class(
    tmp_path: Path, declarations: str, body: str
) -> subprocess.CompletedProcess[str]:
    """
    title: Verify LLVM and run native lifecycle behavior.
    parameters:
      tmp_path: Temporary directory for this test.
      declarations: Declarations.
      body: Statements forming the body.
    returns: 'Result of this operation: verify LLVM and run native lifecycle
      behavior.'
    """
    if shutil.which("clang") is None:
        pytest.skip("native lifecycle execution requires clang")
    module = parsed(declarations, body)
    builder = ArxBuilder()
    text = builder.translate(module)
    llvm.parse_assembly(text).verify()
    output = tmp_path / "program"
    builder._build_from_ir_result(text, str(output), True, "auto")
    return subprocess.run(
        [str(output)],
        env=exception_record_env(),
        cwd=tmp_path,
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )


@pytest.mark.parametrize("arguments", ["", "7", "value=7", "value=7,"])
def test_constructor_forms(tmp_path: Path, arguments: str) -> None:
    """
    title: Constructor defaults and positional/named arguments share one hook.
    parameters:
      tmp_path: Temporary directory for this test.
      arguments: Arguments supplied to the call.
    """
    result = run_class(
        tmp_path, COUNTER, f"value: Counter = Counter({arguments})"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ("3\n" if not arguments else "7\n")


@pytest.mark.parametrize(
    "arguments",
    [
        "1, 2",
        "unknown=1",
        "self=1",
        "1, value=2",
        "value=1, value=2",
        'value="wrong"',
    ],
)
def test_constructor_binding_errors(arguments: str) -> None:
    """
    title: Invalid constructor bindings fail before execution.
    parameters:
      arguments: Arguments supplied to the call.
    """
    with pytest.raises(SemanticError, match="constructor"):
        analyze(parsed(COUNTER, f"Counter({arguments})"))


def test_missing_constructor_parameter() -> None:
    """
    title: Required constructor parameters cannot be silently omitted.
    """
    declarations = COUNTER.replace("value: i32 = 3", "value: i32")
    with pytest.raises(SemanticError, match="missing constructor"):
        analyze(parsed(declarations, "Counter()"))


def test_alias_replacement_and_borrowed_return(tmp_path: Path) -> None:
    """
    title: Aliases and identity returns preserve lifetime and identity.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = (
        COUNTER
        + """fn identity(value: Counter) -> Counter:
  return value
fn produce() -> Counter:
  local: Counter = Counter(value=4)
  return identity(local)
"""
    )
    result = run_class(
        tmp_path,
        declarations,
        """first: Counter = produce()
alias: Counter = first
first = first
first = Counter(value=8)
assert alias.value == 4
print("alive")""",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "alive\n4\n8\n"


def test_keyword_evaluation_order(tmp_path: Path) -> None:
    """
    title: Constructor keyword order is evaluation order, not parameter order.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Pair:
  sum: i32 = 0
  fn __init__(self, first: i32, second: i32 = 2) -> none:
    self.sum = first + second
    return none
fn value(number: i32) -> i32:
  print(number)
  return number
"""
    result = run_class(
        tmp_path,
        declarations,
        "p: Pair = Pair(second=value(2), first=value(1))\nassert p.sum == 3",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "2\n1\n"


def test_inheritance_drop_order(tmp_path: Path) -> None:
    """
    title: Shared ancestors initialize once and drop in reverse storage order.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Root:
  fn __init__(self) -> none:
    print("root init")
    return none
  fn __del__(self) -> none:
    print("root drop")
    return none
class Left(Root):
  fn __del__(self) -> none:
    print("left drop")
    return none
class Right(Root):
  fn __del__(self) -> none:
    print("right drop")
    return none
class Child(Left, Right):
  fn __del__(self) -> none:
    print("child drop")
    return none
fn produce() -> Root:
  return Child()
"""
    result = run_class(tmp_path, declarations, "value: Root = produce()")
    assert result.returncode == 0, result.stderr
    assert (
        result.stdout
        == "root init\nchild drop\nright drop\nleft drop\nroot drop\n"
    )


def test_receiver_pin_before_later_argument_effects(tmp_path: Path) -> None:
    """
    title: Evaluated receivers survive later argument effects.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = (
        COUNTER.replace(
            "  fn __del__",
            """  fn read(self, offset: i32) -> i32:
    return self.value + offset
  fn __del__""",
        )
        + """class Holder:
  child: Counter
  fn __init__(self) -> none:
    self.child = Counter(value=1)
    return none
fn replace_child(holder: Holder) -> i32:
  holder.child = Counter(value=9)
  return 0
"""
    )
    result = run_class(
        tmp_path,
        declarations,
        "holder: Holder = Holder()\n"
        "assert holder.child.read(replace_child(holder)) == 1",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "1\n9\n"


RESOURCE = """class Log:
  path: str = ""
  handle: file
  fn __init__(self, path: str, mode: str = "w") -> none:
    self.path = path
    self.handle = open(self.path, mode=mode)
    return none
  fn write(self, text: str) -> i64:
    return self.handle.write(text)
  fn close(self) -> none:
    self.handle.close()
    return none
fn create(path: str) -> Log:
  local: Log = Log(mode="w", path=path)
  return local
fn write_file() -> none:
  log: Log = create("data" + ".txt")
  assert log.write("saved") == 5
  return none
"""


def test_owned_file_and_string_fields(tmp_path: Path) -> None:
    """
    title: Final class release closes files before the caller's next operation.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    result = run_class(
        tmp_path,
        RESOURCE,
        """write_file()
input: file = open("data.txt")
assert input.read() == "saved"
log: Log = create("explicit.txt")
log.close()""",
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "data.txt").read_bytes() == b"saved"


@pytest.mark.parametrize(
    "constructor",
    [
        "return none",
        'self.handle = open("x", "w")\n'
        'self.handle = open("y", "w")\nreturn none',
        'self.handle.read()\nself.handle = open("x", "w")\nreturn none',
    ],
)
def test_public_file_fields_use_class_initialization(
    tmp_path: Path, constructor: str
) -> None:
    """
    title: Public file references may be empty or replaced, but not
      dereferenced empty.
    parameters:
      tmp_path: Temporary directory for this test.
      constructor: Constructor.
    """
    declarations = (
        "class Log:\n  handle: file\n  fn __init__(self) -> none:\n"
        + "\n".join("    " + line for line in constructor.splitlines())
        + "\n"
    )
    result = run_class(tmp_path, declarations, "Log()")
    assert result.returncode == (1 if "read()" in constructor else 0), (
        result.stderr
    )
    if "read()" in constructor:
        assert "ARX-RUNTIME-CLASS-001" in result.stderr


@pytest.mark.parametrize("body", ["value.__init__()", "value.__del__()"])
def test_hooks_cannot_be_called_explicitly(body: str) -> None:
    """
    title: Source cannot reinitialize or manually destroy class objects.
    parameters:
      body: Statements forming the body.
    """
    with pytest.raises(SemanticError, match="explicitly"):
        analyze(parsed(COUNTER, "value: Counter = Counter()\n" + body))


@pytest.mark.parametrize("name", ["__inti__", "__str__", "__new__"])
def test_unsupported_dunder_methods_fail_in_analysis(name: str) -> None:
    """
    title: Parse ordinary identifiers but reject unsupported class protocols.
    parameters:
      name: Name identifying the declaration or operation.
    """
    declarations = (
        f"class Value:\n  fn {name}(self) -> none:\n    return none\n"
    )
    with pytest.raises(
        SemanticError, match="dunder method names are reserved"
    ):
        analyze(parsed(declarations, "Value()"))


@pytest.mark.parametrize(
    "name", ["init", "deinit", "_helper", "__helper", "helper__"]
)
def test_non_protocol_method_names_remain_ordinary(
    tmp_path: Path, name: str
) -> None:
    """
    title: Old hook names and partial underscore prefixes are ordinary APIs.
    parameters:
      tmp_path: Temporary directory for this test.
      name: Name identifying the declaration or operation.
    """
    declarations = f"""class Value:
  value: i32 = 0
  fn {name}(self, value: i32) -> i32:
    self.value = value
    return self.value
"""
    result = run_class(
        tmp_path,
        declarations,
        "value: Value = Value()\nassert value.value == 0\n"
        f"assert value.{name}(7) == 7",
    )
    assert result.returncode == 0, result.stderr
    with pytest.raises(SemanticError, match="constructor"):
        analyze(parsed(declarations, "Value(7)"))


@pytest.mark.parametrize(
    "declarations",
    [
        "class Node:\n  child: Node\n",
        "class A:\n  child: B\nclass B:\n  child: A\n",
        "class Base:\n  value: i32 = 0\nclass Node(Base):\n  child: Base\n",
    ],
)
def test_ownership_cycles_are_rejected(declarations: str) -> None:
    """
    title: Ownership graphs reject recursive and subtype cycles.
    parameters:
      declarations: Declarations.
    """
    with pytest.raises(SemanticError, match="cyclic"):
        analyze(parsed(declarations, "return 0"))


def test_null_class_reference_is_checked(tmp_path: Path) -> None:
    """
    title: Empty class slots fail diagnostically instead of dereferencing null.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = COUNTER + "class Holder:\n  child: Counter\n"
    result = run_class(
        tmp_path,
        declarations,
        "value: Holder = Holder()\nprint(value.child.value)",
    )
    assert result.returncode == 1
    assert "ARX-RUNTIME-CLASS-001" in result.stderr


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("key: auto = &owner.mutable", "requires a const numeric or Boolean"),
        ("key: auto = &&owner.key", "only support read-only borrows"),
        ("consume(&&owner.key)", "only support read-only borrows"),
        ("key: auto = &owner.text", "requires a const numeric or Boolean"),
        ("key: auto = &owner.secret", "is not accessible from this context"),
        ("key: auto = &Tagged().key", "requires a named receiver"),
        ("key: auto = &Tagged.static_key", "requires a scalar variable"),
        ("key: auto = &owner.key\nkey = 8", "cannot write through read-only"),
        ("key: auto = &owner.key\nowner = Tagged()", "while it is borrowed"),
        ("read(&owner.key, (owner = Tagged()))", "call operands overlap"),
    ],
)
def test_const_field_borrow_diagnostics(body: str, message: str) -> None:
    """
    title: Reject field loans without stable access and receiver storage.
    parameters:
      body: Field borrow operation under test.
      message: Expected semantic diagnostic.
    """
    declarations = """class Tagged:
  key: const :: i32 = 5
  mutable: i32 = 0
  text: const :: str = "tag"
  secret: private const :: i32 = 1
  static_key: static const :: i32 = 7

fn read(key: &i32, owner: Tagged) -> i32:
  return key + owner.key

fn consume(key: &&i32) -> none:
  return none
"""
    with pytest.raises(SemanticError, match=message):
        analyze(parsed(declarations, "owner: Tagged = Tagged()\n" + body))


def test_field_borrow_survives_exception_from_scope_cleanup() -> None:
    """
    title: Reject replacing a retargeted field receiver after cleanup raises.
    """
    declarations = """class Resource:
  key: const :: i32 = 5
  fn __del__(self) -> none:
    raise ValueError("cleanup")
"""
    body = """first: Resource = Resource()
next: Resource = Resource()
key: &i32 = &first.key
try:
  if true:
    scoped: Resource = Resource()
    key = &next.key
except ValueError:
  next = Resource()
"""
    with pytest.raises(SemanticError, match="cannot write 'next'"):
        analyze(parsed(declarations, body))


def test_ordinary_keyword_calls_parse() -> None:
    """
    title: Ordinary method keywords preserve their value expressions.
    """
    module = parsed(COUNTER, "c: Counter = Counter()\nc.read(offset=1)")
    main = module.nodes[-1]
    assert isinstance(main, astx.FunctionDef)
    call = main.body.nodes[1]
    assert isinstance(call, astx.MethodCall)
    assert [keyword.name for keyword in call.keywords] == ["offset"]


def test_nonprefix_base_fields_in_hooks(tmp_path: Path) -> None:
    """
    title: Base hooks and base views address the concrete object's own fields.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Left:
  left: i32 = 11
class Right:
  right: i32 = 0
  fn __init__(self, value: i32 = 23) -> none:
    self.right = value
    return none
  fn __del__(self) -> none:
    print(self.right)
    return none
class Child(Left, Right):
  child: i32 = 31
fn produce() -> Right:
  return Child()
"""
    result = run_class(
        tmp_path,
        declarations,
        "base: Right = produce()\nassert base.right == 23\nbase.right = 29",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "29\n"


def test_owned_field_initializers(tmp_path: Path) -> None:
    """
    title: Declaration initializers bind self and independently own resources.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = (
        COUNTER
        + """class Log:
  path: str = "owned.txt"
  handle: file = open(self.path, mode="w")
  child: Counter = Counter(value=17)
fn write() -> none:
  log: Log = Log()
  assert log.handle.write("saved") == 5
  log.path = "changed"
  log.path = log.path
  return none
"""
    )
    result = run_class(
        tmp_path,
        declarations,
        "write()\n"
        'input: file = open("owned.txt")\nassert input.read() == "saved"',
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "17\n"


def test_partial_constructor_drops_only_completed_hooks(
    tmp_path: Path,
) -> None:
    """
    title: Checked failure rolls back resources but skips incomplete hooks.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Base:
  name: str = "base"
  fn __del__(self) -> none:
    print(self.name)
    return none
class Child(Base):
  handle: file
  fn __init__(self) -> none:
    self.handle = open("missing-directory/file.txt", "w")
    return none
  fn __del__(self) -> none:
    print("incomplete")
    return none
"""
    result = run_class(tmp_path, declarations, "Child()")
    assert result.returncode != 0
    assert "ARX-RUNTIME-FILE-001" in result.stderr
    assert result.stdout == "base\n"


@pytest.mark.parametrize(
    "body",
    [
        "alias: Counter = self\n    return none",
        "self.read()\n    return none",
    ],
)
def test_lifecycle_self_cannot_escape(body: str) -> None:
    """
    title: Hook receivers cannot be aliased or invoke ordinary self methods.
    parameters:
      body: Statements forming the body.
    """
    declaration = (
        """class Counter:
  fn read(self) -> i32:
    return 1
  fn __init__(self) -> none:
    """
        + body
        + "\n"
    )
    with pytest.raises(SemanticError, match="lifecycle self"):
        analyze(parsed(declaration, "Counter()"))


def test_required_base_arguments_are_rejected() -> None:
    """
    title: Implicit base construction never invents forwarding arguments.
    """
    declarations = COUNTER.replace("value: i32 = 3", "value: i32")
    declarations += "class Child(Counter):\n  other: i32 = 0\n"
    with pytest.raises(SemanticError, match="base constructor requires"):
        analyze(parsed(declarations, "Child()"))


def test_parameter_rebinding_keeps_caller_reference(tmp_path: Path) -> None:
    """
    title: Rebinding a parameter replaces only its independent local reference.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = (
        COUNTER
        + """fn rebind(value: Counter) -> none:
  value = Counter(value=8)
  assert value.value == 8
  return none
"""
    )
    result = run_class(
        tmp_path,
        declarations,
        "original: Counter = Counter(value=4)\nrebind(original)\n"
        "assert original.value == 4\nprint(1)",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "8\n1\n4\n"


def test_lexical_loop_and_early_return_cleanup(tmp_path: Path) -> None:
    """
    title: Loop-body and early-return owners release on their actual exits.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = (
        COUNTER
        + """fn loop() -> none:
  for number: i32 = 0; number < 3; number + 1:
    value: Counter = Counter(value=number)
  return none
fn early(flag: bool) -> none:
  value: Counter = Counter(value=9)
  if flag:
    return none
  else:
    return none
"""
    )
    result = run_class(
        tmp_path, declarations, "loop()\nearly(true)\nearly(false)"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "0\n1\n2\n9\n9\n"


def test_public_file_fields_can_share_one_object(tmp_path: Path) -> None:
    """
    title: Public class fields alias one stream without copying its native
      handle.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Log:
  first: file = open("log.txt", "w")
  second: file = self.first
"""
    result = run_class(
        tmp_path,
        declarations,
        'log: Log = Log()\nlog.first.write("saved")\nlog.second.write("!")',
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "log.txt").read_text() == "saved!"


def test_field_drop_failure_continues_other_fields(tmp_path: Path) -> None:
    """
    title: Native drop failure preserves its error and consumes later fields.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    if not Path("/dev/full").exists():
        pytest.skip("requires the POSIX failing-write device")
    declarations = (
        COUNTER
        + """class Failing:
  first: Counter = Counter(value=1)
  handle: file = open("/dev/full", "w")
  second: Counter = Counter(value=2)
  fn __init__(self) -> none:
    self.handle.write("buffered")
    return none
"""
    )
    result = run_class(tmp_path, declarations, "Failing()")
    assert result.returncode != 0
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.type_name == "builtins.exceptions::class::OSError"
    assert report.code == "ARX-RUNTIME-FILE-001"
    assert result.stdout == "2\n1\n"


def test_base_defaults_use_abi_conversions(tmp_path: Path) -> None:
    """
    title: Default base-hook arguments use the declared ABI width.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Base:
  value: i64 = 0
  fn __init__(self, value: i64 = 7) -> none:
    self.value = value
    return none
class Child(Base):
  extra: i32 = 0
"""
    result = run_class(
        tmp_path,
        declarations,
        "value: Child = Child()\nassert value.value == 7",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "declaration",
    [
        "class Item:\n  fn __init__() -> static :: none:\n    return none\n",
        "class Item:\n"
        "  fn __del__(self, value: i32) -> none:\n    return none\n",
        "class Item:\n  fn __init__(self) -> i32:\n    return 1\n",
        "class Item:\n  fn __init__(self) -> none:\n    return none\n"
        "  fn __init__(self, value: i32) -> none:\n    return none\n",
    ],
)
def test_invalid_hook_declarations(declaration: str) -> None:
    """
    title: Lifecycle hooks cannot acquire unsafe ordinary-method shapes.
    parameters:
      declaration: Declaration being processed.
    """
    with pytest.raises(SemanticError, match="lifecycle hook"):
        analyze(parsed(declaration, ""))


def test_constructor_allocation_failure_releases_argument(
    tmp_path: Path,
) -> None:
    """
    title: Constructor allocation failure consumes its evaluated temporaries.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    from irx.builder.runtime.features import (  # noqa: PLC0415
        NativeArtifact,
    )
    from irx.builder.runtime.linking import (  # noqa: PLC0415
        link_executable,
    )

    if shutil.which("clang") is None:
        pytest.skip("native fault injection requires clang")
    declarations = (
        COUNTER
        + """class Holder:
  child: Counter
  fn __init__(self, child: Counter) -> none:
    self.child = child
    return none
"""
    )
    builder = ArxBuilder()
    text = builder.translate(parsed(declarations, "Holder(child=Counter(7))"))
    module = llvm.parse_assembly(text)
    module.verify()
    primary = tmp_path / "module.o"
    primary.write_bytes(builder.translator.target_machine.emit_object(module))
    wrapper = tmp_path / "fault.c"
    wrapper.write_text(
        """#include <stddef.h>
#include <stdint.h>
typedef int32_t (*drop_callback)(void*, void*, char*);
int32_t __real_irx_class_create(size_t, drop_callback, void**, char*);
void* __real_calloc(size_t count, size_t size);
static int fail_allocation = 0;
void* __wrap_calloc(size_t count, size_t size) {
  if (fail_allocation) {
    fail_allocation = 0;
    return NULL;
  }
  return __real_calloc(count, size);
}
int32_t __wrap_irx_class_create(size_t size, drop_callback drop,
                              void** output, char* error) {
  static int calls = 0;
  /* Fail Holder allocation, not context creation or the Counter argument. */
  fail_allocation = ++calls == 2;
  return __real_irx_class_create(size, drop, output, error);
}
""",
        encoding="utf-8",
    )
    program = tmp_path / "program"
    link_executable(
        primary_object=primary,
        output_file=program,
        artifacts=(
            *builder.translator.runtime_features.native_artifacts(),
            NativeArtifact("c_source", wrapper),
        ),
        linker_flags=("-Wl,--wrap=calloc", "-Wl,--wrap=irx_class_create"),
    )
    result = subprocess.run(
        [str(program)],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode != 0
    assert "ARX-RUNTIME-CLASS-001" in result.stderr
    assert "allocation failed" in result.stderr
    assert result.stdout == "7\n"


def test_failed_replacement_rolls_back_current_field(tmp_path: Path) -> None:
    """
    title: A consuming release error cannot revisit the stale field generation.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    if not Path("/dev/full").exists():
        pytest.skip("requires the POSIX failing-write device")
    declarations = """class Base:
  fn __del__(self) -> none:
    print("base")
    return none
class Failing(Base):
  handle: file = open("/dev/full", "w")
  fn __init__(self) -> none:
    self.handle.write("buffered")
    return none
class Holder:
  child: Base = Failing()
  fn __init__(self) -> none:
    self.child = Base()
    return none
"""
    result = run_class(tmp_path, declarations, "Holder()")
    assert result.returncode != 0
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.type_name == "builtins.exceptions::class::OSError"
    assert report.code == "ARX-RUNTIME-FILE-001"
    assert result.stdout == "base\nbase\n"


def test_class_list_storage_is_rejected() -> None:
    """
    title: List expressions cannot hide an unsupported strong class owner.
    """
    with pytest.raises(SemanticError, match="owned lists support"):
        analyze(parsed(COUNTER, "[Counter()]"))


def test_constructor_in_hook_can_use_later_class(tmp_path: Path) -> None:
    """
    title: Hook construction uses predeclared layouts and dispatch tables.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Holder:
  child: Leaf
  fn __init__(self) -> none:
    self.child = Leaf(value=7)
    return none
class Leaf:
  value: i32 = 0
  fn __init__(self, value: i32) -> none:
    self.value = value
    return none
  fn read(self) -> i32:
    return self.value
"""
    result = run_class(
        tmp_path,
        declarations,
        "holder: Holder = Holder()\nassert holder.child.read() == 7",
    )
    assert result.returncode == 0, result.stderr


def test_scalar_union_field_is_preserved(tmp_path: Path) -> None:
    """
    title: Resource exclusions do not reject existing scalar-union storage.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """type Number = i32 | i64
class Value:
  number: Number = 7
  init: private :: i32 = 1
"""
    result = run_class(tmp_path, declarations, "value: Value = Value()")
    assert result.returncode == 0, result.stderr


def test_string_field_reads_survive_later_replacement(tmp_path: Path) -> None:
    """
    title: Evaluated string fields snapshot their allocation generation.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    declarations = """class Log:
  path: str = "old"
fn replace(log: Log) -> i32:
  log.path = "replacement with different storage"
  return 0
fn read(text: str, ignored: i32) -> none:
  assert text == "old"
  return none
"""
    result = run_class(
        tmp_path,
        declarations,
        """log: Log = Log()
read(log.path, replace(log))
snapshot: str = log.path
log.path = "third"
assert snapshot == "replacement with different storage"
assert log.path == "third"
""",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("member", "message"),
    [
        ("return self.data", "cannot escape its receiver"),
        ("self.data = values", "requires an owned value"),
        ("self.data = moved\n    return moved", "after a move"),
    ],
)
def test_owned_list_field_escape(member: str, message: str) -> None:
    """
    title: Reject a field escape, borrowed transfer, or reuse of a moved list.
    parameters:
      member: Statements in the tested method.
      message: Expected analysis diagnostic.
    """
    source = (
        """class Buffer:
  data: list[i32]
  fn read(self, values: &list[i32]) -> list[i32]:
    moved: list[i32] = [4]
    """
        + member
        + "\n    return [0]\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(parsed(source, "Buffer()"))


def test_list_field_faults_and_last_drop(tmp_path: Path) -> None:
    """
    title: Count published buffers through partial construction and
      replacement.
    parameters:
      tmp_path: Temporary compilation directory.
    """
    from irx.builder.runtime.features import NativeArtifact  # noqa: PLC0415
    from irx.builder.runtime.linking import link_executable  # noqa: PLC0415

    if shutil.which("clang") is None:
        pytest.skip("native lifetime accounting requires clang")
    declarations = """import copy from stdlib.memory

class Buffers:
  first: private :: list[str]
  second: private :: list[str]
  fn __init__(self, words: &list[str]) -> none:
    self.first = copy(words)
    self.second = copy(words)
  fn replace(self, words: &list[str]) -> none:
    incoming: list[str] = copy(words)
    self.first = incoming
  fn select(self, words: &list[str]) -> i64:
    self.replace(&words)
    return 0
  fn replace_and_read(self, words: &list[str]) -> str:
    return self.first[self.select(&words)]
  fn snapshot(self) -> list[str]:
    return copy(self.first)
  fn head(self) -> str:
    return self.first[0]
  fn __del__(self) -> none:
    print("drop")
"""
    body = """words: list[str] = ["old"]
try:
  Buffers(&words)
  assert false
except RuntimeError:
  assert words[0] == "old"
pair: Buffers = Buffers(&words)
alias: Buffers = pair
words[0] = "new"
try:
  pair.replace(&words)
  assert false
except RuntimeError:
  assert alias.head() == "old"
assert pair.replace_and_read(&words) == "new"
assert alias.head() == "new"
snapshot: list[str] = alias.snapshot()
snapshot[0] = "mine"
assert pair.head() == "new"
"""
    builder = ArxBuilder()
    module = llvm.parse_assembly(builder.translate(parsed(declarations, body)))
    module.verify()
    primary = tmp_path / "program.o"
    primary.write_bytes(builder.translator.target_machine.emit_object(module))
    artifacts = builder.translator.runtime_features.native_artifacts()
    header = next(
        item.path.parent
        for item in artifacts
        if item.path.name == "irx_list_runtime.c"
    )
    wrapper = tmp_path / "account.c"
    wrapper.write_text(
        """#include <assert.h>
#include <stdlib.h>
#include "irx_list_runtime.h"
static int attempts, released;
static void *owners[7];
int32_t __real_irx_list_clone(const irx_list*, irx_list*);
void __real_irx_list_destroy(irx_list*);
static void verify(void) { assert(attempts == 7 && released == 5); }
int32_t __wrap_irx_list_clone(const irx_list* source, irx_list* output) {
  if (!attempts) atexit(verify);
  int attempt = ++attempts;
  assert(attempt <= 7);
  if (attempt == 2 || attempt == 5) return IRX_LIST_ALLOCATION_FAILED;
  int32_t status = __real_irx_list_clone(source, output);
  if (!status) owners[attempt - 1] = output->data;
  return status;
}
void __wrap_irx_list_destroy(irx_list* value) {
  for (int i = 0; value->data && i < attempts; ++i) {
    if (owners[i] == value->data) { owners[i] = NULL; ++released; }
  }
  __real_irx_list_destroy(value);
}
""",
        encoding="utf-8",
    )
    program = tmp_path / "account"
    link_executable(
        primary_object=primary,
        output_file=program,
        artifacts=(*artifacts, NativeArtifact("c_source", wrapper, (header,))),
        linker_flags=(
            "-Wl,--wrap=irx_list_clone",
            "-Wl,--wrap=irx_list_destroy",
        ),
    )
    result = subprocess.run(
        [str(program)], text=True, capture_output=True, timeout=15, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "drop\n"


@pytest.mark.parametrize(
    ("use", "message"),
    [
        (
            "ragged: list[list[i32]] = [[1], [2, 3]]\n"
            "matrix: MyTensor[i32, 2, 2] = MyTensor(&ragged)",
            "incompatible type",
        ),
        (
            "series: MySeries[i32] = MySeries(&values)\nseries.values = []",
            "not accessible",
        ),
        (
            "volume: Volume[i32, 1] = Volume(&values)\nvolume.shape[0] = 2",
            "assignment target",
        ),
    ],
)
def test_owned_collection_boundaries(
    monkeypatch: pytest.MonkeyPatch, use: str, message: str
) -> None:
    """
    title: Reject ragged input, external resizing, and writes to static shape.
    parameters:
      monkeypatch: Select the project containing the compiled fixture.
      use: Invalid collection use in the caller.
      message: Diagnostic raised before lowering.
    """
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    declarations = (
        "import (MyTensor, MySeries, Volume) "
        "from tests.arx.support.owned_collections\n"
    )
    with pytest.raises(SemanticError, match=message):
        analyze(parsed(declarations, "values: list[i32] = [1]\n" + use))
