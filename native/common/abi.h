/* Pure-C versioned ABI v1 for Prism native/WASM compute kernels.
 *
 * Rules:
 *   - No C++ headers, no exceptions, no RTTI, no std::span across this seam.
 *   - Every versioned struct carries `struct_size` as its first field.
 *   - Buffers cross as flat pointer + length pairs (`PrismBytes`).
 *   - Memory returned by `prism_alloc()` MUST be released with `prism_free()`.
 */
#ifndef PRISM_NATIVE_COMMON_ABI_H
#define PRISM_NATIVE_COMMON_ABI_H

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32) || defined(__CYGWIN__)
#  if defined(PRISM_BUILDING_DLL) || defined(prism_native_EXPORTS)
#    define PRISM_API __declspec(dllexport)
#  else
#    define PRISM_API
#  endif
#else
#  define PRISM_API __attribute__((visibility("default")))
#endif

#define PRISM_ABI_VERSION 1u

#define PRISM_ABI_FLAG_WASM          (1u << 0)
#define PRISM_ABI_FLAG_NO_EXCEPTIONS (1u << 1)
#define PRISM_ABI_FLAG_LIBC_ONLY     (1u << 2)
#define PRISM_ABI_FLAG_HAS_KERNELS   (1u << 3)
#define PRISM_ABI_FLAG_HAS_STAGE3    (1u << 4)
#define PRISM_ABI_FLAG_HAS_STAGE4    (1u << 5)

#ifdef __cplusplus
extern "C" {
#endif

typedef enum PrismStatus {
    PRISM_OK = 0,
    PRISM_ERR_INVALID_ARG = 1,
    PRISM_ERR_ABI_MISMATCH = 2,
    PRISM_ERR_BUFFER_TOO_SMALL = 3,
    PRISM_ERR_NOMEM = 4,
    PRISM_ERR_OVERFLOW = 5,
    PRISM_ERR_UTF8 = 6,
    PRISM_ERR_INTERNAL = 7,
    PRISM_ERR_UNSUPPORTED = 8
} PrismStatus;

typedef struct PrismAbiInfo {
    uint32_t struct_size;
    uint32_t abi_version;
    uint32_t flags;
    uint32_t reserved;
} PrismAbiInfo;

typedef struct PrismBytes {
    const uint8_t* ptr;
    size_t len;
} PrismBytes;

typedef struct PrismOutBuf {
    uint8_t* ptr;
    size_t len;
    size_t cap;
} PrismOutBuf;

PRISM_API PrismStatus prism_abi_get_info(PrismAbiInfo* out);
PRISM_API void* prism_alloc(size_t size);
PRISM_API void prism_free(void* ptr);
PRISM_API uint32_t prism_abi_version(void);

#if defined(__wasm__)
/* Reset WASM scratch arena between independent host calls (0-import linear memory). */
PRISM_API void prism_wasm_reset_arena(void);
#endif

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* PRISM_NATIVE_COMMON_ABI_H */
