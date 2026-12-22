#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BUILD="$ROOT/build"
mkdir -p "$BUILD"/{release/obj,asan,tsan,wasm}

if [ -z "${CXX:-}" ]; then
  if command -v clang++ >/dev/null 2>&1; then
    CXX="clang++"
  elif command -v g++ >/dev/null 2>&1; then
    CXX="g++"
  else
    echo "ERROR: neither clang++ nor g++ found in PATH (set CXX=...)" >&2
    exit 1
  fi
fi
WASM_CXX="${WASM_CXX:-/opt/homebrew/opt/emscripten/libexec/llvm/bin/clang++}"
WASM_LD="${WASM_LD:-/opt/homebrew/opt/emscripten/libexec/llvm/bin/wasm-ld}"
REQUIRE_WASM="${PRISM_REQUIRE_WASM:-0}"
RELEASE_ONLY="${PRISM_RELEASE_ONLY:-0}"

KERNEL_MODE="${PRISM_BUILD_KERNELS:-0}"
STAGE3_MODE="${PRISM_BUILD_STAGE3:-0}"
STAGE4_MODE="${PRISM_BUILD_STAGE4:-0}"
SRCS=("$ROOT/src/prism_abi.cpp")
DEFS=()
if [ "$KERNEL_MODE" = "1" ]; then
  if [ ! -f "$ROOT/src/prism_kernels.cpp" ]; then
    echo "ERROR: PRISM_BUILD_KERNELS=1 but $ROOT/src/prism_kernels.cpp is missing" >&2
    exit 1
  fi
  SRCS+=("$ROOT/src/prism_kernels.cpp")
  DEFS+=("-DPRISM_BUILD_WITH_KERNELS=1")
fi
if [ "$STAGE3_MODE" = "1" ] || [ "$STAGE4_MODE" = "1" ]; then
  if [ ! -f "$ROOT/src/prism_ast.cpp" ]; then
    echo "ERROR: PRISM_BUILD_STAGE3/4=1 but $ROOT/src/prism_ast.cpp is missing" >&2
    exit 1
  fi
  SRCS+=("$ROOT/src/prism_ast.cpp")
  DEFS+=("-DPRISM_BUILD_WITH_STAGE3=1")
fi
if [ "$STAGE4_MODE" = "1" ]; then
  DEFS+=("-DPRISM_BUILD_WITH_STAGE4=1")
fi

INCS=("-I$ROOT/common" "-I$ROOT/include" "-I$ROOT/kernels")
COMMON_FLAGS=(-std=c++20 -O3 -ffp-contract=off -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti -fvisibility=hidden -fPIC)

IS_CLANG=0
if ! CXX_VER="$("$CXX" --version 2>&1)"; then
  echo "ERROR: failed to execute CXX ($CXX --version): $CXX_VER" >&2
  exit 1
fi
case "$CXX_VER" in
  *[Cc][Ll][Aa][Nn][Gg]*)
    IS_CLANG=1
    ;;
esac

UNAME_S="$(uname -s)"
PLATFORM_FLAGS=()
TEST_THREAD_FLAGS=()
if [ "$UNAME_S" = "Darwin" ]; then
  EXT="dylib"
  MACOS_MIN="${MACOSX_DEPLOYMENT_TARGET:-11.0}"
  PLATFORM_FLAGS=("-mmacosx-version-min=${MACOS_MIN}")
  SHARED_FLAGS=(-dynamiclib -install_name "@rpath/libprism_native.dylib")
  RELEASE_LINK_FLAGS=()
  MATH_LIBS=()
else
  EXT="so"
  SHARED_FLAGS=(-shared)
  RELEASE_LINK_FLAGS=(-Wl,-z,defs -Wl,--as-needed -Wl,--exclude-libs,ALL -Wl,-soname,libprism_native.so)
  MATH_LIBS=(-lm)
  TEST_THREAD_FLAGS=(-pthread)
fi

derive_c_linker() {
  if [ -n "${CC:-}" ]; then
    if command -v "$CC" >/dev/null 2>&1; then
      printf '%s\n' "$CC"
      return 0
    fi
    echo "ERROR: CC ($CC) not found in PATH" >&2
    return 1
  fi
  local dir base cbase cand
  dir="$(dirname "$CXX")"
  base="$(basename "$CXX")"
  case "$base" in
    *g++*)     cbase="${base//g++/gcc}" ;;
    *clang++*) cbase="${base//clang++/clang}" ;;
    *c++*)     cbase="${base//c++/cc}" ;;
    *)         return 1 ;;
  esac
  if [ "$dir" = "." ] && [[ "$CXX" != */* ]]; then
    cand="$cbase"
  else
    cand="$dir/$cbase"
  fi
  if command -v "$cand" >/dev/null 2>&1; then
    printf '%s\n' "$cand"
    return 0
  fi
  return 1
}

echo "[1/4] Building Release libprism_native.$EXT ($CXX) ..."
REL_OBJS=()
for src in "${SRCS[@]}"; do
  base="$(basename "$src" .cpp)"
  obj="$BUILD/release/obj/${base}.o"
  "$CXX" "${COMMON_FLAGS[@]}" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} -nostdinc++ \
    "${INCS[@]}" ${DEFS[@]+"${DEFS[@]}"} -c "$src" -o "$obj"
  REL_OBJS+=("$obj")
done

if [ "$UNAME_S" = "Darwin" ]; then
  if [ "$IS_CLANG" = "1" ]; then
    "$CXX" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} "${SHARED_FLAGS[@]}" -nostdlib++ \
      "${REL_OBJS[@]}" -o "$BUILD/release/libprism_native.$EXT"
  elif C_LINKER="$(derive_c_linker)"; then
    "$C_LINKER" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} "${SHARED_FLAGS[@]}" \
      "${REL_OBJS[@]}" -o "$BUILD/release/libprism_native.$EXT"
  else
    "$CXX" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} "${SHARED_FLAGS[@]}" -nostdlib++ \
      "${REL_OBJS[@]}" -o "$BUILD/release/libprism_native.$EXT"
  fi
else
  if C_LINKER="$(derive_c_linker)"; then
    "$C_LINKER" "${SHARED_FLAGS[@]}" "${RELEASE_LINK_FLAGS[@]}" -static-libgcc \
      "${REL_OBJS[@]}" "${MATH_LIBS[@]}" -o "$BUILD/release/libprism_native.$EXT"
  elif [ "$IS_CLANG" = "1" ]; then
    "$CXX" "${SHARED_FLAGS[@]}" "${RELEASE_LINK_FLAGS[@]}" -nostdlib++ -static-libgcc \
      "${REL_OBJS[@]}" "${MATH_LIBS[@]}" -o "$BUILD/release/libprism_native.$EXT"
  else
    echo "ERROR: could not derive C linker from CXX ($CXX); set CC (e.g. CC=gcc) for libc-only linking" >&2
    exit 1
  fi
fi

if [ "$RELEASE_ONLY" = "1" ]; then
  ls -lh "$BUILD/release/libprism_native.$EXT"
  exit 0
fi

echo "[2/4] Building ASan+UBSan libprism_native.$EXT ..."
"$CXX" "${COMMON_FLAGS[@]}" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer "${SHARED_FLAGS[@]}" "${INCS[@]}" ${DEFS[@]+"${DEFS[@]}"} "${SRCS[@]}" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/asan/libprism_native.$EXT"

echo "[3/4] Building TSan libprism_native.$EXT ..."
"$CXX" "${COMMON_FLAGS[@]}" ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} -O1 -g -fsanitize=thread -fno-omit-frame-pointer "${SHARED_FLAGS[@]}" "${INCS[@]}" ${DEFS[@]+"${DEFS[@]}"} "${SRCS[@]}" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/tsan/libprism_native.$EXT"

echo "[4/4] Building 0-import standalone prism_native.wasm ..."
if [ -x "$WASM_CXX" ] && [ -x "$WASM_LD" ]; then
  WASM_OBJS=()
  for src in "${SRCS[@]}"; do
    base="$(basename "$src" .cpp)"
    obj="$BUILD/wasm/${base}.o"
    "$WASM_CXX" --target=wasm32 -std=c++20 -O3 -ffp-contract=off -ffreestanding -nostdlib \
      -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti -fvisibility=hidden \
      "${INCS[@]}" ${DEFS[@]+"${DEFS[@]}"} -c "$src" -o "$obj"
    WASM_OBJS+=("$obj")
  done
  "$WASM_LD" --no-entry --export-dynamic --strip-all \
    --stack-first -z stack-size=1048576 \
    --initial-memory=2097152 --max-memory=1073741824 \
    "${WASM_OBJS[@]}" -o "$BUILD/wasm/prism_native.wasm"
  if command -v node >/dev/null 2>&1; then
    node -e 'const fs=require("fs");const m=new WebAssembly.Module(fs.readFileSync(process.argv[1]));const imp=WebAssembly.Module.imports(m);if(imp.length!==0){console.error("WASM imports must be empty:",imp);process.exit(1);}' "$BUILD/wasm/prism_native.wasm"
    if [ "$STAGE4_MODE" = "1" ] && [ -f "$ROOT/tests/test_stage4_wasm.mjs" ]; then
      node "$ROOT/tests/test_stage4_wasm.mjs" "$BUILD/wasm/prism_native.wasm"
    fi
  elif [ "$REQUIRE_WASM" = "1" ]; then
    echo "ERROR: PRISM_REQUIRE_WASM=1 but node not found; cannot verify 0-import WASM check" >&2
    exit 1
  else
    echo "SKIP: node not found; skipping 0-import WASM check" >&2
  fi
  ls -lh "$BUILD/wasm/prism_native.wasm"
else
  if [ "$REQUIRE_WASM" = "1" ]; then
    echo "ERROR: PRISM_REQUIRE_WASM=1 but WASM toolchain not found ($WASM_CXX / $WASM_LD)" >&2
    exit 1
  fi
  echo "SKIP: emscripten LLVM clang++/wasm-ld not found" >&2
fi

ls -lh "$BUILD/release/libprism_native.$EXT" "$BUILD/asan/libprism_native.$EXT" "$BUILD/tsan/libprism_native.$EXT"

if [ "$STAGE3_MODE" = "1" ] || [ "$STAGE4_MODE" = "1" ]; then
  echo "[5/5] Building & running instrumented C++ tests ({release,asan,tsan}) ..."
  rm -rf "$BUILD/tests"
  mkdir -p "$BUILD/tests"
  TEST_COMMON=(-std=c++20 ${PLATFORM_FLAGS[@]+"${PLATFORM_FLAGS[@]}"} ${TEST_THREAD_FLAGS[@]+"${TEST_THREAD_FLAGS[@]}"} -UNDEBUG -ffp-contract=off -Wall -Wextra -Wpedantic -Werror -I"$ROOT/common" -I"$ROOT/include")
  run_instr_test() {
    local tname="$1"
    local tsrc="$ROOT/tests/${tname}.cpp"
    for cfg in release asan tsan; do
      local extra=()
      case "$cfg" in
        release) extra=(-O2) ;;
        asan)    extra=(-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer) ;;
        tsan)    extra=(-O1 -g -fsanitize=thread -fno-omit-frame-pointer) ;;
      esac
      local bin="$BUILD/tests/${tname}_${cfg}"
      "$CXX" "${TEST_COMMON[@]}" "${extra[@]}" "$tsrc" \
        -L"$BUILD/$cfg" -Wl,-rpath,"$BUILD/$cfg" -lprism_native ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$bin"
      if [ "$cfg" = "tsan" ] && [ "$UNAME_S" = "Linux" ] && command -v setarch >/dev/null 2>&1 && setarch "$(uname -m)" -R true 2>/dev/null; then
        setarch "$(uname -m)" -R "$bin"
      else
        "$bin"
      fi
    done
  }
  if [ -f "$ROOT/tests/test_ast_tape.cpp" ]; then
    run_instr_test test_ast_tape
  fi
  if [ "$STAGE4_MODE" = "1" ] && [ -f "$ROOT/tests/test_stage4_py.cpp" ]; then
    run_instr_test test_stage4_py
  fi
  if [ -f "$ROOT/tests/test_ast_tape_oom.cpp" ]; then
    "$CXX" "${TEST_COMMON[@]}" -O2 -fno-exceptions -fno-rtti -I"$ROOT/kernels" \
      -DPRISM_TEST_OOM_HOOK=1 "$ROOT/tests/test_ast_tape_oom.cpp" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/tests/test_ast_tape_oom_release"
    "$BUILD/tests/test_ast_tape_oom_release"
    "$CXX" "${TEST_COMMON[@]}" -O1 -g -fno-exceptions -fno-rtti -fsanitize=address,undefined -fno-omit-frame-pointer \
      -I"$ROOT/kernels" -DPRISM_TEST_OOM_HOOK=1 "$ROOT/tests/test_ast_tape_oom.cpp" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/tests/test_ast_tape_oom_asan"
    "$BUILD/tests/test_ast_tape_oom_asan"
  fi
  if [ "$STAGE4_MODE" = "1" ] && [ -f "$ROOT/tests/test_batch_cabi_oom.cpp" ]; then
    "$CXX" "${TEST_COMMON[@]}" -O2 -fno-exceptions -fno-rtti -I"$ROOT/kernels" \
      -DPRISM_BUILD_WITH_STAGE3=1 -DPRISM_BUILD_WITH_STAGE4=1 -DPRISM_TEST_OOM_HOOK=1 \
      "$ROOT/src/prism_ast.cpp" "$ROOT/tests/test_batch_cabi_oom.cpp" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/tests/test_batch_cabi_oom_release"
    "$BUILD/tests/test_batch_cabi_oom_release"
    "$CXX" "${TEST_COMMON[@]}" -O1 -g -fno-exceptions -fno-rtti -fsanitize=address,undefined -fno-omit-frame-pointer \
      -I"$ROOT/kernels" -DPRISM_BUILD_WITH_STAGE3=1 -DPRISM_BUILD_WITH_STAGE4=1 -DPRISM_TEST_OOM_HOOK=1 \
      "$ROOT/src/prism_ast.cpp" "$ROOT/tests/test_batch_cabi_oom.cpp" ${MATH_LIBS[@]+"${MATH_LIBS[@]}"} -o "$BUILD/tests/test_batch_cabi_oom_asan"
    "$BUILD/tests/test_batch_cabi_oom_asan"
  fi
fi
