"""把「编译器后端重定向」方案的 4 个代码 cdhash 并入 boot TrustCache。

背景:服务路径(MTLCompilerService→MTLCompiler dlopen 后端插件)原本解析到 macOS DSC 自带的
AGXCompilerCore(只认 Apple Silicon)→ A9 编译崩。方案把 AGXMetalA9 的插件路径串改写指向
/System/Library/AGXCompilerCore.framework(非 DSC),在那里装 iOS 版通用 core(bundle id 改成
com.refract.AGXCompilerCo 避开同名)。另有三处热换:AGXMetalA9(重定向版)、MTLCompilerService(丙)、
GPUCompiler/iOS/MTLCompiler(0x46e8)。这 4 个都是 ad-hoc 签名、不在原 TrustCache 里。

本模块读 6s-diagnostics/compiler-fix-staging/artifacts/ 下这 4 个产物(= 安装脚本实际落盘/热换的
同一批文件),取其 sha256 cdhash,随 macos_extras 并入 boot TC。因为 TC 收的就是待装文件本身的
cdhash,设备上文件与 TC 必然一致。原件 cdhash 仍由 display_extras / featureprofile_extras 贡献,
回退装回原件也受信。只读文件、本地取 cdhash,不连设备、不改文件、不触发安装(macos_extras 仅被
core/trustcache.py 的 build() 消费,全仓确认)。

ad-hoc codesign 对「相同字节 + 相同 identifier」确定性,故这里读到的 cdhash 与设备上文件一致;
components.py 的 build_generic_core 会把通用 core 作为正式构建产物复现(cdhash 应等于暂存那份),
作为可复现性校验。
"""
import re
import subprocess
from pathlib import Path

from core.context import REPO

STAGING = Path(REPO).parent / "6s-diagnostics" / "compiler-fix-staging" / "artifacts"

# 名称 -> artifacts/ 下的相对路径(通用 core 取其 bundle 主二进制)
# 注:AGXMetalA9(redirect) 是旧的 /System/Library/ 重定向版(e1ec74f7),保留以便回退仍受信;
#     AGXMetalA9(redirect-ext) 是新的 /System/Library/Extensions/ 重定向版(c8ecb3e3),实际热换装这份。
#     两者都留在 TC 里(加法式,不删旧)。core 字节不变(仍 cb3839c5),设备上只是把目录 mv 到 Extensions。
ARTIFACTS = {
    "AGXMetalA9(redirect)": "AGXMetalA9",
    "AGXMetalA9(redirect-ext)": "AGXMetalA9-ext",
    "AGXCompilerCore(generic)": "AGXCompilerCore.framework/AGXCompilerCore",
    "MTLCompilerService": "MTLCompilerService",
    "iOS-MTLCompiler(0x46e8)": "GPUCompiler-iOS-MTLCompiler",
}


def _cdhash_sha256(path):
    r = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True)
    m = (re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", r.stderr)
         or re.search(r"\bCDHash=([0-9a-f]{40})", r.stderr))
    if not m:
        raise ValueError(f"{path} 没算出 sha256 cdhash:\n{r.stderr[:400]}")
    return m.group(1)


def cdhashes(ctx):
    """TrustCache 用:[(cdhash, 类型=2), ...],每个待装/热换的 ad-hoc 二进制一条。"""
    out = []
    for name, rel in ARTIFACTS.items():
        path = STAGING / rel
        if not path.exists():
            raise ValueError(f"缺少构建侧产物 {name}: {path}")
        out.append((_cdhash_sha256(path), 2))
    return out
