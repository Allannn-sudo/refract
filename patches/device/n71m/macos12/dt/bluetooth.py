"""蓝牙节点 compatible 加 "BLTH"：让 macOS bluetoothd 走 UART。

macOS bluetoothd 的 FindTransportType 按 IOKit 名字匹配选传输方式（"BLTH" → UART；
缺省走 PCIe 等 AppleConvergedIPCControl 90 秒后失败重启，连带阻塞 Language Chooser 等启动探测）。
n71m 的蓝牙节点在 /arm-io/uart1/bluetooth，原 compatible 为 "bluetooth,n88"。
"""
import json
import subprocess
from pathlib import Path

from core.patch import Patch
from core.tools import run
from patches.lib.devicetree import find_node_by_path, load_jsonc

NODE = ["arm-io", "uart1", "bluetooth"]
COMPATIBLE = ("bluetooth,n88", "BLTH")


class BluetoothUART(Patch):
    id = "dt.bluetooth_uart"
    layer = "dt"
    role = "transform"
    feature = "macos"
    requires = ("dt.n71m_base",)
    note = "蓝牙节点 compatible 加 BLTH（macOS bluetoothd 走 UART）"

    def apply(self, ctx, art):
        path = Path(ctx.wk("DeviceTree.jsonc"))
        path.write_bytes(subprocess.run([ctx.tool("devicetree-parse"), str(art)], check=True,
                                        capture_output=True).stdout)
        tree = load_jsonc(path)
        node = find_node_by_path(tree["device-tree"], NODE)
        if node is None:
            raise ValueError("DeviceTree 缺少 /" + "/".join(NODE))
        prop = next(item for item in node if isinstance(item, dict) and item.get("name") == "compatible")
        prop.update(disp=4, value="".join(f"{c}\\x00" for c in COMPATIBLE),
                    length=sum(len(c) + 1 for c in COMPATIBLE))
        path.write_text(json.dumps(tree, ensure_ascii=False, indent=2) + "\n")
        output = ctx.wk("DeviceTree.bluetooth.raw")
        run([ctx.tool("devicetree-repack"), str(path), output])
        return output
