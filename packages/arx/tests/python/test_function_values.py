"""
title: Typed function values across Arx modules and native calls.
"""

import shutil

from pathlib import Path

import pytest

from arx.parser import load_type_prelude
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
"""
    )
    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + """import Callable as Callback from stdlib.typing

import (Request, Response, health) from handlers
import handlers

type Handler = Callback[[Request], Response]

fn register(handler: Handler, routes: &&list[Handler]) -> none:
  routes.append(handler)

fn lookup(routes: &list[Handler], index: i32) -> Handler:
  return routes[index]

fn main() -> i32:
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


def test_ambient_type_constructor_name_comes_from_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    title: Load an ambient constructor under the name in the source prelude.
    parameters:
      tmp_path: Temporary resource root for the custom type prelude.
      monkeypatch: Override the bundled resource root for this test.
    """
    stdlib = tmp_path / "stdlib"
    stdlib.mkdir()
    (stdlib / "typing.x").write_text(
        DOC + "type Callback = function_signature\n"
    )
    monkeypatch.setattr("arx.parser.files", lambda _package: tmp_path)
    load_type_prelude.cache_clear()
    try:
        compiler = Compiler()
        parsed = compiler.parse_string(
            DOC
            + """fn answer() -> i32:
  return 42

fn main() -> i32:
  callback: Callback[[], i32] = answer
  return callback() - 42
"""
        )
        artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
        assert artifact.llvm_ir is not None
        llvm.parse_assembly(artifact.llvm_ir).verify()
    finally:
        load_type_prelude.cache_clear()


def test_type_constructor_is_not_a_runtime_value(tmp_path: Path) -> None:
    """
    title: Reject a type constructor when accessed as a module value.
    parameters:
      tmp_path: Temporary directory for the importing source module.
    """
    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + """import stdlib.typing as typing

fn main() -> i32:
  typing.Callable
  return 0
"""
    )
    compiler = Compiler()
    parsed = compiler.parse_file(source)
    with pytest.raises(CompileError) as error:
        compiler.check(parsed)
    assert any(
        "only valid in a type" in item.message
        for item in error.value.diagnostics
    )
