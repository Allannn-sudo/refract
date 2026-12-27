"""软件 SecureToken（n71m）：补 APFS 解锁记录 selector 与 AppleKeyStore FileVault verifier selector。

opendirectoryd 的 PlistFile 建 SecureToken：AKS 0x54/0x11 查 owner → 0x4c 建 verifier → 0x4a 建 access token
→ APFS SetUnlockRecord（sel 0x10）→ GetVEKState（0x13）；登录/认证时 GetUnlockRecord（0x0d）+ AKS 0x4b 验口令。
n71m 采用单卷布局（single_volume=True），解锁记录存放在 /private/var/db/refract-unlockrecords（root 0600）。
实现见 impl/kc/securetoken.py。
"""
from core.patch import Patch


class SecureToken(Patch):
    id = "kc.securetoken"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    after = ("kc.firmlinks", "kc.macos_xnu", "kc.apfs_container_scheme")   # 共用 __DATA 段尾；同改 prelink plist
    note = "软件 SecureToken：APFS 解锁记录与 AKS verifier（单卷存 /private/var/db/refract-unlockrecords）"

    def apply(self, ctx, art):
        from patches.device.n71m.macos12.impl.kc.securetoken import build
        return build(ctx, art)
