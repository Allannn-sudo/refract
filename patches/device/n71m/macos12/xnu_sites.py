"""iPhone 6s（N71mAP / S8000）iOS 15.8.8 19H422 内核上的 xnu 挂钩点与内部函数。

由 J81/T7001 的表按同版 XNU 的函数序、调用关系和指令顺序迁移而来。ADBE/CLCD 已接入；
IONVRAM 权限表（默认项/System.sep.art 项与 verifyPermission 默认分支 site）已定位；IOGPU 翻译挂钩点尚未定位。
地址均为未滑动虚拟地址。
"""

KERNEL_VERSION = b"root:xnu-8020.241.44~1/RELEASE_ARM64_S8000"

SITES = {
    # kauth_cred_create 内联 kauth_cred_alloc：adrp/add x8=&audit_default_se; stp x8,xzr,[sp,#0x80]
    "cred_create": dict(site=0xfffffff00756c5f0, words=(0x90001408, 0x91228108, 0xa9087fe8), replay=False),
    # kauth_cred_update 内联 kauth_cred_dup：...; str x8,[sp,#0x80]（源 cred 在 x25+0x68）
    "cred_dup1": dict(site=0xfffffff00756e0ec, words=(0xd00013e8, 0x91228108, 0xf90043e8), replay=False),
    # kauth_cred_copy_real 内联 kauth_cred_dup：...; str x8,[sp,#0x110]
    "cred_dup2": dict(site=0xfffffff00756ee00, words=(0xd00013e8, 0x91228108, 0xf9008be8), replay=False),
    # kauth_cred_free 入口：sub sp, sp, #0x60
    "cred_free": dict(site=0xfffffff00756ccf4, words=(0xd10183ff,), replay=True),
    # forkproc：add x0, x20, #0xd8（fdt_fork 参数，紧跟内联的 proc_update_creds_onproc）
    "procnew": dict(site=0xfffffff007596148, words=(0x91036280,), replay=True),
    # forkproc_free 入口：stp x24, x23, [sp, #-0x40]!
    "forkfree": dict(site=0xfffffff007596570, words=(0xa9bc5ff8,), replay=True),
    # reap_child_locked：zfree(p_ru) 之后 mov x0, x19（persona_proc_drop 参数）
    "reap": dict(site=0xfffffff007592244, words=(0xaa1303e0,), replay=True),
    # proc_exit：ldr w8, [x24]
    "semexit": dict(site=0xfffffff007591644, words=(0xb9400308,), replay=True),
    # exec_mach_imgact：_aio_exec 之后 ldrh w8, [x19, #0x414]
    "shmexec": dict(site=0xfffffff007588508, words=(0x79482a68,), replay=True),
    # IOMFB swap 提交入口：macOS 0x320 记录转 iOS 0x318
    "clcd_swap": dict(site=0xfffffff005e72a80, words=(0xd10103ff,), replay=True),
    # AppleH8ADBE0 getBlock（0x3f 当前数字输出模式）
    "adbe_getblock": dict(site=0xfffffff005eb3b3c, words=(0xaa0003e8,), replay=True),
    # AppleH8ADBE0 setDigitalOutMode（设内屏唯一模式时为空操作）
    "adbe_setmode": dict(site=0xfffffff005eb2cc8, words=(0xa9bd57f6,), replay=True),
    # IONVRAM verifyPermission 没匹配到变量名时取默认权限项（T7001 0x733c90 的同形 adrp/add x8）
    "nvram_perm": dict(site=0xfffffff00774aa34, words=(0x90ffcec8, 0x912b4108), replay=False),
    # ipc_kobject_register_startup 入口：sub sp, sp, #0x30
    "kobj": dict(site=0xfffffff0077c8478, words=(0xd100c3ff,), replay=True),
    # exec_handle_sugid 的 handle_mac_transition 三条入口
    "sugid_uid": dict(site=0xfffffff0075894f8, words=(0x52800017,), replay=True),
    "sugid_gid": dict(site=0xfffffff0075898bc, words=(0x52800037,), replay=True),
    "sugid_mac": dict(site=0xfffffff0075894c8, words=(0x52800037,), replay=True),
    # IOGPU macOS→iOS newUserClient 类型翻译：AGXAcceleratorG5P_C0 的 4 参 newUserClient 入口
    # （stp x24, x23, [sp, #-0x40]!）。macOS IOGPU.framework 开 device 的 type 低 16 位 = 5 → iOS 1，
    # 保留高 16 位 variant；其余 type 原样放过。只挂这一个点（见 impl 的 IOGPU_A9 分支）。
    "iogpu_newuc": dict(site=0xfffffff006caa5d4, words=(0xa9bc5ff8,), replay=True),
    # IOGPU macOS→iOS device 选择子翻译：AGXDeviceUserClient::externalMethod（0x6cca530）里
    # cmp w1, #0x2c（0x6cca538）之前翻 w1，重放该比较。该函数是叶子、末尾 br x6 尾调用 super，
    # 挂钩处 x0-x5/x8/x30 全活——跳板额外保存 x8、x30（见 impl 的 IOGPU_A9 专属跳板）。
    "iogpu_devsel": dict(site=0xfffffff006cca538, words=(0x7100b03f,), replay=True),
}

# mount_common：SECURE_KERNEL 强制 mnt_flag |= MNT_NOSUID 的两处
WORDS = {
    "mount_nosuid": (0xfffffff0073290cc, 0x321d0109, 0x2a0803e9),
    "mount_nosuid_ml": (0xfffffff0073290e0, 0x52800109, 0x52800009),
}

# posix_spawn 端口动作循环：继续下一项 / 出错收尾 / 出错前恢复 x24 / 预校验表与 adr 基址
SPAWN = dict(next=0xfffffff00758c160, next_word=0x91000718,
             done=0xfffffff00758c72c, done_word=0x52800014,
             restore=0xfffffff00758c348, restore_word=0xf9401ff8,
             precheck_table=0xfffffff00758d7a4, precheck_base=0xfffffff00758bd8c)

DIGITAL_COLOR_ID = 1
DIGITAL_TIMING_ID = 1

DEFINES = {
    "ADBE_COLOR_ID": "1",
    "ADBE_TIMING_ID": "1",
    "CREATE_MODEL": "x22, #0x68",
    "CREATE_NEW": "sp, #0x80",
    "DUP1_MODEL": "x25, #0x68",
    "DUP1_NEW": "sp, #0x80",
    "DUP2_MODEL": "sp, #0x80",
    "DUP2_NEW": "sp, #0x110",
    "FORK_CHILD": "x20",
    "REAP_CHILD": "x19",
    "FORK_PARENT": "x19",
    "SEMEXIT_PROC": "x19",
    "EXEC_PROC": "x19",
    "UTHREAD_UU_FLAG": "0x5f8",
    "SPAWN_TASK": "0x60",
    "SPAWN_PORT": "-0xe0",
    "SPAWN_RESTORE": "ldr x24, [sp, #0x38]",
    "SPAWN_RET": "w26",
    "SUGID_PROC": "x19",
    "SUGID_VATTR": "x20, #0x30",
    "VA_MODE": "0x4c",
    "VA_UID": "0x44",
    "VA_GID": "0x48",
    # S8000 bootstate scratch = 0x20e0b8000：iBSS 0x18000f848 构造该地址，DFU 检查通过时置 bit5(Remote)，
    # 随后总是置 bit6(latched)。开机清 bit5，让系留启动后的内核 panic 被 NAND iBoot 判为 Local 并提取 PANICLOG。
    # 偏移 +0x54 的 panic flag 与 GPIO(+0x1ac) 暂沿用 T7001 布局：二者只供调试 sysctl，
    # Remote 清除本身只依赖 SCRATCH_PA 与 CLEAR；S8000 的 GPIO 引脚仍待确认。
    "BOOTSTATE_SCRATCH_PA": "0x20e0b8000ull",
    "BOOTSTATE_FLAG_PA": "0x20e0b8054ull",
    "BOOTSTATE_GPIO_PA": "0x20e3001acull",
    "BOOTSTATE_SCRATCH_CLEAR": "0x20u",
    # 选用 iogpu_compat.c 的 A9 专属 newUserClient 类型映射（低 16 == 5 → (type & 0xffff0000) | 1，
    # 保留高 16 位 variant；其余 type 原样放过）。t7001/j81 不定义此宏，沿用其 5/6/8→1/2/4 映射。
    "IOGPU_A9": "1",
}

SYMBOLS = {
    "audit_default_se": 0xfffffff0077ec8a0,
    "kauth_cred_update": 0xfffffff00756dcf4,
    "kauth_cred_proc_update": 0xfffffff00759d8bc,
    "set_security_token": 0xfffffff0075a3ff8,
    "ipc_object_copyin": 0xfffffff00716ccfc,
    "ipc_object_copyout": 0xfffffff00716d924,
    "ipc_kobject_make_send_lazy_alloc_port": 0xfffffff00718e8a4,
    "ipc_port_lock": 0xfffffff00716c8f4,
    "ipc_kobject_dealloc_port_and_unlock": 0xfffffff00718df20,
    "ipc_kobject_register_startup": 0xfffffff0077c8478,
    "enodev": 0xfffffff0075cc0dc,
    "enodev_strat": 0xfffffff0075cc0e4,
    "kauth_cred_setresuid": 0xfffffff00756dbe8,
    "kauth_cred_setresgid": 0xfffffff00756e260,
    "writev_nocancel": 0xfffffff0075cd564,
    "unix_syscall_return": 0xfffffff00769d564,
    # IONVRAM 权限表：com.apple.System.sep.art 的 KernelOnly 项 / 表末尾的 default 项（指向代码见 nvram_perm site）
    "nvram_perm_kernel_only": 0xfffffff007122aa0,
    "nvram_perm_default": 0xfffffff007122ad0,
}
