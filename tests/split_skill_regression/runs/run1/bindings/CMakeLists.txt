cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Put the C++ library and the extension next to each other so the
# test can import the module from one directory.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/out)
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/out)

add_subdirectory(../library ${CMAKE_BINARY_DIR}/library)

find_package(Shiboken6Tools REQUIRED)

set(jobs_library_include_dir ${CMAKE_CURRENT_SOURCE_DIR}/../library/include)

# Taken from the files the generator wrote; redo when types change.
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
    SHIBOKEN_EXTRA_OPTIONS -I${jobs_library_include_dir} --language-level=c++17)
