"""task_policy_set 的 TASK_CATEGORY_POLICY 允许自设 role、放行 GRAPHICS_SERVER（WindowServer 连接端口）。"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites


class TaskRole(Patch):
    id = "kc.task_role"
    layer = "kc"
    feature = "macos"
    note = "task_policy_set 的 TASK_CATEGORY_POLICY 允许自设 role、放行 GRAPHICS_SERVER（WindowServer 连接端口）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for va, old, new in _sites.load(ctx, "TASK_ROLE"):
            off = kernel.offset(va, 4)
            if struct.unpack_from("<I", data, off)[0] != old:
                raise ValueError(f"task_role 补丁点变化 {va:#x}")
            struct.pack_into("<I", data, off, new)
        out = ctx.wk("kc.task-role.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
