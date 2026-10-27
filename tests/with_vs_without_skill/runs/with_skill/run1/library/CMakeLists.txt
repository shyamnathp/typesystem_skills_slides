cmake_minimum_required(VERSION 3.22)
project(jobs LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Threads REQUIRED)

add_library(jobs_lib SHARED src/jobs.cpp include/jobs/jobs.h)
target_include_directories(jobs_lib PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>)
target_compile_definitions(jobs_lib PRIVATE JOBS_BUILD)
target_link_libraries(jobs_lib PRIVATE Threads::Threads)
