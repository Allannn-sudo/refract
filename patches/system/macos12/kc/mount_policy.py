"""放行 macOS 的 /System/Volumes 挂载：MAC 框架的 mac_mount_check_mount / mac_mount_check_mount_late 直接返回 0。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

RET0 = struct.pack("<II", 0x52800000, 0xD65F03C0)               # mov w0, #0; ret


class MountPolicy(Patch):
    id = "kc.mount_policy"
    layer = "kc"
    feature = "macos"
    note = "放行 macOS 的 /System/Volumes 挂载（MAC 挂载检查返回 0）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for va, old in _sites.load(ctx, "MOUNT_POLICY"):
            off = kernel.offset(va, len(old))
            if bytes(data[off:off + len(old)]) != old:
                raise ValueError(f"MAC 挂载检查入口变化 {va:#x}")
            data[off:off + len(RET0)] = RET0
        out = ctx.wk("kc.mount-policy.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
