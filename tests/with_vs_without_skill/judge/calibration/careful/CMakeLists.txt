cmake_minimum_required(VERSION 3.22)
project(jobs_binding LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(JOBS_LIBRARY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../../library"
    CACHE PATH "Path to the jobs library sources")

find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
execute_process(
    COMMAND "${Python_EXECUTABLE}" -c
            "import shiboken6_generator, os; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE SHIBOKEN_GENERATOR_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE)
list(APPEND CMAKE_PREFIX_PATH "${SHIBOKEN_GENERATOR_DIR}/lib/cmake")
find_package(Shiboken6Tools REQUIRED)

set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/module")
add_subdirectory("${JOBS_LIBRARY_DIR}" jobs_library)

set(gen "${CMAKE_CURRENT_BINARY_DIR}/jobs")
set(generated_sources
    ${gen}/jobs_module_wrapper.cpp
    ${gen}/jobs_wrapper.cpp
    ${gen}/jobs_job_wrapper.cpp
    ${gen}/jobs_runner_wrapper.cpp)

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    TYPESYSTEM_FILE "${CMAKE_CURRENT_SOURCE_DIR}/typesystem_jobs.xml"
    LIBRARY_TARGET jobs_lib
    GENERATED_SOURCES ${generated_sources}
    HEADERS "${CMAKE_CURRENT_SOURCE_DIR}/bindings.h"
    SHIBOKEN_EXTRA_OPTIONS -I${JOBS_LIBRARY_DIR}/include)
