"""N71m AppleH8ADBE0 personality 补 macOS 数字输出模式表（750×1334，60 Hz）。"""
from pathlib import Path

from core.patch import Patch
from devices.n71m import DEVICE
from patches.lib.kernel.image import Kernel

ADBE = "com.apple.driver.AppleH8ADBE0"
PANEL = DEVICE["display"]


def _i(key, value):
    return f"<key>{key}</key><integer>{value}</integer>"


def _b(key, value):
    return f"<key>{key}</key><{'true' if value else 'false'}/>"


def _color(ident, score):
    return ("<dict>" + _i("ID", ident) + _i("ElementType", 1) + _i("PixelEncoding", 0) + _i("Depth", 8)
            + _i("Colorimetry", 16) + _i("EOTF", 0) + _i("DynamicRange", 0) + _b("IsVirtual", False)
            + _i("Score", score) + "</dict>")


def _elements(width, height, hz, color_id, timing_id):
    v_rate = hz << 16
    h_rate = round(height * hz / 1000 * 65536)
    horizontal = ("<dict>" + _i("Active", width) + _i("PreciseSyncRate", h_rate)
                  + _i("SyncRate", h_rate) + _i("PixelRepetition", 0) + "</dict>")
    vertical = ("<dict>" + _i("Active", height) + _i("PreciseSyncRate", v_rate)
                + _i("SyncRate", v_rate) + _i("PixelRepetition", 0) + "</dict>")
    timing = ("<dict>" + _i("ID", timing_id) + _i("ElementType", 0) + "<key>HorizontalAttributes</key>" + horizontal
              + "<key>VerticalAttributes</key>" + vertical + _b("IsVirtual", False) + _b("IsPreferred", True)
              + _b("IsOverscanned", False) + _i("Score", 1000) + "</dict>")
    colors = _color(color_id, 2) + _color(color_id + 1, 1)
    return f"<key>TimingElements</key><array>{timing}</array><key>ColorElements</key><array>{colors}</array>".encode()


def _personality(kexts, bundle, compatible):
    matches = [(key, val) for key, val in kexts[bundle]["IOKitPersonalities"].items()
               if compatible in val.get("IONameMatch", [])]
    if len(matches) != 1:
        raise ValueError(f"{bundle} 无法唯一匹配 {compatible}")
    return matches[0]


def _add_mode(source, destination, marker, elements_xml):
    kernel = Kernel(source)
    xml = kernel.xml
    if xml.count(marker) != 1:
        raise ValueError("ADBE personality 不唯一或不存在")
    at = xml.index(marker) + len(marker)
    xml = xml[:at] + elements_xml + xml[at:]
    seg = next(s for s in kernel.segs if s["name"] == "__PRELINK_INFO")
    if len(xml) > seg["fs"]:
        raise ValueError("prelink plist 超出段")
    data = bytearray(kernel.data)
    data[seg["fo"]:seg["fo"] + seg["fs"]] = xml.ljust(seg["fs"], b"\0")
    Path(destination).write_bytes(data)


class AdbeModes(Patch):
    id = "kc.n71m_adbe"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    after = ("kc.macos_kextport", "kc.macos_iosurface")
    note = "AppleH8ADBE0 补 TimingElements/ColorElements（CoreAnimation 当前显示模式）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        name, _ = _personality(kernel.kexts, ADBE, PANEL["controller"])
        marker = (f"<string>{ADBE}</string><key>IOKitPersonalities</key>"
                  f"<dict><key>{name}</key><dict>").encode()
        out = ctx.wk("kc.n71m-adbe.raw")
        mode = _elements(PANEL["width"], PANEL["height"], PANEL["hz"], 1, 1)
        _add_mode(art, out, marker, mode)
        return out
