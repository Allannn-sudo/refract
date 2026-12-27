"""N71m AGXMetalA9 析构空指针修复：解决 Safari/WebContent 探测 Metal 时崩溃重载。"""
from core.patch import Patch


class AgxNullFix(Patch):
    id = "rootfs.agx_nullfix"
    layer = "rootfs"
    role = "overlay"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "N71m AGXMetalA9 析构空指针修复（修复 Safari WebContent prewarmGPU 崩溃重载）"

    checkpoint_version = "n71m-agx-nullfix-v3"

    def replaces(self, ctx):
        from patches.device.n71m.macos12.impl.rootfs.agx_nullfix import TARGET_REL
        return [TARGET_REL]

    def apply(self, ctx, art=None):
        from patches.device.n71m.macos12.impl.rootfs.agx_nullfix import build
        root, _ = build(ctx)
        ctx.installation.mount_system()
        ctx.ssh.deploy_path(str(root), "/mnt6", uid=0, gid=0)
        ctx.ssh.sync()
