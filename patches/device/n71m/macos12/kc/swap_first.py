"""内存紧张时先换出、换不动了再杀进程（照 macOS），不再一判定“该换出”就叫醒 jetsam。

移植自 t7001/macos12/kc/swap_first.py，全部站点与 0xfffffff007817000 页内偏移已在 N71m 19H384 核验。
配合 kc.swap_files（640 MB → 4 GB）显著降低 2 GB 内存下误杀系统偏好设置与前景应用的概率。
"""
import struct
from pathlib import Path

from core.patch import Patch
from patches.lib.kernel import kcc
from patches.lib.kernel.image import Kernel

SOURCE = Path(__file__).resolve().parent.parent / "impl/kc/swap_first.S"
SITE = 0xfffffff00720cf0c                      # should_swap 为真的汇合点
SHOULD_SWAP = 0xfffffff00720d164               # 计数 +1，返回 1
FLAG_PAGE = 0xfffffff007874000
ROOM, ROOM_END = 0xfffffff00720cf28, 0xfffffff00720cf88     # 让出的那份循环（96 字节）
SKIP, SKIP_TO = 0xfffffff00720cf24, 0xfffffff00720cfe4       # cbz w8, …cfe4 → b …cfe4
FINGERPRINTS = {
    0xfffffff00720ccc4: 0xF0003055,            # adrp x21, 0x…7817000
    SITE: 0x90003348,                          # adrp x8, 0x…7874000
    SITE + 4: 0x395EB109,                      # ldrb w9, [x8, #0x7ac]
    SKIP: 0x34000608,                          # cbz w8, 0x…720cfe4
    ROOM: 0x900033A8,                          # adrp x8, 0x…7880000
    ROOM_END - 4: 0x14000063,                  # b 0x…720d110
    0xfffffff00720cf94: 0xB944C2A9,            # ldr w9, [x21, #0x4c0]
    SHOULD_SWAP: 0x90003228,                   # adrp x8, 0x…7851000
    0xfffffff00720d174: 0x52800020,            # mov w0, #1
}


class SwapFirst(Patch):
    id = "kc.swap_first"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "内存紧张时先用交换区，用尽才杀进程（照 macOS）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        for va, word in FINGERPRINTS.items():
            if struct.unpack_from("<I", kernel.data, kernel.offset(va, 4))[0] != word:
                raise ValueError(f"compressor_needs_to_swap @ {va:#x} 原指令不符")
        symbols = {"kernel_should_swap": SHOULD_SWAP, "kernel_kill": SITE + 4, "kernel_flag_page": FLAG_PAGE}
        objs = kcc.compile_sources([SOURCE], Path(ctx.wk("swap_first")))
        code, data_size, labels = kcc.link(objs, ROOM, 0, symbols)
        if data_size or labels["hk_swap_first"] != ROOM or len(code) > ROOM_END - ROOM:
            raise ValueError("新代码放不进让出的位置")
        data = bytearray(kernel.data)
        for site, target in ((SITE, ROOM), (SKIP, SKIP_TO)):
            struct.pack_into("<I", data, kernel.offset(site, 4), 0x14000000 | (target - site) >> 2 & 0x3ffffff)
        off = kernel.offset(ROOM, len(code))
        data[off:off + len(code)] = code
        out = ctx.wk("kc.swap-first.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
