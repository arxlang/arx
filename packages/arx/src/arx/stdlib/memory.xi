```
title: Standard-library memory operations
summary: >-
  copy returns the same static type as its operand. For classes it calls
  __copy__(self), which defines what to duplicate. For dynamic lists, numeric
  and Boolean elements copy by value and each string owns its bytes.
  The listed scalar domains also admit lists nested to any depth.
  Copying such a list recursively copies all its elements.
  Owned expressions and borrowed list parameters are valid inputs.
  Import weak to declare a weak class reference. downgrade preserves
  its strong input. upgrade acquires a strong reference or returns none.
```

@<T: (
  list[i8] | list[i16] | list[i32] | list[i64] |
  list[u8] | list[u16] | list[u32] | list[u64] |
  list[f16] | list[f32] | list[f64] | list[bool] | list[str] | CopyableClass
)>
fn copy(value: @{T}) -> @{T}

@<T: WeakClass>
fn downgrade(value: @{T}) -> weak[@{T}]

@<T: WeakClass>
fn upgrade(value: weak[@{T}]) -> @{T} | none
