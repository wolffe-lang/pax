# Long-job budgets

The four long jobs retain every row and compiler/firmware leg. Their
workflow bounds are interrupts **75 min**, heap **90 min**, pelt **210 min**
(**360 min**, the hosted ceiling, in the all tier and a partial dispatch; below),
and users **210 min**. `tests/ci-budgets.py` checks at least 40% headroom
above the measured sizing floors below; heap also retains its separately
checked, stronger 50% headroom rule.

| job | measured sizing floor | allowance included | bound | margin above floor |
|---|---:|---|---:|---:|
| interrupts | 2885 s | completed whole-job maximum | 4500 s | 1615 s |
| heap | 3336 s | completed whole-job maximum, 20 samples | 5400 s | 2064 s |
| pelt | 8858 s | main 6535 + root 1543 + replay 600 + overhead 180 | 12600 s | 3742 s |
| users | 8920 s | main 5018 + root 3422 + deadline delta 300 + overhead 180 | 12600 s | 3680 s |

These are mixed-head runner observations, not controlled benchmarks. For
pelt, the largest completed rootdisk step was 1454 s, while one cancelled
step had already spent 1543 s. **1543 s is only a lower bound**, not a claimed
completion or upper bound. It raises the sizing floor; the final all-tier
run must validate the larger envelope. No shortened failing run is counted
as a completed runtime.

Pelt's 600 s allowance covers one repeat of its Linux reference only. In
run 40505003163 the interval from the build-complete marker 12:53:00.677Z to
the first friendly-image output 13:01:24.369Z was under 504 s, including image
creation after Linux finished. An extra prompt/exit timeout adds at most 60 s
to that measured replay shape. The 180 s overhead allowance is separate
from the measured main/root steps. Users adds 300 s for the new rootdisk
chk-soak deadline. Bounds are rounded upward after applying the headroom,
not multiplied from an already censored job timeout.

## Runner observations

Seconds from GitHub's job/step timestamps. `C` means cancelled (censored),
`F` means failed before completing the leg, `S` means skipped. Unmarked
values completed successfully. Early runs had no rootdisk step. Raw status
and duration fields are in `runs.json` and `interrupts.json`; heap's 20-run
sample is in `../mpx2-heap.d/ci-durations.tsv`.

| run | interrupts job | pelt main / rootdisk | users main / rootdisk |
|---|---:|---|---|
| 39907088686 | 1650 | 5855 / not present | 4331 / not present |
| 39951081735 | 1450 | 5306 / not present | 4424 / not present |
| 40025587241 | 1523 | 5215 / not present | 4282 / not present |
| 40043721537 | 1957 | 4871 / not present | 5018 / not present |
| 40062274427 | 1412 | 4944 / not present | 2679 / not present |
| 40126577436 | 2228 | 5790 / 1396 C | 2954 / 1941 |
| 40146035531 | 2513 | 4087 / 1104 | 2383 / 1806 |
| 40153833245 | 2885 | 1293 F / 0 S | 4457 / 945 C |
| 40178690366 | 2635 | 5414 / 1446 | 4302 / 3395 |
| 40208110580 | 2648 | 5439 / 1446 | 4318 / 3404 |
| 40229780577 | 2119 | 1277 F / 0 S | 4317 / 3414 |
| 40229784922 | 2633 | 5405 / 1435 | 4322 / 3402 |
| 40244080881 | 2437 | 5518 / 1454 | 3211 / 2555 |
| 40258431439 | 1846 | 6365 / 835 C | 3480 / 2798 |
| 40258619129 | 2232 | 6015 / 1164 C | 3223 / 2643 |
| 40322892901 | 2643 | 5974 / 1280 C | 2408 / 1890 |
| 40322972367 | 2712 | 6374 / 821 C | 4397 / 3414 C |
| 40326263858 | 2789 | 1175 F / 0 S | 4352 / 3422 |
| 40394044200 | 2714 | 5611 / 1543 C | 4372 / 3133 C |
| 40411390471 | 2661 | 6507 / 688 C | 3368 / 2602 |
| 40505003163 | 2452 | 6535 / 669 C | 3749 / 2875 |

Run 40505003163 was `tier all`, despite being initiated through a labelled
PR: its full-path change selected every leg. Pelt's main step completed in
108 min 55 s; rootdisk then got only 11 min 9 s before cancellation. The run
wall time was **2 h 2 min 3 s**, created/started 12:35:46Z to updated 14:37:49Z,
with final conclusion `cancelled`. Last green all-tier run 40208110580 took
**2 h 10 min 23 s**, 15:41:12Z–17:51:35Z on 2026-10-25. Neither is a prediction
of the post-change workflow's total wall time, which includes queueing.

## The AHCI-root job (px75b, R-px75b-6)

`mpx5-users-ahci` builds mpx5-users' native BIOS images (`tests/mpx5-users
--only build`) and boots all 25 again with `/` on AHCI. It is a job of its
own because the users job could not hold a third root leg: its all-tier
floor is 8920 s against 12600 s, and another 3436 s would need 289 minutes
at the 40% rule; in the full tier it already holds its native BIOS
sessions (1678 s in run 40620130831), the virtio leg (up to 3422 s) and
the NVMe leg (28 to 53 minutes, px75), about 8460 s, and the AHCI leg
would put it near 11900 s, past the 9000 s that 40% below 210 minutes
allows. Its floor is the larger of
its own CI leg and the users job's virtio root floor scaled by the two legs'
ratio, measured side by side on one host under TCG (`ahci-root.json`):

| job | measured sizing floor | allowance included | bound | margin above floor |
|---|---:|---|---:|---:|
| users-ahci | 3666 s | build 50 + leg 3436 (CI; 3422 x 1733/1728 = 3432 scaled) + overhead 180 | 5400 s | 1734 s |

One CI observation so far (run 40818748481, a plant's `tier pr` run:
3510 s whole, the leg 3436 s); the next budget lane adds the rest. The
workflow now has 58 suite jobs: px75b adds `mpx6-ahci` and this one, so
one more of the org's 20 slots is held for about an hour in each full and
all run, and in a pull request that changes kernel/ahci, its clock, the
users suite's script or the root-disk tools.

## Capacity and follow-up

210 min is **3.5 hours**, below the hosted **6-hour per-job ceiling**. The
workflow still selects the same 54 suite jobs and adds no matrix expansion
or new parallel jobs. The org's 20-concurrent-job budget is unchanged;
longer timeouts permit existing jobs to occupy those slots longer, not
additional slots. A per-job timeout is not a whole-workflow wall-time bound.

The next CI-budget lane's first item should split **pelt's replay and
rootdisk leg into separate jobs**, transferring the already-built fixtures
by digest. They have different failure modes and should not consume one
another's timeout. Users' ISO and rootdisk legs are the next split if growth
continues. No split or fixture-transfer dependency is introduced here:
the measured sums plus reserves fit the 210-minute envelope, subject to the
final all-tier validation.

## The installer (px84, R-px84-6)

`mpx6-install`'s limit is tiered: **60 min** in `tier pr`, **175 min** in
`tier full` and any partial run, **250 min** in `tier all` (110 and 175
until 2026-11-17). The full tier adds a full-density install onto a sparse
500 GB target, and `tier all` adds one onto 4 TB. `install.json` keeps each run's phases, read from the
job log's timestamps. A phase's floor is its peak over the runs. Seconds:

| run | tier | units | inputs (yew alone) | smoke | faults | faults tail | full rows |
|---|---|---:|---:|---:|---:|---:|---:|
| 40817980461 | full, cut at 60 min | 18 | 3141 (1701) | 151 | 267 | not reached | not reached |
| 40620130831 | full | 18 | 2122 (1123) | 99 | 126 | 40 | 277 |
| 40532219747 | full | 20 | 502 (99) | 100 | 152 | 45 | 334 |
| 40690748340 | all | 21 | 2541 (1450) | 128 | 199 | 58 | 412 |
| 40634374652 | all | 15 | 2580 (1488) | 131 | 202 | 59 | 418 |
| 44049539848 | all | 44 | 4562 (3070) | 252 | 356 | 87 | 802 |
| 44049600813 | all | 41 | 3895 (2801) | 184 | 241 | 56 | 555 |
| 44049663902 | all | 36 | 3597 (2501) | 183 | 234 | 55 | 557 |
| 44049723593 | all | 35 | 3485 (2521) | 184 | 242 | 58 | 579 |
| 44049783532 | all | 44 | 4868 (3388) | 256 | 361 | 88 | 831 |
| 44050081887 | full | 40 | 3823 (2739) | 168 | 225 | 53 | 505 |
| 44050086473 | full, cut at 110 min | 46 | 5220 (3715) | 241 | 338 | 82 | not reached |
| 44050097152 | all | 39 | 3883 (2767) | 185 | 242 | 57 | 555 |
| 44050101505 | all | 43 | 4153 (3024) | 189 | 250 | 59 | 574 |
| 44050106417 | all | 39 | 4135 (2976) | 216 | 291 | 71 | 693 |
| 44050111169 | all | 44 | 3792 (2674) | 183 | 241 | 57 | 565 |
| 44050111188 | all | 52 | 4928 (3529) | 234 | 316 | 77 | 767 |

The phases sum to 6808 s at their peaks. A big row's floor is its whole
kasumi wall time scaled by 1.669, the larger runner/kasumi ratio of the
same smoke installs in run 40817980461 (I-install-yes-vdc: 43.80 s on the
runner against 26.24 s on kasumi), or its peak on the runner, whichever is
larger. The runners have finished both since 2026-11-17:

- 500 GB: 262 s on kasumi, 438 s scaled; 241 s to 449 s on the runner;
- 4 TB: 1655 s on kasumi, 2763 s scaled; 1553 s to 3077 s on the runner.

The all tier also runs the serial-less install, a step of its own: 79 s to
122 s.

| tier | measured sizing floor | allowance included | bound | margin above floor |
|---|---:|---|---:|---:|
| pr | 909 s | the slowest completed pr-tier job (run 44049483790) | 3600 s | 2691 s |
| full | 7437 s | phases 6808 + 500 GB 449 + overhead 180 | 10500 s | 3063 s |
| all | 10636 s | full 7437 + 4 TB 3077 + serial-less 122 | 15000 s | 4364 s |

At the old limits (60 and 120 minutes) the check fails for both full and
all. The full tier misses even without the 500 GB row: its floor would
still be 4237 s against 3600 s. The inputs phase is mostly building the
installed tree's programs, and yew's build alone has ranged from 99 s to
1701 s on the runner. That build, not px84's rows, is what pushed run
40817980461 past 60 minutes before its full rows began. On 2026-11-17 it
did the same to a full run (44050086473, cut at 110 minutes in its last
guided installs, before the 500 GB row): yew alone took 3715 s there
against 2739 s on another runner the same afternoon, at the same pin, and
that runner's installs took 37 s against 24 s. The change under test added
a 21 s build to the inputs phase and three rows. The same fourteen runs put the all tier at 169 minutes of its 175. 250 minutes
is below the 6-hour per-job ceiling. It holds one of the org's 20 slots for
up to four hours in each nightly run.

## mpx5-jobs (pax#467's follow-up, 2026-11-17)

`timeout-minutes: 165`, every tier (120 until 2026-11-17). There is no
phase data for this job, so it is sized from its wall time: `jobs.json`
keeps each run's seconds, from GitHub's job timestamps, over the chain's
runs after pax#443 and the five nightlies before it. A tier's floor is its
peak over its successful runs:

| tier | runs | wall time | floor | bound | margin above floor |
|---|---:|---|---:|---:|---:|
| pr | 2 | 1520 s to 1714 s | 1714 s | 9900 s | 8186 s |
| full | 1 | 2287 s | 2287 s | 9900 s | 7613 s |
| all | 16 | 5280 s to 7013 s | 7013 s | 9900 s | 2887 s |

The all tier is what needs the change: the nightly of 2026-11-13
(43443284130) took 7013 s of the old 7200, and the chain's runs took up to
6718 s. 165 minutes is 7013 s plus 40%, rounded up to five minutes. A
plain limit is every tier's, so a stuck pr or full job holds its runner
longer than its own floor needs; the floors are kept per tier so that a
tiered limit can follow when either has more runs.

## mpx5-trace (px102)

Not a long job: `timeout-minutes: 60`. An estimate, not a runner
observation: on a 2-CPU KVM slice the native BIOS leg ran its 43 modes as
root and 42 as uid 1000 in 192 s (boots of about 1.5 s each, a build of
under a minute). Four legs are about 13 minutes plus the apt and wolf
fetches and `--only linux` (43 containers); the bound leaves more than four
times that. The first runner observation replaces this paragraph.

## yew at the keyboard: mpx5-yew and mpx5-screen (px113, pax#305)

Both jobs build yew (`tools/mkyew`) and then boot it on four legs. Their
limit was 75 minutes. Since yew's pin moved to `2eb9cb9b` (`aba55824`),
yew's build alone has taken 1602-2848 s (median 2403 s), against 1037-1877 s
(median 1584 s) at `0ccb2c67`. mpx5-yew was then cut at 75 minutes in 11 of
its 16 all-tier attempts (one already red from a failed fetch), and
mpx5-screen in 4 of 15. The boots did not
change: each leg is about 5.5 to 6 minutes at both pins. The build's growth
is pax#327.

`yew-screen.json` holds every completed attempt of the two jobs in the
runs created 2026-11-01 to 2026-11-09 (121 runs), each phase read from the
job log's own timestamps: setup, the programs (yew's build is about 95% of
it), the native and release kernels, Y0/S0, each leg in boot order, and the
artifact upload. A cancelled attempt's last phase is a lower bound (`cut`);
an attempt with a FAIL row (`red`) is never a sample. The scripts that read
the logs are in `notes/px113/measure/`.

The limit is tiered, as mpx6-install's is. The all tier, and a partial
dispatch (it may name every leg), runs every phase; pr and full run native
BIOS alone, with no release build. Each phase's floor is its peak over the
attempts, and a tier's floor is the sum of the phases it runs:

| job | tier | measured sizing floor | bound | margin above floor |
|---|---|---:|---:|---:|
| mpx5-yew | all, partial | 5860 s | 8400 s (140 min) | 2540 s |
| mpx5-yew | pr, full | 4044 s | 5700 s (95 min) | 1656 s |
| mpx5-screen | all, partial | 5568 s | 7800 s (130 min) | 2232 s |
| mpx5-screen | pr, full | 3951 s | 5700 s (95 min) | 1749 s |

As multiples of the worst run: mpx5-yew's 140 minutes is 1.87 times its
worst green all-tier attempt (4494 s), and 1.69 times its worst cut attempt
completed at the median of the phases it never reached (4967 s);
mpx5-screen's 130 is 1.85 times 4211 s and 1.63 times 4776 s. The 95
minutes is 1.55 times mpx5-yew's worst pr or full attempt (3687 s) and
1.76 times mpx5-screen's (3238 s). The floors carry one apt stall of about
640 s, seen six times in these runs (635 to 651 s).

A split by leg would not have helped: each job would build yew again, and
by the same rule one leg alone needs 94 to 112 minutes (mpx5-yew) and 92 to
108 (mpx5-screen). What would shorten both jobs is building yew once per
run and handing the binary on by digest; that is a later change.

## The shell and pelt, step by step (px122)

Trunk's runs after #344 (`a04eb7b5`) and #345 (`3b6e4b64`) were cut at
these two jobs' limits: `mpx3-shell` at 120 minutes twice, `mpx5-pelt` at
210 once. No step hung: each was passing rows at its usual rate when the
limit came. Both jobs had been running within minutes of their limits on
the slower of the hosted runners, which take about half of the runs: the
green all-tier attempts since 2026-11-01 reach 7157 s of mpx3-shell's
7200 and 12280 s of mpx5-pelt's 12600, and on 2026-11-03 mpx5-pelt was
cut in four all-tier attempts of three pull requests' runs and
mpx3-shell in one. mpx3-shell had no budget row. mpx5-pelt's row (above)
sizes its main step and its root disk leg from runs before the USB typing
step was added, so that step (up to 2592 s) was never in its floor. #344
then made the release kernel's build slower, by about a quarter on one
host and by half again on the slower runners, and that put mpx3-shell's
slow attempts past 120 minutes (`notes/px122-the-cut-runs.md`).

`shell-pelt.json` holds every completed attempt of the two jobs in the
runs created from 2026-11-01 to 2026-11-11 (181 runs, 397 attempts), each
named step's seconds and conclusion as GitHub's API gives them, and the
run's tier from its verdict job's name (`tier all`, `tier pr`, …); a run
cancelled before its verdict job was named (a pull request's run that a
later push replaced) has no tier and is no sample. The reader is
`notes/px122/measure/runs.py`. A step's floor is its peak over the
tier's attempts where it completed or was cut at a limit (a cut step a
lower bound, which can only raise the floor); a step that failed is a red
of its own and never a sample; a step the tier skips costs nothing. The
job's floor is its named steps' sum and 180 s for setup and the post
steps. The steps that set the all tier's floors: for mpx3-shell the
suite's own step 2261 s, the USB typing step 1704 s, the MSI and INTx
step 3407 s, the root disk leg 367 s and apt 188 s; for mpx5-pelt the
main step 8604 s (an attempt with one Linux retry), the USB typing step
2592 s, the root disk leg 2248 s, apt 965 s (a stall) and an artifact
upload that GitHub's service answered twice with an error page, 285 s.

| job | tier | measured sizing floor | bound | margin above floor |
|---|---|---:|---:|---:|
| mpx3-shell | all, partial | 8125 s | 11400 s (190 min) | 3275 s |
| mpx3-shell | full | 2446 s | 7200 s (120 min) | 4754 s |
| mpx3-shell | pr | 1704 s | 7200 s (120 min) | 5496 s |
| mpx5-pelt | all, partial | 14904 s | 21600 s (360 min) | 6696 s |
| mpx5-pelt | full | 6532 s | 12600 s (210 min) | 6068 s |
| mpx5-pelt | pr | 4232 s | 12600 s (210 min) | 8368 s |

A named step of either job that no attempt has timed fails its `steps`
row (`budget/mpx3-shell/steps`, `budget/mpx5-pelt/steps`), so a new step
in either job is red in the plan job of its own pull request until an
attempt has measured it and the data holds it.

360 minutes is the hosted runners' 6-hour ceiling. At the 40%
rule mpx5-pelt's all-tier floor can grow by 3.5% (to 15428 s) and still
fit; past that no bound can hold it, and the split this README's capacity
section asks for (the USB typing step and the root disk leg as a job of
their own, the images handed on by digest) is the only way left.

## Twice the slowest green (`twice.json`)

A cap at least 40 % above a sizing floor still let a slow runner end a green job at its cap. Over 2026-11-06 to
2026-11-21, `mpx6-usb` was cut at 30 minutes five times against a slowest green of 29.8, `mpx2-frames` at 60 five
times against 59.6, and the firmware job at 90 four times against 88.9; `mpx6-usb`'s last cut came 0.14 s after its
last row passed. So `tests/ci-budgets.py` holds every job of the workflow but the plan and the verdict to a cap at
least twice its slowest green run of the same shape:

- `twice.json` has a row for each job and tier with a green run, from GitHub's job records of every hosted run
  2026-11-06 to 2026-11-22, TCG only (the runs where sixteen jobs ran on KVM are left out). Each row names its run
  and job. A partial dispatch may run every leg, so its cap is `all`'s too. The firmware job's release legs added to a pr or full run have no green run yet, so the all
  tier bounds them; the users job on KVM has its own row.
- Where twice passes GitHub's 360-minute limit on a hosted job, the job is an exception, and its cap must be the
  limit: `mpx5-pelt` in all (213 minutes) and partial (203), `mpx6-install` in all (199), and `mpx5-users` in a
  tier full run on TCG (181; only a dispatch asking `accel=tcg` makes one). These can only be brought under twice
  by splitting the job.
- A job with no row, exception or `unmeasured` entry (with its reason) fails `budget/twice/coverage`, so a new job
  arrives with its entry.
- Caps are only raised by this rule, never lowered. A higher cap costs nothing on a green run. A run that hangs
  burns up to the cap; see the pull request that raised them for the worst case.

### The journal, one job a leg (`journal-legs.json`, pax#846)

`mpx6-journal` ran every leg in one job: 3 h 33 m at a369081d (run 49195669962) and cut at its 215-minute limit at
38ec448e (run 49246245087), in release UEFI's crash row. Its `all` row in `twice.json` said 6414 s, from November;
twice the slowest green had passed GitHub's limit before the cut, and nothing said so. The suite now runs as four
jobs, one leg each (tools/ci-plan's `SHARDS`), and each is held to its legs as measured, not to a whole-job row.

`journal-legs.json` holds five tier-all trunk runs (2026-12-12 to 2026-12-14), read from each job's log: setup,
the native prefix (the archives, the Linux record and the three native kernels), the three release kernels, each
leg and the post. Peaks, in seconds:

| phase | peak | run |
|---|---|---|
| setup | 48 | 49080497798 |
| native prefix | 36 | 49195669962 |
| release kernels | 2739 | 49246245087 |
| native BIOS | 2804 | 49246245087 |
| native UEFI | 3376 | 49246245087 |
| release BIOS | 1803 | 49246245087 |
| release UEFI | 2321 | 49195669962 (the cut run's 2134 is a lower bound) |

A job's floor is the peak setup, the peak native prefix, the release kernels when its leg is a release one, its
leg's peak, the peak post and 180 s: native BIOS 3072 s, native UEFI 3644, release BIOS 4810, release UEFI 5328.
`budget/journal/<job>/<tier>` holds each cap to twice that and to the limit, in the tiers that run the job. The
native BIOS job is the merge leg's, so full and pr run it alone (pr's rows are fewer, and the all rows bound them).
The old job's `all` and `partial` rows are gone from `twice.json`: no job runs every leg now. Its `full` and `pr`
rows stay, for the same native BIOS job. tests/ci-plan's P17 holds each leg of the plan to exactly one job.

## The silence cap (`silence.json`, `tools/silence-cap`)

A cap stops a hung job only at its end. Eight jobs whose caps the twice rule raised furthest, and whose suite steps
are never silent for long, run their suite step under `tools/silence-cap LIMIT -- tests/JOB $PAX_LEGS`. The step is
stopped when it prints nothing for LIMIT minutes. Each limit is at least twice the longest silence measured inside that
step over ten TCG tier all runs (each a quiet release build or one long row), and at least 20 minutes:
`mpx6-games` 45, `mpx6-journal` 30, `mpx6-usb` 30, `mpx6-staged` 25, `mpx2-heap` 25, `mpx2-interrupts` 25,
`mpx3-tree` 25, `mpx2-frames` 20.

Before it stops the step, the tool prints every process of the step's group (pid, elapsed time, command line) and a
line naming the limit and the last line the step printed, also as an `::error::` annotation. Then it sends TERM to the
group, gives it 10 s to clean up (the suites' cleanup only kills QEMU and removes temporary files), sends KILL to what
is left, and exits 124, which fails the job; each job's artifact step runs `if: always()`, so the serial logs are kept.
A silence cut says `silence-cap: no output for …`; a cap cut is GitHub's own "exceeded the maximum execution time".

`tests/ci-budgets.py` holds each limit to the rule, under the job's every-leg cap, and the step to exactly that shape;
no other step uses the tool, and the plan job runs `tests/silence-cap-selftest`.

`tools/apt-update` also runs the tool, for apt's update alone in every step that runs apt-get, at two minutes and
outside this table: in the 90 jobs measured for #540 the update was never silent for more than 31 s, and every stall
there was silent from its first minute to the job's cap. `tests/apt-update-selftest` and `tests/ci-plan` P16 hold it.

### Progress lines in the long builds (`tools/progress`)

Some builds print nothing for a long time: yew's release build (47 to 53 minutes in `mpx5-yew`, `mpx5-screen` and
`mpx6-install`), burrow's build (22 minutes in `mpx5-burrowd`) and the kernel's release object (8 to 21 minutes).
`tools/build-kernel`, `tools/mkyew` and `tools/mkburrow` run them under `tools/progress`. Each minute in which the
build's processes used at least 6 s of CPU, it prints a line naming the build, its minutes and its CPU minutes. In a
minute spent waiting it prints nothing, so a build that hangs on a wait stays silent and the step's silence cap still
sees it. This lets the yew jobs, and tighter limits elsewhere, take a silence cap once a run has measured their
silences with these lines.

