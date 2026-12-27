"""AppleSEPKeyStore 用户的会话钥匙包（句柄 -3）在 iOS 上按 persona 索引，macOS 没有 multi-user persona。

macOS 上所有进程都在同一个 persona（100）里，登录用户与系统守护进程靠 audit session（auid）区分。
这里把会话句柄 -3 的查询从 persona_id 改成 auid（系统守护进程 auid = -1 落回设备包）。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites


class AksSession(Patch):
    id = "kc.aks_session"
    layer = "kc"
    feature = "macos"
    note = "AppleSEPKeyStore 会话句柄 -3 按 auid 取登录用户的钥匙包，系统守护进程取设备包"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for va, old, new in _sites.load(ctx, "AKS_SESSION"):
            off = kernel.offset(va, 4)
            if struct.unpack_from("<I", data, off)[0] != old:
                raise ValueError(f"AppleSEPKeyStore 会话补丁点变化 {va:#x}")
            struct.pack_into("<I", data, off, new)
        out = ctx.wk("kc.aks-session.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
