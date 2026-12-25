cmake_minimum_required(VERSION 3.20)
project(prism_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

if(MSVC)
    # Strip default /W3, /EH*, and /GR* so per-target flags never trigger D9025 overrides.
    string(REGEX REPLACE "/W[0-4]" "" CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS}")
    string(REGEX REPLACE "/EH[a-zA-Z-]+" "" CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS}")
    string(REGEX REPLACE "/GR-?" "" CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS}")
    set(PRISM_NATIVE_COMMON_FLAGS
        /fp:precise
        /W4 /WX /utf-8
        /EHs-c- /GR-
    )
    set(PRISM_NATIVE_LIB_DEFS _HAS_EXCEPTIONS=0)
    set(PRISM_NATIVE_TEST_FLAGS /fp:precise /W4 /WX /utf-8 /EHsc)
    set(PRISM_NATIVE_OOM_TEST_FLAGS /fp:precise /W4 /WX /utf-8 /EHs-c- /GR-)
    set(PRISM_NATIVE_UNDEBUG_FLAG /UNDEBUG)
else()
    set(PRISM_NATIVE_COMMON_FLAGS
        -ffp-contract=off
        -Wall -Wextra -Wpedantic -Werror
        -fno-exceptions -fno-rtti
        -fvisibility=hidden
        -nostdinc++
    )
    set(PRISM_NATIVE_LIB_DEFS "")
    set(PRISM_NATIVE_TEST_FLAGS -ffp-contract=off -Wall -Wextra -Wpedantic -Werror)
    set(PRISM_NATIVE_OOM_TEST_FLAGS -ffp-contract=off -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)
    set(PRISM_NATIVE_UNDEBUG_FLAG -UNDEBUG)
endif()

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
target_compile_definitions(prism_native PRIVATE ${PRISM_DEFS} ${PRISM_NATIVE_LIB_DEFS})
get_directory_property(_prism_dir_copts COMPILE_OPTIONS)
get_directory_property(_prism_dir_lopts LINK_OPTIONS)
string(TOLOWER "${CMAKE_CXX_FLAGS} ${CMAKE_SHARED_LINKER_FLAGS} ${_prism_dir_copts} ${_prism_dir_lopts}" _prism_base_san_flags)
set(_prism_has_san_base OFF)
if(_prism_base_san_flags MATCHES "-fsanitize=")
    set(_prism_has_san_base ON)
endif()

set(_prism_libc_only_lopts "")
set(_prism_libc_only_libs "")
if(NOT MSVC)
    if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        list(APPEND _prism_libc_only_lopts -nostdlib++)
        if(NOT APPLE AND NOT WIN32)
            list(APPEND _prism_libc_only_lopts -static-libgcc -Wl,-z,defs -Wl,--as-needed -Wl,--exclude-libs,ALL)
        endif()
    elseif(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        if(CMAKE_CXX_COMPILER_VERSION VERSION_GREATER_EQUAL "13.0")
            list(APPEND _prism_libc_only_lopts -nostdlib++)
        else()
            list(APPEND _prism_libc_only_lopts -nodefaultlibs)
            list(APPEND _prism_libc_only_libs c gcc)
        endif()
        if(NOT APPLE AND NOT WIN32)
            list(APPEND _prism_libc_only_lopts -static-libgcc -Wl,-z,defs -Wl,--as-needed -Wl,--exclude-libs,ALL)
        endif()
    elseif(NOT APPLE AND NOT WIN32)
        list(APPEND _prism_libc_only_lopts -Wl,-z,defs)
    endif()
endif()

if(NOT APPLE AND NOT WIN32)
    target_link_libraries(prism_native PRIVATE m)
endif()

if(CMAKE_CONFIGURATION_TYPES)
    foreach(_prism_cfg IN LISTS CMAKE_CONFIGURATION_TYPES)
        string(TOUPPER "${_prism_cfg}" _prism_cfg_upper)
        string(TOLOWER "${CMAKE_CXX_FLAGS_${_prism_cfg_upper}} ${CMAKE_SHARED_LINKER_FLAGS_${_prism_cfg_upper}}" _prism_cfg_san_flags)
        if(NOT _prism_has_san_base AND NOT _prism_cfg_san_flags MATCHES "-fsanitize=")
            foreach(_opt IN LISTS _prism_libc_only_lopts)
                target_link_options(prism_native PRIVATE "$<$<CONFIG:${_prism_cfg}>:${_opt}>")
            endforeach()
            foreach(_lib IN LISTS _prism_libc_only_libs)
                target_link_libraries(prism_native PRIVATE "$<$<CONFIG:${_prism_cfg}>:${_lib}>")
            endforeach()
        endif()
    endforeach()
else()
    string(TOUPPER "${CMAKE_BUILD_TYPE}" _prism_cfg_upper)
    string(TOLOWER "${CMAKE_CXX_FLAGS_${_prism_cfg_upper}} ${CMAKE_SHARED_LINKER_FLAGS_${_prism_cfg_upper}}" _prism_cfg_san_flags)
    if(NOT _prism_has_san_base AND NOT _prism_cfg_san_flags MATCHES "-fsanitize=")
        if(_prism_libc_only_lopts)
            target_link_options(prism_native PRIVATE ${_prism_libc_only_lopts})
        endif()
        if(_prism_libc_only_libs)
            target_link_libraries(prism_native PRIVATE ${_prism_libc_only_libs})
        endif()
    endif()
endif()

if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_native_abi.cpp)
    enable_testing()
    add_executable(test_native_abi tests/test_native_abi.cpp)
    target_include_directories(test_native_abi PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_native_abi PRIVATE ${PRISM_NATIVE_TEST_FLAGS})
    target_link_libraries(test_native_abi PRIVATE prism_native)
    add_test(NAME test_native_abi COMMAND test_native_abi)
endif()

if((PRISM_ENABLE_STAGE3 OR PRISM_ENABLE_STAGE4) AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_ast_tape.cpp)
    add_executable(test_ast_tape tests/test_ast_tape.cpp)
    target_include_directories(test_ast_tape PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/common
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_ast_tape PRIVATE ${PRISM_NATIVE_UNDEBUG_FLAG} ${PRISM_NATIVE_TEST_FLAGS})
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
    target_compile_options(test_stage4_py PRIVATE ${PRISM_NATIVE_UNDEBUG_FLAG} ${PRISM_NATIVE_TEST_FLAGS})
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
    target_compile_definitions(test_ast_tape_oom PRIVATE PRISM_TEST_OOM_HOOK=1 ${PRISM_NATIVE_LIB_DEFS})
    target_compile_options(test_ast_tape_oom PRIVATE ${PRISM_NATIVE_UNDEBUG_FLAG} ${PRISM_NATIVE_OOM_TEST_FLAGS})
    if(NOT APPLE AND NOT WIN32)
        target_link_libraries(test_ast_tape_oom PRIVATE m)
    endif()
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
        ${PRISM_NATIVE_LIB_DEFS}
    )
    target_compile_options(test_batch_cabi_oom PRIVATE ${PRISM_NATIVE_UNDEBUG_FLAG} ${PRISM_NATIVE_OOM_TEST_FLAGS})
    if(NOT APPLE AND NOT WIN32)
        target_link_libraries(test_batch_cabi_oom PRIVATE m)
    endif()
    add_test(NAME test_batch_cabi_oom COMMAND test_batch_cabi_oom)
endif()
