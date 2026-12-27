#pragma once
#include <stdint.h>

/* A64 SHA512H、SHA512H2、SHA512SU0、SHA512SU1 的标量实现。
 * 参考 Arm A64 ISA 的同名指令，逐条与支持该扩展的主机做差分测试。
 * 这里只处理指令的两个 uint64_t 通道，不改变哈希算法和调用者的输入。 */
static inline uint64_t sha_ror(uint64_t v, unsigned n) {
    return (v >> n) | (v << ((64 - n) & 63));
}

static inline uint64_t sha_choice(uint64_t e, uint64_t f, uint64_t g) {
    return (sha_ror(e,14) ^ sha_ror(e,18) ^ sha_ror(e,41)) + (g ^ (e & (f ^ g)));
}

static inline uint64_t sha_majority(uint64_t a, uint64_t b, uint64_t c) {
    return (sha_ror(a,28) ^ sha_ror(a,34) ^ sha_ror(a,39)) + ((a & b) | ((a | b) & c));
}

static inline uint64_t sha_schedule0(uint64_t v) {
    return sha_ror(v,1) ^ sha_ror(v,8) ^ (v >> 7);
}

static inline uint64_t sha_schedule1(uint64_t v) {
    return sha_ror(v,19) ^ sha_ror(v,61) ^ (v >> 6);
}

/* 目标寄存器可以与任一源寄存器相同。两个结果都算好后才能写回。 */
static inline int emulate_sha512(uint64_t *q, uint32_t word) {
    uint64_t *d = q + 2 * (word & 31);
    const uint64_t *n = q + 2 * ((word >> 5) & 31);
    const uint64_t *m = q + 2 * ((word >> 16) & 31);
    uint64_t lo, hi;
    if ((word & 0xfffffc00u) == 0xcec08000u) {
        lo = d[0] + sha_schedule0(d[1]);
        hi = d[1] + sha_schedule0(n[0]);
    } else {
        switch (word & 0xffe0fc00u) {
        case 0xce608000u:
            hi = d[1] + sha_choice(m[1], n[0], n[1]);
            lo = d[0] + sha_choice(m[0] + hi, m[1], n[0]);
            break;
        case 0xce608400u:
            hi = d[1] + sha_majority(m[0], m[1], n[0]);
            lo = d[0] + sha_majority(hi, m[0], m[1]);
            break;
        case 0xce608800u:
            hi = d[1] + m[1] + sha_schedule1(n[1]);
            lo = d[0] + m[0] + sha_schedule1(n[0]);
            break;
        default:
            return 0;
        }
    }
    d[0] = lo;
    d[1] = hi;
    return 1;
}
