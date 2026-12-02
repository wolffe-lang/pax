# The Linux bar: how far PAX's processor scaling is from Linux's

PAX runs user code on every processor under one kernel lock. To say how far that is from efficient, this note sets a
bar: the same jobs, on the same machine, under the same QEMU line, with Linux in place of PAX. Only the kernel
differs. The test code lives in tests/mpx6-smp.d. This note records the method, the prediction written before any
take, and the figures once they are taken.

## The figure
R(N) is the wall of N workers on N processors, divided by the wall of one worker on the same N processors. Each is
the least of three interleaved rounds. N is 1, 4, 8 and 16. A kernel that scales perfectly reads 1.0. Two things keep
any kernel above that:
- the processor's own clock falls as more cores run;
- at 16, two threads share each core.

A spin control measures that floor for both kernels. The workers' walls are read from the guest's time-stamp counter.
Under KVM that counter is the host's, so a ratio of counts does not depend on which kernel runs. The host's own
stamps on each batch's serial lines are printed beside them as a check.

The workloads:
- **The build** (the bar of record): SMP-BUILD's job, the pinned den's `pack-objects --window=0` over 2 MiB of
  incompressible objects, each job in a repository of its own.
- **The spin control:** an integer loop with no system call. It is the machine's floor.
- **The null control:** fork, exec of a program that exits at once, and wait. It is the timed window's own cost.
- **The mixes:** spawn (fork, exec, wait); a pipe ping-pong; a futex ping-pong between two threads; and anonymous
  `mmap` and `munmap` of 1 MiB with 0%, 10% or 100% of its pages touched.

## The two guests
**Both kernels boot from an ISO** made by tools/mkimage with the pinned Limine, under SeaBIOS, on the same QEMU line:
- `-cpu max,kvm=off`. Neither kernel sees KVM's paravirtual interface, and PAX reads none of it anyway.
- An explicit `-smp` topology.
- `-m 2048`.

**The kernels:**
- **PAX:** the shipped console kernel at the release tier (the tier its images use), plus the native tier at four
  processors as a bridge to SMP-BUILD's earlier figures.
- **Linux:** Debian 13's 6.12 LTS amd64 kernel (`6.12.118+deb13-amd64`). It is taken by sha256 from a snapshot of
  Debian's archive and never built (tests/mpx6-smp.d/linux-bar.pin, tools/fetch-linux-bar). Its command line is
  `console=ttyS0 quiet transparent_hugepage=never panic=-1 rdinit=/init`. Debian's other defaults stand and are
  printed by the guest.

**Both kernels boot one initramfs, byte for byte.** It holds the den, the bench, the mixes, a program that exits at
once, and a small static first process for Linux. PAX runs `/etc/pax-run`; Linux runs `/init`, which runs the same
command.

**Each guest processor is pinned to one host processor.** At 1, 4 and 8, each sits on its own physical core with its
sibling thread idle. At 16, all sixteen threads of the eight performance cores are used, and the guest is told which
are siblings. QEMU's other threads and the harness run on two efficiency cores and never share a measured core.

## How a take keeps its figures honest
- **The whole machine is held** for a timed take. Each batch samples every other processor's busy time; a boot in
  which any of them was busy is void and not counted.
- **Separate images:** each kernel has two families of three separately built images. The families are compared with
  each other: two families of one kernel that disagree make the take void.
- **The boots run in a seeded order** fixed before the take.
- **Every boot's kernel is checked against its label.** PAX prints the digest of the file the loader gave it; Linux
  prints its release and version.
- **No line may appear inside a timed window.**
- **The null batch shows the window's own cost.**

Intervals come from a cluster bootstrap over images, and every figure is printed with its 95% interval. The verdict
line compares PAX's R(N) with Linux's R(N) × (1 + m). The margin m is an argument of the scoring
(tests/mpx6-smp.d/bar.py), not of the take, so the take can be scored again against another margin.

## The prediction (written before the first take)
| N | Linux R(N), the build | PAX R(N), the build (release tier) | PAX over Linux |
|---|---|---|---|
| 1, one job's wall | 120-150 ms | 150-190 ms | 1.1-1.5 |
| 4 | 1.02-1.12 | 1.5-2.0 | 1.4-1.9 |
| 8 | 1.05-1.20 | 2.4-3.4 | 2.1-3.1 |
| 16 | 1.5-1.85 | 4.5-7.5 | 2.6-4.5 |

**The reasoning:**
- **The one-job walls:** den's own user time, about 120 ms, is the same bytes on both kernels. PAX adds more system
  time than Linux.
- **Linux at 4 and 8:** on whole cores it pays mostly the clock's fall from one busy core to many.
- **Linux at 16:** two threads share each core.
- **PAX:** one job holds the kernel lock about a quarter of its wall, which bounds R(N) from below by about N times
  that, before any contention.
- **The spin floor:** 1.00-1.05 at 4, 1.02-1.08 at 8, 1.5-1.9 at 16, for both kernels alike.

## What the bar cannot say
- **How either kernel does on a machine without a hypervisor.**
- **How Linux does with another configuration.**
- **How much of the distance any one change in PAX would close.**
- **Anything the workloads lack:** disks and journals, networks, terminals, dynamically linked programs, more jobs
  than processors, and the latency of waking an idle system.
- **The typical case.** The least of three rounds is a capability figure, not a typical one.

## Figures
Not yet taken.
