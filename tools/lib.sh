# lib.sh — shared by tools/* and tests/*. Source it; never run it.
# shellcheck shell=bash

PAX_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
PAX_BUILD=${PAX_BUILD:-$PAX_ROOT/build}
PAX_CACHE=${PAX_CACHE:-$PAX_ROOT/.pax-cache}

die() { printf '%s: %s\n' "${0##*/}" "$*" >&2; exit 2; }
say() { printf '%s: %s\n' "${0##*/}" "$*" >&2; }

need() {
    local t
    for t in "$@"; do
        command -v "$t" >/dev/null 2>&1 || die "missing tool: $t (this harness never installs anything; see README.md, 'Hosts')"
    done
}

# log_stderr LOG COMMAND...: keep stdout separate (for an ELF path), and copy
# live diagnostics to both stderr and the log. A successful tee cannot hide a failed build.
log_stderr() (
    set -o pipefail
    local log=$1; shift
    { "$@" 2>&1 >&3 | tee "$log" >&2; } 3>&1
)

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

# The serial log FILE, normalised: carriage returns and the ANSI escape
# sequences firmware consoles write are removed — CSI sequences (ESC [
# params letter, params including the private markers ? = < > that
# OVMF's console uses), charset switches (ESC ( B) and the
# single-character escapes (ESC c, SeaBIOS's reset; ESC 7 / 8).
serial_norm() {
    local esc
    esc=$(printf '\033')
    LC_ALL=C sed \
        -e "s/${esc}\[[0-9;?=<>]*[A-Za-z]//g" \
        -e "s/${esc}[()][A-Za-z0-9]//g" \
        -e "s/${esc}[c78DEHM=>]//g" \
        -e 's/\r//g' "$1"
}

# Load boot/limine.pin into LIMINE_VERSION / LIMINE_URL / LIMINE_SHA256.
load_limine_pin() {
    local pin=$PAX_ROOT/boot/limine.pin
    [ -f "$pin" ] || die "no $pin"
    # shellcheck disable=SC1090
    . "$pin"
    [ -n "${LIMINE_VERSION:-}" ] && [ -n "${LIMINE_URL:-}" ] && [ -n "${LIMINE_SHA256:-}" ] \
        || die "$pin must set LIMINE_VERSION, LIMINE_URL and LIMINE_SHA256"
    LIMINE_DIR=$PAX_CACHE/limine-$LIMINE_VERSION
}

# The UEFI firmware for QEMU: PAX_OVMF_CODE (and optionally
# PAX_OVMF_VARS) win; otherwise the first known distro path that exists.
# Prints "code vars" (vars may be empty) or nothing.
find_ovmf() {
    if [ -n "${PAX_OVMF_CODE:-}" ]; then
        printf '%s %s\n' "$PAX_OVMF_CODE" "${PAX_OVMF_VARS:-}"
        return
    fi
    local pair code vars
    for pair in \
        /usr/share/OVMF/OVMF_CODE_4M.fd:/usr/share/OVMF/OVMF_VARS_4M.fd \
        /usr/share/OVMF/OVMF_CODE.fd:/usr/share/OVMF/OVMF_VARS.fd \
        /usr/share/edk2/x64/OVMF_CODE.4m.fd:/usr/share/edk2/x64/OVMF_VARS.4m.fd \
        /usr/share/edk2-ovmf/x64/OVMF_CODE.fd:/usr/share/edk2-ovmf/x64/OVMF_VARS.fd \
        /usr/share/edk2/ovmf/OVMF_CODE.fd:/usr/share/edk2/ovmf/OVMF_VARS.fd \
        /usr/share/qemu/edk2-x86_64-code.fd:/usr/share/qemu/edk2-i386-vars.fd \
        /opt/homebrew/share/qemu/edk2-x86_64-code.fd:/opt/homebrew/share/qemu/edk2-i386-vars.fd \
        /usr/local/share/qemu/edk2-x86_64-code.fd:/usr/local/share/qemu/edk2-i386-vars.fd
    do
        code=${pair%%:*}; vars=${pair#*:}
        if [ -f "$code" ]; then
            [ -f "$vars" ] || vars=
            printf '%s %s\n' "$code" "$vars"
            return
        fi
    done
}

# Load kernel/wolf.pin. Two shapes (tools/fetch-wolf):
#   a SOURCE pin: WOLF_LANG_COMMIT (a full wolf-lang sha), built from
#     source, for a compiler feature no release carries yet (kw05, px02);
#   a RELEASE pin: WOLF_VERSION / WOLF_URL / WOLF_SHA256 /
#     WOLF_PIN_COMMIT, the archive by digest (px01).
# Exactly one shape, never both. Both set LUPIN_VERSION / LUPIN_SHA256.
# Sets WOLF_PIN_KIND (source | release) and the staged paths WOLF_DIR
# and LUPIN_DIR (tools/fetch-wolf, tools/fetch-lupin).
# PAX_WOLF_PIN (as02b) names another pin file of the same shapes: the
# kernel-as suite's seam wolf (tests/kernel-as.d/wolf.pin), a source pin
# of the wolf-lang commit that carries `--assembler` / WOLF_AS, while
# kernel/wolf.pin stays the release every kernel is built with.
load_wolf_pin() {
    local pin=${PAX_WOLF_PIN:-$PAX_ROOT/kernel/wolf.pin}
    [ -f "$pin" ] || die "no $pin"
    # shellcheck disable=SC1090
    . "$pin"
    [ -n "${LUPIN_VERSION:-}" ] && [ -n "${LUPIN_SHA256:-}" ] \
        || die "$pin must set LUPIN_VERSION and LUPIN_SHA256"
    if [ -n "${WOLF_LANG_COMMIT:-}" ]; then
        [ -z "${WOLF_VERSION:-}${WOLF_URL:-}${WOLF_SHA256:-}${WOLF_PIN_COMMIT:-}" ] \
            || die "$pin sets WOLF_LANG_COMMIT (a source pin) and release lines: one shape only"
        printf '%s' "$WOLF_LANG_COMMIT" | grep -Eq '^[0-9a-f]{40}$' \
            || die "$pin: WOLF_LANG_COMMIT must be a full 40-hex wolf-lang sha"
        WOLF_PIN_KIND=source
        WOLF_DIR=$PAX_CACHE/wolf-$WOLF_LANG_COMMIT
    else
        [ -n "${WOLF_VERSION:-}" ] && [ -n "${WOLF_URL:-}" ] && [ -n "${WOLF_SHA256:-}" ] \
            && [ -n "${WOLF_PIN_COMMIT:-}" ] \
            || die "$pin must set WOLF_LANG_COMMIT, or WOLF_VERSION, WOLF_URL, WOLF_SHA256 and WOLF_PIN_COMMIT"
        WOLF_PIN_KIND=release
        WOLF_DIR=$PAX_CACHE/wolf-$WOLF_VERSION
    fi
    LUPIN_DIR=$PAX_CACHE/lupin-$LUPIN_VERSION
}

# --- QEMU's human monitor on a pipe (px03) ----------------------------------
# tools/qemu-halt and tools/qemu-fault open the monitor's input on fd 3
# and its output on fd 4 (`-monitor pipe:BASE`, BASE.in / BASE.out).
# QEMU's readline echoes each command with cursor escapes and a
# `(qemu)` prompt; an answer has no end marker of its own, so every
# command is followed by `print` of a sentinel number, whose answer is
# that number alone on a line, and the reply is read up to it.
PAX_MON_SENTINEL=0x7061786d6f6e   # "paxmon"

# Read the monitor's output up to the sentinel's answer line; the raw
# text on stdout. Status 1 when it does not come within 20 seconds.
mon_until_sentinel() {
    local raw= line t0=$SECONDS
    while [ $((SECONDS - t0)) -lt 20 ]; do
        line=
        if IFS= read -r -t 1 line <&4; then
            raw+="$line"$'\n'
            [ "${line//$'\r'/}" = "$PAX_MON_SENTINEL" ] && { printf '%s' "$raw"; return 0; }
        else
            raw+="$line"   # a partial line: the rest comes with the next read
        fi
    done
    printf '%s' "$raw"
    return 1
}

# mon_cmd CMD OUT: send CMD to the monitor and write its answer to OUT,
# cleaned (CRs, escape sequences, the prompt and echo lines and the
# sentinel removed). Whatever an earlier exchange left unread in the
# pipe is drained first, so OUT holds CMD's answer only. Status 1 when
# the monitor does not answer.
mon_cmd() {
    local esc raw
    esc=$(printf '\033')
    printf 'print %s\n' "$PAX_MON_SENTINEL" >&3
    mon_until_sentinel >/dev/null || return 1
    printf '%s\nprint %s\n' "$1" "$PAX_MON_SENTINEL" >&3
    raw=$(mon_until_sentinel) || { printf '%s' "$raw" > "$2"; return 1; }
    printf '%s\n' "$raw" | LC_ALL=C sed -e 's/\r//g' -e "s/${esc}\[[0-9;?]*[A-Za-z]//g" \
        | LC_ALL=C grep -v -e '^(qemu)' -e "^$PAX_MON_SENTINEL\$" > "$2" || true
}
