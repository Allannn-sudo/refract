"""N71m（iPhone 6s）3D Touch 触控插件增量层：重编含 3D Touch 压感右键支持的 MultitouchHID.plugin。"""
import hashlib
import json
import shutil
from pathlib import Path

from core import log
from devices.n71m import DEVICE
from patches.device.n71m.macos12.impl.rootfs import touch
from patches.system.macos12.impl.rootfs import ios_binary

PLUGIN_REL = touch.MT_PLUGIN
SRC_FILES = (
    Path(touch.__file__).with_name("touch_plugin.c"),
    Path(touch.__file__).with_name("touch_geometry.h"),
)


def work_dir(ctx):
    return Path(ctx.wk("macos-touch-3dtouch"))


def _source_digest():
    h = hashlib.sha256()
    for p in SRC_FILES:
        h.update(p.read_bytes())
    return h.hexdigest()


def build(ctx):
    """返回 (覆盖层根目录, cdhash 列表)；源码未变则复用。"""
    work = work_dir(ctx)
    report = work / "touch-3dtouch.json"
    digest = _source_digest()
    root = work / "root"
    exe = root / PLUGIN_REL / "Contents/MacOS/MultitouchHID"
    if report.exists() and exe.is_file():
        meta = json.loads(report.read_text())
        if meta.get("src") == digest:
            return root, meta["cdhashes"]

    mac = Path(ctx.mount_userland())
    shutil.rmtree(work, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    log.log("构建 N71m 3D Touch 触控插件（MultitouchHID.plugin）…")
    bundle = touch.build_bundle(mac, root, DEVICE["display"])
    cdhash = ios_binary.sign(bundle)
    report.write_text(json.dumps({"src": digest, "cdhashes": [cdhash]}, indent=1) + "\n")
    return root, [cdhash]


def cdhashes(ctx):
    """TrustCache 用：[(cdhash_hex, 类型=2/sha256)]。"""
    return [(h, 2) for h in build(ctx)[1]]
