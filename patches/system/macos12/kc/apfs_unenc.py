"""APFS 挂 role=Data 且未加密的卷时 panic("unencrypted data volume is not allowed")。

apfs_vfsop_mount：role==0x40 后 tbz 卷 flags bit0（未加密）跳过，否则落到 panic。
macOS 的 Data 不加密，把 tbz 改成无条件 b。
"""
import struct

from core.patch import Patch
from patches.lib.epitaxy import isa
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD = 0x3607e1a8                     # tbz w8, #0, TARGET


class ApfsUnenc(Patch):
    id = "kc.apfs_unenc"
    layer = "kc"
    feature = "macos"
    note = "允许未加密 Data 卷"

    def apply(self, ctx, art):
        cfg = _sites.load(ctx, "APFS_UNENC")
        out = ctx.wk("kc.apfs-unenc.raw")
        patch(art, out, site=cfg["site"], target=cfg["target"])
        return out


def patch(src, dest, *, site, target):
    kernel = Kernel(src)
    data = bytearray(kernel.data)
    off = kernel.offset(site, 4)
    if struct.unpack_from("<I", data, off)[0] != OLD:
        raise ValueError("APFS 未加密 Data 检查点变化")
    struct.pack_into("<I", data, off, isa.b(site, target))
    with open(dest, "wb") as f:
        f.write(data)
