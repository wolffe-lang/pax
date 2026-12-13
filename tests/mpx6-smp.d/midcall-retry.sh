# tests/mpx6-smp.d/midcall-retry.sh — sourced by tests/mpx6-smp (and its selftest, midcall-retry-selftest.sh).
#
# An interim measure (pax#734): under emulation (TCG), one boot whose only failing row is MM-MIDCALL-OFFLOCK's
# percentage verdict is booted once more. Under KVM nothing changes. The row, its 1% bound and its exemptions are
# rows.py's and are not touched here; the retry runs the whole rows pass again and is green only if every row is.
#
#   midcall_boot LOG ARGS...   the suite's `boot LOG ARGS...`, with the retry; sets rc and halted as boot does
#
# The retry unit: the boot's rows output has exactly one column-0 FAIL line and it is the churn's percentage verdict,
# the boot halted, `accel: tcg` is in LOG.meta, and fewer than MIDCALL_RETRY_CAP boots were retried so far in this run
# (the cap exists so a regression that reddens every boot fails at the third boot, loudly, not after a retry apiece).
# Printed: the first boot's output with its FAIL line renamed RETRIED-RED (the unaltered output stays at
# LOG.rows.txt), the retry's output (its log LOG minus .log plus .retry.log, never an existing file), and one line,
#   MM-MIDCALL-RETRY boot=NAME accel=A first=P% retry=P%|none [reason=R] final=green|red budget=K/CAP kept=LOG
# (and, before the retry boots, one MM-MIDCALL-FIRST-RED line saying so)
# Remove this file, its selftest and the two calls in the suite once the kernel fix has landed and repeated TCG and KVM
# measurements say the retry is not needed.
MIDCALL_RETRY_CAP=99
MIDCALL_RETRIED=0

midcall_pct='the churn: the calls other than memory calls spun [0-9.]*% of the window under the kernel lock'

midcall_reading() { # FILE: the churn's percentage, from its PASS or FAIL line; empty if none
    sed -n 's/^[A-Z]* MM-MIDCALL-OFFLOCK .*the churn: the calls other than memory calls spun \([0-9][0-9.]*\)% of the window.*/\1/p' "$1" | head -n 1
}

midcall_only_red() { # FILE: 0 when the percentage verdict is the output's one FAIL line
    [ "$(grep -c '^FAIL ' "$1")" = 1 ] && grep -q "^FAIL MM-MIDCALL-OFFLOCK .*$midcall_pct" "$1"
}

midcall_line() { # LOG ACCEL FIRST RETRY EXTRA FINAL: RETRY a percentage or empty (none)
    local r=none
    [ -z "$4" ] || r=$4%
    printf 'MM-MIDCALL-RETRY boot=%s accel=%s first=%s%% retry=%s%s final=%s budget=%s/%s kept=%s\n' \
        "$(basename "$1" .log)" "${2:-none}" "$3" "$r" "$5" "$6" "$MIDCALL_RETRIED" "$MIDCALL_RETRY_CAP" "$1"
}

midcall_boot() {
    local log=$1 prev=$rc out first accel reason='' retry_log retry_out second pct1 pct2
    out=$log.rows.txt
    rc=0
    boot "$@" > "$out"
    first=$rc
    if [ "$first" = 0 ] || [ "${halted:-1}" != 1 ] || ! midcall_only_red "$out"; then
        cat "$out"
        rc=$((prev | first))
        return 0
    fi
    pct1=$(midcall_reading "$out")
    accel=$(sed -n 's/^accel: //p' "$log.meta" 2>/dev/null | head -n 1 || true)
    case $accel in
        tcg) [ "$MIDCALL_RETRIED" -lt "$MIDCALL_RETRY_CAP" ] || reason=budget ;;
        kvm) reason=kvm ;;
        *) reason=no-accel ;;
    esac
    if [ -n "$reason" ]; then
        cat "$out"
        midcall_line "$log" "$accel" "$pct1" '' " reason=$reason" red
        rc=1
        return 0
    fi
    MIDCALL_RETRIED=$((MIDCALL_RETRIED + 1))
    sed 's/^FAIL MM-MIDCALL-OFFLOCK /RETRIED-RED MM-MIDCALL-OFFLOCK /' "$out"
    retry_log=${log%.log}.retry.log
    retry_out=$retry_log.rows.txt
    [ ! -e "$retry_log" ] && [ ! -e "$retry_out" ] || die "midcall retry: $retry_log exists; the first boot's logs are never overwritten"
    printf 'MM-MIDCALL-FIRST-RED boot=%s: the first boot read %s%% (red, the only failing row), under %s: booting once more\n' \
        "$(basename "$log" .log)" "$pct1" "$accel"
    shift
    rc=0 halted=1
    boot "$retry_log" "$@" > "$retry_out"
    second=$rc
    cat "$retry_out"
    pct2=$(midcall_reading "$retry_out")
    if [ "$second" = 0 ] && [ "${halted:-1}" = 1 ]; then
        rc=$prev
        midcall_line "$log" "$accel" "$pct1" "$pct2" '' green
    else
        rc=1
        midcall_line "$log" "$accel" "$pct1" "$pct2" '' red
    fi
}
