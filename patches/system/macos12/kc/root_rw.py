"""允许根卷 update 成读写（KPF rootful 同款）。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites


class RootRw(Patch):
    id = "kc.root_rw"
    layer = "kc"
    feature = "macos"
    note = "允许根卷 update 成读写（KPF rootful 同款）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for va, old, new in _sites.load(ctx, "ROOT_RW"):
            off = kernel.offset(va, 4)
            if struct.unpack_from("<I", data, off)[0] != old:
                raise ValueError(f"根卷读写补丁点变化 {va:#x}")
            struct.pack_into("<I", data, off, new)
        out = ctx.wk("kc.root-rw.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
