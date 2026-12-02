# ArxLang blog benchmark sources

These examples reproduce the matrix, DataFrame, and Parquet workloads in the
[ArxLang blog](../../docs/blog/from-four-sensor-readings-to-a-native-program.md).
The published measurements used Linux x86-64, Arx 1.33.0, CPython 3.14.10, Clang
19.1.7, Arrow/PyArrow 26.0.1, and Hyperfine 1.19.0.

The matrix program multiplies two 192 × 192 matrices using row-wise dot products
with the second matrix stored transposed. The DataFrame program reads the
projected input once, then scales, offsets, and sums its nullable column 32
times. The Parquet program projects and sums the same column eight times,
opening the file on each pass. The Arrow workloads skip nulls and the values are
exact multiples of one eighth.

## Build and verify on Linux

With Clang and Hyperfine installed, run from the repository root in a Python
environment dedicated to the benchmarks.

```sh
python -m pip install 'arxlang==1.33.0' 'pyarrow==26.0.1'
src="$PWD/examples/blog-benchmarks"
work="$(mktemp -d)"
cd "$work"
python "$src/reference.py" fixture

arx "$src/matrix.x" --output-file matrix-arx
arx "$src/dataframe.x" --output-file dataframe-arx
arx "$src/parquet.x" --output-file parquet-arx

clang++ -std=c++20 -O2 -ffp-contract=off "$src/matrix.cpp" -o matrix-cpp
arrow_dir="$(python -c 'import pyarrow as pa; print(pa.get_library_dirs()[0])')"
clang++ -std=c++20 -O2 -ffp-contract=off -I "$arrow_dir/include" \
  "$src/arrow.cpp" -L "$arrow_dir" -Wl,-rpath,"$arrow_dir" \
  -l:libparquet.so.2600 -l:libarrow_compute.so.2600 -l:libarrow.so.2600 \
  -o arrow-cpp

./matrix-arx
./matrix-cpp
python "$src/reference.py" matrix

./dataframe-arx
./arrow-cpp dataframe
python "$src/reference.py" dataframe

./parquet-arx
./arrow-cpp parquet
python "$src/reference.py" parquet
```

Each group of three commands should print the same checksum. The matrix checksum
is `-1301`, the DataFrame checksum is `4119545536`, and the Parquet checksum is
`-1032`. The two Arrow workloads multiply their final sums by eight before
printing the integer checksums.

## Time each workload

```sh
hyperfine --shell=none --warmup 5 --runs 30 --export-json matrix.json \
  './matrix-arx' './matrix-cpp' "python '$src/reference.py' matrix"
hyperfine --shell=none --warmup 5 --runs 30 --export-json dataframe.json \
  './dataframe-arx' './arrow-cpp dataframe' "python '$src/reference.py' dataframe"
hyperfine --shell=none --warmup 5 --runs 30 --export-json parquet.json \
  './parquet-arx' './arrow-cpp parquet' "python '$src/reference.py' parquet"
```

Use the `median` field in each JSON file for elapsed wall time. The commands
include process startup, Python imports, and warm-cache file I/O. Compilation
and fixture generation happen before timing. The Arrow implementations use the
same Arrow version with read threading and pre-buffering disabled.
