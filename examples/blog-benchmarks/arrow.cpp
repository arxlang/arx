#include <cstdint>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string_view>
#include <utility>

#include <arrow/api.h>
#include <arrow/compute/api.h>
#include <arrow/compute/initialize.h>
#include <arrow/csv/api.h>
#include <arrow/io/api.h>
#include <parquet/arrow/writer.h>

void check_status(const arrow::Status& status) {
    if (!status.ok()) {
        throw std::runtime_error(status.ToString());
    }
}

template <typename Value>
Value checked(arrow::Result<Value> result) {
    check_status(result.status());
    return std::move(result).ValueOrDie();
}

std::shared_ptr<arrow::Table> load_readings() {
    auto read = arrow::csv::ReadOptions::Defaults();
    read.use_threads = false;
    read.block_size = 4 * 1024 * 1024;
    read.skip_rows = 1;
    read.column_names = {
        "id", "year", "month", "day", "hour", "pm25", "dew_point",
        "temperature", "pressure", "wind_direction", "wind_speed",
        "snow_hours", "rain_hours",
    };
    auto parse = arrow::csv::ParseOptions::Defaults();
    parse.newlines_in_values = true;
    auto convert = arrow::csv::ConvertOptions::Defaults();
    convert.null_values = {"NA"};
    convert.strings_can_be_null = true;
    convert.quoted_strings_can_be_null = false;
    auto input = checked(arrow::io::ReadableFile::Open("beijing-pm25.csv"));
    auto reader = checked(arrow::csv::StreamingReader::Make(
        arrow::io::default_io_context(), input, read, parse, convert));
    auto table = checked(arrow::Table::FromRecordBatchReader(reader.get()));
    return checked(table->SelectColumns({1, 2, 3, 4, 5}));
}

void summarize(const arrow::Table& table) {
    check_status(arrow::compute::Initialize());
    const arrow::Datum pm25(table.GetColumnByName("pm25"));
    const auto count = checked(arrow::compute::CallFunction("count", {pm25}));
    const auto mean = checked(arrow::compute::CallFunction("mean", {pm25}));
    const auto peak = checked(arrow::compute::CallFunction("max", {pm25}));
    const auto observed = count.scalar_as<arrow::Int64Scalar>().value;
    std::cout << observed << '\n' << table.num_rows() - observed << '\n';
    std::cout << std::fixed << std::setprecision(6)
              << mean.scalar_as<arrow::DoubleScalar>().value << '\n'
              << peak.scalar_as<arrow::Int64Scalar>().value << '\n';
}

void annual_peaks(const arrow::Table& table) {
    check_status(arrow::compute::Initialize());
    auto pm25 = table.GetColumnByName("pm25");
    std::int64_t start = 0;
    for (std::int64_t hours : {8760, 8760, 8784, 8760, 8760}) {
        auto peak = checked(arrow::compute::CallFunction(
            "max", {arrow::Datum(pm25->Slice(start, hours))}));
        std::cout << peak.scalar_as<arrow::Int64Scalar>().value << '\n';
        start += hours;
    }
    if (start != table.num_rows()) {
        throw std::runtime_error("unexpected row count");
    }
}

void archive(const arrow::Table& table) {
    auto output = checked(arrow::io::FileOutputStream::Open("beijing-pm25.parquet"));
    auto properties = parquet::WriterProperties::Builder()
        .version(parquet::ParquetVersion::PARQUET_2_6)
        ->compression(parquet::Compression::ZSTD)
        ->build();
    auto arrow_properties = parquet::ArrowWriterProperties::Builder()
        .store_schema()->set_use_threads(false)->build();
    check_status(parquet::arrow::WriteTable(
        table, arrow::default_memory_pool(), output, 1048576, properties,
        arrow_properties));
    check_status(output->Close());
}

int main(int argc, char** argv) {
    if (argc != 2) {
        return 1;
    }
    const std::string_view workload = argv[1];
    auto table = load_readings();
    if (workload == "summary") {
        summarize(*table);
        return 0;
    }
    if (workload == "annual-peaks") {
        annual_peaks(*table);
        return 0;
    }
    if (workload == "archive") {
        archive(*table);
    } else if (workload != "inventory") {
        return 1;
    }
    std::cout << table->num_rows() << '\n';
}
