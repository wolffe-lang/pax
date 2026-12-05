# A task that asks the runner's tools what the runner relies on (QG-tools); tools.expected is the answer.
cd "$HOME" || exit 9
printf 'abc\n' > a.txt
sha256sum a.txt > good.sum
printf '%s  a.txt\n' 0000000000000000000000000000000000000000000000000000000000000000 > bad.sum
sha256sum -c good.sum > /dev/null 2>&1
printf 'sha256sum -c good: %s\n' "$?"
sha256sum -c bad.sum > /dev/null 2>&1
printf 'sha256sum -c bad: %s\n' "$?"
t0=$(date +%s)
timeout -k 1 1 sleep 30
c=$?
t1=$(date +%s)
printf 'timeout -k: %s\n' "$c"
if [ $((t1 - t0)) -le 5 ]; then printf 'timeout -k: within 5 s\n'; else printf 'timeout -k: took %s s\n' $((t1 - t0)); fi
FOO=bar env -i /bin/env > env.out
printf 'env -i: %s, %s bytes\n' "$?" "$(stat -c %s env.out)"
printf 'x\0y' > nul.bin
printf 'base64: %s\n' "$(base64 < nul.bin)"
printf 'stat: %s\n' "$(stat -c %s a.txt)"
