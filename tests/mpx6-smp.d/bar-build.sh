#!/usr/bin/env bash
# tests/mpx6-smp.d/bar-build.sh — one PAX image's kernel for the Linux bar (notes/linux-bar.md): a clone of its own
# (no object shared with any other clone), checked out at COMMIT, built with tools/build-kernel at TIER into a
# directory of its own, OUT/kernels/FAMILY-K, beside a record (image.json: the ELF, its sha256, the build and clone
# directories, the commit, the tier) that bar-take.py assemble reads and LB-IMAGES holds every ISO to. The clone is
# removed once the ELF is out; its path stays in the record, which no other image may share. A shipped kernel only:
# an ELF holding the lock ledger's text is refused.
#
#   tests/mpx6-smp.d/bar-build.sh REPO COMMIT native|release FAMILY K OUT
set -euo pipefail
. "$(dirname "$0")/../../tools/lib.sh"
[ $# -eq 6 ] || die 'usage: bar-build.sh REPO COMMIT native|release FAMILY K OUT'
repo=$1 commit=$2 tier=$3 fam=$4 k=$5 out=$6
case $tier in native) flags=() ;; release) flags=(--release) ;; *) die "a tier is native or release, not $tier" ;; esac
case $fam$k in *[!A-Za-z0-9]*) die "FAMILY and K are letters and digits: $fam $k" ;; esac
dir=${fam%2}-$k # the plant: a second family builds into the first's directory
kdir=$out/kernels/$dir clone=$out/clones/$dir
# one directory an image (the shared build directory measured the wrong kernel): LB-IMAGES's red, by name, here too
if [ -e "$kdir" ] || [ -e "$clone" ]; then
    printf 'FAIL LB-IMAGES build: %s %s was built before (%s or %s exists): one directory an image\n' "$fam" "$k" "$kdir" "$clone"
    exit 1
fi
mkdir -p "$out/kernels" "$out/clones"
git -c safe.directory='*' clone -q --no-hardlinks --no-checkout "$repo" "$clone"
git -c safe.directory='*' -C "$clone" checkout -q --detach "$commit"
[ "$(git -c safe.directory='*' -C "$clone" rev-parse HEAD)" = "$(git -c safe.directory='*' -C "$repo" rev-parse "$commit^{commit}")" ] \
    || die "$clone is not at $commit"
(cd "$clone" && tools/build-kernel ${flags[@]+"${flags[@]}"} --src kernel/kmain_console.lu "$kdir") > "$out/kernels/$dir.log" 2>&1 \
    || { tail -n 5 "$out/kernels/$dir.log" >&2; die "the $tier kernel of $dir did not build"; }
elf=$kdir/kmain_console.elf
[ -f "$elf" ] || die "no $elf"
! grep -aq 'klock-ledger' "$elf" || die "$elf holds the lock ledger: a test build, not a shipped kernel"
sha=$(sha256_of "$elf")
rm -rf "$clone"
python3 -I -c 'import json, sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' \
    kernel_file "$elf" sha256 "$sha" build "$kdir" clone "$clone" commit "$commit" tier "$tier" > "$kdir/image.json"
printf 'bar-build: %s %s kernel at %s, sha256 %s, in %s\n' "$dir" "$tier" "$commit" "$sha" "$kdir"
