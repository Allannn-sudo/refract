"""N71mAP / S8003（iOS 15.8.2 19H384）内核补丁未滑动 VA 与指令指纹表，供 patches/system/macos12/kc/ 共用补丁消费。"""

AKS_SESSION = (
    (0xfffffff00665a1a4, 0xb9402508, 0xb9400108),
    (0xfffffff00665a5d8, 0x97ffba8a, 0xb940f2a0),
    (0xfffffff00665a5f0, 0x54000168, 0x5a9687e8),
    (0xfffffff00665a5f8, 0x4b1603e8, 0xd503201f),
)

AMFI_MAP_JIT = 0xfffffff005bb50d8

AMFI_TRUSTCACHE_QUERY = {
    'site': 0xfffffff005bb4b38,
    'entitlement_va': None,
}

APFS_UNENC = {
    'site': 0xfffffff006754cb4,
    'target': 0xfffffff0067548e8,
}

APFS_VM_ROLE = 0xfffffff006799aa8

APFS_VOLUME_GROUP_DATA = {
    'call_update': 0xfffffff00675a294,
    'site': 0xfffffff00675a29c,
    'return_va': 0xfffffff00675a2c8,
    'nx_volume_group_update': 0xfffffff0067514e8,
    'fingerprints': {
        0xfffffff00675a294: 0x97ffdc95,
        0xfffffff00675a29c: 0x34000160,
        0xfffffff00675a2c8: 0xf85a83a8,
        0xfffffff006759c4c: 0xf9012295,
        0xfffffff006759d38: 0xf9409e88,
        0xfffffff00675a00c: 0x52833c08,
        0xfffffff00675a01c: 0xf9409288,
        0xfffffff00675a024: 0xb27a0108,
        0xfffffff0067984c8: 0x52838388,
        0xfffffff006723b5c: 0x39448c08,
        0xfffffff006723b60: 0x361008e8,
        0xfffffff00675b4f4: 0x39448ea8,
        0xfffffff00675b4f8: 0x36100448,
    },
}

FIRMLINKS = {
    'setas': 0xfffffff00730caf8,
    'getfl': 0xfffffff00730cb00,
    'vclean': 0xfffffff00731e014,
    'bp_first': 0xfffffff00730c164,
    'bp_walk': 0xfffffff00730c480,
    'bp_break': 0xfffffff00730c4b4,
    'clp_dotdot': 0xfffffff00730d004,
    'clp_hit': 0xfffffff00730d2b0,
    'clp_go': 0xfffffff00730d2cc,
    'clp_miss': 0xfffffff00730d414,
    'vnode_ref_ext': 0xfffffff0073212d0,
    'namecache_lock': 0xfffffff007877de0,
    'lock_shared_pc': 0xfffffff00730c15c,
    'namecache_pcs': (0xfffffff00730c14c, 0xfffffff00730ceac),
    'fingerprints': {
        0xfffffff00730caf8: 0x528005a0,
        0xfffffff00730cafc: 0xd65f03c0,
        0xfffffff00730cb00: 0x528005a0,
        0xfffffff00730cb04: 0xd65f03c0,
        0xfffffff00731e010: 0x52800365,
        0xfffffff00731e014: 0x97ffb4ff,
        0xfffffff00731e048: 0x7940b289,
        0xfffffff00731e04c: 0x321c0128,
        0xfffffff00730c0e4: 0xaa0603f3,
        0xfffffff00730c14c: 0xf0002b40,
        0xfffffff00730c150: 0x91378000,
        0xfffffff00730c15c: 0x97fa6662,
        0xfffffff00730c164: 0xaa1803fb,
        0xfffffff00730c168: 0x39415368,
        0xfffffff00730c480: 0x39415368,
        0xfffffff00730c484: 0x36000188,
        0xfffffff00730c4ac: 0x54fffea1,
        0xfffffff00730c4b4: 0x52800008,
        0xfffffff00730c4b8: 0xaa0903f4,
        0xfffffff00730ce88: 0xaa0203f6,
        0xfffffff00730ceac: 0xf0002b40,
        0xfffffff00730ceb0: 0x91378000,
        0xfffffff00730d004: 0x32130129,
        0xfffffff00730d008: 0xb90006e9,
        0xfffffff00730d1b4: 0xb94006fc,
        0xfffffff00730d2a4: 0xf9402719,
        0xfffffff00730d2ac: 0x39415b28,
        0xfffffff00730d2b0: 0x362000e8,
        0xfffffff00730d2b4: 0x14000058,
        0xfffffff00730d2cc: 0x37780a3c,
        0xfffffff00730d2d0: 0x7940e328,
        0xfffffff00730d414: 0xb94076d8,
    },
}

GETHOSTUUID_OPEN = 0xfffffff0075cef34

HW_MODEL_IDENTIFIER = 0xfffffff0071074c8

IOPOLICY_DARWIN_BG = 0xfffffff0075a5de4

KEXT_COLLECTION_TYPE = {
    'names': 0xfffffff007114e20,
    'old': 0xfffffff00708b7af,
    'new': 0xfffffff00708a848,
}

MOUNT_POLICY = (
    (0xfffffff0077b65e0, bytes.fromhex('fc6fbaa9fa6701a9')),
    (0xfffffff0077b687c, bytes.fromhex('f85fbca9f65701a9')),
)

ROOT_AUTH = 0xfffffff00756119c

ROOT_RW = (
    (0xfffffff00732a86c, 0x3941c508, 0xaa1f03e8),
    (0xfffffff006753690, 0x37700ee0, 0xd503201f),
    (0xfffffff006753438, 0xeb08001f, 0xeb00001f),
)

SANDBOX_MACOS = {
    'amfi_site': 0xfffffff005bb3e5c,
    'amfi_none': 0xfffffff005bb3ee4,
    'dispatch': 0xfffffff0068b146c,
    'exit': 0xfffffff0068b2808,
    'table': 0xfffffff0068b2fd0,
    'table_base': 0xfffffff0068b147c,
    'upcall': 0xfffffff0068c8b9c,
    'resolved': 0xfffffff0068c9410,
}

SECURETOKEN = {
    'aks_site': 0xfffffff00665f798,
    'aks_word': 0xd10643ff,
    'apfs_table': 0xfffffff006f3d338,
    'apfs_max': 62,
}

SWAP_FILES = (
    (
        0xfffffff007212844,
        (0x528000a9, 0xb9016909),
        9,
    ),
    (
        0xfffffff0077ccff0,
        (0x528000ab, 0x1a890169),
        11,
    ),
)

SWAP_FIRST = {
    'site': 0xfffffff00720cf0c,
    'should_swap': 0xfffffff00720d164,
    'flag_page': 0xfffffff007874000,
    'room': 0xfffffff00720cf28,
    'room_end': 0xfffffff00720cf88,
    'skip': 0xfffffff00720cf24,
    'skip_to': 0xfffffff00720cfe4,
    'fingerprints': {
        0xfffffff00720ccc4: 0xf0003055,
        0xfffffff00720cf0c: 0x90003348,
        0xfffffff00720cf10: 0x395eb109,
        0xfffffff00720cf24: 0x34000608,
        0xfffffff00720cf28: 0x900033a8,
        0xfffffff00720cf84: 0x14000063,
        0xfffffff00720cf94: 0xb944c2a9,
        0xfffffff00720d164: 0x90003228,
        0xfffffff00720d174: 0x52800020,
    },
}

TASK_ROLE = (
    (0xfffffff0071c69ec, 0x540007a0, 0xd503201f),
    (0xfffffff0071c6a08, 0x528010c9, 0x528013c9),
)

USB_UNRESTRICTED = 0xfffffff005d37350

VM_MAX_ADDRESS = {
    'sites': (
        0xfffffff00722c564,
        0xfffffff0072321a8,
        0xfffffff007240690,
        0xfffffff007240758,
        0xfffffff00724181c,
        0xfffffff0072419cc,
        0xfffffff007242f34,
    ),
    'limit_site': 0xfffffff007611478,
    'limit_old': (0xf0001228, 0xf940e908),
    'limit_join': 0xfffffff0076114b4,
    'carveout': 0xfffffff0070ec310,
}
