# The kernel's compiler at wolf 0.2.48

`kernel/wolf.pin` moves from wolf 0.2.35 to 0.2.48 (release 494772349, wolf-lang `0962f61a`, the x86_64 Linux
archive `1014260c459db67110a3f6973a50772313cb972e0bb02b2c4c764ca676fd89bf`), and lupin from 0.1.56 to 0.1.64, the
pairing 0.2.48 names. No kernel source changes. The move is for build time (wolf-lang#983).

The move was measured before the release existed, against wolf-lang trunk `45a566a6` as the release workflow's dry
run built it (archive `e1d938b1…`). 0.2.48 differs from that commit only by a memory checker fix
(`crates/wolf_mem/src/lower.rs` and its tests) and its version. The two archives' freestanding runtimes,
`libwolf_rt_none.a`, differ in one object of 415, the runtime crate's own. Its sections, paired by index, have
the same bytes in every code, data and relocation section. Only the string table, the debug strings and the section
names differ, because the crate's symbol-name hash moved with the version. The hosted runtime, `libwolf_rt.a`,
which kernels do not link, differs in 17 of its 344 objects and is 3,890 bytes larger.

## Build time

`tools/build-kernel --release --src kernel/kmain_console.lu`, alone on one 8-CPU Linux x86-64 host,
`RAYON_NUM_THREADS=8`, each compiler from its archive:

| compiler | wall | object build | IR build |
|---|---|---|---|
| 0.2.35 | 1,311.0 s | 665.7 s | 643.1 s |
| `45a566a6`, first build | 225.2 s | 113.3 s | 110.0 s |
| `45a566a6`, second build | 226.9 s | 115.3 s | 109.7 s |

The two `45a566a6` builds made the same kernel, byte for byte. The ratio is 5.8. Six release builds at once on
a shared host took 2,505 to 2,857 s with 0.2.35 and 476 to 500 s with `45a566a6`. The link and the build's checks
took about 2 s with either compiler.

## What the kernels do

- The 32-file build inside a guest, a kernel from each compiler, interleaved, against the same-binary floor:
  +1.6% at 16 jobs (floor 1.34 s) and −0.8% at one job (floor 1.63 s), both within the floor. Boot to the guest's
  first line: within the floor.
- `tools/build-kernel`'s assertions held on 94 of 94 builds (43 native and 4 release entries, each compiler).
- Boot suites, `45a566a6`, both tiers and both firmwares: `tests/mkw` 16 rows, `mpx1` 16, `mpx2-frames` 73,
  `mpx2-heap` 40, `mpx2-interrupts` 22, `mpx2-paging` 14, `mpx2-sched` 18, the tour 44, `mpx5-init` 88 over four
  legs: all green, as under 0.2.35.
- `tests/mkw` step 6: wolf's and lupin's answers unchanged.
- Static phases (typecheck, memory, WIR; no machine) on all 43 `kernel/kmain*.lu`: 129 of 129 pass with no error,
  and the warnings are the same under 0.2.35, `45a566a6` and the published 0.2.48 macOS build (kmain_console:
  469 in typecheck, 745 in the memory and WIR phases).

## Sizes

- Release kernels: `.text` −0.77 to −1.89%, `.rodata` −0.12 to +0.04%, `.data` +16 bytes, `.bss` unchanged.
- Native kernels: `.text` +0.05 to +0.37%, `.rodata` at most +176 bytes, `.data` at most +16 bytes.
- The largest stack frame is unchanged on both tiers (native 2,880 bytes, release 1,432); none is newly above 4 KiB.

## The programs the kernel's compiler builds

All 13 build with `--deny-warnings` under both compilers. They link the archive's hosted runtime, whose own
objects carry about 8.5 MB more debug sections and their relocations than 0.2.35's (`.text` +0.19 MB). Unstripped, each static program
is 3.5 to 3.8 MB larger: paxgpt 15,008,312 to 18,497,872 bytes, paxfat 15,039,776 to 18,531,936, pax-boot
15,276,328 to 18,905,664. Stripped programs are smaller: init 1,681,752 to 1,559,272, mount 1,295,352 to 1,190,792.
The C programs are the same bytes. The installer's ext3 trial root holds the three unstripped, both kernels,
Limine and a 4 MiB journal; at 64 MiB it was full (`paxext2: full` for BT1 to BT4 and BT6), and it is now 96 MiB.
A login boot with init built by `45a566a6` passed every row.

## The assembler seam

Every release since 0.2.36 has `--assembler`, so `tests/kernel-as` takes the pinned release as the seam compiler.
K0 checks that it names `--assembler PATH` and that its version line names the pin's commit. K3 checks the refusal
with 0.2.35, fetched by digest from `tests/kernel-as.d/noseam.pin`. K1's recorded calls are unchanged on both
tiers. With a clef package built at the old pin, 22 of 22 rows passed.
