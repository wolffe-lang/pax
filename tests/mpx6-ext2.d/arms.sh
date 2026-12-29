#!/usr/bin/env bash
# Five kernels, the same four rows of tests/mpx6-ext2, in rotation on one runner: a comparison of times, never merged.
# tests/mpx6-ext2 hands over to this file on this branch. arms.py builds, boots and judges; PAX_DIRHINT_BOOTS=backward (the
# workflow's dirhint_boots input, which nothing else reads here) turns the order round.
#
# Everything is written under build/mpx6-ext2 as it happens, by names the workflow's upload step takes whatever this exits
# with: run.txt (every reading and the decision), logs/*.log (a row script's own output), serial/*.serial.log (a guest's console).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/../../tools/lib.sh"
cd "$PAX_ROOT"
out=$PAX_BUILD/mpx6-ext2
[ ! -e "$out/run.txt" ] || { echo "arms: $out was used already" >&2; exit 2; }
mkdir -p "$out/work/pax"
GT_BEGAN=$(date +%s)
export GT_BEGAN PAX_CACHE PYTHONDONTWRITEBYTECODE=1
unset PAX_KERNEL_COMMIT

fetch() {
    local c
    git init -q "$out/work/pax"
    for c in $(python3 -I "$here/arms.py" commits); do
        tools/fetch-retry "$out/work/pax" https://github.com/wolffe-lang/pax.git "$c" "$c" || return 1
    done
}

all() {
    echo "arms: order ${PAX_DIRHINT_BOOTS:-forward}, $(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo 2>/dev/null | sort -u), $(qemu-system-x86_64 --version 2>/dev/null | sed -n 1p)"
    python3 -I "$here/arms.py" selftest || return 2
    fetch || { echo 'arms: the commits could not be had'; return 2; }
    python3 -I "$here/arms.py" run "$out"
}

rc=0
all 2>&1 | tee "$out/run.txt" || rc=$?
echo "arms: exit $rc" | tee -a "$out/run.txt"
exit "$rc"
