cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)

# Make the installed Shiboken6Tools package visible.
execute_process(
    COMMAND "${Python_EXECUTABLE}" -c
            "import os, shiboken6_generator; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE SHIBOKEN_GENERATOR_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH "${SHIBOKEN_GENERATOR_DIR}/lib/cmake")
find_package(Shiboken6Tools REQUIRED)

# Put the wrapped library and the extension module in one directory, so
# that the module finds the library at run time.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/module")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/module")
set(CMAKE_BUILD_RPATH_USE_ORIGIN ON)
if(APPLE)
    set(CMAKE_BUILD_RPATH "@loader_path")
else()
    set(CMAKE_BUILD_RPATH "$ORIGIN")
endif()

# The library sources stay untouched; build them as a subproject.
set(JOBS_LIBRARY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../library")
add_subdirectory("${JOBS_LIBRARY_DIR}" "${CMAKE_BINARY_DIR}/library")

# One wrapper file per wrapped class plus the module file. The list was
# taken from a real generator run (see DECISIONS.md, verification).
set(gen "${CMAKE_CURRENT_BINARY_DIR}/jobs")
set(generated_sources
    ${gen}/jobs_module_wrapper.cpp
    ${gen}/jobs_job_wrapper.cpp
    ${gen}/jobs_runner_wrapper.cpp)

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    TYPESYSTEM_FILE "${CMAKE_CURRENT_SOURCE_DIR}/typesystem_jobs.xml"
    LIBRARY_TARGET jobs_lib
    GENERATED_SOURCES ${generated_sources}
    HEADERS "${CMAKE_CURRENT_SOURCE_DIR}/bindings.h"
    SHIBOKEN_EXTRA_OPTIONS
        "-I${JOBS_LIBRARY_DIR}/include"
        --language-level=c++17)
