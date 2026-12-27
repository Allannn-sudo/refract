"""N71mAP 显卡用户态增量包(display_overlay 产出)的设备层接线。

display_overlay.py 把 A9 图形增量包组装成 build/n71m-macos12/display-overlay-<sha>/root/
(AGXMetalA9.bundle + AGX 编译器框架 + GPUCompiler/iOS + N71mDisplayService 等),但一直没接进
安装/TrustCache 流程(ports/n71m.py 没配 macos_extras)。本模块把该包里已签名二进制的 cdhash
喂给 TrustCache 构建器(core/trustcache.py 的 build() 会遍历 ctx.t['macos_extras'] 调各模块 cdhashes())。

只读已建好的包、算 cdhash,不连设备、不重新签名、不改包内容。文件落盘另走探路脚本(approach b)。
macos_extras 当前只被 TrustCache 构建器消费(全仓确认),所以挂上它只影响 boot TC,不触发安装。
"""
import re
import subprocess
from pathlib import Path

from core.context import REPO

# 增量包所在目录(display_overlay.publish 产出 display-overlay-<sha>/)。
OVERLAY_GLOB = "build/n71m-macos12/display-overlay-*"
# 必须存在的标志文件,用来认出"完整的"包并排除空壳。
MARKER = "root/System/Library/Extensions/AGXMetalA9.bundle/AGXMetalA9"
MACHO_MAGIC = {0xFEEDFACF, 0xFEEDFACE, 0xCAFEBABE, 0xBEBAFECA, 0xCFFAEDFE, 0xCEFAEDFE}


def overlay_root(ctx=None):
    """挑选要并入的增量包 root/:取含 AGXMetalA9 的最新 display-overlay-* 包。
    装包脚本(approach b)必须装同一个包,TC 的 cdhash 才对得上。"""
    base = Path(REPO)
    candidates = [d for d in sorted(base.glob(OVERLAY_GLOB)) if (d / MARKER).exists()]
    if not candidates:
        raise FileNotFoundError(f"找不到含 AGXMetalA9 的 display-overlay 包:{base / OVERLAY_GLOB}")
    newest = max(candidates, key=lambda d: d.stat().st_mtime)
    return newest / "root"


def _machos(root):
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or "_CodeSignature" in p.parts:
            continue
        try:
            with open(p, "rb") as fh:
                magic = int.from_bytes(fh.read(4), "big")
        except OSError:
            continue
        if magic in MACHO_MAGIC:
            out.append(p)
    return out


def _cdhash_sha256(path):
    r = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True)
    m = re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", r.stderr)
    if not m:
        raise ValueError(f"增量包二进制没有 sha256 cdhash(未签名?):{path}\n{r.stderr[:300]}")
    return m.group(1)


def cdhashes(ctx):
    """TrustCache 用:[(cdhash_hex, 类型=2/sha256)]。读增量包里每个已签名 Mach-O 的 cdhash。"""
    root = overlay_root(ctx)
    rows = [(_cdhash_sha256(p), 2) for p in _machos(root)]
    if not rows:
        raise ValueError(f"增量包里没有可签名的 Mach-O:{root}")
    return rows
