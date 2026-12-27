"""N71m AGXMetalA9 析构空指针修复：防止 WebKit/Safari prewarmGPU 探测失败清理时 SIGSEGV。

根因（实机 com.apple.WebKit.WebContent 崩溃日志验证）：
  WebContent 沙盒进程在 com.Metal.DeviceDispatch 线程调 MTLCopyAllDevices() 时，
  AGXA9FamilyDevice::initWithAcceleratorPort 失败进入析构清理（0x50928），
  在 0x50a38 / 0x50a64 / 0x50a90 三处先解引用 [x0, #0x8/#0x10] 再于后续
  0x50a50 / 0x50a7c / 0x50aa8 检查 cbz x0（顺序写反），导致未初始化的
  [x19, #0x5d0/#0x5e0/#0x5d8] 为 NULL 时直接 EXC_BAD_ACCESS (far=0x8) 崩溃，
  Safari 反复提示“此网页出现问题，因此已重新载入”。

修复：基于 6s-diagnostics/compiler-fix-staging/artifacts/AGXMetalA9-ext 只读副本，
把上述三处的 late cbz x0 前移到 ldr x0 之后（5 条指令整体下移 4 字节并重算
PC 相对跳转/BL 偏移，不增减体积、无需代码洞），ad-hoc 重签并产出新 cdhash。
"""
import hashlib
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

from core import log
from core.context import REPO

SRC_BIN = Path(REPO).parent / "6s-diagnostics" / "compiler-fix-staging" / "artifacts" / "AGXMetalA9-ext"
TARGET_REL = "System/Library/Extensions/AGXMetalA9.bundle/AGXMetalA9"
BUNDLE_ID = "com.apple.AGXMetalA9"
PATCH_REV = "agx-nullfix-v3"
PATCH_BASES = (0x3E334, 0x3E35C, 0x50A34, 0x50A60, 0x50A8C, 0x5AFD8, 0x5B000)
FAIL_DTOR_BL = 0x35618  # initWithAcceleratorPort 失败路径调用未初始化 x19 的析构 0x4e984，改为 nop 后直接 __ZdlPv(x19)


def _enc_cbz_x(rt: int, pc: int, target: int) -> int:
    diff = target - pc
    assert diff % 4 == 0, f"unaligned cbz diff {diff}"
    imm19 = (diff >> 2) & 0x7FFFF
    return 0xB4000000 | (imm19 << 5) | (rt & 0x1F)


def _enc_bl(pc: int, target: int) -> int:
    diff = target - pc
    assert diff % 4 == 0, f"unaligned bl diff {diff}"
    imm26 = (diff >> 2) & 0x3FFFFFF
    return 0x94000000 | imm26


def _dec_bl_target(insn: int, pc: int) -> int:
    assert (insn & 0xFC000000) == 0x94000000, f"not BL at {hex(pc)}: {hex(insn)}"
    imm26 = insn & 0x3FFFFFF
    if imm26 & 0x2000000:
        imm26 -= 0x4000000
    return pc + (imm26 << 2)


def _dec_cbz_x_target(insn: int, pc: int) -> tuple[int, int]:
    assert (insn & 0xFF000000) == 0xB4000000, f"not CBZ X at {hex(pc)}: {hex(insn)}"
    rt = insn & 0x1F
    imm19 = (insn >> 5) & 0x7FFFF
    if imm19 & 0x40000:
        imm19 -= 0x80000
    return rt, pc + (imm19 << 2)


def _patch_block(buf: bytearray, base: int) -> None:
    """将 base 处 8 条指令重排，把 base+0x1c 的 late cbz x0 提到 base+0x04。"""
    insns = list(struct.unpack_from("<8I", buf, base))
    # 校验原指令形态：[0]=ldr x0,[x19,#off], [1]=ldr x20,[x0,#8/#16], [2]=cbz x20,base+0x20,
    # [3]=mov x0,x20, [4]=bl dtor1, [5]=bl __ZdlPv, [6]=ldr x0,[x19,#off], [7]=cbz x0,base+0x28
    assert insns[0] == insns[6], f"mismatch ldr at {hex(base)}: {hex(insns[0])} vs {hex(insns[6])}"
    assert insns[3] == 0xAA1403E0, f"expected mov x0,x20 at {hex(base + 0x0c)}, got {hex(insns[3])}"
    rt20, cbz20_tgt = _dec_cbz_x_target(insns[2], base + 0x08)
    assert rt20 == 20 and cbz20_tgt == base + 0x20, f"unexpected cbz x20 at {hex(base + 0x08)}"
    rt0, cbz0_tgt = _dec_cbz_x_target(insns[7], base + 0x1C)
    assert rt0 == 0 and cbz0_tgt == base + 0x28, f"unexpected cbz x0 at {hex(base + 0x1c)}"
    bl1_tgt = _dec_bl_target(insns[4], base + 0x10)
    bl2_tgt = _dec_bl_target(insns[5], base + 0x14)

    patched = [
        insns[0],                               # +0x00: ldr x0, [x19, #off]
        _enc_cbz_x(0, base + 0x04, cbz0_tgt),   # +0x04: cbz x0, base+0x28  (提前判空)
        insns[1],                               # +0x08: ldr x20, [x0, #8/#16]
        _enc_cbz_x(20, base + 0x0C, cbz20_tgt), # +0x0c: cbz x20, base+0x20
        insns[3],                               # +0x10: mov x0, x20
        _enc_bl(base + 0x14, bl1_tgt),          # +0x14: bl dtor1
        _enc_bl(base + 0x18, bl2_tgt),          # +0x18: bl __ZdlPv
        insns[6],                               # +0x1c: ldr x0, [x19, #off]
    ]
    struct.pack_into("<8I", buf, base, *patched)


def _cdhash_sha256(path: Path) -> str:
    r = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True)
    m = (re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", r.stderr)
         or re.search(r"\bCDHash=([0-9a-f]{40})", r.stderr))
    if not m:
        raise ValueError(f"{path} 没算出 sha256 cdhash:\n{r.stderr[:400]}")
    return m.group(1)


def work_dir(ctx):
    return Path(ctx.wk("macos-agx-nullfix"))


def build(ctx):
    """返回 (覆盖层根目录, cdhash 列表)；源二进制未变则复用。"""
    if not SRC_BIN.is_file():
        raise ValueError(f"缺少 AGXMetalA9-ext 源文件: {SRC_BIN}")
    src_bytes = SRC_BIN.read_bytes()
    digest = hashlib.sha256(src_bytes + PATCH_REV.encode()).hexdigest()

    work = work_dir(ctx)
    report = work / "agx-nullfix.json"
    root = work / "root"
    exe = root / TARGET_REL
    if report.exists() and exe.is_file():
        meta = json.loads(report.read_text())
        if meta.get("src") == digest:
            return root, meta["cdhashes"]

    shutil.rmtree(work, ignore_errors=True)
    exe.parent.mkdir(parents=True, exist_ok=True)
    log.log("构建 N71m AGXMetalA9 析构空指针修复版…")
    buf = bytearray(src_bytes)
    for base in PATCH_BASES:
        _patch_block(buf, base)
    orig_bl = struct.unpack_from("<I", buf, FAIL_DTOR_BL)[0]
    assert _dec_bl_target(orig_bl, FAIL_DTOR_BL) == 0x4E984, f"unexpected insn at {hex(FAIL_DTOR_BL)}: {hex(orig_bl)}"
    struct.pack_into("<I", buf, FAIL_DTOR_BL, 0xD503201F)  # nop
    exe.write_bytes(buf)
    exe.chmod(0o755)
    subprocess.run(["codesign", "-f", "-s", "-", "-i", BUNDLE_ID, str(exe)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cdhash = _cdhash_sha256(exe)
    report.write_text(json.dumps({"src": digest, "cdhashes": [cdhash]}, indent=1) + "\n")
    return root, [cdhash]


def cdhashes(ctx):
    """TrustCache 用：[(cdhash_hex, 类型=2/sha256)]。"""
    return [(h, 2) for h in build(ctx)[1]]
