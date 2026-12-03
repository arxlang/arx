"""
title: Tests for builder base helpers.
"""

import sys

from typing import Any, Mapping, Sequence

import astx
import pytest

from astx import system as astx_system
from irx import system
from irx.builder.base import (
    Builder,
    BuilderVisitor,
    CommandError,
    CommandResult,
    run_command,
)

EXIT_CODE = 7
EXIT_CODE_NOT_FOUND = 127


class _DummyVisitor(BuilderVisitor):
    """
    title: Minimal visitor for delegation tests.
    """

    def translate(self, expr: astx.AST) -> str:
        """
        title: Translate.
        parameters:
          expr: Expression to process.
        returns: 'Result of this operation: translate.'
        """
        return f"translated:{expr.__class__.__name__}"


class _DummyBuilder(Builder):
    """
    title: Concrete Builder for unit tests.
    attributes:
      translator: Translator.
    """

    def __init__(self) -> None:
        """
        title: Initialize _DummyBuilder.
        """
        super().__init__()
        self.translator: _DummyVisitor = _DummyVisitor()

    def build(self, expr: astx.AST, output_file: str) -> None:
        """
        title: Build.
        parameters:
          expr: Expression to process.
          output_file: Destination file for generated output.
        """
        self.output_file = output_file


def test_run_command_success() -> None:
    """
    title: run_command should return a CommandResult with stdout on success.
    """
    result = run_command([sys.executable, "-c", "print('ok', end='')"])
    assert isinstance(result, CommandResult)
    assert result.stdout == "ok"
    assert result.returncode == 0
    assert result.success is True


def test_run_command_nonzero_raises() -> None:
    """
    title: run_command should raise CommandError on non-zero exit by default.
    """
    with pytest.raises(CommandError) as exc_info:
        run_command([sys.executable, "-c", "raise SystemExit(7)"])
    assert exc_info.value.result.returncode == EXIT_CODE


def test_run_command_nonzero_no_raise() -> None:
    """
    title: run_command with raise_on_error=False should return result instead
      of raising.
    """
    result = run_command(
        [sys.executable, "-c", "raise SystemExit(7)"], raise_on_error=False
    )
    assert isinstance(result, CommandResult)
    assert result.returncode == EXIT_CODE
    assert result.success is False


def test_builder_visitor_translate_not_implemented() -> None:
    """
    title: Base visitor translate should raise when not overridden.
    """
    visitor = BuilderVisitor()
    with pytest.raises(Exception, match=r"Not implemented yet\."):
        visitor.translate(astx.LiteralInt32(1))


def test_builder_visitor_visit_not_implemented() -> None:
    """
    title: Shared base visit should raise for unimplemented builder nodes.
    """
    visitor = BuilderVisitor()
    with pytest.raises(
        NotImplementedError,
        match=r"BuilderVisitor\.visit\(LiteralInt32\) is not implemented",
    ):
        visitor.visit(astx.LiteralInt32(1))


def test_builder_translate_delegates_to_translator() -> None:
    """
    title: Builder.translate should delegate to configured translator.
    """
    builder = _DummyBuilder()
    result: str = builder.translate(astx.LiteralInt32(1))
    assert result == "translated:LiteralInt32"


def test_run_command_capture_stderr_false_preserves_stdout() -> None:
    """
    title: run_command with capture_stderr=False should still capture stdout.
    """
    result = run_command(
        [sys.executable, "-c", "print('ok', end='')"],
        capture_stderr=False,
    )
    assert result.stdout == "ok"
    assert result.stderr == ""


def test_run_command_missing_executable_raises() -> None:
    """
    title: run_command should raise CommandError for a missing
      executable when raise_on_error=True.
    """
    with pytest.raises(CommandError) as exc_info:
        run_command(["/no/such/binary"], raise_on_error=True)
    assert exc_info.value.result.returncode == EXIT_CODE_NOT_FOUND


def test_run_command_missing_executable_no_raise() -> None:
    """
    title: run_command with raise_on_error=False should return a result for
      a missing executable instead of raising.
    """
    result = run_command(["/no/such/binary"], raise_on_error=False)
    assert isinstance(result, CommandResult)
    assert result.returncode == EXIT_CODE_NOT_FOUND
    assert result.success is False
    assert result.stderr != ""


def test_builder_run_forwards_all_kwargs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    title: Forward run options and request machine-readable child errors.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
    """
    calls: list[dict[str, Any]] = []
    fake_bin = ".tmp/tests/fake-bin"
    fake_result = CommandResult(
        stdout="done", stderr="", returncode=0, command=[fake_bin]
    )

    def _fake_run(
        command: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        capture_stderr: bool = True,
        raise_on_error: bool = True,
        debug: bool = False,
    ) -> CommandResult:
        """
        title: Fake run.
        parameters:
          command: Command.
          env: Environment supplied to the executable.
          capture_stderr: Whether to use capture stderr.
          raise_on_error: Whether to use raise on error.
          debug: Whether to use debug.
        returns: 'Result of this operation: fake run.'
        """
        assert env is not None
        calls.append(
            {
                "command": list(command),
                "runtime_format": env.get("ARX_RUNTIME_FORMAT"),
                "capture_stderr": capture_stderr,
                "raise_on_error": raise_on_error,
                "debug": debug,
            }
        )
        return fake_result

    builder = _DummyBuilder()
    builder.output_file = fake_bin
    monkeypatch.setenv("ARX_RUNTIME_FORMAT", "human")
    monkeypatch.setattr("irx.builder.base.run_command", _fake_run)

    result = builder.run(
        capture_stderr=False, raise_on_error=False, debug=True
    )
    assert result == fake_result
    assert calls == [
        {
            "command": [fake_bin],
            "runtime_format": "records",
            "capture_stderr": False,
            "raise_on_error": False,
            "debug": True,
        }
    ]


def test_system_node_aliases() -> None:
    """
    title: Preserve the identity and exports of ASTx system-node aliases.
    """
    for name in ("AssertStmt", "Cast", "PrintExpr"):
        assert getattr(system, name) is getattr(astx_system, name)
        assert name in system.__all__
