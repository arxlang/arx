```
title: Generic classes used across module boundaries
```

@<T: Type>
class Base:
  item: T

  fn get(self) -> T:
    return self.item

  @<U>
  fn echo(self, argument: U) -> U:
    return argument

@<V>
class Derived(Base<V>):
  marker: i32 = 7

class DerivedI32(Base<i32>):
  marker: i32 = 8

@<A, B, C, N: Value[i32]>
class Storage:
  first: A
  second: B
  third: C

  fn width(self) -> i32:
    return N

@<X, Y>
class Rearranged(Storage<Y, X, Y, 4>):
  marker: i32

@<T>
fn read_base(value: Base[T]) -> T:
  return value.get()

fn read_integer(value: Base[i32]) -> i32:
  return value.get()

@<T>
class Nested(Base<Base[T]>):
  marker: i32

@<T>
class Left(Base<T>):
  left: i32

@<T>
class Right(Base<T>):
  right: i32

class Diamond(Left<i32>, Right<i32>):
  bottom: i32

@<T>
fn contextual(item: T) -> T:
  created: Base[T] = Base()
  created.item = item
  return created.get()

@<N: Value[i8]>
class Narrow(Storage<i32, i32, i32, N>):
  marker: i32

fn weighted(left: i32, right: i32) -> i32:
  return left * 10 + right

@<**FIELDS: i32>
fn score(**row: FIELDS) -> i32:
  return weighted(**row)

@<**SCHEMA>
class Scores:
  calls: var :: i32

  fn append(self, **row: SCHEMA) -> i32:
    self.calls = self.calls + 1
    return score<**SCHEMA>(**row)

@<**COLUMNS: Type>
class Batch(Scores<**COLUMNS>):
  marker: i32
