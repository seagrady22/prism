#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "abi.h"

#define PRISM_CHECK(expr)                                                               \
    do {                                                                                \
        if (!(expr)) {                                                                  \
            std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr);        \
            std::abort();                                                               \
        }                                                                               \
    } while (0)

int main() {
    PrismAbiInfo info{};
    info.struct_size = static_cast<uint32_t>(sizeof(PrismAbiInfo));
    PrismStatus st = prism_abi_get_info(&info);
    PRISM_CHECK(st == PRISM_OK);
    PRISM_CHECK(info.abi_version == PRISM_ABI_VERSION);
    PRISM_CHECK((info.flags & PRISM_ABI_FLAG_NO_EXCEPTIONS) != 0u);
    PRISM_CHECK((info.flags & PRISM_ABI_FLAG_LIBC_ONLY) != 0u);
    PRISM_CHECK(prism_abi_version() == PRISM_ABI_VERSION);

    PRISM_CHECK(prism_abi_get_info(nullptr) == PRISM_ERR_INVALID_ARG);
    PrismAbiInfo tiny{};
    tiny.struct_size = 4u;
    PRISM_CHECK(prism_abi_get_info(&tiny) == PRISM_ERR_ABI_MISMATCH);

    void* p = prism_alloc(256);
    PRISM_CHECK(p != nullptr);
    std::memset(p, 0xA5, 256);
    prism_free(p);
    prism_free(nullptr);

    std::printf("test_native_abi: PASS (abi_version=%u, flags=0x%x)\n", info.abi_version, info.flags);
    return 0;
}
