"""关 USB 限制模式（macOS 没有 ACM 来解除），主机经 usbmux 连得上。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 0x2A0103E2, 0x52800002          # mov w2, w1 → mov w2, #0


class UsbUnrestricted(Patch):
    id = "kc.usb_unrestricted"
    layer = "kc"
    feature = "macos"
    note = "关 USB 限制模式（macOS 没有 ACM 来解除），主机经 usbmux 连得上"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "USB_UNRESTRICTED")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("USB 限制模式补丁点变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.usb-unrestricted.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
