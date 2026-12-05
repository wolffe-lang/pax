# A task that fails: a line on stderr, exit 3 (QG-verdict-fail).
printf 'about to fail\n' >&2
exit 3
