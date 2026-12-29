# BOOT — how PAX is loaded, and why Limine

**Ruled by px00 (2026-10-02): PAX boots through the Limine boot protocol,
base revision 6, from one hybrid ISO that boots under BIOS and UEFI alike.**
The bootloader is Limine's own release binary, fetched by digest
(`boot/limine.pin`, `tools/fetch-limine`); it is not PAX code and nothing of
it is copied into this repository.

### Loader release

`boot/limine.pin` selects **12.11.2** for the EFI program, BIOS stages and host installer. Older measurements below
name the version actually used. The new release includes the [page-table fix](https://github.com/Limine-Bootloader/Limine/issues/687):
allocating a copy of the memory map can split an entry, so the loader now reads the count **after** allocating the
copy. Otherwise the last region, sometimes the framebuffer, could be absent from the initial page tables even when
listed in the handoff. This can explain a boot stopping at the first write to the screen, but a black screen alone
does not prove it. It also bounds the waits for VT-d to stop and skips unusable graphics modes.

The protocol stays at base revision 6. Keep global options before the first entry. A `resolution:` without a depth
requests 32 bits per pixel. Omitting the option lets the loader choose a mode; it does not guarantee that the
firmware's mode is kept. The order of `module_path:` lines still determines the order of the loaded modules.
`limine bios-install DEVICE 3` still names the explicit BIOS partition. Test the actual write ranges on a scratch
image when updating the pin, rather than relying on the old measurements below.

## The three candidates

The question for each: how much C or assembly does the kernel itself have to
carry before wolf code can run, under what licence, and what does the kernel
get handed?

| | Limine protocol | multiboot2 | direct UEFI stub |
|---|---|---|---|
| CPU mode at entry | **64-bit long mode**, paging on | 32-bit protected mode, paging **off** | 64-bit long mode, firmware's identity map |
| higher half | **yes**: the ELF's `PT_LOAD` segments mapped at their addresses (≥ `0xffffffff80000000`), plus an HHDM of usable memory | no: the kernel builds its own page tables and jumps up | no: the kernel builds its own page tables |
| kernel-side glue before wolf runs | **none**: entry is a SysV-ABI function on a 64 KiB stack | page tables, PAE, `EFER.LME`, a 64-bit GDT, a far jump: 32-bit assembly (wolf's backend emits none) | PE32+ output, Microsoft x64 calls into boot services, `GetMemoryMap` / `ExitBootServices`, page tables |
| what it hands over | memory map, HHDM offset, framebuffer, RSDP, SMBIOS, EFI system table, modules (initramfs), command line, firmware type, MP start-up of every CPU, paging-mode choice — each a static request in the kernel image | memory map, framebuffer, modules, command line, ACPI and EFI tags (as tags in a 32-bit-addressed blob) | whatever the kernel asks boot services for, before it exits them |
| BIOS and UEFI | **both, one kernel binary, one ISO** | both through GRUB (or Limine), with the same 32-bit entry | UEFI only |
| licence of what we depend on | bootloader BSD-2-Clause, protocol text 0BSD; fetched, never vendored | GRUB GPL-3.0 (compatible, but a GPL-3 binary on every image); spec GNU FDL | UEFI spec (no third-party code) |
| QEMU test path | ISO on a cdrom, SeaBIOS or OVMF | QEMU's `-kernel` speaks multiboot **1** only, so tests need a GRUB image anyway (`grub-mkrescue`: xorriso plus GRUB's BIOS and EFI module trees) | OVMF plus a FAT image |

Limine is the only candidate under which the first instruction of PAX can be
wolf. multiboot2 forces a 32-bit trampoline that wolf cannot write and this
project would carry as assembly forever. A UEFI stub needs nothing third-party
but asks the most of the compiler (a PE32+ target and the Microsoft calling
convention beside SysV) and gives up BIOS machines. It stays a possible second
entry for P6, not the first.

The cost of Limine, named: a third-party binary on every image (BSD-2,
fetched by digest); a protocol that is Limine's own rather than a multi-vendor
standard (its text is 0BSD, so a second loader could implement it); and the
P6 installer must run Limine's `bios-install` step or copy
`BOOTX64.EFI`, as it would GRUB's.

## What the kernel must do under it (the clauses for kw00)

From PROTOCOL.md (limine-protocol `3a0526b7`), base revision 6, x86-64. Each
is a requirement on wolf's freestanding output, so each is a clause for the
KWC design note to rule on:

1. **An ELF64 executable linked in the top 2 GiB** (or relocatable; Limine
   slides a lower-half PIE up), entry at `e_entry`, one `PT_LOAD` per
   permission (Limine honours `PF_W` and `PF_X`; NX is on).
2. **The entry is a SysV-ABI function that never returns**, called on a
   bootloader stack of at least 64 KiB with a 0 return address pushed.
3. **No FP/SIMD before the kernel enables it.** Base revision 5 and later
   clear every `cr0`/`cr4` bit beyond PE, ET, WP, PG and PAE, so
   `CR4.OSFXSR` is off and the first SSE instruction faults (#UD). wolf's
   kernel code must either be compiled without SSE (as soft-float kernels
   are) or enable it in its first lines — and the protocol's own
   boundary is "System V ABI without FP/SIMD" either way.
4. **Requests are static, 8-byte-aligned data** with exact layout (four
   64-bit id words, a revision, a response pointer), between the start and
   end markers, and must survive the linker (no section GC drops them).
5. **The response pointers are written by the bootloader after the image is
   built**: the compiler must treat them as volatile (a zero-initialised
   static the optimiser folds to null reads as "no response" forever).
6. **The base revision tag is read back**: Limine zeroes its third word when
   it honours the revision; the kernel checks it (the stub does: status 35
   and a message when it is not).
7. Interrupts are off, the IDT is empty, the PICs and I/O APIC entries are
   masked, the local APIC is in a defined state: the kernel loads its own IDT
   before enabling anything. Kernel code that takes interrupts must not use
   the SysV red zone (a P2 clause, named here so kw00 sees it).

The stub `boot/stub/pax-stub.s` exercises 1, 2, 4, 6 and the firmware-type
request, in assembly, so the harness has something to boot. px01 replaces it
with wolf.

**The wolf kernel's boot path (kw05, M-KW).** `boot/start.S` holds the
request markers and the base-revision tag, checks the tag's third word and
calls wolf's `kmain` (an `export fn`) with the stack aligned to 16 bytes:
clauses 1, 2, 4 and 6. Clause 3 is the compiler's: `wolf build --target
x86_64-unknown-none` emits no SSE and no red zone on either tier, and
`tools/build-kernel` checks every object for it. Clause 5 is met by not
needing it yet: the one bootloader-written word M-KW reads (the base
revision) is read in assembly, so no wolf code reads a response pointer
before wolf has volatile access (KWC kw07). `boot/io.S` holds the port I/O,
the exit and the trap hook (`wolf_trap`), listed under `asm` in
`kernel/wolf.pkg` so wolf assembles it for the kernel's target.
`boot/kernel.ld` is the stub's layout plus what a compiled object brings
(`.rodata.*`, `.data.rel.ro`, the small-PIC GOT, `.bss`).

**First light (px01, M-PX1).** `boot/start.S` carries four more requests
between the markers — bootloader info, firmware type, memory map and
HHDM — each with its PROTOCOL.md id words, revision 0 and a null response
pointer. Clause 5 is still met by not needing it in wolf: `boot/limine.S`
(listed under `asm`, so on wolf's roster) loads each response pointer
afresh on every call, follows it, and returns plain integers (a string
byte by byte; a memory-map field by entry and index), so wolf code never
holds a pointer the bootloader wrote. When wolf has volatile access (kw07)
and integer-to-pointer lowering (kw06) the readers can move into wolf;
the requests stay in `start.S`. Measured on QEMU (q35, 256 MiB, Limine
12.9.1): SeaBIOS gives 18 memory-map entries and ~254.5 MiB usable, OVMF
30–33 entries and ~210–214 MiB usable (boot-services memory is reported
bootloader-reclaimable), and the HHDM offset was `0xffff800000000000` on
every boot (4-level paging) — which the test asserts only by shape, since
the protocol lets it vary. The kernel ends in `cli; hlt` (`boot/io.S`'s
`pax_halt`), not `isa-debug-exit`; `tools/qemu-halt` proves the halt
through QEMU's monitor.

**Physical frames (px02).** `boot/start.S` carries a sixth request,
the executable address (id `0x71ba76863cc55f63, 0xb2644a48c516a487`):
Limine answers with the image's physical and virtual base, which the
frame allocator's test needs, because executable-and-modules entries in
the memory map are "illustrative only" (PROTOCOL.md). With wolf-lang
`eb955c3b` (kw06's `N as *T`, kw07's `read_volatile`) the readers moved
into wolf: `kernel/boot_info` follows each response pointer with one
volatile load per word, afresh per call, which is clause 5 met in wolf
itself. `boot/limine.S` keeps only what wolf cannot spell: a symbol's
address (each request's, and `boot/kernel.ld`'s `__pax_image_start` /
`__pax_image_end`; wolf-lang#529) — until kw10, which retired it:
with wolf-lang kw09's `extern "c" let`, `kernel/boot_info` and
`kernel/paging` name those symbols themselves. Measured on QEMU (q35, 256 MiB,
Limine 12.9.1): SeaBIOS 65147–65157 usable frames, 44 of them below
1 MiB, the highest usable byte below `0x10000000`; OVMF 53784–54863
usable frames (the count moves by about a thousand between the OVMF
builds of the CachyOS host, CI and the NixOS host), 159 below 1 MiB; the image near the top
of RAM (`0xff7f000` under SeaBIOS; `0xbfb1000` or `0xe72b000` under
OVMF, by build). Usable memory is mapped in the
HHDM at this base revision, so the allocator reaches every frame it
hands out through it.

**Every processor (px161, SMP stage 1).** `boot/start.S` carries the MP
request (id `0x95a67b819a1b857e, 0xa0b61b723b6a73e0`, revision 0, flags 0:
no x2APIC asked, so a firmware's x2APIC mode is turned off where Limine
can; every machine PAX has met handed over in xAPIC mode). With it Limine
starts every application processor before the kernel's entry and parks
each in a loop of its own that polls the processor's `goto_address`; its
response lists every processor, the boot one included (one entry on a
machine with one). The parked loop, the processors' stacks and the response
are bootloader-reclaimable memory, which `kernel/frames` never hands out.
The parked loop spins: a processor left there costs a thread of the
machine (with 16 processors on 8 host threads under KVM, a boot that left
them there until `kernel/user`'s start took 820 ms where one with none
started took 480 ms). So the kernel's first step (`kernel/smp`'s `hold`)
stores `boot/isr.S`'s `pax_ap_hold` into each `goto_address` with release
semantics, as the protocol asks: on Limine's tables and stack, the
processor loads an IDT of its own holding only an NMI gate and halts with
interrupts off. After `kernel/user`'s start `kernel/smp` gives each its own
window in PML4 slot 417 (the record in as many pages as kernel/percpu's
SIZE needs, an idle stack and four IST stacks, each above an unmapped
guard: 84 KiB with a one-page record), stores the record where the
held processor looks, and sends it one NMI once it says it is held: it
looks only on that NMI's return, so the NMI is always taken in the hold.
It goes on to `pax_ap_entry`,
which loads PAX's tables and its own stack before anything else, then its
GDT, TSS, the IDT and GS. A processor PAX does not run (`nosmp` on the
kernel command line, past 64, or one that never reached its idle loop) is
halted at the entry and sent INIT later, so it waits for a startup IPI as
it did before any bootloader started it; Limine's configuration has no
option that drops the request, so this is how `nosmp` gives back the
one-processor machine. (QEMU without KVM acts on INIT sent to a halted
processor only when something next wakes it: there the processor stays
halted in `pax_ap_park`, interrupts off, which `tests/mpx6-cpus` holds
under that accelerator alone.) Measured on
QEMU 8.2.2 (q35, KVM): 1, 2, 4 and 16 processors, SeaBIOS and OVMF, every
application processor halted in `pax_ap_halt` with its own GS, GDT and TR
(`tests/mpx6-cpus`).

## The image

`tools/mkimage KERNEL.elf OUT.iso` lays out:

    /boot/pax                         the kernel ELF
    /boot/limine/limine.conf          boot/limine.conf: timeout 0, quiet, one entry
    /boot/limine/limine-bios.sys      Limine's BIOS stage 2
    /boot/limine/limine-bios-cd.bin   El Torito BIOS boot image
    /boot/limine/limine-uefi-cd.bin   El Torito EFI system partition image
    /EFI/BOOT/BOOTX64.EFI             Limine for UEFI

then runs `xorriso -as mkisofs` with Limine's documented hybrid flags and
`limine bios-install` on the result, so the same file boots from a cdrom
under SeaBIOS, from a cdrom under OVMF, and (later) written raw to a USB
stick.

## The live USB stick

`tools/mkdisk --usb` wraps an existing kernel ELF and initramfs without
changing either. It is a second artifact, not a replacement for the ISO:

```sh
SOURCE_DATE_EPOCH=1700000000 tools/mkdisk --usb \
    --kernel KERNEL.elf --initramfs LIVE.cpio \
    --conf boot/limine-usb.conf --kernel-commit FULL_KERNEL_COMMIT pax-stick.img
tools/check-usb pax-stick.img
tools/qemu-run --firmware uefi --usb-stick pax-stick.img
```

`--kernel-commit` is optional provenance supplied by the caller who built
the ELF, not inferred from the checkout wrapping it. Omitted, it is
`unknown`. `pax-stick.img.inputs.json` records that value, the kernel,
initramfs and image SHA256 digests, the size and the epoch. The configuration
is copied as supplied; the default remains `boot/limine-initramfs.conf`.
Use `boot/limine-usb.conf` for the live menu. A configuration naming a disk
root (`root=`) is refused.

The raw, 512-byte-sector image has a protective MBR, primary and backup
GPT, and two partitions:

| slot | location | contents |
|---|---|---|
| 3 | sectors 2048–4095 | Limine BIOS stage 2, in a reserved BIOS boot partition |
| 1 | from sector 4096 | one FAT32 ESP: `/EFI/BOOT/BOOTX64.EFI`, `/boot/pax`, `/boot/initramfs.cpio`, `/boot/limine/limine.conf`, `/boot/limine/limine-bios.sys`; px78: `/pax/install-targets` (the install allow-list, `boot/install-targets`: comments only, naming no disk) and an empty `/pax/logs/` |

There is no disk root or home partition. Limine's BIOS installer writes
its boot code into the protective MBR and its second stage into partition
3. It does **not** overwrite the GPT headers or arrays in the MBR gap.
UEFI loads the removable-media path `\EFI\BOOT\BOOTX64.EFI`; no saved boot
entry is required. The pinned EFI executable is not a Secure Boot signing
or key-enrollment solution.

Without an explicit size, the ESP is at least 64 MiB, or twice the kernel
and archive sizes plus 16 MiB rounded up to a MiB; the disk adds 3 MiB for
alignment, BIOS and backup GPT. The small console fixture is therefore
67 MiB, not a fixed size for every distribution payload. An explicit
`[SIZE] OUT.img` and `--esp SIZE` retain the GPT builder's sizing controls.
The FAT tools come from `tools/disktools`' pinned packages. Same inputs,
configuration, label and epoch produce the same image bytes.

The **entire live system remains in the initramfs**, including any offline
installer and games payload. Firmware reads USB storage before entering
PAX; running the live system requires no PAX USB-storage driver. The
installer needs one (px78): it reads the allow-list from the stick and
writes its log there, and it must see the stick to refuse it as a target.
`kernel/usb_storage` drives a USB mass-storage device on the xHCI
controller (Bulk-Only Transport, SCSI transparent; READ(10) and WRITE(10)
of up to 240 sectors, SYNCHRONIZE CACHE, a write-protect bit read by MODE
SENSE) as `sdX` after the SATA disks, with `removable` from INQUIRY's RMB
and the model from its 16-byte product field, as Linux shows them. The
keyboard and the stick share the controller, as on the CachyOS host's 00:14.0. The
image builder neither adds nor removes programs from the supplied archive.

For the live image only, place `user/usb-login.sh` at `/etc/pax-live-login`,
include `/bin/pelt` and `/root`, and set `/etc/pax-run` to
`/bin/pelt /etc/pax-live-login`. This presents `login:` and accepts only
`root`, without a password, before starting interactive pelt. It is not an
authentication boundary. **Do not use this live entry in the installed
system:** installed accounts remain unchanged, and an install from a tree
that carries `/bin/login` (every image does) or this live entry gets a
console login instead (px78, R-px78-6), whatever the medium's own
`/etc/pax-run` (this live entry, or the dev and release images' root
shell): its `/etc/pax-run` becomes `/bin/login`, which as pid 1 execs
`/bin/init` (the boot's hooks in `/etc/pax-boot.d`, then the console
login). A tree with neither, such as the install suite's synthetic roots,
keeps its own `/etc/pax-run`. Until pax#655 only an install from a tree
carrying `/etc/pax-live-login` got the login, and one from a dev or release
stick kept the image's root shell; `pax-install --upgrade` replaces that
text, which the install's manifest records as its own.

The existing `boot:` line reports Limine's generic-disk media type,
partition index and GPT disk/partition UUIDs. Limine does not distinguish
USB from other generic storage, so PAX does not invent that information.
The image's banner and `/etc/pax-release` are separate archive contents
(px82); this builder preserves them byte for byte and leaves their kernel
printing separate from the medium line.

**The live entry is `quiet`** (px87, pax#246): `boot/limine-usb.conf`'s
`cmdline: quiet` (px15's word) keeps a program's ordinary life (its exec,
its exit, the first system call PAX lacks, and since px96 a write's -EBADF
or -EFAULT) off the live screen, where the installer draws its pages;
refusals and faults still print.
The kernel names itself under its banner whatever the medium (px87,
pax#176): `kernel: <commit> sha256 <digest>, <n> bytes`, the commit
`tools/build-kernel` wrote into the ELF and the SHA-256 of the file Limine
loaded (Limine's Executable File response), the bytes `sha256sum
/boot/pax` and `/etc/pax-release`'s kernel row hash. The same line stands
again just before the boot line below, so that the screen at the login prompt
still shows it. Before that one the system says its name: `system: PAX
<release>; version: <version>; hostname: <name>`, what uname(2) answers, and
where /etc/hostname gave no name, `; /etc/hostname: <reason>, using pax` after
it. Before its first program the kernel times its own boot: `boot: <n> ms from the kernel's entry to
its first program; the console drew for <m> ms of it (<s> scrolls by
copy|redraw (<why>), <b> bytes)` (the TSC, its rate measured against 10 ms
of the HPET or the PM timer), <why> being the word that forced the way or
the probe's `read <r>, write <w> cycles; copy when read <= 4 x write`. A scroll either redraws, from the cell grid (the
screen's shadow in RAM), only the cells that changed, never reading the
framebuffer, or copies the framebuffer onto itself as px19's scroll did.
When the screen first attaches it times a 16 KiB read of the framebuffer
against a write of the same bytes (one of each to warm them, then the
cheapest of five of each), once, and copies for the rest of the boot only
when the read cost at most four writes: through a GPU's write-combining mapping a read is
uncached and far dearer (pax#253: the CachyOS host's GPU), so the scroll redraws;
an emulator's framebuffer is ordinary host memory, where the copy is the
cheaper way. The command-line words `fbread` (copy) and `fbwrite`
(redraw) force either way (the metal A/B; `tests/mpx3-screen` V7 and V8).

`tests/usb-stick` runs inside the console CI job in full/all tiers and
explicit partial dispatches. It requires both SeaBIOS and OVMF, replays all
five console sessions from both the ISO and USB (50 assertions per medium
per compiler tier), checks the live login, rejects missing BOOTX64.EFI and
short protective-MBR coverage, and compares two image builds. Its Linux
oracle is `tools/linux-part --usb-stick`, a real xHCI guest which lists the
GPT, mounts the ESP read-only and checks all five files against their host
inputs. `tools/linux-run` is a host chroot, not that guest. The USB topology
has no CD-ROM or virtio disk, and OVMF starts with a fresh variable store.
All USB-suite boots explicitly select TCG, including the Linux oracle. The
suite has a 20-minute process-tree deadline; individual image builds,
checks, console replays, login boots and the Linux oracle have shorter
named deadlines and log elapsed times. A timeout fails the gate, not skips it.

CI stages its Linux oracle with `tools/fetch-usb-linux`: exactly the
versioned Ubuntu kernel and matching core-modules binary packages selected
from authenticated apt metadata, verified by SHA256 and size, then
extracted without installation or maintainer scripts. It fetches no
`linux-image-generic` dependency closure, firmware or microcode. Downloads
use the main Ubuntu archive rather than the runner's slow Azure mirror;
each command is bounded and provisioning has a separate 12-minute CI
limit. `build/usb-linux/inputs.json` records package versions and digests.

### Try the desktop without attaching internal disks

Add the bare word `pax.noblock` to the live USB entry's `cmdline:`. PAX
leaves internal disk controllers alone and keeps USB storage available for
logs. The older `triage noblock` combination still skips internal disks
during diagnostics; it does not enable `pax.noblock`.

Use the exact lowercase spelling once, with no value. A duplicate,
uppercase spelling, a value such as `=0` or `=yes`, a suffix, or a name
one edit away stops the boot before PCI discovery. The explanation is
on the screen and the serial log. The new option treats ASCII whitespace
as a separator and checks the entire command line, even after `--`.

The kernel prints one `pax.noblock: skipped` line with the PCI address
and class of each recorded mass-storage or Virtio block function; no
matching function prints `none`. `/proc/pax-boot` says `noblock 1` when
the policy is active and `noblock 0` otherwise. PAX reads PCI identity
and enumeration fields but does not access the controllers' BARs, change
their interrupt or bus-master settings, or start DMA. It does not undo
anything the firmware did before handing over control. USB disks remain
writable, not just the boot stick. A partition rescan only rereads the
table of a disk PAX already attached; the installer and package client do
not bring up an internal controller themselves.

### Writing the stick

**Writing destroys the selected device's contents. Inspect the device's
model and capacity yourself. Never select a system or data disk.**
`tools/usb-write --dry-run IMAGE DEVICE` inventories without opening a
device for writing; use a whole-disk `/dev/sdX` on Linux or `/dev/diskN` on
macOS, not a partition. It requires removable USB media, refuses mounted
members and the root disk, and prints the model, size and exact confirmation
token. Missing inventory information fails closed. macOS targets backing
APFS containers are refused rather than guessing about synthesized mounts.

Only a manual invocation without `--dry-run`, with appropriate privileges
and an interactive terminal, can proceed after that complete token is
retyped. The helper rechecks identity, claims the device exclusively, uses
`dd` through the retained descriptor, and flushes it. It never unmounts
anything automatically. The tests use synthetic Linux/macOS inventories
and dry runs only; no physical device has been written or booted by this
gate. A larger physical stick retains an image-sized GPT; extending it to
consume spare capacity is not part of the live-image builder.

## The disk beside the image (px63)

The ISO is read-only and its initramfs lives in memory, so nothing
written survives a boot. A second file, a raw disk image, does: QEMU
gives it to PAX as a virtio block device,

    -drive file=pax-home.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0

and the boot goes on as before up to the first program, with three
steps added in `kernel/kmain_console`:

1. `kernel/block` finds the disks: `kernel/vblk` brings up each virtio
   block device on the PCI transport (`blk: virtio-blk 1af4:1042 at …`),
   one queue, polled requests, and the block layer names it `vda`
   (device 254:0, as Linux numbers it).
2. `kernel/fstab` reads the initramfs's `/etc/fstab` (the repository's
   `user/fstab`: `/dev/vda /home ext2 defaults 0 2`, R-px63-1) and
   mounts each line through `kernel/volume` (kernel/ext2 behind it) onto a directory of the
   in-memory tree, the tree's second store (`fstab: /dev/vda on /home:
   ext2, read-write, write-back`). A disk that is not there leaves the
   directory the tree's, said once. Root stays the in-memory tree
   (R-px63-2 reports what a disk at `/` would take).
3. When a volume is write-back (the default, R-px63-3), a kernel thread
   writes its changed blocks every 5 seconds.

At the end (init's last program ends, or root's `reboot(2)`), every
volume is written, flushed and marked clean before the halt or the
reset. The disk is ext2 as `mkfs.ext2` makes it (`tools/mkdisk`; the
playground's by `tools/mkdisk --home`), so the host reads and checks
it with e2fsprogs (`e2fsck -fn`, `debugfs`) and Linux mounts it as
it is. An image booted with no disk boots as before: no `blk:` line,
and `/home` the tree's.

## A disk that boots (px66)

The ISO is read-only and needs a disk beside it for anything to last.
`tools/mkdisk --gpt` makes one disk that is both: QEMU boots it with no
`-cdrom` at all,

    -drive file=pax-disk.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0,bootindex=0

under SeaBIOS (the default) or a UEFI firmware (an edk2 or OVMF code
file as a read-only pflash, `-drive if=pflash,format=raw,unit=0,readonly=on,file=…`;
Homebrew's `edk2-x86_64-code.fd` as `-bios` is refused by QEMU, measured). Its GUID partition table (the UEFI
specification 2.10, chapter 5: a protective MBR, the primary header at
LBA 1, the backup at the last LBA, 128 entries; every GUID derived from
the label and SOURCE_DATE_EPOCH) has three entries, numbered as Linux
numbers them, by slot:

| partition | LBAs | type | holds |
|---|---|---|---|
| 3, `vda3` | 2048-4095 (1 MiB), first on the disk | BIOS boot (`21686148-6449-6e6f-744e-656564454649`) | Limine's BIOS stage 2, written by `limine bios-install DISK 3` |
| 1, `vda1` | from 4096 (2 MiB), `--esp` (default 64 MiB) | EFI system partition (`c12a7328-f81f-11d2-ba4b-00a0c93ec93b`) | FAT32 (pinned dosfstools' `mkfs.fat`, mtools' `mcopy`): `/EFI/BOOT/BOOTX64.EFI`, `/boot/limine/limine.conf`, `/boot/limine/limine-bios.sys`, `/boot/pax` (the kernel), `/boot/initramfs.cpio` |
| 2, `vda2` | the rest, 1 MiB aligned | Linux file system data (`0fc63daf-8483-4772-8e79-3d69d8477de4`) | ext2, `tools/mkdisk --home`'s: `/home`, `/home/pax` pax's |

**UEFI** finds the ESP by its type and runs `\EFI\BOOT\BOOTX64.EFI`, the
removable-media path (Limine's USAGE.md "UEFI"; OVMF says `BdsDxe:
loading Boot0002 "UEFI Misc Device"`). **BIOS** runs the MBR's boot code,
which `limine bios-install` wrote over the protective MBR's first 440
bytes (bytes 1-422 measured; the partition records and the 0x55aa are
left alone), which loads stage 2 from partition 3 (SeaBIOS says
`Booting from Hard Disk...`). Either way Limine then finds `limine.conf`
on the boot drive's partitions (CONFIG.md: `/boot/limine/limine.conf` is
one of the names it tries) and the entry's `boot():` paths resolve to
the partition the configuration was found on, the ESP. The
configuration is the ISO's (`boot/limine-initramfs.conf`, or the quiet
one for the playground): nothing in it knows it is on a disk.

The kernel is entered as from the ISO. kmain_console says where its
initramfs came from when it was not an optical disc (Limine's
`struct limine_file`: its media type, partition index and GPT GUIDs):

    boot: /boot/initramfs.cpio from a disk: partition 1, GPT disk <guid>, partition <vda1's PARTUUID>

kernel/block reads the same table (the next section's), the image's
`/etc/fstab` (`user/fstab-disk`: `/dev/vda2 /home ext2 defaults 0 2`)
mounts partition 2 at `/home`, and `/` is the initramfs in memory, as
it is from the ISO (px67 moves `/` onto partition 2: the next section). The disk is
written in place: `reboot` restarts the machine on it, and `exit` writes
`/home` and marks it clean.

**R-px66-2 (recommended, implemented, not decided): the BIOS layout on
GPT.** Limine documents one (USAGE.md "BIOS/GPT": a partition "usually of
BIOS boot type", at least 32 KiB, its number given to `bios-install`),
and its installer allows no other: measured, on a GPT image with no such
partition it refuses ("no BIOS boot partition specified or detected")
and changes nothing, and given none by number it finds one by its type.
So there is no choice of layout, only of place and size:
recommendation, partition 3 at 1 MiB, 1 MiB long, first on the disk
(stage 2 measured at 22.5 KiB, in the 1 MiB before the ESP that
alignment leaves anyway), numbered after the ESP and `/home` so that
`/home` is `vda2`.

**R-px66-3 (a report): where the ESP is mounted.** Nowhere, now: PAX
reads no FAT (FAQ.md argues for the ESP as `/boot`, which is what an
installer that updates the kernel would want). Reading FAT is a lane of
its own (a FAT32 reader in kernel/, the ESP at `/boot` by fstab with
`vfat`); until then a new kernel or initramfs is put on the disk by the
host (`tools/mkdisk --gpt` again, or mtools on the image). Recommended:
`/boot`, when P6's installer needs to write it.

**A partition table, in kernel/block.** At `start`, before any mount:
LBA 0's 0x55aa or no table (a bare file system, the ISO's
`pax-home.img`: nothing is said); a 0xEE record from LBA 1 for GPT, the
primary header and its array checked (signature, revision, size, CRC32,
MyLBA, the usable range, the entry size, the array's place and CRC32),
the backup at the last LBA checked the same way; else the MBR's four
primary records (R-px66-1). Each partition is a device whose requests
are offset by its first sector and refused past its last: the
specification's rules, the Linux guest's answers on eleven fixture disks
(`tests/mpx6-part`; `notes/px66-the-partition-table.md`).

## `/` on the disk (px67)

`tools/mkdisk --gpt --root ARCHIVE` makes the disk whose partition 2 is
`/`: the archive an ISO would carry as its initramfs (tools/mkinitramfs'
newc) is unpacked and installed onto the ext2 partition at build time by
`mkdisk --from` (px63's sorted, reproducible debugfs path), with an
`--attrs` file generated from the archive's own headers (every entry's
mode, owner and modification time; kept beside the image as
`OUT.root-attrs`), and the kernel's mount points added as empty
directories (`/dev` 755, `/proc` and `/sys` 555, `/tmp` 1777). The ESP
holds Limine and the kernel and no initramfs (R-px67-2), and every
entry's `cmdline` gains `root=PARTUUID=<partition 2's GUID> rw`.

The kernel reads `root=` from Limine's command line (kernel/boot_info)
in Linux's spellings (bootparam(7), each measured on Linux 7.2.8 under
QEMU): `/dev/vda2` or `vda2`, the device's numbers (`0xfe02`, `fe02`,
`254:2`), `PARTUUID=` in either case, `UUID=` (a named drift: Linux's
kernel alone refuses it), `rootfstype=ext2` (px68: or `ext3`), and `ro` or `rw`, read-only
when neither is given (Linux's answer, where bootparam(7) says `rw`).
Before the first program, kernel/fstab mounts that partition as `/`:

    root: PARTUUID=… (vda2) on /: ext2, read-write, write-back

every lookup, `..` at the root (the root mount's root is its own
parent), getcwd, chroot's root check and every absolute path then
resolve on the volume, and programs are exec'd from it. The kernel's
own trees are mounted over the disk's directories: /dev (devtmpfs, the
kernel's), /proc and /sys, as Linux's tables show them, and the
image's `/etc/fstab` (`user/fstab-root`) names `/` on its first line
and mounts a tmpfs at /tmp, the memory's (R-px67-1). `/home` is a
directory of `/` (R-px67-3); `/etc/mtab` is a link to
`../proc/self/mounts`. A `root=` that names no partition panics by
name, unless the entry also loads the initramfs (`mkdisk --initramfs`,
R-px67-2's other way), which stays `/`. Without `root=` the ISO boots
as before, `/` the initramfs in memory (`rootfs` in the table).

**The end.** When init's last program ends (after up to a second for
what it left to end of itself: a shell's stopped jobs, hung up when it
exits), or root calls `reboot(2)`, every process left is sent SIGTERM;
those still there after a grace of 2 s (R-px67-4) are sent SIGKILL; then each volume is written and unmounted
in the reverse of its mount order, `/` last: flushed, its clean flag
written; the disk's books, then init's line, then `halt`:

    PAX: SIGKILL at the end: mounts pid 3 (the 2000 ms grace ran in 2000 ms)
    PAX: the end: SIGTERM to 2 processes, 1 ended within 10 ms; SIGKILL to 1 after the 2000 ms grace

The grace is 2 s in which the processes could run (pax#472). A disk is
waited for with interrupts off, so while a program's write or fsync(2)
waits on a slow disk nothing else runs; the grace counts the timer's
ticks as they are delivered, and such a stretch delivers one, so a
daemon's last writes are not cut off for the disk's time. The clock
bounds the whole wait at 30 s: a program still there then is sent
SIGKILL, and the lines say so (`at the end's 30000 ms bound`). Each
program sent SIGKILL is named first, by name and pid.

On an ext2 root (px67's; since px68 `--no-journal`, the journal's
section below says what a journalled root does) a power cut (QEMU
closed without `exit` or `reboot`) leaves `/` not clean; the next boot
mounts it read-write, says `not cleanly unmounted` once, and leaves it
not clean through its own clean end, as Linux's ext2 does (R-px67-5).
Repair it offline with `fsck.ext2 -y /dev/vda2` from the rescue archive described below, or with the host's `e2fsck -fy`. Never repair the mounted root.

## The journal (px68)

The root is ext3 since px68: `tools/mkdisk --gpt --root` makes partition
2 with the pinned `mke2fs -t ext3` (has_journal beside ext2's features,
the journal inode 8, mke2fs's default size: 1024 blocks of 4 KiB for a
root under 128 MiB, 4096 for 448 MiB; `--no-journal` keeps px67's ext2,
R-px68-3). kernel/ext2 finds the journal's blocks through inode 8 and
hands them to kernel/journal, which checks the journal's superblock
(jbd2's v2 layout, big-endian; no journal feature but revocation is
served, anything else refused by name) and, when its log holds
transactions, replays them before anything else of the volume is read,
in e2fsck's rules (measured on journals tools/mkjournal writes): a
transaction with no commit block, or a torn one, is dropped whole; a
revocation in the tag's own transaction or a later one suppresses it;
an escaped block's magic is restored. One line says what it did:

    ext2: vda2: recovering the journal: 2 transactions (sequence 1 to 2), 116 blocks written home, 0 revoked; recovery complete

The log is emptied (s_start 0, s_sequence one past the last commit's, as
e2fsck leaves it) only after every replayed block is home and a FLUSH
has returned. A replay that cannot finish (a read or a write the disk
fails, a tag past the volume's end, a revocation block whose count is
wrong) says where it stopped, leaves the log as it was and refuses the
volume (-EIO), so the next boot replays it whole
(`tests/mpx6-journal` J10 fails one block's write with QEMU's blkdebug):

    ext2: vda2: recovering the journal stopped at sequence 2: an I/O error; the volume is refused, -EIO

A log whose start (s_start) is not 0 and not one of its own blocks,
from s_first up to s_maxlen, is refused before the replay begins and
before any write, so nothing empties it (pax#419; `tests/mpx6-journal`
J11's JF-start rows, read-write and read-only):

    ext2: refused: vda2: the journal's s_start is outside its log [s_first, s_maxlen), nothing replayed: s_start 0x0000000000000fa0

A read-write mount sets needs_recovery and leaves the state `clean`
(Linux 7.3.0 keeps a journalled root clean while it is mounted and after
a power cut, measured), and the root's line says how it writes:

    root: PARTUUID=… (vda2) on /: ext3, read-write, data=ordered

From then on every change to metadata (the superblock, the group
descriptors, both bitmaps, the inode tables, indirect blocks, directory
blocks, a slow link's block) goes into the running transaction and
never reaches its home before that transaction's commit block is on the
disk; a file's data is not journalled (data=ordered, R-px68-1: written
before the commit that names it). A commit (at the flusher's 5 s turn,
at `sync`, `fsync`, `fdatasync`, `syncfs`, `msync`, a remount read-only,
the unmount and the halt, and at a call's start when the transaction
holds 128 blocks: R-px68-2) writes the data, the descriptors, the logged
blocks and any revocation blocks, a FLUSH, the commit block, a FLUSH.
The log wraps; a checkpoint writes the committed blocks home when the
log could not hold the largest transaction the cache can, and at the
unmount, which then empties the log and clears needs_recovery. A block
logged since the last checkpoint and freed is revoked, and a block
freed by the running transaction is not allocated again before it
commits. The halt's line is the journal's books:

    journal: vda2: 7 commits (0 with nothing to log), 191 blocks logged in 7 descriptors, the most 50; 0 revoked, 0 escaped, 1 checkpoints, 16 flushes; next sequence 8

So a power cut (QEMU closed without `exit` or `reboot`) leaves `/` clean
with needs_recovery, and the next boot replays the journal to the last
commit: nothing a commit wrote is lost, and what the last 5 seconds
wrote before it is (`sync` first keeps it). `init=PATH` on Limine's
command line runs PATH alone as init (bootparam(7)'s), which the crash
row uses to boot a killed disk once for its replay. An ext2 root
(`--no-journal`) behaves as px67 measured: not clean after a cut, said
once by the next boot, left for an offline check, from the rescue archive or the host.

A program can prove a volume's sync is journalled as it would on Linux
(paxage's check): statfs says 0xEF53, stat's `st_dev` names the device
through `/sys/dev/block/<major>:<minor>` (a link to
`../../class/block/<name>`, one for every disk and partition), and
`/proc/fs/jbd2/<name>-<journal inode>` is there (on an installed root,
`254:2` links to `../../class/block/vda2` and the entry is `vda2-8`).

The entry is there only while the volume's journal is live: mounted
read-write, writing through its journal, and not failed. It goes when the
journal aborts (a write, barrier or checkpoint the disk fails) and at the
unmount, and plain ext2 and a read-only ext3 mount never have one (Linux
lists a read-only mount's journal, and an aborted one until the unmount,
measured: notes/px162/linux-jbd2.txt). Its `info` is
PAX's own lines, not jbd2's statistics; J11's guest, its ext3 disk whole
as `vda`, just mounted:

    state live
    device vda 254:0
    journal inode 8, 4096 blocks in 5 runs, data=ordered
    sequence 1, 0 commits

(`tests/mpx6-journal` J11's JP rows run paxage's check, its Linux path,
in C in the guest.) pxg does not read these yet: it refuses an ext2-family
root on PAX outright until paxage takes them up.

## Mounting a disk

`mount` lists the live mounts in kernel order, including the root and the system trees. Anyone can list them.
Only root can attach or detach one. Both system commands are in `/bin` on the release and dev images and on
fresh installs. `tools/mkmount OUTDIR` builds them together. The rescue archive has its own `pax-rescue` helper.

```
cat /proc/partitions
mount
mount -o ro LABEL=photos /mnt
umount /mnt
mount /dev/vdb1 /mnt
umount /mnt
mount /home
```

Use an existing absolute directory, not a symbolic link. In the two-argument form, use `/dev/vdb1`, not `vdb1`.
A label is the complete, case-sensitive volume name, at most 16 bytes. If more than one disk or partition has
that label, name the device instead. The command detects ext2, ext3 and the supported ext4 extent profile from
the superblock. You can specify `-t ext2`, `-t ext3` or `-t ext4`. The kernel has the final say: for example,
an extent volume without a journal mounts read-only. Check the `ro` or `rw` in the list. Read-only access does
not disable journal recovery. `mount -t tmpfs tmpfs /mnt` gives an empty, writable directory in memory.

With one argument `mount` reads `/etc/fstab` again and requires one entry for that directory. The file may
be at most 4096 bytes. The command uses the boot reader's field and option rules, but accepts only device
names, `LABEL=` and `tmpfs`, with `defaults`, `relatime`, `ro`, `rw`, `nosuid` and `nofail`. Boot understands
additional selectors and options. The command refuses options it cannot honor. Use trusted media only.

Put options before the arguments. Repeat `-o` or separate options with commas. The last `ro` or `rw` wins
on the command line, but `rw` cannot override `ro` in the selected table entry. `nofail` makes an absent
device a silent success, not a bad directory, an unreadable disk or a failed mount. A successful attach or
detach is silent. Exit status is 0 on success, 1 on refusal and 2 for bad syntax. `--help` prints the form.

If a required home disk was missing or failed during boot, log in as root and mount the repaired disk at
`/home`. The next login can use its home without rebooting. `/proc/pax-fstab` still shows the boot failure.
Login checks the complete live table for the exact directory each time; a mount somewhere below `/home`
does not count. It keeps the original refusal if the table is unreadable or incomplete, the boot record
abbreviated the directory, or the repaired mount was later removed. Removing the mount does not restore
the kernel's original write guard on the directory underneath it. Stop programs using the disk first.

`umount DIR` asks the kernel to flush and detach that mount. If it is busy, close the files, leave the directory
and unmount anything below it first. A tmpfs must also be empty. The commands never remount `/`, force a
detach or mount every entry. Do not pull a disk until `umount` succeeds. A surprise pull can lose data and
leave a dead mount listed until reboot. A write can fail with an I/O error, or a buffered write can appear to
succeed before a later flush fails. If `umount` reports an I/O error it has not detached the disk. Plugging a
disk back in cannot complete the old mount's writes. Check the removed disk offline before using it again.

You can plug in a USB mass-storage disk after boot. Look in `/proc/partitions` for the new `sd` name. With
no SATA disk, the first USB disk is normally `sda` and its first partition `sda1`; with one SATA disk, look
for `sdb` and `sdb1`. PAX does not mount a new disk automatically or retry `/etc/fstab`. For a missing home
disk, check the label, wait for the partition to appear, then run `mount /home` as root.

A slow disk can delay discovery of other new USB devices while PAX waits up to ten seconds for it to become
ready. A keyboard already connected can still send keys during that wait. Removing a disk takes its name out
of the list. The next disk gets a fresh name even if it is the same stick. PAX keeps four USB storage records
per boot, including the boot stick, failed probes and removed disks. Restart to clear those records.

## The disks' nodes and a second disk (px79)

kernel/vblk brings up every virtio block device on the bus, up to four,
in kernel/pci's order (bus, device, function: QEMU's slot order, the
order of its `-device` options), and kernel/block names them `vda`,
`vdb`, `vdc`, `vdd` as the Linux guest does (254:0, 254:16, 254:32,
254:48; each disk's partitions 254:N to 15 and the extended major 259
past it, the lowest free minor across every disk: R-px79-1). Each disk
says its lines in turn at boot, and its partition table's:

    block: vda: 131072 sectors (67108864 bytes), 254:0, read-write, flush
    block: vdb: 32768 sectors (16777216 bytes), 254:16, read-write, flush

`/dev` holds a node for every disk and partition the block layer knows,
made at boot and as a table is read again (BLKRRPART) or changed (BLKPG),
in memory, as devtmpfs makes them (R-px79-2: never written into an
image); `brw-------` and root's, as the guest's with no udev:

    /dev/vda  /dev/vda1  /dev/vda2  /dev/vdb  /dev/vdc

and `/sys/block/<disk>/…`, `/sys/class/block/<name>/dev` and
`/proc/partitions` say what lsblk and blkid read. A tool writes a disk
through its node (a GPT, a file system, Limine's BIOS stage), asks for
its size and geometry by ioctl, and has the kernel read the table again;
`mount` and `/etc/fstab` name a partition by its node (`/dev/vdb2`).
The boot disk stays `vda` whatever else is given:
`tools/qemu-run --boot-disk DISK --drive SECOND [--drive THIRD]` (and
`tools/qemu-halt` the same) gives each further image a virtio device of
its own after it, in order (`--drive FILE,ro` read-only, `--drive
'FILE;cyls=…,heads=…,secs=…'` with the device's own properties), so a
second, blank disk is `vdb`:

    qemu-system-x86_64 … -drive file=pax-disk.img,if=none,id=d0,format=raw -device virtio-blk-pci,drive=d0,bootindex=0 \
        -drive file=blank.img,if=none,id=d1,format=raw -device virtio-blk-pci,drive=d1

## NVMe disks (px75)

kernel/nvme drives every NVM Express controller on the bus (PCI class
01.08.02, in kernel/pci's order, up to four), each with one I/O queue
pair, polled, and kernel/block names each active namespace as the Linux
guest does: `nvme0n1`, `nvme0n2` (the controller's namespaces counted,
not numbered by NSID), `nvme1n1` for the next controller, and the
partitions `nvme0n1p1` …, every one on major 259 (`nvme0n1` 259:0 when it
is the first; every NVMe disk takes its minor before any partition does).
Virtio disks come first in kernel/block's table and keep their names;
eight disks in all since px78 (four before), every driver together. At boot each controller says, in one line, what a
photograph of a real machine's screen should show:

    nvme0: 1b36:0010 at 00:03.0, NVMe 1.4.0 "QEMU NVMe Ctrl" serial "paxnvme0" firmware "8.2.2"; MDTS 512 KiB, 256 namespaces, 1 active, a volatile write cache; nvme0n1 (namespace 1): 131072 blocks of 512 bytes; the I/O queue pair: 64 entries (asked 64, MQES 2048), 64 SQ and 64 CQ granted, a single pair, polled; the firmware left it enabled
    block: nvme0n1: 131072 sectors (67108864 bytes), 259:0, read-write, flush

(the PCI vendor and device ids and the slot are `lspci -nn`'s; "asked"
is the depth the driver asked for, `min(64, MQES + 1)`, halved while the
controller answers Invalid Queue Size; "granted" is Set Features, Number
of Queues; "the firmware left it enabled" when CC.EN was set: SeaBIOS
and OVMF both leave a controller they probed so). A controller that is
refused says why on the same kind of line (`nvme0: <vvvv>:<dddd> at
<bb>:<dd>.<f>: refused: …; no disk`), and the boot goes on. At the end, after
the volumes are written and flushed, each controller is shut down
normally (CC.SHN) and says its books:

    nvme0: 1b36:0010 at 00:03.0: 245 commands (136 reads, 104 writes, 5 flushes; 23294 and 22525 sectors), 0 errors, 6 admin; shut down

`tools/qemu-run --nvme FILE` (and `tools/qemu-halt` the same) gives an
image an NVMe controller of its own, `-device nvme,serial=paxnvmeN`, in
the order given among the `--drive` options (`--nvme 'FILE;
logical_block_size=4096,physical_block_size=4096'` with the device's
own properties); `--boot-nvme` puts the boot disk itself on one, which
SeaBIOS and OVMF boot, and its `root=PARTUUID=` finds `/` on
`nvme0n1p2`:

    qemu-system-x86_64 … -drive file=pax-disk.img,if=none,id=d0,format=raw -device nvme,serial=paxboot,drive=d0,bootindex=0

`tools/rootdisk-leg` with `PAX_ROOTDISK_BUS=nvme` boots a whole suite's
images that way (CI: mpx5-users, in the full tier, the merge gate).

## SATA disks (px75b)

kernel/ahci drives every AHCI controller on the bus (PCI class 01.06.01,
in kernel/pci's order, up to four), one command slot a disk, completion
polled with the controller's interrupts masked (GHC.IE and PxIE clear,
INTx disabled, MSI and MSI-X off). For each port the PI register
implements it idles the port (ST, then CR; FRE, then FR), gives it a
command list and a received-FIS area (above 4 GiB only with CAP.S64A),
sets FRE, links it up (a COMRESET through PxSCTL when PxSSTS is not
DET 3, IPM 1) and reads the signature: an ATA disk (`0x00000101`) is
driven; ATAPI (`0xEB140101`, q35's own CD-ROM on its ICH9 controller in
every ISO boot), a port multiplier and anything else are named and
skipped. IDENTIFY DEVICE gives the model, serial and firmware strings
(ATA's byte order), the LBA48 capacity and the sector sizes; a logical
sector of any size but 512 bytes is refused by name. Reads and writes are
READ and WRITE DMA EXT of up to 128 KiB (32 PRDT entries of one page,
each byte count encoded as the bytes less one), a flush FLUSH CACHE EXT.
With CAP.S64A clear every transfer goes through 32 bounce pages below
4 GiB.

The names are the Linux guest's: `sda`, `sdb`, … in controller order and
then port order, a skipped or empty port taking no letter (measured with
two controllers, ports 1 and 4 of the first and port 2 of the second:
`sda`, `sdb`, `sdc`), major 8 and 16 minors a disk (`sda` 8:0, `sda1`
8:1, `sdb` 8:16). A name is not an identity: a disk added on a lower port
renames every disk after it, on Linux and on PAX. The identity is
`/sys/block/<disk>/device/model` and `…/serial` (an NVMe disk's from
Identify Controller): the serial byte for byte, inner spaces kept; an NVMe
model without its padding, and a SATA model as Linux shows it (px78,
R-px78-5): its first 16 bytes, the SCSI product field libata reports,
trimmed (`Samsung SSD 870 EVO 500GB` reads `Samsung SSD 870`; measured on
Linux 7.2.4, `notes/px78/linux-ident.txt`), so an allow-list line copied
from Linux matches PAX. The boot line keeps the whole IDENTIFY model. At boot, one line a controller and one a disk,
which a photograph of a real machine's screen should show:

    ahci0: 8086:2922 at 00:03.0, CAP.NP=5 CAP.NCS=31 S64A=1 PI=0x000000000000003f BOH=0; ports idled; one slot, polled
    ahci2: 8086:2922 at 00:1f.2 port 0: ATAPI skipped (0x00000000eb140101)
    ahci0: 8086:2922 at 00:03.0 port 1: sda model "PX75B-SATA-A" serial "PX75B-A1" firmware "2.5+"; 67108864 bytes (0 GB); logical 512 physical 512 bytes
    block: sda: 131072 sectors (67108864 bytes), 8:0, read-write, flush

(the vendor and device ids and the slot are `lspci -nn`'s; CAP.NP and
CAP.NCS are the register's fields as the specification writes them, one
less than the count: 5 is six ports, 31 is 32 slots; PI the implemented
ports; BOH=1 when the firmware offers the BIOS/OS handoff, which the
driver then takes, §10.6; "ports idled" is R-px75b-2's default, "HBA
reset" the test-only `ahci-reset` word of the command line; a GB is 10^9
bytes). A refusal says why on the same kind of line and the boot goes
on: for a controller `refused: BAR5 is not 32-bit memory`, `BIOS/OS
handoff timeout (BOS/BB)`, `HBA reset timeout` or `no clock advances
(HPET, PM timer or PIT), so no AHCI wait could end`; for a port `refused: LBA48 not
supported`, `logical sector size 4096 bytes (only 512 supported)`,
`FLUSH CACHE EXT not supported`, `COMRESET link active timeout
(DET/IPM)`, `device ready timeout (BSY/DRQ)` or `block disk table full`.
A command that fails is named with its port and the error bits:

    ahci0: 8086:2922 at 00:02.0 port 0: READ DMA EXT failed: task-file error (TFES) command aborted (ABRT) PxTFD=0x0000000000000441; -EIO

and one that does not finish says `command timeout; -EIO`. No command
the driver sends writes the medium unless a program or a volume asked for
the write or the flush; discovery and IDENTIFY only read. Every wait above
(BOH's 25 ms and 2 s, CR and FR's 500 ms, COMRESET's 1 ms, a command's
30 s, a flush's 120 s) is a deadline on kernel/clock (px76: the HPET, else
the ACPI PM timer, else the 8254 read back), so under QEMU's `pit=off` the
disks are driven on the HPET (tests/mpx6-ahci A13); only on a machine
where none of the three advances does each controller get the refusal
above instead of a hang (R-px75b-7 as narrowed at px76's merge; A14: OVMF
under `acpi=off,pit=off`). px75b's PIT shim, kernel/ahci_clock, is gone.

A SATA controller in RAID mode (PCI class 01.04, an Intel controller set
to RST in the firmware) is attached by nothing and named at boot, with the
fix (px78, pax#240):

    AHCI: Intel RST/RAID mode at 00:17.0: switch the firmware to AHCI

and another vendor's RAID controller `AHCI: a RAID controller VVVV:DDDD at
BB:DD.F (class 01.04) is not driven`. The class check is a unit row over
the configuration bytes (`ahci-check`, tests/mpx6-ahci A15: the CachyOS host's
`8086:43d2` at 00:17.0 read as RAID), since QEMU offers no RST; A15 also
boots a `megasas` controller, class 01.04, beside an AHCI disk.

`tools/qemu-run --ahci FILE[,serial=S,model=M]` (repeatable; `tools/qemu-halt`
the same) gives each image an `ahci` controller of its own with the disk
an `ide-hd` on port 0 (serial `paxahciN` and model `PAX-SATA-disk` when
FILE has no options; options given replace both); q35's ICH9 controller
keeps the CD-ROM. Gaps in the ports, two
disks on one controller and other device properties go through `--qemu`
(tests/mpx6-ahci's machine: `-device ahci,id=ca … -device
ide-hd,bus=ca.4,…`). `--boot-ahci` puts the boot disk on a controller of
its own, which SeaBIOS and OVMF boot, and its `root=PARTUUID=` finds `/`
on `sda2`:

    qemu-system-x86_64 … -device ahci,id=paxbootahci -drive file=pax-disk.img,if=none,id=d0,format=raw -device ide-hd,bus=paxbootahci.0,drive=d0,serial=paxboot,bootindex=0

`tools/rootdisk-leg` with `PAX_ROOTDISK_BUS=ahci` boots a whole suite's
images that way (CI: the `mpx5-users-ahci` job, R-px75b-6).

## The firmware's machine (px76)

Every kernel that starts the tick (and every device kernel, before its PCI
scan) reads what the firmware handed over and says so, a line each, so a
photograph of a real machine's screen lists it: the firmware, the memory map,
every ACPI table (checksummed; its signature, OEM ID and length), the MADT's
entries, the FADT's PM timer and PM1 blocks, the HPET's address, the MCFG's
windows (logged; PCI stays on mechanism #1), the clock chosen and the tick
calibrated against it; the console and session kernels add the screen's mode,
and an xHCI its BAR0 and its interrupt. On the CachyOS host's shape (UEFI, no COM1, no
PIT, the xHCI on MSI at a BAR above 4 GiB, a 3840x2160 GOP: tests/mpx6-firmware
F8) the lines are:

    firmware: uefi64 vendor Ubuntu distribution of EDK II revision 0x0000000000010000
    memory: 33 entries, total 21780250624 bytes, usable 8533975040, largest unmapped hole 1075889307648
    acpi: XSDT OEM BOCHS  length 84
    acpi: FACP OEM BOCHS  length 244
    acpi: SCI 9 PM timer 0x0000000000000608 mask 0x0000000000ffffff PM1a 0x0000000000000604 PM1b 0x0000000000000000
    acpi: APIC OEM BOCHS  length 120
    acpi: LAPIC id 0 flags 0x0000000000000001
    acpi: IOAPIC id 0 address 0x00000000fec00000 GSI 0
    acpi: ISO bus 0 IRQ 0 GSI 2 flags 0x0000000000000000
    acpi: NMI UID 255 LINT 1 flags 0x0000000000000000
    acpi: HPET OEM BOCHS  length 56
    acpi: HPET address 0x00000000fed00000
    acpi: MCFG OEM BOCHS  length 60
    acpi: MCFG base 0x00000000e0000000 segment 0 buses 0..255
    acpi: DSDT OEM BOCHS  length 8286
    clock: HPET 10000000 fs/tick, checked against the PM timer
    timer: LAPIC calibrated by HPET divide16 62462316 Hz, tick 100 Hz vector 32; PIT IRQ masked
    screen: 3840x2160 32 bpp pitch 15360 rgb 8:16 8:8 8:0 at 0xffff800080000000, wc (pat 0x0000010500070406), 8100 pages 17 tables; font spleen 8x16 at 2x, 240x67 cells; 102 bytes replayed, 0 lost
    xhci 1: BAR0 0x0000001000000000
    xhci 1: ports 8 MSI vector 80 context 32 legacy absent speeds 3=4 5=3

(four more `acpi: ISO` lines, WAET and BGRT omitted here; `notes/px76/f8/` has the whole
transcript). `memory:` totals every map entry (QEMU's map has a 12 GiB reserved range near
1012 GiB, counted too) and names the largest gap between entries (here the one below that range);
`usable` is what the frame allocator may take (R-px76-4: what Limine marks USABLE, never its own
reclaimable memory). On a machine with a serial port the console's line says `com1 irq 4 vector
36`, without one `com1 absent`.

`clock:` names the HPET only after it agrees with the ACPI PM timer within 1%
across one interval both clocks measured, at least 10 ms of the PM timer, each
end pinned between two PM reads (px85, R-px85-1: a stall inside the interval,
a vCPU's or an SMI's, lengthens both and refuses neither); else `…; refused`
and `clock: PM 3579545 Hz`; with neither, `clock: PIT 1193182 Hz`. `timer:` is the local APIC timer's rate at divide 16, measured
over 20 ms of that clock, ticking at 100 Hz on vector 32. A local APIC handed
over in x2APIC mode adds `apic: x2APIC mode …` and is reached by MSR.

With no serial port the kernel draws every line on the screen from the first
(through Limine's own framebuffer mapping until its paging takes over, then
again from its early buffer) and keeps a 64 KiB transcript in memory, which
`tools/qemu-halt --no-serial` and `tools/usb-session --no-serial` read back
through QEMU's monitor. Above 2560 pixels wide the glyphs are doubled (240x67
cells at 3840x2160). Reboot tries the FADT's reset register, then port 0xCF9,
then a triple fault, each on its line first; power-off is ACPI S5 from the
DSDT's `\_S5` package (`poweroff: ACPI S5 types a/b`).

## Measured

The proof's runs, both firmwares, the same ISO on linux and macOS: see
`notes/px00-the-harness.md` §4. Exit status 33 is the stub's `0x10` through
`isa-debug-exit` (QEMU reports `(value << 1) | 1`).

## Writing a disk on PAX (px69)

`tools/mkdisktools OUTDIR` builds `paxgpt`, `paxfat`, `paxext2`, and the
read-only `paxpart` as static Linux programs from `user/disktools`, using
the pinned Wolf compiler and standard library.
`tools/mklimine-static OUTDIR` builds the pinned Limine installer with
`-static -no-pie`, without changing its source. These same executables run
on Linux and PAX. Block nodes and the second disk are provided by px79.

**These are offline formatters, not a guided installer. Formatting destroys
the selected disk's partition table or filesystem. Never use a mounted
volume or the disk containing the running root.** The test selects a new,
blank second virtio disk, `/dev/vdb`, and boots it alone afterward as `vda`.

The interfaces are:

```text
paxgpt [--seed TEXT] [--size SIZE] IMAGE SLOT:TYPE:FIRST:LAST[:NAME]...
paxgpt --dump IMAGE
paxfat [--offset BYTES] [--seed TEXT] mkfs IMAGE SIZE [LABEL]
paxfat [--offset BYTES] mkdir IMAGE /PATH
paxfat [--offset BYTES] copy IMAGE SOURCE /PATH
paxfat [--offset BYTES] ls IMAGE [/PATH]
paxfat [--offset BYTES] cat IMAGE /PATH
paxext2 [--from DIR] [--attrs FILE] [--label LABEL] [--seed TEXT]
        [--ext4-root | [--inodes N] [--journal BLOCKS] [--extents]]
        [--offset BYTES] [--exclude /DIR]... SIZE IMAGE
limine bios-install IMAGE 3
```

`IMAGE` can be a regular image file or an existing block node. Without
`--size`, paxgpt uses the existing device's capacity. Partition starts are
1 MiB aligned. `--offset` is **bytes**, not sectors: the formatters work on
the whole disk's windows without needing a partition-table rescan. For the
512 MiB test disk the BIOS partition is sectors 2048–4095, the ESP is
4096–135167 (64 MiB at 2 MiB), and root is 135168–1048535
(467644416 bytes at 66 MiB). The last usable GPT sector is 1048542.

The running system supplies `/boot/pax`, `/boot/EFI/BOOT/BOOTX64.EFI`,
`/boot/limine/limine-bios.sys` and `/boot/limine/limine.conf`; these are copied
to the ESP. The root-only boot has no initramfs module, as in px67. A rescue
initramfs, if wanted, must be supplied separately and the ESP sized for it.
The root configuration must name the **new** root partition. Tests fix the
seed for reproducibility; a real installation should use a fresh seed and
write the resulting PARTUUID into its configuration.

`paxext2 --from /` needs an explicit metadata manifest and exclusions for
`/dev`, `/proc`, `/sys` and `/tmp`. Exclusions preserve the named directory
but omit its contents. `--attrs` is the host builder's format:
`PATH MODE UID GID [MTIME [ATIME [CTIME]]]`, with quoted paths allowed.
A non-empty source `lost+found` is refused unless explicitly excluded;
it is not silently discarded. `SOURCE_DATE_EPOCH` controls generated
timestamps and seeds. FAT timestamps are UTC, with two-second resolution,
and must fit 1980–2107.

Current bounds: GPT has 128 entries of 128 bytes and 512-byte sectors;
FAT32 uses 512-byte clusters on 33 MiB–2 GiB volumes and supports CP850
short aliases plus UTF-16 long names; ext2 uses 4 KiB blocks, 256-byte
inodes and volumes from 8 MiB through 17,592,186,040,320 bytes (16 TiB less
one block). The limit is the on-disk 32-bit block count, not a 32-bit byte
or sector offset. Group descriptors span as many blocks as needed; all
sparse-super copies and the final partial group's bitmap are written.
If the conventional 32,768-block groups would leave a final group too
short for metadata, the writer reduces the bitmap-aligned group size
rather than discarding capacity. Every inode table is initialized.

Default bytes per inode are 4096 below 512 MiB, 16384 below 4 TiB and
32768 from 4 TiB through the volume limit, measured against mke2fs 1.47.0.
`--inodes` remains an explicit override; the installer uses the defaults.
GPT's protective MBR size saturates at 0xffffffff sectors above 2 TiB;
its headers and partition bounds remain 64-bit. The FAT ESP remains
64 MiB, and FAT's hidden-sector offset must fit 32 bits.

Files, directories and links are supported, not device-node creation.
Without extents, source regular files remain limited to 0xffffffff bytes. The tools do
not resize or repair filesystems, provide power-failure transactions,
or overwrite existing FAT files.

Outside the ext4 root profile, the writer leaves `has_journal` clear unless `--journal BLOCKS` asks
for ext3: then it writes an empty internal journal in inode 8 (a v2 journal
superblock, sequence 1, start 0, no journal feature, the volume's UUID, one
user), sets `has_journal`, `s_journal_inum` 8 and the `s_jnl_blocks` backup
of the inode's map, and reserves the journal's blocks before the tree's, so
they are one run with the map's blocks after them. The journal is 1024 to
262,144 blocks and at most a quarter of the volume, refused before the
image is opened otherwise. `tests/mpx6-disktools.d/ext3.py` holds it to
`mke2fs -t ext3 -J size=16` at 64, 448 and 1024 MiB: `e2fsck -fn` clean,
the same journal superblock fields and `dumpe2fs -h` journal lines, and a
populated tree that walks as the plain build's. The host's `mkdisk --gpt
--root` still creates ext3 by default; `--no-journal` selects ext2.
`PAX_EXT2_WRITER=/path/to/paxext2` is an explicit host-builder override for
ext2 only and rejects journalled requests. The root suite's `--fstype ext2`
leg uses it without changing the default ext3 leg or its journal tests.

`paxext2 --ext4-root` is a separate, fixed format, not an installer switch.
It takes neither `--inodes`, `--extents` nor `--journal`. It sets exactly
`has_journal`, `filetype`, `extent`, `sparse_super` and `large_file`. Its
16 MiB journal occupies 4096 blocks, so the root needs at least 64 MiB.
It uses 32,768 blocks per group and refuses a final group too small for
its metadata and one data block, rather than shrinking the group size.
Files, long links and the journal use extents. A file may be up to 2^44−1
bytes long, with at most 536,870,911 allocated 4 KiB blocks including
metadata. Short links stay inline. Directories use indirect maps, which
PAX can grow. In contrast, the general `--extents` option also maps
directories with extents. If Linux creates or converts a directory to
extents, PAX returns `ENOSPC` when a new name needs another directory
block, even when the volume has free blocks.

The Linux phase of `tests/mpx6-fsck` runs the formatter and both checkers
on this profile. For the live Linux write check, run
`tests/mpx6-disktools.d/linux-rw.py` with Python 3, the resulting
`root-profile/64.img`, the PAX checker, a fresh work directory and the
`--kernel`, `--modules` and `--busybox` inputs of `tools/linux-blk`.
It writes to a copy, not the original.

`tests/mpx6-disktools` runs Linux differentials, compares static Limine on
Linux with the same binary on PAX `/dev/vda`, then runs the three tools and
Limine on `/dev/vdb`. It compares the resulting root tree, boots the target
alone, and checks the playground's reboot persistence under each requested
firmware. CI uses a compact installed tree with pelt, lope and the commands
that session needs; the lane also tested the complete installed playground
(239 final tree rows). Every missing prerequisite is a failure; the suite
has no skip mode (its raw-node prerequisite, pax#144, is px79's, served).


### Inspecting a partition table

`/bin/paxpart` is on the install medium and on fresh installations. Use it
from the booted medium to inspect a disk without a network connection or an
install. Identify the whole device first; for example, use `/dev/vdb` only
if that is the intended disk. Do not pass a partition such as `/dev/vdb1`.
You can also point it at an existing raw disk image:

```sh
paxpart list /dev/vdb
paxpart dump disk.img
paxpart verify disk.img
```

`list` is for people, `dump` emits versioned JSON, and `verify` checks the
whole table. All three commands open the target read-only and read the
on-disk table, not the kernel's partition list. To build just the reader
on a Linux build host, use `tools/mkdisktools OUTDIR paxpart`.

The reader accepts 512-byte logical sectors, including 512e. It checks both
GPT copies and their agreement; it also follows conventional DOS extended
partition links, numbering logical partitions from 5. This does not add
logical partitions to the kernel's device list. The GPT reader handles up
to 4,096 entries of 128 bytes; the EBR walk is limited to 256 sectors.
Malformed and unsupported tables, including hybrid and split GPT layouts,
produce diagnostics on standard error instead of a successful listing or
dump. No command repairs a table or requests a rescan.

The dump's byte and LBA counts are decimal strings, and ranges end at the
last sector inclusively. It is not a partitioning script or an input format.
Exit status is `0` for a clean result, `2` for bad arguments, `3` for a
missing, damaged or unsupported table, and `4` for a target or I/O refusal.

### Previewing partition changes

`paxpart plan` prints a draft, not an installation or permission to write. It opens the target read-only,
uses no temporary files and does not start the installer or its log. It accepts a whole disk with two agreeing
GPT copies, 128 entries and the standard usable range from LBA 34 to the 34th sector from the end. On Linux
you can also use an image you own if the system permits opening it without updating its access time. A blank,
damaged, MBR or unsupported disk is not an empty GPT. The command refuses it.

```sh
paxpart plan /dev/vdb --dry-run --whole
paxpart plan disk.img --dry-run --keep 1 --create 2:4096:8191:linux:more
paxpart plan disk.img --dry-run --delete 1 --undo
```

Use `--whole` alone to see what the default installer's BIOS, EFI and root partitions would replace.
Otherwise, `--keep SLOT` checks an existing partition, `--delete SLOT` marks an existing partition for
removal from the table, and `--undo` removes the last proposed change. Unmentioned entries stay as they are.
EFI and BIOS boot partitions cannot be individually deleted. For `--create SLOT:FIRST:LAST:linux:NAME`,
choose an unused slot from 1 to 128, inclusive decimal sector bounds with the first a multiple of 2048,
and a printable ASCII name of 1 to 36 characters without a colon. A new range cannot overlap an old one,
even one marked for deletion, or another proposed range. There is no resize, move or apply operation.

Read the `keep` and `delete` lines as slot, first and last sectors, type GUID, partition GUID, attributes
and name. `create` lines give slot, bounds, type and name. They allocate no identifiers. A draft does not
check whether a disk is idle, on an install allow-list, or large enough for an installation's files.

## Guided installation

`pax-install` is a Wolf program with a small x86-64 syscall membrane. Build
it with `tools/mkinstall build/install` on the Ubuntu 24.04 baseline. It
calls the existing static `paxgpt`, `paxfat`, `paxext2` and unchanged Limine
installer by argv lists, not shell commands. All offsets passed to the
formatters are bytes.

**This is a whole-disk, fresh install. It destroys the selected target. It
is not a resize tool, a migration service, a repair tool or an automatic
recovery/resume mechanism.** The default is ext3, journalled (`data=ordered`,
a 16 MiB journal: `paxext2 --journal 4096`). In the guided flow, `--dry-run`
and `--install`, `--ext3` names it explicitly and `--ext2-preview` selects
the ext2 preview without a journal. An ext3 root needs at least 64 MiB;
smaller is refused by name (`too_small_for_ext3`, naming `--ext2-preview`)
before any write. An existing ext2 install is never converted: an upgrade
keeps its profile and its texts. The targets are QEMU disks (virtio, NVMe
and SATA); `docs/INSTALL-METAL.md` is the runbook for a real one.

### Prepare an offline payload

Build the games with `tools/mkgames build/games`, then stage the payload:

```sh
tools/mkinstall-payload /path/to/source/boot build/games build/install-payload
```

The boot directory supplies `pax`, `limine/limine-bios.sys` and
`EFI/BOOT/BOOTX64.EFI`. The stager records their SHA256 digests, the pinned
games table (`user/install/games.txt`: pack, cub and trail since gm01) and
each game's binary digest. `tools/mkgames` builds every row the same way:
the game's source archive and its engine's (wolffe-lang/lair at the commit
the game's `lair.pin` names) by digest, the engine staged by the game's own
`tools/fetch-lair` and held to the engine's archive file by file, the
toolchain the engine pins (`.lair/tools/fetch-toolchain`), the binary by
the engine's `tools/build --release` linked **static glibc from the Ubuntu
24.04 baseline**, not musl. Each game's original source archive and its
engine's, licences and notices included, accompany the executable
(`~/Games/<game>/source.tar.gz` and `engine.source.tar.gz`). No network is
used by the running installer. Copy the staged payload into the maintenance
system's `/usr/share/pax-install`, the installer to `/bin/pax-install`, and
the four existing disk tools to `/bin` before booting it.

Use a stable maintenance/rescue source, preferably mounted read-only. The
installer copies the source to its own private `/tmp` directory, records a
sorted `lstat` manifest, preserves numeric modes/owners, hard-link
equivalence and symlink targets, and checks hashes and metadata again.
Detected source changes abort before target writes. This detects changes;
it is **not** a filesystem snapshot or protection against an actively
adversarial source. Reads may advance source atime on writable filesystems.
Timestamps written into ext2 have whole-second precision. Source paths and
link targets must be UTF-8; newline-containing paths and unsupported file
kinds are refused. A non-empty `lost+found` is refused, never discarded.

Contents of `/proc`, `/sys`, `/dev`, `/tmp` and the installer payload
`/usr/share/pax-install` are excluded, with their directories preserved.
The last exclusion prevents a “no games” answer from copying a hidden game
payload elsewhere on the target. What the running system writes while it
runs is left out whole, never copied and never in the target's manifest
(`runtime_state` in `user/install/snapshot.lu`): `/var/lib/dhcp` (the
kernel's DHCP lease), `/etc/resolv.conf` (written from that lease),
`/var/log/sudo.log`, and, because root's home is `/`, root's `/Trash` (what
`trash` put aside) and every top-level name that starts with a dot (the
shell's history, lope's store). The installed
system writes its own; the rest of `/var/lib` is copied. A later installation from that target
needs a supplied payload again. `--source DIR`, `--payload DIR` and
`--tool-dir DIR` support rescue layouts; a nonstandard payload directory
must be outside the source tree. Existing `~/Games` at the chosen home is
refused rather than overwritten or ambiguously retained.

### Inventory, plan and confirmation

Inside the PAX guest, `pax-install --inventory` reads `/sys/block`, the
actual block nodes, block ioctls and `/proc/self/mountinfo`. It compares
device numbers, not name prefixes, and reports unexported model/serial
fields as unknown. It rejects the running root's backing disk, mounted
members and read-only targets. Capacity, logical sector size, device
identity, disk sequence and partition topology are checked again directly
before writing, with an exclusive block-device claim against mounts.

Run `pax-install` for the guided flow. Numbered choices and `n`/`p` followed
by Enter work without cursor-control sequences; redirected input uses the
plain-text flow. EOF or `q` before writing cancels. Terminal dimensions
are sampled on each target page. The default is ext3. The ext2 and ext4
previews require `--ext2-preview` and `--ext4-preview` respectively; the
installer never asks for a file system or substitutes one if the target is
too small. A power cut while installing can leave the disk unusable; for
every profile, start again from the install medium. After the target, the
flow asks for a user name (uid/gid
1000, no password yet) and an explicit `y` or `n` for games, prints the
plan, then one summary naming the target by model, serial, size (decimal GB,
or TB from 1000.0 GB) and node with the root's notice (for example,
`The root file system is ext3 (default), journalled (data=ordered).`),
and asks for the word `yes`; anything else, `y`, `YES`, `q` or an empty line
included, cancels with nothing written. The guided flow never asks for the
plan's confirmation token; the install log keeps the plan's `confirmation`
line as its record of what was erased. Root's account
line and shell are unchanged; an existing uid/gid-1000 account is replaced
by the requested name, while other accounts are retained.

A scripted invocation must supply both decisions and the plan's exact token
(the non-interactive path the tests use):

```text
pax-install --dry-run --target vdb --user pax --games no
pax-install --install --target vdb --user pax --games no   --seed SEED_FROM_PLAN --confirm 'EXACT_CONFIRMATION_FROM_PLAN'
```

`--dry-run --ext4-preview` prints a v3 plan. The 512 MiB EFI partition
starts at 2 MiB; the root starts at byte 538968064 and needs at least
64 MiB. A final group too short for its metadata and a data block is
reported as unused. The token ends in ` ext4`. To install this profile,
pass `--ext4-preview` on both commands. `paxext2 --ext4-root` writes the
root with growable indirect directories and extent-mapped files. A separate
qualification run on an installed ext4 test disk must pass both BIOS and
UEFI: `python3 -I tests/mpx6-install.d/powercut.py WORK FIRMWARE IMAGE
--ext4 CHECKER`, with separate work directories, `bios` and `uefi` in turn
and the offline PAX `fsck.ext2` executable. It checks Linux and PAX
replay after a monitor cut and after dropping unflushed writes.

For ext2, both commands take `--ext2-preview`. The two older profiles' plans and
tokens differ: an ext3 plan is `PAX install plan v2`, names its journal on
its `format` line, and its token ends in ` ext3`; an ext2 plan, its text and
its token (`ERASE /dev/NAME IDENTITY BYTES SEED`) are byte for byte the ones
every earlier installer printed, so a script written for them keeps its
meaning with `--ext2-preview` on both lines. No token of one profile
confirms the other: an old two-line script that ran `--dry-run` without the
flag and `--install --ext2-preview` now stops `unconfirmed`, before writes.
After the root is written, its superblock is held to the plan (has_journal
and the journal in inode 8 for ext3, the exact extent feature set and journal
for ext4, no journal for ext2); a mismatch stops
the install at its `verify` phase.

The first command generates a fresh seed unless `--seed` is supplied.
The same seed and exact identity token are required by the second command;
there is no default yes, confirmation timeout or token reuse after a
changed target. `--dry-run` opens no target for writing. Use deterministic
seeds only when reproducibility is intended. Generated FAT/configuration
metadata uses epoch 1700000000; copied ext2 metadata comes from the source
manifest. New root PARTUUIDs derive from the recorded seed and that epoch.

The layout is a 1 MiB BIOS boot partition at byte 1048576, a 64 MiB FAT32
ESP at byte 2097152, and the root (ext3, or ext2) from byte 69206016.
For ext4 the ESP instead spans 512 MiB and the root begins at byte
538968064. Upgrades read the root offset from the checked GPT and
preserve the installed type. The plan accounts for GPT and alignment reservations. Unsupported sector sizes,
a root smaller than 8 MiB (64 MiB for ext3 and ext4), and boot assets that do not fit
the planned ESP are refused. An ext4 install names `PAX ext4`,
`rootfstype=ext4` and `/` as ext4. An ext3 install's limine.conf entry is `PAX ext3`
with `rootfstype=ext3` and its `/etc/fstab` names `/` ext3; an ext2
install's texts are the earlier installers', byte for byte. The root is capped at 17,592,186,040,320 bytes; any remaining
capacity is listed separately as `unused_bytes`, not hidden in GPT's
tail reservation. No rescue initramfs is added.

### A used disk (px86)

A target that held an older install is erased like a blank one, but the
formatters write only what they own, so the old disk's bytes survive
wherever PAX's layout leaves a byte unwritten. One place mattered at once:
an old first partition at sector 2048, the usual 1 MiB alignment, puts its
file system's first sectors exactly in PAX's BIOS boot partition, and
Limine's `bios-install` refuses a partition holding a recognised file
system (`error: The partition selected to install the BIOS boot code to
contains a recognised filesystem.`, then `Install failed, undoing work...`;
the CachyOS host's 860, 2026-10-31). Limine's `--force` is never passed: its other
checks stay live. So after the new table and before any formatter or
Limine writes, the installer zeroes four ranges itself, through the
target's own claimed descriptor, each a phase in the disk log and a line
of the plan (`wipes` in `plan.lu`, `zero_ranges` in `execute.lu`), each
fsynced and read back as zeros:

| phase | bytes | why |
|---|---|---|
| `zero-bios` | partition 3 whole, `[1048576, 2097152)` | Limine refuses an old file system there |
| `zero-esp` | partition 1's first and last MiB | a probe reads a signature at either end |
| `zero-root` | partition 2's first and last MiB | the same; an old partition that ran to the disk's end left its end-of-volume metadata here |
| `zero-gap` | `[17408, 65536)`, `[131072, 1048576)`, the sectors between the root's end and the backup table (and the last MiB before them when the ext2 bound leaves capacity unused) | an old ISO 9660 descriptor at byte 32768 made Limine take the disk for an isohybrid and try to convert its table; an old partition's last sector |

The log's `[65536, 131072)` and the primary and backup tables are never in
a range (`planner.lu` holds every size to that). What stays: the old bytes
inside the partitions, which no tool reads as PAX's (an old ext4's backup
superblocks inside the new root, an old FAT's clusters inside the new
ESP). Erasing those is a whole-disk wipe (at a SATA SSD's 500 MB/s, an
estimated half hour for 1 TB), which the installer does not do; the four
phases write 6,212,096 bytes on the 860's 1 TB. `tools/used-disk` lays
the tests' used disks down and is their oracle: after an install, `wipefs`
and `blkid -p` find the protective MBR and the two GPT headers on the whole
disk, `vfat` alone in partition 1, `ext2` alone in partition 2 and nothing
in partition 3.

### The install allow-list and the stick's log (px78)

The installer writes only to a disk named, by its model and serial, in an
allow-list: `/pax/install-targets` on the boot stick's ESP (found as the
one disk whose first partition holds `/boot/initramfs.cpio`), or the file
`--allow-list FILE` names. One line a disk, `model=<model> serial=<serial>`
(both as `/sys/block/<disk>/device/{model,serial}` read, trimmed; a virtio
disk's serial is `/sys/block/vdX/serial`); `#` starts a comment. A line
that is anything else refuses every disk and names the line; so does an
empty or missing list, and the inventory then says how to add one. Every
disk is listed with its identity and its layout (no partitions, PAX's
install layout, or how many partitions PAX did not write), and every disk
but a listed one is refused by name:

```text
/dev/sda bytes=4000787030016 sector=512 model=Samsung SSD 870 serial=S6PXNM0T700001
    1 partitions PAX did not write
    refused: not on the install allow-list: /dev/sda model=Samsung SSD 870 serial=S6PXNM0T700001
    (its allow-list line would be: model=Samsung SSD 870 serial=S6PXNM0T700001)
```

Four refusals come first and no list overrides them: the running root,
a mounted disk, a read-only disk, and a PAX live medium (the stick, or a
copy of it). A disk with no serial cannot be listed. The model and serial
both have to match: two disks of one model are told apart by the serial.
`pax-install --check` prints the inventory and writes nothing; it exits 0
when one disk may be a target.

With the stick present, the installer appends its transcript to
`/pax/logs/install-<n>.txt` on the stick's ESP (the next free `n`) by
`paxfat append`, after each step: the inventory, the refusals, the plan,
what was typed, every phase's verdict and, at the end, the SHA-256 of the
first MiB of each partition it wrote. A failed append stops the log, says
so once (`install log: stopped: …`), and never stops the install.

### Durable phases and verification

Every external exit, including exit 2, is checked. A phase becomes
`durable` only after target `fsync` completes. Failure reports the phase
and leaves the already-completed writes in place; there is no promise of
rollback or bootability after a partial install.

The persistent JSON-lines plan/result log occupies bytes **65536–131071**
in the displayed pre-partition reservation. The exact command is
`limine bios-install DEVICE 3`: stage 2 goes into the explicit BIOS boot
partition, not the log reservation. In the original measurements with Limine 12.9.1, independent
before/after dumps and actual PAX reads show changed-byte envelopes
`[0,423)` and `[1048576,1071464)`, identical for BIOS- and UEFI-origin
installs. The executor rejects any Limine write into the log reservation.
The tests reproduce Limine's bytes on Linux, write the log **last**, then
boot that disk alone under both firmwares. A new loader pin must pass those
rows again. Logs are evidence, never authority to resume a failed install;
inspect the actual on-disk state before deciding recovery.

The installer reads back GPT and every ESP boot file and checks the ext2
superblock. Independent host tests additionally require strict sgdisk and
fsck.fat output, clean e2fsck, exact file bytes and metadata, and persistence
of motd, home/root notes and lope entries over a real reboot. The game's
step is verified both ways, including bytes, mode 0755 and uid/gid 1000;
each game's `source.tar.gz` and `engine.source.tar.gz` are 0644 and owned
by the same user. That the games play on PAX's console, the same frames
as on Linux, is `tests/mpx6-games` (gm01, the next section).

`tests/mpx6-install` runs policy/UI/executor tests, compact installs and
fault rows in the PR tier. `--rows full` adds the complete installed tree
and both firmware sessions; the measured staged-input run on four assigned
host CPUs took 5m52s, so these rows are in `tier full`, not nightly-only.
`PAX_INSTALL_BIG_ROWS` (px84) adds a full-density install onto a sparse
500 GB target in `tier full` and onto 4 TB in `tier all`
(`tests/mpx6-install.d/big-run`; 232 s and 1,626 s under TCG on the CachyOS host),
each target then booted alone under BIOS and UEFI. One fault row gives
the installer a 4Kn target (virtio `logical_block_size=4096`): it is
refused as `sector_size` before any write, the target byte-identical.
Since px88 PAX serves `getrusage`, so the installer prints its own peak RSS
(RUSAGE_SELF through the copy's verification) and its formatter children's
(RUSAGE_CHILDREN): 5904 KiB and 28264 KiB on the unattended install row,
held by `tests/mpx6-install`'s I-peak to a number of KiB, never
`unavailable` and never QEMU's host RSS. Linux's same snapshot/copy
reference measured 11884 KiB peak RSS. The journalled formatter and
timer-driven cursor blink remain separate prerequisites.

`tests/mpx6-kasumi` (px78, `tier full`) runs the whole path on a QEMU
machine shaped like the CachyOS host: OVMF with a fresh variable store, no serial
port, the stick and the USB keyboard on one xHCI controller, an NVMe disk
with a foreign GPT standing in for CachyOS, and three SATA disks on the
AHCI controller (two of one model, told apart by serial; the target a
sparse 500 GB disk). It boots the stick, logs in through the keyboard,
writes a file, checks the list, installs through the guided flow (the
summary naming the target read off PAX's own screen cells, then `yes`;
px78b), powers off, boots the disk
with the stick removed (the disk first in QEMU's boot order, as the
firmware boot menu's choice; PAX writes no boot entry, and OVMF left to
boot 1's variable store with no order went to its UEFI shell), logs in at
the installed console login and reads the file back. The NVMe and the other SATA images are hashed over
their allocated extents before and after: identical, or the row fails.

### The staged upgrade's boot (px115)

`pax-upgrade arm` (README, "Upgrading over ssh") makes the archive's own entry Limine's default on the installed
EFI partition: the archive's kernel at `/pax-upgrade/pax`, the disk's own allow-list line at `/pax/install-targets`
as a module, and on the command line the installed `root=`, `pax.upgrade`, `pax.staged=<the archive's sha256>` and
`init=/bin/pax-upgrade`. The archive itself stays on the root partition (Limine reads FAT and ISO 9660 only, and
the EFI partition is reserved for boot files). Arming checks that the unique
root in `/etc/fstab` agrees with the partition and superblock before
moving the received archive. For this staged entry alone, older kernels
expect `rootfstype=ext2` for ext2 and ext3; the latter still opens its
journal. An extent root needs the explicit `rootfstype=ext4`. Under `pax.staged=` the kernel, once the disks are up and before `/` is chosen:

1. uses the same device and `rootfstype=` selection as an ordinary boot, mounts that volume and counts the attempt in `/var/lib/pax-upgrade/attempts`, a file of
   eight bytes the arm makes as `00000000`: the first `0` becomes `1`, in place, written through. Two `1`s already
   there: refused (`T`), and the third boot is the installed system's;
2. reads `/var/lib/pax-upgrade/staged/archive` into frames mapped as one range, holds its SHA-256 to the word's,
   and has the archive served as `/` (kernel/initramfs), the volume unmounted again;
3. then, as from the stick's upgrade entry, mounts the listed disk's root at `/mnt/target`. It must be the same
   device as the staged root, partition 2 labelled `pax-root` after the matching 64 MiB EFI partition for ext2 and
   ext3, or 512 MiB for ext4. It then runs the one
   command `init=` names: `pax-upgrade apply`, which runs `pax-install --upgrade --armed` with the arm record. Its
   end, under the staged word, is a reboot, never a halt.

A refusal says why on one line (`staged: …; / is the installed root (root=)`) and boots the installed root as
`root=` says, with its own run list (`init=` is ignored). Once the attempts file is found, the refusal also leaves
its letter in the file's last byte: `T` two attempts began, `M` no archive, `E` an empty one, `N` too little memory,
`P` its range could not be mapped, `R` a read failed, `D` its sha256 is not the word's, `A` no archive PAX reads.
The installed system's boot hook (`/etc/pax-boot.d/pax-upgrade`) sees its EFI partition still armed, puts the
configuration back, writes the reason to `/var/log/pax-upgrade.log`, and reboots into its own kernel when the letter
says the staged kernel is the one running. If the initial mount failed before the attempts file could be read, the
kernel prints the errno and adds `staged-mount-error NUMBER` to this boot's `/proc/pax-boot`. The installed hook
reports that errno instead of a manual menu choice. This requires the updated hook on the installed root as well as
an updated proposed kernel. `tests/mpx6-staged` holds the kernel's half (T1-T7), and
`tests/mpx6-install.d/ssh-upgrade.py` the whole path on an 860-shaped disk.

### The boot partition kept by pax-boot

On a root composed from packages, the kernel and Limine are packages like any other: the kernel at
`/usr/lib/pax/kernel/VERSION/pax`, Limine's `BOOTX64.EFI` and `limine-bios.sys` under `/usr/lib/limine/`, nothing
under `/boot`. The EFI partition is derived from them, and `pax-boot` (`/usr/lib/pax-boot/pax-boot`, built by
`tools/mkpaxboot`) is the one program that writes it after the installer. `pax-boot sync` brings the partition to the
root's committed kernel and Limine. Its order keeps every state in between bootable to the old default or the new
one:

0. it takes the target's update lock and proves which disk the root is on ("One lock for an installed system", below),
   before it reads anything it decides by. `--root DIR` means the system mounted at `DIR`, its root **and** its disk;
   `--disk` can only repeat that disk. On a root with the lock, package work that is unfinished or unsound refuses every
   write, `recovery-needed`;
1. it reads before it writes, and refuses by name with nothing written: a root with no kernel package
   (`no-kernel-package`: an image-installed root, which `pax-upgrade` keeps), two kernels (`kernels-ambiguous`), a
   package transaction in flight (`recovery-needed`), a `limine.conf` that is neither the installer's text nor the one
   `pax-boot` last wrote (`boot-config-modified`: an edited configuration is never merged), an armed staged upgrade
   (`image-upgrade-armed`), too little room (`esp-space: need B bytes, have F`);
2. it copies the new kernel to `/boot/pax-VERSION`, a name the current configuration does not use, and replaces
   `/EFI/BOOT/BOOTX64.EFI` when the root's differs, each read back by its SHA-256;
3. it records the new configuration's SHA-256 as pending in `/var/lib/pax-boot/state` on the root;
4. it replaces `/boot/limine/limine.conf` with `paxfat replace`, whose one directory-entry sector is the atomic step;
5. it removes each kernel file the new configuration no longer names, never the running kernel's (`paxfat
   remove`: the entry first, then its long-name slots, then its clusters, so a cut leaves lost clusters at worst);
6. it records the state without the pending mark, at the root's package generation.

The configuration names the default kernel (`PAX VERSION`) and the previous one (`PAX VERSION (previous kernel)`):
the last kernel the boot hook confirmed when that differs from the new default, else the old default. An installed
disk's first kernel keeps its name, `/boot/pax`. Each entry's command line is the installer's own, with
`pax.kernel=` and the first 16 hex digits of its kernel's SHA-256 added, so `/proc/cmdline` says which kernel runs;
a command line without the word comes from the installer's entry, whose kernel is `/boot/pax`. A cut at any point
leaves a configuration that names only whole files, and the next `sync` finishes the set; the boot hook
(`/etc/pax-boot.d/pax-boot`, `pax-boot boot`) runs one at every boot, then `pax-boot confirm` records the running
kernel as one that reached the hooks. Both are done in one hold of the lock. When something else holds it, the hook
refuses, says that this kernel is not confirmed, and the next boot does the work. `pax-boot status` shows the partition
against the root. Root's answer is checked, under the lock, and on a root that has it ends with `settled yes`, or
`settled no` and what is still under way; that is a fact about the files, not a permission. Anybody else is told that
the answer was not checked against a running update. Both say when updates are refused, and why. It names a BIOS stage
older than the root's Limine: `limine-bios.sys` and the stage in partition 3 change only by `sudo pax-boot
bios-install`, which says first that a power cut during it can leave a disk BIOS firmware cannot boot.
`tests/mpx6-install --only pax-boot` holds the program's rows on an installer-shaped disk image (PB0-PB20, a cut
before each of the sync's paxfat calls included), and its ci phase boots the synced disk's default and previous
entries under QEMU (PBK1, PBK2).

#### The package maintenance entry

An installed system on ext3 or ext4 has a second entry in its boot menu, `PAX package maintenance`. It starts the same kernel
on the same root with `pax.maintenance=pxg` on the command line, and init opens the maintenance prompt instead of starting the
system ("Package recovery at boot", below). The first entry still starts by itself after the same five seconds. To choose the
second, press Down and Enter while the menu is shown, on the keyboard or on a serial line: Limine shows the same menu on both.
The prompt asks for root's password and refuses when none is set. An ext2 system has no such entry, because the package client
changes a running system only on a journal.

```
/PAX package maintenance
    protocol: limine
    path: boot():/boot/pax
    cmdline: quiet root=PARTUUID=<the root's> rootfstype=ext3 rw pax.maintenance=pxg
```

The installer writes it, and an image upgrade adds it to a system that was installed before, after the client's recovery copy is on
the root. `pax-upgrade arm` and `pax-boot` know both menus, with the entry and without, and refuse any other text as edited. On a
root composed from packages `pax-boot` keeps the entry through every kernel change as long as the root has
`/usr/lib/pax-recovery/pxg`: after the kernels, before the rescue entry, on the confirmed kernel while another is on trial. While
a kernel is on trial the entry neither comes nor goes. The rows: MENU-text (`--only prepare`), P49 to P51 (`--only pax-upgrade`) and
PBM1 to PBM5 (`--only pax-boot`).

#### The rescue entry

When the root has the `pax-rescue` package, its one file `/usr/lib/pax-rescue/VERSION/pax-rescue.cpio` is copied to
`/boot/pax-rescue-VERSION.cpio` in step 2, under a new name as a kernel is, and the configuration ends with a third
entry:

```text
/PAX rescue VERSION
    protocol: limine
    path: boot():<the rescue kernel's file>
    module_path: boot():/boot/pax-rescue-VERSION.cpio
    cmdline: pax.rescue pax.kernel=<the rescue kernel's 16 hex digits>
```

Rescue has neither `root=` nor `pax.trial`. It runs from the archive in memory without mounting the installed
disk or consuming a trial attempt. On first installation it uses the installed kernel. Confirm that boot before
trying another kernel. During a trial, rescue uses the **last confirmed kernel and its existing archive**, even
if the new generation also contains a different archive. Before arming a trial with rescue, `sync` checks the
full digests of the previous kernel and archive on the EFI partition against its records. With no confirmed
pair or with damaged files, it refuses `rescue-unconfirmed` instead of pointing rescue at an untried kernel.

Rollback keeps the old pair. After a successful `confirm`, the next `sync` moves rescue to the confirmed
default and refreshes a changed archive. It writes a new archive under a new name before publishing the menu,
then removes the old archive. Two kernels and the archive must leave 8 MiB free or `sync` refuses `esp-space`.
This checks what the machine kept, not whether a different package set is compatible with both kernels.

`tools/mkrescue OUTDIR VERSION [INPUTS]` builds the archive: pelt as `/bin/sh`, the boreutils commands a repair
needs (`cat chmod cp env head ln ls mkdir mv rm rmdir sha256sum sleep stat sync tail wc`), `fsck.ext2`, `pxg`
(byte for byte `tools/mkpxg`'s build at `user/pxg.pin`, read when the archive is built), `paxfat`, `paxgpt` and
`pax-rescue`. Its `/etc/pax-run` starts the shell, whose `/etc/shrc` prints `pax-rescue banner`: the archive's
version, the disk in PAX's install layout and its root partition, what is mounted, and the way to repair:

```text
fsck.ext2 -f /dev/vda2           # report; -fy repairs
pax-rescue mount                 # the root read-write at /mnt/target
pxg rescue --root /mnt/target    # finish or undo a package transaction
pax-rescue umount
exit                             # halts the machine
```

`pax-rescue mount DEVICE` names the root when no disk, or more than one, is in the install layout. The rows:
PBR1-PBR6 among pax-boot's (the entry, its upgrades, the reserve, cuts before the paxfat calls, rollback and
refusal without a confirmed pair), PRT1-PRT2 and PRS1-PRS2 in `tests/mpx6-install.d/pax-rescue.py` (the archive's tools, its `pxg` the pin's,
the banner and the refusals), and PBRK1-PBRK2 in the boot rows (the entry booted on each firmware, then `pax-rescue
mount`, a file of the root read back, `umount` and `pxg version` typed on the serial port).

`tests/mpx6-install --only kernel-rescue --firmware both --inputs DIR --work DIR2` checks a package trial
on a disposable ordered ext3 target. Give it a new work directory. The input directory holds:

- `kernel/kmain_console.elf` and `test-kernel/kmain_console.elf` (the normal and test-word builds), `limine/`
  from `tools/fetch-limine`, and `bin/` with static `pxg` at the image pin, `pax-boot`, `pax-rescue`, `paxfat`,
  `paxgpt` and `paxext2`;
- `fixtures/1/` and `fixtures/2/`, signed test repositories with the same test root, valid at
  `2026-11-09T00:00:00Z`. Each offers `pax-kernel` for x86_64 in slot `default`: respectively `1-1` and `2-1`,
  each owning its corresponding ELF under `usr/lib/pax/kernel/VERSION/pax`. Supply only public fixture data.

The guest runs the real `pxg` on a **non-running target**. `K-COMMIT` checks both generations and the trial,
`K-ARCHIVE` checks the scripted test archive's `pax-rescue` banner, mounts and `pxg version`, and `K-RESCUE-A`
checks the selected kernel against the full digest printed at boot. This is not the production rescue shell,
a live-root upgrade or recovery of a composed system after a crash.

#### The counted trial

A new kernel boots on trial until it proves itself. When a `sync` makes a new kernel the default, its entry's
command line gets `pax.trial=3` (the previous kernel's never does), the state records the kernel as on trial and
`/var/lib/pax-boot/attempts` holds eight `0` bytes; the sync's summary says `(trial)`. The boot hook's `confirm`, run
by a boot of that kernel, ends the trial: one `paxfat replace` writes the configuration without the word, the attempts
file goes, and the state records the kernel as confirmed.

Under `pax.trial=3` the kernel counts each boot twice over:

- at its entry, in two CMOS bytes just below the stage marks' eight: 0x76 holds the count in its low four bits and
  their complement in its high four, 0x77 the low byte of the entry's `pax.kernel=` word, so a new kernel starts its
  own count. They follow the marks' rules: written only when the eight are PAX's this boot, claimed only when both
  read zero, kept only while their check holds, never another's, never under `pax.nomarks`. A boot without the word
  writes them only to clear a count past the bound (the person chose another entry), and the rollback's boot clears
  them too, so a stale count never stops a later kernel whose word ends in the same byte. The eight keep their layout
  and version 1, so a kernel from before the trial holds them as it always has and never touches the two. On QEMU
  both bytes read zero on a cold start (px118's M1); on a real board the CMOS bytes past the PC/AT's are the
  firmware vendor's to define, so before the trial is used on a machine read them there first (`pax.nomarks
  pax.cmosdump`), and turn the marks off with `pax.nomarks` if the firmware uses them;
- once the root is mounted read-write, in the attempts file: the next `0` becomes `1` in place and is written through
  (the staged upgrade's way of counting, a second file).

From the first count on, a fault that would halt the kernel (a panic, a trap, a processor exception, a stack
overflow) restarts the machine instead, through the reset control register at port 0xCF9 and then a triple fault, so
the next attempt comes without a person. The kernel's own end, and a halt or power-off a program asks for, still
halt. The third attempt does not run `/etc/pax-run`: its one program is
`/usr/lib/pax-boot/pax-boot rollback`, which makes the previous kernel the default again (the only kernel entry,
without the word), records the failed kernel, appends why to `/var/log/pax-boot.log` and removes the attempts file;
when it ends with status 0 the kernel restarts into the previous kernel. The next `sync` refuses the failed kernel by
name (`trial-failed`) until the root's kernel package changes. A kernel that fails before its root is readable never
reaches that program; the CMOS count bounds it instead: past three boots the kernel stops at its first screen line
with

```text
trial: this kernel began 4 boots under pax.trial=3 (CMOS) and none reached the boot hooks; halt: choose its "(previous kernel)" entry in the boot menu
```

and the person picks that entry in Limine's menu. When CMOS could not count (another's bytes, or `pax.nomarks`) the
attempts file gives the same halt past three. `pax-boot status` names the kernel on trial and the attempts begun,
and a kernel that was rolled back; `/proc/pax-boot` gains a `trial` line under the word. The rows: BT5 among
pax-boot's (the word, `confirm`, `rollback`, `status`), and the trial rows on each firmware
(`tests/mpx6-install --only pax-boot-trial`): BT1 (a test kernel that panics as it starts its first program comes
back on the previous kernel within three attempts), BT2 (a good kernel is counted once and confirmed), BT3 (a test
kernel that panics before its disk halts on the line above at its fourth boot, and the previous entry then boots),
BT4 (a boot without the word keeps the marks' layout) and BT6 (a kernel from before the trial leaves the two bytes as
they were).

#### Reading the boot state record

`/var/lib/pax-boot/state` is a read-only interface for programs that need the
outcome of a kernel trial. Only `pax-boot` writes it. A missing file gives no
trial information. The first line is exactly `pax-boot-state 1`; readers
must not interpret a different version or a malformed record as version 1.
A change to the layout or meaning of these lines requires a new version.

The writer emits these lines in order, separated by LF and ending with LF.
`SHA256` means a full digest in 64 lowercase hexadecimal digits. `PATH` is
an absolute path within the EFI system partition, not within the root filesystem.

| Line | Meaning |
| --- | --- |
| `pax-boot-state 1` | Format and version. |
| `generation N` | The package generation recorded by the last completed sync, or `-` if none was recorded. A rollback or confirmation need not advance it. |
| `default VERSION SHA256 PATH` | The recorded default kernel. |
| `previous VERSION SHA256 PATH` | The recorded previous kernel, or `- - -`. |
| `rescue VERSION SHA256 PATH` | The recorded rescue archive, or `- - -`. |
| `confirmed SHA256` | The last kernel the boot hook confirmed (or an explicit `pax-boot confirm` recorded), or `-`. |
| `trial SHA256` | The kernel on trial, or `-`. |
| `failed SHA256` | The most recent kernel rolled back, or `-`. Later syncs can retain this history. |
| `efi SHA256` | The recorded `BOOTX64.EFI` digest. |
| `bios SHA256` | The recorded `limine-bios.sys` digest, or `absent` if `pax-boot` could not read it from the partition. |
| `conf SHA256` | The last completed menu's digest. |
| `pending SHA256` | The proposed menu's digest during a switch, or `-`. The proposed menu may already be on disk. |
| `cmdline WORDS` | The base kernel command line, without `pax.kernel=` or `pax.trial=3`. |

An interrupted first publication can leave `default - - -` and unset digests
(`-` in `bios` or `conf`). For a completed rollback, `trial` and
`pending` are `-`, `failed` names the rejected kernel, `default` names the
restored kernel, and `/var/lib/pax-boot/attempts` has been removed. Normal
rollback does not change `confirmed`. Its digest equals the restored default
if that kernel was previously confirmed; a trial without a rescue entry can
have an unconfirmed fallback. A consumer that needs a confirmed fallback
must check that equality separately. The record is not proof of which kernel
is running or that the rollback is new to the reader.

#### If rollback loses power

The boot menu and the root filesystem have separate writes. Before replacing the menu, `pax-boot` records
its intended digest as pending. If power fails **after** the previous kernel becomes the default, the next
`pax-boot boot` or `pax-boot sync` can finish that rollback without replacing the menu again. It checks the
recorded package generation, root PARTUUID, original trial, complete proposed menu and retained boot files.
The failed package remains on the root until a package transaction changes it, and `sync` refuses to make
its kernel the default again. If only rollback cleanup was interrupted, sync finishes the log and removes the
spent counter without repeating the log entry. The failed kernel file is no longer named in the menu, but can
still be on the EFI partition. A later sync can write to the partition to remove that file, even after the root's
package generation returns to the running kernel.

An incomplete or inconsistent record is not permission to start a new trial. `rollback-not-published` means
the old trial menu still stands. `rollback-unverified` names a mismatch or missing evidence. An edited menu
can also give `boot-config-modified`. In those cases leave the files in place, choose the previous or rescue
entry at the console and check the disk and package generation before proceeding. `confirmation-pending`
means confirmation was interrupted, not that the candidate failed. Do not force the receipt from the
previous kernel. Plain `sync` and a separate root cannot finish a pending confirmation.

If the menu already lost its trial word, boot the candidate normally. On reaching the boot hook again,
`pax-boot boot` compares the entire loaded kernel digest with the recorded candidate, the root file and
the ESP file. `/proc/pax-boot` reports `kernel-sha256` followed by the 64 lower-case hex digits measured
at startup, or `none` if unavailable. A short `pax.kernel=` word alone cannot establish which image ran.
The hook checks the previous image, rescue archive, loaders, root partition, package generation and both
menu digests before completing the receipt. It does not write the ESP again. It also finishes removal of
the spent attempt count after a later cut. A subsequent ordinary sync can refresh rescue. An old kernel,
missing measurement or inconsistent evidence leaves the transition for investigation.

`tests/mpx6-install --only confirm-replay --firmware both --inputs DIR --work DIR2` boots the signed
candidate without a fault, then reboots copies cut immediately after menu publication and at the first
durable confirmed receipt. It also boots the previous image with the candidate's command line. The disk
uses a scripted boot hook, not a live upgrade or proof of service readiness.

`tests/mpx6-install --only rollback-replay --firmware both --inputs DIR --work DIR2` uses the signed
`kernel-rescue` inputs above. It deliberately faults the test kernel as it starts its first program and
boots a copy after each nonempty group of writes made durable by a flush or forced write. An independent
journal replay checks another copy. The test distinguishes returning to the confirmed kernel from the
fourth-count halt **before** the menu switch. It does not simulate torn sectors or prove that physical
hardware honors flushes.

The default installer job runs the host replay, refusal and transition checks on every selected tier.
On `tier all` with KVM, the staged-boot job also runs the signed kernel, confirmation and rollback tests on BIOS and
UEFI, including the entire durable-prefix sweep. It makes throwaway test keys in a network-disabled,
unprivileged container, keeping signing material on a private memory filesystem. The TCG-only run does
not exercise the signed firmware gate. A missing firmware, missing row, skipped row or failed command in
a selected gate is an error.

## What a boot leaves behind (px118)

A boot that goes black should still say how far it got (`notes/px118-boot-diagnosis.md`). Since px118:

- **Limine** shows its menu for five seconds on the stick (`boot/limine-usb.conf`) and the installed disk
  (`user/install/prepare.lu`'s `config_text`), with `verbose: yes` and `serial: yes` (Limine's `CONFIG.md`,
  v12.11.2), so a black screen before the menu is told from one after it. The ISO's and the tests' configurations
  are unchanged.
- **Two beeps** from the console kernel (kmain_console, kernel/speaker's `boot_tone`): high (count 1140) at the
  entry, before any use of the framebuffer; low (count 2280) when the console has drawn its first line. Each is
  210 edges of the 8254's channel 2 as port 0x61 bit 5 reads them back, so the wait is the tone.
- **A refused screen** (kernel/fb's `judge`, at the entry, from the framebuffer's description alone: none handed,
  or not 32-bit RGB 8:8:8): three pips right after the high beep, a rest of about 150 ms then counts 1808, 1356 and
  1808 (659.9, 879.9, 659.9 Hz) for about 80 ms each with 80 ms rests (kernel/speaker's `boot_rest` times a rest
  by the same edges with the speaker's data bit off), and the low beep never; the POST codes from then on carry `E`
  as their low digit (`0x1E`, `0x3E` … `0x8E`); bit 7 of the last stage's CMOS byte (and its copy in memory) marks
  it for the next boot. `pax.nobeep` silences every beep.
- **Stage marks** (kernel/bootmark): `entered`, `drawn` (the early screen's first line), `memory` (PAX's page
  tables live), `framebuffer` (mapped by PAX), `devices`, `root`, `init` (the first program), `end`. Each goes to
  port 0x80 (two equal hex digits, `0x11` to `0x88`), to CMOS bytes 0x78–0x7f (claimed only when all eight read
  zero, kept while they hold PAX's own record `P` `X`, boot number, last stage, stage set, version 1 and a checksum;
  another's bytes are never written; the RTC registers, the PC/AT configuration and checksum bytes 0x0E–0x3F and the
  FADT's century byte never; `pax.nomarks` off), and to the memory area below. Under a counted trial's
  `pax.trial=3` alone, two more bytes below them, 0x76-0x77, hold the trial's count ("The counted trial").
- **The boot's console in memory** (kernel/bootlog): 128 KiB at physical 64 MiB, two 64 KiB slots, when Limine's
  map lists the range as usable (kernel/frames withholds it): every console byte from the entry to the first
  program, a check word and a running sum, flushed at each line's end; the previous boot's slot is never written.
- **Read back** by the next boot: one console line before the first program (`marks: boot N; the previous boot, P,
  stopped at STAGE (CMOS); CMOS 0x78-0x7f held; log M bytes kept; framebuffer WxH BPP bpp pitch P rgb R:RS G:GS B:BS
  at 0xPHYSICAL, drawn`, or `…, refused: WHY`, or `framebuffer none, refused: no framebuffer`; the previous boot's
  part adds `, its screen refused` when it ran blind), `/proc/pax-boot` (0444: `boot`, `stage`, `cmos`, `found`,
  `previous`, `from`, `stages`, `log`, `framebuffer`, `screen`, `prevscreen`) and `/proc/pax-bootlog` (0400: the
  previous boot's kept console, only when intact by its sums). The first program (`/bin/login` as pid 1; the live login script) runs
  `pax-boot-status record`, which appends to `/var/log/boot.log` (0600, rotated past 256 KiB to `.1` … `.4`) and
  `/var/log/boot.summary` (0644, its last 100 lines kept once past 200); `pax-boot-status` lists the last ten boots.
- Test-only words: `pax.bootstop=STAGE` (halt just after the stage is recorded), `pax.cmosfill=XX`, `pax.logflip`,
  `pax.cmosdump`. `tests/mpx6-bootlog` holds every row, BIOS and UEFI.

### Reading the board's two digits when the screen stays black

Use these hexadecimal numbers **only after selecting a boot entry**. Before that the firmware uses the same
port for its own purposes. PAX first writes `90`. A board still showing the firmware's `AD` (Ready To Boot on
some boards) has not shown PAX starting. Record the last visible line, the digits and how long they stayed there.
A code says which step started, not why it stopped. On older images `11` covered everything up to `22`.

| Code | If the board stops here | Code | If the board stops here |
|---|---|---|---|
| `90` | Kernel entry, version check and stack setup | `9F` | Boot protocol revision rejected |
| `91` | Read the starting time | `92` | Ask other processors to park |
| `93` | Check the beep option and sound the first beep if enabled | `94` | Find and check the in-memory boot log |
| `95` | Set up boot records and check CMOS policy | `96` | Check for a requested test stop |
| `11` | Record kernel entry | `12` | Check for an upgrade trial |
| `13` | Inspect the screen description | `1E` | Screen refused; later stages end in E |
| `14` | Check diagnostic mode | `15` | Set up the boot processor's tables and local state |
| `16` | Install fault handlers | `17` | Enable machine-check reporting |
| `18` | Check screen geometry and prepare the console | `26` | Check the loader's screen mapping, including row padding |
| `27` | Defer drawing until PAX maps the screen | `19` | Clear the screen through the loader's mapping |
| `1A` | Read a sample of screen memory | `1B` | Write it back, then time further reads and writes |
| `1C` | Prepare text cells | `1D` | Replay text kept before the screen was ready |
| `1F` | Draw the cursor | `20` | Set up and test the serial port |
| `21` | Test serial loopback | `28` | Return the serial port to normal |
| `23` | Send the first line to the screen, log and serial port | `24` | Check the disk safety option; no PCI scan yet |
| `25` | Check whether the screen is on | `22` | First line drawn; the display may still not show it |

If a screen page is missing, read-only or mapped to the wrong physical address, the console keeps the text and
waits for PAX to map the screen itself. In that case `27` replaces the early drawing steps, `22` is absent and
`44` means the screen finally attached. This differs from a refused screen (`1E`).

`C0`–`DF` mean a processor exception. Subtract `C0` to get the vector: `CE` is a page fault, `CD` general
protection, `C6` an invalid instruction, `C8` a double fault and `D2` a machine check. `C2` and `C3` can return
to the interrupted step. `E0` is a language trap and `E1` an explicit kernel panic. The number goes out before
the report, which may have nowhere visible to go. Until a fault handler is installed, an exception may reset the
machine instead. The extra codes are port-only: they do not change the recorded stages, CMOS, beeps or log.

The kernel log puts `memory tail: base 0x… length 0x… type N` after the memory-map count. Type `7` means a
framebuffer. Compare the base with the physical address on the `marks:` line or in `/proc/pax-boot`. A match
means this was the last region in the **final** map. It cannot tell you whether a different boot left that region
out of the loader's earlier page tables.

## Checking a volume from rescue

`tools/mkfsck OUTDIR` builds `OUTDIR/fsck.ext2` from `user/fsck`, using
this repository's compiler and standard-library pins. It is a static Linux
executable; the same binary runs on Linux and PAX.

```text
fsck.ext2 [-n|-p|-y] [-f] DEVICE
```

The default is report-only (`-n`). `-p` plans automatic count/bitmap and
reference repairs; an operation needing a choice remains uncorrected.
`-y` also clones duplicate data blocks and reconnects disconnected files
and directories, creating `lost+found` when needed. All five passes run;
`-f` is accepted. Exit status is 0 for no remaining error, 1 for completed
repairs, 4 for uncorrected damage or an unsupported journal, 8 for an
operational failure or unsupported filesystem geometry/features, and 16
for bad arguments. Status 2 is not needed: mounted-volume repair is refused. As observed with e2fsck 1.47.0, `-n`
reports a primary superblock count disagreement without setting status 4
when no other inconsistency is found. Report-only mode never replays a
journal or writes the image.

**Use an unmounted volume.** Repair opens a block device with `O_EXCL`
without `O_CREAT`, retains that descriptor for the whole check, and takes
an advisory lock. A mounted PAX root is refused. A regular image file must
also be offline; an advisory lock does not exclude an unrelated program
that ignores it. There is no force-mounted option.

The checker reads 1, 2 and 4 KiB legacy block maps, including indirect
blocks. Supported ext3 journals are v1/v2 headers with 32-bit tags and
optional revocations, without checksums. Committed transactions are
validated before replay; revoked blocks, escapes, wrapped logs and torn
commits follow the existing journal corpus. Home blocks are flushed before
the log is emptied, then `needs_recovery` is cleared. Other repairs are
staged until every pass finishes, the superblock made dirty first, and
`clean` written only after metadata is flushed. This is not a transaction
for an arbitrary power cut during repair; keep a copy of important images.

Bounds and refusals are explicit. Every block count ext2 and ext3 can name
(up to 2^32 - 1) is checked: ownership is one bit a block, and an inode's
state three bytes only in the groups that hold an inode with a mode. Inode
tables and bitmaps are read a group at a time: every table once, and again
only for those groups. Only directories keep their block lists. That is
about 32 MiB for a 1 TB root (61 million inodes, about 100 groups in use),
and about 523 MiB at 16 TiB less a block with one populated group. A volume of more
than 1,073,741,824 inodes or 1,048,576 groups returns 8 with `volume exceeds
checker capacity`, before allocation, replay or writes. These are checker
limits, not ext2 format limits. Journals of up to 1 GiB (262,144 blocks of
4 KiB) are read; a larger one is refused by name. When mapping a block-based journal,
the checker reads each indirect block once (257 for a contiguous 1 GiB
journal with 4 KiB blocks). Boot does not run this checker.

`tests/mpx6-fsck --only capacity` checks memory and bytes read on Linux.
Set `PAX_FSCK_LOCAL_BIG=1` to include the 16 TiB image at formatter density,
the two 1 TB roots and repair boots under KVM. Use a filesystem that
supports sparse files and leave room for the original and repaired images.
External journals, journal checksum/64-bit features,
external attribute blocks, indexed-directory validation, a nonempty
orphan chain, cyclic/shared indirect blocks, and ambiguous malformed
directory records are not repaired. A refusal is not a clean verdict.
Lost writes absent from both the filesystem and journal cannot be restored.

The normal disk still boots without an initramfs. The rescue fixture in
`tests/mpx6-fsck` explicitly supplies a separate archive containing
`/bin/fsck.ext2` and `/etc/pax-run` with:

```text
/bin/fsck.ext2 -fy /dev/vda2
```

Its Limine entry loads that archive and uses `root=/dev/vda9`, a missing
root, so PAX stays on the in-memory archive and leaves `/dev/vda2`
unmounted. The unattended test selects this entry after a real power cut,
checks the repaired superblock before mounting it, then selects the normal
root entry and verifies persistence across reboot. Both BIOS and UEFI are
covered. This does not add a rescue menu to existing disks or alter any
installed playground image. On a root composed from packages, pax-boot's
rescue entry ("The rescue entry", above) is that menu.

## The kernel's assembler (as02b)

Every kernel has eighteen assembly objects per tier: the seventeen sources
`kernel/wolf.pkg` lists under `asm` (`boot/io.S` … `boot/unix.S`,
`boot/triage.S` since px77d, `user/programs.S`), which wolf assembles for the
kernel's target, and `boot/start.S`, which `tools/build-kernel` assembles
itself for the link. By default nothing names the assembler: wolf's legacy
driver runs `clang --target=x86_64-unknown-none-elf -c` for the seventeen and
`build-kernel` runs `cc -c` for the entry. **`WOLF_AS`** is one explicit
choice for all eighteen (R-as02-2 A, one variable rather than a PAX-only one): wolf-lang
#957 (as02a) made it wolf's own (`wolf build --assembler PATH` over
`WOLF_AS` over the legacy driver, a selected assembler's failure final), and
`build-kernel` resolves it once to an absolute path, hands it to wolf as
`--assembler PATH`, and assembles `boot/start.S` with it the way wolf calls
it, `PATH --64 -o start.o boot/start.S`. A selected assembler that exits
nonzero, writes nothing, or writes something that is not an ELF64 x86-64
relocatable object fails the build naming it; nothing is retried through cc
or clang. A `WOLF_AS` that names no executable file is refused before wolf
runs. Unset or empty, every command `build-kernel` runs is the one it ran
before (`tests/kernel-as` holds the traced calls of both tiers to trunk's).

The pinned compiler is wolf 0.2.48, which has the seam (every release
since 0.2.36 does). A wolf without it (0.2.35 and older) answers
`--assembler` as an unknown flag, and `build-kernel` then says the wolf has
no assembler seam, so a kernel half through the choice and half through
clang is never built: `tests/kernel-as` keeps that refusal as a row with
0.2.35 by digest (`tests/kernel-as.d/noseam.pin`). Through the seam, GNU as
and clef (the static package, `tools/mkclef`) give the same kernel, byte for
byte, on both tiers (notes/as02b-the-image-seam.md measured this with
wolf-lang `9f2cff44` built from source, before a release carried #957).

What this does not mean: clef assembling the kernel's `.S` files does not
take the C toolchain out of the kernel's build or off the image. The link is
still `ld.lld` (Ubuntu's lld 18.1.3 in CI, the dev image's 18.1.8, the same
bytes: px80), the release tier's code generation is still wolf's `clang -x
ir` through LLVM, and a hosted wolf program still links through `cc`. The
linker's own package is ligature's milestone (ld02), not this one.

## One kernel, linked many ways

Any change to the kernel moves most of its functions to other addresses, and
that alone can make it several percent faster or slower. Three links of one
kernel, the same instructions in each, once differed by 5% on a load of
signals. So one build of each of two kernels does not say which is faster,
however often they are timed.

`tools/build-kernel --link-seed N` links the wolf objects in an order drawn
from N, with unused gaps between them (`tools/link-seed.py`). Seed 0, the
default, is the kernel as it is always built. `--relink OBJDIR` links the
objects of an earlier build again without compiling, in seconds:

    tools/build-kernel --release --src kernel/kmain_console.lu build/a
    tools/build-kernel --release --src kernel/kmain_console.lu --relink build/a --link-seed 1 build/a-1

`OUTDIR/NAME.link` records the seed, the commit, the order, the gaps and the
ELF's SHA-256. The kernel does not say its seed.

To compare two kernels, link each with the same number of seeds, eight say,
time every link once or twice in a mixed order, and compare the two groups of
links. Compare drawn links with drawn links only, never with the kernel of
seed 0: the gaps cost something in themselves (#1128).

What it does not do: only whole objects move, eight in a release kernel, one
for each module in a native one. The gaps move data as well as code, so two
links that differ do not say which of the two did it. `tests/mpx6-smp`'s
LINK-SEED rows hold all this, and boot two such kernels.

## The console's font and the wolf games (gm01)

PAX's screen draws Spleen 8x16 (`font/`, vendored unmodified) and,
since gm01, the code points above U+00FF that `font/extent.txt` names:
all 256 braille patterns and all 32 block elements (generated by
`tools/mkfont` from the code points' definitions and held to Spleen's
own glyphs bit for bit), the box drawing and symbols the wolf games use
from Spleen, and two glyphs Spleen lacks drawn for PAX
(`font/pax-extra.bdf`). `boot/font.S` holds 551 glyphs and a code-point
map (`pax_font_ranges`); any other code point is still drawn `?`. Every
code point the three games' rich tiers draw (`font/games-glyphs.txt`,
273 at the pinned commits) is one cell, its own glyph.

The games run unmodified on the console as the user the installer makes:

```sh
~/Games/pack/pack --tier rich
~/Games/cub/cub --tier rich
~/Games/trail/trail --tier rich
```

`--tier rich` is the games' own flag. A bare start picks the plain tier on
PAX, because the games' engine reads `TERM=linux` (what PAX's console
says, and is) as a terminal whose font lacks the rich glyphs (R-gm01-4);
that rule is the engine's to change, not PAX's. The keys the runs type
reach the games through the PS/2 driver, as each game's `--record` file
names them: the arrows, Shift+arrows (pack's parry, cub's sneak: `ESC [ 1
; 2 A`–`D`), Space, Enter and `q`.
`tests/mpx6-games` holds each game's title and one replayed scene to the
same binary's frame on Linux cell for cell, under BIOS and UEFI.

cub asks the terminal for the kitty keyboard protocol (`CSI ? u`, at most
150 ms) when it opens its screen. PAX's console does not answer that
query, so cub sets no keyboard flags and reads held keys as a terminal
without key-up sends them, as pack and trail always do (they ask
nothing). At each start that is not a replay cub writes its score as WAV
files under `~/.cub/sound/` (25 parts, about 88 MB at the pinned commit),
then looks for a player; PAX has none, so cub says
`sound: silent: player_missing: paplay` once and runs silent. cub also
keeps its saves list and saves under `~/.cub/`.



## An image upgrade and the client

`/bin/pxg` and its recovery copy change together or not at all. The client can replace itself, so the upgrade goes by the
client's own record, `/var/lib/paxage/client`, and not by the installed manifest. It decides before its first write:

| The installed system | The upgrade |
|---|---|
| no record | writes both copies from the image |
| no record, and the installed manifest names a newer client than the image's | changes neither |
| no record, and a copy that no image shipped | the same, and keeps that file beside it as `PATH.pax-old` |
| a record, and the image's client is newer | writes both copies at once |
| a record, and the image's client is the same or older | changes neither |
| a record that the image's client, by its SHA-256 or its release, failed its trial on this system | changes neither, and says how to try it again |
| a client on trial | is refused: start the installed system once, then upgrade |
| package work that was not finished (`/var/lib/paxage/transactions`) | is refused in the same way |
| a copy that cannot be read | is refused, and names it |
| the record of a later client, or one that cannot be read | changes neither |

A line that begins with `client:` says which it was, on the screen and in both logs. The image's own client says whether it
is newer (`pxg compare`). A client that an image brings has no trial. An upgrade sent over the network is held to more before
it starts: `pax-upgrade arm` also refuses a record that cannot be read. Neither copy ever gets a `.pax-new`, and the new
manifest records what the image ships.

The client writes its record when it first replaces itself, not at a start. So a system whose packages were never used has
none, and neither has one that only installed packages. A record that is there is brought up to date by the next start.

The line `client RELEASE SHA256` of `/etc/pax-install/manifest` names the client that an image put on the system. An upgrade
that keeps a newer client keeps the line too. A manifest without it was written before any image had it, so its client is
older. An installer from before this line finds the manifest unreadable and refuses the upgrade before it writes anything:
an older image than that cannot upgrade such a system.

A name that is taken is never written over. When `/bin/pxg.pax-old` holds the same bytes, it is the kept copy; otherwise the
next is `/bin/pxg.pax-old.2`, and so on. A kept file loses its set-ID bits. With a record, a changed `/bin/pxg` is not kept,
because the next start would put it back too; a changed recovery copy is.

Both copies, and a file that is kept, change with everything else the upgrade writes: they are prepared beside the old ones
and switched after the upgrade has decided. A power cut leaves both old, or a machine that finishes the upgrade before it
runs anything. The upgrade never writes under `/var/lib/paxage`.

`tests/mpx6-install.d/client-pair.py` checks the table on directories; `pair-upgrade.py` there checks it on machines.

## One lock for an installed system

Two programs change an installed PAX: the system updater (`pax-boot`, `pax-upgrade`, `pax-install --upgrade`) and the
package tool. Each has a lock of its own, which the other does not know. `user/targetlock` is the code for one lock
they can share. `pax-boot` takes it. The image updater, the installer and the package tool do not yet, and it does not allow package
installs on a running system.

A root that takes part holds:

| Path | What it is |
|---|---|
| `/var/lib/pax-update/` | a directory, 0700, root's |
| `/var/lib/pax-update/lock` | the lock file: 0600, root's, one link, always empty |
| `/var/lib/pax-update/target` | the marker: 0600, root's, one link, 64 bytes |
| `/etc/pax-install/target-lock` | the witness: the marker again, 0644, so that a lost lock is noticed |

The marker is two lines, each ending in a newline, with nothing before or after them. The UUID is the unique GUID of
the root's own partition, in lowercase:

```text
pax-target-lock 1
partuuid 01234567-89ab-cdef-0123-456789abcdef
```

`1` is the version of these rules. A program that meets another version refuses. Nothing changes, replaces or
recreates these files once they are there. The lock file's contents never say who holds it; the kernel does
(`flock(2)`).

**States.** A root with none of these names is *absent*: an older installation. With the lock, its marker and the
witness all sound it is *complete*; with only the witness missing it is *lock-only*, and still has a lock to take.
Names left by an interrupted setup (`pax-update.new`, `target-lock.new`) and no lock make it *incomplete*. Everything
else is *malformed* and is refused: a wrong owner, mode, type, size or link count, a link, an unknown text, one name
without another. So is a root whose package tool recorded that it was initialized
(`/etc/pax-install/package-state`) but whose lock is gone. A path that cannot be looked at is *unreadable*, never
absent.

**Taking it.** The lock is tried once and never waited for: exclusive for a program that writes, shared for one that
reads. Files are opened relative to held directories, no link is followed, and a FIFO cannot make the program wait.
After the lock is held, everything is looked at again and must be exactly as it was. Exit status 7 means that another
program holds the lock, and nothing else does; every other refusal is 1, with its own word. On a root mounted beside
the running one, the root directory itself is locked first, in the same kind. On the running root it is not, because
any user could then stop every update by locking `/`.

**The disk.** A lock is worth nothing if the program then writes another disk. Under the lock, the disk is found from
the held root itself:

1. the root's device number has exactly one line in `/proc/self/mountinfo`, for the root of an ext2, ext3 or ext4
   volume, and the held directory **is** that mount point: the same device and inode. A directory inside the volume has
   the same device number and is refused. The kernel writes that table into one page and cuts it there without saying
   so, so a table of exactly 4,096 bytes is refused;
2. `/sys` gives the partition, its disk, and their sizes in sectors. It must be the disk's second partition;
3. both copies of the disk's partition table are read and must be sound and agree. The second partition must be where
   `/sys` says, right behind an EFI partition that starts at sector 4096;
4. that partition's GUID must be the marker's. A copied tree brings a marker that names another partition.

The second copy of the table is looked for where the first says it is, so a disk that was enlarged afterwards is still
proven. A disk with one damaged copy is refused, and the bad copy is named, although the kernel can boot from it. With
the first copy's header damaged, that copy alone is named, because nothing says where the other one is.
Two disks that are exact copies of each other cannot be told apart by any of this; do not attach both.

**What a program may do then.** With the lock held and the disk proven, `pax-boot` reads the package tool's state. It
goes on when packages were never set up here, or when their state is sound and nothing is unfinished; anything else is
`recovery-needed`. If `/etc/pax-install/package-state` alone is damaged, the machine still boots, and updates stay
refused until it is repaired. If the state is gone but that record, its temporary name, a cached package or a packaged
kernel is there, the state was lost. A tool that writes gets the lock as descriptor 8 and so holds it for as long as it
runs, also when `pax-boot` was killed: the next program is refused until that write has ended.

On a root without the lock, such a tool gets what `pax-boot` does hold there. On a mounted root that is the root
directory's lock, which every program takes first. On the running root nobody locks the directory, so it is `pax-boot`'s
own lock, `/var/lib/pax-boot/lock`: that keeps out another `pax-boot`, and no other program.

`tests/mpx6-install --only target-lock` runs the shared cases (`tests/target-lock.d/cases.py`), which another program
that takes this lock can run too. `tests/target-lock.d/shared` holds its data as plain files, and
`tests/target-lock.d/holder.c` holds one of the two locks alone. `--only target-lock-guest` asks the same code about real mounts in a guest. `--only pax-boot` includes `pax-boot`'s own rows under the lock, and
`--only boot-lock-guest` runs the shipped program on two installed disks in a guest.

## Package recovery at boot

On an installed disk the filesystem replays its journal before starting userspace.
`/bin/login` as PID 1 hands the console to `/bin/init`. Init mounts `/run` before
creating per-account directories. It checks `/var/lib/paxage` before it reads
accounts, records the boot, runs `/etc/pax-boot.d` or starts a login session.
A normal boot without package state needs no recovery program. An inaccessible
or unexpected state path is not an empty root. The legacy login fallback when
init is missing is for an unmanaged normal boot only.

For a managed root, init waits for `/usr/lib/pax-recovery/pxg rescue --root /`.
This path is reserved for a trusted static copy outside the package update set.
The program and its ancestors must be on the root device, owned by root and not
writable by group or others. On an ordinary managed boot, init waits for a
successful exit and removes the `recovering-v1` phase record before running
any `/etc/pax-boot.d` hook. The `pax-boot` hook therefore starts its sync and
confirmation after package recovery, not against pre-recovery state. This
ordering applies to startup through init, not to manual invocations of
`pax-boot`. A missing program, invalid state, failed child or timeout leaves a **Package
rescue** prompt. `status` repeats the reason; `help` lists the commands,
`retry` retries the check, and `restart` and `poweroff` end the system. It is not a shell. If the previous helper may still
be running, no second helper starts. After a failed recovery, a normal boot
requires a restart even if a retry succeeds. For persistent damage, boot rescue
media and inspect the disk offline.

One answer is not a failure: exit 10 with a line that begins with
`paxage: kernel-not-kept: `. The root is whole, but the kernel that was replaced could not
be kept, so there is no way back to it from this disk. The start goes on. Init keeps
that line in `/run/pax-notice` (root's, 0644), printable ASCII only and at most 300
bytes of it, with a second line that says what to do: install the old kernel version
again while it can still be fetched, or let the new kernel pass its trial.
`/bin/login` shows both lines at every login on the console, and `/etc/shrc` at every
terminal session over ssh. A command over ssh without a terminal does not show them, nor
does a session whose `/etc/shrc` its owner has changed and kept from an older image. `/run`
is empty at each start, so the next start shows nothing unless the program says it again.
The line is kept after exit 0 too: a client that must still answer 0 while PAX starts
says it that way. Exit 10 without the line blocks, as every other exit does. All that the
program says still goes to the console.

A program that outlasts the time limit is not stopped, and the start stays blocked until a
restart. While the prompt waits, init goes on passing its lines to the console, so it can
finish its work, and says when it has ended and with which exit. A notice it gives then is
shown at the prompt and named as one that no login will show: this start reaches no login,
and the next one finds `/run` empty.

The kernel command-line word `pax.maintenance=pxg` selects maintenance rather
than ordinary startup. It does not authorize a login. After recovery, or on an
unmanaged disk with the recovery program present, the console requires the
configured root password. There is no first-boot password exception here.
Init passes the console to the authentication process as standard input. Both
login and maintenance switch terminal echo off before asking for a password
and restore the saved mode before processing the answer, including on EOF,
interrupt or timeout. Without a terminal they do not issue the password prompt.
The prompt accepts `init`, `install`, `upgrade`, `remove`, `status`, `verify`,
`rescue`, `exit`, `restart` and `poweroff`. Arguments are separated by spaces, without shell expansion.
The program is always `/bin/pxg`; `--root /` is supplied by init and cannot be
overridden. The prompt passes each accepted command on; the client decides
whether it may run on the running system and refuses it otherwise.
`exit` returns to the rescue prompt. `retry` checks the root and authenticates
again. No ordinary boot hook, login session or login script runs in this mode.

`restart` and `poweroff` work at both prompts and take no argument. Init asks the
kernel itself, so they need no program from a disk that may be damaged. The kernel
ends every program, writes the volumes and marks the root clean: the next start
needs no repair. They finish no package work and throw none away. What waits for
recovery stays as it is, and the next start recovers it before anything else; the
prompt says so. That also holds when a recovery program is still running, because
it has ended before the volumes are written. The rescue prompt asks for no password,
as a machine's power button does not. Where `/bin/init` itself is missing, `/bin/login`
shows the rescue prompt and starts `/bin/reboot` or `/bin/poweroff`, and says so when
that program is missing, not root's, or writable by others.

Init creates `/run/pxg` (0700) only on a distinct tmpfs. Its exclusive 0600
`phase` file contains one line: `recovering-v1 DEV INO` while the recovery
program runs, or `maintenance-v1 DEV INO` during authenticated maintenance.
DEV and INO are the root's decimal device and inode numbers. Init removes the
file on leaving each phase. These are coordination records for cooperating
programs, not credentials or a defense against a hostile administrator. The
client must independently check privileges, filesystem qualification and the
phase before it can write. An older image does not supply this handshake.

Both images carry the recovery copy: the same bytes as `/bin/pxg`, in a file of
its own, root's, 0755. A fresh install copies both, and an image upgrade of an
older system adds the recovery copy. The client they carry, 0.6.0, changes `/`
only at the maintenance prompt and refuses it in every other boot. Once `init`
has set packages up there, every start runs the recovery copy first. A package
`pxg` replaces `/bin/pxg`; the recovery copy tries the new client at the next
start, follows it when it passes and puts the old one back when it does not. The
unattended image updater will not arm during a client trial and requires both
client copies on a package-managed root. `--allow-removals` does not waive
those checks. If `pxg status` shows a client on trial, start the installed
system once to finish the trial before arming an image upgrade.
`tests/distribution-pxg` holds both
files in an image and on an installed root. The early boot tests in `tests/mpx5-init.d/gate.py` use a
separate test-only observer on an ext3 disk. The `order` case requires the
recovery receipt before the observer hook and login, and the hook checks that
neither the pending work marker nor the phase file is present. These tests
cover ordering, console, phase lifetime, the notice and failure paths; they do not prove
transaction recovery or power-loss behavior of the package manager.
