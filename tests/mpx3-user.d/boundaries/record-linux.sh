#!/usr/bin/env bash
# record-linux.sh KERNEL SHA256 OUTDIR — the answers the boundary witnesses (U12's W rows) and sid's traced cases
# (mpx5-sudo's sidtrace session) get on a real Linux, booted as a black box: KERNEL, a bzImage held to SHA256,
# under QEMU with KVM, one processor, no network device and no disk, its initramfs lininit as /init, the witnesses,
# sid, and the run list below. Run where cc builds static programs against glibc and qemu-system-x86_64 and
# /dev/kvm are there (the CI image's shape). Writes in OUTDIR:
#   serial.log     the console, carriage returns removed
#   linux.txt      its `linux:` and `security:` lines: the release, each witness's lines and wait status
#   sidtrace.txt   sid's traced lines, from `sid traced: start` to `sid: done` (tests/mpx5-sudo.d/linux/)
# and the programs it built under OUTDIR/bin. Exits 0 only when the guest said `linux: done` and sid said
# `sid: done`. Nothing of the host is touched but OUTDIR.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
kernel=${1:?a Linux kernel image} sha=${2:?its sha256} out=${3:?the output directory}
fail() { echo "record-linux: $*"; exit 1; }
[ -f "$kernel" ] || fail "no $kernel"
[ "$(sha256sum < "$kernel" | cut -c1-64)" = "$sha" ] || fail "$kernel is not sha256 $sha"
[ -c /dev/kvm ] && [ -w /dev/kvm ] || fail "/dev/kvm is not usable"
mkdir -p "$out/bin" || exit 2
free=(-static -nostdlib -ffreestanding -fno-pie -no-pie -fno-stack-protector -O1 -Wall -Wextra -Wno-unused-function
      -Wl,--build-id=none -Wl,-z,noexecstack)
for p in lininit signals socket; do
    cc "${free[@]}" -o "$out/bin/$p" "$here/$p.c" || fail "cc $p.c"
done
cc -static -no-pie -O1 -Wall -Wextra -Wno-unused-result -Wno-unused-function -Wl,--build-id=none -Wl,-z,noexecstack \
    -o "$out/bin/sid" "$root/user/elf/sid.c" || fail "cc sid.c"
for p in lininit signals socket sid; do
    echo "record-linux: program $p $(sha256sum < "$out/bin/$p" | cut -c1-64) $(wc -c < "$out/bin/$p" | tr -d ' ') bytes"
done
printf '%s\n' '/bin/signals W0' '/bin/signals W3' '/bin/signals W4' '/bin/signals W5' '/bin/signals W5-nostack' \
    '/bin/signals W5-nosize' '/bin/signals W5-control' '/bin/signals W6' '/bin/socket' '/bin/sid traced /t/sid' \
    > "$out/pax-run"
python3 -I "$root/tools/mkinitramfs" "$out/initramfs.cpio" "/init=$out/bin/lininit:755" \
    "/bin/signals=$out/bin/signals:755" "/bin/socket=$out/bin/socket:755" "/bin/sid=$out/bin/sid:755" \
    "/etc/pax-run=$out/pax-run:644" > /dev/null || fail "tools/mkinitramfs"
echo "record-linux: kernel $kernel sha256 $sha; initramfs $(sha256sum < "$out/initramfs.cpio" | cut -c1-64)"
qrc=0
timeout 600 qemu-system-x86_64 -enable-kvm -cpu host -smp 1 -m 512 -kernel "$kernel" -initrd "$out/initramfs.cpio" \
    -append "console=ttyS0 panic=-1 rdinit=/init quiet loglevel=1" -nographic -no-reboot -serial stdio \
    -monitor none -net none > "$out/serial.raw" 2>&1 || qrc=$?
echo "record-linux: qemu exit $qrc"
# carriage returns and the firmware's terminal controls (SeaBIOS clears the screen on the first line) removed
tr -d '\r' < "$out/serial.raw" | sed -E 's/\x1b\[[0-9;?]*[A-Za-z]//g; s/\x1b[A-Za-z]//g' > "$out/serial.log"
grep -E '^(linux|security): ' "$out/serial.log" > "$out/linux.txt"
awk '/^sid traced: start$/ { on = 1 } on { print } /^sid: done$/ { exit }' "$out/serial.log" > "$out/sidtrace.txt"
sed 's/^/  /' "$out/linux.txt"
grep -qx 'linux: done' "$out/linux.txt" || fail "the guest did not say linux: done"
grep -qx 'sid: done' "$out/sidtrace.txt" || fail "sid did not say sid: done"
echo "record-linux: linux.txt $(wc -l < "$out/linux.txt" | tr -d ' ') lines, sidtrace.txt $(wc -l < "$out/sidtrace.txt" | tr -d ' ') lines"
