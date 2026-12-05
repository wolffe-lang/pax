#!/usr/bin/env bash
# notes/syscall-boundaries/rig/step.sh WHAT [ARGS…] — one step of the boundary rows' local takes, run by the recorder
# (tools/gauntlet-record.sh --steps, a manifest beside this file) from a clean checkout of the head, under take.sh's
# locks. lib.sh (GAUNTLET_RIG_DIR's) gives the host's facts and `ctr`.
#   preflight       the host has what the steps use: KVM, the engine, the images
#   ci-plan         tests/ci-plan
#   selftest        U12's judges (tests/mpx3-user.d/boundaries/selftest.py), the mm census and its selftest
#   u12 ARGS        tests/mpx3-user.d/boundaries/rows.py ARGS, in a container with KVM and the pinned wolf
#   mpx3-user ARGS  tests/mpx3-user ARGS, the same way (U0-U12)
#   mpx5-trace ARGS tests/mpx5-trace ARGS, the same way
#   sudo-build ARGS tests/mpx5-sudo --only build ARGS, in a container
#   sudo-auth       tests/mpx5-sudo --only auth on the host (its Ubuntu containers, notes/px106/rig/docker-like)
#   sudo-boot ARGS  tests/mpx5-sudo --images the build ARGS, in a container with KVM
# A suite's `SUITE: FAIL ROW …` line reaches the record at column 0 as `FAIL ROW …` (`lift`), as rows.py's own
# `FAIL ROW …` lines do; no other line changes. The step's exit is the suite's.
set -uo pipefail
trap 'exit 143' TERM; trap 'exit 130' INT; trap 'exit 129' HUP
# shellcheck disable=SC1091
. "${GAUNTLET_RIG_DIR:?run by the recorder}/lib.sh"
cd "$CO" || exit 2
lift() { "$@" 2>&1 | sed -u -E 's/^(mpx3-user|mpx5-sudo|mpx5-trace): FAIL /FAIL /'; return "${PIPESTATUS[0]}"; }
wolfed() { # KVM CMD...: CMD in the CI image with the kernel's pinned wolf fetched into PAX_CACHE
    local kvm=$1; shift
    ctr "$kvm" localhost/px75-ubuntu:2 bash -c 'export PAX_WOLF=$(tools/fetch-wolf | tail -n 1) && "$@"; exit $?' x "$@"
}
what=${1:?}; shift
case $what in
    preflight)
        [ -c /dev/kvm ] && [ -w /dev/kvm ] || echo "REFUSED no-kvm /dev/kvm is not usable"
        [ -x "$P" ] || echo "REFUSED no-engine $P"
        for i in localhost/px75-ubuntu:2 localhost/px103-sudo:1 localhost/px106-auth:1; do
            "$P" image inspect "$i" > /dev/null 2>&1 || echo "REFUSED no-image $i"
        done
        command -v python3 > /dev/null || echo "REFUSED no-python3 on the host"
        echo "preflight: kvm, engine, images and python3 looked at; the slot's CPUs $CPUS"
        exit 0 ;;
    ci-plan) ctr 0 localhost/px75-ubuntu:2 python3 -I tests/ci-plan ;;
    selftest) ctr 0 localhost/px75-ubuntu:2 bash -c 'python3 -I tests/mpx3-user.d/boundaries/selftest.py &&
        python3 -I tests/mpx6-smp.d/mm-census.py . && python3 -I tests/mpx6-smp.d/mm-census.py --selftest' ;;
    u12) lift wolfed 1 python3 -I tests/mpx3-user.d/boundaries/rows.py "$@" ;;
    mpx3-user) lift wolfed 1 tests/mpx3-user "$@" ;;
    mpx5-trace) lift wolfed 1 tests/mpx5-trace "$@" ;;
    sudo-build) lift wolfed 0 tests/mpx5-sudo --only build "$@" ;;
    sudo-auth) export PODMAN=$P MEM=${MEM:-12g} CPUS PAX_ENGINE=$CO/notes/px106/rig/docker-like
        lift taskset -c "$CPUS" tests/mpx5-sudo --only auth --images "$PAX_BUILD/mpx5-sudo" < /dev/null ;;
    sudo-boot) lift ctr 1 localhost/px75-ubuntu:2 bash -c 'tests/mpx5-sudo --images "$PAX_BUILD/mpx5-sudo" "$@"; exit $?' x "$@" ;;
    *) echo "step.sh: no step $what"; exit 2 ;;
esac
