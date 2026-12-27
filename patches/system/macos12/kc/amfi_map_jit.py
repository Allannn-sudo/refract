"""MAP_JIT 不要求 com.apple.security.cs.allow-jit / dynamic-codesigning 授权。

macOS 程序的 JavaScriptCore（Safari / WebKit）用 MAP_JIT 分配可执行页，iOS 内核要求动态代码签名授权。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 0x2A090100, 0x52800000          # orr w0, w8, w9（出错或无授权 → 拒）→ mov w0, #0


class AmfiMapJit(Patch):
    id = "kc.amfi_map_jit"
    layer = "kc"
    feature = "macos"
    note = "MAP_JIT 不要求 dynamic-codesigning（macOS 程序的 JavaScriptCore 才有 JIT）"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "AMFI_MAP_JIT")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("AMFI MAP_JIT 检查点变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.amfi-map-jit.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
