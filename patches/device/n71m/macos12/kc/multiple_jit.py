"""MAP_JIT 允许多个区域（macOS 规则，n71m / iOS 15.8.2 19H384 内核）。

iOS 版 xnu（8020）里 VM_MAP_IS_ALIEN() 恒为真，VM_MAP_POLICY_ALLOW_MULTIPLE_JIT() 因而恒为假：每个进程只能有一个
MAP_JIT 区域，第二次 mmap(MAP_JIT) 返回 EINVAL（munmap 之后也不行，jit_entry_exists 不清）。macOS 程序（.NET、
CVMServer 共享着色器等）会建多个 JIT 区域。

两处都按 macOS 的结果改（ALLOW_MULTIPLE_JIT 为真）：
1. vm_map_locate_space：if (vmkf_map_jit && map->jit_entry_exists) return KERN_INVALID_ARGUMENT
   tbz w21, #4（vmkf_map_jit）; ldrb w8, [x24, #0x95]; tbnz w8, #2（jit_entry_exists）→ mov w0, #4
2. vm_map_entry_insert：只有第一个 JIT 区域才标 used_for_jit（并置 jit_entry_exists）
   tbz w23, #4; ldr w10, [x19, #0x94]; tbnz w10, #0xa → 跳过 orr w8, w8, #0x800000（entry+0x48 used_for_jit）
两条 tbnz 都换成 nop。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel

NOP = 0xD503201F
SITES = (
    (0xfffffff00723302c, 0x37100528),   # vm_map_locate_space：tbnz w8, #2, …2330d0（mov w0, #4）
    (0xfffffff00722db70, 0x375000CA),   # vm_map_entry_insert：tbnz w10, #0xa, …22db88
)


def apply_words(data, kernel):
    """原地改 bytearray；原指令不符就拒绝。"""
    for va, old in SITES:
        off = kernel.offset(va, 4)
        if struct.unpack_from("<I", data, off)[0] != old:
            raise ValueError(f"{va:#x} 原指令不符（内核变了？）")
        struct.pack_into("<I", data, off, NOP)


class MultipleJit(Patch):
    id = "kc.multiple_jit"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "MAP_JIT 允许多个区域（.NET、CVMServer 等多 JIT 区域的 macOS 程序才能正常工作）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        apply_words(data, kernel)
        out = ctx.wk("kc.multiple-jit.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
