"""N71m 单扬声器 DSP 调音：1Ch 单声道、-12 dB 安全衰减、200 Hz 高通、初始音量 -20 dB。"""
from core.patch import Patch


class SpeakerDsp(Patch):
    id = "rootfs.speaker_dsp"
    layer = "rootfs"
    role = "overlay"
    feature = "macos"
    requires = ("rootfs.macos_userland",)
    note = "扬声器调音（MacAudio.driver 的 Generic 1Ch 单声道配置）：200 Hz 高通、-12 dB 安全余量、初始音量 -20 dB；kc.audio_controls 靠它出声"

    checkpoint_version = "n71m-mono-hp200-v1"

    def replaces(self, ctx):
        from patches.device.n71m.macos12.impl.rootfs.speaker_dsp import FILES
        return list(FILES)

    def apply(self, ctx, art=None):
        from patches.device.n71m.macos12.impl.rootfs.speaker_dsp import build
        root = build(ctx)
        ctx.installation.mount_system()
        ctx.ssh.deploy_path(str(root), "/mnt6", uid=0, gid=0)
        ctx.ssh.sync()
