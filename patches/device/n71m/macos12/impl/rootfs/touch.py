"""Mac 触摸插件。面板尺寸是原生竖屏像素，未指定时保留 J81 的滚动手感。"""
import plistlib
import subprocess
from pathlib import Path


MT_PLUGIN = "System/Library/Extensions/AppleMultitouchSPI.kext/PlugIns/MultitouchHID.plugin"
MT_MAC_PLUGIN = "System/Library/Extensions/AppleMultitouchDriver.kext/Contents/PlugIns/MultitouchHID.plugin"
MT_PROXY_FACTORY = "5F1C2E7A-3B4D-4E8F-9A10-2B3C4D5E6F70"
HID_TYPE = "0516B563-B15B-11DA-96EB-0014519758EF"


def compile_plugin(output, display=None):
    flags = []
    if display:
        flags = [f"-DPANEL_WIDTH={display['width']}", f"-DPANEL_HEIGHT={display['height']}"]
    subprocess.run(["clang", "-arch", "arm64", "-mmacosx-version-min=12.0", "-O2", "-bundle",
                    "-framework", "CoreFoundation", "-framework", "IOKit", *flags,
                    str(Path(__file__).with_name("touch_plugin.c")), "-o", str(output)], check=True)


def build_bundle(mac, root, display=None):
    """保留 Monterey 的插件布局，给代理分配独立的 CFPlugIn 工厂，避免撞上系统妙控板插件。"""
    plugin = root / MT_PLUGIN / "Contents"
    (plugin / "MacOS").mkdir(parents=True)
    info = plistlib.loads((mac / MT_MAC_PLUGIN / "Contents/Info.plist").read_bytes())
    if info["CFBundleExecutable"] != "MultitouchHID":
        raise ValueError("Monterey 触控插件结构变化")
    info["CFBundleIdentifier"] = "com.refract.MultitouchHID.touch"
    info["CFPlugInFactories"] = {MT_PROXY_FACTORY: "IOHIDPlugInFactory"}
    info["CFPlugInTypes"] = {HID_TYPE: [MT_PROXY_FACTORY]}
    (plugin / "Info.plist").write_bytes(plistlib.dumps(info))
    compile_plugin(plugin / "MacOS/MultitouchHID", display)
    return plugin.parent
