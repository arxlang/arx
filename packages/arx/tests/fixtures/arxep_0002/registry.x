```
title: Experimental ordered hash dictionary of checked bound callables
summary: Keep a sparse hash index over insertion-ordered keys and owned targets.
```

type Handler = Callable[[i32], i32]


class Candidate:
  ```
  title: Require a checked projection before publication
  ```
  fn checked(self) -> Handler:
    ```
    title: Reject a candidate without the required signature
    ```
    raise TypeError("expected (i32) -> i32")


class Counter(Candidate):
  ```
  title: Keep mutable state in the registered receiver
  ```
  drops: static var :: i32 = 0
  value: i32 = 0

  fn __init__(self, initial: i32) -> none:
    ```
    title: Start at the supplied count
    ```
    self.value = initial

  fn __call__(self, step: i32) -> i32:
    ```
    title: Expose mutations through retained aliases
    ```
    self.value += step
    return self.value

  fn checked(self) -> Handler:
    ```
    title: Bind the receiver to a typed handler
    ```
    return self

  fn __del__(self) -> none:
    ```
    title: Count releases including a deliberately failing finalizer
    ```
    Counter.drops = Counter.drops + 1
    if self.value == -1:
      raise ValueError("receiver cleanup")


class Incompatible(Candidate):
  ```
  title: Supply a real callable with the wrong signature
  ```
  fn __call__(self) -> bool:
    ```
    title: Fail if validation invokes the incompatible target
    ```
    assert false
    return false


class Keys(list<str>):
  ```
  title: Managed dictionary storage
  ```


class Slots(list<i64>):
  ```
  title: Managed dictionary storage
  ```


class Targets(list<Handler>):
  ```
  title: Managed dictionary storage
  ```


class Registry:
  ```
  title: Use open addressing with dense insertion-ordered entries
  ```
  keys: Keys = Keys()
  slots: Slots = Slots()
  targets: Targets = Targets()

  fn __init__(self, capacity: i64 = 8) -> none:
    ```
    title: Reserve an empty slot to terminate every probe
    ```
    if capacity < 2:
      raise ValueError("table requires a spare slot")
    index: Slots = self.slots
    for i in range(capacity):
      index.append(-1)

  fn bucket(self, key: str) -> i64:
    ```
    title: Find the key or its first vacant slot by linear probing
    ```
    index: Slots = self.slots
    names: Keys = self.keys
    slot: i64 = 0
    for point in key.codepoints():
      slot = (slot * 31 + point) % len(index)
    while index[slot] >= 0:
      if names[index[slot]] == key:
        return slot
      slot = (slot + 1) % len(index)
    return slot

  fn put(self, key: str, candidate: Candidate) -> none:
    ```
    title: Check before replacing and keep the original key position
    ```
    handler: Handler = candidate.checked()
    index: Slots = self.slots
    names: Keys = self.keys
    entries: Targets = self.targets
    slot: i64 = self.bucket(key)
    if index[slot] >= 0:
      entries[index[slot]] = handler
      return none
    if len(names) + 1 == len(index):
      raise ValueError("experimental table full")
    entries.append(handler)
    names.append(key)
    index[slot] = len(names) - 1

  fn lookup(self, key: str) -> Handler:
    ```
    title: Return a retained target or raise before argument evaluation
    ```
    index: Slots = self.slots
    entries: Targets = self.targets
    position: i64 = index[self.bucket(key)]
    if position < 0:
      raise KeyError(key)
    return entries[position]


fn register(routes: Registry, key: str, initial: i32) -> none:
  ```
  title: Let the original receiver local leave scope
  ```
  handler: Counter = Counter(initial)
  routes.put(key, handler)


fn replace(routes: Registry, key: str) -> i32:
  ```
  title: Replace the entry during argument evaluation
  ```
  register(routes, key, 30)
  return 2


fn exercise(key: str) -> Handler:
  ```
  title: Exercise colliding runtime keys through aliases
  ```
  routes: Registry = Registry()
  alias: Registry = routes
  register(routes, key, 10)
  register(routes, "i", 20)
  assert Counter.drops == 0
  first: Handler = alias.lookup("a")
  assert first(1) == 11
  try:
    alias.put(key, Incompatible())
    assert false
  except TypeError:
    assert Counter.drops == 0
  saved: Handler = routes.lookup(key)
  assert saved(2) == 13
  assert routes.lookup(key)(replace(alias, key)) == 15
  current: Handler = routes.lookup(key)
  assert current(1) == 31
  assert routes.lookup("i")(replace(alias, "i")) == 22
  assert Counter.drops == 1
  count: i32 = 0
  try:
    routes.lookup("q")(++count)
    assert false
  except KeyError:
    assert count == 0
  order: str = ""
  keys: Keys = routes.keys
  for name in keys:
    order = order + name
  assert order == "ai"
  assert Counter.drops == 1
  return first


fn escape() -> none:
  ```
  title: Call an old target after its registry has been released
  ```
  original: Handler = exercise(chr(97))
  assert Counter.drops == 3
  assert original(1) == 16


fn fail_cleanup() -> none:
  ```
  title: Force one finalizer to fail between two other owners
  ```
  routes: Registry = Registry()
  register(routes, "a", 10)
  register(routes, "b", -1)
  register(routes, "c", 30)


fn main() -> i32:
  ```
  title: Check normal and exceptional teardown
  ```
  escape()
  assert Counter.drops == 4
  try:
    fail_cleanup()
    assert false
  except ValueError:
    assert Counter.drops == 7
  return 0
