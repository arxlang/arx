#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string_view>
#include <utility>
#include <vector>

#include <arrow/api.h>
#include <arrow/compute/api.h>
#include <arrow/compute/initialize.h>
#include <parquet/arrow/reader.h>

using arrow::Datum;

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

std::shared_ptr<arrow::ChunkedArray> read_values() {
    parquet::ArrowReaderProperties properties(false);
    properties.set_pre_buffer(false);
    parquet::arrow::FileReaderBuilder builder;
    builder.properties(properties);
    check_status(builder.OpenFile("samples.parquet"));
    auto reader = checked(builder.Build());
    auto table = checked(reader->ReadTable(std::vector<int>{0}));
    return table->GetColumnByName("value");
}

double sum(const Datum& values) {
    auto result = checked(arrow::compute::CallFunction("sum", {values}));
    return result.scalar_as<arrow::DoubleScalar>().value;
}

int main(int argc, char** argv) {
    if (argc != 2) {
        return 1;
    }
    check_status(arrow::compute::Initialize());
    const std::string_view mode = argv[1];
    double checksum = 0.0;

    if (mode == "dataframe") {
        auto values = read_values();
        for (int offset = 0; offset < 32; ++offset) {
            auto scaled = checked(arrow::compute::CallFunction(
                "multiply_checked", {values, Datum(2.0)}));
            auto calibrated = checked(arrow::compute::CallFunction(
                "add_checked", {scaled, Datum(static_cast<double>(offset))}));
            checksum += sum(calibrated);
        }
    } else if (mode == "parquet") {
        for (int scan = 0; scan < 8; ++scan) {
            checksum += sum(read_values());
        }
    } else {
        return 1;
    }
    std::cout << static_cast<std::int64_t>(checksum * 8) << '\n';
}
