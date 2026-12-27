"""N71m（iPhone 6s / BCM4350C5）蓝牙用户态修复：原机 BlueTool + UART 软链 + H4:POSIX + 沙盒与波特率。

n71m 设备树已有 dt.bluetooth_uart（/arm-io/uart1/bluetooth compatible 加 BLTH），但用户态缺以下 6 项：
1. usr/sbin/BlueTool：换成 iOS 15.8.2 原机版（内嵌 BCM4350C5 固件与开机脚本），关闭 UART 睡眠模式
   （bcm -s 0x01,… → 0x00,…，避免 macOS 不操作 /dev/btwake 导致芯片沉睡不应答 HCI Reset），
   改写为 macOS 12 平台并保留原权限重签，cdhash 并入 boot_TC.img4；
2. com.refract.bluetooth-uart.plist：开机建软链 /dev/cu.BLTH -> /dev/uart.bluetooth；
3. com.apple.bluetoothd.plist：加环境变量 BT_HCI_TRANSPORT=H4:POSIX；
4. usr/share/sandbox/bluetoothd.sb：放行解析后的真实设备节点 /dev/uart.bluetooth；
5. Library/Preferences/com.apple.BTStack.plist：按本机 product（iPhone8,1）指定波特率 115200；
6. IOHIDFamily.kext/PlugIns -> Contents/PlugIns 软链，让蓝牙 HID 键鼠的 IOHIDLib 能正常加载。
"""
import json
import plistlib
import shutil
from pathlib import Path

from core import log
from core.context import REPO
from patches.lib.userland.dsc_derive.cache import CacheIndex
from patches.system.macos12.impl.rootfs import ios_binary

MAC_CACHE = "System/Library/dyld/dyld_shared_cache_arm64e"
BLUETOOL = "usr/sbin/BlueTool"
BT_LINK = "System/Library/LaunchDaemons/com.refract.bluetooth-uart.plist"
BT_DAEMON = "System/Library/LaunchDaemons/com.apple.bluetoothd.plist"
BT_SANDBOX = "usr/share/sandbox/bluetoothd.sb"
BT_STACK = "Library/Preferences/com.apple.BTStack.plist"
BT_TRANSPORT = "H4:POSIX"
BT_BAUD = "115200"
BT_SANDBOX_RULE = '\n(allow file-read* file-write-data file-ioctl\n(literal "/dev/uart.bluetooth"))\n'
BT_LINK_PLIST = dict(
    Label="com.refract.bluetooth-uart", RunAtLoad=True,
    ProgramArguments=["/bin/ln", "-sf", "/dev/uart.bluetooth", "/dev/cu.BLTH"],
)
# 关闭 BlueTool 内嵌脚本的 UART 低功耗睡眠（mode 0x01 -> 0x00），防止 BT_WAKE 未拉高时芯片无响应
BT_SLEEP_PATCHES = (
    (b"bcm -s 0x01,0x00,0x00,0x01,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x01",
     b"bcm -s 0x00,0x00,0x00,0x01,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x01"),
    (b"bcm -s 0x01,0x00,0x00,0x01,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x00",
     b"bcm -s 0x00,0x00,0x00,0x01,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x00"),
)
HIDLIB_LINK = ("System/Library/Extensions/IOHIDFamily.kext/PlugIns", "Contents/PlugIns")
REPLACED = (BLUETOOL, BT_DAEMON, BT_SANDBOX)


def work_dir(ctx):
    return Path(ctx.wk("macos-bluetooth"))


def _locate_bluetool(ctx):
    """优先取当前设备的 donor 快照，避免离线构建反复挂载 iOS DMG；找不到再挂载原生 iOS rootfs。"""
    if ctx.donor_dir:
        p = Path(ctx.donor_dir) / BLUETOOL
        if p.is_file():
            return p
    state_hits = sorted(Path(REPO, "state", ctx.t["device"]["id"]).glob(f"**/donors/*/{BLUETOOL}"))
    if state_hits:
        return state_hits[-1]
    return Path(ctx.mount_rootfs(ctx.native)) / BLUETOOL


def build(ctx):
    """返回 (覆盖层根目录, cdhash 列表)；已生成则复用。"""
    work = work_dir(ctx)
    report = work / "bluetooth.json"
    if report.exists() and (work / "root" / BLUETOOL).is_file():
        return work / "root", json.loads(report.read_text())["cdhashes"]

    src_bt = _locate_bluetool(ctx)
    mac = Path(ctx.mount_userland())
    shutil.rmtree(work, ignore_errors=True)
    root = work / "root"
    root.mkdir(parents=True, exist_ok=True)

    log.log(f"构建 N71m 蓝牙用户态（原机 BlueTool + H4:POSIX + UART 软链）…")

    # 1. 原机 BlueTool：关 UART 睡眠、改写 macOS 12 依赖与平台、保留权限重签
    dst_bt = root / BLUETOOL
    dst_bt.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src_bt, dst_bt)
    entitlements = ios_binary.entitlements(src_bt)
    for old, new in BT_SLEEP_PATCHES:
        ios_binary.replace_cstring(dst_bt, old, new)
    with CacheIndex(mac / MAC_CACHE) as target:
        real = set(target.images)
        def _mac_path(p):
            if p in real:
                return p
            d, n = p.rsplit("/", 1)
            if d.endswith(".framework"):
                for v in "AC":
                    cand = f"{d}/Versions/{v}/{n}"
                    if cand in real:
                        return cand
            raise ValueError(f"macOS 没有 {p} 的对应库")
        mapping = {p: _mac_path(p) for p in ios_binary.loads(dst_bt)}
    ios_binary.retarget(dst_bt, mapping)
    dst_bt.chmod(0o755)
    hashes = [ios_binary.sign(dst_bt, entitlements)]

    # 2. /dev/cu.BLTH -> /dev/uart.bluetooth 启动软链
    (root / BT_LINK).parent.mkdir(parents=True, exist_ok=True)
    (root / BT_LINK).write_bytes(plistlib.dumps(BT_LINK_PLIST))

    # 3. bluetoothd 强制走 H4:POSIX 串口传输
    daemon = plistlib.loads((mac / BT_DAEMON).read_bytes())
    daemon.setdefault("EnvironmentVariables", {})["BT_HCI_TRANSPORT"] = BT_TRANSPORT
    (root / BT_DAEMON).parent.mkdir(parents=True, exist_ok=True)
    (root / BT_DAEMON).write_bytes(plistlib.dumps(daemon))

    # 4. bluetoothd 沙盒放行 /dev/uart.bluetooth
    (root / BT_SANDBOX).parent.mkdir(parents=True, exist_ok=True)
    sb_text = (mac / BT_SANDBOX).read_text()
    if "/dev/uart.bluetooth" not in sb_text:
        sb_text += BT_SANDBOX_RULE
    (root / BT_SANDBOX).write_text(sb_text)

    # 5. com.apple.BTStack 波特率 115200
    (root / BT_STACK).parent.mkdir(parents=True, exist_ok=True)
    product = ctx.t["device"]["product"]
    (root / BT_STACK).write_bytes(plistlib.dumps({product: {"BaudRate": BT_BAUD}}))

    # 6. IOHIDLib 软链（蓝牙 HID 键鼠需要）
    hid_link = root / HIDLIB_LINK[0]
    hid_link.parent.mkdir(parents=True, exist_ok=True)
    hid_link.symlink_to(HIDLIB_LINK[1])

    report.write_text(json.dumps({"cdhashes": hashes, "product": product}, indent=1) + "\n")
    return root, hashes


def cdhashes(ctx):
    """TrustCache 用：[(cdhash_hex, 类型=2/sha256)]。"""
    return [(h, 2) for h in build(ctx)[1]]
