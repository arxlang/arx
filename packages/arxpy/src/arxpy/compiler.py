"""
title: Typed programmatic facade for the Arx compiler pipeline.
summary: Provide parse, check, compile, artifact, and execution APIs without
  exposing CLI state. Heavy frontend, semantic, and LLVM modules are imported
  only when an operation needs them, keeping `import arxpy` lightweight.
  Compiler operations are serialized because the current Arx lexer reads
  a process-wide source buffer; each lowering operation uses a fresh backend
  builder.
"""

# Compiler dependencies are intentionally operation-local to keep metadata and
# import-only use independent of LLVM initialization.
# ruff: noqa: PLC0415

from __future__ import annotations

import subprocess
import threading

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import astx

from public import private, public
from typeguard import TypeCheckError

from arxpy.diagnostics import Diagnostic, DiagnosticSeverity
from arxpy.errors import CompileError, ExecutionError, ParseError
from arxpy.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.module_interfaces import ImportResolver, ParsedModule
    from irx.builder.runtime.exceptions import ExceptionReport

COMPILER_LOCK = threading.RLock()


@public
@typechecked
class ArtifactKind(Enum):
    """
    title: Kind of output requested from the compiler.
    """

    AUTO = "auto"
    LLVM_IR = "llvm-ir"
    OBJECT = "object"
    EXECUTABLE = "executable"


@public
@typechecked
@dataclass(frozen=True, init=False)
class ParsedProgram:
    """
    title: Parsed Arx source plus stable source attribution.
    attributes:
      module: Module to process.
      source: Source input to process.
      filename: Source or resource filename.
      module_name: Module name to resolve.
      origin: Origin.
      has_source_imports: Whether has source imports.
    """

    module: astx.Module
    source: str
    filename: str
    module_name: str
    origin: Path | None = None
    has_source_imports: bool = False

    def __init__(
        self,
        module: astx.Module,
        source: str,
        filename: str,
        module_name: str,
        origin: Path | None = None,
        has_source_imports: bool = False,
    ) -> None:
        """
        title: Initialize an attributed parsed program.
        parameters:
          module: Module to process.
          source: Source input to process.
          filename: Source or resource filename.
          module_name: Module name to resolve.
          origin: Origin.
          has_source_imports: Whether has source imports.
        """
        object.__setattr__(self, "module", module)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "filename", filename)
        object.__setattr__(self, "module_name", module_name)
        object.__setattr__(self, "origin", origin)
        object.__setattr__(
            self,
            "has_source_imports",
            has_source_imports,
        )


@public
@typechecked
@dataclass(frozen=True, init=False)
class CheckedProgram:
    """
    title: Program that completed semantic analysis successfully.
    attributes:
      parsed: Parsed.
    """

    parsed: ParsedProgram

    def __init__(self, parsed: ParsedProgram) -> None:
        """
        title: Initialize a semantically checked program.
        parameters:
          parsed: Parsed.
        """
        object.__setattr__(self, "parsed", parsed)


@public
@typechecked
@dataclass(frozen=True, init=False)
class CompilationArtifact:
    """
    title: Materialized compiler output.
    attributes:
      kind: Kind of value or operation.
      path: Path to the input or output resource.
      llvm_ir: LLVM IR.
    """

    kind: ArtifactKind
    path: Path | None
    llvm_ir: str | None = None

    def __init__(
        self,
        kind: ArtifactKind,
        path: Path | None,
        llvm_ir: str | None = None,
    ) -> None:
        """
        title: Initialize a materialized compiler artifact.
        parameters:
          kind: Kind of value or operation.
          path: Path to the input or output resource.
          llvm_ir: LLVM IR.
        """
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "llvm_ir", llvm_ir)


@public
@typechecked
@dataclass(frozen=True, init=False)
class ExecutionResult:
    """
    title: Captured result of running an executable artifact.
    summary: A completed nonzero execution remains result data. The exception
      property decodes an uncaught Arx exception when stderr contains a valid
      runtime report; it does not raise a Python compiler exception.
    attributes:
      exit_code: Exit code.
      stdout: Stdout.
      stderr: Stderr.
      exception: Exception being handled.
    """

    exit_code: int
    stdout: str
    stderr: str

    def __init__(self, exit_code: int, stdout: str, stderr: str) -> None:
        """
        title: Initialize a captured execution result.
        parameters:
          exit_code: Exit code.
          stdout: Stdout.
          stderr: Stderr.
        """
        object.__setattr__(self, "exit_code", exit_code)
        object.__setattr__(self, "stdout", stdout)
        object.__setattr__(self, "stderr", stderr)

    @property
    def exception(self) -> ExceptionReport | None:
        """
        title: Decode an uncaught Arx exception as execution data.
        summary: Return None for ordinary output or a malformed record. Import
          the runtime parser only on access, preserving lightweight metadata
          use.
        returns: Decoded an uncaught Arx exception as execution data.
        """
        from irx.builder.runtime.exceptions import parse_exception_output

        return parse_exception_output(self.stderr)


@private
@typechecked
def api_diagnostic(
    message: str,
    *,
    filename: str,
    code: str,
) -> Diagnostic:
    """
    title: Build one facade-originated error diagnostic.
    parameters:
      message: Diagnostic or output message.
      filename: Source or resource filename.
      code: Source code or diagnostic identifier.
    returns: Constructed one facade-originated error diagnostic.
    """
    return Diagnostic(
        severity=DiagnosticSeverity.ERROR,
        message=message,
        filename=filename,
        line=None,
        column=None,
        code=code,
    )


@private
@typechecked
def compile_diagnostics(
    error: object,
    *,
    filename: str,
) -> list[Diagnostic]:
    """
    title: Translate a structured IRx failure into public diagnostics.
    parameters:
      error: Error being reported or inspected.
      filename: Source or resource filename.
    returns: 'Result of this operation: translate a structured IRx failure
      into public diagnostics.'
    """
    from arxpy.diagnostics import from_irx

    diagnostic = getattr(error, "diagnostic", None)
    if diagnostic is not None:
        return [from_irx(diagnostic, filename=filename)]

    bag = getattr(error, "diagnostics", None)
    records = getattr(bag, "diagnostics", ())
    return [from_irx(record, filename=filename) for record in records]


@private
@typechecked
def has_imports(module: astx.Module) -> bool:
    """
    title: Return whether a parsed module contains source imports.
    parameters:
      module: Module to process.
    returns: Whether a parsed module contains source imports.
    """
    return any(
        isinstance(node, (astx.ImportStmt, astx.ImportFromStmt))
        for node in module.nodes
    )


@private
@typechecked
def has_main(module: astx.Module) -> bool:
    """
    title: Return whether a module defines the executable entry point.
    parameters:
      module: Module to process.
    returns: Whether a module defines the executable entry point.
    """
    return any(
        isinstance(node, astx.FunctionDef) and node.prototype.name == "main"
        for node in module.nodes
    )


@private
@typechecked
def program_context(
    program: ParsedProgram,
) -> tuple[ParsedModule, ImportResolver] | None:
    """
    title: Build import and native capabilities from a program's origin.
    parameters:
      program: Program.
    returns: Constructed import and native capabilities from a program's
      origin.
    """
    if not has_imports(program.module) and program.origin is None:
        return None
    source_imports = [
        node
        for node in program.module.nodes
        if isinstance(node, (astx.ImportStmt, astx.ImportFromStmt))
    ]
    ambient_modules = {
        "builtins.files",
        "builtins.exceptions",
    }
    filesystem_imports = any(
        (
            node.level != 0 or node.module not in ambient_modules
            if isinstance(node, astx.ImportFromStmt)
            else any(alias.name not in ambient_modules for alias in node.names)
        )
        for node in source_imports
    )
    if (
        program.origin is None
        and program.has_source_imports
        and filesystem_imports
    ):
        diagnostic = api_diagnostic(
            "imports from in-memory source require a filesystem origin",
            filename=program.filename,
            code="ARXPY-IMPORT-001",
        )
        raise CompileError(
            "semantic analysis failed",
            diagnostics=[diagnostic],
        )

    from arx.main import FileImportResolver
    from arx.settings import ArxProjectError

    input_files = () if program.origin is None else (str(program.origin),)
    file_resolver = FileImportResolver(input_files)
    try:
        root = file_resolver.prepare_module(
            program.module,
            program.module_name,
            str(program.origin) if program.origin is not None else None,
        )
    except ArxProjectError as error:
        raise CompileError(
            "native package configuration failed",
            diagnostics=[
                api_diagnostic(
                    str(error),
                    filename=program.filename,
                    code="ARX-PACKAGE-NATIVE-001",
                )
            ],
        ) from None
    resolver: ImportResolver = file_resolver
    return root, resolver


@private
@typechecked
def resolved_output_path(
    program: ParsedProgram,
    kind: ArtifactKind,
    output: str | Path | None,
) -> Path:
    """
    title: Resolve a caller-owned materialized artifact path.
    parameters:
      program: Program.
      kind: Kind of value or operation.
      output: Output destination or generated result.
    returns: Resolved a caller-owned materialized artifact path.
    """
    if output is not None:
        return Path(output).expanduser().resolve()
    if program.origin is None:
        diagnostic = api_diagnostic(
            "an output path is required when compiling in-memory source",
            filename=program.filename,
            code="ARXPY-OUTPUT-001",
        )
        raise CompileError("compilation failed", diagnostics=[diagnostic])

    suffix = ".o" if kind is ArtifactKind.OBJECT else ""
    return program.origin.with_suffix(suffix).resolve()


@public
@typechecked
class Compiler:
    """
    title: Reusable facade for parse, check, compile, and run operations.
    summary: 'Operations are safe to repeat and serialized across Compiler
      instances while the frontend uses its process-wide input buffer. The
      facade never creates an implicit temporary artifact: callers provide
      an output path for in-memory compilation, while file compilation defaults
      beside the source. Unknown internal exceptions are not hidden as user
      diagnostics.'
    """

    def parse_string(
        self,
        source: str,
        *,
        filename: str = "<string>",
        module_name: str = "main",
    ) -> ParsedProgram:
        """
        title: Parse Arx source text.
        parameters:
          source: Source input to process.
          filename: Source or resource filename.
          module_name: Module name to resolve.
        returns: Parsed arx source text.
        """
        from arx.exceptions import ArxError as FrontendError
        from arx.io import ArxIO
        from arx.lexer import Lexer
        from arx.parser import Parser
        from arx.parser.state import SourceKind

        from arxpy.diagnostics import from_arx_error

        try:
            with COMPILER_LOCK:
                ArxIO.string_to_buffer(source)
                kind = (
                    SourceKind.INTERFACE
                    if filename.endswith(".xi")
                    else SourceKind.IMPLEMENTATION
                )
                module = Parser().parse(
                    Lexer(source_name=filename).lex(),
                    module_name,
                    source_kind=kind,
                )
        except FrontendError as error:
            diagnostic = from_arx_error(error, filename=filename)
            raise ParseError(
                "source parsing failed",
                diagnostics=[diagnostic],
            ) from None

        return ParsedProgram(
            module=module,
            source=source,
            filename=filename,
            module_name=module_name,
            has_source_imports=has_imports(module),
        )

    def parse_file(self, path: str | Path) -> ParsedProgram:
        """
        title: Read and parse one UTF-8 Arx source file.
        parameters:
          path: Path to the input or output resource.
        returns: Read and parse one UTF-8 Arx source file.
        """
        from arx.exceptions import ArxError as FrontendError
        from arx.exceptions import SourceError
        from arx.main import get_module_name_from_file_path
        from arx.module_sources import (
            lex_module_sources,
            parse_module_parts,
            sources_for_file,
        )

        from arxpy.diagnostics import from_arx_error

        source_path = Path(path).expanduser().absolute()
        module_name = get_module_name_from_file_path(str(source_path))
        try:
            with COMPILER_LOCK:
                sources = sources_for_file(source_path)
                parts = []
                source = ""
                entry_is_interface = source_path == sources.interface
                for kind, content, tokens in lex_module_sources(sources):
                    if entry_is_interface == (kind.value == ".xi"):
                        source = content
                    parts.append((kind, tokens))
                module = parse_module_parts(parts, module_name)
        except SourceError as error:
            code = (
                "ARXPY-SOURCE-001"
                if error.code
                in {"ARX-SOURCE-READ-001", "ARX-SOURCE-ENCODING-001"}
                else error.code
            )
            raise ParseError(
                "source loading failed",
                diagnostics=[
                    api_diagnostic(
                        str(error), filename=str(source_path), code=code
                    )
                ],
            ) from None
        except FrontendError as error:
            raise ParseError(
                "source parsing failed",
                diagnostics=[from_arx_error(error, filename=str(source_path))],
            ) from None
        return ParsedProgram(
            module=module,
            source=source,
            filename=str(source_path),
            module_name=module_name,
            origin=source_path,
            has_source_imports=has_imports(module),
        )

    def check(self, program: ParsedProgram) -> CheckedProgram:
        """
        title: Run semantic analysis without lowering or materialization.
        parameters:
          program: Program.
        returns: 'Result of this operation: run semantic analysis without
          lowering or materialization.'
        """
        from arx.main import inject_ambient_builtin_imports
        from irx.analysis import analyze_module, analyze_modules
        from irx.diagnostics import IRxDiagnosticError, SemanticError

        try:
            with COMPILER_LOCK:
                inject_ambient_builtin_imports(program.module)
                context = program_context(program)
                if context is None:
                    analyze_module(program.module)
                else:
                    root, resolver = context
                    analyze_modules(root, resolver)
        except (IRxDiagnosticError, SemanticError) as error:
            diagnostics = compile_diagnostics(
                error,
                filename=program.filename,
            )
            raise CompileError(
                "semantic analysis failed",
                diagnostics=diagnostics,
            ) from None

        return CheckedProgram(parsed=program)

    def compile(
        self,
        program: ParsedProgram | CheckedProgram,
        *,
        kind: ArtifactKind = ArtifactKind.AUTO,
        output: str | Path | None = None,
        link_mode: Literal["auto", "pie", "no-pie"] = "auto",
    ) -> CompilationArtifact:
        """
        title: Lower a program and optionally materialize a host artifact.
        parameters:
          program: Program.
          kind: Kind of value or operation.
          output: Output destination or generated result.
          link_mode: Link mode.
        returns: Lowered a program and optionally materialize a host artifact.
        """
        from arx.codegen import ArxBuilder
        from arx.main import inject_ambient_builtin_imports
        from irx.diagnostics import IRxDiagnosticError, SemanticError

        parsed = (
            program.parsed if isinstance(program, CheckedProgram) else program
        )
        requested_kind = kind
        interface_root = parsed.filename.endswith(".xi")
        if requested_kind is ArtifactKind.AUTO:
            requested_kind = (
                ArtifactKind.EXECUTABLE
                if not interface_root and has_main(parsed.module)
                else ArtifactKind.OBJECT
            )
        if requested_kind is ArtifactKind.EXECUTABLE and interface_root:
            raise CompileError(
                "compilation failed",
                diagnostics=[
                    api_diagnostic(
                        "an interface cannot be run as a program",
                        filename=parsed.filename,
                        code="ARXPY-ENTRY-001",
                    )
                ],
            )
        if requested_kind is ArtifactKind.EXECUTABLE and not has_main(
            parsed.module
        ):
            diagnostic = api_diagnostic(
                "an executable requires a top-level 'main' function",
                filename=parsed.filename,
                code="ARXPY-ENTRY-001",
            )
            raise CompileError("compilation failed", diagnostics=[diagnostic])
        if link_mode not in {"auto", "pie", "no-pie"}:
            diagnostic = api_diagnostic(
                "link_mode must be one of: auto, pie, no-pie",
                filename=parsed.filename,
                code="ARXPY-LINK-MODE-001",
            )
            raise CompileError("compilation failed", diagnostics=[diagnostic])

        try:
            with COMPILER_LOCK:
                inject_ambient_builtin_imports(parsed.module)
                context = program_context(parsed)
                builder = ArxBuilder()
                if requested_kind is ArtifactKind.LLVM_IR:
                    if context is None:
                        llvm_ir = builder.translate(parsed.module)
                    else:
                        root, resolver = context
                        llvm_ir = builder.translate_modules(root, resolver)
                    output_path = None
                    if output is not None:
                        output_path = Path(output).expanduser().resolve()
                        output_path.write_text(llvm_ir, encoding="utf-8")
                    return CompilationArtifact(
                        kind=requested_kind,
                        path=output_path,
                        llvm_ir=llvm_ir,
                    )

                output_path = resolved_output_path(
                    parsed,
                    requested_kind,
                    output,
                )
                if context is None:
                    builder.build(
                        parsed.module,
                        str(output_path),
                        link=requested_kind is ArtifactKind.EXECUTABLE,
                        link_mode=link_mode,
                    )
                else:
                    root, resolver = context
                    builder.build_modules(
                        root,
                        resolver,
                        str(output_path),
                        link=requested_kind is ArtifactKind.EXECUTABLE,
                        link_mode=link_mode,
                    )
                return CompilationArtifact(
                    kind=requested_kind,
                    path=output_path,
                )
        except (IRxDiagnosticError, SemanticError) as error:
            diagnostics = compile_diagnostics(
                error,
                filename=parsed.filename,
            )
            raise CompileError(
                "compilation failed",
                diagnostics=diagnostics,
            ) from None
        except OSError as error:
            diagnostic = api_diagnostic(
                str(error),
                filename=parsed.filename,
                code="ARXPY-ARTIFACT-001",
            )
            raise CompileError(
                "artifact materialization failed",
                diagnostics=[diagnostic],
            ) from None

    def compile_file(
        self,
        path: str | Path,
        *,
        kind: ArtifactKind = ArtifactKind.AUTO,
        output: str | Path | None = None,
        link_mode: Literal["auto", "pie", "no-pie"] = "auto",
    ) -> CompilationArtifact:
        """
        title: Parse and compile one source file.
        parameters:
          path: Path to the input or output resource.
          kind: Kind of value or operation.
          output: Output destination or generated result.
          link_mode: Link mode.
        returns: Parsed and compile one source file.
        """
        return self.compile(
            self.parse_file(path),
            kind=kind,
            output=output,
            link_mode=link_mode,
        )

    def run(
        self,
        artifact: CompilationArtifact,
        *,
        args: Sequence[str] = (),
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> ExecutionResult:
        """
        title: Run an executable artifact without invoking a shell.
        summary: Capture machine-readable exception reports for the execution
          result.
        parameters:
          artifact: Artifact.
          args: Arguments supplied to the operation.
          cwd: Cwd.
          env: Environment used by the subprocess or compiler.
          timeout: Time limit for the operation.
        returns: 'Result of this operation: run an executable artifact without
          invoking a shell.'
        """
        if isinstance(args, (str, bytes)):
            raise TypeCheckError(
                "argument 'args' must be a non-string sequence of strings"
            )
        if (
            artifact.kind is not ArtifactKind.EXECUTABLE
            or artifact.path is None
        ):
            diagnostic = api_diagnostic(
                "only executable artifacts can be run",
                filename=str(artifact.path or "<artifact>"),
                code="ARXPY-EXECUTABLE-001",
            )
            raise ExecutionError(
                "execution failed",
                diagnostics=[diagnostic],
            )

        from irx.builder.runtime.exceptions import exception_record_env

        try:
            completed = subprocess.run(
                [str(artifact.path), *tuple(args)],
                cwd=None if cwd is None else str(cwd),
                env=exception_record_env(env),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            diagnostic = api_diagnostic(
                f"execution exceeded timeout of {error.timeout} seconds",
                filename=str(artifact.path),
                code="ARXPY-EXECUTION-TIMEOUT-001",
            )
            raise ExecutionError(
                "execution timed out",
                diagnostics=[diagnostic],
            ) from None
        except OSError as error:
            diagnostic = api_diagnostic(
                str(error),
                filename=str(artifact.path),
                code="ARXPY-EXECUTION-001",
            )
            raise ExecutionError(
                "execution failed",
                diagnostics=[diagnostic],
            ) from None

        return ExecutionResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


__all__ = [
    "ArtifactKind",
    "CheckedProgram",
    "CompilationArtifact",
    "Compiler",
    "ExecutionResult",
    "ParsedProgram",
]
