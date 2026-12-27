"""N71m（A9）摄像头：DAL 插件 + appleh6camerad 守护进程 + iOS 15.8.2 的 H6ISP.mediacapture。

内核侧 AppleH6CameraInterface（AppleH6CamIn）直接来自 iOS 15.8.2（19H384），设备树 ISP 节点为
isp,s8000 / isp,s5l8960x，含 camera-rear=1、camera-front=1。用户态照 t7001/macos12 移植：
- H6ISP.mediacapture：从 19H384 的 dyld_shared_cache_arm64 派生到 macOS 12.6，跳过内嵌固件段 (__DATA, __data)；
- H6ISPServices.framework/adc-*.bin.gz：镜头校准表从 19H384 rootfs 原样拷贝；
- /usr/sbin/appleh6camerad：加载 H6ISP，经 XPC（借用 com.apple.appleh13camerad 服务名过沙盒）发帧；
- AppleH6CameraInterface.plugin：CMIO DAL 插件，按 IONameMatch=isp,s5l8960x 懒加载。
"""
import json
import plistlib
import shutil
import subprocess
from pathlib import Path

from core import log
from patches.system.macos12.impl.rootfs import ios_binary

IOS_CACHE = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64"
MAC_CACHE = "System/Library/dyld/dyld_shared_cache_arm64e"

H6ISP = "/System/Library/MediaCapture/H6ISP.mediacapture"
H6ISP_SKIP = {("__DATA", "__data")}           # ISP 固件编在 __data 里，不当指针扫
CALIB_DIR = "System/Library/PrivateFrameworks/H6ISPServices.framework"
DAEMON = "usr/sbin/appleh6camerad"
DAEMON_ID = "com.apple.appleh6camerad"
H13_DAEMON = "usr/sbin/appleh13camerad"
H6_USER_CLIENT = "AppleH6CamInUserClient"
SERVICE = "com.apple.appleh13camerad"
LAUNCHD = "System/Library/LaunchDaemons/com.apple.appleh13camerad.plist"
LAUNCHD_PLIST = dict(
    Label=DAEMON_ID, ProgramArguments=[f"/{DAEMON}"], MachServices={SERVICE: True},
    UserName="_cmiodalassistants", GroupName="_cmiodalassistants", ProcessType="Interactive",
    ThrottleInterval=5,
)
PLUGIN = "System/Library/Frameworks/CoreMediaIO.framework/Versions/A/Resources/AppleH6CameraInterface.plugin"
PLUGIN_FACTORY = "6A1F0C2E-00F6-4A81-9F00-4836A8F1F600"
PLUGIN_INFO = dict(
    CFBundleDevelopmentRegion="English", CFBundleExecutable="AppleH6CameraInterface",
    CFBundleIdentifier="com.apple.cmio.DAL.AppleH6CameraInterface", CFBundleInfoDictionaryVersion="6.0",
    CFBundleName="Apple Camera", CFBundlePackageType="BNDL", CFBundleShortVersionString="1.0", CFBundleVersion="1",
    CFPlugInFactories={PLUGIN_FACTORY: "AppleH6CameraInterfaceNewPlugIn"},
    CFPlugInTypes={"30010C1C-93BF-11D8-8B5B-000A95AF9C6A": [PLUGIN_FACTORY]},   # kCMIOHardwarePlugInTypeID
    CMIOHardwareAssistantServiceNames=[SERVICE],
    CMIOHardwarePlugInLazyLoadingInfo=[dict(IONameMatch="isp,s5l8960x", IOProviderClass="AppleARMIODevice")],
)
CLANG = ["clang", "-arch", "arm64", "-mmacosx-version-min=12.0", "-O2"]


def work_dir(ctx):
    return Path(ctx.wk("macos-camera"))


def _read_entitlements(path):
    """读取 Mach-O 内嵌 XML 权限；宿主机 codesign 报 invalid blob 时直接从 LC_CODE_SIGNATURE 提取。"""
    import struct
    raw = ios_binary.entitlements(path)
    if raw:
        return plistlib.loads(raw)
    data = Path(path).read_bytes()
    ncmds = struct.unpack_from("<I", data, 16)[0]
    off = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == 0x1d:  # LC_CODE_SIGNATURE
            cs_off, cs_size = struct.unpack_from("<II", data, off + 8)
            cs = data[cs_off:cs_off + cs_size]
            _, _, count = struct.unpack_from(">III", cs, 0)
            for i in range(count):
                _, boff = struct.unpack_from(">II", cs, 12 + i * 8)
                bmagic, blen = struct.unpack_from(">II", cs, boff)
                if bmagic == 0xfade7171:
                    return plistlib.loads(cs[boff + 8:boff + blen])
        off += cmdsize
    raise ValueError(f"无法读取权限 plist：{path}")


def _build_host_binaries(mac, root):
    """编译并签名 appleh6camerad、launchd plist 与 AppleH6CameraInterface.plugin，返回 cdhash 列表。"""
    here = Path(__file__).parent
    daemon = root / DAEMON
    daemon.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *CLANG, "-fobjc-arc",
        *(f for n in ("Foundation", "CoreMedia", "CoreVideo", "IOSurface", "Accelerate") for f in ("-framework", n)),
        str(here / "appleh6camerad.m"), "-o", str(daemon),
    ], check=True)
    rights = _read_entitlements(mac / H13_DAEMON)
    clients = rights.setdefault("com.apple.security.iokit-user-client-class", [])
    if H6_USER_CLIENT not in clients:
        clients.append(H6_USER_CLIENT)
    hashes = [ios_binary.sign(daemon, plistlib.dumps(rights), DAEMON_ID)]

    (root / LAUNCHD).parent.mkdir(parents=True, exist_ok=True)
    (root / LAUNCHD).write_bytes(plistlib.dumps(LAUNCHD_PLIST))

    contents = root / PLUGIN / "Contents"
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(PLUGIN_INFO))
    subprocess.run([
        *CLANG, "-bundle", "-Wno-deprecated-declarations",
        *(f for n in ("CoreFoundation", "CoreMediaIO", "CoreMedia", "CoreVideo", "IOSurface")
          for f in ("-framework", n)),
        str(here / "camera_plugin.c"), "-o", str(contents / "MacOS/AppleH6CameraInterface"),
    ], check=True)
    hashes.append(ios_binary.sign(root / PLUGIN))
    return hashes


CAMERA_VERSION = "n71m-h6isp-v3"


def _cdhash_sha256(path):
    import re
    out = subprocess.run(["codesign", "-d", "-vvvv", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"CandidateCDHash sha256=([0-9a-f]{40})", out)
    if not m:
        raise ValueError(f"无法读取 cdhash：{path}\n{out[:300]}")
    return m.group(1)


def _mac_path(path, target, own):
    if path in own or path in target:
        return path
    directory, name = path.rsplit("/", 1)
    if directory.endswith(".framework"):
        for version in "AC":
            candidate = f"{directory}/Versions/{version}/{name}"
            if candidate in target:
                return candidate
    raise ValueError(f"macOS 没有 {path} 的对应库")


def build(ctx):
    """返回 (覆盖层根目录, cdhash 列表)；已生成且版本一致则复用。"""
    work = work_dir(ctx)
    report = work / "camera.json"
    root = work / "root"
    h6_bin = root / H6ISP.lstrip("/")
    existing_calibs = sorted((root / CALIB_DIR).glob("adc-*.bin.gz")) if (root / CALIB_DIR).is_dir() else []

    if report.exists() and h6_bin.is_file():
        meta = json.loads(report.read_text())
        if meta.get("version") == CAMERA_VERSION:
            return root, meta["cdhashes"]
        if existing_calibs:
            mac = Path(ctx.mount_userland())
            log.log("更新 N71m 摄像头守护进程与 DAL 插件（复用已提取的 H6ISP）…")
            hashes = _build_host_binaries(mac, root)
            hashes.append(_cdhash_sha256(h6_bin))
            report.write_text(json.dumps({
                "version": CAMERA_VERSION,
                "cdhashes": hashes,
                "calibrations": [p.name for p in existing_calibs],
            }, indent=1) + "\n")
            return root, hashes

    from patches.lib.userland.dsc_derive.toolchain import setup
    setup()
    from patches.lib.userland.dsc_derive import derive
    from patches.lib.userland.dsc_derive.cache import CacheIndex

    ios = Path(ctx.mount_rootfs(ctx.native))
    mac = Path(ctx.mount_userland())
    shutil.rmtree(work, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)

    # 1. 镜头校准表：拷贝 H6ISPServices.framework 下全部 adc-*.bin.gz
    src_calib = ios / CALIB_DIR
    calib_files = sorted(src_calib.glob("adc-*.bin.gz")) if src_calib.is_dir() else []
    if not calib_files:
        raise FileNotFoundError(f"原机 iOS rootfs 未找到 H6ISP 校准表：{src_calib}/adc-*.bin.gz")
    dst_calib = root / CALIB_DIR
    dst_calib.mkdir(parents=True, exist_ok=True)
    for item in calib_files:
        shutil.copyfile(item, dst_calib / item.name)

    # 2. 编译守护进程 + DAL 插件 + launchd plist
    log.log("构建 N71m 摄像头组件（H6ISP + appleh6camerad + DAL 插件）…")
    hashes = _build_host_binaries(mac, root)

    # 3. 从 iOS 15.8.2 DSC 派生 H6ISP.mediacapture 到 macOS 12.6
    tool = derive.extractor(work)
    with CacheIndex(ios / IOS_CACHE) as source, CacheIndex(mac / MAC_CACHE) as target:
        if H6ISP not in source.images:
            raise ValueError(f"原机 iOS DSC 缺少 {H6ISP}")
        own, real = {H6ISP}, set(target.images)
        mapping = {dep: _mac_path(dep, real, own)
                   for dep in (l["path"] for l in source.images[H6ISP].loads)}
        for dep, path in mapping.items():
            if dep not in real and dep not in own:
                target.images[dep] = target.images[path]
        extracted = derive.extract(ios / IOS_CACHE, tool, H6ISP, work / "extracted")
        entry = derive.build_one(H6ISP, extracted, work / "libraries", work, source, target,
                                 derive.Resolver(source), nearest_export=True, skip_sections=H6ISP_SKIP)
        binary = root / H6ISP.lstrip("/")
        binary.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / "libraries" / H6ISP.lstrip("/"), binary)
        moved = {p: p for p in entry["runtime"].get("moved_to", ())}
        ios_binary.retarget(binary, {**moved, **mapping, H6ISP: H6ISP})
        binary.chmod(0o755)
        hashes.append(ios_binary.sign(binary))

    report.write_text(json.dumps({
        "version": CAMERA_VERSION,
        "cdhashes": hashes,
        "calibrations": [p.name for p in calib_files],
    }, indent=1) + "\n")
    return root, hashes


def cdhashes(ctx):
    """TrustCache 用：[(cdhash_hex, 类型=2/sha256)]。"""
    return [(h, 2) for h in build(ctx)[1]]
