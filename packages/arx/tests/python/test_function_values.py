"""
title: Typed function values across Arx modules and native calls.
"""

import shutil

from pathlib import Path

import pytest

from arxpy import ArtifactKind, CompileError, Compiler, ParseError
from llvmlite import binding as llvm

DOC = "```\ntitle: Typed function values\n```\n"


def test_route_handlers(tmp_path: Path) -> None:
    """
    title: Register imported handlers and dispatch with class values.
    parameters:
      tmp_path: Temporary directory for the application modules.
    """
    (tmp_path / "handlers.x").write_text(
        DOC
        + """class Request:
  path: str = "/health"

class Response:
  status: i32 = 200

fn health(request: Request) -> Response:
  assert request.path == "/health"
  return Response()

fn unavailable(request: Request) -> Response:
  raise ValueError("service unavailable")


code: const :: i32 = 207


fn status(code: i32 = code) -> i32:
  return code
"""
    )
    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + """import (Request, Response, health) from handlers
import handlers

type Handler = Callable[[Request], Response]


@<[*ARGS, **KWARGS], R>
fn capture(
  target: Callable[[*@{ARGS}, **@{KWARGS}], @{R}]
) -> Callable[[*@{ARGS}, **@{KWARGS}], @{R}]:
  return target

fn register(handler: Handler, routes: &&list[Handler]) -> none:
  routes.append(handler)

fn lookup(routes: &list[Handler], index: i32) -> Handler:
  return routes[index]

fn main() -> i32:
  status: auto = capture(handlers.status)
  assert status() == 207
  assert status(code=201) == 201
  routes: list[Handler]
  register(health, &&routes)
  register(handlers.unavailable, &&routes)

  request: Request = Request()
  selected: Handler = lookup(&routes, 0)
  response: Response = selected(request)
  assert response.status == 200
  generic_handler: Callable[..., Response] = selected
  generic_response: Response = generic_handler(request)
  assert generic_response.status == 200

  selected = lookup(&routes, 1)
  try:
    selected(request)
    assert false, "the callback should raise"
  except ValueError as error:
    assert error.message == "service unavailable"
  return 0
"""
    )
    compiler = Compiler()
    parsed = compiler.parse_file(source)
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    if shutil.which("clang") is None:
        pytest.skip("native function-value tests require clang")
    artifact = compiler.compile(parsed, output=tmp_path / "program")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ("handler: Callable[[i64], i32] = increment", "cannot assign"),
        ("handler: Callable[[i32], i64] = increment", "cannot assign"),
        ("handler: Callable[..., i64] = increment", "cannot assign"),
        ("handler: Callable[[i32], i32] = external", "cannot be used"),
        ("handler: Callable[[none], i32] = increment", "by-value parameters"),
        ("assert selected() == 1", "expects 1 arguments"),
        ("assert selected(value=1) == 1", "only positional"),
        ("assert selected(false) == 1", "expects Int32"),
    ],
)
def test_reject_invalid_function_values(statement: str, message: str) -> None:
    """
    title: Reject mismatched signatures and calls before LLVM lowering.
    parameters:
      statement: Declaration or call under test.
      message: Expected semantic diagnostic fragment.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(
        DOC
        + f"""extern external(value: i32) -> i32

fn increment(value: i32) -> i32:
  return value + 1

fn main() -> i32:
  selected: Callable[[i32], i32] = increment
  {statement}
  return 0
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(parsed)
    assert any(message in item.message for item in error.value.diagnostics)


def test_callable_requires_parameter_list() -> None:
    """
    title: Require an explicit parameter list within a Callable annotation.
    """
    with pytest.raises(ParseError):
        Compiler().parse_string(
            DOC
            + """fn check(handler: Callable[i32, i32]) -> none:
  assert false
"""
        )


def test_direct_callable_object(tmp_path: Path) -> None:
    """
    title: Invoke an inherited call hook on the same mutable receiver.
    parameters:
      tmp_path: Temporary directory for the compiled executable.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(
        DOC
        + """class Counter:
  value: i32 = 10
  dropped: static var :: i32 = 0

  fn __del__(self) -> none:
    Counter.dropped = Counter.dropped + 1

  fn __call__(self, step: i32) -> i32:
    self.value = self.value + step
    return self.value


class Derived(Counter):
  tag: i32 = 0


type Handler = Callable[[i32], i32]

class Offset(Derived):
  fn __call__(self, step: i32) -> i32:
    return self.value + step + 100

fn increment(step: i32) -> i32:
  return step + 1

class Holder:
  callback: Derived
  plain: Handler = increment

  fn __init__(self) -> none:
    self.callback = Derived()

fn make_handler() -> Handler:
  counter: Derived = Derived()
  return counter

fn twice(handler: Handler) -> i32:
  handler(1)
  return handler(2)

fn exercise() -> none:
  routes: list[Handler]
  routes.append(make_handler())
  alias: Handler = routes[0]
  routes[0] = make_handler()
  assert twice(alias) == 13
  assert routes[0](5) == 15
  assert Counter.dropped == 0
  erased: Callable[..., i32] = alias
  assert erased(1) == 14
  try:
    erased()
    assert false
  except TypeError as error:
    expected: str = "arguments do not match the stored Callable signature"
    assert error.message == expected
  holder: Holder = Holder()
  assert holder.callback(3) == 13
  assert holder.plain(3) == 4

fn main() -> i32:
  exercise()
  assert Counter.dropped == 3
  counter: Derived = Derived()
  assert counter(2) == 12
  assert counter(step=3) == 15
  assert counter.__call__(1) == 16
  base: Counter = Offset()
  handler: Handler = base
  assert handler(1) == 111
  return 0
"""
    )
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    if shutil.which("clang") is None:
        pytest.skip("native function-value tests require clang")
    artifact = compiler.compile(parsed, output=tmp_path / "program")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


def test_configured_callable(tmp_path: Path) -> None:
    """
    title: Bind a grouped call hook through a mixed configured signature.
    parameters:
      tmp_path: Temporary directory for the linked program.
    """
    compiler = Compiler()
    source = (
        DOC
        + """@<[*ARGS, **KWARGS], R>
class Constant:
  result: @{R}

  fn __init__(self, result: @{R}) -> none:
    self.result = result

  fn __call__(self, *args: @{ARGS}, **kwargs: @{KWARGS}) -> @{R}:
    return self.result

fn digits(right: i32, left: i32) -> i32:
  return right * 10 + left

fn main() -> i32:
  op: auto = Constant<[i32, strict: bool, tag: i64], bool>(true)
  callback: Callable[[i32, strict: bool, tag: i64], bool] = op
  assert callback(1, tag=7, strict=true)
  plain: Callable[[right: i32, left: i32], i32] = digits
  assert plain(left=2, right=6) == 62
  return 0
"""
    )
    parsed = compiler.parse_string(source)
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    for call, message in [
        ("callback(1, true, 7)", "keyword-only"),
        ("callback(1, tag=7)", "missing required"),
        ("callback(1, tag=7, mode=true)", "unknown argument"),
    ]:
        with pytest.raises(CompileError) as error:
            compiler.check(
                compiler.parse_string(
                    source.replace("callback(1, tag=7, strict=true)", call)
                )
            )
        assert any(message in item.message for item in error.value.diagnostics)
    if shutil.which("clang") is None:
        pytest.skip("native function-value tests require clang")
    executable = compiler.compile(parsed, output=tmp_path / "configured")
    result = compiler.run(executable, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


@pytest.mark.parametrize(
    ("class_name", "signature", "note"),
    [
        ("Overloaded", "Callable[..., i32]", "ambiguous __call__"),
        ("Overloaded", "Callable[[i32], bool]", "parameter and result types"),
        ("Generic", "Callable[[i32], i32]", "concrete specialization"),
        ("Borrowed", "Callable[..., i64]", "by-value __call__"),
    ],
)
def test_callable_conversion_diagnostics(
    class_name: str, signature: str, note: str
) -> None:
    """
    title: Diagnose rejected class conversions at the typed binding.
    parameters:
      class_name: Class supplying candidate call hooks.
      signature: Destination callable contract.
      note: Expected explanation of the mismatch.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + f"""class Overloaded:
  fn __call__(self, key: i32) -> i32:
    return key
  fn __call__(self, flag: bool) -> i32:
    return 1

class Borrowed:
  fn __call__(self, items: &list[i32]) -> i64:
    return len(items)

class Generic:
  @<T: i32 | i64>
  fn __call__(self, key: @{{T}}) -> @{{T}}:
    return key

fn main() -> i32:
  handler: {signature} = {class_name}()
  return 0
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    assert any(note in item.message for item in error.value.diagnostics)


@pytest.mark.parametrize(
    ("statement", "diagnostic"),
    [
        ('invoke(search, "q", 5, limit=6)', "duplicate argument 'limit'"),
        ("invoke(search, limit=5)", "missing required argument"),
        ('invoke(search, "q", extra=1)', "unknown argument 'extra'"),
        ("invoke(collides)", "collides"),
        ("invoke(erased, 1)", "unspecified callable"),
        ("invoke(fixed, key=1)", "unknown argument 'key'"),
        ("invoke(keywords, 1)", "keyword-only parameter"),
        ("invoke(Object())", "known signature"),
        ("restricted(truth)", "does not satisfy bound"),
        ("integers(search)", "does not satisfy bound for 'A'"),
        ("invoke<i32, i32>(identity, 1)", "expected Group"),
        ('invoke<[str, limit: i32], i32>(search, "q")', "missing required"),
        ('invoke<[str, limit: i32], i32>(search, "q", 5)', "keyword-only"),
    ],
)
def test_capture_binding_diagnostics(statement: str, diagnostic: str) -> None:
    """
    title: Diagnose invalid captures and supplied operands before lowering.
    parameters:
      statement: Invocation to analyze.
      diagnostic: Expected binding diagnostic.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + f"""@<[*ARGS, **KWARGS], R>
fn invoke(
  target: Callable[[*@{{ARGS}}, **@{{KWARGS}}], @{{R}}],
  *args: @{{ARGS}},
  **kwargs: @{{KWARGS}}
) -> @{{R}}:
  return target(*args, **kwargs)


@<[*ARGS, **KWARGS], R: i32>
fn restricted(target: Callable[[*@{{ARGS}}, **@{{KWARGS}}], @{{R}}]) -> @{{R}}:
  return target()


@<[*A: i32, **K], R>
fn integers(
  target: Callable[[*@{{A}}, **@{{K}}], @{{R}}]
) -> Callable[[*@{{A}}, **@{{K}}], @{{R}}]:
  return target


fn truth() -> bool:
  return true


class Object:
  fn __call__(self, value: i32) -> i32:
    return value


fn search(query: str, limit: i32 = 10) -> i32:
  return limit


fn collides(target: i32 = 1) -> i32:
  return target


fn identity(key: i32) -> i32:
  return key


fn main() -> i32:
  fixed: Callable[[i32], i32] = identity
  keywords: Callable[[key: i32], i32] = identity
  erased: Callable[..., i32] = fixed
  {statement}
  return 0
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    messages = [item.message for item in error.value.diagnostics]
    assert any(diagnostic in message for message in messages), messages


@pytest.mark.parametrize(
    "header", ["@<R, *A, **K>", "@<[*A, **B], [*C, **K], R>"]
)
def test_capture_requires_one_declared_group(header: str) -> None:
    """
    title: Reject unrelated packs in a callable annotation at declaration.
    parameters:
      header: Template header with independently declared pack names.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + header
        + "\n"
        + """fn keep(
  f: Callable[[*@{A}, **@{K}], @{R}]
) -> Callable[[*@{A}, **@{K}], @{R}]:
  return f
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    messages = [d.message for d in error.value.diagnostics]
    assert any("same declared group" in message for message in messages), (
        messages
    )


def test_capture_rejects_mixed_projection_owners() -> None:
    """
    title: Reject independently sourced positional and keyword projections.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + """@<[*ARGS, **KWARGS], [*OTHER, **OPTIONS], R>
fn mixed(
  a: Callable[[*@{ARGS}, **@{KWARGS}], @{R}],
  b: Callable[[*@{OTHER}, **@{OPTIONS}], @{R}],
  *args: @{ARGS},
  **kwargs: @{OPTIONS}
) -> @{R}:
  return a(*args, **kwargs)
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    assert any(
        "same parameter list" in d.message for d in error.value.diagnostics
    )
