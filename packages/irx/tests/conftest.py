"""
title: General configuration module for pytest.
"""

import ctypes
import os
import subprocess
import tempfile

from collections.abc import Iterator
from contextlib import contextmanager
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, cast

import astx
import pytest

from irx.analysis import ModuleKey, ParsedModule
from irx.analysis.exception_types import builtin_exception_module
from irx.builder import Builder as LLVMBuilder
from irx.builder import Visitor as LLVMVisitor
from irx.builder.base import Builder, CommandResult
from irx.builder.runtime.linking import compile_native_artifacts
from irx.builder.runtime.record_batch import (
    ensure_record_batch_shared_library,
)
from irx.native import BuiltinClassBinding
from llvmlite import binding as llvm
from llvmlite import ir

TEST_DATA_PATH = Path(__file__).parent / "data"
WORKSPACE_PATH = Path(__file__).resolve().parents[3]
TEST_TEMP_PATH = WORKSPACE_PATH / ".tmp" / "tests"
os.environ.setdefault(
    "IRX_NATIVE_CACHE_DIR",
    str(WORKSPACE_PATH / ".tmp" / "irx-native-cache"),
)


def workspace_test_temp_root() -> Path:
    """
    title: Return the workspace-local temporary directory for tests.
    returns: The workspace-local temporary directory for tests.
    """
    TEST_TEMP_PATH.mkdir(parents=True, exist_ok=True)
    return TEST_TEMP_PATH


@contextmanager
def workspace_tmpdir_env() -> Iterator[Path]:
    """
    title: Temporarily route Python temp files into the workspace.
    returns: 'Result of this operation: temporarily route Python temp files
      into the workspace.'
    yields: Values yielded by this iterator.
    """
    temp_root = workspace_test_temp_root()
    original_tmpdir = os.environ.get("TMPDIR")
    os.environ["TMPDIR"] = str(temp_root)
    try:
        yield temp_root
    finally:
        if original_tmpdir is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = original_tmpdir


@pytest.fixture(scope="session", autouse=True)
def use_workspace_tmpdir() -> Iterator[None]:
    """
    title: Route tempfile defaults into the workspace during tests.
    returns: 'Result of this operation: route tempfile defaults into the
      workspace during tests.'
    yields: Values yielded by this iterator.
    """
    with workspace_tmpdir_env():
        yield


def similarity(text_a: str, text_b: str) -> float:
    """
    title: Calculate the similarity between two strings.
    parameters:
      text_a: Text a.
      text_b: Text b.
    returns: 'Result of this operation: calculate the similarity between
      two strings.'
    """
    return SequenceMatcher(None, text_a, text_b).ratio()


def check_result(
    action: str,
    builder: Builder,
    module: astx.Module,
    expected_file: str = "",
    expected_output: str | None = None,
    similarity_factor: float = 0.35,  # TODO: change it to 0.95
    tolerance: float = 1e-4,
) -> None:
    """
    title: Check the result for translation or build.
    parameters:
      action: Action.
      builder: Builder generating the intermediate representation.
      module: Module to process.
      expected_file: File containing expected.
      expected_output: Expected output.
      similarity_factor: Similarity factor.
      tolerance: Tolerance.
    """
    if action == "build":
        if expected_output is not None:
            assert_build_output(builder, module, expected_output)
        else:
            build_and_run(builder, module)

    elif action == "translate":
        with open(TEST_DATA_PATH / expected_file, "r") as f:
            expected = f.read()
        ir_result = translate_ir(builder, module)
        print(" TEST ".center(80, "="))
        print("==== EXPECTED =====")
        print(f"\n{expected}\n")
        print("==== results =====")
        print(f"\n{ir_result}\n")
        print("=" * 80)
        assert similarity(ir_result, expected) >= similarity_factor


def build_and_run(builder: Builder, module: astx.Module) -> CommandResult:
    """
    title: Build a module and run the resulting executable.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
    returns: Constructed a module and run the resulting executable.
    """
    output_path = ""
    with workspace_tmpdir_env() as temp_root:
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".exe",
                prefix="arx",
                dir=temp_root,
                delete=False,
            ) as fp:
                output_path = fp.name

            builder.build(module, output_file=output_path)
            return builder.run(raise_on_error=False)
        finally:
            if output_path and os.path.exists(output_path):
                os.unlink(output_path)


def assert_build_output(
    builder: Builder,
    module: astx.Module,
    expected_output: str,
) -> None:
    """
    title: Assert that building and running a module yields exact output.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
      expected_output: Expected output.
    """
    result = build_and_run(builder, module)
    actual_output = result.stdout.strip() or str(result.returncode)
    assert actual_output == expected_output, (
        f"Expected `{expected_output}`, but got `{actual_output}` "
        f"(stderr={result.stderr.strip()!r})"
    )


def assert_build_succeeds(builder: Builder, module: astx.Module) -> None:
    """
    title: Assert that a module builds and runs successfully.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
    """
    result = build_and_run(builder, module)
    assert result.returncode == 0, (
        f"Expected build/run success, got exit {result.returncode} "
        f"with stderr {result.stderr.strip()!r}"
    )


def jit_int_main(builder: Builder, module: astx.Module) -> int:
    """
    title: JIT-run one Int32 main function directly from translated
      IR.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
    returns: 'Result of this operation: jIT-run one Int32 main function
      directly from translated IR.'
    """
    ir_text = translate_ir(builder, module)
    if (
        isinstance(builder, LLVMBuilder)
        and "class"
        in builder.translator.runtime_features.active_feature_names()
    ):
        with tempfile.TemporaryDirectory(
            dir=workspace_test_temp_root()
        ) as root:
            inputs = compile_native_artifacts(
                builder.translator.runtime_features.native_artifacts(),
                Path(root),
            )
            library = Path(root) / "lifecycle.so"
            subprocess.run(
                [
                    "clang",
                    "-shared",
                    "-o",
                    str(library),
                    *(str(path) for path in inputs.objects),
                    *inputs.linker_flags,
                ],
                check=True,
            )
            llvm.load_library_permanently(str(library))
    llvm_module = llvm.parse_assembly(ir_text)
    llvm_module.verify()

    target = llvm.Target.from_default_triple()
    target_machine = target.create_target_machine()
    backing_module = llvm.parse_assembly("")
    engine = llvm.create_mcjit_compiler(backing_module, target_machine)

    engine.add_module(llvm_module)
    engine.finalize_object()
    engine.run_static_constructors()
    address = engine.get_function_address("main")
    if address == 0:
        raise AssertionError(
            "Translated module does not define a JIT-callable main"
        )

    main = ctypes.CFUNCTYPE(ctypes.c_int32)(address)
    return int(main())


def assert_jit_int_main_result(
    builder: Builder,
    module: astx.Module,
    expected_result: int,
) -> None:
    """
    title: Assert that JIT-running Int32 main yields one expected result.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
      expected_result: Expected result.
    """
    actual_result = jit_int_main(builder, module)
    assert actual_result == expected_result, (
        f"Expected JIT result `{expected_result}`, got `{actual_result}`"
    )


def translate_ir(builder: Builder, module: astx.Module) -> str:
    """
    title: Translate a module to LLVM IR text.
    parameters:
      builder: Builder generating the intermediate representation.
      module: Module to process.
    returns: 'Result of this operation: translate a module to LLVM IR text.'
    """
    return builder.translate(module)


def assert_ir_parses(ir_text: str) -> None:
    """
    title: Assert that LLVM can parse generated IR.
    parameters:
      ir_text: IR text.
    """
    llvm.parse_assembly(ir_text)


def make_main_module(
    *nodes: astx.AST,
    return_type: astx.DataType | None = None,
) -> astx.Module:
    """
    title: Build a small module with a deterministic Int32 main entrypoint.
    parameters:
      return_type: Declared result type.
      nodes:
        variadic: positional
        description: Syntax nodes in source order.
    returns: Constructed a small module with a deterministic Int32
      main entrypoint.
    """
    module = astx.Module()
    normalized_return_type = cast(Any, return_type or astx.Int32())

    helper_name = "main_body"
    helper_prototype = astx.FunctionPrototype(
        helper_name,
        args=astx.Arguments(),
        return_type=normalized_return_type,
    )
    helper_body = astx.Block()
    for node in nodes:
        helper_body.append(node)

    if isinstance(normalized_return_type, astx.Int32):
        module.block.append(
            astx.FunctionDef(
                prototype=astx.FunctionPrototype(
                    "main",
                    args=astx.Arguments(),
                    return_type=astx.Int32(),
                ),
                body=helper_body,
            )
        )
        return module

    module.block.append(
        astx.FunctionDef(prototype=helper_prototype, body=helper_body)
    )
    main_body = astx.Block()
    main_body.append(astx.FunctionCall(helper_name, []))
    main_body.append(astx.FunctionReturn(astx.LiteralInt32(0)))
    module.block.append(
        astx.FunctionDef(
            prototype=astx.FunctionPrototype(
                "main",
                args=astx.Arguments(),
                return_type=astx.Int32(),
            ),
            body=main_body,
        )
    )
    return module


def make_module(name: str, *nodes: astx.AST) -> astx.Module:
    """
    title: Build a named module with the provided top-level nodes.
    parameters:
      name: Name identifying the declaration or operation.
      nodes:
        variadic: positional
        description: Syntax nodes in source order.
    returns: Constructed a named module with the provided top-level nodes.
    """
    module = astx.Module(name=name)
    for node in nodes:
        module.block.append(node)
    return module


def make_parsed_module(
    key: str,
    *nodes: astx.AST,
    module_name: str | None = None,
    display_name: str | None = None,
) -> ParsedModule:
    """
    title: Build a ParsedModule test fixture.
    parameters:
      key: Key selecting the entry.
      module_name: Module name to resolve.
      display_name: Name of display.
      nodes:
        variadic: positional
        description: Syntax nodes in source order.
    returns: Constructed a ParsedModule test fixture.
    """
    module = make_module(module_name or key, *nodes)
    return ParsedModule(
        key=key,
        ast=module,
        display_name=display_name or key,
    )


class StaticImportResolver:
    """
    title: Small test resolver backed by an in-memory module mapping.
    attributes:
      modules: Modules.
    """

    modules: dict[str, ParsedModule]

    def __init__(self, modules: dict[str, ParsedModule]) -> None:
        """
        title: Initialize StaticImportResolver.
        parameters:
          modules: Modules.
        """
        self.modules = modules

    def __call__(
        self,
        requesting_module_key: ModuleKey,
        import_node: astx.ImportStmt | astx.ImportFromStmt,
        requested_specifier: str,
    ) -> ParsedModule:
        """
        title: Resolve one requested specifier.
        parameters:
          requesting_module_key: Requesting module key.
          import_node: Import node.
          requested_specifier: Import specifier requested by the source module.
        returns: Resolved one requested specifier.
        """
        _ = requesting_module_key
        _ = import_node
        if requested_specifier not in self.modules:
            raise LookupError(requested_specifier)
        return self.modules[requested_specifier]


def translate_modules_ir(
    builder: LLVMBuilder,
    root: ParsedModule,
    resolver: StaticImportResolver,
) -> str:
    """
    title: Translate a parsed module graph to LLVM IR text.
    parameters:
      builder: Builder generating the intermediate representation.
      root: Root module or resource.
      resolver: Host-supplied module resolver.
    returns: 'Result of this operation: translate a parsed module graph to
      LLVM IR text.'
    """
    return builder.translate_modules(root, resolver)


@pytest.fixture
def llvm_builder() -> LLVMBuilder:
    """
    title: Return a fresh llvmliteir builder.
    returns: A fresh llvmliteir builder.
    """
    return LLVMBuilder()


@pytest.fixture
def llvm_visitor() -> LLVMVisitor:
    """
    title: Return a fresh llvmliteir visitor with an empty result stack.
    returns: A fresh llvmliteir visitor with an empty result stack.
    """
    builder = LLVMBuilder()
    visitor = builder.translator
    visitor.result_stack.clear()
    return visitor


@pytest.fixture
def llvm_visitor_in_function() -> LLVMVisitor:
    """
    title: Return a fresh llvmliteir visitor inside a live basic block.
    summary: Some lowering helpers require a valid insertion point. This
      fixture creates a dummy function and positions the IRBuilder at its
      entry block.
    returns: A fresh llvmliteir visitor inside a live basic block.
    """
    builder = LLVMBuilder()
    visitor = builder.translator
    visitor.result_stack.clear()
    fn_type = ir.FunctionType(visitor._llvm.VOID_TYPE, [])
    function = ir.Function(visitor._llvm.module, fn_type, name="_test_dummy")
    block = function.append_basic_block("entry")
    visitor._llvm.ir_builder = ir.IRBuilder(block)
    return visitor


def with_native_list(
    module: astx.Module,
) -> tuple[ParsedModule, StaticImportResolver]:
    """
    title: Supply the trusted list declaration for standalone ASTx consumers.
    parameters:
      module: Program using the imported constructor.
    returns: Root and in-memory resolver for analysis or translation.
    """
    loc = astx.base.NO_SOURCE_LOCATION
    slot = astx.AnnotationSlot("element", "Any", "required", loc)
    contract = astx.AnnotationContractDecl(
        "List", (astx.AnnotationPattern((slot,)),), loc=loc
    )
    append = astx.FunctionPrototype(
        "append",
        astx.Arguments(
            astx.Argument("value", astx.AnnotationName(("element",), loc=loc))
        ),
        return_type=astx.Int32(),
    )
    append.receiver_name = "self"
    declaration = astx.ClassInterfaceDecl(
        "list",
        methods=(append,),
        annotation_contract=astx.AnnotationName(("List",), loc=loc),
    )
    provider = astx.Module()
    provider.block.append(contract)
    provider.block.append(declaration)
    key = "builtins.collections"
    dependency = ParsedModule(
        key,
        provider,
        origin="arx:builtins/collections.xi",
        class_bindings=(BuiltinClassBinding(declaration, "list"),),
    )
    module.block.insert(
        0, astx.ImportFromStmt([astx.AliasExpr("list")], module=key, level=0)
    )
    exceptions = builtin_exception_module()
    module.block.insert(
        0,
        astx.ImportFromStmt(
            [astx.AliasExpr(name) for name in ("ValueError", "RuntimeError")],
            module=exceptions.key,
            level=0,
        ),
    )
    return ParsedModule("main", module), StaticImportResolver(
        {key: dependency, exceptions.key: exceptions}
    )


def pytest_configure(config: pytest.Config) -> None:
    """
    title: Build the record_batch native runtime before collection.
    summary: 'The native library is a first-class part of the feature and
      must be available for its tests, mirroring the array runtime. Build
      it here so the tests run against a fresh artifact. A build failure
      is not swallowed: the native tests then fail loudly rather than silently
      passing.'
    parameters:
      config: Config.
    """
    ensure_record_batch_shared_library()
