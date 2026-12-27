"""N71m (A9) OpenGL-on-Metal 整套构建与 TrustCache 接线。

产物（放在 build/n71m-macos12/current/macos-gl-renderer/root/）：
  1. System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/libGLVMPlugin.dylib
     — 从原机 iOS 15.8.2 (19H384) DSC 派生，供 glvm_relay.c 加载；
  2. System/Library/Frameworks/OpenGLES.framework/libGLVMPlugin.dylib
     — 编译自 t7001/macos12/rootfs/glvm_relay.c，把 GLSL 入口与参数名适配给 AppleMetalOpenGLRenderer；
  3. System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/MTLCompiler
     — 基于已有 0x46e8 补丁版，补上 0xa9dc (mov w6, #1 → #0)，修复 OpenGL GLSL 片元输入格式 abort；
  4. System/Library/Extensions/AppleMetalOpenGLRenderer.bundle/
     — 整包取自 macOS 12.6 原盘，主程序取自改写层并追加两条 LC_LOAD_DYLIB：
       - refract-a9-gl-shim.dylib（A9 AGXA9Family* 驱动垫片：反射命名/mipmap/base draw/MSAA store/BC 软解）
       - refract-gl-window.dylib（t7001/macos12/rootfs/gl_window_shim.m，模拟内核缺失的 IOAccelGLDrawable）
  5. DSC subcache 1 (dyld_shared_cache_arm64e.1) 的 gl_renderer 跳板补丁 sidecar cdhash，
     由 cdhashes(ctx) 并入 boot TrustCache（与 subcache 0 的 metal_compiler 补丁完全独立，加法式安全）。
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
from patches.device.n71m.macos12 import dsc_metal_extras as M
from patches.device.t7001.macos12.impl.rootfs import gl_renderer as G, lse_tramp as L
from patches.lib.epitaxy import isa
from patches.lib.userland import dyld_cache as _dl
from patches.system.macos12.impl.rootfs import ios_binary

_HERE = Path(__file__).parent
_T7001_ROOTFS = Path(REPO) / "patches/device/t7001/macos12/rootfs"

IOS_DMG = Path(REPO) / "ipsw/cache/098-68805-052.dmg"
MAC_DMG = Path(REPO) / "ipsw/cache/078-70950-018.dmg"
IOS_CACHE = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64"
MAC_CACHE = "System/Library/dyld/dyld_shared_cache_arm64e"
USERLAND_ROOT = Path(REPO) / M.USERLAND
MASTER_USERLAND_ROOT = Path(REPO).parent / "refract-master" / M.USERLAND

MTLCOMPILER_SRC = Path(REPO).parent / "6s-diagnostics/compiler-fix-staging/artifacts/GPUCompiler-iOS-MTLCompiler"
TOOLCHAIN_DIR = "/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS"
GLVM_LIB = "/System/Library/Frameworks/OpenGLES.framework/libGLVMPlugin.dylib"
GLVM_DST = f"{TOOLCHAIN_DIR}/libGLVMPlugin.dylib"
GL_RENDERER = "System/Library/Extensions/AppleMetalOpenGLRenderer.bundle"
A9_GL_SHIM = f"/{GL_RENDERER}/Contents/MacOS/refract-a9-gl-shim.dylib"
GL_WINDOW_SHIM = f"/{GL_RENDERER}/Contents/MacOS/refract-gl-window.dylib"

CLANG_A9 = ["clang", "-arch", "arm64", "-mcpu=apple-a9", "-mmacosx-version-min=12.0", "-O2"]

# GPUCompiler/iOS 里已存在的工具链库，派生 libGLVMPlugin.dylib 时依赖改指这里
TOOLCHAIN_LIBS = {
    "/usr/lib/libLLVM.dylib",
    "/usr/lib/libllvm-flatbuffers.dylib",
    "/System/Library/PrivateFrameworks/MTLCompiler.framework/libMTLCompilerHelper.dylib",
    "/System/Library/PrivateFrameworks/MTLCompiler.framework/MTLCompiler",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libGPUCompiler.dylib",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libGPUCompilerImpl.dylib",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libGPUCompilerImplLazy.dylib",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libComposeFilters.dylib",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libGPUCompilerUtils.dylib",
    "/System/Library/PrivateFrameworks/GPUCompiler.framework/Libraries/libmetal_timestamp.dylib",
    GLVM_LIB,
}
PLACE = {p: f"{TOOLCHAIN_DIR}/{p.rsplit('/', 1)[1]}" for p in TOOLCHAIN_LIBS}
MAC_PATHS = {
    "/System/Library/Frameworks/OpenGLES.framework/libCoreFSCache.dylib":
        "/System/Library/Frameworks/OpenGL.framework/Versions/A/Libraries/libCoreFSCache.dylib",
}


class _SamePath(dict):
    def __missing__(self, key):
        return key


def _mac_path(path, real):
    if path in PLACE:
        return PLACE[path]
    if path in real:
        return path
    if path in MAC_PATHS:
        return MAC_PATHS[path]
    directory, name = path.rsplit("/", 1)
    if directory.endswith(".framework"):
        for version in "AC":
            cand = f"{directory}/Versions/{version}/{name}"
            if cand in real:
                return cand
    raise ValueError(f"macOS 没有 {path} 的对应库")


def _mount_dmg(dmg: Path) -> tuple[Path, bool]:
    """只读挂载 DMG（若已挂载则直接复用），返回 (挂载点, 是否由本次挂载)。"""
    r = subprocess.run(["hdiutil", "info", "-plist"], check=True, capture_output=True)
    import plistlib
    info = plistlib.loads(r.stdout)
    target = str(dmg.resolve())
    for img in info.get("images", []):
        if img.get("image-path") == target:
            for ent in img.get("system-entities", []):
                if ent.get("mount-point"):
                    return Path(ent["mount-point"]), False
    out = subprocess.run(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-noverify", "-plist", str(dmg)],
        check=True, capture_output=True,
    )
    attached = plistlib.loads(out.stdout)
    for ent in attached.get("system-entities", []):
        if ent.get("mount-point"):
            return Path(ent["mount-point"]), True
    raise RuntimeError(f"无法挂载 {dmg}")


def _unmount_dmg(mp: Path) -> None:
    subprocess.run(["hdiutil", "detach", str(mp)], check=False, capture_output=True)


def _cdhash_sha256(path: Path) -> str:
    r = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True)
    m = (re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", r.stderr)
         or re.search(r"\bCDHash=([0-9a-f]{40})", r.stderr))
    if not m:
        raise ValueError(f"{path} 没算出 sha256 cdhash:\n{r.stderr[:400]}")
    return m.group(1)


def dsc_plan_for(userland_root: Path):
    """只读计算指定 macos-userland 的 dyld_shared_cache_arm64e.1 跳板补丁方案。"""
    cache_path = userland_root / MAC_CACHE
    paths = sorted(
        p for p in cache_path.parent.glob(cache_path.name + "*")
        if p.name == cache_path.name or re.fullmatch(re.escape(cache_path.name) + r"\.\d+", p.name)
    )
    lcache = L.Cache(paths, write=False)
    zone = min(
        (z for z in L.free_zones(lcache) if abs(z[0] - G.SITE) < 100 << 20 and z[1] - z[0] >= 0x30 + 4 * 20),
        key=lambda z: abs(z[0] - G.SITE),
    )
    at = zone[0] + 0x20
    words = G.block(at)
    tramp_bytes = struct.pack(f"<{len(words)}I", *words)
    branch_word = struct.pack("<I", isa.b(G.SITE, at))
    orig_word = struct.pack("<I", G.SITE_WORD)
    _dl.CACHE = MAC_CACHE
    return _dl.plan_edits(
        userland_root,
        [
            (at, b"\0" * len(tramp_bytes), tramp_bytes),
            (G.SITE, orig_word, branch_word),
        ],
        owner="n71m-gl-renderer",
    )


def dsc_plans() -> list[tuple[Path, dict]]:
    """同时覆盖 refract-rebased 与只读的 refract-master 两套 macos-userland DSC.1 基线。"""
    out = []
    for root in (USERLAND_ROOT, MASTER_USERLAND_ROOT):
        if (root / MAC_CACHE).exists():
            out.append((root, dsc_plan_for(root)))
    return out


def dsc_plan():
    return dsc_plan_for(USERLAND_ROOT)


def _digest() -> str:
    h = hashlib.sha256()
    for p in (
        _HERE / "agx_a9_gl_shim.c",
        _T7001_ROOTFS / "agx_base_draw.c",
        _T7001_ROOTFS / "agx_bc.c",
        _T7001_ROOTFS / "glvm_relay.c",
        _HERE / "gl_window_shim.m",
        MTLCOMPILER_SRC,
        USERLAND_ROOT / GL_RENDERER / "Contents/MacOS/AppleMetalOpenGLRenderer",
    ):
        h.update(p.read_bytes())
    h.update(b"n71m-gl-renderer-v3")
    return h.hexdigest()


def work_dir(ctx=None) -> Path:
    if ctx is not None:
        return Path(ctx.wk("macos-gl-renderer"))
    return Path(REPO) / "build/n71m-macos12/current/macos-gl-renderer"


def build(ctx=None):
    """构建 A9 OpenGL-on-Metal 覆盖层，返回 (root_dir, cdhashes_list)。"""
    work = work_dir(ctx)
    report = work / "gl-renderer.json"
    root = work / "root"
    dig = _digest()
    if report.exists() and root.is_dir():
        meta = json.loads(report.read_text())
        if meta.get("digest") == dig:
            return root, meta["cdhashes"]

    log.log("构建 N71m (A9) OpenGL-on-Metal 覆盖层（libGLVMPlugin、glvm_relay、MTLCompiler、A9 GL 垫片）…")
    shutil.rmtree(work, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    hashes = []

    ios_mp, ios_owned = _mount_dmg(IOS_DMG)
    mac_mp, mac_owned = _mount_dmg(MAC_DMG)
    try:
        # 1. 从 iOS 15.8.2 DSC 派生 libGLVMPlugin.dylib
        from patches.lib.userland.dsc_derive.toolchain import setup
        setup()
        from patches.lib.userland.dsc_derive import derive
        from patches.lib.userland.dsc_derive.cache import CacheIndex

        tool = derive.extractor(work)
        with CacheIndex(ios_mp / IOS_CACHE) as source, CacheIndex(mac_mp / MAC_CACHE) as target:
            real = set(target.images)
            mapping = {dep: _mac_path(dep, real) for dep in (l["path"] for l in source.images[GLVM_LIB].loads)}
            for dep, path in mapping.items():
                if dep not in real and dep not in PLACE:
                    target.images[dep] = target.images[path]
            extracted = derive.extract(ios_mp / IOS_CACHE, tool, GLVM_LIB, work / "extracted")
            entry = derive.build_one(
                GLVM_LIB, extracted, work / "libraries", work, source, target,
                derive.Resolver(source), nearest_export=True,
            )
        glvm_bin = root / GLVM_DST.lstrip("/")
        glvm_bin.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / "libraries" / GLVM_LIB.lstrip("/"), glvm_bin)
        moved = {p: p for p in entry["runtime"].get("moved_to", ())}
        ios_binary.retarget(glvm_bin, {**moved, **mapping, GLVM_LIB: GLVM_DST})
        glvm_bin.chmod(0o755)
        hashes.append(ios_binary.sign(glvm_bin))

        # 2. 编译 glvm_relay.c → /System/Library/Frameworks/OpenGLES.framework/libGLVMPlugin.dylib
        relay = root / GLVM_LIB.lstrip("/")
        relay.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [*CLANG_A9, "-dynamiclib", "-install_name", GLVM_LIB,
             str(_T7001_ROOTFS / "glvm_relay.c"), "-o", str(relay)],
            check=True,
        )
        hashes.append(ios_binary.sign(relay))

        # 3. 给 MTLCompiler 补上 0xa9dc (mov w6, #1 → #0)
        mtl_dst = root / (TOOLCHAIN_DIR + "/MTLCompiler").lstrip("/")
        mtl_dst.parent.mkdir(parents=True, exist_ok=True)
        mtl_buf = bytearray(MTLCOMPILER_SRC.read_bytes())
        orig_w = struct.unpack_from("<I", mtl_buf, 0xA9DC)[0]
        if orig_w == 0x52800026:
            struct.pack_into("<I", mtl_buf, 0xA9DC, 0x52800006)
        elif orig_w != 0x52800006:
            raise ValueError(f"MTLCompiler +0xa9dc 原指令不符：{orig_w:#x}")
        mtl_dst.write_bytes(mtl_buf)
        mtl_dst.chmod(0o755)
        hashes.append(ios_binary.sign(mtl_dst))

        # 4. AppleMetalOpenGLRenderer.bundle + refract-a9-gl-shim.dylib + refract-gl-window.dylib
        bundle_dst = root / GL_RENDERER
        bundle_dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "-RX", str(mac_mp / GL_RENDERER), str(bundle_dst)], check=True)
        shutil.rmtree(bundle_dst / "Contents/_CodeSignature", ignore_errors=True)
        glr_bin = bundle_dst / "Contents/MacOS/AppleMetalOpenGLRenderer"
        glr_bin.unlink()
        shutil.copyfile(USERLAND_ROOT / GL_RENDERER / "Contents/MacOS/AppleMetalOpenGLRenderer", glr_bin)
        subprocess.run(["codesign", "--remove-signature", str(glr_bin)], check=True, capture_output=True)
        data = bytearray(glr_bin.read_bytes())
        glr_bin.unlink()
        glr_bin.write_bytes(ios_binary.relink(data, _SamePath(), (A9_GL_SHIM, GL_WINDOW_SHIM)))
        glr_bin.chmod(0o755)

        a9_shim = root / A9_GL_SHIM.lstrip("/")
        subprocess.run(
            [*CLANG_A9, "-fexceptions", "-dynamiclib", "-Wl,-no_warn_inits",
             "-install_name", A9_GL_SHIM, "-framework", "Metal", "-lobjc",
             str(_HERE / "agx_a9_gl_shim.c"), "-o", str(a9_shim)],
            check=True,
        )
        hashes.append(ios_binary.sign(a9_shim))

        win_shim = root / GL_WINDOW_SHIM.lstrip("/")
        subprocess.run(
            [*CLANG_A9, "-fno-objc-arc", "-dynamiclib", "-Wl,-no_warn_inits",
             "-install_name", GL_WINDOW_SHIM,
             "-framework", "Foundation", "-framework", "IOSurface",
             "-framework", "QuartzCore", "-framework", "OpenGL",
             "-framework", "IOKit", "-framework", "Metal",
             str(_HERE / "gl_window_shim.m"), "-o", str(win_shim)],
            check=True,
        )
        hashes.append(ios_binary.sign(win_shim))
        hashes.append(ios_binary.sign(bundle_dst))
    finally:
        if ios_owned:
            _unmount_dmg(ios_mp)
        if mac_owned:
            _unmount_dmg(mac_mp)

    # 5. 加入 DSC subcache 1 (dyld_shared_cache_arm64e.1) 补丁后的 sidecar cdhash（兼容 rebased 与 master 双基线）
    plans = dsc_plans()
    for _, plan in plans:
        for e in plan["trustcache_entries"]:
            if e["cdhash"] not in hashes:
                hashes.append(e["cdhash"])

    report.write_text(
        json.dumps({"digest": dig, "cdhashes": hashes, "dsc_plans": [p for _, p in plans]}, indent=1) + "\n"
    )
    return root, hashes


def cdhashes(ctx):
    """TrustCache 用：[(cdhash_hex, 2)]。"""
    return [(h, 2) for h in build(ctx)[1]]


if __name__ == "__main__":
    root, hs = build(None)
    print(f"Built overlay at {root}, {len(hs)} cdhashes:")
    for h in hs:
        print(" ", h)
