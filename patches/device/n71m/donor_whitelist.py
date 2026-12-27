"""覆盖 N71m 原机 System 卷之前要快照的设备端路径（规则同 device/n56/donor_whitelist）。"""

WHITELIST = {
    "macos12": (
        "System/Library/CoreServices/SystemVersion.plist",
        # 本机个性化的 SEP 固件：iOS 15 在 Preboot 的 <boot-manifest-hash>/ 下，快照代码会从那里取
        "usr/standalone/firmware/sep-firmware.img4",
        # Wi-Fi（BCM4350）、触控（N71.mtprops）等用户态加载的固件（rootfs.finish 整目录拷）
        "usr/share/firmware",
        # 蓝牙用户态工具的来源（后续蓝牙适配使用）
        "usr/sbin/BlueTool",
        # 出厂数据：iOS 15 实际在 Hardware 卷，这里只是指过去的路径（快照可能为空）；收尾从 Hardware 卷拷
        "System/Library/Caches/com.apple.factorydata",
    ),
}


def union():
    seen = []
    for entries in WHITELIST.values():
        for entry in entries:
            if entry not in seen:
                seen.append(entry)
    return tuple(seen)


def covers(path):
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in union())
