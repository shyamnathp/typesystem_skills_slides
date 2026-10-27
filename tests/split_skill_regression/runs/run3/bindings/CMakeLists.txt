cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Put the extension and libjobs_lib next to each other so the test can
# import from one directory.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/module)
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/module)

add_subdirectory(../library library)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)

# Shiboken6Tools ships inside the shiboken6_generator wheel of the
# selected Python.
execute_process(
    COMMAND ${Python_EXECUTABLE} -c
        "import os, shiboken6_generator; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE shiboken_generator_dir
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH ${shiboken_generator_dir}/lib/cmake)
find_package(Shiboken6Tools REQUIRED)

# Copied from a real generator run; redo it when a type is added or
# removed. The hidden namespace still prefixes the file names.
set(generated_sources
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_module_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_job_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_runner_wrapper.cpp)

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    TYPESYSTEM_FILE ${CMAKE_CURRENT_SOURCE_DIR}/typesystem_jobs.xml
    LIBRARY_TARGET jobs_lib
    GENERATED_SOURCES ${generated_sources}
    HEADERS ${CMAKE_CURRENT_SOURCE_DIR}/bindings.h
    SHIBOKEN_EXTRA_OPTIONS
        -I${CMAKE_CURRENT_SOURCE_DIR}/../library/include)
