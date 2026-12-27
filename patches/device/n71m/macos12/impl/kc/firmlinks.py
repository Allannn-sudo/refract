"""iPhone 6s（N71mAP / S8000）iOS 15.8.2 19H384 内核上的 firmlink 补丁（CONFIG_FIRMLINKS）。

由 J81/T7001 的同版 XNU 代码按函数与指令序迁移；本次映射的 S8000 地址：
vnode_setasfirmlink/getfirmlink = 0x...730caf8/0x...730cb00；build_path_with_parent 0x...730c0xx–0x...730c4xx；
cache_lookup_path 0x...730cexx–0x...730dxxx；vclean 0x...731exxx；vnode_ref_ext 0x...73212d0；
namecache_rw_lock 0x...7877de0。执行前逐字核对原指令，避免内核版本/偏移变化打错位置。
"""
import struct
from pathlib import Path

from patches.lib.kernel import kcc
from patches.lib.kernel.cave import allocate_prelink
from patches.lib.kernel.image import Kernel
from patches.system.macos12.impl.kc.xnu.build import data_slack

IMPL = Path(__file__).parent
NOP = 0xd503201f
B, BL = 0x14000000, 0x94000000

SETAS = 0xfffffff00730caf8                # vnode_setasfirmlink：mov w0, #45; ret
GETFL = 0xfffffff00730cb00                # vnode_getfirmlink：mov w0, #45; ret
VCLEAN = 0xfffffff00731e014               # vclean：VNOP_RECLAIM 后 bl vnode_update_identity(vp, 0, 0, 0, 0, 0x1b)
BP_FIRST = 0xfffffff00730c164             # build_path_with_parent：mov x27, x24（vp = first_vp）
BP_WALK = 0xfffffff00730c480              # 同上，跨挂载点循环头 ldrb w8, [x27, #0x54]
BP_BREAK = 0xfffffff00730c4b4             # 循环出口：mov w8, #0; mov x20, x9; cbz w8, <外层循环>
CLP_DOTDOT = 0xfffffff00730d004           # cache_lookup_path：orr w9, w9, #ISDOTDOT
CLP_HIT = 0xfffffff00730d2b0              # 同上，命中后 tbz w8, #4（VISHARDLINK）, CLP_GO
CLP_GO = 0xfffffff00730d2cc               # 命中继续：tbnz w28, #15（ISLASTCN）
CLP_MISS = 0xfffffff00730d414             # vp = NULL; break
VNODE_REF_EXT = 0xfffffff0073212d0        # 未导出（vnode_ref 的尾跳目标）
NAMECACHE_LOCK = 0xfffffff007877de0       # namecache_rw_lock（未导出）

FINGERPRINTS = {
    # vnode_setasfirmlink / vnode_getfirmlink 两个 KPI 桩
    SETAS: 0x528005a0, SETAS + 4: 0xd65f03c0,
    GETFL: 0x528005a0, GETFL + 4: 0xd65f03c0,
    # vclean：mov w5, #0x1b（PARENT|NAME|PURGE|PURGEFIRMLINK); bl vnode_update_identity
    VCLEAN - 4: 0x52800365,
    VCLEAN: 0x97ffb4ff,
    0xfffffff00731e048: 0x7940b289,       # ldrh w9, [x20, #0x58]          v_lflag
    0xfffffff00731e04c: 0x321c0128,       # orr w8, w9, #0x10              VL_DEAD
    # build_path_with_parent
    0xfffffff00730c0e4: 0xaa0603f3,       # mov x19, x6                    w19 = flags
    0xfffffff00730c14c: 0xf0002b40,       # adrp x0, namecache_rw_lock@PAGE
    0xfffffff00730c150: 0x91378000,       # add x0, x0, #0xde0
    0xfffffff00730c15c: 0x97fa6662,       # bl lck_rw_lock_shared
    BP_FIRST: 0xaa1803fb,
    BP_FIRST + 4: 0x39415368,             # ldrb w8, [x27, #0x54]          v_flag（VROOT）
    BP_WALK: 0x39415368,
    BP_WALK + 4: 0x36000188,              # tbz w8, #0, BP_BREAK
    0xfffffff00730c4ac: 0x54fffea1,       # b.ne BP_WALK（回边：BP_WALK 是循环头）
    BP_BREAK: 0x52800008,
    BP_BREAK + 4: 0xaa0903f4,             # mov x20, x9                    x9 = mntpt_end
    # cache_lookup_path
    0xfffffff00730ce88: 0xaa0203f6,       # mov x22, x2                    x22 = dp
    0xfffffff00730ceac: 0xf0002b40,       # adrp x0, namecache_rw_lock@PAGE（lck_rw_lock_shared 前）
    0xfffffff00730ceb0: 0x91378000,
    CLP_DOTDOT: 0x32130129,
    CLP_DOTDOT + 4: 0xb90006e9,           # str w9, [x23, #4]
    0xfffffff00730d1b4: 0xb94006fc,       # ldr w28, [x23, #4]             w28 = cn_flags
    0xfffffff00730d2a4: 0xf9402719,       # ldr x25, [x24, #0x48]          x25 = ncp->nc_vp
    0xfffffff00730d2ac: 0x39415b28,       # ldrb w8, [x25, #0x56]          v_flag 高字节（VISHARDLINK）
    CLP_HIT: 0x362000e8,
    CLP_HIT + 4: 0x14000058,              # b CLP_MISS
    CLP_GO: 0x37780a3c,
    0xfffffff00730d2d0: 0x7940e328,       # ldrh w8, [x25, #0x70]          v_type（后接 cmp w8, #VDIR）
    CLP_MISS: 0xb94076d8,                 # ldr w24, [x22, #0x74]
}
KPI = ("vnode_setasfirmlink", "vnode_getfirmlink", "vnode_update_identity", "vnode_ref", "vnode_rele_ext",
       "vnode_get", "vnode_put", "vnode_recycle", "cache_purge", "lck_rw_lock_exclusive", "lck_rw_lock_shared",
       "lck_rw_done", "lck_mtx_lock_spin", "lck_mtx_unlock")
SYMBOLS = {"vnode_ref_ext": VNODE_REF_EXT, "namecache_rw_lock": NAMECACHE_LOCK}

# 跳板占位 → 回宿主的地址
BACKS = {"hk_bp_first_back": BP_FIRST + 4, "hk_bp_walk_break": BP_BREAK, "hk_bp_walk_back": BP_WALK + 4,
         "hk_clp_dotdot_back": CLP_DOTDOT + 4, "hk_clp_hit_back": CLP_GO, "hk_clp_hit_miss": CLP_MISS}
# 宿主挂钩点 → (指令, 跳到的标签)
SITES = {SETAS: (B, "refract_vnode_setasfirmlink"), GETFL: (B, "refract_vnode_getfirmlink"),
         VCLEAN: (BL, "refract_fmlink_vclean"), BP_FIRST: (B, "hk_bp_first"), BP_WALK: (B, "hk_bp_walk"),
         CLP_DOTDOT: (B, "hk_clp_dotdot"), CLP_HIT: (B, "hk_clp_hit")}


def _b(op, pc, target):
    delta = target - pc
    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
        raise ValueError(f"跳不到: {pc:#x}->{target:#x}")
    return op | ((delta >> 2) & 0x3ffffff)


def _target(pc, word):
    imm = word & 0x3ffffff
    return pc + ((imm - (1 << 26) if imm & (1 << 25) else imm) << 2)


def _adrp_add(pc, adrp, add):
    lo = ((adrp >> 29) & 3) | (((adrp >> 5) & 0x7ffff) << 2)
    lo -= (1 << 21) if lo & (1 << 20) else 0
    return (pc & ~0xfff) + (lo << 12) + ((add >> 10) & 0xfff)


def build(ctx, art):
    kernel = Kernel(art)
    word = lambda va: struct.unpack_from("<I", kernel.data, kernel.offset(va, 4))[0]
    for va, w in FINGERPRINTS.items():
        if word(va) != w:
            raise ValueError(f"firmlink 挂钩点 @ {va:#x} 原指令不符")

    symbols = {k.lstrip("_"): v for k, v in kernel.symbols().items()}
    missing = [n for n in KPI if n not in symbols]
    if missing:
        raise ValueError(f"内核缺符号: {', '.join(missing)}")
    if (symbols["vnode_setasfirmlink"], symbols["vnode_getfirmlink"]) != (SETAS, GETFL):
        raise ValueError("vnode_setasfirmlink/getfirmlink 符号与桩地址不符")
    if _target(VCLEAN, word(VCLEAN)) != symbols["vnode_update_identity"]:
        raise ValueError("vclean 挂钩点调用的不是 vnode_update_identity")
    if _target(0xfffffff00730c15c, word(0xfffffff00730c15c)) != symbols["lck_rw_lock_shared"]:
        raise ValueError("build_path 取的不是名字缓存读锁")
    for pc in (0xfffffff00730c14c, 0xfffffff00730ceac):
        if _adrp_add(pc, word(pc), word(pc + 4)) != NAMECACHE_LOCK:
            raise ValueError(f"namecache_rw_lock 地址不符 @ {pc:#x}")
    ref = symbols["vnode_ref"]
    if (word(ref), word(ref + 4)) != (0x52800001, 0x52800002) or _target(ref + 8, word(ref + 8)) != VNODE_REF_EXT:
        raise ValueError("vnode_ref 不是 vnode_ref_ext(vp, 0, 0) 的尾跳")
    symbols.update(SYMBOLS)

    work = Path(ctx.wk("firmlinks"))
    objs = kcc.compile_sources([IMPL / "firmlinks.c", IMPL / "firmlinks.S"], work)
    # 旁路表放 __DATA 段尾；kc.macos_xnu 的可写状态从段尾空闲区开头放，这里从末尾往前放
    slack, room = data_slack(kernel)
    code, data_size, _ = kcc.link(objs, 0xfffffff000000000, slack, symbols)
    data_base = (slack + room - data_size) & ~0xf
    xnu = ctx.patch_reports.get("kc.macos_xnu")
    low = int(xnu["data"], 16) + xnu["data_size"] if xnu else slack
    if data_base < low:
        raise ValueError(f"firmlink 旁路表 {data_size:#x} 字节放不进 __DATA 段尾（{low:#x} 之后）")
    base = allocate_prelink(kernel, len(code))
    code, _, labels = kcc.link(objs, base, data_base, symbols)
    code = bytearray(code)
    labels = {k.lstrip("_"): v for k, v in labels.items()}

    for label, target in BACKS.items():
        at = labels[label] - base
        if struct.unpack_from("<I", code, at)[0] != NOP:
            raise ValueError(f"占位 {label} 不是 NOP")
        struct.pack_into("<I", code, at, _b(B, labels[label], target))

    data = bytearray(kernel.data)
    for va, (op, label) in SITES.items():
        struct.pack_into("<I", data, kernel.offset(va, 4), _b(op, va, labels[label]))
    off = kernel.offset(base, len(code))
    data[off:off + len(code)] = code
    ctx.patch_reports["kc.firmlinks"] = dict(cave=hex(base), code_size=len(code), data=hex(data_base),
                                             data_size=data_size, sites={label: hex(va) for va, (_, label) in SITES.items()})
    out = ctx.wk("kc.firmlinks.raw")
    with open(out, "wb") as f:
        f.write(data)
    return out
