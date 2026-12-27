"""N71m 单扬声器 DSP 调音：以 macOS 自带的 Generic 1Ch 配置为底修改，给 MacAudio.driver 用。

iPhone 6s（N71m）底部为单颗扬声器（CS35L19）：
- GenericDSPDatabase.plist：保留 48k - General - 1Ch 并去掉 hwch 条件（coreaudiod 在 iOS 驱动上查不到 hwch），
  其余模式统一改用 numChansOut = "1" 且 Diagnostic 同样走 builtin_speaker_out.dspg；
- builtin_speaker_out.dspg：保留原版的立体声混单声道（split -> Sum -> ChannelCopier -> 1Ch）；
- builtin_speaker_out_2ch.austrip：保留 -12 dB 全局衰减（无 iOS 闭环振膜保护下的保守安全余量），
  将第 0 段高通滤波由 120 Hz 提到 200 Hz，少给手机微扬声器推低频；
- Config/Generic.plist：初始音量由 0 dB 改为 -20.0 dB。
"""
import copy
import plistlib
import shutil
import struct
from pathlib import Path

TUNINGS = "System/Library/Audio/Tunings"
DATABASE = f"{TUNINGS}/GenericDSPDatabase.plist"
CONFIG = f"{TUNINGS}/Config/Generic.plist"
GRAPH = f"{TUNINGS}/Generic/DSP/Graphs/builtin_speaker_out.dspg"
STRIP = f"{TUNINGS}/Generic/DSP/Strips/builtin_speaker_out_2ch.austrip"
SPEAKER = "Built-in Speaker"

INITIAL_VOLUME = -20.0               # dB
EQ_BAND0_FREQ = (3000, 120.0, 200.0)  # 第 0 段高通，Hz


def _relative(path):
    return path.removeprefix(f"{TUNINGS}/")


def database(data):
    data = plistlib.loads(data)
    speaker = data["Generic"][SPEAKER]
    general = [k for k in speaker if " - General - " in k]
    mono = [k for k in general if "1Ch" in k]
    if len(mono) != 1:
        raise ValueError(f"{DATABASE}：单声道 General 配置应有一份，实际 {mono}")
    for key in general:
        if key != mono[0]:
            del speaker[key]
    entry = speaker[mono[0]]
    kept = [p for p in entry["DSPDeviceProperties"] if p["Selector"] != "hwch"]
    if len(kept) != len(entry["DSPDeviceProperties"]) - 1:
        raise ValueError(f"{DATABASE}：{mono[0]} 里没有 hwch 条件")
    entry["DSPDeviceProperties"] = kept
    raw = GRAPH.replace(".dspg", "_raw.dspg")
    for name, item in speaker.items():
        if [i["Path"] for o in item["Output"] for i in o["Hardware"]] == [_relative(raw)]:
            item["Output"] = copy.deepcopy(entry["Output"])
        for output in item["Output"]:
            for hw in output["Hardware"]:
                if hw.get("Type") == "DSPGraph" and "Substitutions" in hw:
                    hw["Substitutions"]["numChansOut"] = "1"
    return plistlib.dumps(data)


def config(data):
    data = plistlib.loads(data)
    parameters = data["DSP Devices"][SPEAKER]["Parameters"]
    if "OutputVolumeInitial" not in parameters:
        raise ValueError(f"{CONFIG}：没有 OutputVolumeInitial")
    parameters["OutputVolumeInitial"] = INITIAL_VOLUME
    return plistlib.dumps(data)


def strip(data):
    """AUNBandEQ 的 aupreset：将第 0 段高通由 120 Hz 提到 200 Hz，保持 -12 dB 安全衰减。"""
    data = plistlib.loads(data)
    presets = [e["aupreset"] for s in data["strips"] for e in s["effects"] if e.get("displayname") == "NBandEQ"]
    if len(presets) != 1:
        raise ValueError(f"{STRIP}：NBandEQ 应有一个，实际 {len(presets)}")
    blob = bytearray(presets[0]["data"])
    number_want, old_val, new_val = EQ_BAND0_FREQ
    found = False
    for i in range(struct.unpack_from(">I", blob, 8)[0]):
        number, value = struct.unpack_from(">If", blob, 12 + 8 * i)
        if number == number_want:
            if value != old_val:
                raise ValueError(f"{STRIP}：参数 {number} 是 {value}，预期 {old_val}")
            struct.pack_into(">f", blob, 16 + 8 * i, new_val)
            found = True
            break
    if not found:
        raise ValueError(f"{STRIP}：缺参数 {number_want}")
    presets[0]["data"] = bytes(blob)
    return plistlib.dumps(data)


FILES = {DATABASE: database, CONFIG: config, STRIP: strip}


def build(ctx):
    """返回覆盖层根目录。都是数据文件，不进信任缓存。"""
    root = Path(ctx.wk("macos-speaker-dsp")) / "root"
    shutil.rmtree(root, ignore_errors=True)
    mac = Path(ctx.mount_userland())
    for rel, change in FILES.items():
        data = change((mac / rel).read_bytes())
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root
