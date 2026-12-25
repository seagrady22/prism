// Stage 1: Pure-C ABI v1 handshake + allocator seam (libc-only, -fno-exceptions -fno-rtti).
#include "abi.h"
#include "wasm_rt.hpp"

#if defined(__wasm__)
extern "C" {
void* memcpy(void* dst, const void* src, size_t n) {
    return prism::rt::mem_copy(dst, src, n);
}
void* memmove(void* dst, const void* src, size_t n) {
    uint8_t* d = static_cast<uint8_t*>(dst);
    const uint8_t* s = static_cast<const uint8_t*>(src);
    if (d < s) {
        for (size_t i = 0; i < n; ++i) d[i] = s[i];
    } else if (d > s) {
        for (size_t i = n; i > 0; --i) d[i - 1] = s[i - 1];
    }
    return dst;
}
void* memset(void* dst, int v, size_t n) {
    return prism::rt::mem_set(dst, v, n);
}
int memcmp(const void* a, const void* b, size_t n) {
    return prism::rt::mem_cmp(a, b, n);
}
size_t strlen(const char* s) {
    return prism::rt::c_strlen(s);
}
}
#endif

extern "C" PRISM_API PrismStatus prism_abi_get_info(PrismAbiInfo* out) {
    if (out == nullptr) {
        return PRISM_ERR_INVALID_ARG;
    }
    if (out->struct_size < sizeof(PrismAbiInfo)) {
        return PRISM_ERR_ABI_MISMATCH;
    }
    uint32_t flags = PRISM_ABI_FLAG_NO_EXCEPTIONS | PRISM_ABI_FLAG_LIBC_ONLY;
#if defined(__wasm__)
    flags |= PRISM_ABI_FLAG_WASM;
#endif
#if defined(PRISM_BUILD_WITH_KERNELS)
    flags |= PRISM_ABI_FLAG_HAS_KERNELS;
#endif
#if defined(PRISM_BUILD_WITH_STAGE3)
    flags |= PRISM_ABI_FLAG_HAS_STAGE3;
#endif
#if defined(PRISM_BUILD_WITH_STAGE4)
    flags |= PRISM_ABI_FLAG_HAS_STAGE4;
#endif
    out->struct_size = static_cast<uint32_t>(sizeof(PrismAbiInfo));
    out->abi_version = PRISM_ABI_VERSION;
    out->flags = flags;
    out->reserved = 0u;
    return PRISM_OK;
}

extern "C" PRISM_API void* prism_alloc(size_t size) {
    return prism::rt::alloc_bytes(size);
}

extern "C" PRISM_API void prism_free(void* ptr) {
    prism::rt::free_bytes(ptr);
}

extern "C" PRISM_API uint32_t prism_abi_version(void) {
    return PRISM_ABI_VERSION;
}

#if defined(__wasm__)
extern "C" PRISM_API void prism_wasm_reset_arena(void) {
    prism::rt::wasm_reset();
}
#endif
