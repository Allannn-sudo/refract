"""N71m 装 macOS 的收尾：原机固件、SEP 固件与票据、出厂数据、首次启动设置。"""
import os

from core import log
from core.apfs import Apfs
from core.patch import Patch

ISC_CURRENT = "/mnt6/System/Volumes/iSCPreboot/SFR/current"
FACTORY = "/System/Volumes/Hardware/FactoryData/System/Library/Caches"
HW_MNT = "/mnt9"
HARDWARE_ROLE = 0x140


class Finish(Patch):
    id = "rootfs.finish"
    layer = "rootfs"
    role = "finalize"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "原机固件、出厂数据、SEP 固件与票据放 iSCPreboot 路径，首次启动设置"

    def apply(self, ctx, art=None):
        from patches.system.macos12.impl.rootfs import firstboot
        installation = ctx.installation
        installation.mount_system()
        session = ctx.ssh

        firmware = os.path.join(ctx.donor_dir, "usr/share/firmware")
        if os.path.isdir(firmware):
            session.deploy_path(firmware, "/mnt6/usr/share/firmware", uid=0, gid=0)
        else:
            log.log("donor 快照没有 usr/share/firmware，跳过原机固件拷贝")

        # 出厂数据（Touch ID 校准等）：按 role=Hardware（0x140）定位，避免硬编码编号误挂到 xART
        hardware = Apfs(ctx).slice_by_role(HARDWARE_ROLE)
        target = f"{HW_MNT}/FactoryData/System/Library/Caches/com.apple.factorydata"
        if hardware and session.sh(
                f"test -b /dev/disk0s1s{hardware} && echo yes || true", check=False).strip() == b"yes":
            session.sh(f"mkdir -p {HW_MNT}")
            session.mount(hardware, HW_MNT, ro=True)
            try:
                if session.sh(f'test -d "{target}" && echo yes || true', check=False).strip() == b"yes":
                    session.sh(f"mkdir -p /mnt6{FACTORY}")
                    session.sh(f'cp -Rp "{target}" /mnt6{FACTORY}/')
            finally:
                session.umount(HW_MNT)

        session.sh(f"mkdir -p {ISC_CURRENT} /mnt6/System/Volumes/xarts")
        session.deploy_path(session.build_sep_firmware(), f"{ISC_CURRENT}/sep-firmware.img4")
        session.deploy_path(ctx.im4m(), f"{ISC_CURRENT}/apticket.der")
        session.sh("/usr/sbin/chown -R 0:0 /mnt6/System/Volumes/iSCPreboot && "
                   f"chmod 644 {ISC_CURRENT}/sep-firmware.img4 {ISC_CURRENT}/apticket.der")

        # WindowServer 沙盒放行 iOS 触控驱动用户客户端与属性写入（与 t7001/macos12 保持一致）
        ws_sb = "/mnt6/System/Library/Sandbox/Profiles/com.apple.WindowServer.sb"
        ws_rule = ('\n;; refract: iOS 内核的触摸屏驱动\n'
                   '(allow iokit-open (iokit-registry-entry-class "AppleMultitouchSPIUserClient"))\n'
                   '(allow iokit-set-properties (iokit-registry-entry-class "AppleMultitouchN1SPI"))\n')
        session.sh(f'if [ -f "{ws_sb}" ] && ! grep -q "AppleMultitouchSPIUserClient" "{ws_sb}"; then '
                   f'cat >> "{ws_sb}"; fi', data=ws_rule.encode())

        # 关闭 CoreAnimation Display ICC 下发，避免 AppleMobileADBE0 报 0xE00002C7
        import plistlib
        ca_prefs = "/mnt6/Library/Preferences/com.apple.coreanimation.plist"
        session.sh(f'mkdir -p /mnt6/Library/Preferences && cat > "{ca_prefs}" && '
                   f'/usr/sbin/chown 0:0 "{ca_prefs}" && chmod 644 "{ca_prefs}"',
                   data=plistlib.dumps({"CAEnableDisplayICC": False}, fmt=plistlib.FMT_BINARY))

        firstboot.prepare(ctx, hardware)
        if not (ctx.t.get("volumes") or {}).get("single_volume"):
            firstboot.init_data(ctx)
        session.sync()
