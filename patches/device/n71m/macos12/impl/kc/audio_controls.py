"""N71m iOS 音频设备的 IOAudio2 控件与实体音量键修复。

移植自 t7001/macos12/impl/kc/audio_controls.py，全部 7 处挂钩点与 3 个符号均已在 N71m 19H384 内核核验。
CS42L71 的输入音量控件（368）原生范围已为 -6..+32 dB（0.5 dB/档，76 档），不需要 CS42L81 的 WORDS 范围改写。
"""
import hashlib
import struct
from pathlib import Path

from patches.lib.kernel import kcc
from patches.lib.kernel.cave import allocate_prelink
from patches.lib.kernel.image import Kernel

IMPL = Path(__file__).parent
NOP = 0xd503201f

SITES = {
    # AppleEmbeddedAudioDevice publishControls：ldr x8, [x19]（随后 setProperty("controls", x20)）
    "spk_publish": (0xfffffff0060b3ab8, 0xf9400268),
    # AppleEmbeddedAudioDevice init 末尾：设完 device UID / device name 之后的 ldr x8, [x19]
    "spk_init": (0xfffffff0060b25e0, 0xf9400268),
    # IOAudio2Device 发布流：setProperty("output streams") 后的 ldr x8, [x19]（随后 setProperty("input streams")）
    "streams_a": (0xfffffff006094828, 0xf9400268),
    # IOAudio2Device 流重发布：setProperty("input streams", x20) 前的 ldr x8, [x21]
    "streams_b": (0xfffffff0060986d8, 0xf94002a8),
    # AppleEmbeddedAudioDevice::setControlValue 入口（IOAudio2Device vtable +0x5a0）：sub sp, sp, #0x70
    "spk_set": (0xfffffff0060b6c74, 0xd101c3ff),
    # IOAudio2Device 插拔处理：改完 jack 控件值、通知 HAL（vt+0x590）前的 ldr x8, [x19]
    "jack": (0xfffffff0060b5bf4, 0xf9400268),
    # IOHIDEventService::start：getDeviceUsagePairs 返回后、setProperty("DeviceUsagePairs") 前的 mov x2, x0（音量键）
    "hid_pairs": (0xfffffff005bd9884, 0xaa0003e2),
}

SYMBOLS = {
    "REQUEST_CONFIG_CHANGE": 0xfffffff005e053fc,
    "SET_CONTROL_VALUES": 0xfffffff0060b6d8c,
    "PUBLISH_CONTROLS": 0xfffffff0060b3a08,
}


def source_digest():
    digest = hashlib.sha256()
    for name in ("audio_controls.py", "audio_controls.c", "audio_controls.S"):
        digest.update((IMPL / name).read_bytes())
    return digest.hexdigest()[:16]


def _b(pc, target):
    delta = target - pc
    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
        raise ValueError(f"branch out of range: {pc:#x}->{target:#x}")
    return 0x14000000 | ((delta >> 2) & 0x3ffffff)


def build(ctx, art):
    kernel = Kernel(art)
    for name, (site, word) in SITES.items():
        if struct.unpack_from("<I", kernel.data, kernel.offset(site, 4))[0] != word:
            raise ValueError(f"{name} @ {site:#x} 原指令不符")
    symbols = {k.lstrip("_"): v for k, v in kernel.symbols().items()}
    symbols.update(SYMBOLS)
    work = Path(ctx.wk("audio_controls"))
    objs = kcc.compile_sources([IMPL / "audio_controls.c", IMPL / "audio_controls.S"], work)
    code, data_size, _ = kcc.link(objs, 0xfffffff000000000, 0, symbols)
    if data_size:
        raise ValueError("音频控件代码不应有可写状态")
    base = allocate_prelink(kernel, len(code))
    code, _, labels = kcc.link(objs, base, 0, symbols)
    code = bytearray(code)
    labels = {k.lstrip("_"): v for k, v in labels.items()}

    def put(label, word):
        at = labels[label] - base
        if struct.unpack_from("<I", code, at)[0] != NOP:
            raise ValueError(f"占位 {label} 不是 NOP")
        struct.pack_into("<I", code, at, word)

    data = bytearray(kernel.data)
    for name, (site, word) in SITES.items():
        put(f"hk_{name}_orig", word)
        put(f"hk_{name}_back", _b(labels[f"hk_{name}_back"], site + 4))
        struct.pack_into("<I", data, kernel.offset(site, 4), _b(site, labels[f"hk_{name}"]))
    off = kernel.offset(base, len(code))
    data[off:off + len(code)] = code
    out = ctx.wk("kc.audio-controls.raw")
    with open(out, "wb") as f:
        f.write(data)
    return out
