"""原机 iOS 15.8.2 设备树。"""
from core.patch import Patch


class DeviceTree(Patch):
    id = "dt.n71m_base"
    layer = "dt"
    role = "base"
    note = "原机 15.8.2 设备树"

    def apply(self, ctx, art=None):
        source = ctx.derived("n71m_dt")
        output = ctx.wk("DeviceTree.raw")
        ctx.tools.img4_extract(source, output)
        return output
