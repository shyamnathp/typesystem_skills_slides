cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Put the extension module and the wrapped library side by side, so the
# build directory is the module directory.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")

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

# The unchanged library project. It defines the target jobs_lib.
set(JOBS_LIBRARY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../library")
add_subdirectory("${JOBS_LIBRARY_DIR}" library)

# Names come from a real generator run (see DECISIONS.md). The hidden
# namespace has no wrapper file of its own.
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
    SHIBOKEN_EXTRA_OPTIONS "-I${JOBS_LIBRARY_DIR}/include")

# Rebuild the wrappers when the library header changes.
set_property(SOURCE ${generated_sources} APPEND PROPERTY
             OBJECT_DEPENDS "${JOBS_LIBRARY_DIR}/include/jobs/jobs.h")
