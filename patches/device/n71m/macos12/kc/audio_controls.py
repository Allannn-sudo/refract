"""N71m iOS 音频设备的 IOAudio2 控件与实体音量键修复。"""
import os

from core import log
from core.patch import Patch

SPEAKER_DSP = "rootfs.speaker_dsp"


def missing_tuning(ctx):
    """目标系统已经装好、却没跑过 rootfs.speaker_dsp：新内核配旧系统，喇叭没有声音。"""
    done = lambda name: os.path.exists(os.path.join(ctx.wk(".checkpoints"), name))
    return bool((ctx.slot or {}).get("installed")) and not done(SPEAKER_DSP)


class AudioControls(Patch):
    id = "kc.audio_controls"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "音频控件与音量键：喇叭交给 MacAudio.driver 做数字音量、耳机音量修正、AppleM68Buttons 补 Consumer Control"

    @property
    def checkpoint_version(self):
        from patches.device.n71m.macos12.impl.kc.audio_controls import source_digest
        return source_digest()

    def apply(self, ctx, art):
        from patches.device.n71m.macos12.impl.kc.audio_controls import build
        if missing_tuning(ctx):
            log.warn(f"设备上的系统还没有 {SPEAKER_DSP} 的调音文件：先跑一次 patch-rootfs，否则这个内核启动后喇叭没有声音")
        return build(ctx, art)
