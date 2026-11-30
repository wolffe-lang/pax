# The accelerator in each hosted job's summary, KVM required where asked, and the processors suite on TCG by name (pax#592)

Base: trunk `6906a44d`. The first plan and prediction were written before the first change; the second (below) before
the second round, which followed three hosted dispatches of the first.

## What was wrong
- `tools/qemu-run --accel auto`, the default of every suite's boots, takes KVM only when `/dev/kvm` is readable and
  writable, and TCG otherwise. It refuses that fallback by name only under `PAX_REQUIRE_KVM=1`, which
  `tools/kvm-open` leaves for a job's later steps once it has opened the hosted runner's `/dev/kvm`.
- `tools/kvm-open` runs in the jobs of the planner's sixteen `KVM_SUITES` when the plan says `kvm=yes`. The processors
  suite (mpx6-smp) was not one of them, so a dispatch with `accel=kvm` booted its guests under TCG (`accel tcg, 4
  host CPUs`) with nothing said.
- No job's summary said which accelerator its guests ran on: only each boot's `.meta` file did.

## What the first round showed on a runner
The first round made the processors suite a seventeenth KVM suite. Three dispatches at its head:
- `accel=kvm`, the processors suite alone (run 46361732763): KVM was used (every boot's `.meta` says `accel: kvm`;
  `INFO SMP-HOST smp=2: accel kvm, 4 host CPUs for 2 processors; timed bounds and CPU shares gated`). One row red, at
  2 and 4 processors: `FAIL SMP-SIGNAL smp=2: kill: 0 of 5 within 2 ms (4 at least)`, and the same at 4. No other FAIL.
- `accel=tcg` (run 46361807467): green, every `SMP-HOST` line `accel tcg … printed, not gated`.
- The deliberate break of that round (run 46361760192): the plan job red by the two P10 rows below, no suite run.

The row's numbers, in microseconds:

| | bare-metal KVM, six host CPUs (stage 2's records) | the runner's KVM | the runner's TCG |
|---|---|---|---|
| SIGKILL to the reaped status, 2 processors | 423-520 | 2629-2834 | 1613-2217 |
| the same, 4 processors | 451-574 | 3388-3534 | 1909-2392 |
| SIGUSR1 handled, median at 2 / 4 | 17 / 13 | 32 / 28 | 226 / 242 |
| tgkill handled, median at 2 / 4 | 16 / 16 | 47 / 46 | 296 / 504 |
| mprotect fault (SMP-TLB), median at 2 / 4 | 26 / 22 | 45 / 49 | printed |

Every timed row on the runner is about twice bare metal's except SIGKILL, at 5.6 and 6.6 times; SIGKILL is the only
row slower under the runner's KVM than under its TCG; its values are tight (within 4 %), not spread over the 10 ms
tick; and the kernel's signal, exit, scheduler, serial and log code is unchanged between the bare-metal records and
the base. The probe measures from `kill()` to `wait4`'s return, and inside that interval the dying process writes its
own line to COM1 (`user: smpprobe pid N killed: SIGKILL after 1 runs`, 52 bytes: some sixty port accesses and a few
transmit interrupts). Device exits are what a nested hypervisor makes dear. So the bound is a property of the host,
not of the kernel, most likely through that line; the mechanism is not yet shown.

## What changed
- The processors suite stays off the KVM list. Its job names TCG for every boot (`PAX_ACCEL: tcg`) and gives the
  reason (`PAX_ACCEL_WHY`: its SIGKILL bound is not qualified for a hosted runner's nested KVM), so its truth rows gate
  and its timed bounds are printed, whatever the plan's `kvm` says or a future runner image allows.
- `tools/qemu-run`: `PAX_ACCEL=kvm|tcg` is what `auto` (the default, or `--accel auto`, which `tools/qemu-halt` passes)
  means in a job; a caller's own `--accel kvm|tcg` still wins; any other value is refused before QEMU starts.
- `tools/qemu-run` writes the accelerator to the job summary (`$GITHUB_STEP_SUMMARY`), a line for each accelerator and
  way of choosing it, once a job (`$RUNNER_TEMP` keeps what the job has said), once QEMU has started:
  - `accelerator kvm (auto: /dev/kvm is usable; this job requires KVM)`, or without the last clause;
  - `accelerator tcg (auto: /dev/kvm is not usable here; this job does not require KVM)`;
  - `accelerator kvm (named: --accel kvm)` and `accelerator tcg (named: --accel tcg)`, for a boot that names it;
  - `accelerator tcg (named by the job: PAX_ACCEL=tcg; …)`, with the job's reason;
  - `refused TCG: this job requires KVM (PAX_REQUIRE_KVM=1) and /dev/kvm is not usable here`, beside the refusal.
  Outside GitHub Actions nothing is written and nothing else changes.
- A test whose QEMU is a stand-in starts no guest, so it keeps `GITHUB_STEP_SUMMARY` out of its boots: `tests/usb-tools`
  does now. `tests/mpx6-smp.d/knob-selftest.sh` still passes it on (its stand-in's line matches the real boots' in the
  processors job, so nothing it writes there is false); it is to follow when the open change to that file has landed.

## The other suites meant to open /dev/kvm (the issue's third point)
Read at the base, for each of the sixteen:
- Their boots through `tools/qemu-run`, `tools/qemu-halt` and the session tools pass `auto`, so they are refused under
  `PAX_REQUIRE_KVM=1`: no silent fallback in a job that `tools/kvm-open` opened.
- Four suites start QEMU themselves with a `/dev/kvm` test of their own and do not read `PAX_REQUIRE_KVM`:
  `tests/mpx5-den.d/login.py` (`accel=kvm:tcg`), `tests/mpx6-bootlog.d/rows.py` and `tests/mpx6-staged.d/rows.py`
  (`-enable-kvm` when the device is usable), and `tests/mpx6-bootlog.d/handoff.py` (the same; nothing calls it). In a
  job that `tools/kvm-open` opened the device is usable, so they take KVM; den's CI adapter also holds the accelerator
  the plan declared (`PAX_DEN_EXPECT_ACCEL`). Their boots are not in the job summary.
- `tests/mpx6-disktools.d/session.py` names no accelerator, so QEMU's default, TCG, runs it even in a KVM job: a KVM
  missed, not a fallback.
These are left for a follow-up issue.

## Rows (tests/ci-plan, P10), each committed failing first
- `P10 the planner's KVM suites are the sixteen, and the processors suite is not one`.
- `P10 exactly the sixteen open /dev/kvm, right after checkout`.
- `P10 every KVM suite's job, as the workflow writes it, refuses TCG by name before QEMU starts when the plan says
  kvm=yes and /dev/kvm is not usable`: for each of the sixteen, the environment its boots get (`PAX_REQUIRE_KVM=1`
  when the job has the kvm-open step after checkout and `tools/kvm-open` writes it to `$GITHUB_ENV`), and
  `tools/qemu-run` with no usable `/dev/kvm`.
- `P10 a job asked for KVM (PAX_REQUIRE_KVM=1) with no usable /dev/kvm: refused by name before QEMU starts, and the
  job summary says so`.
- `P10 a job not asked for KVM, no usable /dev/kvm: two boots on TCG, and the job summary says TCG and why, once`.
- `P10 boots that name their accelerator run on it, TCG named under PAX_REQUIRE_KVM=1 included (the oracle boots),
  and the job summary says each, named`.
- `P10 outside GitHub Actions (no GITHUB_STEP_SUMMARY): the boot as before, no summary written`.
- `P10 the processors job, as the workflow writes it, boots on TCG by name (PAX_ACCEL=tcg) and its summary says so and
  why, once`: its own `env:` entries, `--accel auto` and no option.
- `P10 PAX_ACCEL says what auto means in a job: TCG by name for the default and --accel auto, the job's reason in the
  summary; an explicit --accel still wins; hvf refused before QEMU starts`.
- `P10 a boot refused before QEMU starts (PAX_SMP=0) writes no accelerator line`.
- `P10 tests/usb-tools' stand-in boots write nothing to the job summary`.

The launcher rows run `tools/qemu-run` against stand-ins: a stand-in QEMU (`PAX_QEMU`: it answers `--version`, writes
its arguments to a file and exits 0); a stand-in `uname` first on `PATH` that names no Linux, so `auto` finds no usable
`/dev/kvm` on any host the test runs on, the plan job's runner included; `GITHUB_STEP_SUMMARY` and `RUNNER_TEMP` in a
temporary directory; a one-byte image. Nothing there runs KVM: a KVM boot on a hosted runner is shown by a dispatch.

## Prediction (the second round)
1. The second round's rows at the first round's head: red exactly the sixteen-suite list row, the sixteen kvm-open
   steps row, the processors job row, the `PAX_ACCEL` row, the refused-boot row and the `tests/usb-tools` row; every
   other row green.
2. At the head: exit 0, every row green; `tests/ci-budgets.py` and the plan job's other checks green.
3. The deliberate break (mpx5-users' kvm-open step removed) reddens exactly two rows: the kvm-open steps row
   (missing: mpx5-users) and the refusal row (passes silently on TCG: mpx5-users).
4. A pull request run at the head (tier all): the processors job boots on TCG (`accel: tcg`, `printed, not gated`),
   green as before, its summary one line `accelerator tcg (named by the job: PAX_ACCEL=tcg; …)`; each of the sixteen
   says `accelerator kvm (auto: /dev/kvm is usable; this job requires KVM)`; the mpx3-console job's summary carries no
   line from `tests/usb-tools`' stand-in.
