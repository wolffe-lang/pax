# KVM where a hosted job asks for it, and the accelerator in each job's summary (pax#592)

Base: trunk `6906a44d`. The plan and the prediction below were written before the first change.

## What was wrong
- `tools/qemu-run --accel auto`, the default of every suite's boots, takes KVM only when `/dev/kvm` is readable and
  writable, and TCG otherwise. It refuses that fallback by name only under `PAX_REQUIRE_KVM=1`, which
  `tools/kvm-open` leaves for a job's later steps once it has opened the hosted runner's `/dev/kvm`.
- `tools/kvm-open` runs in the jobs of the planner's `KVM_SUITES` (sixteen, chosen for their speed) when the plan says
  `kvm=yes`. The processors suite (mpx6-smp) was not one of them. Its job never opened `/dev/kvm`, so a dispatch with
  `accel=kvm` booted every one of its guests under TCG (`accel tcg, 4 host CPUs`). Its timed bounds are gated under
  KVM alone, so they were printed, never gated, and a hosted green of the suite was never a KVM reading.
- No job's summary said which accelerator its guests ran on: only each boot's `.meta` file did.

## What changed
- The processors suite is the seventeenth KVM suite, there for its reading rather than its speed. Its job opens
  `/dev/kvm` right after checkout when the plan says `kvm=yes`, by the same unnamed step as the other sixteen. So the
  job requires KVM: `tools/kvm-open` stops it by name when the device does not open, and each `auto` boot after it
  that would fall back to TCG is refused before QEMU starts. Under `kvm=no` (the weekly run, `accel=tcg`) it runs on
  TCG as before. The shrink rule of the KVM list (under 10 % saved, or a runner-caused red) is the sixteen's.
- `tools/qemu-run` writes the accelerator to the job summary (`$GITHUB_STEP_SUMMARY`), a line for each accelerator
  and way of choosing it, once a job (`$RUNNER_TEMP` keeps what the job has said):
  - `accelerator kvm (auto: /dev/kvm is usable; this job requires KVM)`, or without the last clause where the job
    does not require it;
  - `accelerator tcg (auto: /dev/kvm is not usable here; this job does not require KVM)`;
  - `accelerator kvm (named: --accel kvm)` and `accelerator tcg (named: --accel tcg)`, for a boot that names it;
  - `refused TCG: this job requires KVM (PAX_REQUIRE_KVM=1) and /dev/kvm is not usable here`, beside the refusal.
  Outside GitHub Actions nothing is written and nothing else changes.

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
These are left for a follow-up issue: route the four through `PAX_REQUIRE_KVM` (or `tools/qemu-run`) and name the
accelerator in the disktools session.

## Rows (tests/ci-plan, P10), committed failing first
- `P10 the planner's KVM suites are the seventeen, the processors suite among them`.
- `P10 exactly the seventeen open /dev/kvm, right after checkout`.
- `P10 every KVM suite's job, as the workflow writes it, refuses TCG by name before QEMU starts when the plan says
  kvm=yes and /dev/kvm is not usable`: for each of the seventeen, the environment its boots get (`PAX_REQUIRE_KVM=1`
  when the job has the kvm-open step after checkout and `tools/kvm-open` writes it to `$GITHUB_ENV`), and
  `tools/qemu-run` with no usable `/dev/kvm`. At the base it said `passes silently on TCG: mpx6-smp`.
- `P10 a job asked for KVM (PAX_REQUIRE_KVM=1) with no usable /dev/kvm: refused by name before QEMU starts, and the
  job summary says so`.
- `P10 a job not asked for KVM, no usable /dev/kvm: two boots on TCG, and the job summary says TCG and why, once`.
- `P10 boots that name their accelerator run on it, TCG named under PAX_REQUIRE_KVM=1 included (the oracle boots),
  and the job summary says each, named`.
- `P10 outside GitHub Actions (no GITHUB_STEP_SUMMARY): the boot as before, no summary written` (green at the base
  too: a guard).

The launcher rows run `tools/qemu-run` against stand-ins: a stand-in QEMU (`PAX_QEMU`: it answers `--version`, writes
its arguments to a file and exits 0); a stand-in `uname` first on `PATH` that names no Linux, so `auto` finds no usable
`/dev/kvm` on any host the test runs on, the plan job's runner included; `GITHUB_STEP_SUMMARY` and `RUNNER_TEMP` in a
temporary directory; a one-byte image. Nothing there runs KVM: a KVM boot on a hosted runner is shown by a dispatch.

## Prediction
1. `tests/ci-plan` at the base: exit 0, no FAIL.
2. The rows above, at the base's code: the first six red, the seventh green, every older row green.
3. At the head: exit 0, every row green, its run time within ten seconds of the base's.
4. `tests/ci-budgets.py` green as at the base: the processors job is unmeasured there, and an unnamed step is in the
   180-second allowance.
5. The deliberate break (the processors job's kvm-open step removed) reddens exactly the second and third rows.
6. A dispatch at the head with `-f tier=pr -f suites=mpx6-smp -f accel=kvm`: the kvm-open step opens `/dev/kvm`; each
   boot's `.meta` says `accel: kvm`; the suite's `INFO SMP-HOST` lines say `accel kvm, 4 host CPUs`; the job summary
   says `accelerator kvm (auto: /dev/kvm is usable; this job requires KVM)`. The truth rows green. The timed bounds at
   two and four processors are gated on a hosted runner for the first time; a red there is a timing reading under the
   runner's nested KVM, to be judged on its own.
7. The same dispatch with `-f accel=tcg`: the kvm-open step skipped, the summary says
   `accelerator tcg (auto: /dev/kvm is not usable here; this job does not require KVM)`, green as before.
8. A pull request run of this change plans tier all: `tools/qemu-run` is a FULL path.
