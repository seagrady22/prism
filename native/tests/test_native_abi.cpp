#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "abi.h"

int main() {
    PrismAbiInfo info{};
    info.struct_size = static_cast<uint32_t>(sizeof(PrismAbiInfo));
    PrismStatus st = prism_abi_get_info(&info);
    assert(st == PRISM_OK);
    assert(info.abi_version == PRISM_ABI_VERSION);
    assert((info.flags & PRISM_ABI_FLAG_NO_EXCEPTIONS) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_LIBC_ONLY) != 0u);
    assert(prism_abi_version() == PRISM_ABI_VERSION);

    assert(prism_abi_get_info(nullptr) == PRISM_ERR_INVALID_ARG);
    PrismAbiInfo tiny{};
    tiny.struct_size = 4u;
    assert(prism_abi_get_info(&tiny) == PRISM_ERR_ABI_MISMATCH);

    void* p = prism_alloc(256);
    assert(p != nullptr);
    std::memset(p, 0xA5, 256);
    prism_free(p);
    prism_free(nullptr);

    std::printf("test_native_abi: PASS (abi_version=%u, flags=0x%x)\n", info.abi_version, info.flags);
    return 0;
}
