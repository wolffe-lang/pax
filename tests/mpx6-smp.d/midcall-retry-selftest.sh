#!/usr/bin/env bash
# tests/mpx6-smp.d/midcall-retry-selftest.sh — the interim retry of MM-MIDCALL-OFFLOCK's percentage verdict under
# TCG (midcall-retry.sh), proved on canned boot outputs: no QEMU, no kernel. A fake `boot` stands in for the suite's
# own: it prints the canned rows output of its attempt, sets rc and halted as the suite's does, writes the log and its
# .meta. Each row is `PASS MR-…` or `FAIL MR-…`; exit 1 if any failed.
#
#   bash tests/mpx6-smp.d/midcall-retry-selftest.sh
#
#   MR-FIRST-GREEN   a green first boot: one boot, no retry, no summary line
#   MR-RETRY-GREEN   red on the percentage verdict alone under TCG, then green: two boots, final=green, rc 0
#   MR-RECORD        that case keeps the first reading: on the summary line, in <log>.rows.txt byte for byte, the
#                    first log intact, no column-0 FAIL left standing for it, the first FAIL line shown as RETRIED-RED
#   MR-RED-RED       red then red: final=red, rc 1, the retry's own FAIL line shown
#   MR-OTHER-ROW     the percentage verdict plus any other failing row: one boot, red
#   MR-KVM           red under KVM: one boot, red, reason=kvm
#   MR-NOACCEL       red with no accelerator said: one boot, red
#   MR-STRUCTURAL    the row's structural fails (not the percentage): one boot, red
#   MR-RETRY-OTHER   the retry green on this row, red on another: final=red, rc 1
#   MR-BUDGET        two retried boots spend the budget (2); the third red boot is not retried: reason=budget, red
#   MR-PRIOR-RC      a red earlier in the run survives a green retry (rc stays 1)
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d "${TMPDIR:-/tmp}/midretry.XXXXXX")
trap 'rm -rf "$t"' EXIT
bad=0
row() { if [ "$2" = 0 ]; then echo "PASS $1: $3"; else echo "FAIL $1: $3"; bad=1; fi; }
die() { echo "midcall-retry-selftest: $*" >&2; exit 2; }
. "$here/midcall-retry.sh"

PCT_RED='FAIL MM-MIDCALL-OFFLOCK smp=16 memory: the churn: the calls other than memory calls spun 1.026101% of the window under the kernel lock (spin-cycles 87974058, window-cycles 8573622951; under 1%; gross-spin-cycles 322533616, observer-cycles 234559558)'
PCT_RED2='FAIL MM-MIDCALL-OFFLOCK smp=16 memory: the churn: the calls other than memory calls spun 1.500000% of the window under the kernel lock (spin-cycles 1, window-cycles 1; under 1%; gross-spin-cycles 1, observer-cycles 1)'
PCT_GREEN='PASS MM-MIDCALL-OFFLOCK smp=16 memory: the churn: the calls other than memory calls spun 0.358000% of the window under the kernel lock (spin-cycles 1, window-cycles 1; under 1%; gross-spin-cycles 1, observer-cycles 1)'
STRUCT_RED='FAIL MM-MIDCALL-OFFLOCK smp=16 memory: the churn: expected one complete unique windows'
OTHER_RED='FAIL MM-KLOCK-USE smp=16 memory: some other row'
PASSES='PASS SMP-KLOCK smp=16 memory: none
PASS MM-ENTRY-OFFLOCK smp=16 memory: none'

# attempt N of a case: $t/case/N.out (the rows output), N.rc; accel: $t/case/accel (empty: no meta)
mk() { # NAME ATTEMPT RC ACCEL-or-- LINES...: one attempt's canned output
    local n=$1 a=$2 r=$3; shift 3
    mkdir -p "$t/$n"; printf '%s\n' "$@" > "$t/$n/$a.out"; printf '%s\n' "$r" > "$t/$n/$a.rc"
}
boot() { # LOG ...: the canned attempt for the current case
    local log=$1
    local k; k=$(cat "$t/calls" 2>/dev/null || echo 0); k=$((k + 1)); echo "$k" > "$t/calls"
    printf '%s\n' "$log" >> "$t/logs"
    printf 'tier fw %s:\n' "$(basename "$log" .log)"
    printf 'serial of boot %s\n' "$k" > "$log"
    if [ -s "$t/$CASE/accel" ]; then printf 'firmware: bios\naccel: %s\n' "$(cat "$t/$CASE/accel")" > "$log.meta"; fi
    cat "$t/$CASE/$k.out"
    halted=1
    [ "$(cat "$t/$CASE/$k.rc")" = 0 ] || rc=1
}
# CASE [PRIOR-RC]: run the wrapper once on a fresh log dir; output in $t/out, boots in $t/calls
once() {
    CASE=$1; rc=${2:-0}; halted=1
    rm -f "$t/calls" "$t/logs"; rm -rf "$t/w"; mkdir -p "$t/w"
    MIDCALL_RETRIED=0
    midcall_boot "$t/w/smp-bios-memplain-16.log" bios x.iso 300 0 --kind memory -- -smp 16 > "$t/out" 2>&1
}
calls() { cat "$t/calls" 2>/dev/null || echo 0; }
linesof() { grep -c "$1" "$t/out" || true; }

mk green 1 0 -- "$PASSES" "$PCT_GREEN"; echo tcg > "$t/green/accel"
once green
row MR-FIRST-GREEN $(( $(calls) != 1 || rc != 0 || $(linesof '^MM-MIDCALL-RETRY') != 0 )) "boots $(calls), rc $rc, summary lines $(linesof '^MM-MIDCALL-RETRY') (want 1, 0, 0)"

mk rg 1 1 -- "$PASSES" "$PCT_RED"; mk rg 2 0 -- "$PASSES" "$PCT_GREEN"; echo tcg > "$t/rg/accel"
once rg
row MR-RETRY-GREEN $(( $(calls) != 2 || rc != 0 )) "boots $(calls), rc $rc: $(grep '^MM-MIDCALL-RETRY' "$t/out" | grep -c 'final=green') final=green line (want 2, 0, 1)"
r=1
[ "$(cat "$t/w/smp-bios-memplain-16.log")" = 'serial of boot 1' ] && \
grep -q '^MM-MIDCALL-RETRY .*first=1\.026101%' "$t/out" && \
{ printf '%s\n' "$PASSES" "$PCT_RED" | cmp -s - "$t/w/smp-bios-memplain-16.log.rows.txt"; } && \
[ "$(linesof '^FAIL')" = 0 ] && grep -q '^RETRIED-RED MM-MIDCALL-OFFLOCK .*1\.026101%' "$t/out" && \
grep -q 'retry=0\.358000%' "$t/out" && r=0
row MR-RECORD $r "first reading on the line, rows.txt kept, first log intact, no column-0 FAIL, RETRIED-RED shown"

mk rr 1 1 -- "$PASSES" "$PCT_RED"; mk rr 2 1 -- "$PASSES" "$PCT_RED2"; echo tcg > "$t/rr/accel"
once rr
r=1; grep -q 'final=red' "$t/out" && grep -q '^FAIL MM-MIDCALL-OFFLOCK.*1\.500000%' "$t/out" && r=0
row MR-RED-RED $(( $(calls) != 2 || rc != 1 || r )) "boots $(calls), rc $rc, final=red line and the retry's FAIL line: $([ $r = 0 ] && echo present || echo absent) (want 2, 1, present)"

mk oth 1 1 -- "$PASSES" "$PCT_RED" "$OTHER_RED"; mk oth 2 0 -- "$PASSES" "$PCT_GREEN"; echo tcg > "$t/oth/accel"
once oth
row MR-OTHER-ROW $(( $(calls) != 1 || rc != 1 )) "boots $(calls), rc $rc (want 1, 1)"

mk kvm 1 1 -- "$PASSES" "$PCT_RED"; mk kvm 2 0 -- "$PASSES" "$PCT_GREEN"; echo kvm > "$t/kvm/accel"
once kvm
row MR-KVM $(( $(calls) != 1 || rc != 1 || $(linesof 'MM-MIDCALL-RETRY.*reason=kvm') != 1 )) "boots $(calls), rc $rc, reason=kvm lines $(linesof 'MM-MIDCALL-RETRY.*reason=kvm') (want 1, 1, 1)"

mk noacc 1 1 -- "$PASSES" "$PCT_RED"; mk noacc 2 0 -- "$PASSES" "$PCT_GREEN"; : > "$t/noacc/accel"
once noacc
row MR-NOACCEL $(( $(calls) != 1 || rc != 1 || $(linesof 'MM-MIDCALL-RETRY.*reason=no-accel') != 1 )) "boots $(calls), rc $rc (want 1, 1, a reason=no-accel line)"

mk st 1 1 -- "$PASSES" "$STRUCT_RED"; mk st 2 0 -- "$PASSES" "$PCT_GREEN"; echo tcg > "$t/st/accel"
once st
row MR-STRUCTURAL $(( $(calls) != 1 || rc != 1 )) "boots $(calls), rc $rc (want 1, 1)"

mk ro 1 1 -- "$PASSES" "$PCT_RED"; mk ro 2 1 -- "$PASSES" "$PCT_GREEN" "$OTHER_RED"; echo tcg > "$t/ro/accel"
once ro
row MR-RETRY-OTHER $(( $(calls) != 2 || rc != 1 || $(linesof 'final=red') != 1 )) "boots $(calls), rc $rc, final=red $(linesof 'final=red') (want 2, 1, 1)"

# budget: three boots in one run, every first read red; the retries of the first two green
mk bud 1 1 -- "$PASSES" "$PCT_RED"; mk bud 2 0 -- "$PASSES" "$PCT_GREEN"
mk bud 3 1 -- "$PASSES" "$PCT_RED"; mk bud 4 0 -- "$PASSES" "$PCT_GREEN"
mk bud 5 1 -- "$PASSES" "$PCT_RED"; echo tcg > "$t/bud/accel"
CASE=bud; rc=0; halted=1; rm -f "$t/calls" "$t/logs"; rm -rf "$t/w"; mkdir -p "$t/w"; MIDCALL_RETRIED=0
{ for n in 1 2 3; do midcall_boot "$t/w/b$n.log" bios x.iso 300 0 --kind memory -- -smp 16; done; } > "$t/out" 2>&1
row MR-BUDGET $(( $(calls) != 5 || rc != 1 || $(linesof 'reason=budget') != 1 || $(linesof 'budget=2/2') < 1 )) "boots $(calls), rc $rc, reason=budget lines $(linesof 'reason=budget') (want 5, 1, 1)"

once rg 1
row MR-PRIOR-RC $(( $(calls) != 2 || rc != 1 )) "boots $(calls), rc $rc (want 2, 1: the earlier red stands)"

exit $bad
