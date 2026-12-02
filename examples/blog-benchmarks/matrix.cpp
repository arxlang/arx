#include <cstdint>
#include <fstream>
#include <iostream>
#include <vector>

int main() {
    constexpr std::int64_t size = 192;
    std::int64_t seed = 0;
    if (!(std::ifstream("seed.txt") >> seed)) {
        return 1;
    }

    std::vector<double> left;
    std::vector<double> right;
    for (std::int64_t index = 0; index < size * size; ++index) {
        left.push_back(static_cast<double>((index + seed) % 31) - 15.0);
        right.push_back(static_cast<double>((index * 3 + seed) % 29) - 14.0);
    }

    double checksum = 0.0;
    for (std::int64_t row = 0; row < size; ++row) {
        const auto left_start = row * size;
        for (std::int64_t column = 0; column < size; ++column) {
            const auto right_start = column * size;
            double value = 0.0;
            for (std::int64_t inner = 0; inner < size; ++inner) {
                value += left[left_start + inner] * right[right_start + inner];
            }
            checksum += value;
        }
    }
    std::cout << static_cast<std::int64_t>(checksum) << '\n';
}
