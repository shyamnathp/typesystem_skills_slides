cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Put the extension and libjobs_lib next to each other so that the test
# finds both through sys.path and the loader's rpath.
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/out)
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/out)

add_subdirectory(../library ${CMAKE_BINARY_DIR}/library)

find_package(Python COMPONENTS Interpreter REQUIRED)
execute_process(
    COMMAND ${Python_EXECUTABLE} -c
            "import os, shiboken6_generator; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE shiboken_generator_dir
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH ${shiboken_generator_dir}/lib/cmake)
find_package(Shiboken6Tools REQUIRED)

# Taken from a real generator run, see verification step 4.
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
    SHIBOKEN_EXTRA_OPTIONS -I${CMAKE_CURRENT_SOURCE_DIR}/../library/include)

set_target_properties(jobs PROPERTIES
    BUILD_RPATH "$<IF:$<PLATFORM_ID:Darwin>,@loader_path,$ORIGIN>")
