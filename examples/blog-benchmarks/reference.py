"""CPython references and inputs for the ArxLang blog benchmarks."""

import sys

from pathlib import Path


def matrix() -> int:
    """Return the checksum of the dense matrix product."""
    size = 192
    seed = int(Path("seed.txt").read_text(encoding="ascii"))
    left = [float((i + seed) % 31) - 15.0 for i in range(size * size)]
    right = [float((i * 3 + seed) % 29) - 14.0 for i in range(size * size)]

    checksum = 0.0
    for row in range(size):
        left_start = row * size
        for column in range(size):
            right_start = column * size
            value = 0.0
            for inner in range(size):
                value += left[left_start + inner] * right[right_start + inner]
            checksum += value
    return int(checksum)


def fixture() -> None:
    """Write deterministic matrix and Parquet inputs."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    Path("seed.txt").write_text("7\n", encoding="ascii")
    rows = 1_048_576
    values = [
        None if i % 101 == 0 else ((i * 17) % 251 - 125) / 8
        for i in range(rows)
    ]
    table = pa.table({"value": values, "sensor_id": range(rows)})
    pq.write_table(
        table,
        "samples.parquet",
        compression="zstd",
        row_group_size=65_536,
        use_dictionary=False,
    )


def arrow_workload(workload: str) -> int:
    """Run the Arrow Series or projected Parquet workload."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    def read_values() -> pa.ChunkedArray:
        with pq.ParquetFile("samples.parquet", pre_buffer=False) as reader:
            return reader.read(columns=["value"], use_threads=False)["value"]

    checksum = 0.0
    if workload == "dataframe":
        values = read_values()
        for offset in range(32):
            scaled = pc.multiply_checked(values, 2.0)
            calibrated = pc.add_checked(scaled, float(offset))
            checksum += pc.sum(calibrated).as_py()
    else:
        for _ in range(8):
            checksum += pc.sum(read_values()).as_py()
    return int(checksum * 8)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "fixture":
        fixture()
    elif mode == "matrix":
        print(matrix())
    elif mode in {"dataframe", "parquet"}:
        print(arrow_workload(mode))
    else:
        raise SystemExit(f"unknown workload: {mode}")
