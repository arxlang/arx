```
title: Repository template tests
summary: Cover generic function inference and explicit specialization.
```

import (
  ColumnInfo,
  Rearranged,
  FrameInfo,
  IdCursor,
  Tag as RemoteTag,
  declared_type,
  type_at,
  inspect_schema,
) from tests.arx.support.specializations

type SignedInteger = i8 | i16 | i32 | i64
type UnsignedInteger = u8 | u16 | u32 | u64
type Integer = SignedInteger | UnsignedInteger
type Float = f32 | f64
type Real = (
  Integer
  | Float
)

@<T: Real>
fn add(
  lhs: (
    @{T}
  ),
  rhs: @{T}
) -> (
  @{T}
):
  ```
  title: add
  summary: Returns the sum of two values with the same template type.
  ```
  return lhs + rhs

class Math:
  ```
  title: Math
  summary: Hosts one static generic identity helper.
  ```
  @<T: Real>
  fn identity(value: @{T}) -> public static :: @{T}:
    ```
    title: identity
    summary: Returns one value unchanged through a static method.
    ```
    return value

@<T: nullable[f64]>
fn optional_identity(value: @{T}) -> @{T}:
  ```
  title: optional_identity
  summary: Preserves validity through one explicit nullable specialization.
  ```
  return value

fn test_nullable_template_specialization() -> none:
  ```
  title: test_nullable_template_specialization
  summary: Lift non-nullable values and literals without replacing null values.
  ```
  value: f64 = 4.0
  lifted: nullable[f64] = optional_identity<nullable[f64]>(value)
  assert not is_null(lifted)
  assert fill_null(lifted, 0.0) == 4.0
  assert fill_null(optional_identity<nullable[f64]>(4.0), 0.0) == 4.0
  missing: nullable[f64] = none
  assert is_null(optional_identity<nullable[f64]>(missing))

fn test_template_inference() -> none:
  ```
  title: test_template_inference
  summary: Verifies inferred and explicit integer template calls.
  ```
  assert add(1, 2) == 3
  assert add<int32>(3, 4) == 7
  assert Math.identity<int32>(5) == 5

fn test_template_float_specialization() -> none:
  ```
  title: test_template_float_specialization
  summary: Verifies explicit floating-point specialization and casting.
  ```
  decimal: (
    f64
  ) = add<f64>(1.5, 2.5)
  rounded: i32 = cast(decimal, i32)
  assert rounded == 4

fn test_composed_numeric_bounds() -> none:
  ```
  title: test_composed_numeric_bounds
  summary: Reuse composed integer and float bounds without returning a union.
  ```
  assert isinstance(add(cast(1, i8), cast(2, i8)), i8)
  assert isinstance(add(cast(1, i16), cast(2, i16)), i16)
  assert isinstance(add(cast(1, i64), cast(2, i64)), i64)
  assert isinstance(add(cast(1, u8), cast(2, u8)), u8)
  assert isinstance(add(cast(1, u16), cast(2, u16)), u16)
  assert isinstance(add(cast(1, u32), cast(2, u32)), u32)
  assert isinstance(add(cast(1, u64), cast(2, u64)), u64)
  assert isinstance(add(cast(1.0, f32), cast(2.0, f32)), f32)
  assert add(cast(1, u64), cast(2, u64)) == cast(3, u64)
  assert add(cast(1.0, f32), cast(2.0, f32)) == 3.0
  assert Math.identity(cast(5, u64)) == cast(5, u64)

@<T>
fn identity(value: @{T}) -> @{T}:
  ```
  title: identity
  summary: Return the selected type unchanged.
  ```
  return value

@<Item: Type>
fn forward(value: @{Item}) -> @{Item}:
  ```
  title: forward
  summary: Forward a type argument from an explicit universal parameter.
  ```
  return identity<@{Item}>(value)

@<A: SignedInteger, B: SignedInteger>
fn add_mixed(a: @{A}, b: @{B}) -> SignedInteger:
  ```
  title: add_mixed
  summary: Add independently selected integer widths.
  ```
  return a + b

@<T: list[i32]>
fn first(values: &@{T}) -> i32:
  ```
  title: first
  summary: Borrow a list through a singleton type bound.
  ```
  return values[0]

class Echo:
  ```
  title: Echo
  summary: Exercise an unrestricted instance method.
  ```
  @<T: Type>
  fn echo(self, value: @{T}) -> @{T}:
    ```
    title: echo
    summary: Return the argument with its selected type.
    ```
    return value

fn test_universal_bounds() -> none:
  ```
  title: test_universal_bounds
  summary: Compare universal declarations and calls with a whole union.
  ```
  assert identity<bool>(true) == forward(true)
  assert forward<i8>(127) == identity<i8>(127)
  item: i8 | i32 = 700
  result: i8 | i32 = identity<i32 | i8>(item)
  assert result == 700
  echo: Echo = Echo()
  assert echo.echo<f64>(1.5) == 1.5
  assert echo.echo(7) == 7

fn test_independent_and_singleton_bounds() -> none:
  ```
  title: test_independent_and_singleton_bounds
  summary: Select two integer widths independently and borrow a fixed list.
  ```
  assert add_mixed<i8, i16>(127, 1) == 128
  assert add_mixed<i8, i8>(2, 3) == 5
  values: list[i32] = [7, 9]
  assert first<list[i32]>(&values) == 7

fn offset(base: i64, delta: i64 = 1) -> i64:
  return base + delta

@<[*ARGS, **KWARGS], R>
fn shift(*args: @{ARGS}, **kwargs: @{KWARGS}) -> @{R}:
  return offset(*args, **kwargs)

@<**FIELDS>
class Shifter:
  marker: i32

  @<*INPUTS>
  fn apply(self, *args: @{INPUTS}, **row: @{FIELDS}) -> i64:
    return self.forward<[*@{INPUTS}, **@{FIELDS}]>(*args, **row)

  @<[*ARGS: Type, **KWARGS: Type]>
  fn forward(self, *args: @{ARGS}, **kwargs: @{KWARGS}) -> i64:
    return shift<[*@{ARGS}, **@{KWARGS}], i64>(*args, **kwargs)

fn test_explicit_mixed_packs() -> none:
  ```
  title: Combine class and method packs in one explicit parameter group.
  ```
  shifter: auto = Shifter<delta: i64>()
  assert shifter.apply<i64>(3000000000, delta=2) == 3000000002
  named: auto = Shifter<base: i64, delta: i64>()
  assert named.apply<>(delta=3, base=4) == 7
  empty: auto = Shifter<>()
  assert empty.apply<i64, i64>(3, 6) == 9
  assert shift<[i64], i64>(2) == 3


class Tag:
  value: i32


fn test_schema_metadata() -> none:
  ```
  title: Project types and query metadata without constructing row data
  ```
  frame: FrameInfo[id: i32, score: nullable[f64]] = FrameInfo()
  reverse: FrameInfo[score: nullable[f64], id: i32] = FrameInfo()
  empty: FrameInfo[] = FrameInfo()
  column: ColumnInfo[i32] = ColumnInfo()
  schema: Map[str, Type] = frame.schema
  key: str = "score"
  cursor: IdCursor[id: i32] = IdCursor()
  cursor.advance(7)
  assert cursor.current() == 7
  assert cursor.id_type() == column.dtype
  assert len(schema) == 2
  assert len(empty.schema) == 0
  assert schema != reverse.schema
  assert schema["id"] == column.dtype
  pair: auto = Rearranged<bool, i64>()
  pair.first = 4294967296
  number: i64 = pair.inherited()
  assert number == 4294967296
  checked: tuple[i64, bool] = pair.checked<i32>(1)
  assert checked[0] == number
  assert checked[1]
  reversed_pair: auto = Rearranged<i64, bool>()
  reversed_pair.first = true
  flag: bool = reversed_pair.inherited()
  assert flag
  assert column.declared() == column.dtype
  assert column.with_value(9) == 9
  assert type_at<1, bool, i32>() == declared_type<i32>()
  assert not column.dtype.nullable
  assert schema[key].nullable
  try:
    missing: Type = schema["unknown"]
    assert false
  except KeyError:
    assert true
  assert inspect_schema<score: nullable[f64], id: i32>()
  assert declared_type<i32>() == column.dtype
  local: Type = declared_type<Tag>()
  assert local != declared_type<RemoteTag>()
  inner: Type = declared_type<FrameInfo[id: i32]>()
  assert inner != declared_type<FrameInfo[id: i64]>()
  integers: Type = declared_type<nullable[arrow_list[i32]]>()
  assert integers != declared_type<nullable[arrow_list[i64]]>()
