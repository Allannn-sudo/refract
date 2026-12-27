"""AppleKeyStore + AMFI：SEP 未启动时不再永久阻塞在 Us，也不触发 AMFI LocalSigning panic。

1. AppleKeyStore::shouldWaitForSEP（0xfffffff006656ad4）在检测到 sep-booted != True 后，
   回退读取设备树 /chosen/sepfw-load-at-boot（n71m 为 1）并返回 1，导致 getSEPEndpoint()
   调用 IOService::waitForMatchingService(matching, -1) 永久睡眠，把 opendirectoryd、
   securityd、secd、mbsystemadministration 等进程锁死在 Us。
   将 0xfffffff006656b2c 改为 b 0xfffffff006656b5c（保持 w19=0），SEP 未启动时走原生
   快速返回路径（打印 SEP is not booted 并返回 kIOReturnNotReady）。
2. AMFIInitializeLocalSigningPublicKey（LocalSigning.cpp:183）后台线程在启动早期向 AKS
   请求本地签名公钥；此前因 AKS 永久睡眠而被挂起，快速返回 e00002d8 后会因 w20 != 0
   直接 panic("AMFI: unable to obtain local signing public key (e00002d8)")。
   将 0xfffffff005bad618 与 0xfffffff005bad634 两处 cbnz w20 改为 nop，走原生非 panic
   回退分支（记录日志并返回 14）。
3. AppleSEPCredentialManager::getSEPEndpoint（0xfffffff006881180）在 _sepEndpointInitialized == 0
   时依次调用 IOService::waitForMatchingService("AppleSEPManager", -1) 与
   waitForMatchingService("sep-endpoint,scrd", -1) 永久阻塞，导致
   AppleCredentialManagerDaemon、coreauthd 与 SecurityAgent 卡死在 Us，loginwindow
   停留在 StartedAuthCopy 无法进入 Setup Assistant。
   将 0xfffffff0068811e0 的 cbz w8, 0xfffffff006881298 改为 cbz w8, 0xfffffff006881614，
   跳过 SEP 等待并安全返回 NULL，由 sendSEPMessage 返回 kIOReturnNoDevice (0xe00002c9)。
"""
import struct

from core.patch import Patch
from patches.lib.kernel.image import Kernel

NOP = 0xd503201f
AKS_SITE = 0xfffffff006656b2c
PREV_BEQ = 0x54000100      # 0xfffffff006656b28: b.eq 0xfffffff006656b48 (sep-booted == True)
NEXT_ADD = 0x91232000      # 0xfffffff006656b30: add x0, x0, #0x8c8 ("/chosen")
AKS_NEW = 0x1400000c       # b 0xfffffff006656b5c (返回 w19=0)

AMFI_PANIC_SITES = (
    (0xfffffff005bad618, 0x350005b4),   # cbnz w20, 0xfffffff005bad6cc (failed to get local signing key)
    (0xfffffff005bad634, 0x350005d4),   # cbnz w20, 0xfffffff005bad6ec (unable to obtain AKS services)
)

ACM_SEP_SITE = 0xfffffff0068811e0
ACM_SEP_OLD = 0x340005c8   # cbz w8, 0xfffffff006881298
ACM_SEP_NEW = 0x340021a8   # cbz w8, 0xfffffff006881614 (跳过 SEP 等待，返回 NULL)

# 4. AppleSEPManager 休眠等待 SEP power-gate 超时 5 秒时调用 0xfffffff0064ab734 触发 panic，
#    且 SEP 未启动时诊断函数解引用 [x20+0xf8]==NULL 导致 Kernel data abort (far: 0x10)。
#    将 0xfffffff0064961e8 (bl 0xfffffff0064ab734) 改为 nop，超时后落到 0xfffffff0064961ec
#    (mov w20, #0; ret) 安全返回；SEP 正常启动时 w20==0 走原生成功分支，不受影响。
SEP_SLEEP_PANIC_SITE = 0xfffffff0064961e8
SEP_SLEEP_PANIC_OLD = 0x94005553


class AksNoSepWait(Patch):
    id = "kc.aks_no_sep_wait"
    layer = "kc"
    feature = "macos"
    requires = ("kc.n71m_clean",)
    note = "SEP 未启动时 AKS/ACM 快速返回、AMFI 非 panic 回退、AppleSEPManager 休眠超时不崩溃"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        data = bytearray(kernel.data)
        off = kernel.offset(AKS_SITE - 4, 12)
        prev, cur, nxt = struct.unpack_from("<III", data, off)
        if prev != PREV_BEQ or (cur & 0x9f00001f) != 0x90000000 or nxt != NEXT_ADD:
            raise ValueError(
                f"AppleKeyStore shouldWaitForSEP 站点指令不符: prev={prev:#x} cur={cur:#x} nxt={nxt:#x}"
            )
        struct.pack_into("<I", data, off + 4, AKS_NEW)
        for va, expected in AMFI_PANIC_SITES:
            poff = kernel.offset(va, 4)
            got = struct.unpack_from("<I", data, poff)[0]
            if got != expected:
                raise ValueError(f"AMFI LocalSigning 站点 {va:#x} 指令不符: got={got:#x} expected={expected:#x}")
            struct.pack_into("<I", data, poff, NOP)
        aoff = kernel.offset(ACM_SEP_SITE, 4)
        agot = struct.unpack_from("<I", data, aoff)[0]
        if agot != ACM_SEP_OLD:
            raise ValueError(f"AppleSEPCredentialManager getSEPEndpoint 站点指令不符: got={agot:#x} expected={ACM_SEP_OLD:#x}")
        struct.pack_into("<I", data, aoff, ACM_SEP_NEW)
        soff = kernel.offset(SEP_SLEEP_PANIC_SITE, 4)
        sgot = struct.unpack_from("<I", data, soff)[0]
        if sgot != SEP_SLEEP_PANIC_OLD:
            raise ValueError(f"AppleSEPManager sleep panic 站点指令不符: got={sgot:#x} expected={SEP_SLEEP_PANIC_OLD:#x}")
        struct.pack_into("<I", data, soff, NOP)
        out = ctx.wk("kc.aks-no-sep-wait.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out
