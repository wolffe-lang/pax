# px191: the qualification guest

A reproducible way to boot a pinned PAX build in QEMU, hand it one task, and get the task's result back. A package
manager's live-install qualification needs exactly that: one task run inside PAX under a locked-down network profile,
with a verdict the host can trust to say whether the task ran.

## What it is

- **The boot media.** One ISO, made by `tools/mkqual` from a clean commit. It holds:
  - the release `kmain_console`, built by the distribution's own line;
  - `boot/limine-initramfs-quiet.conf`, byte for byte;
  - a small archive: pelt as `/bin/sh`, a list of boreutils utilities (`user/qual/boreutils.list`), the pinned
    production `pxg`, `/bin/poweroff`, the pinned CA roots and the runner.

  A manifest names every pin, fetched archive, program, archive entry, Limine file, kernel and ISO by sha256, length
  and mode. `tools/qual-verify` holds an ISO to its manifest before anything boots.
- **The seed.** The task enters on a second virtio disk, read-only. It is a whole-disk ext2 volume labelled
  `PAXQSEED`, made per take by `tools/qual-disk seed` with the pinned `paxext2`. The image's `/etc/fstab` mounts it
  at `/seed`. It carries:
  - a fresh 32-hex nonce;
  - the task, a shell script that the image's own `/bin/sh` reads;
  - the task's data;
  - a budget and a profile;
  - a sha256 manifest.

  The seed carries data, never programs. Every file on it is mode 0644, and an ELF anywhere on it is refused when it
  is made and again in the guest.
- **The runner.** Pid 1 is `/bin/sh /etc/paxq/run`. It:
  - checks the seed;
  - prints `PAXQ v1` lines that carry the nonce;
  - runs the task with its stdout and stderr captured byte for byte on the results disk (`PAXQOUT`, mounted
    `sync`);
  - replays both on the serial line as base64 with their digests;
  - powers the machine off.
- **The judge.** `tools/qual-judge` reads the serial log, QEMU's record and, when given, the results disk image. It
  needs no tool beyond Python's standard library. It says `TASK-PASSED` (exit 0), `TASK-FAILED code=N` (exit 1), or
  `NOT-RUN <reason>` (exit 3). A task verdict needs all of:
  - the manifest's own kernel;
  - this take's nonce, printed after the seed was verified;
  - one `exit` line;
  - the replayed bytes;
  - a clean power-off.

  Everything else is NOT-RUN, with its reason.
- **The network.** By default there is none: no NIC at all. A granted profile is one virtio-net device on a socket
  or TAP backend, never QEMU's user network. The address is fixed in the image: `static 10.0.2.15/24 gateway
  10.0.2.2 dns 10.0.2.3`.

## Prediction (committed before any behaviour)

1. `kmain_console` built at the release tier twice, from two directories with different TZ, umask and locale, is
   byte-identical. So are the archive and the ISO, given SOURCE_DATE_EPOCH. If the kernel differs, it will be only
   outside loaded sections. QG-reproducible then stays red until `mkqual` makes it equal; it is never waived.
2. The guest reaches `PAXQ v1 ready` in 2 s or less under KVM, and in 12 s or less under TCG with one processor and
   2 GiB.
3. `LABEL=PAXQSEED /seed ext2 ro,nofail` mounts the read-only seed from whichever virtio slot holds it. Without a
   seed disk, nothing is said for that line and `/seed` stays the tree's.
4. The image's `/bin/sh` runs the task script from the read-only seed. A seed file has no execute bit, so exec of one
   fails with EACCES, root's included.
5. boreutils' `sha256sum -c`, `base64`, `timeout -k`, `env -i`, `date +%s`, `stat -c %s` and `sync` behave on PAX
   as on Linux for the runner's uses. `timeout` exits 124 when the budget runs out.
6. pelt's `printf` writes each `PAXQ v1` line with one write(2), counted under ptrace.
7. `/bin/poweroff` from pid 1 ends QEMU with status 0 after `the volumes written and marked clean` and
   `poweroff: ACPI S5`, under `quiet`, BIOS and UEFI, KVM and TCG.
8. The results disk is marked clean after the power-off. It holds exactly the bytes the replay decodes to, NUL and
   0xFF included.
9. The ext3 work disk (`paxext2 --journal 4096`) mounts journalled, with `/proc/fs/jbd2/<disk>-8`. fstab's `ext3`
   line refuses an ext2 disk by name.
10. The guest clock is within 2 s of the host's UTC at the `clock` line.
11. The judge classes all five not-run controls NOT-RUN (exit 3), and none of them TASK-*.
12. The pinned pxg (`user/pxg.pin`, paxage `1ee4cf54`) is newer than paxage's newest release, v0.2.1, so the image
    keeps that pin.
13. One full record on a six-CPU Linux block with KVM takes 40 to 90 minutes: two independent builds, then the rows
    on KVM and a TCG leg.

## Rows

Each row prints `PASS <row>: …` or `FAIL <row>: …` at column 0, and each was committed failing by its own name before
the code it tests. `tests/qualguest` runs the QG rows; `tests/qual-judge-selftest` runs QJ-selftest without QEMU.

| row | what it holds |
|---|---|
| QG-manifest | `qual-verify` passes on the built guest, and refuses a copy with one appended byte, naming the row |
| QG-identity | both kernel lines of a booted take equal the manifest; a guest whose kernel names another commit is `NOT-RUN WRONG-KERNEL` |
| QG-reproducible | a second build (another directory, TZ, umask and locale) gives the same kernel, archive, ISO and manifest |
| QG-seed-bound | the `seed` line carries this take's nonce, the seed manifest's digest, the task's digest and the budget, under BIOS and UEFI |
| QG-seed-refused | a seed whose manifest does not match its bytes is refused in the guest (`refused <nonce> seed-manifest`) and judged `NOT-RUN NOT-SEEDED` |
| QG-seed-readonly | the seed is `readonly=on` in QEMU's line and `ro` in the guest's `disk` line, and a write under `/seed` fails |
| QG-seed-script | the task script runs from the read-only seed through `/bin/sh`; exec of a seed file fails; an ELF task is refused by `qual-disk` and, made anyway, by the runner (`refused <nonce> task-not-script`) |
| QG-tools | in the guest, `sha256sum -c` (good and bad), `timeout -k` (124 within the budget) and `env -i` (an empty environment) answer as on Linux |
| QG-one-write | each `PAXQ v1` line the runner's `say` prints is one write(2) of the whole line, counted by a ptrace tracer in a probe image |
| QG-verdict-notrun | five takes that did not run the task are NOT-RUN with their reasons: no seed disk; an image whose pid 1 is not the runner; a 2 s host deadline; a record from another seed; a task cut off by the host's deadline |
| QG-verdict-pass | a task that exits 0 is TASK-PASSED |
| QG-verdict-fail | a task that exits 3 is `TASK-FAILED code=3 reason=exited`, with a clean end |
| QG-verdict-budget | a task that sleeps past a 5 s budget is `TASK-FAILED code=124 reason=budget`, with a clean end |
| QG-results-bytes | 300,000 bytes with NUL and 0xFF and no final newline on stdout, and another pattern on stderr, come back exact in the replay and on the results disk |
| QG-end-clean | `end`, then `poweroff: ACPI S5`, then QEMU status 0 on its own, no PANIC, and the results disk marked clean, BIOS and UEFI under `quiet` |
| QG-clock | the `clock` line is within 5 s of the host's UTC at launch plus the time to that line |
| QG-work-ext3 | a `work=ext3` take reports `ext3 rw jbd2=<disk>-8` and leaves the journal without `needs_recovery`; an ext2 work disk is refused |
| QJ-selftest | the judge's every class from fixed logs, and FRAMING for duplicate, out-of-order or malformed `PAXQ v1` lines |
