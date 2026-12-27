"""N71m 蓝牙用户态修复：原机 BlueTool（关 UART 睡眠）+ H4:POSIX + /dev/cu.BLTH 软链 + 沙盒与波特率。"""
from core.patch import Patch


class Bluetooth(Patch):
    id = "rootfs.bluetooth"
    layer = "rootfs"
    role = "overlay"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "N71m 蓝牙用户态（原机 BlueTool 关睡眠 + H4:POSIX + /dev/cu.BLTH 软链 + 沙盒与 115200 波特率）"

    checkpoint_version = "n71m-bt-uart-v1"

    def replaces(self, ctx):
        from patches.device.n71m.macos12.impl.rootfs.bluetooth import REPLACED
        return list(REPLACED)

    def apply(self, ctx, art=None):
        from patches.device.n71m.macos12.impl.rootfs.bluetooth import build
        root, _ = build(ctx)
        ctx.installation.mount_system()
        ctx.ssh.deploy_path(str(root), "/mnt6", uid=0, gid=0)
        ctx.ssh.sync()
