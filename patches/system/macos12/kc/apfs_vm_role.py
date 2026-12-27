"""APFS 允许创建 VM 角色（role=0x8）的卷，给 macOS 的 dynamic_pager / swap 使用。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 0xf2820029, 0xf2820229    # movk x9, #0x1001 → #0x1011


class ApfsVmRole(Patch):
    id = "kc.apfs_vm_role"
    layer = "kc"
    feature = "macos"
    note = "允许建 VM 角色卷"

    def apply(self, ctx, art):
        site = _sites.load(ctx, "APFS_VM_ROLE")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(site, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("APFS VM 角色检查点变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.apfs-vm-role.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
