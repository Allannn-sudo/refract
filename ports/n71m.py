"""N71mAP × macOS 12.6：借 iOS 15.8.2 内核和启动链，用户态为 Monterey。"""

MACOS12 = {
    "userland": "mac",
    "kernel_family": "ios15",
    "source_profiles": {
        "mac": {"build": "21G115", "kernel_entry": "kernelcache.release.mac13g",
                "rootfs_entry": "078-70950-018.dmg",
                "ipsw": "UniversalMac_12.6_21G115_Restore.ipsw"},
    },
}

PORTS = {
    "macos12": {
        **MACOS12,
        "experimental": True,
        "patch_groups": ["shared", "system/macos12", "device/n71m/macos12"],
        # 装到新建卷（空闲号），保留原机 iOS 与它的数据
        "default_placement": "new",
        # 路线 A：n71m 专属单卷配置，覆盖 systems/macos12.py 的卷组默认（target.load 对 volumes 是整体替换）。
        # 仅影响 n71m-macos12；j81 等其它 macos12 机型仍用系统默认的卷组 volumes。
        # single_volume=True 让 set_roles/macos_data/ios_storage 的 mount fixup/卷组收尾走单卷分支；
        # volume_group=False（设备端无法把 s8/s9 配成第二套 System/Data 卷组，0xC001）。
        "volumes": {
            "mode": "independent",
            "names": {"system": "SystemMac12", "data": "DataMac12"},
            "min_slice": 3,
            "allow_duplicate_roles": True,
            "single_volume": True,
            "volume_group": False,
        },
        # 路线 A（单卷）：Data 保护置 none。单卷不建/不挂/不写 Data，且加密 Data 的 newfs_apfs -P 会调 SEP，
        # 而 SEP 在 n71m ramdisk 中加载会挂死设备——置 none 彻底避开 SEP 路径（覆盖 systems/macos12.py 的 encrypted）。
        "data_protection": "none",
        "input_builder": "patches.device.n71m.macos12.inputs",
        "workdir": "build/n71m-macos12/current",
        "derived": {
            "n71m_kernel": "n71m-19H384/KernelCache",
            "n71m_dt": "n71m-19H384/DeviceTree",
            "n71m_dt_json": "n71m-19H384/DeviceTree.jsonc",
            "mac_kernel": "j274-21G115/kernel.raw",
        },
        "kernel_ref": "n71m_kernel",
        "bases": {"dt": "dt.n71m_base", "kc": "kc.n71m_clean"},
        "patches": ["rootfs.set_roles"],
        "xnu_sites": "patches.device.n71m.macos12.xnu_sites",
        # 显卡用户态增量包(display_overlay 产出)的 cdhash 并入 boot TrustCache。
        # macos_extras 仅被 core/trustcache.py 的 build() 消费(全仓确认），只影响 boot TC、不触发安装；
        # 增量包文件本身的落盘走探路脚本(approach b)。缺这条时 AGXMetalA9 等二进制 cdhash 不在 TC 里。
        # display_extras:overlay 二进制 cdhash。dsc_metal_extras:Metal 编译器路径 DSC 补丁后的 sidecar cdhash
        # (两种 DSC 状态都安全——未打补丁时这条 cdhash 无害,见 dsc_metal_extras 说明)。
        # featureprofile_extras:AGXMetalA9 featureProfile 4→6 补丁版的 cdhash(热替换用);原件 cdhash
        # 由 display_extras 贡献 → 新旧两个都在 boot TC,换上补丁版或回退原件都受信。见该模块说明。
        # compiler_redirect_extras:通用 AGXCompilerCore 重定向方案的 4 个 cdhash(通用 core 新框架 +
        # AGXMetalA9 重定向版 + MTLCompilerService 丙 + iOS MTLCompiler 0x46e8),都是热换/新装的 ad-hoc
        # 二进制,不在原 TC 里。读 6s-diagnostics/compiler-fix-staging/artifacts/ 下待装文件本身取 cdhash。
        "macos_extras": ["patches.device.n71m.macos12.display_extras",
                         "patches.device.n71m.macos12.dsc_metal_extras",
                         "patches.device.n71m.macos12.featureprofile_extras",
                         "patches.device.n71m.macos12.compiler_redirect_extras",
                         "patches.device.n71m.macos12.impl.rootfs.camera",
                         "patches.device.n71m.macos12.impl.rootfs.bluetooth",
                         "patches.device.n71m.macos12.impl.rootfs.touch_3dtouch",
                         "patches.device.n71m.macos12.impl.rootfs.agx_nullfix",
                         "patches.device.n71m.macos12.impl.rootfs.gl_renderer"],
        # SEP 在 n71m ramdisk 中加载会挂死设备，先允许未加密 Data 作为 bring-up 回退
        "data_protection_modes": ["encrypted", "none"],
        "features": ["macos"],
        # A9 的 macOS 用户态含 SHA-512/SHA-3 扩展指令，需要内核软件模拟
        "lse_sha512": True,
        # n71m 未启用 ibec.video_rotation，且 boot_art 无 1334x750 横版开机图，沿用原机苹果标
        "refract_boot_logo": False,
    },
}
