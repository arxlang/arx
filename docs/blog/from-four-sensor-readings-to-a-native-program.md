---
show_title: false
---

# From four sensor readings to a native program with Arx

December 2, 2026

_Read a signal, measure its rhythm, and save the result in a format other tools
can open. Arx 1.33.0 can take you through the whole trip._

Imagine a sensor hands you four evenly spaced readings, `0, 1, 0, -1`. You can
see a rhythm in those numbers. The signal rises, crosses zero, falls, and is
ready to start over. Now give yourself a slightly bigger job. Measure that
rhythm for every window of samples, save the results for a colleague, and make
the latest result available to another program.

That’s a good afternoon project for Arx. It’s an open-source, statically typed
language with indentation-based syntax, an LLVM compiler, and native Apache
Arrow collections. The first step is a plain text file and a little arithmetic.
[Arx 1.33.0 release notes](https://github.com/arxlang/arx/blob/1.33.0/docs/changelog.md)

## Find the rhythm

Save the following as `signal.x`. For a four-sample window, the weights for the
first nonzero bin of the discrete Fourier transform reduce to `1, −i, −1, i`.
Two subtractions give us the real and imaginary parts. Squaring them and adding
gives us the bin’s squared magnitude.

````arx
```
title: Measure a four-sample signal
```


fn bin_one_power(samples: &list[f64]) -> f64:
  assert len(samples) == 4
  real: auto = samples[0] - samples[2]
  imag: auto = samples[3] - samples[1]
  return real * real + imag * imag


fn main() -> i32:
  samples: list[f64] = []
  with open("samples.txt") as input:
    for token in input.read().split():
      samples.append(float(token))
  print(bin_one_power(&samples))
  return 0
````

With Python 3.11 or newer and Clang available, install the compiler and run it
from the directory containing `signal.x`.
[Installation and toolchain guide](../arx/getting-started.md)

```sh
python -m pip install arxlang==1.33.0
printf '0 1 0 -1\n' > samples.txt
arx signal.x --output-file signal
./signal
```

The executable prints `4.000000`. For a flat input such as `1 1 1 1`, the same
bin gives zero. Those two checks make a good first pair of assertions for
`arx test`, which compiles and runs each test in its own process. In the
example, `auto` infers a fixed type, `&samples` lends the function a read-only
view of the list, and `with` closes the file as control leaves the block. If a
token is malformed, `float()` raises a catchable `ValueError`. Fixed-width
integer arithmetic checks for overflow, too.
[Collections](../arx/collections.md) · [Compiled tests](../arx/testing.md)

As the program grows, a lazy typed `range` can drive a loop over windows. Nested
lists can hold uneven groups of readings, and a typed set can track which sensor
IDs have already appeared. A second `.x` file can hold the measurement
functions. Classes can give a sensor reader state and methods, bounded templates
can share an algorithm across numeric types, and registered C ABI dependencies
let a project call existing native code. You can inspect the tokens, AST, or
generated LLVM IR from the same CLI that builds the executable.
[Language guide](../arx/index.md) · [Native packages](../arx/native-packages.md)

## Give the result somewhere to go

One number on a terminal is enough to check the math. Once you have hours of
readings, you want a table someone else can open. Arx has read-only numeric
tensors for multidimensional data, DataFrames for named columns, and typed
Series for working with a column at a time. These types use Arrow C++
underneath. A table can carry timestamps, UTF-8 labels, and nullable
measurements, and supported Series operations let you do arithmetic or reduce a
column while respecting missing values. `stdlib.math` also offers selected
Arrow-backed functions, including `sqrt` and `exp` for `f64` scalars and Series.
[Apache Arrow in Arx](../apache-arrow.md)

For a real set of sensor readings, download the Beijing PM2.5 dataset from the
UCI Machine Learning Repository. The roughly 2 MB CSV pairs air-quality readings
from the U.S. embassy in Beijing with weather observations and covers five years
of hourly records, from 2010 through 2014.
[Beijing PM2.5, Song Chen (2015)](https://doi.org/10.24432/C5JS49) ·
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

```sh
curl -fL -o beijing-pm25.csv \
  'https://archive.ics.uci.edu/ml/machine-learning-databases/00381/PRSA_data_2010.1.1-2014.12.31.csv'
```

Save the next program as `archive.x` next to the CSV. It loads the data into
memory, keeps the date and hour fields and the PM2.5 measurement, and treats the
source’s `NA` entries as nulls. The 4 MiB block lets type inference see the
whole file, including decimal readings that appear late in a weather column. Arx
validates all CSV columns before selecting the five we keep.
[CSV parsing guide](../arx/csv.md)

````arx
```
title: Archive Beijing air-quality readings
```

import read_csv from stdlib.csv
import write_parquet from stdlib.parquet


fn main() -> i32:
  readings: auto = read_csv(
    "beijing-pm25.csv",
    columns=["year", "month", "day", "hour", "pm2.5"],
    null_values=["NA"],
    block_size=4194304
  )
  write_parquet(readings, "beijing-pm25.parquet", compression="zstd")
  print(readings.nrows())
  return 0
````

Run `arx run archive.x` with the Arrow-capable toolchain from the installation
guide. The program prints `43824` and writes the selected columns to
`beijing-pm25.parquet` with Zstandard compression. A colleague can open the file
with PyArrow, where the 2,067 missing PM2.5 readings are still null.

Incremental CSV and Parquet readers can process batches when the whole file
won’t fit in memory, and `stdlib.arrow` can exchange RecordBatches through Arrow
IPC. For a small local service, `stdlib.socket` provides blocking TCP, and
`stdlib.http` can serve a typed `Callable[[Request], Response]` handler. A
function decorator can register a top-level function during module
initialization. When the sample rate and other settings move into a config file,
the JSON, YAML, and TOML modules offer typed lookups such as
`get<i64>("sample_rate")`. [Parquet](../arx/parquet.md) ·
[HTTP example](https://github.com/arxlang/arx/blob/1.33.0/examples/http-items.x)
· [Configuration formats](../arx/modules.md)

## How much does compiling buy you?

A tight loop and a column operation ask different things of a language. To see
both, we timed four workloads on one Linux x86-64 host with an AMD EPYC 9V45.
Each implementation produced the same checksum for its workload.

| Workload                                          | Arx 1.33.0 | CPython 3.14.10 | C/C++ at `-O2` |
| ------------------------------------------------- | ---------: | --------------: | -------------: |
| Iterative Fibonacci, 1 million calls              |    23.3 ms |        451.2 ms |        15.9 ms |
| Dense matrix multiply, 192 × 192                  |    51.0 ms |        231.8 ms |         3.7 ms |
| Nullable DataFrame column, 32 transforms and sums |    56.2 ms |        128.2 ms |        49.1 ms |
| Parquet column projection and sum, 8 reads        |    39.4 ms |         98.1 ms |        30.1 ms |

The Fibonacci and matrix rows use scalar loops. Arx finished the Fibonacci
`while` workload in about one nineteenth of CPython’s time. Its `for … in range`
variant took 28.7 ms. The matrix comparison uses the same three-loop algorithm
in all three languages, with the second matrix stored transposed. That workload
showed the widest gap between Arx and the optimized C or C++ references.

The last two rows start from the same two-column, Zstandard-compressed file with
**1,048,576 rows**. The DataFrame workload reads the numeric column once, then
scales, offsets, and sums it 32 times. The Parquet workload opens the file eight
times and reads only that numeric column before summing it. Both skip nulls. The
Python code calls PyArrow and the C++ code calls Arrow directly. Arx uses its
native Arrow runtime. The narrower gaps between Arx and C++ are for these
complete commands, including Arrow setup and file I/O.

Hyperfine 1.19.0 reports the median wall time over 30 runs after five warmups.
The measurements include process startup, Python imports, and warm-cache I/O.
Builds and fixture generation ran before timing. The C Fibonacci reference
enabled overflow checks. The matrix and Arrow references used C++ built with
Clang 19.1.7, and the Arrow workloads used Arrow/PyArrow 26.0.1.
[Fibonacci source](https://github.com/arxlang/benchmarks/tree/8c8380ce82e557988231f96686dae9f25dce8cc5/suites/fibonacci)
·
[Matrix, DataFrame, and Parquet sources and commands](https://github.com/arxlang/arx/tree/main/examples/blog-benchmarks)

## The tools around the program

When the sensor experiment becomes something you want to share, **ArxPM**
manages the project layout, dependencies, environment, builds, and packaging.
The early **VS Code extension** gives `.x` files syntax highlighting and basic
editing support. The **ArxLang Jupyter kernel** compiles and runs Arx cells
through the CLI, so you can try a small calculation in JupyterLab.
[ArxPM](https://github.com/arxlang/arxpm) ·
[VS Code](https://github.com/arxlang/vscode-arx) ·
[Jupyter kernel](https://github.com/arxlang/arxlang-jupyter-kernel)

The title at the top of each example is a **Douki** YAML docstring. Douki can
validate and synchronize structured docstrings, and its companion **DoukiMD**
builds documentation sites from Markdown and saved notebooks alongside API
references extracted from Python source. For the data itself, **Vizx** is an
early plotting library written in Arx that produces SVG line, bar, and scatter
charts, and **SciArx** is building out math, statistics, and linear algebra.
[Douki](https://github.com/arxlang/douki) ·
[DoukiMD](https://github.com/arxlang/doukimd) ·
[Vizx](https://github.com/arxlang/vizx) ·
[SciArx](https://github.com/arxlang/sciarx)

Inside the monorepo, **Arx** parses the source, **ASTx** gives it a shared
syntax-tree representation, and **IRx** checks the program and generates LLVM
IR. **ArxPy** exposes parse, check, compile, and run operations to Python
callers. **ArxJIT** is exploring native compilation of a typed Python subset,
with decorated functions still running their Python bodies today. **AIX** is a
small sibling experiment in symbolic syntax.
[ArxLang ecosystem](../ecosystem.md) · [ArxPy API](../arxpy/index.md)

## What’s still ahead

Arx is pre-production, and language and library APIs can change. The four-sample
calculation above is one hand-written DFT bin. Arx ships without a general FFT,
and SciArx’s signal module is planned. Runtime-shaped tensors work in supported
parameter positions, with checked rank-one indexing and more general shapes and
returns still on the roadmap. The HTTP server is synchronous and handles one
request without a body per connection.
[SciArx roadmap](https://github.com/arxlang/sciarx/blob/main/ROADMAP.md) ·
[Arx capability matrix](../arx/capability-matrix.md) ·
[HTTP guide](../arx/getting-started.md#serve-http-with-a-typed-handler)

The compiler architecture plan proposes a verified boundary between semantic
analysis and code generation. That would let future optimization passes work
with a program whose types, calls, and ownership have already been resolved. The
Arrow integration plan builds on the Arrow-backed types already in use, with
more typed compute kernels, more consistent Series behavior, and stronger
interoperability checks. The language and data API milestones also track easier
schema access and configurable batch streams.
[Compiler architecture plan](https://github.com/arxlang/arx/issues/215) ·
[Arrow integration plan](../irx/architecture.md#arrow-first-decision-m0) ·
[Language and data API milestones](https://github.com/arxlang/arx/issues/142)

Try changing the four readings and see what comes out, or pick a bigger program
from the repository’s
[examples](https://github.com/arxlang/arx/tree/1.33.0/examples). If your own
data leads you somewhere the compiler can’t follow yet, a small reproducer gives
us something concrete to build on.
[Arx issue tracker](https://github.com/arxlang/arx/issues)

One-time and recurring donations help make room for compiler work, tests, and
the examples that let more people try the language. If you’d like to help keep
that work moving,
**[donate directly to ArxLang through Open Collective](https://opencollective.com/osl/projects/arxlang/donate)**.
