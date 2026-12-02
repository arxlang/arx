"""Run complete Beijing CSV workloads with PyArrow."""

import sys

import pyarrow as pa

from pyarrow import csv


def load_readings() -> pa.Table:
    """Parse the CSV once and retain the five columns used in the post."""
    names = [
        "id",
        "year",
        "month",
        "day",
        "hour",
        "pm25",
        "dew_point",
        "temperature",
        "pressure",
        "wind_direction",
        "wind_speed",
        "snow_hours",
        "rain_hours",
    ]
    with csv.open_csv(
        "beijing-pm25.csv",
        read_options=csv.ReadOptions(
            use_threads=False,
            block_size=4 * 1024 * 1024,
            skip_rows=1,
            column_names=names,
        ),
        parse_options=csv.ParseOptions(newlines_in_values=True),
        convert_options=csv.ConvertOptions(
            null_values=["NA"], strings_can_be_null=True
        ),
    ) as reader:
        return reader.read_all().select(
            ["year", "month", "day", "hour", "pm25"]
        )


def main(workload: str) -> None:
    """Load the CSV and run the selected task."""
    table = load_readings()
    if workload == "inventory":
        print(table.num_rows)
    elif workload == "summary":
        import pyarrow.compute as pc

        pm25 = table["pm25"]
        count = pc.count(pm25).as_py()
        print(count)
        print(table.num_rows - count)
        print(f"{pc.mean(pm25).as_py():.6f}")
        print(pc.max(pm25).as_py())
    elif workload == "annual-peaks":
        import pyarrow.compute as pc

        pm25 = table["pm25"]
        start = 0
        for hours in (8760, 8760, 8784, 8760, 8760):
            print(pc.max(pm25.slice(start, hours)).as_py())
            start += hours
        assert start == table.num_rows
    elif workload == "archive":
        import pyarrow.parquet as pq

        pq.write_table(
            table,
            "beijing-pm25.parquet",
            compression="zstd",
            row_group_size=1_048_576,
        )
        print(table.num_rows)
    else:
        raise SystemExit(f"unknown workload: {workload}")


if __name__ == "__main__":
    main(sys.argv[1])
