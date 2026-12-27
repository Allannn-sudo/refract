"""N71m 3D Touch 触控插件：单指原地重压弹出 macOS 右键菜单，同步上报归一化压感。"""
from core.patch import Patch


class Touch3DTouch(Patch):
    id = "rootfs.touch_3dtouch"
    layer = "rootfs"
    role = "overlay"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "N71m 3D Touch 触控插件（单指原地重压触发右键菜单 + 压感上报）"

    checkpoint_version = "n71m-3dtouch-v2"

    def replaces(self, ctx):
        from patches.device.n71m.macos12.impl.rootfs.touch_3dtouch import PLUGIN_REL
        return [PLUGIN_REL]

    def apply(self, ctx, art=None):
        from patches.device.n71m.macos12.impl.rootfs.touch_3dtouch import build
        root, _ = build(ctx)
        ctx.installation.mount_system()
        ctx.ssh.deploy_path(str(root), "/mnt6", uid=0, gid=0)
        ctx.ssh.sync()
