#include "MinaCalc.h"
#include <algorithm>
#include <cstddef>

extern "C" int maniahub_mina_version() {
    return GetCalcVersion();
}

extern "C" int maniahub_mina_ssr(const NoteInfo* rows, std::size_t count,
                                 float rate, float goal, float* ratings) {
    try {
        thread_local Calc calc;
        const auto result = MinaSDCalc(std::vector<NoteInfo>(rows, rows + count), rate, goal, &calc);
        if (result.size() != NUM_Skillset)
            return 1;
        std::copy(result.begin(), result.end(), ratings);
        return 0;
    } catch (...) {
        return 1;
    }
}
