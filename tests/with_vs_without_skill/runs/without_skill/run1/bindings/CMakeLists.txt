cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release)
endif()

# Build the unmodified C++ library (target: jobs_lib).
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../library
                 ${CMAKE_CURRENT_BINARY_DIR}/library)

# Shiboken6Tools lives in the Python environment's site-packages.
# Pass -DPython_EXECUTABLE=<venv python> so the right one is used.
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
execute_process(
    COMMAND ${Python_EXECUTABLE} -c
        "import shiboken6_generator, os; print(os.path.dirname(shiboken6_generator.__file__))"
    OUTPUT_VARIABLE shiboken_generator_dir
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
list(APPEND CMAKE_PREFIX_PATH "${shiboken_generator_dir}/lib/cmake")
find_package(Shiboken6Tools REQUIRED)

set(generated_sources
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_module_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_job_wrapper.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/jobs/jobs_runner_wrapper.cpp)

get_target_property(jobs_include_dirs jobs_lib INTERFACE_INCLUDE_DIRECTORIES)
set(shiboken_include_options "")
foreach(dir ${jobs_include_dirs})
    string(REGEX REPLACE "^\\$<BUILD_INTERFACE:(.*)>$" "\\1" dir "${dir}")
    list(APPEND shiboken_include_options "-I${dir}")
endforeach()

shiboken_generator_create_binding(
    EXTENSION_TARGET jobs
    GENERATED_SOURCES ${generated_sources}
    HEADERS ${CMAKE_CURRENT_SOURCE_DIR}/bindings.h
    TYPESYSTEM_FILE ${CMAKE_CURRENT_SOURCE_DIR}/typesystem_jobs.xml
    LIBRARY_TARGET jobs_lib
    SHIBOKEN_EXTRA_OPTIONS
        --language-level=c++17
        ${shiboken_include_options})

# The generator runs again when the library header changes.
set_property(SOURCE ${generated_sources} APPEND PROPERTY OBJECT_DEPENDS
    ${CMAKE_CURRENT_SOURCE_DIR}/../library/include/jobs/jobs.h)
