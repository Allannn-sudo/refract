"""用户态地址空间上限从 63GB 抬到 256GB，并把 GPU Carveout 保留区缩到 16GB。

移植自 t7001/macos12/kc/vm_max_address.py，全部站点已在 N71m 19H384（A9 / S8003）内核核验：
  - 7 处 MACH_VM_MAX_ADDRESS（orr xd, xzr, #0xfc0000000）→ 0x4000000000（256GB）；
    A9 16KB 页表的 TCR_EL1 写入 T0SZ=25（39-bit = 512GB，L1 共 8 槽、每槽 64GB），256GB 在页表上限内，无需改 TCR。
  - 创建 64 位用户 map 时无 arm64_maxoffset 启动参数的分支（0xfffffff007611478）不再按物理内存缩到 11.4GB，
    直接将 x2 置为 0x4000000000 并跳转到 0xfffffff0076114b4 调用 vm_map_create，
    使 GPU Carveout 与 commpage nesting 两段保留区落在 map 上限之内，走正常 hole 更新。
  - vm_reserved_region 表（0xfffffff0070ec310）中的 GPU Carveout 大小由 0x6000000000（384GB）缩为 0x400000000（16GB），
    起点 0x1000000000（64GB）与后一项 commpage nesting（0xfc0000000, 0x40000000）保持不变。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel

OLD_MAX = 0xFC0000000
NEW_MAX = 0x4000000000
SITES = (
    0xfffffff00722c564, 0xfffffff0072321a8, 0xfffffff007240690, 0xfffffff007240758,
    0xfffffff00724181c, 0xfffffff0072419cc, 0xfffffff007242f34,
)
# 建用户 map 的函数里「没有 arm64_maxoffset 时按内存取上限」那段：adrp x8,... ; ldr x8,[x8,#0x1d0] → 直接取 NEW_MAX 跳到调用 vm_map_create
LIMIT_SITE, LIMIT_OLD = 0xfffffff007611478, (0xF0001228, 0xF940E908)
LIMIT_JOIN = 0xfffffff0076114B4
CARVEOUT = 0xfffffff0070ec310                    # vm_reserved_region{名, 起点, 大小}：GPU Carveout 的起点
CARVEOUT_BASE, CARVEOUT_OLD, CARVEOUT_NEW = 0x1000000000, 0x6000000000, 0x400000000


def _orr_xzr(imm, rd):
    """orr xd, xzr, #imm（64 位位掩码立即数）。"""
    for immr in range(64):
        for imms in range(63):
            element = (1 << (imms + 1)) - 1
            rotated = ((element >> immr) | (element << (64 - immr))) & (2 ** 64 - 1) if immr else element
            if rotated == imm:
                return 0xB2000000 | (1 << 22) | (immr << 16) | (imms << 10) | (31 << 5) | rd
    raise ValueError(f"{imm:#x} 不能编码成位掩码立即数")


class VmMaxAddress(Patch):
    id = "kc.vm_max_address"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "用户地址空间上限 63GB → 256GB，GPU Carveout 384GB → 16GB（Gigacage 等大块保留映射能放下）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        for site in SITES:
            off = kernel.offset(site, 4)
            old = struct.unpack_from("<I", data, off)[0]
            rd = old & 31
            if old != _orr_xzr(OLD_MAX, rd):
                raise ValueError(f"MACH_VM_MAX_ADDRESS 站点 {site:#x} 原指令不符")
            struct.pack_into("<I", data, off, _orr_xzr(NEW_MAX, rd))

        off = kernel.offset(LIMIT_SITE, 8)
        if struct.unpack_from("<II", data, off) != LIMIT_OLD:
            raise ValueError("建用户 map 的内存上限选择代码变化")
        struct.pack_into("<II", data, off, _orr_xzr(NEW_MAX, 2),
                         0x14000000 | (((LIMIT_JOIN - (LIMIT_SITE + 4)) >> 2) & 0x3FFFFFF))

        off = kernel.offset(CARVEOUT, 16)
        base, size = struct.unpack_from("<QQ", data, off)
        if (base, size) != (CARVEOUT_BASE, CARVEOUT_OLD):
            raise ValueError("vm_exec 保留表的 GPU Carveout 项变化")
        struct.pack_into("<Q", data, off + 8, CARVEOUT_NEW)

        out = ctx.wk("kc.vm-max-address.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
