#!/bin/sh
# Invoked by the image's su, with no interactive shell or user startup files.
PATH=/bin:/usr/bin
SHELL=/bin/sh
export PATH SHELL
umask 077

step() { printf 'PXG-MOLT STEP %s\n' "$1"; }
refuse() { printf 'PXG-MOLT CHECK %s\n' "$1" >&2; exit 1; }
check_bytes() {
    got_length=$(wc -c < "$1") || return 1
    [ "$got_length" -eq "$2" ] || return 1
    got_digest=$(sha256sum "$1") || return 1
    [ "${got_digest%% *}" = "$3" ]
}

step user
[ "$(id -u)" = 1000 ] && [ "$HOME" = /home/pax ] || refuse 'not the ordinary pax account'
printf 'PXG-MOLT UID 1000 HOME /home/pax\n'
/bin/pxg --version || exit $?
# The live leg uses the system clock, guest resolver and image's default CA bundle.
case $1 in
    live)
        repo=https://pkg.lupp.us/pax/
        set --
        date -u
        cat /etc/resolv.conf
        ;;
    offline)
        repo=file:///pxg-molt/repo
        set -- --now 2026-12-13T09:16:24Z
        ;;
    *) refuse 'unknown repository mode' ;;
esac

step anchor
anchor=/pxg-molt/1.root.json
check_bytes "$anchor" 2305 c770e228533144c436ae8e5ee8d62de0a74f56c5bf9e7aade0259701b7b2b0f3 || refuse 'public root fingerprint or length'
work=$HOME/pxg-molt-witness
root=$work/root
mkdir "$work" && mkdir "$root" && cd "$work" || refuse 'cannot make a new home-local root'
TMPDIR=$work
export TMPDIR

step bootstrap
/bin/pxg bootstrap --repo "$repo" --root "$anchor" --state "$work/trust" "$@" || exit $?
step update
/bin/pxg update --repo "$repo" --state "$work/trust" "$@" || exit $?
step init
/bin/pxg init --root "$root" --repo "$repo" --pinned-root "$anchor" --arch x86_64 --slot default "$@" || exit $?
step install
/bin/pxg install --root "$root" molt=0.1.0-1 "$@" || exit $?

step signed-objects
# These are the signed v5 target entries for this immutable package version.
cache=$root/var/cache/paxage/objects/sha256
payload=94cedca3da4b5f80f9af4b8b1dfd0b3d49d43898a09729852d960785494776cb
manifest=4d4cbd7b3baace66d0368450d6f732aacd3656583f6c968c37b132ac7c7b0e70
check_bytes "$cache/$payload" 1926656 "$payload" || refuse 'cached payload does not match signed targets'
check_bytes "$cache/$manifest" 1970 "$manifest" || refuse 'cached manifest does not match signed targets'
printf 'PXG-MOLT SIGNED OBJECTS OK\n'

step installed-bytes
# The authenticated manifest and the payload tar member agree on length/digest.
bin=$root/bin/molt
printf X >> "$bin" || refuse 'cannot plant installed byte'
check_bytes "$bin" 1430088 15b9b221d6ba62b6d710d8b820c5caf4661e45942b4b28d2ead873c9588ee9c9 || refuse 'installed binary does not match signed manifest'
/bin/pxg verify --root "$root" || exit $?
printf 'PXG-MOLT INSTALLED BYTES OK\n'

step execute
"$bin" --version || exit $?
answer=$(printf 'PAX\n' | "$bin" -n 's/^PAX$/molt ran/p') || exit $?
[ "$answer" = 'molt ran' ] || refuse 'installed molt did not process input'
printf 'PXG-MOLT EXECUTION OK\n'

step remove
/bin/pxg remove --root "$root" molt "$@" || exit $?
[ ! -e "$bin" ] && [ ! -L "$bin" ] || refuse 'removed binary is still present'
printf 'PXG-MOLT REMOVED OK\n'
