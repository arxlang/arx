```
title: External scalar native bridge fixture
summary: The compiler binds package metadata to these exact interface declarations.
```
fn fixture_create(size: i32) -> i64
fn fixture_note(token: i64, value: f64, label: str) -> i32
fn fixture_write(token: i64, path: str, kind: i32) -> i32
fn fixture_release(token: i64) -> i32
fn fixture_alive() -> i32
fn fixture_releases() -> i32
fn sample_alive() -> i32
fn sample_drops() -> i32
