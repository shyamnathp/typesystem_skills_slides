cmake_minimum_required(VERSION 3.22)
project(jobs_bindings LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Build the unmodified library as part of this project; it provides
# the jobs_lib target.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../library
                 ${CMAKE_CURRENT_BINARY_DIR}/library)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
execute_process(
    COMMAND ${Python_EXECUTABLE} -c
    "import site; print(next(p for p in site.getsitepackages() if 'site-packages' in p))"
    OUTPUT_VARIABLE Python_SITELIB
    OUTPUT_STRIP_TRAILING_WHITESPACE)
list(APPEND CMAKE_PREFIX_PATH "${Python_SITELIB}/shiboken6_generator/lib/cmake")
find_package(Shiboken6Tools REQUIRED)

set(bindings_library jobs)
set(generated_dir ${CMAKE_CURRENT_BINARY_DIR}/${bindings_library})
set(generated_sources
    ${generated_dir}/jobs_module_wrapper.cpp
    ${generated_dir}/jobs_job_wrapper.cpp
    ${generated_dir}/jobs_runner_wrapper.cpp)

# The module and the library land in the same directory; the module
# finds libjobs_lib next to itself through @loader_path / $ORIGIN.
set(module_dir ${CMAKE_BINARY_DIR}/module)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${module_dir})
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${module_dir})
if(APPLE)
    set(CMAKE_BUILD_RPATH "@loader_path")
else()
    set(CMAKE_BUILD_RPATH "$ORIGIN")
endif()

# The library sets its output directory before this point is reached,
# so set it on the target explicitly.
set_target_properties(jobs_lib PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY ${module_dir}
    RUNTIME_OUTPUT_DIRECTORY ${module_dir})

shiboken_generator_create_binding(
    EXTENSION_TARGET ${bindings_library}
    GENERATED_SOURCES ${generated_sources}
    HEADERS ${CMAKE_CURRENT_SOURCE_DIR}/bindings.h
    TYPESYSTEM_FILE ${CMAKE_CURRENT_SOURCE_DIR}/bindings.xml
    LIBRARY_TARGET jobs_lib
    # libshiboken in the venv is an abi3 (limited API) build.
    FORCE_LIMITED_API
    SHIBOKEN_EXTRA_OPTIONS
        -I${CMAKE_CURRENT_SOURCE_DIR}/../library/include)

# Regenerate when the glue code changes.
list(GET generated_sources 0 first_generated_source)
add_custom_command(OUTPUT ${first_generated_source} APPEND
    DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/glue/jobs.cpp)
