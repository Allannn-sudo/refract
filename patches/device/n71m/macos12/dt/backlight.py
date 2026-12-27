"""N71m 背光节点加 force-brightness-control：让 macOS 亮度滑块下发到 AppleARMBacklight。

亮度链路 corebrightnessd → SkyLight → QuartzCore → IOMobileFramebufferSwapSetBrightness →
BrightnessControl 的 BCAppleBacklightBrtControl -setNits:error:。setNits 入口要求背光服务或父节点带
dfr-brightness-control / force-brightness-control，否则直接返回 NO，不发 IOKit。
n71m 设备树的 /backlight 节点已有 use-AAB-architecture = 1，追加 force-brightness-control = 1 即可生效。
"""
import json
import subprocess
from pathlib import Path

from core.patch import Patch
from core.tools import run
from patches.lib.devicetree import add_prop, find_node_by_path, load_jsonc

NODE = ["backlight"]


class BacklightForceControl(Patch):
    id = "dt.backlight_force_control"
    layer = "dt"
    role = "transform"
    feature = "macos"
    requires = ("dt.bluetooth_uart",)
    note = "背光节点加 force-brightness-control（macOS 显示亮度滑块生效）"

    def apply(self, ctx, art):
        path = Path(ctx.wk("DeviceTree.jsonc"))
        path.write_bytes(subprocess.run([ctx.tool("devicetree-parse"), str(art)], check=True,
                                        capture_output=True).stdout)
        tree = load_jsonc(path)
        node = find_node_by_path(tree["device-tree"], NODE)
        if node is None:
            raise ValueError("DeviceTree 缺少 /" + "/".join(NODE))
        add_prop(node, "force-brightness-control", 1, 4, 1)
        path.write_text(json.dumps(tree, ensure_ascii=False, indent=2) + "\n")
        output = ctx.wk("DeviceTree.backlight.raw")
        run([ctx.tool("devicetree-repack"), str(path), output])
        return output
