cmake_minimum_required(VERSION 3.20)
project(prism_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

set(PRISM_NATIVE_COMMON_FLAGS
    -ffp-contract=off
    -Wall -Wextra -Wpedantic -Werror
    -fno-exceptions -fno-rtti
    -fvisibility=hidden
)

option(PRISM_ENABLE_KERNELS "Build Stage 2 leaf kernels into libprism_native" OFF)
option(PRISM_ENABLE_STAGE3 "Build Stage 3 AST tape IR / defects / skeleton / seam kernels" OFF)
option(PRISM_ENABLE_STAGE4 "Build Stage 4 libc-only C++20 Python lexer/parser into libprism_native" OFF)

set(PRISM_SOURCES src/prism_abi.cpp)
set(PRISM_DEFS "")
if(PRISM_ENABLE_KERNELS)
    list(APPEND PRISM_SOURCES src/prism_kernels.cpp)
    list(APPEND PRISM_DEFS PRISM_BUILD_WITH_KERNELS=1)
endif()
if(PRISM_ENABLE_STAGE3 OR PRISM_ENABLE_STAGE4)
    list(APPEND PRISM_SOURCES src/prism_ast.cpp)
    list(APPEND PRISM_DEFS PRISM_BUILD_WITH_STAGE3=1)
endif()
if(PRISM_ENABLE_STAGE4)
    list(APPEND PRISM_DEFS PRISM_BUILD_WITH_STAGE4=1)
endif()

add_library(prism_native SHARED ${PRISM_SOURCES})
target_include_directories(prism_native
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/kernels
)
target_compile_options(prism_native PRIVATE ${PRISM_NATIVE_COMMON_FLAGS})
target_compile_definitions(prism_native PRIVATE ${PRISM_DEFS})
get_directory_property(_prism_dir_copts COMPILE_OPTIONS)
get_directory_property(_prism_dir_lopts LINK_OPTIONS)
string(TOLOWER "${CMAKE_CXX_FLAGS} ${CMAKE_SHARED_LINKER_FLAGS} ${_prism_dir_copts} ${_prism_dir_lopts}" _prism_base_san_flags)
set(_prism_has_san_base OFF)
if(_prism_base_san_flags MATCHES "-fsanitize=")
    set(_prism_has_san_base ON)
endif()

if(CMAKE_CONFIGURATION_TYPES)
    foreach(_prism_cfg IN LISTS CMAKE_CONFIGURATION_TYPES)
        string(TOUPPER "${_prism_cfg}" _prism_cfg_upper)
        string(TOLOWER "${CMAKE_CXX_FLAGS_${_prism_cfg_upper}} ${CMAKE_SHARED_LINKER_FLAGS_${_prism_cfg_upper}}" _prism_cfg_san_flags)
        if(NOT _prism_has_san_base AND NOT _prism_cfg_san_flags MATCHES "-fsanitize=")
            if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
                target_link_options(prism_native PRIVATE "$<$<CONFIG:${_prism_cfg}>:-nostdlib++>")
            endif()
            if(NOT APPLE AND NOT WIN32)
                target_link_options(prism_native PRIVATE "$<$<CONFIG:${_prism_cfg}>:-Wl,-z,defs>")
            endif()
        endif()
    endforeach()
else()
    string(TOUPPER "${CMAKE_BUILD_TYPE}" _prism_cfg_upper)
    string(TOLOWER "${CMAKE_CXX_FLAGS_${_prism_cfg_upper}} ${CMAKE_SHARED_LINKER_FLAGS_${_prism_cfg_upper}}" _prism_cfg_san_flags)
    if(NOT _prism_has_san_base AND NOT _prism_cfg_san_flags MATCHES "-fsanitize=")
        if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
            target_link_options(prism_native PRIVATE -nostdlib++)
        endif()
        if(NOT APPLE AND NOT WIN32)
            target_link_options(prism_native PRIVATE -Wl,-z,defs)
        endif()
    endif()
endif()
if(NOT APPLE AND NOT WIN32)
    set_target_properties(prism_native PROPERTIES SOVERSION 1)
    target_link_libraries(prism_native PRIVATE m)
endif()

if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_native_abi.cpp)
    enable_testing()
    add_executable(test_native_abi tests/test_native_abi.cpp)
    target_include_directories(test_native_abi PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_native_abi PRIVATE -ffp-contract=off -Wall -Wextra -Wpedantic -Werror)
    target_link_libraries(test_native_abi PRIVATE prism_native)
    add_test(NAME test_native_abi COMMAND test_native_abi)
endif()
