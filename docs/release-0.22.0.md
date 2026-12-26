# Prism 0.22.0

Prism 0.22.0 ships the libc-only **C++20 native engine + 0-import standalone `.wasm`** backend alongside prebuilt **Tier B PyPI wheels**, accelerating `run_repo_xray`, Python 3.10–3.15 AST parsing, single-pass defect scanning, Python & polyglot skeleton extraction, dependency-graph import scanning, scar scanning, and spectral math **3.4×–11.1×** while preserving **100% pure-Python stdlib fallback parity** (`dependencies = []`, `PRISM_DISABLE_NATIVE=1`).

## Highlights

### 1. Libc-Only C++20 Native Engine & Zero-Import Standalone `.wasm` (`native/`)
- **Single-source C++20 core (`-fno-exceptions -fno-rtti -ffp-contract=off`, zero C++ stdlib runtime deps):** Compiles from the same headers to host shared libraries (`.dylib` / `.so`) and a self-contained **0-import standalone `.wasm`** (`1.43 MiB`) verified under ASan, UBSan, 8-thread TSan, and **3,353** injected OOM sites (`0` leaks).
- **Accelerated hot paths (bit-identical against pure Python on Python 3.10–3.15):**
  - Flat SoA AST tape IR + C++20 Python 3.10–3.15 lexer/parser (`py_lexer.hpp`, `py_parser.hpp`, `py_emit_tape.hpp`) and single-pass AST defect/tarfile/regex/sys-exception scanners (`ast_defects.hpp`, `ast_tarfile.hpp`, `ast_regex.hpp`, `ast_sys_exc.hpp`).
  - Python skeleton + AST seam edges (`ast_skeleton.hpp`), polyglot skeletonizers (`poly_skeleton.hpp`: C/C++, Rust, TS/JS, Go, Zig, Markdown), polyglot graph import/type/symbol scanners (`graph_imports.hpp`), scar scanners (`scar_scanners.hpp`), Tarjan SCCs, and Householder+QL symmetric eigensolver (`eigh`).
- **Measured unprofiled wall-time speedups (vs. optimized single-pass pure Python `P`):** `prism-30f` **`11.09×`** (`1,199.1 → 105.6 ms`, `~130×` vs. pre-optimization baseline), `prism-full` **`9.31×`** (`4,825.9 → 531.0 ms`), `pip-700f` **`6.89×`** (`4,433.7 → 634.7 ms`), `fmt-5f` **`4.98×`** (`561.8 → 107.9 ms`).
- **Explicit opt-out & requirement switches:** Set `PRISM_DISABLE_NATIVE=1` to force the 100% pure-Python stdlib path, or `PRISM_REQUIRE_NATIVE=1` to fail closed if no native shared library is loaded.

### 2. Tier B Prebuilt PyPI Wheels (Zero Runtime Dependencies Preserved)
- `prism_tokens-0.22.0-py3-none-any.whl` — 100% pure-Python stdlib wheel (Windows, BSD, and any Python 3.10+ target).
- `prism_tokens-0.22.0-py3-none-macosx_11_0_arm64.whl` — Apple Silicon native wheel linking strictly `/usr/lib/libSystem.B.dylib`.
- `prism_tokens-0.22.0-py3-none-manylinux_2_28_x86_64.whl` — Linux x86_64 native wheel linking strictly libc (`GLIBC <= 2.28`).
- `prism_tokens-0.22.0-py3-none-manylinux_2_28_aarch64.whl` — Linux ARM64 native wheel linking strictly libc (`GLIBC <= 2.28`).

### 3. Cross-Platform Hardening & Hygiene
- Fixed Windows `native/retag_wheel.py` atomic replace (`WinError 5`) and preserved POSIX entry permissions.
- Bypassed macOS reverse-DNS `socket.getfqdn()` stalls when binding loopback `prism.hub` servers.
- Added `PTRDIFF_MAX` overflow guards in native buffers, cross-Python Unicode version fallback (`LEGACY_UNICODE`/`FUTURE_UNICODE`), and retired the temporary `tests/_refactor_oracle_abc/` characterization harness (preserving full history in git).

## Known Scope & Limits
- Windows installs use the pure-Python `py3-none-any` wheel by default; native C++20 wheels target macOS ARM64 and `manylinux_2_28` (`x86_64` / `aarch64`).
- Both native and pure-Python modes are tested identically in CI (`14/14` jobs green across Linux Python 3.10–3.15, macOS ARM64, and Windows).
