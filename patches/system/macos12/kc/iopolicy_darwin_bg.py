"""setiopolicy_np 的 DARWIN_BG scope 返回成功（iOS 内核默认返回 ENOTSUP，macOS xpcproxy 会断言崩溃）。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 0x528005A0, 0x52800000          # mov w0, #0x2d → mov w0, #0


class IopolicyDarwinBg(Patch):
    id = "kc.iopolicy_darwin_bg"
    layer = "kc"
    feature = "macos"
    note = "setiopolicy_np 的 DARWIN_BG scope 返回成功（xpcproxy 设置失败会断言）"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "IOPOLICY_DARWIN_BG")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("setiopolicy_np DARWIN_BG 入口变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.iopolicy-darwin-bg.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
