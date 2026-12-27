"""gethostuuid 不做沙盒 hw.uuid 检查（同 macOS），apsd 等后台服务才能拿到主机 UUID。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD = 0x34000180                     # cbz w0, ...（mac_system_check_info "hw.uuid"）
NEW = 0xD503201F                     # nop


class GethostuuidOpen(Patch):
    id = "kc.gethostuuid_open"
    layer = "kc"
    feature = "macos"
    note = "gethostuuid 不做沙盒 hw.uuid 检查（同 macOS），apsd 拿得到主机 UUID"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "GETHOSTUUID_OPEN")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("gethostuuid 沙盒检查点变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.gethostuuid-open.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
