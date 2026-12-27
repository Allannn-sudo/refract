"""append_volume：槽位 0 / 1 自动带 System / Data 角色，同角色的旧卷先临时清 0，建完（失败也一样）写回原值。"""
import struct
import types
import unittest

from core import apfs


def superblock(name, role):
    sb = bytearray(apfs.BS)
    struct.pack_into("<H", sb, apfs.ROLE_OFF, role)
    sb[apfs.NAME_OFF:apfs.NAME_OFF + len(name)] = name.encode()
    return bytes(sb)


class Fake(apfs.Apfs):
    """newfs_apfs 照设备上的规矩：槽位 0 → System、1 → Data，容器里已有同角色的卷就报错。"""

    def __init__(self, volumes, broken=False):
        self.state, self.broken = dict(volumes), broken
        self.ctx, self.log = types.SimpleNamespace(ssh=self), []

    def _latest_nxsb(self):
        return b""

    def volume_capacity(self, nx=None):
        return 100

    def volumes(self, nx=None):
        return [(n, 0, superblock(name, role)) for n, (name, role) in sorted(self.state.items())]

    def update_superblocks(self, changes, write=False):
        self.log.append({n: c["role"] for n, c in changes.items()})
        for n, change in changes.items():
            self.state[n] = (self.state[n][0], change["role"])

    def sh(self, cmd, **_):
        index = int(cmd.split("fsindex=")[1].split()[0]) + 1
        role = {1: 1, 2: 0x40}.get(index, 0)
        if self.broken or (role and any(r == role for _, r in self.state.values())):
            raise RuntimeError("File exists")
        self.state[index] = ("New", role)
        return b""


INSTALLED = {4: ("Preboot", 0x10), 6: ("macOS", 1), 7: ("macOS - Data", 0x40)}


class AppendVolumeRoles(unittest.TestCase):
    def test_first_two_slots_next_to_an_installed_system(self):
        for index, other, role in ((1, 6, 1), (2, 7, 0x40)):
            fake = Fake(INSTALLED)
            fake.append_volume("New", index=index)
            self.assertEqual(fake.log, [{other: 0}, {other: role}])      # 只动同角色的那一个
            self.assertEqual({n: v for n, v in fake.state.items() if n != index}, INSTALLED)

    def test_roles_come_back_when_newfs_fails(self):
        fake = Fake(INSTALLED, broken=True)
        with self.assertRaises(RuntimeError):
            fake.append_volume("New", encrypted=True, index=2)
        self.assertEqual(fake.state, INSTALLED)

    def test_other_slots_touch_nothing(self):
        fake = Fake(INSTALLED)
        fake.append_volume("New", index=9)
        self.assertEqual(fake.log, [])


if __name__ == "__main__":
    unittest.main()
