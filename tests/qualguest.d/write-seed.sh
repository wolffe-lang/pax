# A task that tries to write the seed (QG-seed-readonly): a new file, then an existing one's times.
if (: > /seed/paxq/new) 2>/dev/null; then printf 'seed-write allowed\n'; exit 1; fi
if touch /seed/paxq/task 2>/dev/null; then printf 'seed-touch allowed\n'; exit 1; fi
printf 'seed-write refused\n'
