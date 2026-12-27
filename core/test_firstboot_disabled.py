"""单卷模式下 launchd disabled.plist 自动禁用 com.apple.metadata.mds，卷组模式保持不变。"""
import plistlib
import unittest

from core import target
from patches.system.macos12.impl.rootfs import firstboot


class FirstbootDisabledPlistTests(unittest.TestCase):
    def test_volume_group_keeps_only_sshd_enabled(self):
        for cfg in ({}, {"volumes": {}}, {"volumes": {"single_volume": False}}):
            parsed = plistlib.loads(firstboot.disabled_plist(cfg))
            self.assertEqual(parsed, {"com.openssh.sshd": False})

    def test_single_volume_disables_mds(self):
        parsed = plistlib.loads(firstboot.disabled_plist({"volumes": {"single_volume": True}}))
        self.assertEqual(parsed, {"com.openssh.sshd": False, "com.apple.metadata.mds": True})

    def test_real_targets(self):
        j81 = plistlib.loads(firstboot.disabled_plist(target.load("j81-macos12")))
        self.assertNotIn("com.apple.metadata.mds", j81)
        self.assertIs(j81["com.openssh.sshd"], False)

        n71m = plistlib.loads(firstboot.disabled_plist(target.load("n71m-macos12")))
        self.assertIs(n71m["com.apple.metadata.mds"], True)
        self.assertIs(n71m["com.openssh.sshd"], False)


if __name__ == "__main__":
    unittest.main()
