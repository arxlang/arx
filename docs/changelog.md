# Release Notes
---

**Migration for the next minor release (target 1.35.0).** Top-level `extern`
in Arx implementation files is deprecated. Move `extern vendor_call(x: i32)
-> i32` from `bridge.x` to `fn vendor_call(x: i32) -> i32` in `bridge.xi`
and map the module to its native feature. The legacy spelling still compiles.
See the [native package migration guide](arx/native-packages.md#migrating-a-standalone-declaration).

# [1.34.0](https://github.com/arxlang/arx/compare/1.33.0...1.34.0) (2026-12-03)


### Features

* **arx:** add temporal clocks and blocking sleep ([#280](https://github.com/arxlang/arx/issues/280)) ([ecdaf9f](https://github.com/arxlang/arx/commit/ecdaf9f2572bbeccc298c649ad5895945c40f1e1))
* **arx:** add typed Arrow temporal values ([#281](https://github.com/arxlang/arx/issues/281)) ([97f9bcc](https://github.com/arxlang/arx/commit/97f9bccc0a75fb0a0a40eb933c4934a69501e5bb))
* **arx:** add typed temporal parsing and formatting ([#279](https://github.com/arxlang/arx/issues/279)) ([efaea2d](https://github.com/arxlang/arx/commit/efaea2d494dec63ce35ec9a6d0c1123e00873ffc))

# [1.33.0](https://github.com/arxlang/arx/compare/1.32.0...1.33.0) (2026-12-01)


### Features

* **arx:** add a pure Arx TOML standard library ([#273](https://github.com/arxlang/arx/issues/273)) ([fcdba77](https://github.com/arxlang/arx/commit/fcdba77555044c9ca08fef1a4d9a2fbd94e9ed20))
* **arx:** add a pure Arx YAML standard library ([#272](https://github.com/arxlang/arx/issues/272)) ([5ed0bee](https://github.com/arxlang/arx/commit/5ed0bee3da459f81c3e49c19f6158c05e1fc8520))
* **arx:** add a synchronous HTTP server to the standard library ([#276](https://github.com/arxlang/arx/issues/276)) ([7f366d2](https://github.com/arxlang/arx/commit/7f366d2a1b2b777616354111c59fbc7d37503f66))
* **arx:** add blocking TCP sockets to the standard library ([#267](https://github.com/arxlang/arx/issues/267)) ([2db4369](https://github.com/arxlang/arx/commit/2db43691d74c1bb3c916f1459c2e7f6757eb389f))
* **arx:** add JSON standard library ([#269](https://github.com/arxlang/arx/issues/269)) ([3db8db4](https://github.com/arxlang/arx/commit/3db8db4afa1093527e25c0fba1d0412e17062b0d))
* **arx:** add runtime module initializers and function decorators ([#277](https://github.com/arxlang/arx/issues/277)) ([cfa947e](https://github.com/arxlang/arx/commit/cfa947ec36f9f401d04e000d0c05d10ffef51abc))
* **arx:** add typed Callable values ([#274](https://github.com/arxlang/arx/issues/274)) ([0ff709e](https://github.com/arxlang/arx/commit/0ff709e29573ae26030ba1c4bf99d4a8b2fcac91))
* **irx:** add a streaming libcurl backend ([#266](https://github.com/arxlang/arx/issues/266)) ([989305f](https://github.com/arxlang/arx/commit/989305f97bde30d6f59500b7d30d1f9ca92ebeaf))

# [1.32.0](https://github.com/arxlang/arx/compare/1.31.0...1.32.0) (2026-11-30)


### Bug Fixes

* **arx:** reject unsupported list and nullable annotations ([#249](https://github.com/arxlang/arx/issues/249)) ([996d480](https://github.com/arxlang/arx/commit/996d48098157539c6af1270256102fd262850723))
* **arx:** support multiline call arguments ([#262](https://github.com/arxlang/arx/issues/262)) ([ca6fa5d](https://github.com/arxlang/arx/commit/ca6fa5d158dd79ac09563cdad0aebbc42a1dae7d))
* **arx:** support multiline list literals ([#251](https://github.com/arxlang/arx/issues/251)) ([97b12ab](https://github.com/arxlang/arx/commit/97b12abf1d22053cf337bf3ecfb8e6dcb5071d69))
* **arx:** support multiline parenthesized expressions ([#261](https://github.com/arxlang/arx/issues/261)) ([7be8fcd](https://github.com/arxlang/arx/commit/7be8fcd98711a36d4d7ad7805c5dcadead3ea191))
* **arx:** treat operator as a contextual identifier ([#252](https://github.com/arxlang/arx/issues/252)) ([542c8fa](https://github.com/arxlang/arx/commit/542c8fab0fcaeef7ffaa84046623db1cf72aacb4))
* **irx:** allow list length reads alongside shared borrows ([#260](https://github.com/arxlang/arx/issues/260)) ([f43d436](https://github.com/arxlang/arx/commit/f43d436d63880f787f14b532c63c6d6ca064fc54))
* **irx:** avoid LeakSanitizer startup failure on macOS ([#248](https://github.com/arxlang/arx/issues/248)) ([749a70a](https://github.com/arxlang/arx/commit/749a70ad1fb64ea4fe7dda6b5640a9f1ff1873aa))
* **irx:** reject unsupported RecordBatch column types safely ([#250](https://github.com/arxlang/arx/issues/250)) ([13f90c9](https://github.com/arxlang/arx/commit/13f90c90aaaca0876dea1fd4b3cff2dfaf61bd2c))
* **irx:** release short-circuit temporaries on the evaluated branch ([#253](https://github.com/arxlang/arx/issues/253)) ([6cd16b1](https://github.com/arxlang/arx/commit/6cd16b138c63c6a167be20c6a6e4f0de679f37ca))


### Features

* **arx:** add native set collections ([#265](https://github.com/arxlang/arx/issues/265)) ([9d08b26](https://github.com/arxlang/arx/commit/9d08b26a119f963a7dd9dadabe2b5e172141e669))
* **arx:** support += on indexed list elements ([#263](https://github.com/arxlang/arx/issues/263)) ([774f1dc](https://github.com/arxlang/arx/commit/774f1dcc30726a9702b052cc7da696e7af378177))
* **arx:** support += on numeric instance fields ([#256](https://github.com/arxlang/arx/issues/256)) ([805e9ad](https://github.com/arxlang/arx/commit/805e9ad6302d75a5ddee4689528782e576abdf2c))
* **arx:** support scalar integer bitwise XOR ([#254](https://github.com/arxlang/arx/issues/254)) ([eaec97f](https://github.com/arxlang/arx/commit/eaec97f4a8a131df57caa54d4196bd943d5748ca))
* **arx:** support typed integer ranges ([#255](https://github.com/arxlang/arx/issues/255)) ([b19f628](https://github.com/arxlang/arx/commit/b19f6280ecf30435ebcdd40880766b9fb29a3d2a))
* **arx:** support value equality for lists ([#264](https://github.com/arxlang/arx/issues/264)) ([30aa5fc](https://github.com/arxlang/arx/commit/30aa5fc986db51647cadbcaca4cfb3ccfedf3f82))
* **irx:** support indexed list assignment ([#258](https://github.com/arxlang/arx/issues/258)) ([599d43e](https://github.com/arxlang/arx/commit/599d43ebd38db650f9e08c5e8a9a4e66625300f9))
* **irx:** support integer bitwise operators ([#259](https://github.com/arxlang/arx/issues/259)) ([d284bb6](https://github.com/arxlang/arx/commit/d284bb64bd57706f6324f81448f59aafb1ac92f8))
* **irx:** support nested owned lists ([#257](https://github.com/arxlang/arx/issues/257)) ([94e80d8](https://github.com/arxlang/arx/commit/94e80d843972f082ec9e70fad1b7dda08a5ba133))

# [1.31.0](https://github.com/arxlang/arx/compare/1.30.0...1.31.0) (2026-11-29)


### Bug Fixes

* **arx:** accept nullable scalar union annotations ([#221](https://github.com/arxlang/arx/issues/221)) ([0e24e64](https://github.com/arxlang/arx/commit/0e24e6488d28735da28005164afa5130c21350a6))
* **arx:** handle none literals and locate void diagnostics ([#245](https://github.com/arxlang/arx/issues/245)) ([c8c8d49](https://github.com/arxlang/arx/commit/c8c8d499e5e2d3258581b5bb7aed5a71a6216da8))
* **arx:** locate print errors and suppress cascades ([#222](https://github.com/arxlang/arx/issues/222)) ([3693c4d](https://github.com/arxlang/arx/commit/3693c4d3e6ce4abf2f8435f8d75e2e27f7ed4e30))
* **arx:** normalize nullable unions and report storage errors ([#246](https://github.com/arxlang/arx/issues/246)) ([da15228](https://github.com/arxlang/arx/commit/da15228e108dbf3909ae6d60243abdf33d043181))
* **arx:** reject trailing tokens in blocks ([#216](https://github.com/arxlang/arx/issues/216)) ([c1bd546](https://github.com/arxlang/arx/commit/c1bd546fcb04c555fee785d28620ba76688e3a79))
* **arx:** support Python-style chained comparisons ([#239](https://github.com/arxlang/arx/issues/239)) ([b42825e](https://github.com/arxlang/arx/commit/b42825e58111e52e0cc97f9377964fdfcd4a4a97))
* **irx:** avoid rescanning strings for repeated text queries ([#217](https://github.com/arxlang/arx/issues/217)) ([73c8107](https://github.com/arxlang/arx/commit/73c8107f7ee0a8af370a7bb5d010ebbe82c9e36e))
* **irx:** handle NaN in floating-point inequality ([#242](https://github.com/arxlang/arx/issues/242)) ([9a41401](https://github.com/arxlang/arx/commit/9a414016abe6ebc0abaedcaf9883ff2131fbfc34))
* **irx:** preserve failed inference bindings ([#223](https://github.com/arxlang/arx/issues/223)) ([3f96ba6](https://github.com/arxlang/arx/commit/3f96ba66cab4c247ce437023d0dbbf33d94806aa))
* **irx:** support string reassignment and local list moves ([#219](https://github.com/arxlang/arx/issues/219)) ([928c2aa](https://github.com/arxlang/arx/commit/928c2aa4c7e670fbd86f3f91a21a2c144549cea8))
* **irx:** suppress cascading for-in inference diagnostics ([#243](https://github.com/arxlang/arx/issues/243)) ([12ef348](https://github.com/arxlang/arx/commit/12ef348007f67dfaf1132e38549940da0109a74a))
* **irx:** validate comparison operand types ([#220](https://github.com/arxlang/arx/issues/220)) ([bb3442d](https://github.com/arxlang/arx/commit/bb3442d4b645650c5c7e75d29e5f99bdeb96666b))


### Features

* **arx:** add call-scoped list borrows ([#226](https://github.com/arxlang/arx/issues/226)) ([2e8c6f7](https://github.com/arxlang/arx/commit/2e8c6f74d77d2519f83c887d65052e1ee7d2b1a8))
* **arx:** add direct lexical borrow aliases ([#225](https://github.com/arxlang/arx/issues/225)) ([2545394](https://github.com/arxlang/arx/commit/2545394e1ea6b52c20765f50e0da0d9fca6651d4))
* **arx:** borrow immutable class fields ([#230](https://github.com/arxlang/arx/issues/230)) ([eb50363](https://github.com/arxlang/arx/commit/eb503634b8e3f19977a9127e8cfad4eaeea9916e))
* **arx:** expose list copying through stdlib.memory ([#232](https://github.com/arxlang/arx/issues/232)) ([a5c2878](https://github.com/arxlang/arx/commit/a5c2878f017fa864c11a51a682d4cb75f852ec9a))
* **arx:** retarget borrows across control flow ([#231](https://github.com/arxlang/arx/issues/231)) ([64010cc](https://github.com/arxlang/arx/commit/64010cc8f8d25e8b3015586528593223cfa62619))
* **arx:** support call-scoped list element borrows ([#229](https://github.com/arxlang/arx/issues/229)) ([e323597](https://github.com/arxlang/arx/commit/e323597e593fe7cb9d8d6604fb5a995493243c2c))
* **arx:** support class copy hooks ([#233](https://github.com/arxlang/arx/issues/233)) ([be0ab1e](https://github.com/arxlang/arx/commit/be0ab1ef9d310acf8c6e8d806b74ab693536f9ee))
* **arx:** support class iteration protocols ([#244](https://github.com/arxlang/arx/issues/244)) ([564006c](https://github.com/arxlang/arx/commit/564006c6b3ba199516d5bdfe81f2b0fd51cbe356))
* **arx:** support list borrows in methods and constructors ([#227](https://github.com/arxlang/arx/issues/227)) ([c03dfff](https://github.com/arxlang/arx/commit/c03dfff63079d94c7fae59637f1df4d9bd9ce1d0))
* **arx:** support local list element borrows ([#228](https://github.com/arxlang/arx/issues/228)) ([37b87b7](https://github.com/arxlang/arx/commit/37b87b7ac0b1dd07a8e353cd8fbb961eb066e441))
* **arx:** support weak class handles ([#234](https://github.com/arxlang/arx/issues/234)) ([825cb9c](https://github.com/arxlang/arx/commit/825cb9c049e0318f0e6531480f776069aea035b3))


### Performance Improvements

* **irx:** avoid allocation for inline integer list reads ([#224](https://github.com/arxlang/arx/issues/224)) ([8eabca1](https://github.com/arxlang/arx/commit/8eabca18152eed90a9a9bb828c860cbbe945d249))

# [1.30.0](https://github.com/arxlang/arx/compare/1.29.0...1.30.0) (2026-11-22)


### Bug Fixes

* **irx:** distinguish nullable series types in template diagnostic ([#210](https://github.com/arxlang/arx/issues/210)) ([fce48f4](https://github.com/arxlang/arx/commit/fce48f46e4ba1fbf4bd94769a155b8de2bb8644d))
* **irx:** preserve source argument positions in range diagnostics ([#209](https://github.com/arxlang/arx/issues/209)) ([915d865](https://github.com/arxlang/arx/commit/915d8659cf417b46cf03df13c93b01b9bd9ffac4))
* **irx:** propagate contextual types through numeric literal expressions ([#212](https://github.com/arxlang/arx/issues/212)) ([6aaf931](https://github.com/arxlang/arx/commit/6aaf9313892437118d5ff254f0afa63492a1d4cf))
* **irx:** support nullable lifting in explicit generic calls ([#213](https://github.com/arxlang/arx/issues/213)) ([b725721](https://github.com/arxlang/arx/commit/b725721af35dc6bc051d2c05a743d047b968b611))
* **irx:** unify contextual literal inference for generic calls ([#214](https://github.com/arxlang/arx/issues/214)) ([99e9431](https://github.com/arxlang/arx/commit/99e9431d7a0748fdcbb308a68e9b13a1e1ffdb67))


### Features

* **arx:** support multiline type annotations and aliases ([#211](https://github.com/arxlang/arx/issues/211)) ([f61922a](https://github.com/arxlang/arx/commit/f61922a71f09c702ed05317b48c8af34110ad2a6))
* **arx:** support scientific notation in floating-point literals ([#208](https://github.com/arxlang/arx/issues/208)) ([b8698ab](https://github.com/arxlang/arx/commit/b8698ab0d404edc0a1e6d28cfc741b20e7204fb6))

# [1.29.0](https://github.com/arxlang/arx/compare/1.28.0...1.29.0) (2026-11-21)


### Bug Fixes

* **arx:** unify dataframe metadata call diagnostics ([#187](https://github.com/arxlang/arx/issues/187)) ([fbd98b7](https://github.com/arxlang/arx/commit/fbd98b77998bf52e0afecb94f1877ea2e5496f55))
* **irx:** enforce lexical statement-body scopes ([#196](https://github.com/arxlang/arx/issues/196)) ([b631d90](https://github.com/arxlang/arx/commit/b631d9075569b78ed9fac5b336b6a9aaf2726e35))
* Update douki ([#205](https://github.com/arxlang/arx/issues/205)) ([6fd2147](https://github.com/arxlang/arx/commit/6fd2147b775be324943e497177a4a3980c6c39d5))


### Features

* **arx:** add checked resource scopes ([#189](https://github.com/arxlang/arx/issues/189)) ([3c8cd6e](https://github.com/arxlang/arx/commit/3c8cd6e88e15299fac013862ec3f269ed7ad00bb))
* **arx:** add lazy integer ranges and closed cursors ([#190](https://github.com/arxlang/arx/issues/190)) ([11ea32f](https://github.com/arxlang/arx/commit/11ea32f89e0e60a13a6e3308d5da3936d447cc4f))
* **arx:** complete M1 Arrow math semantic integration ([#200](https://github.com/arxlang/arx/issues/200)) ([14475ab](https://github.com/arxlang/arx/commit/14475abe902c9862cfea3bda9d459563e3b2680b))
* **arx:** support break and continue in source loops ([#188](https://github.com/arxlang/arx/issues/188)) ([61d6480](https://github.com/arxlang/arx/commit/61d648024de37f8782e758379b6b8e363ea1094d))
* establish Arrow-first M0 contracts on Arrow 26.0.1 ([#198](https://github.com/arxlang/arx/issues/198)) ([9179ff5](https://github.com/arxlang/arx/commit/9179ff531379005ca8267b7095049a3479ebc1ab))
* **irx:** add typed Arrow math semantic plans ([#199](https://github.com/arxlang/arx/issues/199)) ([ddc6b52](https://github.com/arxlang/arx/commit/ddc6b52d76de540a687f43174ab728f0213bda6e))
* **irx:** add versioned Arrow compute runtime ([#201](https://github.com/arxlang/arx/issues/201)) ([d022b89](https://github.com/arxlang/arx/commit/d022b890fc446e71ce9b6a7034644e166788bc28))
* **irx:** execute typed Arrow math compute plans ([#202](https://github.com/arxlang/arx/issues/202)) ([6628c9f](https://github.com/arxlang/arx/commit/6628c9f72a80134fa868365cbbc4948ff7ead0de))
* **irx:** unify typed Arrow compute dispatch ([#204](https://github.com/arxlang/arx/issues/204)) ([4c3049e](https://github.com/arxlang/arx/commit/4c3049e583c08fc5cf3dc8d5584b622ff362f4ae))

# [1.28.0](https://github.com/arxlang/arx/compare/1.27.1...1.28.0) (2026-11-09)


### Bug Fixes

* **irx:** support scalar module variables end to end ([#182](https://github.com/arxlang/arx/issues/182)) ([8ec6a3a](https://github.com/arxlang/arx/commit/8ec6a3a2c1b0a5fb34b0d08378dade9e2a6afb41))


### Features

* **arx:** adopt name-first declarations with const and auto ([#183](https://github.com/arxlang/arx/issues/183)) ([ef36a8b](https://github.com/arxlang/arx/commit/ef36a8babb1f28f27ab14bf9c3067db3c0340ff5))

## Unreleased

- **Breaking (native ABI):** Arrow Compute revision 2 replaces the unary-only
  revision 1 and removes `irx_arrow_column_compute` / `_promoted`. Rebuild native
  consumers with the updated header: typed operation/operand/result IDs now
  share one dispatcher for math and nullable/Series operators and reductions.
  Managed integer failures now raise `OverflowError` or `ZeroDivisionError`;
  floating division uses IEEE results like primitive scalars. Existing eager,
  strict-null Boolean operators are unchanged. Analyzed scalar and Series
  promotions both use Arrow safe casts.

- `stdlib.math.sqrt` and `exp` execute f64 scalar, nullable and Series calls
  through shared Arrow Compute, including imports from `.x`-only libraries.
  IEEE domain results and null propagation apply; no options or implicit
  integer/f32 overloads are provided.

- **Breaking:** `if`/`elif`/`else` and `while` bodies now have lexical
  declaration scopes. Body-local names no longer leak into sibling bodies or
  the enclosing function. Inner declarations may shadow outer bindings;
  assignment without redeclaration still updates the nearest visible binding.

- **Breaking:** `range` returns an immutable lazy value rather than a list;
  use `list(range(...), max_items=N)` when owned list storage is required.
  Add stop-only and named forms, allocation-free i64 length and checked i32
  indexing, and independent cursors. IRx one-shot generators now close on every
  acquired-cursor exit and reject reacquisition with `RuntimeError`.

- Add checked `with manager [as name]:` scopes and File close-on-exit, preserving
  body failures when exit also fails. **Breaking:** `with` is now reserved, and
  IRx context managers require `__exit__(success: bool) -> none` instead of a
  zero-argument exit hook; exception suppression is unsupported.

- Source loops support `break` and `continue`, including count-loop updates,
  scoped cleanup, and `finally` completion replacement. **Breaking:** both
  spellings are now reserved keywords rather than ordinary identifiers.

- DataFrame `nrows()`/`ncols()` signature errors now report consistent semantic
  diagnostics for explicitly typed and inferred receivers, rather than
  annotation-dependent parser errors. Valid calls and return types are unchanged.

- Reject `auto` as a class, type-alias, or template-parameter name to prevent
  collisions with inference; it remains a contextual value identifier.

- **Breaking:** variables use `value: [var|const ::] T`, with inline field
  modifiers and initializer-based `auto` inference for supported declarations.
  Function/method heads stay keyword-first, with declaration modifiers in
  `fn name(...) -> modifiers :: T:`. Method annotations move into this group;
  classes retain annotations. Externs stay `extern name(...) -> T` and may
  specify visibility in the same tail. Parameters separately accept `var`/`const`;
  `const` fixes bindings, not referenced objects. Signatures may span lines
  without changing body indentation. Private functions are module-local.

## [1.27.1](https://github.com/arxlang/arx/compare/1.27.0...1.27.1) (2026-11-06)


### Bug Fixes

* **perf:** disable runtime type checking outside tests ([#181](https://github.com/arxlang/arx/issues/181)) ([f931c16](https://github.com/arxlang/arx/commit/f931c16eefbf95dceba184b8062bb6fee761372c))

# [1.27.0](https://github.com/arxlang/arx/compare/1.26.0...1.27.0) (2026-11-04)


### Bug Fixes

* **irx:** reject rebinding actively iterated lists ([#166](https://github.com/arxlang/arx/issues/166)) ([6bf2ad7](https://github.com/arxlang/arx/commit/6bf2ad7cdf637070088cd60ec9f5db139c5acfc1))
* **lexer:** ignore trailing whitespace and comments at EOF ([#160](https://github.com/arxlang/arx/issues/160)) ([556e0cb](https://github.com/arxlang/arx/commit/556e0cba96b41146999228f944b7022e92166f61))
* **parser:** clarify unsupported postfix mutation ([#162](https://github.com/arxlang/arx/issues/162)) ([78b8f66](https://github.com/arxlang/arx/commit/78b8f66ba6a51d49a2fde23a27113363b818cd59))


### Features

* **compiler:** add checked scalar compound assignment ([#165](https://github.com/arxlang/arx/issues/165)) ([871ec34](https://github.com/arxlang/arx/commit/871ec344155fc91de6bf2979ac1de69c08d7b0f4))
* **io:** add immutable bytes and bounded binary file operations ([#159](https://github.com/arxlang/arx/issues/159)) ([7398616](https://github.com/arxlang/arx/commit/7398616f8502e736c772aa23935d7dced73a99c4))
* **parser:** add Python-style elif chains ([#163](https://github.com/arxlang/arx/issues/163)) ([267a6ab](https://github.com/arxlang/arx/commit/267a6ab28eb37ff1d89267d8afc4f46b318a3dea))

# [1.26.0](https://github.com/arxlang/arx/compare/1.25.0...1.26.0) (2026-11-02)


### Bug Fixes

* bound collection loop storage and report runtime failures ([#150](https://github.com/arxlang/arx/issues/150)) ([20c84ac](https://github.com/arxlang/arx/commit/20c84aceca654a9838f50faf116d15fe6320cad9))


### Features

* add remainder and word negation with CI adjustments ([#151](https://github.com/arxlang/arx/issues/151)) ([c457c2d](https://github.com/arxlang/arx/commit/c457c2d109531170a7a9eaef1361e552bdaa1b05))
* **collections:** add owned list expressions and i64 length ([#152](https://github.com/arxlang/arx/issues/152)) ([4777303](https://github.com/arxlang/arx/commit/4777303e1c26f43629616280adffae0f917649ba))
* **sequence:** add borrowed numeric sequences and bounded materialization ([#154](https://github.com/arxlang/arx/issues/154)) ([ccfb351](https://github.com/arxlang/arx/commit/ccfb35133ae9cfef92ba9119fc319c414102792f))
* **text:** add checked Unicode parsing and owned string operations ([#153](https://github.com/arxlang/arx/issues/153)) ([e05b7d5](https://github.com/arxlang/arx/commit/e05b7d59409c47c993b5ac878578568bfa86789c))

## Unreleased

- Fix numeric/Boolean module scalar storage, including nullable values, checked
  literal initialization, and updates shared across function calls.
- **Breaking:** Unsupported module storage and runtime initializers now fail
  during analysis instead of being silently omitted; use function-local storage
  or initialize supported scalars inside a function.
- **Breaking:** Runtime Typeguard instrumentation is disabled by default for
  regular compiler and Python API usage. Local pytest suites, `arx test`, smoke
  tests, and CI enable it automatically. Standalone debugging can opt in with
  `ARX_RUNTIME_TYPECHECK=1` before import; semantic validation is unchanged.
- **Breaking:** Remove `irx.extensions` compiler-provider catalogs and the
  analysis/lowering configuration arguments from IRx analysis and builders.
  Table I/O now uses static Plum visitors; typed semantic plans, checked native
  calls, and the separate native runtime feature registry remain unchanged.
- **Breaking:** Replacing a list owner while it is being iterated now fails
  during semantic analysis (`IRX-S013`), including IRx comprehension evaluation.
  Move replacement after iteration or use a different binding. In-place append
  keeps the initial iteration bound; no implicit list copies are introduced.
- Add checked scalar `+=`, `-=`, `*=`, `/=`, and `%=` statements and count-loop
  updates on mutable numeric identifiers, with lossless store conversions.
  Fields, subscripts, and compound-assignment expressions remain unsupported;
  ArxJIT's Python augmented-assignment restriction is unchanged.
- Add `if`/`elif`/`else` chains with ordered Boolean conditions and an optional
  final `else`. **Breaking:** `elif` is now reserved; rename identifiers using
  that spelling. `else if` remains unsupported.
- Add exact, read-only `sequence[T]` parameters for numeric lists, rank-one
  tensors, and typed Series, plus bounded numeric `list(input, max_items=N)`.
  Recursive collection templates resolve concrete loop and element types.
- Runtime tensor indices now check rank, bounds, and offset overflow, including
  dynamic indices into static-shaped tensors. Negative indices do not wrap.
- **Breaking:** IRx generator locals require fresh single-owner frames;
  rebinding, resource capture, and returning borrowed iterators are rejected.
  Lexical and temporary frames now release on normal and exceptional exits.

- Add owned Unicode text indexing/slicing, splitting, stripping, checked `int`
  parsing, `ord`, and code-point `len`; native failures are recoverable.
- **Breaking:** Text literals reject embedded NUL and invalid Unicode scalars.
  ASTx subscripts distinguish an explicit `none` index from omitted slice
  bounds; use omitted `index` for a full slice.

- **Breaking:** Bracket expressions construct owned lists, including calls and
  arithmetic; tensor initialization requires an explicit fixed-shape target.
  ASTx exposes `ListExpr` rather than relaxing `LiteralList`.
- **Breaking:** Collection length queries and the new `len` builtin return
  `i64`. Mutable list arguments no longer implicitly widen element types.
- List construction rolls back on failure; string elements are copied and
  dropped independently. The internal native list ABI adds an element-kind
  field; rebuild native producers and consumers together.

# [1.25.0](https://github.com/arxlang/arx/compare/1.24.1...1.25.0) (2026-10-26)


### Bug Fixes

* **aix:** lower ¬ to IRx's ! operator ([#120](https://github.com/arxlang/arx/issues/120)) ([c17f0cd](https://github.com/arxlang/arx/commit/c17f0cd1113ed99bbd978ea0d013f1bde0a22b7e))
* **arxjit:** preserve Python expression semantics in lowering ([#114](https://github.com/arxlang/arx/issues/114)) ([0a68b0b](https://github.com/arxlang/arx/commit/0a68b0bbb53de8c352bf14df2d5fbdd33637e9fe))
* **stdlib:** validate integer helper boundaries ([#137](https://github.com/arxlang/arx/issues/137)) ([3695ef6](https://github.com/arxlang/arx/commit/3695ef648c9d61aeac1f45f81dc29b229f148d63))
* Update AGENTS.md ([#113](https://github.com/arxlang/arx/issues/113)) ([641eb1a](https://github.com/arxlang/arx/commit/641eb1a59708f33d662dff31e18671c190bf6995))


### Features

* add Arrow-backed CSV I/O and checked DataFrame conversion ([#130](https://github.com/arxlang/arx/issues/130)) ([ca93587](https://github.com/arxlang/arx/commit/ca935877b503720726f747474db1d41e45c941f2))
* add nullable Series operations and rich DataFrame schemas ([#133](https://github.com/arxlang/arx/issues/133)) ([7ee36fc](https://github.com/arxlang/arx/commit/7ee36fc64a2dbeb6f32bdc85fbfc011842cae22d))
* add Python-style exceptions across compiler and runtime ([#139](https://github.com/arxlang/arx/issues/139)) ([e65e38c](https://github.com/arxlang/arx/commit/e65e38c0b09d174c19f5caa6727c071ffb8cd3c7))
* Add support for file management ([#122](https://github.com/arxlang/arx/issues/122)) ([877651d](https://github.com/arxlang/arx/commit/877651d724f896d30ad4cdb5bd38a2bc2af2f259))
* Add support for keyword argument for method and function calls ([#125](https://github.com/arxlang/arx/issues/125)) ([7be3b76](https://github.com/arxlang/arx/commit/7be3b7682de3f27e9f6ddfccd27f2d809e449325))
* **arxjit:** lower a validated function's shell to an astx module ([#107](https://github.com/arxlang/arx/issues/107)) ([b8e82b1](https://github.com/arxlang/arx/commit/b8e82b177caecbff60bd0134a4458539cd9c88cd)), closes [#99](https://github.com/arxlang/arx/issues/99)
* **arxjit:** lower comparisons and boolean operators to astx ([#112](https://github.com/arxlang/arx/issues/112)) ([e6ba880](https://github.com/arxlang/arx/commit/e6ba8808a2a12a8ad94ccd4292e32dfb66276845))
* **arxjit:** lower expressions to astx ([#109](https://github.com/arxlang/arx/issues/109)) ([b011728](https://github.com/arxlang/arx/commit/b0117287de7bab8edecb5d85e4d1d94f8c221e4e)), closes [#107](https://github.com/arxlang/arx/issues/107) [#107](https://github.com/arxlang/arx/issues/107)
* **arxjit:** resolve a compilable signature from Python annotations ([#103](https://github.com/arxlang/arx/issues/103)) ([61d48c2](https://github.com/arxlang/arx/commit/61d48c2bfc80696f02a9b5fb4f3d90663d292002))
* enforce lossless promotion and checked arithmetic ([#138](https://github.com/arxlang/arx/issues/138)) ([9e4d9a5](https://github.com/arxlang/arx/commit/9e4d9a5c91773150f6a8175ec8f8ef36736f9d17))
* expose Arrow IPC, C Data/C Stream, and TCP interoperability in Arx ([#128](https://github.com/arxlang/arx/issues/128)) ([23e1e9b](https://github.com/arxlang/arx/commit/23e1e9b875c44fa59f39979dddc4f9a8ed1ddaa6))
* extend Parquet I/O and nullable DataFrame support ([#132](https://github.com/arxlang/arx/issues/132)) ([8abddd3](https://github.com/arxlang/arx/commit/8abddd31f247d50dc174e82a1d7200ae14400277))
* harden compiler ownership and production readiness ([#115](https://github.com/arxlang/arx/issues/115)) ([84aa7a1](https://github.com/arxlang/arx/commit/84aa7a13aa204a983dfca714aeeb0fb12dbf18df))
* Implement parquet handling ([#131](https://github.com/arxlang/arx/issues/131)) ([97589f9](https://github.com/arxlang/arx/commit/97589f9d4114523f3daa8dc9aa9d31458b37aff6))
* implement scoped lifecycle plan ([#123](https://github.com/arxlang/arx/issues/123)) ([7cc0b3e](https://github.com/arxlang/arx/commit/7cc0b3ed0816a850f5684fdbe6cdc25e2354b642))
* Improve File class ([#124](https://github.com/arxlang/arx/issues/124)) ([93132fc](https://github.com/arxlang/arx/commit/93132fc1a475661f3b8cb3747ad65d8cb72246a4))
* **stdlib:** add CSV and Parquet modules with DataFrame I/O ([#135](https://github.com/arxlang/arx/issues/135)) ([b8c7e0d](https://github.com/arxlang/arx/commit/b8c7e0d78c63a525a2730d43dd0627c94d06ba1b))
* support native dependencies for external Arx packages ([#126](https://github.com/arxlang/arx/issues/126)) ([f1cda76](https://github.com/arxlang/arx/commit/f1cda76d669a214c8c8787b5015052e03c53d1d8))

## Unreleased

### Scalar remainder and word negation

- `%` now exposes checked scalar remainder at multiplication/division
  precedence. Integer division still truncates toward zero; remainder is not
  Python floor modulo. Collection and nullable remainder remain unsupported.
- `not` is now an operator rather than an identifier. It binds below comparisons
  and above `and`/`or`, preserving scalar short-circuiting and eager nullable
  masks. Symbolic `!` keeps its higher precedence.
- CI no longer schedules AIX package/language tests. The documentation job has
  a 30-minute budget for setup, native API extraction, and rendering.

### Collection loop safety and crash diagnostics

- Literal-list, tensor, and buffer scratch slots no longer accumulate on loop
  back edges. Fresh tensor expressions consumed by scalar queries release their
  owners; tensor construction checks statuses and cleans up partial resources.
- Unsupported subscripts fail at the subscript's source location rather than
  only producing a later `AnyType` error. String indexing remains unsupported.
- On POSIX, `arx --run` reports signal termination and exits with `128 + signal`
  instead of passing a negative subprocess code through to the shell. Ordinary
  child exit codes and stdout/stderr are unchanged.

### Python-inspired exceptions (breaking)

- `raise`, ordered `except` handlers, `else`, and `finally` now propagate across
  generated calls. Builtin and single-inheritance user exception classes use
  ordinary nominal identities; causes and dynamic bare re-raise are supported.
- Checked numeric, assertion, bounds, file, and Arrow/CSV/Parquet failures are
  catchable. Finalizers and owned-resource cleanup run before propagation;
  implicit cleanup preserves a primary failure and records secondary failures.
- `try`, `except`, `finally`, and `raise` are reserved keywords. ASTx now models
  cause/else clauses and qualified handler references; `ThrowStmt.get_struct()`
  names its children. Empty handler type lists are not catch-all handlers.
- Generated functions and runtime callbacks use a context/status/result-slot
  ABI; rebuild all native producers and consumers together. Ordinary external
  C signatures remain unchanged. Uncaught failures use structured exception
  reports; ArxPy exposes them as execution-result data, not Python exceptions.
- Protected regions spanning generator suspension, Python traceback mutation,
  exception groups, asynchronous exceptions, and ArxJIT exception lowering
  remain unsupported. See the [support boundary](support-matrix.md#exception-capability-boundary).

### Checked numeric promotion (breaking)

- Numeric promotion and implicit conversions are now lossless across the whole
  source domain. Mixed signed/unsigned comparisons no longer reinterpret
  negatives; combinations without a common domain require an explicit cast.
- Integer arithmetic and numeric casts now fail on out-of-range results in all
  builds. Source literals retain context and signed minima until type checking.
  `math.square` preserves its selected type and fails on overflow; widen its
  input or explicitly select a wider specialization before computing.
- Use `wrapping_add`, `wrapping_sub`, `wrapping_mul`, and `wrapping_cast` only
  where modulo arithmetic is intended. Ordinary narrowing no longer truncates
  silently. Nonidentity Series/tensor casts are explicitly unsupported.
- ArxJIT lowering shares IRx numeric promotion; integer source literals use
  i32-then-i64 inference and must remain exact in floating contexts. Python
  `@jit` fallback and the reserved `int` annotation (i64) are unchanged.
- ASTx contextual numeric nodes are `LiteralInteger` and `LiteralFloat`, in
  `astx.literals`. `LiteralFloat` accepts exact decimal text or `Decimal`, not
  Python `float`. These replace `SourceInteger`/`SourceFloat` without aliases.
  IRx preserves literal payloads and resolves types and rounded values only in
  semantic metadata, avoiding decimal-to-f32/f16 double rounding.
- Direct ASTx/IRx clients must analyze numeric nodes before lowering. Arithmetic
  and conversion plans, including union storage, are authoritative sidecars.
  See the [numeric safety contract](arx/specification.md#fixed-width-integer-overflow).

### Integer helper safety and templates

- `range` now terminates without wrapping when a step crosses an i32 endpoint;
  it still returns an eagerly allocated `list[i32]`.
- `stdlib.math` scalar helpers now use a shared signed-integer template bound
  for `i8`, `i16`, `i32`, and `i64`, preserving the selected result type.
- `stdlib.math.abs` on the selected type's minimum now fails checked arithmetic;
  `clamp` with reversed bounds raises `AssertionError`; `abs` overflow raises
  `OverflowError`. These failures can be handled by exception statements.

### Migration notes

- Math helpers no longer convert every call to `i32`. Inferred arguments must
  have the same concrete signed type; use casts or explicit specialization,
  such as `math.min<i64>(small, wide)`, when mixing widths. Floating-point,
  unsigned, Boolean, and nullable specializations remain unsupported.
- CSV and Parquet operations live in `stdlib.csv` and `stdlib.parquet`;
  `stdlib.arrow` retains shared schemas, batches, and IPC. Use `CSVStream` and
  `ParquetStream` for explicit sessions instead of the removed `CSV` and
  `Parquet` class names. No compatibility aliases are provided. Module-level
  `read_csv`/`write_csv` and `read_parquet`/`write_parquet` remain the eager path.

## [1.24.1](https://github.com/arxlang/arx/compare/1.24.0...1.24.1) (2026-08-05)


### Bug Fixes

* Fix arxpy release ([#106](https://github.com/arxlang/arx/issues/106)) ([66de68d](https://github.com/arxlang/arx/commit/66de68d467477aa5fc93ffd11c4c8a180df63e87))

# [1.24.0](https://github.com/arxlang/arx/compare/1.23.1...1.24.0) (2026-08-04)


### Bug Fixes

* Improve the syntax.json definition ([#83](https://github.com/arxlang/arx/issues/83)) ([7e2eccc](https://github.com/arxlang/arx/commit/7e2ecccd4202953dd3397427152170a5be253b31))


### Features

* Add initial version of aix ([#84](https://github.com/arxlang/arx/issues/84)) ([008a7dd](https://github.com/arxlang/arx/commit/008a7dd70b831769c2f8a9c440bbd73976efc311))
* **arxjit:** add clear errors when source extraction is unavailable ([#98](https://github.com/arxlang/arx/issues/98)) ([0cc3c12](https://github.com/arxlang/arx/commit/0cc3c128f9c8f1923247dc224df8f6edf44701c2))
* **arxjit:** add Python-subset validation for decorated functions ([#99](https://github.com/arxlang/arx/issues/99)) ([8fb8ffc](https://github.com/arxlang/arx/commit/8fb8ffc620a9c2825f4a3d7c41a356c7ebc84468))
* **arxjit:** add scalar type and signature API ([#91](https://github.com/arxlang/arx/issues/91)) ([7442764](https://github.com/arxlang/arx/commit/744276484a27e31783682eb6408f2d536948d3d2))
* **arxjit:** add source extraction for decorated functions ([#96](https://github.com/arxlang/arx/issues/96)) ([f2580d5](https://github.com/arxlang/arx/commit/f2580d5c26f8f781146490d066574e29fc260712))
* **arxjit:** add source extraction for decorated functions ([#96](https://github.com/arxlang/arx/issues/96)) ([77536dc](https://github.com/arxlang/arx/commit/77536dcda25bcd64f5d1574b61045aab1b3e5d75))
* **arxjit:** add structured diagnostics and the public error hierarchy ([#95](https://github.com/arxlang/arx/issues/95)) ([b6b35e0](https://github.com/arxlang/arx/commit/b6b35e06c0b52a50cdeaa7fae48c9804432d1cf2))
* **arxjit:** add the [@jit](https://github.com/jit) decorator + Python-to-ASTx design notes ([#92](https://github.com/arxlang/arx/issues/92)) ([f3e8f3b](https://github.com/arxlang/arx/commit/f3e8f3bc935ae5a39a2b1718b161c8dc5e287607))
* **arxjit:** reject methods and make the rejection matrix exhaustive ([#102](https://github.com/arxlang/arx/issues/102)) ([2fcd661](https://github.com/arxlang/arx/commit/2fcd6611e45c1bbb90dcc076ed3e860260060a17))
* **arxjit:** scaffold arxjit JIT decorator package ([#90](https://github.com/arxlang/arx/issues/90)) ([48508c3](https://github.com/arxlang/arx/commit/48508c363329f88ab90f220271098f915417a79f))
* **irx:** add utf8 and large_utf8 string columns to record batch ([#93](https://github.com/arxlang/arx/issues/93)) ([31c409c](https://github.com/arxlang/arx/commit/31c409c11f00a25e21bbecb1729da65e96de6e8c))
* **pyarx:** add error and diagnostic layer ([#86](https://github.com/arxlang/arx/issues/86)) ([3c3602c](https://github.com/arxlang/arx/commit/3c3602c72fd4d849a694033d06e72559737cfca5))
* scaffold pyarx Python API package ([#85](https://github.com/arxlang/arx/issues/85)) ([336eabf](https://github.com/arxlang/arx/commit/336eabf42eac59ce03fe7794b63e9b7788be94c9))

## [1.23.1](https://github.com/arxlang/arx/compare/1.23.0...1.23.1) (2026-04-29)


### Bug Fixes

* Fix the config dependencies format ([#81](https://github.com/arxlang/arx/issues/81)) ([309091a](https://github.com/arxlang/arx/commit/309091a37fe30a654696ced2a512f7aebfc5956a))

# [1.23.0](https://github.com/arxlang/arx/compare/1.22.0...1.23.0) (2026-04-28)


### Features

* **config:** Add support for requires-arx in the .arxproject.toml ([#79](https://github.com/arxlang/arx/issues/79)) ([d0ab513](https://github.com/arxlang/arx/commit/d0ab51327d329649003a1df55dc35035dc20200b))

# [1.22.0](https://github.com/arxlang/arx/compare/1.21.0...1.22.0) (2026-04-28)


### Features

* Improve the discovery of installed libraries ([#78](https://github.com/arxlang/arx/issues/78)) ([c00776d](https://github.com/arxlang/arx/commit/c00776d76e2d7e8e0040da88bcbadeed315763bc))

# [1.21.0](https://github.com/arxlang/arx/compare/1.20.0...1.21.0) (2026-04-28)


### Features

* Add type alias, builtin functions about typing ([#77](https://github.com/arxlang/arx/issues/77)) ([87b7e28](https://github.com/arxlang/arx/commit/87b7e2817df3b4360c163ce7efea16c83e35289e))

# [1.20.0](https://github.com/arxlang/arx/compare/1.19.2...1.20.0) (2026-04-27)


### Features

* Add support for dataframes/series ([#75](https://github.com/arxlang/arx/issues/75)) ([bbc76e4](https://github.com/arxlang/arx/commit/bbc76e44070dcf03b25bf5b0b78948fd151c2d0a))
* Standardize unsize types for collections/tensors/dataframes etc ([#76](https://github.com/arxlang/arx/issues/76)) ([99bf4f2](https://github.com/arxlang/arx/commit/99bf4f2b7d60c2ecff0288ece0b198a5b0f85e6b))

## [1.19.2](https://github.com/arxlang/arx/compare/1.19.1...1.19.2) (2026-04-27)


### Bug Fixes

* Move irx.astx wrappers back to astx ([#74](https://github.com/arxlang/arx/issues/74)) ([0c37e1b](https://github.com/arxlang/arx/commit/0c37e1b2e0f18fe2306fc4e3416c779554eb00a1))

## [1.19.1](https://github.com/arxlang/arx/compare/1.19.0...1.19.1) (2026-04-27)


### Bug Fixes

* Fix readme files ([#73](https://github.com/arxlang/arx/issues/73)) ([48df1fe](https://github.com/arxlang/arx/commit/48df1fe7637ee8f66ce92b6b239d5093d48fc6cc))

# [1.19.0](https://github.com/arxlang/arx/compare/1.18.1...1.19.0) (2026-04-26)


### Features

* Add initial version for monorepo for Arx, IRx, and ASTx ([#72](https://github.com/arxlang/arx/issues/72)) ([d7a6bcf](https://github.com/arxlang/arx/commit/d7a6bcfb99302fd9c0f8eef9763257aeca1a874c))

# [0.16.0](https://github.com/arxlang/arx/compare/0.15.0...0.16.0) (2026-04-25)


### Features

* Add initial stdlib ([#67](https://github.com/arxlang/arx/issues/67)) ([3e74ca7](https://github.com/arxlang/arx/commit/3e74ca7ae858533865f9139c6310bdd9c68aed35))
* Add support for NDArray ([#66](https://github.com/arxlang/arx/issues/66)) ([d473ae3](https://github.com/arxlang/arx/commit/d473ae3ef572549cf7095da0decf4f8fc5a5e806))
* Create initial structure for builtins ([#69](https://github.com/arxlang/arx/issues/69)) ([5f7bb17](https://github.com/arxlang/arx/commit/5f7bb17a2f84a3e8e6812b175c7bbf2c83ca0f65))
* Move from ndarray to tensors with arrow c++ ([#70](https://github.com/arxlang/arx/issues/70)) ([c2f68e8](https://github.com/arxlang/arx/commit/c2f68e87b788efe9b0a9e539283bdd94c7d8ae8e))

# Unreleased

### Features

* migrate Arx tensor syntax to IRx Tensor APIs and Arrow C++ runtime terminology

# [0.15.0](https://github.com/arxlang/arx/compare/0.14.0...0.15.0) (2026-04-22)


### Features

* align Arx surface syntax with IRx array-first naming ([#65](https://github.com/arxlang/arx/issues/65)) ([b7ae1b1](https://github.com/arxlang/arx/commit/b7ae1b1b8996cfbff908f24e133acbf509301cfa))
* Improve lexer layout; Update syntax.json ([#64](https://github.com/arxlang/arx/issues/64)) ([a3e6285](https://github.com/arxlang/arx/commit/a3e6285c4b74fceb377cd24552ece09a3e5ca519))

# [0.14.0](https://github.com/arxlang/arx/compare/0.13.0...0.14.0) (2026-04-21)


### Bug Fixes

* **parser:** harden template call parsing ([#62](https://github.com/arxlang/arx/issues/62)) ([8f1a5ff](https://github.com/arxlang/arx/commit/8f1a5ff263cd6cb42578c96f07d6eb929c50fb32))


### Features

* Split Parser into multiple files with mixin ([#63](https://github.com/arxlang/arx/issues/63)) ([e704fb6](https://github.com/arxlang/arx/commit/e704fb6e03aecdbc62d6aa36b6ea79f53f46561c))

# [0.13.0](https://github.com/arxlang/arx/compare/0.12.0...0.13.0) (2026-04-20)


### Features

* Improve arx settings for build ([#61](https://github.com/arxlang/arx/issues/61)) ([fba708a](https://github.com/arxlang/arx/commit/fba708aba980e2e7e2cf6a6bb40403a516132237))

# [0.12.0](https://github.com/arxlang/arx/compare/0.11.0...0.12.0) (2026-04-20)


### Features

* Improve the import statement ([#59](https://github.com/arxlang/arx/issues/59)) ([7199c83](https://github.com/arxlang/arx/commit/7199c83558d0f6fe0ed55de2b2161c5995b31401))

# [0.11.0](https://github.com/arxlang/arx/compare/0.10.0...0.11.0) (2026-04-19)


### Features

* Improve usage of none type; fix tests ([#58](https://github.com/arxlang/arx/issues/58)) ([3e52e6e](https://github.com/arxlang/arx/commit/3e52e6e8c44f25601de264479ae15beaf159e728))

# [0.10.0](https://github.com/arxlang/arx/compare/0.9.0...0.10.0) (2026-04-18)


### Features

* **settings:** Add support for dependency-groups ([#57](https://github.com/arxlang/arx/issues/57)) ([926084b](https://github.com/arxlang/arx/commit/926084b69de8b7e640140af60fc9735d8609ad58))

# [0.9.0](https://github.com/arxlang/arx/compare/0.8.0...0.9.0) (2026-04-18)


### Features

* Add typing support with py.typed ([#56](https://github.com/arxlang/arx/issues/56)) ([4045c41](https://github.com/arxlang/arx/commit/4045c41a0e9a6d7ff7bc6d8df8db820d066afc75))

# [0.8.0](https://github.com/arxlang/arx/compare/0.7.0...0.8.0) (2026-04-18)


### Features

* Improve arx.settings to handle requirements fro arxpm ([#55](https://github.com/arxlang/arx/issues/55)) ([c18d52e](https://github.com/arxlang/arx/commit/c18d52e499e9c51fc1a5460161864e46f0c309b7))
* Improve test configuration ([#54](https://github.com/arxlang/arx/issues/54)) ([b97c9eb](https://github.com/arxlang/arx/commit/b97c9eb6dc3287988b99f01b451e55dc06e1c3e0))

# [0.7.0](https://github.com/arxlang/arx/compare/0.6.1...0.7.0) (2026-04-18)


### Features

* Improve unknown subcommand handling; add settings API ([#53](https://github.com/arxlang/arx/issues/53)) ([701bd78](https://github.com/arxlang/arx/commit/701bd7874f42081cc8adbffa76f5978b940af12f))

## [0.6.1](https://github.com/arxlang/arx/compare/0.6.0...0.6.1) (2026-04-18)


### Bug Fixes

* Fix arx test implementation ([#52](https://github.com/arxlang/arx/issues/52)) ([4fe9e85](https://github.com/arxlang/arx/commit/4fe9e85c160fa1fd997b2e0a099a98d67b9dc174))

# [0.6.0](https://github.com/arxlang/arx/compare/0.5.0...0.6.0) (2026-04-18)


### Features

* **testing:** preserve shared top-level declarations in arx test wrappers; Add assert statement ([#51](https://github.com/arxlang/arx/issues/51)) ([83a6591](https://github.com/arxlang/arx/commit/83a6591c2317dc6d6ea52d12ad4a95096a5a8443))

# [0.5.0](https://github.com/arxlang/arx/compare/0.4.0...0.5.0) (2026-04-16)


### Features

* Add support for import/import-from ([#50](https://github.com/arxlang/arx/issues/50)) ([08c53ab](https://github.com/arxlang/arx/commit/08c53ab1aed5c21399193f9387f9cd93f8bb91ae))

# [0.4.0](https://github.com/arxlang/arx/compare/0.3.4...0.4.0) (2026-04-16)


### Features

* Add support for  classes ([#49](https://github.com/arxlang/arx/issues/49)) ([7c8b073](https://github.com/arxlang/arx/commit/7c8b073a2aeb780b3601f683478c0a6b17511477))

## [0.3.4](https://github.com/arxlang/arx/compare/0.3.3...0.3.4) (2026-04-02)


### Bug Fixes

* correct _default_value_for_type for temporal and unsupported types ([#36](https://github.com/arxlang/arx/issues/36)) ([93d7b13](https://github.com/arxlang/arx/commit/93d7b13fdd4626c75cd7c722ea473392b2f3e650))
* **refactor:** Update irx and update its usage; rename classes ([#39](https://github.com/arxlang/arx/issues/39)) ([c95c47c](https://github.com/arxlang/arx/commit/c95c47ce320069759a022623a6b1064280d0459b))

## [0.3.3](https://github.com/arxlang/arx/compare/0.3.2...0.3.3) (2026-03-06)


### Bug Fixes

* Update astx and irx; mermaid is optional now ([#35](https://github.com/arxlang/arx/issues/35)) ([37b3415](https://github.com/arxlang/arx/commit/37b341539eb4dd6989721dc43beb0d1d0e4d2327))

## [0.3.2](https://github.com/arxlang/arx/compare/0.3.1...0.3.2) (2026-03-06)


### Bug Fixes

* Fix compilation issues with PIE ([#34](https://github.com/arxlang/arx/issues/34)) ([4d043b2](https://github.com/arxlang/arx/commit/4d043b20f9d175e29d0469e563b543ccc1eff536))
* Returning type is now required ([#33](https://github.com/arxlang/arx/issues/33)) ([938a8b1](https://github.com/arxlang/arx/commit/938a8b1b847983fea06576e88324785c090f0c19))

## [0.3.1](https://github.com/arxlang/arx/compare/0.3.0...0.3.1) (2026-03-06)


### Bug Fixes

* Fix typing, tests, print, system; add more tests ([#32](https://github.com/arxlang/arx/issues/32)) ([21e4639](https://github.com/arxlang/arx/commit/21e4639c416666f3cf09a345350c1da9ab5e090e))

# [0.3.0](https://github.com/arxlang/arx/compare/0.2.0...0.3.0) (2026-03-06)


### Features

* Add support for loops, cast, print, datatypes, etc ([#31](https://github.com/arxlang/arx/issues/31)) ([3b9b27a](https://github.com/arxlang/arx/commit/3b9b27ab068ed5cd8eeafbae79d5d11372bc63c3))
* **syntax:** Support for Docstring syntax ([#29](https://github.com/arxlang/arx/issues/29)) ([2bb1f8b](https://github.com/arxlang/arx/commit/2bb1f8b0a784efe221d2ad890edc0a55014e741e))

# [0.2.0](https://github.com/arxlang/arx/compare/0.1.1...0.2.0) (2025-08-07)


### Bug Fixes

* Fix usage of FunctionCall ([#15](https://github.com/arxlang/arx/issues/15)) ([f7f61c0](https://github.com/arxlang/arx/commit/f7f61c014cc7f400ae6af2e89cbbf9f3907f9b3a))


### Features

* Add support for blocks of nodes ([#6](https://github.com/arxlang/arx/issues/6)) ([1fd099f](https://github.com/arxlang/arx/commit/1fd099fa7b505998e853b867039c6041005afe87))
* Move the AST output to YAML format ([#7](https://github.com/arxlang/arx/issues/7)) ([6a8e10f](https://github.com/arxlang/arx/commit/6a8e10f8a3a7d49af466342483cc42849b263153))
* Support multiple input files ([#8](https://github.com/arxlang/arx/issues/8)) ([ad31064](https://github.com/arxlang/arx/commit/ad31064baaf341a0a90da98016acc126c2e308e0))
* Use ASTx and IRx as core libraries for AST and code generation ([#14](https://github.com/arxlang/arx/issues/14)) ([b730859](https://github.com/arxlang/arx/commit/b730859e98ecc1f3e09a346ba634377d777e6617))

## [0.1.1](https://github.com/arxlang/arx/compare/0.1.0...0.1.1) (2023-06-26)


### Bug Fixes

* Change package name to arxlang ([#2](https://github.com/arxlang/arx/issues/2)) ([e30c937](https://github.com/arxlang/arx/commit/e30c9378ed9489887eb19786e1d8810af91267e9))
* Fix semantic release configuration ([#5](https://github.com/arxlang/arx/issues/5)) ([78ca1df](https://github.com/arxlang/arx/commit/78ca1df453df91a59b8d1d1d763c9382a4d9e958))
* Fix the documentation issues ([#3](https://github.com/arxlang/arx/issues/3)) ([9ec65a3](https://github.com/arxlang/arx/commit/9ec65a3752b3b5d6a8725bdd1a1ba95a26fc12f0))
* Fix the semantic release workflow ([#4](https://github.com/arxlang/arx/issues/4)) ([b5fb75c](https://github.com/arxlang/arx/commit/b5fb75c1f2146d455b058daee8a8f897e54eea79))
