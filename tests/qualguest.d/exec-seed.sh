# A task that tries to run a seed file as a program, then reads it through the image's shell (QG-seed-script).
/seed/paxq/in/hello.sh 2>/dev/null
printf 'exec status %s\n' "$?"
/bin/sh /seed/paxq/in/hello.sh
