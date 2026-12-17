#!/bin/sh
# Linux guest only. Fail before writing if /mnt is not the test volume.
set -eu
export PATH=/usr/bin:/bin
grep -q '^/dev/vda /mnt ext4 rw,' /proc/mounts
cd /mnt
test "$(cat etc/value)" = 'installed on ext4'
echo 'Linux wrote here' >> etc/value
mkdir by-linux
i=0
while test "$i" -lt 300; do
    echo "$i" > "etc/entry-$i"
    echo "$i" > "by-linux/entry-$i"
    i=$((i + 1))
done
sync
test "$(cat by-linux/entry-299)" = 299
test "$(cat etc/entry-299)" = 299
echo 'Linux grew both directories'
