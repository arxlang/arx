```
title: Generic classes used across module boundaries
```

@<T: Type>
class Base:
  item: @{T}

  fn get(self) -> @{T}:
    return self.item

  @<U>
  fn echo(self, argument: @{U}) -> @{U}:
    return argument

@<V>
class Derived(Base<@{V}>):
  marker: i32 = 7

class DerivedI32(Base<i32>):
  marker: i32 = 8

@<A, B, C, N: Value[i32]>
class Storage:
  first: @{A}
  second: @{B}
  third: @{C}

  fn width(self) -> i32:
    return @{N}

@<X, Y>
class Rearranged(Storage<@{Y}, @{X}, @{Y}, 4>):
  marker: i32

  fn inherited(self) -> @{self.first.type}:
    ```
    title: Read the first field using the specialized base layout
    ```
    return self.first

  @<*ARGS>
  fn checked(self, *args: @{ARGS}) -> tuple[@{self.first.type}, bool]:
    return self.first, true

@<T>
fn read_base(value: Base[@{T}]) -> @{T}:
  return value.get()

fn read_integer(value: Base[i32]) -> i32:
  return value.get()

@<T>
class Nested(Base<Base[@{T}]>):
  marker: i32

@<T>
class Left(Base<@{T}>):
  left: i32

@<T>
class Right(Base<@{T}>):
  right: i32

class Diamond(Left<i32>, Right<i32>):
  bottom: i32

@<T>
fn contextual(item: @{T}) -> @{T}:
  created: Base[@{T}] = Base()
  created.item = item
  return created.get()

@<N: Value[i8]>
class Narrow(Storage<i32, i32, i32, @{N}>):
  marker: i32

fn weighted(left: i32, right: i32) -> i32:
  return left * 10 + right

@<**FIELDS: i32>
fn score(**row: @{FIELDS}) -> i32:
  return weighted(**row)

@<**SCHEMA>
class Scores:
  calls: var :: i32

  fn append(self, **row: @{SCHEMA}) -> i32:
    self.calls = self.calls + 1
    return score<**@{SCHEMA}>(**row)

@<**COLUMNS: Type>
class Batch(Scores<**@{COLUMNS}>):
  marker: i32


@<**SCHEMA>
class FrameInfo:
  ```
  title: Inspect a declared schema before allocating any row storage
  ```
  schema: const :: Map[str, Type] = @{SCHEMA}


@<**SCHEMA>
class IdCursor:
  ```
  title: Track the last processed identifier using its declared schema type
  ```
  last_id: var :: @{SCHEMA["id"]}

  fn advance(self, next_id: @{SCHEMA["id"]}) -> none:
    self.last_id = next_id

  fn current(self) -> @{SCHEMA["id"]}:
    return self.last_id

  fn id_type(self) -> Type:
    return @{SCHEMA["id"]}


@<T>
class ColumnInfo:
  ```
  title: Describe a column without constructing an element
  ```
  dtype: const :: Type = @{T}

  fn declared(self) -> Type:
    return @{T}

  fn with_value(self, T: i32) -> i32:
    assert self.dtype == @{T}
    return T


@<INDEX: Value[i64], *TYPES>
fn type_at() -> Type:
  return @{TYPES[@{INDEX}]}


fn score_nullable(id: Type, score: Type) -> bool:
  return not id.nullable and score.nullable


@<**Schema>
fn inspect_schema() -> bool:
  return score_nullable(**@{Schema})


@<T>
fn declared_type() -> Type:
  return @{T}


class Tag:
  value: i32
