cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Put the extension module and the wrapped shared library in one
# directory, so adding it to sys.path is enough to import the module.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")

find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)

# Make the Shiboken6Tools package from the shiboken6_generator wheel
# visible to find_package().
execute_process(
    COMMAND "${Python_EXECUTABLE}" -c
            "import os, shiboken6_generator; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE SHIBOKEN_GENERATOR_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH "${SHIBOKEN_GENERATOR_DIR}/lib/cmake")
find_package(Shiboken6Tools REQUIRED)

# The wrapped library, built from its unmodified sources.
set(JOBS_LIBRARY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../library")
add_subdirectory("${JOBS_LIBRARY_DIR}" "${CMAKE_BINARY_DIR}/library")

# One wrapper file per wrapped class plus the module file. The jobs
# namespace is hidden (visible="no"), so it has no wrapper file.
# The list comes from a real generator run; redo it when the
# typesystem adds or removes a type.
set(gen_dir "${CMAKE_CURRENT_BINARY_DIR}/jobs")
set(generated_sources
    "${gen_dir}/jobs_module_wrapper.cpp"
    "${gen_dir}/jobs_job_wrapper.cpp"
    "${gen_dir}/jobs_runner_wrapper.cpp")

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    TYPESYSTEM_FILE "${CMAKE_CURRENT_SOURCE_DIR}/bindings.xml"
    LIBRARY_TARGET jobs_lib
    GENERATED_SOURCES ${generated_sources}
    HEADERS "${CMAKE_CURRENT_SOURCE_DIR}/bindings.h"
    SHIBOKEN_EXTRA_OPTIONS
        "-I${JOBS_LIBRARY_DIR}/include"
        --language-level=c++17)
