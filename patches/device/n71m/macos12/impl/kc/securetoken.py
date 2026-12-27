"""n71m（iOS 15.8.2 19H384）软件 SecureToken 内核侧补丁。

- apfs：AppleAPFSUserClient 分发表（0xfffffff006f3d338，__PLK_DATA_CONST，每项 24 字节）空项填上软件实现，
  新函数指针登记进 _PrelinkLinkKASLROffsets。
- AppleKeyStore：AppleKeyStoreUserClient::externalMethod（0xfffffff00665f798）首条 `sub sp, sp, #0x190`
  换成跳到 _hk_aks，拦截 FileVault selector 0x4a–0x4e、0x54、0x55。
- 复用 t7001/macos12 的 securetoken.S 汇编跳板与本地单卷路径版 securetoken.c。
"""
import base64
import struct
from pathlib import Path

from patches.lib.kernel import kcc
from patches.lib.kernel.cave import allocate_prelink
from patches.lib.kernel.image import Kernel
from patches.system.macos12.impl.kc.xnu.build import data_slack

IMPL = Path(__file__).parent
T7001_KC = Path(__file__).resolve().parents[4] / "t7001" / "macos12" / "kc"
NOP = 0xd503201f
AKS_SITE, AKS_WORD = 0xfffffff00665f798, 0xd10643ff          # AppleKeyStoreUserClient::externalMethod: sub sp, sp, #0x190
APFS_TABLE, APFS_MAX = 0xfffffff006f3d338, 0x3e               # AppleAPFSUserClient 分发表基址
VARIABLE = 0xffffffff                                          # kIOUCVariableStructureSize
APFS = {
    0x0d: ("refract_apfs_record_get", 0x18, VARIABLE),
    0x0e: ("refract_apfs_record_list", 8, VARIABLE),
    0x10: ("refract_apfs_record_add", 0x48, 0),
    0x11: ("refract_apfs_record_remove", 0x18, 0),
    0x12: ("refract_apfs_crypto_progress", 8, VARIABLE),
    0x13: ("refract_apfs_vek_state", 4, 2),
    0x14: ("refract_apfs_user_protection", 0x30, 0),
    0x16: ("refract_apfs_bind_kek", 0x40, 0),
    0x37: ("refract_apfs_record_count", 4, 8),
}
KPI = ("copyin", "IOMallocData", "IOFreeData", "IOLockAlloc", "IOLockLock", "IOLockUnlock", "vnode_open",
       "vnode_close", "vn_rdwr", "vfs_context_kernel", "vfs_context_ucred", "vfs_context_proc", "kauth_getuid",
       "read_random", "SHA256_Init", "SHA256_Update", "SHA256_Final", "memcpy", "memset", "memcmp", "printf")


def _b(pc, target):
    delta = target - pc
    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
        raise ValueError(f"branch out of range: {pc:#x}->{target:#x}")
    return 0x14000000 | ((delta >> 2) & 0x3ffffff)


def _add_slides(kernel, data, added):
    existing = kernel.slide_slots()
    if set(existing) & set(added):
        raise ValueError("新函数指针槽已在 KASLR 表里")
    slots = sorted(existing + added)
    base = next(s["vm"] for s in kernel.segs if s["name"] == "__PRELINK_TEXT")
    payload = struct.pack(f"<{len(slots) + 1}I", len(slots), *(s - base for s in slots))
    xml = kernel.xml
    key = xml.index(b"<key>_PrelinkLinkKASLROffsets</key>")
    begin = xml.index(b">", xml.index(b"<data", key)) + 1
    end = xml.index(b"</data>", begin)
    xml = xml[:begin] + base64.b64encode(payload) + xml[end:]
    seg = next(s for s in kernel.segs if s["name"] == "__PRELINK_INFO")
    if len(xml) > seg["fs"]:
        raise ValueError("prelink plist 超出段")
    data[seg["fo"]:seg["fo"] + seg["fs"]] = xml.ljust(seg["fs"], b"\0")


def build(ctx, art):
    kernel = Kernel(art)
    word = lambda va: struct.unpack_from("<I", kernel.data, kernel.offset(va, 4))[0]
    if word(AKS_SITE) != AKS_WORD:
        raise ValueError("AppleKeyStoreUserClient::externalMethod 入口指令不符")
    for sel in APFS:
        if sel > APFS_MAX or any(kernel.data[kernel.offset(APFS_TABLE + 24 * sel, 24):][:24]):
            raise ValueError(f"apfs 分发表 {sel:#x} 不是空项")
    symbols = {k.lstrip("_"): v for k, v in kernel.symbols().items()}
    missing = [n for n in KPI if n not in symbols]
    if missing:
        raise ValueError(f"内核缺符号: {', '.join(missing)}")

    work = Path(ctx.wk("securetoken"))
    objs = kcc.compile_sources([IMPL / "securetoken.c", T7001_KC / "securetoken.S"], work)
    slack, room = data_slack(kernel)
    code, data_size, _ = kcc.link(objs, 0xfffffff000000000, slack, symbols)
    fl, xnu = ctx.patch_reports.get("kc.firmlinks"), ctx.patch_reports.get("kc.macos_xnu")
    top = int(fl["data"], 16) if fl else slack + room
    low = int(xnu["data"], 16) + xnu["data_size"] if xnu else slack
    data_base = (top - data_size) & ~0xf
    if data_base < low:
        raise ValueError(f"SecureToken 状态 {data_size:#x} 字节放不进 __DATA 段尾")
    base = allocate_prelink(kernel, len(code), near=AKS_SITE, reach=1 << 27)
    code, _, labels = kcc.link(objs, base, data_base, symbols)
    code = bytearray(code)
    labels = {k.lstrip("_"): v for k, v in labels.items()}

    def put(label, value):
        at = labels[label] - base
        if struct.unpack_from("<I", code, at)[0] != NOP:
            raise ValueError(f"占位 {label} 不是 NOP")
        struct.pack_into("<I", code, at, value)

    put("hk_aks_orig", AKS_WORD)
    put("hk_aks_back", _b(labels["hk_aks_back"], AKS_SITE + 4))
    data = bytearray(kernel.data)
    struct.pack_into("<I", data, kernel.offset(AKS_SITE, 4), _b(AKS_SITE, labels["hk_aks"]))
    slots = []
    for sel, (fn, st_in, st_out) in APFS.items():
        entry = APFS_TABLE + 24 * sel
        struct.pack_into("<QIIII", data, kernel.offset(entry, 24), labels[fn], 0, st_in, 0, st_out)
        slots.append(entry)
    off = kernel.offset(base, len(code))
    data[off:off + len(code)] = code
    _add_slides(kernel, data, slots)
    ctx.patch_reports["kc.securetoken"] = dict(cave=hex(base), code_size=len(code), data=hex(data_base),
                                               data_size=data_size)
    out = ctx.wk("kc.securetoken.raw")
    with open(out, "wb") as f:
        f.write(data)
    return out
