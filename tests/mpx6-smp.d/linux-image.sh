#!/usr/bin/env bash
# tests/mpx6-smp.d/linux-image.sh — the Linux bar's Linux image (notes/linux-bar.md): KERNEL (the pinned bzImage,
# tools/fetch-linux-bar) and CPIO (the same initramfs, byte for byte, that the PAX image beside it holds) in
# tools/mkimage's ISO, the same pinned Limine and layout as PAX's, its configuration Limine's Linux protocol with
# CMDLINE as the kernel's command line. KERNEL must be a Linux bzImage (`HdrS` at 0x202), never a PAX ELF.
#
#   tests/mpx6-smp.d/linux-image.sh KERNEL CPIO CMDLINE OUT.iso
set -euo pipefail
. "$(dirname "$0")/../../tools/lib.sh"
[ $# -eq 4 ] || die 'usage: linux-image.sh KERNEL CPIO CMDLINE OUT.iso'
kernel=$1 cpio=$2 cmdline=$3 iso=$4
[ -f "$kernel" ] || die "no kernel: $kernel"
[ -f "$cpio" ] || die "no initramfs: $cpio"
[ "$(dd if="$kernel" bs=1 skip=514 count=4 2>/dev/null)" = HdrS ] || die "$kernel is not a Linux bzImage (no HdrS at 0x202)"
conf=$(mktemp "${TMPDIR:-/tmp}/linux-bar-conf.XXXXXX")
trap 'rm -f "$conf"' EXIT
printf 'timeout: 0\n/Linux\n    protocol: linux\n    path: boot():/boot/pax\n    module_path: boot():/boot/initramfs.cpio\n    cmdline: %s\n' \
    "$cmdline" > "$conf"
"$PAX_ROOT/tools/mkimage" --conf "$conf" --add "$cpio" initramfs.cpio "$kernel" "$iso"
