"""跳过根卷认证（系统卷不封签）。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 0xd63f0100, 0xd2800000    # blr x8 → mov x0, #0


class RootAuth(Patch):
    id = "kc.root_auth"
    layer = "kc"
    feature = "macos"
    note = "跳过根卷认证（系统卷不封签）"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "ROOT_AUTH")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("根卷认证调用点变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.root-auth.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
