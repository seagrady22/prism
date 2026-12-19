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

if((PRISM_ENABLE_STAGE3 OR PRISM_ENABLE_STAGE4) AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_ast_tape.cpp)
    add_executable(test_ast_tape tests/test_ast_tape.cpp)
    target_include_directories(test_ast_tape PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_ast_tape PRIVATE -UNDEBUG -ffp-contract=off -Wall -Wextra -Wpedantic -Werror)
    target_link_libraries(test_ast_tape PRIVATE prism_native)
    add_test(NAME test_ast_tape COMMAND test_ast_tape)
endif()

if(PRISM_ENABLE_STAGE4 AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_stage4_py.cpp)
    find_package(Threads REQUIRED)
    add_executable(test_stage4_py tests/test_stage4_py.cpp)
    target_include_directories(test_stage4_py PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_stage4_py PRIVATE -UNDEBUG -ffp-contract=off -Wall -Wextra -Wpedantic -Werror)
    target_link_libraries(test_stage4_py PRIVATE prism_native Threads::Threads)
    add_test(NAME test_stage4_py COMMAND test_stage4_py)
endif()

if((PRISM_ENABLE_STAGE3 OR PRISM_ENABLE_STAGE4) AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_ast_tape_oom.cpp)
    add_executable(test_ast_tape_oom tests/test_ast_tape_oom.cpp)
    target_include_directories(test_ast_tape_oom PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/kernels
    )
    target_compile_definitions(test_ast_tape_oom PRIVATE PRISM_TEST_OOM_HOOK=1)
    target_compile_options(test_ast_tape_oom PRIVATE -ffp-contract=off -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)
    add_test(NAME test_ast_tape_oom COMMAND test_ast_tape_oom)
endif()

if(PRISM_ENABLE_STAGE4 AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_batch_cabi_oom.cpp)
    add_executable(test_batch_cabi_oom src/prism_ast.cpp tests/test_batch_cabi_oom.cpp)
    target_include_directories(test_batch_cabi_oom PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/kernels
    )
    target_compile_definitions(test_batch_cabi_oom PRIVATE
        PRISM_BUILD_WITH_STAGE3=1
        PRISM_BUILD_WITH_STAGE4=1
        PRISM_TEST_OOM_HOOK=1
    )
    target_compile_options(test_batch_cabi_oom PRIVATE -UNDEBUG -ffp-contract=off -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)
    add_test(NAME test_batch_cabi_oom COMMAND test_batch_cabi_oom)
endif()
