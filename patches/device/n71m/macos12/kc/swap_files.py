"""交换文件数量上限 5 → 32（每个 128 MB：640 MB → 4 GB）。

移植自 t7001/macos12/kc/swap_files.py，全部站点已在 N71m 19H384 内核核验：
  - vm_swap_init（0xfffffff007212844）：mov w9, #5 ; str w9, [x8, #0x168]
  - vm_compressor_set_size（0xfffffff0077ccff0）：mov w11, #5 ; csel w9, w11, w9, eq
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel

FILES = 32
SITES = (
    (0xfffffff007212844, (0x528000A9, 0xB9016909), 9),      # mov w9,#5 ; str w9,[x8,#0x168]
    (0xfffffff0077ccff0, (0x528000AB, 0x1A890169), 11),     # mov w11,#5 ; csel w9,w11,w9,eq
)


class SwapFiles(Patch):
    id = "kc.swap_files"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "交换文件上限 5 → 32 个（640 MB → 4 GB）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for site, old, reg in SITES:
            off = kernel.offset(site, 8)
            if struct.unpack_from("<2I", data, off) != old:
                raise ValueError(f"{site:#x} 不是预期的交换文件数量代码")
            struct.pack_into("<I", data, off, 0x52800000 | FILES << 5 | reg)
        out = ctx.wk("kc.swap-files.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
