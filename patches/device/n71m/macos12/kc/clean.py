"""N71m 15.8.2 原机内核的 KC 基底。"""
from core.patch import Patch


class Clean(Patch):
    id = "kc.n71m_clean"
    layer = "kc"
    role = "base"
    note = "原机 15.8.2 内核与 KPloosh 启动补丁"

    def apply(self, ctx, art=None):
        source = ctx.derived("n71m_kernel")
        raw = ctx.wk("kc.n71m.raw")
        output = ctx.wk("kc.n71m.clean.raw")
        ctx.tools.img4_extract(source, raw)
        ctx.tools.kplooshfinder(raw, output)
        return output
