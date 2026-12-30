#!/bin/pelt
# Passwordless root entry for the live medium only. Not installed login.
# The terminal is root's again first, as login(1) gives a terminal to the
# account it logs in (px98; a kernel that keeps no owner refuses it, and
# the login goes on; a medium with no chown skips it).
# px118: how the previous boot ended, from the kernel's marks, into this
# boot's /var/log/boot.log (user/bootlog), before the first prompt.
[ ! -x /bin/pax-boot-status ] || /bin/pax-boot-status record
# px112 (R-px112-7): the boot's hooks, each file of /etc/pax-boot.d in name
# order, each a job of its own (so a key typed here signals none of what it
# starts), its standard input /dev/null, as /bin/login runs them on an
# installed system: burrowd, the ssh server, among them.
if [ -d /etc/pax-boot.d ]; then
    set -m
    for hook in /etc/pax-boot.d/*; do
        case ${hook##*/} in .*) continue ;; esac
        [ -f "$hook" ] && [ -x "$hook" ] && "$hook" < /dev/null
    done
    set +m
fi
esc=$(printf '\033')
# What was typed before a prompt is no answer to it (a key pressed for the
# firmware's setup): read and thrown away, on a medium that has stty and cat.
drop_early() {
    [ -x /bin/stty ] && [ -x /bin/cat ] || return 0
    /bin/stty -icanon min 0 time 0 2>/dev/null || return 0
    /bin/cat > /dev/null
    /bin/stty icanon min 1 time 0
}
# A key without a letter is no part of a name: what it sent is taken out of
# `account`. ESC [ to its final byte (the screen's F1 to F5 are ESC [ [ and a
# letter), ESC O and a letter, Escape alone, any other control byte.
only_letters() {
    kept=
    while :; do
        case $account in *[[:cntrl:]]*) ;; *) break ;; esac
        head=${account%%[[:cntrl:]]*}
        rest=${account#"$head"}
        kept=$kept$head
        account=${rest#?}
        case $rest in
            "${esc}[["[A-E]*) account=${rest#????} ;;
            "${esc}["*)
                account=${rest#??}
                while :; do case $account in [\ -?]*) account=${account#?} ;; *) break ;; esac; done
                account=${account#?} ;;
            "$esc"O[A-DFHP-S]*) account=${rest#???} ;;
        esac
    done
    account=$kept$account
}
printf 'You are running from PAX live media, not the installed system.\n'
printf 'Sign in as root here. The live console does not ask for a password.\n'
cmdline_file=/proc/cmdline
if [ -r "$cmdline_file" ] && IFS= read -r boot_words < "$cmdline_file"; then
    case " $boot_words " in
        *" pax.upgrade "*) printf 'After signing in, run pax-install --upgrade to review the changes.\n' ;;
    esac
fi
while :; do
    drop_early
    printf 'login: '
    IFS= read -r account || exit 0
    only_letters
    if [ "$account" = root ]; then
        export HOME=/root USER=root LOGNAME=root PATH=/bin TERM=linux
        [ ! -f /etc/shrc ] || export ENV=/etc/shrc
        cd /root || exit 1
        [ ! -x /bin/chown ] || { /bin/chown 0:0 /dev/stdin 2>/dev/null && /bin/chmod 600 /dev/stdin 2>/dev/null; }
        exec /bin/pelt -i -m
    fi
    printf 'Only root is available on the live medium.\n'
done
