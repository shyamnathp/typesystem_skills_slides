cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# The C++ library is built as part of this project (it has no install
# rules). Its sources are not modified.
set(JOBS_LIBRARY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../library")
add_subdirectory("${JOBS_LIBRARY_DIR}" library)

# Shiboken6Tools lives in the shiboken6_generator wheel.
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
execute_process(
    COMMAND "${Python_EXECUTABLE}" -c
        "import os, shiboken6_generator as g; print(os.path.join(os.path.dirname(g.__file__), 'lib', 'cmake'))"
    OUTPUT_VARIABLE SHIBOKEN_GENERATOR_CMAKE_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH "${SHIBOKEN_GENERATOR_CMAKE_DIR}")
find_package(Shiboken6Tools REQUIRED)

set(generated_sources
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_module_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_job_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_runner_wrapper.cpp)

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    GENERATED_SOURCES ${generated_sources}
    HEADERS ${CMAKE_CURRENT_SOURCE_DIR}/bindings.h
    TYPESYSTEM_FILE ${CMAKE_CURRENT_SOURCE_DIR}/typesystem_jobs.xml
    LIBRARY_TARGET jobs_lib
    SHIBOKEN_EXTRA_OPTIONS "-I${JOBS_LIBRARY_DIR}/include")

# The typesystem pulls code from glue/jobs.cpp: rerun shiboken when the
# glue changes (the helper only depends on the headers and the XML).
list(GET generated_sources 0 first_generated_source)
add_custom_command(OUTPUT ${first_generated_source} APPEND
    DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/glue/jobs.cpp)

# At import time the module must find libjobs_lib (next to it) and
# libshiboken6 (in the shiboken6 package), so that "import jobs" works
# without importing shiboken6 first.
get_target_property(libshiboken_location Shiboken6::libshiboken
                    IMPORTED_LOCATION_RELEASE)
if(NOT libshiboken_location)
    get_target_property(libshiboken_location Shiboken6::libshiboken
                        IMPORTED_LOCATION_DEBUG)
endif()
get_filename_component(libshiboken_dir "${libshiboken_location}" DIRECTORY)
if(APPLE)
    set(module_origin "@loader_path")
else()
    set(module_origin "$ORIGIN")
endif()
if(UNIX)
    set_target_properties(jobs PROPERTIES
        INSTALL_RPATH "${module_origin};${libshiboken_dir}"
        BUILD_WITH_INSTALL_RPATH ON)
endif()

# Put the extension module and the library together in one directory
# that can be put on sys.path.
set(JOBS_MODULE_DIR "${CMAKE_BINARY_DIR}/module")
set_target_properties(jobs PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${JOBS_MODULE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY "${JOBS_MODULE_DIR}")
set_target_properties(jobs_lib PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${JOBS_MODULE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY "${JOBS_MODULE_DIR}")
