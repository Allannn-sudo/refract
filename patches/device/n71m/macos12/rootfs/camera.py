"""N71m 前后置摄像头：H6ISP.mediacapture + appleh6camerad + CMIO DAL 插件。"""
from core.patch import Patch


class Camera(Patch):
    id = "rootfs.camera"
    layer = "rootfs"
    role = "overlay"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "N71m 前后置摄像头（iOS 15.8.2 H6ISP.mediacapture + appleh6camerad + AppleH6CameraInterface.plugin）"

    checkpoint_version = "n71m-h6isp-v3"

    def replaces(self, ctx):
        from patches.device.n71m.macos12.impl.rootfs.camera import LAUNCHD
        return [LAUNCHD]

    def apply(self, ctx, art=None):
        from patches.device.n71m.macos12.impl.rootfs.camera import build
        root, _ = build(ctx)
        ctx.installation.mount_system()
        ctx.ssh.deploy_path(str(root), "/mnt6", uid=0, gid=0)
        ctx.ssh.sync()
