"""AMFI 的 mac_syscall 0x5f（查 cdhash 是否在信任缓存）要求调用者带 com.apple.private.amfi.can-check-trust-cache，
否则回 EACCES 并打 "Only allowed processes can check the trustcache"。

macOS 的 Security 对 `anchor apple` 求值先走这条查询，改写层产出的二进制是 ad-hoc、没有证书链，查询被拒就只能判"非 Apple 签名"：
- authd 把客户端判成非 Apple 签名（code requirement check failed -67050），去掉 kAuthorizationFlagSheet，
  不去 LAContext 取密码，用空串做 checkpw —— "安全性与隐私"输什么密码都解锁不了；
- System Preferences 收 AppleEvent 时同样的校验失败（NSPrefPaneBundle.m:229 -67050）—— Apple ID 面板点登录没反应。

入口检查 entitlement 后 `tbz w0, #0` 跳到拒绝路径，把它换成 nop，任何进程都能查；信任缓存里的改写二进制就满足 `anchor apple`。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel

SITE = 0xfffffff005bb4b38
OLD, NEW = 0x36000AE0, 0xD503201F            # tbz w0, #0, deny → nop
# kextport 会移动 __PRELINK_TEXT，字符串地址不固定；在补丁时的内核里按内容确认存在
ENTITLEMENT = b"com.apple.private.amfi.can-check-trust-cache"


class AmfiTrustcacheQuery(Patch):
    id = "kc.amfi_trustcache_query"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "放开 AMFI 信任缓存查询（anchor apple 求值要用），authd/系统偏好设置才认改写后的系统进程"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        if ENTITLEMENT not in kernel.data:
            raise ValueError("AMFI can-check-trust-cache 入口变化")
        off = kernel.offset(SITE, 4)
        if struct.unpack_from("<I", data, off)[0] != OLD:
            raise ValueError("AMFI 信任缓存查询的 entitlement 检查变化")
        struct.pack_into("<I", data, off, NEW)
        out = ctx.wk("kc.amfi-trustcache-query.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
