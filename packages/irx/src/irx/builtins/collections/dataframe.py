"""
title: DataFrame helpers layered on the builtin Arrow runtime.
summary: Define IRx's backend-neutral DataFrame metadata helpers on top of
  Arrow Table and ChunkedArray storage.
"""

from __future__ import annotations

from dataclasses import dataclass

import astx

from public import public

from irx.builtins.collections.array_primitives import (
    ARRAY_PRIMITIVE_TYPE_SPECS,
)
from irx.builtins.collections.column_types import column_arrow_type
from irx.builtins.collections.tensor import tensor_primitive_type_name
from irx.typecheck import typechecked

DATAFRAME_SCHEMA_EXTRA = "dataframe_schema"
DATAFRAME_COLUMN_INDEX_EXTRA = "dataframe_column_index"
SERIES_ELEMENT_TYPE_EXTRA = "series_element_type"
SERIES_NULLABLE_EXTRA = "series_nullable"


@public
@typechecked
@dataclass(frozen=True)
class DataFrameSchemaColumn:
    """
    title: Static DataFrame schema column metadata.
    attributes:
      name: Name identifying this declaration.
      type_: Type associated with this expression.
      nullable: Whether null values are permitted.
      index: Index selecting the item.
    """

    name: str
    type_: astx.DataType
    nullable: bool
    index: int


@public
@typechecked
@dataclass(frozen=True)
class DataFrameSchema:
    """
    title: Static DataFrame schema metadata.
    attributes:
      columns: Column declarations or values.
      column_count: Number of column.
    """

    columns: tuple[DataFrameSchemaColumn, ...]

    @property
    def column_count(self) -> int:
        """
        title: Return the number of columns in this schema.
        returns: The number of columns in this schema.
        """
        return len(self.columns)

    def column(self, name: str) -> DataFrameSchemaColumn | None:
        """
        title: Return one schema column by name.
        parameters:
          name: Name identifying the declaration or operation.
        returns: One schema column by name.
        """
        for column in self.columns:
            if column.name == name:
                return column
        return None


@public
@typechecked
def schema_from_type(
    type_: astx.DataFrameType,
) -> DataFrameSchema | None:
    """
    title: Return static schema metadata from one DataFrame type.
    parameters:
      type_: Type expression to process.
    returns: Static schema metadata from one DataFrame type.
    """
    if type_.columns is None:
        return None
    return DataFrameSchema(
        tuple(
            DataFrameSchemaColumn(
                name=column.name,
                type_=column.type_,
                nullable=column.nullable,
                index=index,
            )
            for index, column in enumerate(type_.columns)
        )
    )


@public
@typechecked
def dataframe_primitive_type_name(
    type_: astx.DataType | None,
) -> str | None:
    """
    title: Return the builtin primitive storage name for one column type.
    parameters:
      type_: Type expression to process.
    returns: The builtin primitive storage name for one column type.
    """
    return tensor_primitive_type_name(type_)


@public
@typechecked
def dataframe_type_id(type_: astx.DataType | None) -> int | None:
    """
    title: Return the Arrow runtime type id for one supported column type.
    parameters:
      type_: Type expression to process.
    returns: The Arrow runtime type id for one supported column type.
    """
    primitive_name = dataframe_primitive_type_name(type_)
    if primitive_name is None:
        return None
    spec = ARRAY_PRIMITIVE_TYPE_SPECS.get(primitive_name)
    return None if spec is None else spec.type_id


@public
@typechecked
def dataframe_record_batch_type_id(type_: astx.DataType | None) -> int | None:
    """
    title: Resolve a DataFrame scalar to its RecordBatch physical storage
      id.
    parameters:
      type_: Type expression to process.
    returns: Resolved a DataFrame scalar to its RecordBatch physical storage
      id.
    """
    supported: dict[type[astx.DataType], int] = {
        astx.Int8: 0,
        astx.Int16: 1,
        astx.Int32: 2,
        astx.Int64: 3,
        astx.UInt8: 4,
        astx.UInt16: 5,
        astx.UInt32: 6,
        astx.UInt64: 7,
        astx.Float32: 8,
        astx.Float64: 9,
        astx.Boolean: 10,
        astx.String: 11,
        astx.UTF8String: 11,
        astx.Date: 13,
        astx.Timestamp: 17,
        astx.DateTime: 17,
        astx.Time: 21,
    }
    return supported.get(type(type_)) if type_ is not None else None


@public
@typechecked
def dataframe_column_type_is_supported(type_: astx.DataType | None) -> bool:
    """
    title: Return whether one type is supported for MVP DataFrame columns.
    parameters:
      type_: Type expression to process.
    returns: Whether one type is supported for MVP DataFrame columns.
    """
    if isinstance(type_, astx.ColumnType):
        try:
            column_arrow_type(type_)
        except (ValueError, TypeError):
            return False
        return True
    return dataframe_record_batch_type_id(type_) is not None


@public
@typechecked
def checked_dataframe_column(
    name: str, item: astx.DataType
) -> astx.DataFrameColumn:
    """
    title: Validate one resolved column and preserve its declared nullability.
    parameters:
      name: Declared column name.
      item: Argument supplied at this position.
    returns: Checked field preserving its nullable flag.
    """
    nullable = isinstance(item, astx.NullableType)
    if isinstance(item, astx.NullableType):
        item = item.value_type
    if isinstance(item, astx.UnionType):
        raise ValueError("DataFrame nullability requires type | none.")
    if not dataframe_column_type_is_supported(item):
        raise ValueError(
            "dataframe columns support numeric, bool, string and "
            "date/time/timestamp types"
        )
    return astx.DataFrameColumn(name, item, nullable=nullable)


__all__ = [
    "DATAFRAME_COLUMN_INDEX_EXTRA",
    "DATAFRAME_SCHEMA_EXTRA",
    "SERIES_ELEMENT_TYPE_EXTRA",
    "SERIES_NULLABLE_EXTRA",
    "DataFrameSchema",
    "DataFrameSchemaColumn",
    "checked_dataframe_column",
    "dataframe_column_type_is_supported",
    "dataframe_primitive_type_name",
    "dataframe_record_batch_type_id",
    "dataframe_type_id",
    "schema_from_type",
]
