"""
title: Tests for the IRx DataFrame layer.
"""

from __future__ import annotations

import shutil

import astx
import pytest

from irx.analysis import SemanticError, analyze
from irx.builder import Builder

from .conftest import assert_ir_parses, build_and_run, make_main_module

EXPECTED_ROW_OR_COLUMN_COUNT = 3


def _dataframe_type() -> astx.DataFrameType:
    """
    title: Build one static DataFrame test schema.
    returns: Constructed one static DataFrame test schema.
    """
    return astx.DataFrameType(
        (
            astx.DataFrameColumn("id", astx.Int32()),
            astx.DataFrameColumn("score", astx.Float64()),
            astx.DataFrameColumn("ok", astx.Boolean()),
        )
    )


def _dataframe_literal(
    type_: astx.DataFrameType | None = None,
) -> astx.DataFrameLiteral:
    """
    title: Build one DataFrame literal aligned to the test schema.
    parameters:
      type_: Type expression to process.
    returns: Constructed one DataFrame literal aligned to the test schema.
    """
    schema = type_ or _dataframe_type()
    return astx.DataFrameLiteral(
        (
            astx.DataFrameLiteralColumn(
                "id",
                (
                    astx.LiteralInt32(1),
                    astx.LiteralInt32(2),
                    astx.LiteralInt32(3),
                ),
            ),
            astx.DataFrameLiteralColumn(
                "score",
                (
                    astx.LiteralFloat64(0.5),
                    astx.LiteralFloat64(0.8),
                    astx.LiteralFloat64(1.0),
                ),
            ),
            astx.DataFrameLiteralColumn(
                "ok",
                (
                    astx.LiteralBoolean(True),
                    astx.LiteralBoolean(False),
                    astx.LiteralBoolean(True),
                ),
            ),
        ),
        type_=schema,
    )


def _declare_dataframe(name: str = "rows") -> astx.VariableDeclaration:
    """
    title: Build one DataFrame variable declaration.
    parameters:
      name: Name identifying the declaration or operation.
    returns: Constructed one DataFrame variable declaration.
    """
    type_ = _dataframe_type()
    return astx.VariableDeclaration(
        name=name,
        type_=type_,
        mutability=astx.MutabilityKind.mutable,
        value=_dataframe_literal(type_),
    )


def test_dataframe_literal_get_struct_exposes_columns() -> None:
    """
    title: DataFrame literal structs expose column payload and schema entries.
    """
    type_ = _dataframe_type()
    node = _dataframe_literal(type_)

    full = node.get_struct()

    assert "DataFrameLiteral" in full
    content = full["DataFrameLiteral"]["content"]
    assert [column["name"] for column in content["columns"]] == [
        "id",
        "score",
        "ok",
    ]
    assert [column["name"] for column in content["type"]] == [
        "id",
        "score",
        "ok",
    ]


def test_dataframe_literal_lowers_through_arrow_table_runtime() -> None:
    """
    title: DataFrame literals lower through the Arrow Table runtime feature.
    """
    module = make_main_module(
        _declare_dataframe(),
        astx.FunctionReturn(astx.DataFrameRowCount(astx.Identifier("rows"))),
        return_type=astx.Int64(),
    )

    ir_text = Builder().translate(module)

    assert '@"irx_arrow_table_new_from_arrays"' in ir_text
    assert '@"irx_arrow_table_num_rows"' in ir_text
    assert '@"irx_arrow_array_builder_new"' in ir_text
    assert_ir_parses(ir_text)


def test_dataframe_column_access_lowers_to_chunked_array_handle() -> None:
    """
    title: Static DataFrame column access lowers to a ChunkedArray handle.
    """
    module = make_main_module(
        _declare_dataframe(),
        astx.FunctionReturn(
            astx.SeriesRelease(
                astx.DataFrameColumnAccess(astx.Identifier("rows"), "score")
            )
        ),
    )

    ir_text = Builder().translate(module)

    assert '@"irx_arrow_table_column_by_index"' in ir_text
    assert '@"irx_arrow_chunked_array_release"' in ir_text
    assert_ir_parses(ir_text)


def test_dataframe_string_access_resolves_static_column_index() -> None:
    """
    title: String-key column access shares static schema resolution.
    """
    module = make_main_module(
        _declare_dataframe(),
        astx.FunctionReturn(
            astx.SeriesRelease(
                astx.DataFrameStringColumnAccess(
                    astx.Identifier("rows"),
                    "id",
                )
            )
        ),
    )

    ir_text = Builder().translate(module)

    assert '@"irx_arrow_table_column_by_index"' in ir_text
    assert '@"irx_arrow_table_column_by_name"' not in ir_text
    assert_ir_parses(ir_text)


def test_dataframe_semantic_rejects_mismatched_column_lengths() -> None:
    """
    title: DataFrame literal columns must have equal row counts.
    """
    type_ = _dataframe_type()
    bad_literal = astx.DataFrameLiteral(
        (
            astx.DataFrameLiteralColumn(
                "id",
                (astx.LiteralInt32(1), astx.LiteralInt32(2)),
            ),
            astx.DataFrameLiteralColumn(
                "score",
                (astx.LiteralFloat64(0.5),),
            ),
            astx.DataFrameLiteralColumn(
                "ok",
                (astx.LiteralBoolean(True), astx.LiteralBoolean(False)),
            ),
        ),
        type_=type_,
    )
    module = make_main_module(
        astx.VariableDeclaration(
            name="rows",
            type_=type_,
            mutability=astx.MutabilityKind.mutable,
            value=bad_literal,
        )
    )

    with pytest.raises(SemanticError, match="same length"):
        analyze(module)


def test_dataframe_semantic_rejects_unknown_column() -> None:
    """
    title: Static schema column access rejects unknown names.
    """
    module = make_main_module(
        _declare_dataframe(),
        astx.FunctionReturn(
            astx.SeriesRelease(
                astx.DataFrameColumnAccess(
                    astx.Identifier("rows"),
                    "missing",
                )
            )
        ),
    )

    with pytest.raises(SemanticError, match="no column 'missing'"):
        analyze(module)


def test_dataframe_build_returns_row_count() -> None:
    """
    title: Built DataFrame programs return Arrow Table row counts.
    """
    if shutil.which("clang") is None:
        pytest.skip("builder.build() currently requires clang")

    module = make_main_module(
        _declare_dataframe(),
        astx.FunctionReturn(
            astx.Cast(
                astx.DataFrameRowCount(astx.Identifier("rows")),
                astx.Int32(),
            )
        ),
    )

    result = build_and_run(Builder(), module)

    assert result.returncode == EXPECTED_ROW_OR_COLUMN_COUNT, (
        result.stderr or result.stdout
    )


def test_dataframe_build_releases_accessed_series_and_returns_ncols() -> None:
    """
    title: Built DataFrame programs can acquire and release Series handles.
    """
    if shutil.which("clang") is None:
        pytest.skip("builder.build() currently requires clang")

    module = make_main_module(
        _declare_dataframe(),
        astx.SeriesRelease(
            astx.DataFrameColumnAccess(astx.Identifier("rows"), "score")
        ),
        astx.SeriesRelease(
            astx.DataFrameStringColumnAccess(astx.Identifier("rows"), "id")
        ),
        astx.FunctionReturn(
            astx.Cast(
                astx.DataFrameColumnCount(astx.Identifier("rows")),
                astx.Int32(),
            )
        ),
    )

    result = build_and_run(Builder(), module)

    assert result.returncode == EXPECTED_ROW_OR_COLUMN_COUNT, (
        result.stderr or result.stdout
    )


def test_explicit_arrow_lifetime_and_scoped_aliases() -> None:
    """
    title: Explicit retain/release pairs preserve live bindings and scoped
      aliases.
    """
    module = make_main_module(
        _declare_dataframe(),
        astx.DataFrameRetain(astx.Identifier("rows")),
        astx.DataFrameRelease(astx.Identifier("rows")),
        astx.VariableDeclaration(
            name="alias",
            type_=_dataframe_type(),
            value=astx.Identifier("rows"),
        ),
        astx.DataFrameRelease(astx.Identifier("rows")),
        astx.DataFrameRelease(astx.Identifier("rows")),
        astx.FunctionReturn(
            astx.Cast(
                astx.DataFrameRowCount(astx.Identifier("alias")), astx.Int32()
            )
        ),
    )
    assert_ir_parses(Builder().translate(module))
    result = build_and_run(Builder(), module)
    assert result.returncode == EXPECTED_ROW_OR_COLUMN_COUNT


def test_dataframe_identity_cast_keeps_temporary_owner() -> None:
    """
    title: A redundant cast borrows until its caller acquires an independent
      owner.
    """
    type_ = _dataframe_type()
    module = make_main_module(
        astx.VariableDeclaration(
            name="rows",
            type_=type_,
            value=astx.Cast(_dataframe_literal(type_), type_),
        ),
        astx.FunctionReturn(
            astx.Cast(
                astx.DataFrameRowCount(astx.Identifier("rows")), astx.Int32()
            )
        ),
    )
    result = build_and_run(Builder(), module)
    assert result.returncode == EXPECTED_ROW_OR_COLUMN_COUNT


def test_contextual_frame_keeps_explicit_schema_and_source_order() -> None:
    """
    title: A checked schema view leaves the original literal reusable.
    """
    declared = _declare_dataframe()
    assert isinstance(declared.value, astx.DataFrameLiteral)
    source = astx.DataFrameLiteral(tuple(reversed(declared.value.columns)))
    declared.value = source
    ir = Builder().translate(
        make_main_module(declared, astx.FunctionReturn(astx.LiteralInt32(0)))
    )
    assert "irx_arrow_table_new_from_arrays" in ir
    assert source.type_.columns is None
    assert tuple(c.name for c in source.columns) == ("ok", "score", "id")
    declared.value = _dataframe_literal()
    declared.type_ = astx.DataFrameType(
        (astx.DataFrameColumn("other", astx.String()),)
    )
    with pytest.raises(SemanticError):
        analyze(
            make_main_module(
                declared, astx.FunctionReturn(astx.LiteralInt32(0))
            )
        )
