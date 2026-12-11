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

if(BUILD_TESTING)
    add_test(NAME crawler.extraction_benchmark COMMAND "${Python3_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/smoke_test.py" "$<TARGET_FILE:hfs-extract-benchmark>")
    set_tests_properties(crawler.extraction_benchmark PROPERTIES TIMEOUT 30)
endif()
