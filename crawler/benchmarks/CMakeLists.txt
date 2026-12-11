add_executable(hfs-extract-benchmark extraction.cpp)
target_link_libraries(hfs-extract-benchmark PRIVATE crawler_core nlohmann_json::nlohmann_json)
target_compile_options(hfs-extract-benchmark PRIVATE
    -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow)
target_compile_definitions(hfs-extract-benchmark PRIVATE
    HFS_BENCHMARK_BUILD_TYPE="$<CONFIG>"
    HFS_BENCHMARK_PLATFORM="${CMAKE_SYSTEM_NAME}/${CMAKE_SYSTEM_PROCESSOR}"
    HFS_BENCHMARK_COMPILER="${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}")
if(WIN32)
    # Only the benchmark needs process-memory statistics.
    target_link_libraries(hfs-extract-benchmark PRIVATE psapi)
endif()
