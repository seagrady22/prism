cmake_minimum_required(VERSION 3.20)
project(prism_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

set(PRISM_NATIVE_COMMON_FLAGS
    -Wall -Wextra -Wpedantic -Werror
    -fno-exceptions -fno-rtti
    -fvisibility=hidden
)

option(PRISM_ENABLE_KERNELS "Build Stage 2 leaf kernels into libprism_native" OFF)

set(PRISM_SOURCES src/prism_abi.cpp)
set(PRISM_DEFS "")
if(PRISM_ENABLE_KERNELS)
    list(APPEND PRISM_SOURCES src/prism_kernels.cpp)
    list(APPEND PRISM_DEFS PRISM_BUILD_WITH_KERNELS=1)
endif()

add_library(prism_native SHARED ${PRISM_SOURCES})
target_include_directories(prism_native PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/common
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_CURRENT_SOURCE_DIR}/kernels
)
target_compile_options(prism_native PRIVATE ${PRISM_NATIVE_COMMON_FLAGS})
target_compile_definitions(prism_native PRIVATE ${PRISM_DEFS})
if(NOT APPLE AND NOT WIN32)
    target_link_libraries(prism_native PRIVATE m)
endif()

if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_native_abi.cpp)
    add_executable(test_native_abi tests/test_native_abi.cpp)
    target_include_directories(test_native_abi PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_native_abi PRIVATE -Wall -Wextra -Werror)
    target_link_libraries(test_native_abi PRIVATE prism_native)
endif()
