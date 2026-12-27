"""hw.model 报型号标识符（如 iPad5,3 / iPhone8,1），和 Mac 一样；iOS 内核默认报板号。

sysctl_hw_generic 按 oid_arg2 分派（1 = HW_MACHINE → 型号标识符，2 = HW_MODEL → 板号）。
把 hw.model 这条 oid 的 arg2 由 2 改成 1，节点编号、名字不变，值取 hw.machine 那支。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel
from patches.system.macos12.kc import _sites

OLD, NEW = 2, 1                            # HW_MODEL → HW_MACHINE


class HwModelIdentifier(Patch):
    id = "kc.hw_model_identifier"
    layer = "kc"
    feature = "macos"
    settings = {"kernel_mac_identity": True}
    switch = "kernel_mac_identity"
    note = "hw.model 返回型号标识符（Apple ID 设备列表按它显示机型）"

    def apply(self, ctx, art):
        oid_arg2 = _sites.load(ctx, "HW_MODEL_IDENTIFIER")
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(oid_arg2, 4)
        if struct.unpack_from("<i", data, off)[0] != OLD:
            raise ValueError("hw.model 的 oid_arg2 不是 HW_MODEL")
        struct.pack_into("<i", data, off, NEW)
        out = ctx.wk("kc.hw-model-identifier.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
