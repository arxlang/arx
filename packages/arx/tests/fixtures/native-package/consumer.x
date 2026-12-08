```
title: Exercise native handle ownership on normal and exceptional exits
```
import (Samples, Meter) from native_fixture.samples
import (sample_alive, sample_drops) from native_fixture.bridge
fn make_sample(value: i32) -> Samples[i32]:
  ```
  title: Return a newly owned sample
  ```
  result: Samples[i32] = Samples(initial=value)
  return result
fn fail_method() -> none:
  ```
  title: Unwind a live receiver after a failed update
  ```
  sample: Samples[i32] = Samples(8)
  sample.set_value(-1)
fn aliases() -> none:
  ```
  title: Share and replace live sample references
  ```
  first: Samples[i32] = make_sample(7)
  alias: Samples[i32] = first
  first = Samples<i32>(11)
  assert sample_alive() == 2
  alias.set_value(13)
  assert alias.read() == 13
  assert alias.adjust(-2, 65535) == 65546
  assert first.read() == 11
  alias = first
  assert sample_alive() == 1
  plain: Meter = Meter(initial=17)
  assert plain.read() == 17
fn failed_read() -> i32:
  ```
  title: Reject an uninitialized scalar result
  ```
  meter: Meter = Meter(99)
  return meter.read()
fn main() -> i32:
  ```
  title: Check allocation and final release counts
  ```
  aliases()
  assert sample_alive() == 0
  assert sample_drops() == 3
  try:
    fail_method()
    assert false
  except RuntimeError:
    assert sample_drops() == 4
  try:
    bad: Meter = Meter(-1)
    assert false
  except RuntimeError:
    assert sample_alive() == 0
  try:
    invalid: Meter = Meter(0)
    assert false
  except RuntimeError:
    assert sample_drops() == 4
  try:
    failed_read()
    assert false
  except RuntimeError:
    assert sample_drops() == 5
  assert sample_alive() == 0
  return 0
