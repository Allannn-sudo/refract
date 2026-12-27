"""几套系统并存时开机挂对 System/Data（原因与做法见 patches/shared/impl/rootfs/mount_volumes.py）。"""
from core.overlay import SourceItem, SourceOverlay
from patches.shared.impl.rootfs.mount_volumes import build, patched


class MountVolumes(SourceOverlay):
    id = "rootfs.mount_volumes"
    feature = "core"
    versions = ("ios13", "ios14", "ios15", "ios16", "ios17")
    note = "mount 按设备树写明的卷挂载，装了几套系统也能开机"

    def items_for(self, ctx):
        return [SourceItem(source="patch:mount-volumes", dest=path, op="patch", depends_on_signing=True,
                           mode=0o755, uid=0, gid=0) for path in patched(ctx.t["build"])]

    def patch(self, ctx, name, item):
        return build(ctx, item.dest)
