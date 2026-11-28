#!/bin/sh
# Test fixture, executed only in dedicated prepared roots, never sourced from HOME.
set -u
umask 022
profile=${1:?standard or minimal}
case $profile in standard|minimal) ;; *) exit 75 ;; esac
uid=$(/bin/id -u); who=/home/pax; [ "$uid" != 0 ] || who=/home/den-root
printf 'DENC_SESSION_BEGIN %s %s\n' "$uid" "$profile"
export LC_ALL=C TZ=UTC PATH=/bin SHELL=/bin/sh GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1
unset ENV BASH_ENV EDITOR VISUAL GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_INDEX_VERSION GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_PROTOCOL_FROM_USER GIT_ALLOW_PROTOCOL GIT_SSH GIT_SSH_COMMAND GIT_SSH_VARIANT DEN_UPLOAD_PACK DEN_RECEIVE_PACK DEN_TLS_ROOTS DEN_HTTP_USER DEN_HTTP_TOKEN TZDIR
export GIT_EDITOR=false GIT_PAGER=cat PAGER=cat GIT_OPTIONAL_LOCKS=0
export GIT_AUTHOR_NAME='Den Contract' GIT_AUTHOR_EMAIL=contract@example.invalid GIT_COMMITTER_NAME='Den Contract' GIT_COMMITTER_EMAIL=contract@example.invalid
export GIT_AUTHOR_DATE='1700000000 +0000' GIT_COMMITTER_DATE='1700000000 +0000'
localtime=0; [ ! -e /etc/localtime ] || localtime=1
zoneinfo=0; [ ! -e /usr/share/zoneinfo/UTC ] || zoneinfo=1
set -- $(/bin/sha256sum /bin/den); binary=$1
version=$(/bin/den --version) || exit 75
alias=$(/bin/readlink /bin/git) || exit 75
printf 'DENC_VERSION %s\nDENC_ALIAS %s\n' "$version" "$alias"
printf 'DENC_META %s %s %s localtime=%s zoneinfo=%s\n' "$uid" "$profile" "$binary" "$localtime" "$zoneinfo"
[ "$profile" != minimal ] || { [ "$localtime$zoneinfo" = 00 ] || exit 75; }
fail() { printf 'DENC_SETUP_FAIL %s\n' "$*"; [ ! -f "$trace" ] || /bin/cat "$trace"; exit 75; }
must() { "$@" >>"$trace" 2>&1 || fail "$*"; }
begin() { name=$1; repo=$BASE/$name; /bin/den-witness --snap "$repo" >"$BASE/before" || fail snapshot-before; }
finish() {
    /bin/den-witness --snap "$repo" >"$BASE/after" || fail snapshot-after
    printf 'DENC_BEGIN %s %s %s %s\nDENC_STATUS\n%s\nDENC_OUT\n' "$name" "$filesystem" "$uid" "$profile" "$status"
    /bin/den-witness --hex "$BASE/out" || fail stdout
    printf 'DENC_ERR\n'; /bin/den-witness --hex "$BASE/err" || fail stderr
    printf 'DENC_BEFORE\n'; /bin/cat "$BASE/before"
    printf 'DENC_AFTER\n'; /bin/cat "$BASE/after"
    printf 'DENC_END\n'
}
run() { "$@" >"$BASE/out" 2>"$BASE/err"; status=$?; finish; }
seed_repo() { repo=$BASE/$1; must /bin/mkdir "$repo"; cd "$repo" || fail cd; must /bin/den init; printf 'sample\n' >file.txt; must /bin/den add file.txt; }
date_display_action() {
    /bin/den init >>"$trace" || return $?
    /bin/den add file.txt >>"$trace" || return $?
    /bin/den commit -m dates >>"$trace" || return $?
    for zone in UTC Missing/Zone; do
        /bin/env TZ="$zone" TZDIR="$BASE/empty-path" /bin/den log -1 --date=local --format=%ad || return $?
    done
    (unset TZ; export TZDIR="$BASE/empty-path"; /bin/den log -1 --date=local --format=%ad)
}
submodule_action() {
    /bin/env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always /bin/den clone -q --recurse-submodules "file://$BASE/parent-src" "$repo" || return $?
    (cd "$repo" && /bin/den submodule status)
}
for filesystem in ram home; do
    BASE=/tmp/den-contract-$uid; [ "$filesystem" != home ] || BASE=$who/den-contract
    [ ! -e "$BASE" ] || { printf 'DENC_SETUP_FAIL reused-root\n'; exit 75; }
    /bin/mkdir -p "$BASE/home" "$BASE/xdg" "$BASE/template" "$BASE/empty-path" || exit 75
    trace=$BASE/setup.log
    export HOME=$BASE/home XDG_CONFIG_HOME=$BASE/xdg GIT_TEMPLATE_DIR=$BASE/template GIT_CONFIG_GLOBAL=$BASE/global
    printf '[user]\n\tname = Den Contract\n\temail = contract@example.invalid\n[color]\n\tui = never\n[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n' >"$GIT_CONFIG_GLOBAL"
    seed_repo sample
    must /bin/mkdir -p .git/hooks
    printf '#!/bin/sh\nprintf executed >hook-ran\n' >.git/hooks/pre-commit.sample
    must /bin/chmod 755 .git/hooks/pre-commit.sample
    begin sample; run /bin/den commit -m sample
    seed_repo live-hook
    must /bin/mkdir -p .git/hooks
    printf '#!/bin/sh\nprintf executed >hook-ran\n' >.git/hooks/pre-commit
    must /bin/chmod 755 .git/hooks/pre-commit
    begin live-hook; run /bin/den commit -m live
    seed_repo zone
    begin zone
    run /bin/env TZ=NPT-5:45 GIT_AUTHOR_DATE=2023-11-15T03:58:20 GIT_COMMITTER_DATE=2023-11-15T03:58:20 /bin/den commit -m zone
    cd "$BASE" || fail cd
    must /bin/mkdir "$BASE/date-display"
    cd "$BASE/date-display" || fail cd
    printf 'sample\n' >file.txt
    begin date-display; run date_display_action
    cd "$BASE" || fail cd
    must /bin/cp -R /etc/den-fixtures/child-src "$BASE/child-src"
    must /bin/cp -R /etc/den-fixtures/parent-src "$BASE/parent-src"
    begin submodule; run submodule_action
    cd "$BASE" || fail cd
    begin submodule-policy; run /bin/den clone -q --recurse-submodules "file://$BASE/parent-src" "$repo"
    cd "$BASE" || fail cd
    must /bin/cp -R /etc/den-fixtures/symlink-src "$BASE/symlink-src"
    must /bin/den clone -q "file://$BASE/symlink-src" "$BASE/symlink-pull"
    /bin/cat "$BASE/symlink-src/target-id" >"$BASE/symlink-src/refs/heads/main" || fail advance-remote
    cd "$BASE/symlink-pull" || fail cd
    begin symlink-pull; run /bin/den pull --no-rebase
    cd "$BASE" || fail cd
    begin missing-upload; run /bin/env PATH="$BASE/empty-path" /bin/den clone -q "file://$BASE/parent-src" "$repo"
    begin missing-ssh; run /bin/env PATH="$BASE/empty-path" /bin/den ls-remote ssh://git@example.invalid/repo
    repo=$BASE/merge185; must /bin/mkdir "$repo"; cd "$repo" || fail cd
    must /bin/den init
    must /bin/mkdir -p d0/s0 d1/s0
    printf 'f 0\n' >d0/s0/f0.txt; printf 'f 1\n' >d1/s0/f0.txt
    must /bin/den add d0 d1; must /bin/den commit -m one
    must /bin/den switch -c target
    printf 'changed by target\n' >d0/s0/f0.txt
    must /bin/mkdir zz; printf 'new\n' >zz/new.txt
    must /bin/den add d0 zz; must /bin/den commit -m two
    must /bin/den switch main
    printf 'untracked\n' >zz || fail prefix-file
    /bin/cat .git/refs/heads/main >.git/ORIG_HEAD || fail orig-head
    begin merge185; run /bin/den merge target
    cd / || exit 75
done
printf 'DENC_DONE %s %s\n' "$uid" "$profile"
