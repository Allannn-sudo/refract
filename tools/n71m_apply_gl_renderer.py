#!/usr/bin/env python3
"""将 A9 OpenGL-on-Metal 覆盖层与 dyld_shared_cache_arm64e.1 补丁部署到实机 6s（支持 --revert 无损回退）。

用法（需先在 Mac 上跑完 build 让 TrustCache 收录新 cdhash）：
  python3 tools/n71m_apply_gl_renderer.py --apply
  python3 tools/n71m_apply_gl_renderer.py --revert
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from patches.device.n71m.macos12.impl.rootfs import gl_renderer as GL
from patches.lib.userland import dyld_cache as _dl

SSH_KEY = "/Users/allannsudo/Desktop/Personal/Refract/refract-master/state/n71m/macos-ssh/id_ed25519"
SSH_OPTS = ["-i", SSH_KEY, "-p", "2222", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]


def _start_iproxy():
    p = subprocess.Popen(["/opt/homebrew/bin/iproxy", "2222:2222"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    return p


def _ssh(cmd: str, stdin_bytes: bytes | None = None) -> str:
    r = subprocess.run(["ssh", *SSH_OPTS, "root@127.0.0.1", cmd],
                       input=stdin_bytes, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"SSH 失败 (rc={r.returncode}):\n{r.stderr.decode(errors='replace')}\n{r.stdout.decode(errors='replace')}")
    return r.stdout.decode(errors="replace")


def _remote_dsc_script(userland_root: Path, plan: dict, revert: bool) -> str:
    f = plan["files"][0]
    path = "/" + f["path"]
    d0 = f["directories"][0]
    cd_off = int(d0["offset"])
    with open(userland_root / f["path"], "rb") as s:
        cd = next(d for d in _dl._directories(s) if d["offset"] == cd_off)
    cd_len = len(cd["blob"])
    expected_before_cdhash = d0["cdhash"] if revert else d0["original_cdhash"]
    expected_after_cdhash = d0["original_cdhash"] if revert else d0["cdhash"]
    edits = []
    for e in (*f["code_edits"], *f["hash_edits"]):
        b_hex = e["after"] if revert else e["before"]
        a_hex = e["before"] if revert else e["after"]
        edits.append((int(e["offset"]), b_hex, a_hex))
    perl_edits = ",\n".join(f'  [{off}, "{b_hex}", "{a_hex}"]' for off, b_hex, a_hex in edits)
    return f"""/usr/bin/perl -Mstrict -Mwarnings -MDigest::SHA=sha256_hex -e '
my $path = "{path}";
my $cd_off = {cd_off};
my $cd_len = {cd_len};
my $before_cd = "{expected_before_cdhash}";
my $after_cd  = "{expected_after_cdhash}";
my @edits = (
{perl_edits}
);
open(my $fh, "+<:raw", $path) or die "open $path: $!\\n";
seek($fh, $cd_off, 0) or die "seek cd: $!\\n";
my $cd;
read($fh, $cd, $cd_len) == $cd_len or die "read cd failed\\n";
my $cur = substr(sha256_hex($cd), 0, 40);
if ($cur eq $after_cd) {{
    print "DSC already in target state: $cur\\n";
    exit 0;
}}
die "Unexpected DSC cdhash: $cur (expected $before_cd)\\n" unless $cur eq $before_cd;
for my $e (@edits) {{
    my ($off, $bhex, $ahex) = @$e;
    my $b = pack("H*", $bhex);
    seek($fh, $off, 0) or die "seek $off: $!\\n";
    my $got;
    read($fh, $got, length($b)) == length($b) or die "read $off failed\\n";
    die "Mismatch at $off: got " . unpack("H*", $got) . ", expected $bhex\\n" unless $got eq $b;
}}
for my $e (@edits) {{
    my ($off, $bhex, $ahex) = @$e;
    my $a = pack("H*", $ahex);
    seek($fh, $off, 0) or die "seek $off: $!\\n";
    print $fh $a or die "write $off: $!\\n";
}}
$fh->flush();
seek($fh, $cd_off, 0) or die "seek cd post: $!\\n";
my $cd2;
read($fh, $cd2, $cd_len) == $cd_len or die "read cd post failed\\n";
my $new = substr(sha256_hex($cd2), 0, 40);
die "Post-write cdhash mismatch: $new != $after_cd\\n" unless $new eq $after_cd;
close($fh);
print "DSC updated and verified: $new\\n";
' && sync
"""


def _pick_plan(plans: list[tuple[Path, dict]]) -> tuple[Path, dict]:
    """根据实机 /System/Library/dyld/dyld_shared_cache_arm64e.1 当前的 cdhash 自动匹配对应 plan。"""
    f0 = plans[0][1]["files"][0]
    path = "/" + f0["path"]
    d0 = f0["directories"][0]
    cd_off = int(d0["offset"])
    with open(plans[0][0] / f0["path"], "rb") as s:
        cd_len = len(next(d for d in _dl._directories(s) if d["offset"] == cd_off)["blob"])
    cur = _ssh(
        f'/usr/bin/perl -MDigest::SHA=sha256_hex -e \''
        f'open(my $f, "<:raw", "{path}") or die $!; seek($f, {cd_off}, 0); '
        f'read($f, my $cd, {cd_len}) == {cd_len} or die "read"; '
        f'print substr(sha256_hex($cd), 0, 40), "\\n";\''
    ).strip()
    for root, plan in plans:
        d = plan["files"][0]["directories"][0]
        if cur in (d["original_cdhash"], d["cdhash"]):
            return root, plan
    raise RuntimeError(f"实机 DSC.1 cdhash ({cur}) 与本地 master/rebased 均不匹配")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    root, _ = GL.build(None)
    plans = GL.dsc_plans()

    ip = _start_iproxy()
    try:
        userland_root, plan = _pick_plan(plans)
        if args.apply:
            print("[1/3] 备份原 MTLCompiler 与 AppleMetalOpenGLRenderer.bundle…")
            print(_ssh("""
set -e
MTL=/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/MTLCompiler
[ -f "$MTL.refract-pregl" ] || cp -p "$MTL" "$MTL.refract-pregl"
GLR=/System/Library/Extensions/AppleMetalOpenGLRenderer.bundle
[ -d "$GLR.refract-pregl" ] || cp -Rp "$GLR" "$GLR.refract-pregl"
echo "Backups ready"
""").strip())

            print("[2/3] 推送 OpenGL-on-Metal 覆盖层文件到 6s…")
            tar_proc = subprocess.run(["tar", "-C", str(root), "-cf", "-", "."], check=True, capture_output=True)
            _ssh("tar -C / -xpf - && chown -R root:wheel "
                 "/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/libGLVMPlugin.dylib "
                 "/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/MTLCompiler "
                 "/System/Library/Frameworks/OpenGLES.framework "
                 "/System/Library/Extensions/AppleMetalOpenGLRenderer.bundle && sync",
                 stdin_bytes=tar_proc.stdout)
            print("Overlay deployed.")

            print(f"[3/3] 补丁 /System/Library/dyld/dyld_shared_cache_arm64e.1（基线 {userland_root.parent.parent.parent.parent.name}）并校验 cdhash…")
            print(_ssh(_remote_dsc_script(userland_root, plan, revert=False)).strip())
        else:
            print("[1/2] 还原 /System/Library/dyld/dyld_shared_cache_arm64e.1…")
            print(_ssh(_remote_dsc_script(userland_root, plan, revert=True)).strip())

            print("[2/2] 还原原 MTLCompiler 与 AppleMetalOpenGLRenderer.bundle…")
            print(_ssh("""
set -e
MTL=/System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/MTLCompiler
[ -f "$MTL.refract-pregl" ] && cp -p "$MTL.refract-pregl" "$MTL"
GLR=/System/Library/Extensions/AppleMetalOpenGLRenderer.bundle
if [ -d "$GLR.refract-pregl" ]; then
  rm -rf "$GLR"
  cp -Rp "$GLR.refract-pregl" "$GLR"
fi
rm -rf /System/Library/Frameworks/OpenGLES.framework/libGLVMPlugin.dylib
rm -f /System/Library/PrivateFrameworks/GPUCompiler.framework/iOS/libGLVMPlugin.dylib
sync
echo "Reverted cleanly"
""").strip())
    finally:
        ip.terminate()


if __name__ == "__main__":
    main()
