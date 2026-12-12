find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)

# Keep the Python component runnable on its own and in the existing CI suite.
add_test(NAME retrieval.fusion
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_fusion.py -v)
set_tests_properties(retrieval.fusion PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)

add_test(NAME retrieval.store
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_store.py -v)
set_tests_properties(retrieval.store PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)

add_test(NAME retrieval.ingest
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_ingest.py -v)
set_tests_properties(retrieval.ingest PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 30)

add_test(NAME retrieval.keyword
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_keyword.py -v)
set_tests_properties(retrieval.keyword PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 30)

add_test(NAME retrieval.chunking
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_chunking.py -v)
set_tests_properties(retrieval.chunking PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)

add_test(NAME retrieval.e5_files
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_e5_files.py -v)
set_tests_properties(retrieval.e5_files PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)

add_test(NAME retrieval.vectors
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_vectors.py -v)
set_tests_properties(retrieval.vectors PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)

add_test(NAME retrieval.semantic
    COMMAND "${Python3_EXECUTABLE}" -B -m unittest discover
        -s retrieval/tests -p test_semantic.py -v)
set_tests_properties(retrieval.semantic PROPERTIES
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    TIMEOUT 20)
