# A task that sleeps for the seconds its data file names (QG-verdict-budget, QG-verdict-notrun).
read -r s < /seed/paxq/in/seconds
sleep "$s"
