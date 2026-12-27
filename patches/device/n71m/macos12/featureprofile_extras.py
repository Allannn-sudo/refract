"""把 AGXMetalA9 featureProfile(4→6)补丁后二进制的 cdhash 并入 boot TrustCache。

背景:macOS 的 -[_MTLDevice initLimits] 只认 featureProfile ∈ {6,7,8,9};A9 的 iOS 原值=4,
于是所有 limits 清零、maxColorAttachments=0,WindowServer 断言崩溃、黑屏(见
6s-diagnostics/ANALYSIS-maxColorAttachments.md)。补丁把
  /System/Library/Extensions/AGXMetalA9.bundle/AGXMetalA9
文件偏移 0x36494 的 `mov w0,#4`(52800080)改成 `mov w0,#6`(528000c0),即单字节 0x80→0xc0,
-[AGXA9FamilyDevice featureProfile] 返回 6,initLimits 匹配到档 6(A12)、填满 limits。

本模块只读 display_overlay 产出的同一个增量包里的原 AGXMetalA9,离线施加同样的 1 字节补丁 +
ad-hoc 重签(保留 identifier com.apple.AGXMetalA9),算出补丁后 cdhash,随 macos_extras 并入
boot TrustCache。原件 cdhash 仍由 display_extras 贡献,所以新旧两个 cdhash 都在 TC 里:
  - 热替换装上补丁版 → 补丁版 cdhash 受信;
  - 回退装回原件 → 原件 cdhash 也受信。
只读包、本地算 cdhash,不连设备、不改包内容、不触发安装(macos_extras 仅被 TC 构建器消费)。

codesign ad-hoc 对「相同输入字节 + 相同 identifier」是确定性的(已验证:两次推导与探路脚本
推送到设备的补丁版文件 cdhash 完全一致 9d502525…),所以本模块算出的 cdhash 与设备上实际文件
的 cdhash 对得上。
"""
import re
import subprocess
import tempfile
from pathlib import Path

from patches.device.n71m.macos12 import display_extras

RELPATH = "System/Library/Extensions/AGXMetalA9.bundle/AGXMetalA9"
PATCH_OFFSET = 0x36494
ORIG_WORD = bytes.fromhex("80008052")     # mov w0,#4  (小端 0x52800080)
PATCHED_WORD = bytes.fromhex("c0008052")  # mov w0,#6  (小端 0x528000c0)
IDENTIFIER = "com.apple.AGXMetalA9"


def _patched_bytes(ctx):
    src = display_extras.overlay_root(ctx) / RELPATH
    data = bytearray(src.read_bytes())
    have = bytes(data[PATCH_OFFSET:PATCH_OFFSET + 4])
    if have != ORIG_WORD:
        raise ValueError(f"AGXMetalA9@0x{PATCH_OFFSET:x} 不是 mov w0,#4(实际 {have.hex()}),拒绝打补丁")
    data[PATCH_OFFSET:PATCH_OFFSET + 4] = PATCHED_WORD
    return bytes(data)


def _cdhash_sha256(path):
    r = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True)
    m = re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", r.stderr)
    if not m:
        raise ValueError(f"补丁版 AGXMetalA9 没算出 sha256 cdhash:\n{r.stderr[:300]}")
    return m.group(1)


def patched_cdhash(ctx):
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "AGXMetalA9.patched"
        out.write_bytes(_patched_bytes(ctx))
        subprocess.run(["codesign", "-f", "-s", "-", "-i", IDENTIFIER, str(out)],
                       check=True, capture_output=True)
        return _cdhash_sha256(out)


def cdhashes(ctx):
    """TrustCache 用:[(featureProfile=6 补丁版 AGXMetalA9 的 cdhash, 类型=2/sha256)]。"""
    return [(patched_cdhash(ctx), 2)]
