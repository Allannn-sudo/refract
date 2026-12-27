"""把「Metal 编译器路径」DSC 补丁后的共享缓存 sidecar cdhash 喂给 boot TrustCache。

背景:s8 的 dyld_shared_cache_arm64e 里 Metal 的编译器加载路径还是 macOS 那份
(…/MTLCompiler.framework/Versions/31001/MTLCompiler)。要让 Metal 用 overlay 带来的 iOS 编译器
(…/GPUCompiler.framework/iOS/MTLCompiler),得把这条 cstring 原地改掉(见 n71m_patch_dsc_metal.py)。
改 DSC 字节会改一页的哈希 → sidecar 的 CodeDirectory cdhash 变;内核按 CodeDirectory 页哈希 + TrustCache
里的 cdhash 校验共享缓存,所以**补丁后的 cdhash 必须进 TrustCache**,否则映射失败、所有进程起不来。

本模块用 refract 自己的 plan_edits 离线算出补丁后的 sidecar cdhash,随 macos_extras 并入 boot TC。
只读 host 上 s8 的 DSC 副本算哈希,不连设备、不改 DSC。安全性:
  - 即使 DSC 字节**没打**补丁(只装了 overlay),TC 多这条 cdhash 也无害(没有文件匹配它);
    未打补丁的 DSC 用原 cdhash(仍在 TC)照常校验。
  - 一旦 DSC 打了补丁,补丁后的 cdhash 在 TC 里 → 映射通过。
两种状态都安全,所以把它挂进 macos_extras 不会卡住"先只装 overlay"那条路。
"""
from pathlib import Path

from core.context import REPO
from patches.lib.userland import dyld_cache as _dl
from patches.lib.userland.dsc_derive.cache import CacheIndex

METAL = "/System/Library/Frameworks/Metal.framework/Versions/A/Metal"
MTLCOMPILER_31001 = (
    b"/System/Library/PrivateFrameworks/MTLCompiler.framework/Versions/31001/MTLCompiler\0",
    b"/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/MTLCompiler\0",
)


def _compiler_path(data):
    old, new = MTLCOMPILER_31001
    if len(new) > len(old) or data.count(old) != 1 or new in data:
        raise ValueError("无法唯一定位 Metal 编译器 31001")
    start = data.index(old)
    data[start:start + len(old)] = new.ljust(len(old), b"\0")
    return start

# s8 实际安装的 DSC 的 host 副本(安装时产出,与设备上字节一致)。
USERLAND = "build/systems/macos12-1/macos-userland"
CACHE_REL = "System/Library/dyld/dyld_shared_cache_arm64e"


def plan(ctx=None):
    """离线算 Metal 编译器路径 cstring 补丁的 plan_edits 方案(含补丁后 sidecar cdhash)。"""
    root = Path(REPO) / USERLAND
    before = MTLCOMPILER_31001[0]
    after = MTLCOMPILER_31001[1].ljust(len(before), b"\0")   # 新路径更短,补 NUL 到等长
    with CacheIndex(root / CACHE_REL) as cache:
        section = cache.images[METAL].sections["__TEXT", "__cstring"]
        strings = bytearray(cache.read(section["vm"], section["size"]))
        va = section["vm"] + _compiler_path(strings)
        if cache.read(va, len(before)) != before:
            raise ValueError("DSC 里 Metal 编译器路径不是预期的 macOS 旧串,拒绝算 plan")
    _dl.CACHE = CACHE_REL        # plan_edits 默认用 iOS 路径常量;本机缓存在 dyld/ 下
    return _dl.plan_edits(root, [(va, before, after)], owner="n71m-metal-compiler-path")


def cdhashes(ctx):
    """TrustCache 用:[(补丁后 DSC sidecar cdhash, 类型=2)]。"""
    entries = plan(ctx)["trustcache_entries"]
    return [(e["cdhash"], 2) for e in entries]


def verify_spec(ctx=None):
    """设备侧写前/写后校验要用的量,全部离线从 host 上 s8 的 DSC 副本算出。

    返回单 sidecar 的:CodeDirectory 位置/长度、补丁前后 cdhash、受影响页的文件位置/大小、
    页哈希槽的文件偏移与槽内相对位置、补丁前后页哈希、哈希算法。供 n71m_patch_dsc_metal.py 核对
    设备上的 CodeDirectory 与 host 副本完全一致(current cdhash==旧)、受影响页一致、写后==新。
    """
    p = plan(ctx)
    f = p["files"][0]
    rel = f["path"]
    sidecar = Path(REPO) / USERLAND / rel
    with open(sidecar, "rb") as s:
        dirs = _dl._directories(s)
    d0 = f["directories"][0]
    cd = next(d for d in dirs if d["offset"] == d0["offset"])
    ce = f["code_edits"][0]
    he = f["hash_edits"][0]
    page_size = cd["page_size"]
    page = int(ce["offset"]) // page_size
    page_start = page * page_size
    page_read_size = min(page_size, cd["code_limit"] - page_start)
    return dict(
        sidecar=rel,
        hash_algo=_dl.HASHES[cd["hash_type"]][0],
        hash_size=cd["hash_size"],
        cd_offset=cd["offset"], cd_len=len(cd["blob"]),
        orig_cdhash=d0["original_cdhash"], new_cdhash=d0["cdhash"],
        page_start=page_start, page_read_size=page_read_size,
        slot_file_offset=int(he["offset"]), slot_in_cd=int(he["offset"]) - cd["offset"],
        orig_page_hash=he["before"], new_page_hash=he["after"],
    )
