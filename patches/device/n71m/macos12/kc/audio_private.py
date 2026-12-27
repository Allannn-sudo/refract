"""iOS 音频驱动的附属通路设备对 macOS 隐藏（"is private"）。

移植自 t7001/macos12/kc/audio_private.py，已在 N71m 19H384 内核核验：
AppleVoiceAudio 与 AppleBluetoothVoice 在 __PRELINK_INFO 中各恰好出现一次。
"""
from core.patch import Patch
from patches.lib.kernel.image import Kernel

PERSONALITIES = (b"<key>AppleVoiceAudio</key><dict>", b"<key>AppleBluetoothVoice</key><dict>")
PRIVATE = b"<key>is private</key><true/>"


class AudioPrivate(Patch):
    id = "kc.audio_private"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "音频附属通路（Voice / Bluetooth Voice）在 macOS 设备列表里隐藏"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        xml = kernel.xml
        for key in PERSONALITIES:
            if xml.count(key) != 1:
                raise ValueError(f"{key.decode()} 结构变化")
            at = xml.index(key) + len(key)
            xml = xml[:at] + PRIVATE + xml[at:]
        seg = next(s for s in kernel.segs if s["name"] == "__PRELINK_INFO")
        if len(xml) > seg["fs"]:
            raise ValueError("prelink plist 超出段")
        data = bytearray(kernel.data)
        data[seg["fo"]:seg["fo"] + seg["fs"]] = xml.ljust(seg["fs"], b"\0")
        out = ctx.wk("kc.audio-private.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
