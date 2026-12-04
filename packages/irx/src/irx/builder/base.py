"""
title: Base builder abstractions and command helpers.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Sequence

import astx

from plum import dispatch

from irx.base.visitors.base import BaseVisitor
from irx.base.visitors.protocols import typed_visit
from irx.builder.runtime.exceptions import exception_record_env
from irx.typecheck import typechecked

logger = logging.getLogger(__name__)


@typechecked
@dataclass
class CommandResult:
    """
    title: Structured result from a shell command.
    attributes:
      stdout: Stdout.
      stderr: Stderr.
      returncode: Returncode.
      command: Command.
      success: Whether to use success.
    """

    stdout: str
    stderr: str
    returncode: int
    command: Sequence[str]

    @property
    def success(self) -> bool:
        """
        title: Return True if the command exited with code 0.
        returns: True if the command exited with code 0.
        """
        return self.returncode == 0


@typechecked
class CommandError(RuntimeError):
    """
    title: Raised when a shell command exits with a non-zero status.
    attributes:
      result: Result of the operation.
    """

    def __init__(self, result: CommandResult) -> None:
        """
        title: Initialize CommandError.
        parameters:
          result: Result of the operation.
        """
        self.result: CommandResult = result
        super().__init__(
            f"Command {list(result.command)!r} failed "
            f"(exit {result.returncode}):\n{result.stderr.strip()}"
        )


@typechecked
def run_command(
    command: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    capture_stderr: bool = True,
    raise_on_error: bool = True,
    debug: bool = False,
) -> CommandResult:
    """
    title: Run a shell command and return a structured CommandResult.
    parameters:
      command: Command.
      env: Explicit child environment, or None to inherit the current one.
      capture_stderr:
        default: true
        description: Whether to use capture stderr.
      raise_on_error:
        default: true
        description: Whether to use raise on error.
      debug:
        default: false
        description: Whether to use debug.
    returns: 'Result of this operation: run a shell command and return a
      structured CommandResult.'
    raises:
      CommandError: When the command exits non-zero and raise_on_error=True.
    """
    if debug:
        logger.debug("run_command: %s", list(command))

    stderr_arg = subprocess.PIPE if capture_stderr else None

    try:
        proc = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=stderr_arg,
            text=True,
            env=env,
        )
    except FileNotFoundError as exc:
        result = CommandResult(
            stdout="",
            stderr=str(exc),
            returncode=127,
            command=command,
        )
        if raise_on_error:
            raise CommandError(result) from exc
        return result

    result = CommandResult(
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        returncode=proc.returncode,
        command=command,
    )

    if debug:
        logger.debug(
            "exit=%d stdout=%r stderr=%r",
            result.returncode,
            result.stdout[:200],
            result.stderr[:200],
        )

    if raise_on_error and not result.success:
        raise CommandError(result)

    return result


@typechecked
class BuilderVisitor(BaseVisitor):
    """
    title: Builder translator visitor built on the shared visitor base.
    """

    @typed_visit
    @dispatch
    def visit(self, node: astx.AST) -> None:
        """
        title: Visit AST nodes.
        parameters:
          node: Syntax node to process.
        """
        super().visit(node)

    def translate(self, node: astx.AST) -> str:
        """
        title: Translate an ASTx expression to string.
        parameters:
          node: Expression to process.
        returns: 'Result of this operation: translate an ASTx expression
          to string.'
        examples: >-
          self.visit(node)

          return str(self.result)
        """
        raise Exception("Not implemented yet.")


@typechecked
class Builder(ABC):
    """
    title: ASTx Builder.
    attributes:
      translator: Translator.
      tmp_path: Temporary directory for this test.
      output_file: Destination file for generated output.
      sh_args: Sh args.
      runtime_feature_names: Runtime feature names.
    """

    translator: BuilderVisitor
    tmp_path: str
    output_file: str

    sh_args: dict[str, Any]
    runtime_feature_names: set[str]

    def __init__(self) -> None:
        """
        title: Initialize Builder object.
        """
        self.translator = BuilderVisitor()
        self.tmp_path = ""
        self.output_file = ""
        self.sh_args: dict[str, Any] = dict(
            _in=sys.stdin,
            _out=sys.stdout,
            _err=sys.stderr,
            _env=os.environ,
            # _new_session=True,
        )
        self.runtime_feature_names = set()

    def module(self) -> astx.Module:
        """
        title: Create a new ASTx Module.
        returns: Created a new ASTx Module.
        """
        return astx.Module()

    def translate(self, expr: astx.AST) -> str:
        """
        title: Transpile ASTx to LLVM-IR.
        parameters:
          expr: Expression to process.
        returns: 'Result of this operation: transpile ASTx to LLVM-IR.'
        """
        return self.translator.translate(expr)

    def activate_runtime_feature(self, feature_name: str) -> None:
        """
        title: Activate a native runtime feature for this compilation unit.
        parameters:
          feature_name: Name of feature.
        """
        self.runtime_feature_names.add(feature_name)

    @abstractmethod
    def build(
        self,
        node: astx.AST,
        output_file: str,  # noqa: F841, RUF100
    ) -> None:
        """
        title: Transpile ASTx to LLVM-IR and build an executable file.
        parameters:
          node: Expression to process.
          output_file: Destination file for generated output.
        """
        ...

    def run(
        self,
        *,
        capture_stderr: bool = True,
        raise_on_error: bool = True,
        debug: bool = False,
    ) -> CommandResult:
        """
        title: Run the generated executable.
        summary: Request machine-readable exception reports for consumers
          of the command result.
        parameters:
          capture_stderr:
            default: true
            description: Whether to use capture stderr.
          raise_on_error:
            default: true
            description: Whether to use raise on error.
          debug:
            default: false
            description: Whether to use debug.
        returns: 'Result of this operation: run the generated executable.'
        """
        return run_command(
            [self.output_file],
            env=exception_record_env(),
            capture_stderr=capture_stderr,
            raise_on_error=raise_on_error,
            debug=debug,
        )
