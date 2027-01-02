# SOURCES — what each change was written from

## Switch keys for text terminals

- [chvt(1)](https://man7.org/linux/man-pages/man1/chvt.1.html) and
  [console_codes(4)](https://man7.org/linux/man-pages/man4/console_codes.4.html) for what the keys do and what a
  terminal keeps. What happens to a key, a modifier or a button held across a switch is this tree's own rule. No other
  kernel source.

## Numbered text terminals

- [tty(4)](https://man7.org/linux/man-pages/man4/tty.4.html) and [chvt(1)](https://man7.org/linux/man-pages/man1/chvt.1.html)
  for the controlling-terminal alias and numbered names. PAX’s own terminal discipline, session table and
  terminal parser provide the modes, job control and answers. No other kernel source.

## Console ownership

- PAX’s session and foreground group table in `kernel/sched`, the line writer in `kernel/log`, the record ring
  in `kernel/kmsg` and the display handover in `kernel/screen`. The guest compares framebuffer captures across a
  warning and a child exit with the corresponding serial bytes and `/dev/kmsg` records. No other kernel source.

## Upgrade preflight

- The Microsoft FAT specification (directory entries, long names, chains and cluster counts) and PAX's
  `paxfat` implementation: the read-only plan uses the same name records and directory growth as a real write.
- PAX's `user/install`, `tools/mkpax-release`, distribution composer and the release identities actually shipped:
  the installer manifest, packed newc names, pinned and latest component rows and legacy images sharing an identity.
  No other installer or file-system implementation was read.

## Checking the loader's screen mapping

- PAX's `kernel/{paging,boot_info,fb,screen}` and `boot/triage.S`; the x86-64 translation formats in Intel SDM
  volume 3A §4.5 and the Limine boot protocol's memory layout at entry, as recorded below. The check handles
  1 GiB, 2 MiB and 4 KiB leaves and tests write permission at every level. QEMU's guest debugger supplies the
  controls with an absent first page and a read-only last page, leaving the framebuffer description untouched.

## Early console checkpoints

- PAX's `boot/{start,io,isr,triage}.S`, `kernel/kmain_console.lu`, `kernel/bootmark`, `kernel/boot_info`,
  `kernel/interrupts`, `kernel/screen`, `kernel/serial` and `kernel/acpi`: POST port, exception frame, first
  drawing and Limine memory-map accessors. QEMU as a program: `isa-debugcon`, the monitor and guest debugger;
  `tests/mpx3-screen.d/readwatch.py` supplies the remote protocol reader. No firmware or emulator source used.

## Limine 12.11.2

- [Binary release and detached signature](https://github.com/Limine-Bootloader/Limine/releases/tag/v12.11.2):
  `limine-binary.tar.gz`, SHA-256 `d799cc87cf633ee25911a6c521b57700c01046443e5bc63e7e58fd84f21f2d4f`.
  `gpgv` checked the `.sig` against the archive with only the release key in a new keyring. The full signing
  fingerprint `05D29860D0A0668AAEFB9D691F3C021BECA23821` matches both this release and the earlier 12.9.1 release.
  `tools/fetch-limine` continues to check the archive by digest. The entries below record earlier versions as used.
- [ChangeLog](https://github.com/Limine-Bootloader/Limine/blob/v12.11.2/ChangeLog), `CONFIG.md` and `USAGE.md`:
  the high mapping fix in 12.9.3, UEFI disk transfers and graphics mode checks from 12.9.4 through 12.11.2,
  VT-d queue handling in 12.9.5 and wait deadlines in 12.10.0, global options, modules, resolution and BIOS install.
- Limine as the boot dependency, tags `v12.9.1` and `v12.11.2` (BSD-2-Clause), read for the handoff sequence:
  [common/protos/limine.c](https://github.com/Limine-Bootloader/Limine/blob/v12.11.2/common/protos/limine.c#L213-L219)
  (two spare entries, allocation before the count in both map builders; base revision 6), `common/sys/iommu.c`,
  `common/entry.s3.c`, `common/menu.c`, `common/lib/{misc,fb,term}.c`, `common/drivers/{gop,disk.s2,serial}.c`
  and `common/sys/{smp,lapic}.c`. No loader code copied.

## share's processor masks

- PAX at `d43fde7e8`: `kernel/sched`'s `share`, `run_next`, `start` and `idle`; `kernel/smp`'s `make`, `resched`,
  `took_resched`, `runs` and `MAX`; `kernel/percpu`'s header, `put`, `set_current`, `count` and `boot_init`; every
  `percpu.put` in kernel/ (`kernel/futex`'s `add`, `kernel/klock`'s `took` and `closed` among them); the GS-relative
  instructions in `boot/*.S`. No other kernel or test suite implementation was consulted.

## The return's fast way

- PAX at `6eda4df8c`: `kernel/signal`'s `on_return` and `restart_fixup`; `kernel/sched`'s checks the walk calls
  (`ended_here`, `owes_exit_stop`, `kill_pending`, `signal_waits`, `next_for`, `taker`, `takes`, `self_parks`,
  `stop_holds`, `self_suspended`), every writer of the fields they read (`raise_thread`, `raise_group`, `poke`,
  `reach`, `set_self_sigmask`, `suspend_current`, `stop_proc`, `job_signal`, `continue_proc`, `discard`,
  `take_signal`, `clear`, `clone_current`, `clone_thread`, `exec_alone`, `process_ends` and the trace exit's), and
  `put_field`, `store_field` and the slot words; `kernel/trace`'s `initial_stop`, `interrupt_stop`, `pending_stop`,
  `signal_stop`, `before_exit` and `request_signal`; `kernel/trace_state`'s accessors; `kernel/procfs`'s `paxheld`;
  `boot/sched.S`'s tables. For the rows: `tests/mpx6-smp.d/probe.c`'s held reads, threads and SMP-SIGNAL,
  `rows.py`'s KLOCK-HELD-FUTEX and `rows-selftest.py`, `mm-census.py`'s reading of functions, the detail, ledger
  and record-tail patches, and `knob-selftest.sh`. No other kernel or test suite implementation was consulted.

## The disk-free USB boot

- PAX's Limine command-line reader, PCI scan, block drivers and USB block
  registration, triage and early console, and `/proc/pax-boot`. PCI
  classification follows the specification fields cited by those drivers;
  the Virtio block IDs are the driver’s own match values.
- QEMU and OVMF as black boxes: a writable UEFI stick beside Virtio, NVMe
  and AHCI disks, then PCI addresses reported by the kernel and whole-image
  comparisons after the guest stops. The serial-less witness compares the
  rendered warning with the repository's Spleen font bitmap.
- No other kernel's, firmware's, emulator's or driver's source was read.

## The kernel's hostname and identity

- Read `sethostname(2)` and `uname(2)` from Linux man-pages for privileges, counted hostname bytes, errors and the UTS fields; read `proc_sys_kernel(5)` and the Linux admin guide's kernel sysctls for the text interfaces.
- Read `hostname(5)` for the one-line configuration convention. PAX accepts UTF-8 names at boot and restricts only the fresh installer's question to DNS-style labels. PAX represents `CAP_SYS_ADMIN` by its existing effective-root check; it has no UTS namespaces.
- Read PAX's own boot, tree, procfs, credentials, login and installer sources for their existing interfaces. No other kernel, shell or libc source was read.

## The last 8 MiB for root, for every kind of memory

- PAX at `a2e92dc8b`: `kernel/frames`, `kernel/paging`, `kernel/vm`, `kernel/process` and `kernel/execctx`'s program
  start, `kernel/sched`'s stacks and areas, `kernel/files`' pipes, `kernel/procfs`' texts, `kernel/tree`'s cap and
  reserve. The man pages for `mmap(2)` (MAP_NORESERVE), `proc_sys_vm(5)` (`admin_reserve_kbytes`), `fork(2)`,
  `execve(2)`, `pipe(2)`, `pthread_create(3)` and `capabilities(7)`. No other kernel's source was consulted.

## Open files without a table

- PAX at `632088fdd`: `kernel/files`' open files and every walk over them, `kernel/event`, `kernel/frames`' promises,
  `kernel/tree`'s inodes and reserve, `kernel/procfs`. The man pages for `open(2)`, `flock(2)`, `execve(2)`,
  `eventfd(2)`, `epoll(7)`, `getrlimit(2)`, `proc_sys_fs(5)`, `proc_sys_vm(5)` and `proc_pid_fd(5)`. Linux's answers
  from the same static program run there. No other kernel's source was consulted.

## No give of the kernel lock on another thread's stack

- PAX at `327f7081a`: `kernel/klock`, `kernel/sched`'s `run_next`, `mm_gate`, `departure` and `reap`, `kernel/signal`'s
  `on_return`, `kernel/interrupts` and `boot/isr.S`'s common path; the registers and stacks recorded at the panics pax#1109
  lists. No other kernel's source was consulted.

## Epoll objects and eventfds without a table of their own

- PAX at `327f7081a`: `kernel/event`, `kernel/ready`, `kernel/files`' open files (`of_new`, `of_drop`, `inherit`,
  `close_all`), `kernel/frames`, `kernel/sched`'s waits, `kernel/procfs`' tables, `notes/px24-readiness.md` and the
  straces kept with it. The man pages for `epoll(7)`, `epoll_create1(2)`, `epoll_ctl(2)`, `eventfd(2)` and
  `getrlimit(2)`. Linux's answers from the same static program run there. No other kernel's source was consulted.

## A bound on the tree's inode numbers

- PAX at `327f7081a`: `kernel/tree`'s `iaddr`, `side_addr`, `inode_new` and `NONE`'s callers, `kernel/panic`, the named
  panics of `kernel/heap` and `kernel/frames` with their test kernels, and `tests/mpx3-tree`. No other kernel's source was
  consulted.
## One update lock

- PAX at `327f7081a`: `user/pax-boot`, `user/install` and `user/install/pax-upgrade` for their locks, disk choice and
  writes; `user/disktools/paxpart/reader` and `common/diskio.lu`, which the proof uses; `kernel/files`' `flock`,
  `mount_call` and `mounts_of`, `kernel/tree`'s volume roots, `kernel/procfs`' block entries and `kernel/block`'s use of
  the two table copies; `tests/mpx6-install.d`'s disk shapes, from which the cases' partition tables are made. The wolf
  specification's system chapter (`spec/11-os.md` at 0.2.48) for opening, locking and handing on descriptors, and small
  probes of those calls on macOS. `tests/target-lock.d/shared`'s marker, mounts, sizes, tables and states are PAX's
  package tool's own cases (wolffe-lang/paxage, `a9431c93`), copied, with three answers corrected: a later version is
  called that whatever its witness says, and evidence that cannot be looked at does not hide sound lock files. No kernel's, package tool's or installer's source but PAX's own was consulted.

## Directories and descriptors that are not the file tree's

- PAX at `5795a983b`: `kernel/files`' node types, `getcwd`, `fd_text`, `syn_text`, `open_finish`, `write_target`,
  `copies_to`, `mem_io` and `unlinkat`, `kernel/procfs`' references and names, `kernel/tree`'s `nlink`, `parent` and
  `name_of`, `tests/mpx3-tree` and `user/elf/tree.c`. The man pages for `getcwd(2)`, `sendfile(2)`, `splice(2)`,
  `proc_pid_mem(5)`, `proc_pid_fd(5)`, `tty(4)`, `pts(4)` and `rmdir(2)`. Linux's answers from the same static program
  run there. No other kernel's source was consulted.

## The test for a give of the kernel lock on another thread's stack

- PAX at `327f7081a`: `kernel/sched`'s `run_next` and `mm_gate`, `kernel/signal`'s `on_return`, `kernel/klock`, `boot/isr.S`'s
  common path, and `tests/mpx6-smp.d`'s own test words, lock ledger and exit probe. No other kernel's source was consulted.

## A child's end told once it can be collected

- PAX at `327f7081a`: `kernel/sched`'s `process_ends`, `trace_death`, `departure`, `follower_on`, `reap`, `run_next`,
  `tell_if_last`, `trace_release_owned` and `trace_real_parent`, and `kernel/process`'s `wait4` and `waitid`. wait(2),
  waitid(2), ptrace(2) and signal(7) for who is told, and when. No other kernel's source was consulted.

## The test for a child's end told before it can be collected

- PAX at `327f7081a`: `kernel/sched`'s `process_ends`, `departure`, `reap` and `wait_find`, `kernel/process`'s `wait4`,
  `kernel/interrupts`' `pax.slowleave` hold, and `tests/mpx6-smp.d`'s own leave kind. wait(2) and signal(7) for what Linux
  answers. No other kernel's source was consulted.

## An empty futex wake answered before the kernel lock

- PAX's own dispatch and return permit (`kernel/fastcall`, `kernel/sched`), the waiter count above and `kernel/futex`.
  man-pages `futex(2)` for the operations, their arguments and errors. The Intel SDM, the author's own knowledge: vol. 3A
  §8.2 (a load may be performed before an earlier store to another address is visible; a locked instruction orders both)
  and vol. 2B, SYSCALL (it does not wait for earlier stores to become visible). No kernel's source but PAX's own was
  consulted.

## A count of the threads waiting on private futexes

- PAX at `5795a983b` and the private futex key above: `kernel/futex` (`prepare`), `kernel/sched` (the futex lists,
  `futex_detach` and every write of a thread's state), `kernel/procfs`. The order (count, then look; store, then read the
  count) is this project's own argument, from the Intel SDM vol. 3A §8.2 (a load may pass an earlier store to another
  address; a locked instruction is not passed), the author's own knowledge. man-pages `futex(2)`. No kernel's source but
  PAX's own was consulted.

## A private futex named by its address space and address

- PAX at `5795a983b`: `kernel/futex` (`key`, `prepare`), `kernel/sched`'s futex buckets and `futex_wake`, `kernel/vm`
  (`fault`, `unshare`), `kernel/elf`'s demand mappings, `tests/mpx5-slots.d`'s futex tests. man-pages `futex(2)`
  (FUTEX_PRIVATE_FLAG: the futex is not shared with another process; a wait and a wake of the same address meet). No
  kernel's source but PAX's own was consulted.

## One aligned load for a futex's word

- PAX at `5795a983b`: `kernel/uaccess` (`get_held`, `word_held`'s aligned read), `kernel/futex`'s `prepare`, the test
  image's hooks (`tests/mpx6-smp.d/futexoff-stage.py`) and the census rows. man-pages `futex(2)` (EAGAIN, ETIMEDOUT).
  The Intel SDM vol. 3A, "Guaranteed Atomic Operations" (an aligned doubleword access is atomic). The wolf
  specification 02, `[mem.unsafe.volatile.2]` (one access of the width, never split). No other kernel's source was
  consulted.

## Keeping a file from readers without the kernel lock

No kernel's source was read. The bar, the wait and the sequence are this project's own, written from its code and the
documents below.

| source | version | consulted for |
|---|---|---|
| PAX's own `kernel/tree` (every write of an inode, its index and its frames), `kernel/files` (`install`), `kernel/sched` (the return permit, `revoke_written`, `exec_alone`), `kernel/percpu`, `kernel/tlb` (the shootdown's wait) | this branch's base | read: what a file read loads, who stores it, and what an open permit already holds off |
| Intel SDM vol. 3A §8.2.2 and §8.2.3.4 (a load may pass an older store to another address; stores and loads otherwise keep their order), §8.2.5 (locked operations as fences) | — | the author's own knowledge | why the bar's store is fenced before the permits are read, and why the sequence word needs no fence |
| man-pages `read(2)`, `pread(2)`, `write(2)`, `dup(2)` | 6.x | the author's own knowledge | what a short count promises, and a read against a write |

## The inode-fetch counts' smaller runs

- PAX at `6eda4df8c`: `tests/mpx6-ext2-cache.d/rows.py`'s `fetch`, `fetchstat`, `fetch_judge` and
  `fetchstat_judge`, and `rows-selftest.py`'s canned boots. The counts and boot times in this suite's hosted job logs
  at the train's heads: every pair of boots made the same lookups of its own, 57 to 78 a boot. No other kernel or test
  suite implementation was consulted.

## The clock answer before the kernel lock

No kernel's source was read. The answer, its refusals and the store's safety are this project's own, written from its
code and the documents below.

| source | version | consulted for |
|---|---|---|
| PAX's own `kernel/fastcall`, `kernel/sched` (the return permit, the deferred charge), `kernel/user` (the clock calls, `start`), `kernel/timer` (the tick count and its one writer), `kernel/process` (`root_call`'s refusal of a time-of-day set), `kernel/paging` (the leaf bits, `unmap_at`), `kernel/tlb` (the shootdown's targets and the frees after it), `kernel/uaccess` (the locked path's checks and copies) | this branch's base | read: what the clock reads and writes, who writes it, and when a user frame can be freed |
| Intel SDM vol. 3A §8.2.2 (stores not reordered with older stores, loads not with older loads), §8.2.3.6 (stores transitively visible), §9.1.1 (an aligned quadword access is atomic), §4.10.5 (paging-structure changes on several processors) | — | the author's own knowledge | why one load of each word needs no sequence counter, why no reading goes back across processors, and why a frame a shootdown still waits on is still the caller's |
| man-pages `clock_gettime(2)`, `time(2)`, `gettimeofday(2)`, `clock_settime(2)`, `vdso(7)` | 6.x | the author's own knowledge | the calls' arguments, errors and the clocks' meanings; the vDSO only as the shape a ring-3 store already has |

## The hint table sized once

- PAX at `89e4609f` (the probe fix on the train): `kernel/ext2`'s `dh_seed`, `dh_insert`, `dh_grow`, `dh_put`,
  `dh_page`, `frame` and `entry_at`, and `kernel/procfs`' `paxio`. Measured first by the listing pair of the
  hints against trunk, by the TSC (`tests/mpx6-smp.d/bench.c`'s way). No other kernel's or file system's source
  was consulted.

## The key event device

- PAX: `kernel/mouse` (the queue's shape and the record's first 16 bytes), `kernel/xhci`'s boot reports,
  `kernel/usb_keys`, `kernel/console`'s i8042 input, `kernel/files`' `/dev/mouse0`.
- USB HID Usage Tables 1.7: read: section 10 (Keyboard/Keypad Page, 0x07). Device Class Definition for HID 1.11:
  as `kernel/xhci`'s entry (the boot keyboard's report).
- Microsoft, "USB HID to PS/2 Scan Code Translation Table", revised 4/2/2004: read: the set 1 bytes of every key on
  page 7, and Pause's sequences (`kernel/ps2_keys`).
- No other kernel's input layer was consulted.

## The display device

- PAX at `327f7081a`: `kernel/screen`, `kernel/fb`, `kernel/paging`, `kernel/vm`, `kernel/tlb`, `kernel/sched`'s space
  words, `kernel/panic`, `kernel/smp`, `kernel/files`, `kernel/console`, `kernel/xhci`, `kernel/mouse`, `kernel/keys` and the suites that hold them.
- The Limine Boot Protocol, `PROTOCOL.md` at limine-protocol `3a0526b7`: read: the framebuffer feature (`edid`, `edid_size`).
- Intel 64 and IA-32 Architectures SDM vol. 3A, order number 253668-093 (September 2026): read: table 5-20 (a 4-KByte page's
  entry; bits 58:52 ignored), 14.12.4 (one page under two memory types is not supported), 14.3 (what empties the
  write-combining buffers).
- The EDID base block's layout: general knowledge. VESA's standard is given only against a registration, and was not read.
  Checked against the answers of QEMU's monitor (tests/mpx6-display, row display-info).
- No other kernel's, driver's or display server's source was consulted.

## One set of cache attributes, and a pointer record's time

- PAX at `5795a983b`: `kernel/fb`'s `pat_wc`, `kernel/smp`'s `start_aps`, `check`, `report_stops` and `pax_ap_main`,
  `kernel/percpu`'s record and shared words, `boot/isr.S`'s `pax_ap_entry`, `boot/cpu.S`, the test words, and the
  suites' judges; for the time, `kernel/xhci`'s pointer reports, `kernel/timer`'s `ticks`, `kernel/user`'s `now_ns`
  and `notes/px109-the-mouse.md`'s record.
- The Limine Boot Protocol, `PROTOCOL.md` at limine-protocol `3a0526b7`: read: "Caching" (the PAT's layout, with no
  word on which processors) and the MP feature (the MTRRs of the application processors match the boot processor's).
- Intel 64 and IA-32 Architectures SDM vol. 3A, order number 253668-093 (September 2026): read: 14.12 (the page
  attribute table; 14.12.4 its value at power-on, that a change must flush the TLB and may need the caches flushed, and
  that processors whose tables differ are the system's to put right), 14.11.8 (the procedure `pax_set_pat` follows, one
  processor's steps of it) and 5.10.4.1 (what a MOV to CR3 flushes, by CR4.PGE and CR4.PCIDE). Vol. 2, order number
  325383-093: read: WBINVD's encoding and WRMSR's operands.
- No other kernel's source was consulted.

## An application processor's record in as many pages as its size needs

- PAX at `89e4609f3`: `kernel/smp`'s `make`, `back`, `window` and the bring-up line, `kernel/percpu`'s `SIZE`, `get`,
  `put` and `boot_init`, `boot/isr.S`'s `pax_cpu0`, `tests/mpx6-cpus.d/source-census.sh` and `census.py`, and
  `tests/mpx6-smp.d/detail.patch`'s size hunks. A page fault seen on a build whose record had grown to 4248 bytes, at
  the first return of each application processor, with boots on one processor passing. For the test build's record
  tail: `kernel/smp`'s `pax_ap_main`, `check` and `start_aps`' order, `tools/build-kernel`'s `--test-words` and
  `--klock-detail` staging, `tests/mpx6-smp.d/detail-patch.py`, `ledger-patch.py`, `rows.py`'s LOCK-RANK-CLEAN and
  `rows-selftest.py`, and the overlays of `tests/mpx6-ext2-cache.d/rows.py`. No other kernel or test suite
  implementation was consulted.

## Bounded stop-round drains

- PAX at `a84a0a0a`: `tests/mpx6-smp.d/probe.c`'s SMP-STOPWRITE rounds and their `drain()`, `rows.py` and
  `rows-selftest.py`, and the trace kind's hosted serial logs and monitor dumps for pax#1015. The pipe's 64 KiB
  capacity is PAX's own (`kernel/files`). No other kernel or test suite implementation was consulted.

## A resident read's words in its node

- PAX at `d0e95ed38` with #1016's commits (a read's single fetch): `kernel/tree`'s `size_checked`, `touch_read`,
  `read`, the binder `vrec`, `inode_new` and every call there that changes a volume inode's size or times,
  `kernel/ext2`'s `inode`, `iloc`, `size_at`, `atime_due` and `time_at`, `kernel/block`'s buffer headers, `cached`,
  `find` and the paths that give a buffer back, `kernel/volume`, `kernel/files`' `file_read` and `pread_at`, and
  `tests/mpx6-ext2-cache` with `user/elf/churn.c`. Relatime's rule as `kernel/ext2`'s `atime_due` states it. No other
  kernel's or file system's source was consulted.

## Large directories' lookup hints

- PAX at `628b2fca` (a read's inode fetches): `kernel/ext2`'s `find`, `lookup`, `entry_at`, `add`, `remove`,
  `relink`, `set_dotdot`, `make_dir`, `cut_to`, `ifree`, `mount_claimed`, `unmount`, `unmount_gone`, `remount`,
  `bmap`, `get`, `inode`, `size_at` and `corrupt`; `kernel/frames`' `alloc`, `free` and `available`; `kernel/block`'s
  `given` and `gone`; `kernel/procfs`' fixed entries and `/proc/pax-held`'s wiring for `/proc/pax-io`;
  `tests/mpx6-ext2.d/metaread.py` for its boot, fixture and blkdebug helpers; `tests/mpx6-ext2-cache.d/fetch-fault.py`
  for the shape of a test build. The ext4 documentation's directory.rst (linear directories and the htree flag) and
  the `dir_index` paragraph of ext4(5), as formats only. The FNV-1a hash from its published description. No other
  kernel's or file system's source was consulted.
- Carried onto the block counters' `/proc/pax-io` (`9833d31a`): its `ext2-dir` line goes last in that file's
  generator, and `size_at` is the read's inode fetches change's own.

## A stat's inode fetches

- PAX at `628b2fca4` (a read's single fetch): `kernel/files`' `put_stat`, `put_statx`, `fstat`, `fstatat`, `statx`
  and the `n_*` field getters, `kernel/tree`'s `uid`, `gid`, `size`, `blocks` and `time`, `kernel/volume`,
  `kernel/ext2`'s `inode`, `owner`, `size_at`, `blocks512` and `time_at`, and `tests/mpx6-ext2-cache` with
  `user/elf/churn.c`. The man pages for `stat(2)`, `statx(2)`, `futimens(3)` and `debugfs(8)`. No other kernel's or
  file system's source was consulted.

## A read's inode fetches

- PAX at `655d05ea` (the kernel lock's counters): `kernel/files`' `file_read` and `pread`, `kernel/tree`'s `read`,
  `size_checked`, `span`, `prefetch` and `touch_read`, `kernel/volume`, `kernel/ext2`'s `inode`, `iloc`, `gd`, `get`,
  `size`, `size_checked` and `time`, `kernel/block`'s `get` and `cached` and its books line, and
  `tests/mpx6-ext2-cache` with `user/elf/churn.c`. The per-call held times of the kernel lock's detail build measured
  on the 32-file build. The man pages for `pread(2)` and `mount(8)`'s relatime. No other kernel's or file system's
  source was consulted.
- FETCH-EIO's test build (`tests/mpx6-ext2-cache.d/fetch-fault.py`): `kernel/block`'s `cached`, `find`, `unhash`
  and `stray`, `kernel/ext2`'s `get`, `corrupt` and `inode_w`, `kernel/tree`'s `frame_of` and `prime_read`,
  `kernel/boot_info`'s `cmdline_value`, the hold build in `tests/mpx6-ext2-cache.d/flush-hold.py` for its shape,
  and `tests/mpx6-ext2.d/metaread.py` for the rows that already pin EIO at a call's first fetch. The man pages for
  `sync(2)` and `pread(2)`.

## Kernel lock: futex outcomes and the detail build

- PAX at `bec2714` (the held counter): `kernel/futex`, `kernel/sched`'s futex waits, wakes and deadlines,
  `kernel/klock`, `kernel/percpu`, `kernel/interrupts`' system call dispatch and return path, `kernel/files`' path
  walk and file reads, `kernel/tree`'s read, `kernel/uaccess`' copies, `kernel/procfs`, `tools/build-kernel`'s
  `--test-words` (the pattern the detail build follows). man-pages `futex(2)` for the operations' outcomes. The Linux
  x86-64 system call numbers PAX already uses. The Intel SDM vol. 2 for RDTSC. No other kernel's source was consulted.

## Kernel lock held counter

- PAX at `b91e829` (the wait counters): `kernel/klock`, `kernel/percpu`, `kernel/interrupts`' entry and its frame,
  `kernel/block`'s waits under the lock (`lat_under`, LAT_UNDER_US), `kernel/tlb`'s `request` and `lock`,
  `kernel/sched`'s `run_next` and `kernel_thread`, `kernel/procfs`, `kernel/user`'s system call numbers, and the test
  build's ledger (`tests/mpx6-smp.d/testwords.lu`, `ledger.patch`) the counter is held to. The Linux x86-64 system
  call numbers PAX already uses. The Intel SDM vol. 2 for RDTSC. No other kernel's source was consulted.

## Kernel lock wait counters

- PAX at `2056525`: `kernel/klock` (the ticket order, the pass-over and its watch), `kernel/percpu`,
  `kernel/procfs`'s `/proc/pax-cpus`, the test build's `tests/mpx6-smp.d/testwords.lu` and `ledger.patch`, and
  every reader of `/proc/pax-cpus` under `tests/` and `user/`. The Intel SDM vol. 2 for RDTSC. No other kernel's
  source was consulted.

## A relative wait's deadline from the TSC

- Intel 64 and IA-32 Architectures SDM vol. 2A (CPUID: leaf 80000000H's highest extended leaf, leaf 80000007H EDX bit 8,
  invariant TSC) and vol. 3B §17.17 (the time-stamp counter, §17.17.1 the invariant TSC, RDTSC's ordering), and AMD64
  APM vol. 3 (CPUID Fn8000_0007_EDX TscInvariant), from the author's knowledge, no text copied: when the TSC may
  stand in for the clock, and why its base is read before the clock's sample.
- PAX at `fda05fd5`: kernel/timer (pax#852's `after_ns`), kernel/sched's TSC rate (`calibrate`, `rate`, `cycles_ns`),
  kernel/clock, kernel/futex, kernel/user, kernel/ready, kernel/socket and kernel/console's callers, the wake kind's
  rows. The reference for the TSC's answer is PAX's own clock reckoning, kept beside it in the test build. No other
  kernel implementation was consulted.

## Resident pages counted as they change

- Intel 64 and IA-32 Architectures SDM vol. 3A §4.5 (the 4-level paging entry formats: an entry whose P bit is 0 is
  not used, and the processor ignores its other bits) and AMD64 APM vol. 2 §5.3.3, from the author's knowledge, no text
  copied: the count kept in a never-present entry of the space's own PML4.
- PAX at `20565251`: kernel/paging, kernel/vm, kernel/sched, kernel/process, kernel/procfs and kernel/testwords, the
  SMP probe and its test-only words, the VM probe. The reference for the count is PAX's own previous page walk, kept
  for the test build's check. No other kernel implementation was consulted.

## Boot state record and package recovery order

- PAX at `20565251`: `user/pax-boot`, the installed login and init handoff,
  `tests/mpx6-install.d/pax-boot.py` and `tests/mpx5-init.d/gate.py`. The state
  row reads the EFI partition with the installer suite's independent reader.
- Wolf's grammar and OS reference at `cf0c13d` for string interpolation and
  the file and directory sync used when replacing the receipt.

## Private remap and range invalidation

- PAX at `0a6fae90`: the syscall entry, VM, paging and TLB code, the SMP probes and their test-only
  ledger, the maps and charged stack tests. The reference classifier is the previous PAX page walk.
  Issues #777, #957 and #970 describe the measured holds. No other kernel implementation was consulted.

## Interrupted kernel confirmation

- PAX at `0a6fae90`: `kernel/identity`, `kernel/procfs`, `user/pax-boot`, its boot hook,
  `tests/mpx6-install.d` and `tools/mkimage` for the existing loaded-file measurement,
  receipt ordering, guest, menu and durability checks. Used the same black-box disk tools as
  the rollback tests. Read the pinned paxage trust store for its current pointer and role hashes.

## Read-only partition drafts

- PAX at `0a6fae907`: read `user/disktools/paxpart`, `user/disktools/paxgpt`, `user/install/plan.lu`,
  `tools/mkdisktools`, `tools/mkinstall` and the installer and partition-reader tests. The draft uses
  the installer's whole-disk arithmetic and the reader's checked GPT. The fixture builds the table bytes
  independently. The access-time guard uses the Linux open flag from the system headers. No other
  installer's or partitioner's implementation was read.
- The `fs.adopt` API documentation at the pinned standard library revision `77cf321` and PAX's
  `user/elf/hostq.c`: inherited descriptor requirements and the close-on-exec flag after adoption.

## Hosted kernel rollback checks

- PAX at `9d4221c4`: the installer and staged-boot jobs, `tools/ci-plan`, `tools/mkpxg`, `tools/mkrescue`
  and the signed test inputs for the host gate and the all-tier sweep.
- paxage `v0.3.0` (`ed35fd52`): `tools/check-transactions` for the disposable package builder, repository
  layout and test-only commands. No other package manager or kernel implementation was consulted.

## Interrupted kernel rollback (#958, #959)

- PAX at `887214d2`: read `user/pax-boot`, `user/disktools/paxfat`, `kernel/fstab`, `kernel/bootmark`,
  `kernel/kmain_console.lu` and the installer tests for the trial record, FAT menu switch and fourth-count
  halt. Reused the project's `flushdisk.py` recorder and `tools/qemu-halt` register checks.
- QEMU 8.2 with KVM, BIOS and OVMF, `debugfs`, `dumpe2fs` and `e2fsck` 1.47.0: used only as programs
  on disposable images. The package and test archive inputs are the same as in the rescue trial below.

## Rescue during a kernel package trial

- PAX at `bc50d4bc`: read `user/pax-boot`, `user/pax-rescue`, `docs/BOOT.md`, the installer tests and disk
  builders for the menu, confirmed state, archive and the serial witness. Reused the project's own FAT reader
  and QEMU menu driver. No external kernel, firmware, loader or filesystem implementation was read.
- paxage `v0.3.0` (`ed35fd52`): read `docs/CLI.md`, `docs/TRANSACTIONS.md`, `src/database`, `src/txn` and
  `tools/check-transactions` for the synthetic target, signed tests and generation receipts. Its real static
  executable ran in the guest. QEMU's monitor, Limine 12.9.1 and e2fsprogs were used only as programs.

## Staged root selection and refusal reporting

- PAX's own `kernel/fstab`, `kernel/ext2`, `kernel/tree`, `kernel/volume`,
  `kernel/procfs`, boot entry, installer and upgrade hook at `95786159`,
  the installer profiles described below and PAX serial logs from two
  disposable boots with the same proposed kernel and different archive
  bytes. The ext4 test uses the `mke2fs` options already exercised by
  PAX's journal tests. No external kernel or disk tool source was read.

## Installing, rescuing and booting an ext4 root

- Read the existing PAX installer, `paxgpt` dump output format, mount
  command's feature probe, `fsck.ext2`, `pax-rescue`, `pax-boot`,
  `pax-upgrade`, boot configuration templates and their tests at
  `95786159`. Used the published ext4 superblock fields as in the mount
  command: signature, feature words, block size, group size and journal
  inode. The PAX executable names are not file system type requests.
- Black-box checks: PAX on disposable QEMU disks, Linux 6.8.0-31-generic,
  e2fsprogs 1.47.0 and the PAX checker. Used the documented QEMU monitor
  and NBD interfaces through PAX's existing disk tests. No kernel, shell,
  emulator or external file system implementation source was consulted.

## Root file system labels and preview plan

- Read PAX's installer and its plan, UI, disk, upgrade and power-cut
  witnesses, including the flush-disk fixture. The existing profiles'
  tokens, GPT boundaries and confirmation rules come from those tests.
  The ext4 geometry follows `paxext2 --ext4-root`. The recovery tests
  reuse the existing `sfdisk --json`, `dumpe2fs`, `e2fsck` and PAX
  checker interfaces; no other implementation source was read.

## pax#652 — a file block that cannot be read ends the copy (2026-12-17)

No kernel, loader or file system implementation source was read. The stops in `sendfile`, `file_put` and
`elf.load`, and the exec's refusal, are this project's own, written from its existing code (`tree.read`'s stop at an
empty span, `copy_exec`'s check) and the documents below.

| source | version | consulted for |
|---|---|---|
| PAX's own `kernel/files`, `kernel/elf`, `kernel/process`, `kernel/tree`, `kernel/volume`, `kernel/ext2`, `kernel/block` | this branch's base | read: the span readers and every loop over them, the exec's refusals, the run list |
| man-pages `sendfile(2)`, `copy_file_range(2)`, `splice(2)` | 6.x | knowledge: a short count, and EIO when nothing could be read |
| QEMU's documented `blkdebug` rules and `virtio_blk` trace events, QMP `human-monitor-command` | as on the test hosts | knowledge: a read error on one sector, every failed request, the vCPU's registers |
| e2fsprogs' `mke2fs -d`, `debugfs` `sif`, `stat`, `dumpe2fs -h` (the pinned container's) | 1.47.0 | run, never read: the fixture and its damaged block pointers |

## Futex waiter lookup

- PAX at `7dc781f00`: read `kernel/futex`, `kernel/sched`, `kernel/user`,
  `kernel/procfs` and `boot/sched.S` for the keys, scheduler slots, wait
  lifecycle, thread storage and the test kernel's counter read. The lists
  use ordinary FIFO links; no other operating system's source was read.
- Read this project's `user/elf/slotprobe.c`, `user/elf/threads.c`,
  `tests/mpx5-slots` and `tests/mpx6-smp` for raw thread creation,
  wait and wake, signals and the isolated guest probes. Used the existing
  Linux x86-64 syscall interfaces and flags those probes use. No C
  library, threading library, firmware or emulator source was consulted.

## Writes through a shared mapping at the flusher's next turn (pax#912)

- Read PAX's own `kernel/fstab/fstab.lu` (`pax_flushd`), `kernel/tree/tree.lu` (`shared_write`, `writeback`,
  `put_side`, `sync_all`, `touch_read`), `kernel/ext2/ext2.lu` (an inode's times and their extra word),
  `kernel/user/user.lu` (the clock at boot), `kernel/vm/vm.lu` (the shared fault and `msync`),
  `tests/mpx6-ext2.d/write-cut.py`, `write-cut-row`, `damage-row`, `user/elf/slotprobe.c`'s raw thread,
  `tools/qemu-run` and the census tools under `tests/mpx6-cpus.d` and `tests/mpx6-smp.d`.
- From knowledge of Linux man-pages 6.x `mmap(2)`, `msync(2)`, `munmap(2)`, `sync(2)`, `pread(2)`, `pwrite(2)`,
  `clone(2)`, `futex(2)` and `nanosleep(2)`; e2fsprogs' `mke2fs -d`, `debugfs` (`stat`, `blocks`, `dump`,
  `set_inode_field`, `logdump`, `imap`) and `e2fsck` as documented in their manual pages; QEMU's documented QMP
  command `query-blockstats` and its `-qmp` and `-gdb` options; gdb's Python `gdb.Breakpoint.stop` and
  `gdb.execute`. No kernel, debugger or emulator source was read.

## USB storage arrival and keyboard input while a disk is not ready (#900)

- Read PAX at `f9b532e94`: `kernel/xhci`, `kernel/usb_storage`, `kernel/block`, `kernel/procfs`,
  `kernel/files`, `kernel/klock`, `kernel/sched` and `kernel/interrupts` for device records, timing,
  the mount and device lists, input and serialization. Read PAX's `tools/hotplug-session` and
  `user/elf/hotplugprobe.c` for the USB fixture and its key receipts.
- Read the USB Network Redirection protocol description 0.7, `docs/usb-redirection-protocol.md`
  (SHA-256 `a93209f0a537fa4141dd5f55c4102ef24df5a4fa0c007ded45de15fcb973b338`), for endpoint
  information, transfer direction and the 32-bit bulk packet length. Knowledge of USB 2.0 chapter 9,
  USB Mass Storage Bulk-Only Transport 1.0 and SPC-4: the two endpoints, command and status wrappers,
  TEST UNIT READY and fixed-format NOT READY sense data. No other implementation read.

## Login after a repair mount (#900)

Read PAX at `30001bcd1`: `user/login` for the authenticated session and recovery rule, `kernel/fstab`
and `kernel/procfs` for the boot history, `kernel/files` for the live rows, escapes and one-page bound,
and `tests/mpx6-ext2.d/home-fail.py` and `homesh.c` for the guest console. No other login or mount
implementation was read.

## The mount and umount system commands (#900)

- Read PAX at `4b4ab9f7`: `kernel/fstab` (the shared scanner), `kernel/files`, `kernel/tree`, `kernel/volume`,
  `kernel/ext2`, `kernel/block`, `kernel/user`, `kernel/process` and `kernel/procfs` for the syscall ABI,
  volume names, admission, flags, busy and flush rules. Read PAX's `user/pax-rescue/rescue.S` for the
  x86-64 syscall bridge and `tests/mpx6-root`, `tests/mpx6-ext2.d/home-fail.py` and the distribution
  assembler for the guest and archive checks. Issue #900 supplies the requested command forms.
- From knowledge of `mount(2)`, `umount2(2)`, `proc_pid_mounts(5)` and `fstab(5)` (Linux man-pages 6.x
  and util-linux 2.39 manuals): flags, errors, order of fields and escaping. No other implementation read.

## Journalled ext4 root formatter

- Read PAX at `f7d1982ff`: `user/disktools/paxext2`, `user/fsck`, the
  disk tools' and checker's ext4 tests, `tools/linux-blk`, and the
  writable profile and directory growth rows in `tests/mpx6-ext2.d/xw.py`.
- The published ext4 layout (`super.rst`, `group_descr.rst`, `inodes.rst`,
  `ifork.rst`, `journal.rst`), as recorded in the existing format tests:
  group geometry, feature words, inode flags and journal fields.
- Black-box runs only: e2fsprogs 1.47.0 (`mke2fs`, `dumpe2fs`, `debugfs`,
  `e2fsck`) and Ubuntu Linux 6.8.0-31-generic under QEMU with the pinned
  static BusyBox. Checked an append and growth of both an installed
  directory and one Linux created. No kernel, shell or other filesystem
  implementation source was read.

## E11 waits for its cut by progress and says where it stopped (pax#575)

- Read PAX's own `tests/mpx6-ext2.d/write-cut.py`, `write-cut-row`, `tests/mpx6-ext2` and `tools/qemu-run`.
- From knowledge of Linux man-pages 6.x `proc_pid_stat(5)`, `proc_pid_wchan(5)`, `proc_pid_fd(5)` and
  `proc_pid_net(5)`: a thread's state, user, system and guest times, its wait channel, a socket's inode
  behind an open file, and a TCP socket's ends, state and queued bytes. gdb's Python
  `gdb.Breakpoint.stop`, as the row already uses it. No debugger or emulator source was read.

## Journalled extent writes and the disk queue

- Read PAX at `1e1bd12f`, `7dc781f0`, the journal guard fix at
  `fd630c4e` and the base `d03d0df5`: `kernel/ext2`, `kernel/journal`, `kernel/block`,
  `kernel/volume`, `kernel/tree` and `kernel/fstab` for extent admission,
  device errors, bitmap lifetime, read prefetch and writeback. Checked the combined record layout and lock inventories with
  PAX's own journal, SMP and CPU checks. No other implementation was read.

## pax#599 — a mount /etc/fstab asks for that fails (2026-12-16)

No kernel, init, login, PAM or file system implementation source was read. The per-line table
(`kernel/fstab`, /proc/pax-fstab in `kernel/procfs`), the guard of a failed mount's point (`kernel/tree`,
`kernel/files`), ext2's -EIO for a mount refused after a read error (`kernel/ext2`) and login's rule
(`user/login`) are this project's own, written from its existing code and the documents below.

| source | version | consulted for |
|---|---|---|
| PAX's own `kernel/tree`, `kernel/files`, `kernel/fstab`, `kernel/procfs`, `kernel/ext2`, `kernel/block`, `user/login`, `user/auth` | this branch's base | read: the mount table, path walks and their errors, the per-inode words and state words, the status records, login's session |
| man-pages `fstab(5)`, `mount(8)` | 6.x | knowledge: `nofail` (no error reported for a device that is not there), the fields |
| man-pages `path_resolution(7)`, `mount(2)`, `open(2)`, `rename(2)`, `link(2)`, `rmdir(2)` | 6.x | knowledge: the errors each call may answer (EIO, EBUSY), `..` and links in a walk |
| man-pages `login(1)`, `login.defs(5)` | Ubuntu 24.04 | knowledge, as for px106: the session's environment; the refusal and the session at `/` are PAX's own rule |
| QEMU's block driver `blkdebug` | 8.2.2 | black box: an injected EIO on one sector, as the rows' disks fail |
| e2fsprogs `mke2fs` (`-d`), `debugfs`, `e2fsck` | 1.47.0 | black box: the rows' images made, damaged and read back |

## Journal replay safety rows for the offline checker (#607, #608)

- Read PAX's own `user/fsck` (`main.lu`, `journal.lu`), `user/disktools/common/diskio.lu`,
  `tools/mkjournal`, `tools/mkfsck`, `tools/mkimage`, `tools/qemu-run` and the checker's suite
  (`tests/mpx6-fsck`, `journal.py`, `capacity.py`, `pax-capacity.py`, `refusals.py`) at this
  branch's base: the replay, every place the checker writes, the image fixtures and the memory
  plan the new rows reuse.
- The ext4 disk-layout documentation, `Documentation/filesystems/ext4/` (`journal.rst`,
  `super.rst`, `group_descr.rst`, `inodes.rst`, `blockmap.rst`, `ifork.rst`), from the author's
  knowledge as `tools/mkjournal` and `user/fsck` already cite it: the journal superblock's start
  and sequence, descriptor tags, revocation and commit blocks, the superblock's block count,
  feature words, write time, free block count, orphan list head and journal inode backup, the
  descriptor's bitmap and table addresses, an inode's block map, fragment address and extent tree.
- e2fsprogs 1.47.0-2.4~exp1ubuntu4.1's `mke2fs`, `e2fsck` and `dumpe2fs`, run as programs, never
  read: the fresh volumes, their clean checks and the recheck after an accepted replay. No other
  checker's, journal's or kernel's source was read.
- The wolf specification, `spec/02-memory-model.md` (`[mem.region.intra]`, `[mem.region.escape]`), read
  for what a replay holds: a region is freed as a unit, so values reassigned or outgrown inside one stay
  until it ends. The replay's plan is therefore built once, in the volume's own buffers.

## Waiting for a cache slot during a volume read (#849)

- Read PAX at `9ad6f5a88` and `e3d65ab9`: `kernel/block` for the clock hand, queue,
  slot flags and disk identity, `kernel/ext2` for block mapping and
  prefetch, and `kernel/tree`, `kernel/user`, `kernel/elf` and `kernel/vm`
  for the callers and their retry bounds. Checked PAX's own counters
  on concurrent reads of separate files. No other kernel or file-system
  source was consulted.

## Waiting for an address space before a futex call (#898)

- Read PAX at `4102dddf`: `kernel/sched`, `kernel/user`, `kernel/tlb`,
  `kernel/klock`, `kernel/futex`, the memory access wrappers and the
  `tests/mpx6-smp` probes and ledger. Used PAX's observations in #898 and
  its own thread exit wait, reservation and TSC clock rules. The test
  uses the same syscall interfaces as the existing freestanding probe.
  No other kernel, thread library or firmware source was consulted.

## Process and task accounting in procfs

- Read PAX at `7dc781f00`: `kernel/sched` and `kernel/process` for the
  existing getrusage clocks, thread lifetime and priority settings;
  `kernel/percpu`, `kernel/interrupts`, `kernel/user`, `kernel/block` and
  `boot/sched.S` for the charge boundaries, timer and disk waits;
  `kernel/files` and `kernel/procfs` for lookup and rendering. The tests
  extend `user/elf/usage.c` and `tests/mpx5-forks`, using the drive
  throttling approach in `tests/mpx6-root`.
- Linux 7.2.4, black-box runs of the same static musl probe: process and
  task `stat` field positions, names, state and `status` IDs, user and
  system ticks, joined thread and waited child, `getrusage` and
  `getpriority`. From knowledge of Linux man-pages 6.x `proc_pid_stat(5)`,
  `proc_pid_status(5)`, `getpriority(2)` and `getrusage(2)`. No other
  kernel, process monitor or library implementation was consulted.

## Dated Ubuntu indexes for the sudo and auth oracles (#890)

- Read PAX's two oracle recipes at `d6dea97e` and the build log for
  job 153653359173. The auth build fetched sudo but the live index listed
  four Python packages whose pool requests returned HTTP 404.
- Verified the signed Noble, Noble Updates and Noble Security amd64 indexes
  at `20261216T000000Z`. They contain sudo `1.9.15p5-3ubuntu5.24.04.4`,
  python3 `3.12.3-0ubuntu2.1`, and whois `5.5.22`. The resolved Python 3.12
  packages at this date are `3.12.3-1ubuntu0.18`; the direct pins and sudo
  package digest are unchanged. Used Ubuntu apt's `sources.list(5)`,
  `apt.conf(5)` and `apt-transport-https(1)` interfaces for archive signatures,
  fixed-date validity, HTTPS trust and transport retries.
- Ubuntu Snapshot redirects HTTP to HTTPS. The bundled ISRG Root X1 PEM
  is from `https://letsencrypt.org/certs/isrgrootx1.pem` (certificate SHA-256
  fingerprint `96bcec06264976f37460779acf28c5a7cfe8a3c0aae11a8ffcee05c0bddf08c6`).
  Verified the snapshot's TLS chain using that root alone. Ubuntu's archive
  keyring still authenticates the indexes and their package checksums.
  No sudo, Python, apt or other oracle source was read.

## Keeping the recorded sudo package available (#890)

- Read PAX's `notes/px103/Containerfile`, `notes/px106/Containerfile`,
  `tests/mpx5-sudo` and `tools/disktools` at `7dc781f00` for the two image
  builds, their diagnostics and the existing checksum-verified fetch pattern.
- Ubuntu Noble's amd64 package index and binary downloads from the Ubuntu
  archive and the `20261216T000000Z` snapshot identify
  `sudo_1.9.15p5-3ubuntu5.24.04.4_amd64.deb`, SHA-256
  `deaf622cdfa623d3efca7b797e38ceae461769b2ec427e8ecd8e6c0fcb745f3c`.
  The version and comparison recordings are unchanged. No sudo source was read.

## Journal replay and the retained bitmap frame (#849)

- Read PAX's own journal record layout, replay reset loops and mount
  sequence at `21308f15`, the `JP-layout` checker, and the J11
  `JF-cache-EIO` retry and recovery probe. Checked the recovery boot's
  serial output against PAX's own kernel symbols. No other kernel or
  file-system source was consulted.

## Colliding journal reuse guards

- Read PAX's `kernel/journal`, `kernel/block`, `kernel/ext2`,
  `kernel/kmain_journal_wx.lu` and `tests/mpx6-journal.d/wx.py` at
  `7dc781f0` for the bitmap snapshots, commit tickets, guard key lookup
  and test fixture. Compared the earlier guard work in #411, #427 and
  #880. No other implementation was read.
- The cut test reuses `tests/mpx6-journal.d/large-fixture.py` and the
  write path's `wspan` and `wrote` as `kernel/tree` calls them. The
  pinned e2fsprogs are used only as programs: `mke2fs`, `debugfs`'s
  `stat` and `cat`, and `e2fsck` with `-E journal_only` and `-fn`.

## Clustered reads after the wait limit

- PAX at `b01f7ea11`: `kernel/tree` for held leaves, index growth,
  truncation and writes; `kernel/ext2` and `kernel/volume` for the block
  map; `kernel/block` and `kernel/ahci` for cached keys, page lists,
  command completion and error counts; `kernel/user` and `kernel/files`
  for retry, offset and destination checks. No other kernel source.
- Read and pread probes on disposable ext3 images with 4 KiB blocks,
  including independent file dumps and disk checks.

## Large reads from a volume (#849)

- Read PAX at `87c606ff`: `kernel/tree`, `kernel/block`, `kernel/files`,
  `kernel/user`, `kernel/ext2`, `kernel/uaccess` and the existing cache
  probes, to reuse their page cache, prefetch queue and restart rules.
- The read probe uses the author's knowledge of POSIX.1-2024 `read`,
  `pread` and `lseek`, and the Adler-32 checksum in RFC 1950, checked
  against Python's `zlib.adler32`. No other kernel or library source
  was consulted.

## Demand paging for volume executables (#849)

- Read PAX at `e6015abb`: `kernel/tree`, `kernel/files`, `kernel/vm`,
  `kernel/uaccess`, `kernel/paging`, `kernel/process`, `kernel/elf`,
  `kernel/execctx`, `kernel/user`, `kernel/sched`, `kernel/interrupts`,
  `kernel/frames`, `kernel/block`, `kernel/ext2`, `kernel/volume` and
  `kernel/procfs` for existing file, mapping, fault and I/O contracts.
  The cache uses PAX's own sparse page index and private file mappings.
- Read the issue's observations, PAX's prior I/O design, `user/elf/churn.c`,
  `tests/mpx6-ext2-cache.d` and the SMP and CPU checks at the same base for
  the workload, counters, boot fixtures and lock checks.
- From knowledge of System V gABI ELF program loading and Linux man-pages
  6.x `execve(2)`, `open(2)`, `mmap(2)`, `mprotect(2)`, `fork(2)` and
  `truncate(2)`: segment boundaries, private copies, shared writes, busy
  executables and the probe's calls. No other kernel's or libc's source
  was read or copied.

## pax#849 — the disk waits left under the kernel lock: ordered writes, the journal's commit, sync, write-through, raw I/O, USB disks (2026-12-15)

No kernel, file system, journal, block-layer, driver or USB stack implementation source was read. Each disk's
chain of ordered requests (`kernel/block`), the committing transaction beside the running one
(`kernel/journal`), the waits at a call's start and end (`kernel/tree`, `kernel/user`, `kernel/fstab`), raw
I/O through the chain (`kernel/files`) and the stage-at-a-time Bulk-Only command (`kernel/usb_storage`,
`kernel/xhci`) are this project's own, written from its existing code and the documents below.

| source | version | consulted for |
|---|---|---|
| PAX's own `kernel/block`, `kernel/journal`, `kernel/ext2`, `kernel/usb_storage`, `kernel/xhci` and the first change's design for pax#849 | this branch's base | read: the order classes, the commit's and checkpoint's order, the reuse guards, the request record, the queue and the wait off the lock this change extends |
| ext4 disk-layout documentation, `journal.rst` | as cited by `kernel/journal` | knowledge: the commit's order (log blocks, a barrier, the commit block), the checkpoint, revocation; nothing new read |
| Intel xHCI Requirements Specification | 1.2 | knowledge: an event TRB's cycle bit, which marks an event ring entry the controller has written (the event ring's management), read off the lock to wake a wait |
| USB Mass Storage Class, Bulk-Only Transport | 1.0 | knowledge: the CBW, data and CSW stages and their recovery, unchanged, now taken one stage at a time |
| man-pages `fsync(2)`, `sync(2)`, `syncfs(2)`, `open(2)` (`O_SYNC`), `mount(8)` (`sync`) | 6.x | what each call promises on the disk when it returns |

## Observational image ownership (2026-11-29)

- PAX's own `tools/distribution-root`, `tools/mkdistribution`, installation
  baselines and placement helpers at `6906a44d`: read for unchanged archive
  serialization, placement-site provenance and carried support paths.
- Paxage's public `docs/FORMAT.md` (F2 and F5), `docs/CLI.md` and
  `src/literal_test.lu` at `e7703df9`: read for observational data literals,
  field meanings and the distinction between data syntax and manifest validation.
- The independent newc census was written from this project's existing writer's
  framing and general knowledge of newc, without reading another archiver.
  No kernel, firmware, driver or package-manager implementation was copied.

## pxg image integration (2026-11-13)

- PAX's own `tools/mkden`, `tools/mkdistribution`, `tools/distribution-root`,
  `tools/mkpax-release` and installer suites at `bbe91e16`: read and reused
  for the source pin, static builder, image input, identity and installed-root rows.
- The package manager's public source at `a497e373`, specifically
  `tools/build`, `tools/lib-toolchain.sh`, its toolchain pin and reader/refusal
  tests: read to invoke its static build unmodified, with its own compiler,
  interpreter and std, and to assert its existing diagnostics. Only its
  production executable is an image input.
- Wolf and Lupin release archives, binutils, the C compiler and static C
  runtime, QEMU, OVMF and filesystem checkers: binary build/test tools only.
  No other package manager's, kernel's, libc's, archiver's, compressor's,
  TLS library's or HTTP library's implementation was read.

The clean-room rule requires this log. Every lane adds its
entries: what it consulted, at which version, for which file, and how
(read, black-box run, or the author's own knowledge with no text copied).
**Linux kernel source is never an entry**: the allowed Linux material is the
uapi headers, the syscall tables, `Documentation/`, and black-box behaviour.

## pxg repin to v0.6.0 (2026-12-29)

- The package manager's public source at `e6101ba4`, the commit of its release 0.6.0: its changelog, `src/version/version.lu`, the
  usage text in `src/paxage.lu`, `src/live`, `src/qualify`, `docs/CLI.md`, `docs/TRANSACTIONS.md`, `tools/check-transactions` and its
  `wolf-toolchain.toml`, read for the version line, the usage text and the empty status that the rows hold, what the running system
  refuses, and what the test fixtures need. Its build is invoked unmodified. No other package manager's, kernel's, libc's or
  archiver's implementation was read.

## pxg repin to v0.3.0 (2026-12-12)

- The package manager's public source at tag `v0.3.0` (`ed35fd52`): its changelog, `src/version/version.lu`,
  the usage text in `src/paxage.lu` and its `wolf-toolchain.toml`, read for the new version line, the usage text
  the image's `--help` row holds and the compiler pin its static build uses. Its build is invoked unmodified.
  No other package manager's, kernel's, libc's or archiver's implementation was read.

## px236 — file status ioctls (2026-12-15)

No kernel or libc implementation source was read. Linux's behaviour was
measured with the original `user/elf/ioctlflags.c`, statically linked
with glibc 2.39 and run twice on Linux 7.2.14-arch1-1. The two runs
produced the same `tests/mpx5-pty.d/linux/ioctlflags.txt`. The identical
executable then ran in PAX under QEMU 8.2.2 (SeaBIOS and OVMF).

| source | version | consulted for |
|---|---|---|
| Linux man-pages `ioctl(2)`, `ioctl_tty(2)`, `fcntl(2)`, `F_GETFL(2const)`, `pipe(7)`, `pty(7)` | 6.20 | Read: `EBADF`, `EFAULT` and `ENOTTY`, file status flags (shared by duplicated descriptors), `F_GETFL` / `F_SETFL`, pipe nonblocking and async modes, pty allocation. |
| `user/elf/ioctlflags.c` on Linux | black box | Observed both directions of each flag change, failures and ordering, `F_GETFL` through both duplicates, untouched peer and descriptor flags, and interplay with `F_SETFL`. `FIONBIO` changes only `O_NONBLOCK`; `FIOASYNC` and `F_SETFL` can change `O_ASYNC` on both pipe and pty ends. A regular file and `/dev/null` return `ENOTTY` on `FIOASYNC` enable, succeed on disable, and ignore the async bit in `F_SETFL`. `SIGIO` ownership and delivery are not covered. |

## px78 — install on metal: USB mass storage, the allow-list, RST refused (2026-10-29)

No kernel, firmware, hypervisor, driver, bootloader or partition-tool
implementation source was read. `kernel/usb_storage` (Bulk-Only Transport
and the SCSI commands a USB disk answers), the xHCI bulk path in
`kernel/xhci`, the virtio-blk serial, the RAID-mode refusal in
`kernel/ahci`, the root's single `dev` entry in `kernel/files`, the
installer's allow-list and stick log (`user/install`) and `paxfat append`
are this project's own, written from the documents below, none copied.
Where a row says "knowledge", the lane worked from its own knowledge of
the published document, not from a copy opened during the lane.

| source | version | consulted for |
|---|---|---|
| USB Mass Storage Class, Bulk-Only Transport | 1.0, 1999 | knowledge: the 31-byte CBW (`USBC`, tag, transfer length, direction, LUN, CDB) and the 13-byte CSW (`USBS`, residue, status 0/1/2), Bulk-Only Mass Storage Reset (class request `FFh`), the reset recovery order (reset, then CLEAR_FEATURE on both bulk endpoints). `kernel/usb_storage` |
| USB Mass Storage Class Specification Overview | 1.4, 2010 | knowledge: interface class 08h, subclass 06h (SCSI transparent command set), protocol 50h (Bulk-Only). `kernel/xhci`'s `storage_interface` |
| SCSI Primary Commands (SPC-4) and Block Commands (SBC-3), T10 drafts | SPC-4 r37, SBC-3 r36 | knowledge: INQUIRY's standard data (peripheral type, RMB, the 16-byte product identification), TEST UNIT READY, REQUEST SENSE (fixed format, sense key, ASC/ASCQ), MODE SENSE(6)'s WP bit, READ CAPACITY(10), READ(10), WRITE(10), SYNCHRONIZE CACHE(10). `kernel/usb_storage` |
| Intel xHCI Requirements Specification | 1.2, May 2019 | as px74, plus knowledge of §4.11.2's Normal TRB (IOC, ISP, CH, TD Size), §4.6.6 Configure Endpoint for bulk endpoints, §4.6.8 Reset Endpoint, §4.6.10 Set TR Dequeue Pointer and §6.2.3's Max Burst Size. The Link TRB's cycle rule (an early link leaves entries a lap old that match the current cycle) was found by a measured stall and fixed in `kernel/xhci`'s `room` |
| USB 3.2 specification bundle | 1.1, June 2022 | as px74, plus §9.6.7 SuperSpeed Endpoint Companion's `bMaxBurst` |
| USB 2.0 specification | 2.0 | as px74, plus §9.4.1 CLEAR_FEATURE(ENDPOINT_HALT) |
| Virtual I/O Device (VIRTIO) | 1.2 | knowledge: virtio-blk's `VIRTIO_BLK_T_GET_ID` (type 8, a 20-byte device ID string). `kernel/vblk` |
| PCI Code and ID Assignment Specification | 1.x | knowledge: class 01h mass storage, subclass 04h RAID, subclass 06h SATA with programming interface 01h AHCI. `kernel/ahci`'s `raid_kind` |
| Microsoft FAT specification (FAT32 FSInfo) | 2005 | as px69, plus FSInfo's free count and next-free hint, kept by an append that never rewrites the whole FAT. `user/disktools/paxfat` |
| man-pages `reboot(2)` | 6.x | `LINUX_REBOOT_CMD_POWER_OFF` (`0x4321fedc`) for `reboot -p`. `user/elf/reboot.S` |
| Linux 7.2.4 (hasu's `/nix/store/j66ih4hz…-linux-7.2.4/bzImage`) under QEMU 8.2.2 | black box | `tools/linux-nodes` with `xhci-pci usb-storage sd_mod` loaded: what `/sys/block/*/device/{model,serial}`, `removable` and `ro` read for NVMe, two SATA disks with models longer than 16 bytes, and two USB disks. Recorded in `notes/px78/linux-ident.txt` (`notes/px78/ident.sh`): a SATA model is the 16-byte SCSI product, trimmed; a USB disk with no serial string has an unreadable `serial`; `removable` is the stick's RMB |

## px84 — large ext2 volumes

No kernel, e2fsprogs, partition-tool, FAT-tool or bootloader implementation
source was read. The prior ext2 layout references below, in particular
`Documentation/filesystems/ext4/group_descr.rst` and `blockgroup.rst`,
were read from the allowed sparse documentation checkout. PAX's own
formatter, installer, checker and block drivers were audited.

- e2fsprogs 1.47.0 in `localhost/px80-ubuntu` ran as a black box:
  `mke2fs -n -F -t ext2 -b 4096` and the documented `/etc/mke2fs.conf`
  established 16 KiB/inode below 4 TiB and 32 KiB/inode at 4 TiB through
  the legacy 32-bit-block maximum. `e2fsck -fn` and `dumpe2fs -h` checked
  8 GiB, 64 GiB, 500 GB, 4 TB and 16 TiB less one 4 KiB block.
- The UEFI GPT and Microsoft FAT layout references already cited for px69
  underpin the bounded independent checks: the saturated protective MBR,
  both GPT CRCs and 64-bit LBAs, and an unchanged 64 MiB FAT32 ESP.
  `user/disktools.pin`'s gdisk 1.0.10 and dosfstools 4.2 packages were
  digest-checked and extracted without package scripts, then run only.
- Linux 7.3.0-4-cachyos ran under QEMU 8.2.2, using `tools/linux-blk`
  and the same static `user/elf/bigdisk.c` as PAX. Linux-written bytes
  were read on PAX through virtio and NVMe; PAX-written bytes were read
  by Linux. The file's inode and both data blocks were beyond 2 TiB.
  Only kernel/module binaries and module dependency manifests were used.
- The large-install fixture uses QEMU's `detect-zeroes=unmap,discard=unmap`
  on its sparse host backing file. It does not omit any guest inode-table
  write or enable ext4's lazy initialization. Local timings name whether
  this backing-file optimization was enabled.

## px74 — xHCI and USB keyboards (2026-10-27)

No kernel, firmware, hypervisor or USB driver's implementation source was
read. The Linux guest is an unmodified kernel binary; `modules.builtin`
was read only to confirm built-in xHCI and HID support. The test program
includes the installed Linux uapi `linux/input.h` for `EVIOCGREP` (250 ms
and 33 ms, measured), not a driver header. Existing PAX PCI, virtio,
interrupt, console and px70 keyboard-test code are this project's own.
The release-build follow-up also read the project's own wolf compiler
`crates/wolf_wir/src/midend/rangeopt.rs` and
`crates/wolf_codegen_llvm/src/lib.rs` (range analysis and the documented
`WOLF_CLANG` seam), and px75's `f57d3770` change description. The measured
compiler remains the pinned 0.2.35 archive; the capture wrapper preserves
clang's arguments. `kernel/usb_topology` contains the same specification-
derived helpers extracted from `kernel/xhci`, not a second implementation.

| source | version | consulted for |
|---|---|---|
| [Intel xHCI Requirements Specification](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/extensible-host-controler-interface-usb-xhci.pdf) | 1.2, May 2019 | Read §§4.2–4.3, 4.9, 4.17, 4.20; operational/runtime registers; §6.2 slot and endpoint contexts; §6.4 TRBs; §7.1 legacy ownership. `kernel/xhci`: rings, context sizes, root ports, routing and TT fields, scratchpads, INTx. |
| [USB 2.0 specification bundle](https://www.usb.org/sites/default/files/usb_20_20250603.zip), `usb_20.pdf` | 2.0 | Read chapter 9's device/configuration/interface/endpoint descriptors and requests; chapter 11's hub descriptor, power, reset, status and change acknowledgement. `kernel/xhci`: bounded descriptor walking and USB2 hubs. |
| [USB 3.2 specification bundle](https://usb.org/sites/default/files/usb_32_202206_0.zip), `USB 3.2 Revision 1.1.pdf` | 1.1, June 2022 | Read §8.9 route nibbles, §9.1.2 enumeration and §10.16 hub requests. Hubs are chapter 10 in this revision, not chapter 11. SuperSpeed devices are enumerated but not driven. |
| [Device Class Definition for HID](https://www.usb.org/sites/default/files/documents/hid1_11.pdf) | 1.11 | Read §7.2.4 SET_IDLE, §7.2.6 SET_PROTOCOL, appendices B/C/F: eight-byte boot reports, six unordered usages, rollover, host repeat and lock state. |
| [HID Usage Tables](https://www.usb.org/sites/default/files/hut1_7.pdf) | 1.7, §10 | Read the keyboard/keypad usage table. `kernel/usb_keys` maps usages to PAX's physical-key identifiers, not a second character table. |
| Linux guest, QEMU and the original `user/elf/usbkeys.c` probe | Linux 7.3.0-4-cachyos; QEMU 8.2.2 | Black-box key bytes, repeat settings/timestamps, hot-unplug and replug. Kernel binary digest and raw records in `notes/px74/`; no Linux implementation source read. |

## px00 — the harness (2026-10-02)

**Linux: nothing.** `wolf/refs/repos/linux` was not opened; no Linux file of
any kind was read. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` | 0BSD | read: General Notes, Requests Delimiters, Base Revisions and their summary, Memory Layout at Entry, x86-64 Machine State at Entry, Features (request/response), Firmware Type Feature | `boot/stub/pax-stub.s` (marker, tag and request words), `boot/stub/linker.ld`, `docs/BOOT.md` |
| Limine `CONFIG.md`, `USAGE.md` | Limine `v12.9.1` | BSD-2-Clause | read: config file location and syntax, global `timeout`/`quiet`, the `limine` protocol entry; hybrid ISO creation and `bios-install` | `boot/limine.conf`, `tools/mkimage` |
| Limine release binary `limine-binary.tar.gz` | `v12.9.1`, sha256 `5cdebc51…` | BSD-2-Clause | fetched by digest and run, never vendored; its `Makefile` read to build the host tool | `tools/fetch-limine`, the image |
| QEMU (`isa-debug-exit`, `-gdb`/`-S`, `-no-reboot`, pflash firmware, `-serial file:`) | 11.1.1 (macOS), Ubuntu's apt build (CI) | GPL-2.0 (a program we run) | the author's own knowledge of the documented options, then black-box: status 33 for `0x10` measured on both hosts | `tools/qemu-run`, `tools/qemu-gdb` |
| Intel 64 and IA-32 SDM, vol. 2 and 3 | — | — | the author's own knowledge: `IN`/`OUT`/`HLT`/`CLI`; `CR4.OSFXSR` and #UD for SSE | the stub; `docs/BOOT.md` clause 3 |
| PC16550D UART register map (base+0 THR, base+5 LSR, bit 5 THR empty) | — | — | the author's own knowledge | the stub's `puts` |
| multiboot2 specification; UEFI specification 2.10 (PE32+, boot services, `ExitBootServices`) | — | GNU FDL; UEFI Forum | the author's own knowledge, for the comparison only | `docs/BOOT.md` |
| xorriso, `as`/`ld` (GNU binutils), gdb | distro builds | GPL-3.0 (programs we run) | run | `tools/mkimage`, `tools/build-stub`, `tools/qemu-gdb` |

## kw05 — the first boot, M-KW (2026-10-03)

**Linux: nothing.** No Linux file of any kind was read, and no glibc source.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b7…` (as px00) | 0BSD | px00's reading, through `docs/BOOT.md` and `boot/stub/pax-stub.s`: the request markers, base revision 6 and its third word, entry state (64 KiB stack, a zero return address, long mode, higher half) | `boot/start.S`, `boot/kernel.ld` |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge: argument registers (`%edi`, `%esi`, …), `%rax` result, 16-byte stack alignment at a call, the red zone | `boot/io.S`, `boot/start.S`, `tools/build-kernel`'s red-zone check |
| Intel 64 and IA-32 SDM, vol. 2 | — | — | the author's own knowledge: `IN`/`OUT`/`CLI`/`HLT`/`DIV` | `boot/io.S`, `boot/start.S` |
| PC16550D UART register map | — | — | the author's own knowledge, as px00 | `boot/io.S`'s `puts` |
| QEMU `isa-debug-exit` | as px00 | GPL-2.0 (a program we run) | black-box: status `(v << 1) | 1` (33 for `0x10`, 3 for `0x01`) measured | `boot/io.S`, `tests/mkw` |
| the wolf spec (`spec/04-abi.md` §5–§6, `spec/08-package.md`) and wolf-lang's kw04 gate stubs | wolf-lang kw05 | the project's own | read | `kernel/*.lu`, `kernel/wolf.pkg`, `boot/io.S` (`wolf_trap`'s signature) |
| GNU binutils (`nm`, `objdump`, `as`), LLVM `clang`/`ld.lld` | distro builds | programs we run | run | `tools/build-kernel` |

## px01 — first light, M-PX1 (2026-10-03)

**Linux: nothing.** No Linux file of any kind was read, and no glibc
source. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (fetched from its repository, as px00) | 0BSD | read: Features (request/response layout), Bootloader Info, Firmware Type, HHDM, Memory Map (types, sorting, alignment), Paging Mode (the x86-64 default), Memory Layout at Entry (the HHDM may vary between boots), Base Revision 6 | `boot/start.S` (the four requests), `boot/limine.S`, `kernel/boot_info`, `tests/mpx1`'s A2 shapes |
| PC16550D UART register map | public datasheet facts | — | the author's own knowledge: register offsets (THR/RBR, IER, FCR, LCR, MCR, LSR, SCR), LCR's DLAB, the divisor latch, 8N1, FCR's enable/clear/trigger bits, MCR's loopback/OUT2, LSR's data-ready and THR-empty bits, the 1.8432 MHz clock (divisor 1 = 115200) | `kernel/serial` |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge, as kw05 | `boot/limine.S`, `boot/io.S` |
| Intel 64 and IA-32 SDM, vol. 2 and 3 | — | — | the author's own knowledge: `IN`/`OUT`/`CLI`/`HLT`; `RFLAGS.IF` (bit 9) | `boot/io.S`, `tools/qemu-halt` |
| QEMU human monitor (`-monitor pipe:`, `info registers`, `quit`) | 11.1.1 (kasumi, hasu), Ubuntu's apt build (CI) | GPL-2.0 (a program we run) | the author's own knowledge of the documented options, then black-box: the `RIP=… RFL=… HLT=` line measured under TCG and KVM | `tools/qemu-halt` |
| the wolf spec (`spec/04-abi.md` §5–§6, `spec/05-conformance.md` `[conf.trap.set]`, `spec/01-grammar.md` §2) and wolf-lang's `crates/wolf_rt/src/native.rs` `trap_code` / `crates/wolf_driver/src/main.rs` (`--emit=obj`) | wolf-lang `8e36bc1a` (v0.2.22) | the project's own | read | `kernel/panic` (the hook's signature, kind numbers), `tools/build-kernel` (the multi-object output) |
| GNU binutils (`nm -S`), LLVM `clang`/`ld.lld`, xorriso | distro builds | programs we run | run | `tools/build-kernel`, `tools/qemu-halt` |


## px04 — the census (2026-10-04)

**Linux: the syscall table only.** From the planning repo's sparse refs
clone (`wolf/refs/repos/linux` at `3b7cab693`), exactly one file was
opened: `arch/x86/entry/syscalls/syscall_64.tbl`, for numbers and names
(`tools/census/syscall_64.csv`). No uapi header was needed; no other
Linux file of any kind was read, and no glibc source. Everything else
about Linux and glibc in `docs/CENSUS.md` is black-box behaviour of
programs run in a container on kasumi (host kernel 7.2.3-1-cachyos).
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| `arch/x86/entry/syscalls/syscall_64.tbl` | refs clone `3b7cab693` | GPL-2.0 WITH Linux-syscall-note | read: numbers, ABI column, names (facts of the ABI) | `tools/census/syscall_64.csv` |
| strace | 7.2 (Arch `strace 7.2-1`) | LGPL-2.1+ (a program we run) | run: `-ff -o`, `-f -c`, `-y`, `-s`, `-e inject=…:error=ENOSYS`, `--kill-on-exit`, `--argv0` (from `strace -h`); its decoded output is the census's only input | `tools/census/inside/trace.sh`, `tally.py`, `inject-wrap.c` |
| GNU gdb | 18.1 | GPL-3.0 (a program we run) | run: `starti`, `info auxv`, `catch syscall`, access watchpoints, the Python API (the author's own knowledge of the documented interface) | `tools/census/inside/auxv.py` |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge: the initial process stack (argc, argv, NULL, envp, NULL, auxv pairs to `AT_NULL`), `AT_IGNORE` = 1, `AT_SYSINFO_EHDR` = 33 | `tools/census/inside/auxv.py` |
| ptrace on x86-64 | — | — | the author's own knowledge, confirmed black-box (counts agree with strace's): at a syscall-entry stop `rax` holds `-ENOSYS` and `orig_rax` the number | `auxv.py`'s vDSO count |
| podman | 6.1.3 (kasumi) | Apache-2.0 (a program we run) | run, rootless, a lane-private store | `tools/census/census` |
| Arch Linux `archlinux:base-devel` | digest `sha256:8185e444…`, then `pacman -Syu` on 2026-10-04 (`out/image-pacman-Q.txt`) | various (programs we run) | run: the traced userspace (glibc 2.44, bash 5.3.20, dash 0.5.13.4, pacman 7.1.0, gcc 16.2.1, make 4.4.1, OpenSSH 10.5p1, curl 8.22.0) | every workload |
| boreutils | `010f3144a9ba…` | GPL-3.0 (the project's own) | read: `tools/difftest` (its CLI, `--bin`, the case-result lines), `tools/build` (the link), `wolf-toolchain.toml` (the std pin); run: the suite | `workloads/boreutils-*.sh`, `inject.sh`, `stage.sh` |
| lobo | release v0.1.1 (archive `6e21e151…`), trunk `f79418d1181d…` for lobo's live site (the directory `tools/census/inside/stage.sh` fetches) | GPL-3.0 (the project's own) | read: the live site's four shell scripts and its configs; run: lobo | `workloads/lobo.sh` |
| wolf | release v0.2.22 (archive `df0f2fea…`) | the project's own | run: `wolf build --release` (the link line read from `--verbose`), `wolf run` | `stage.sh` |

## px02 — physical frames (2026-10-04)

**Linux: nothing.** No Linux file of any kind was read, and no glibc
source. Permissively licensed kernels: none consulted (the bitmap
allocator is the author's own knowledge of a textbook structure).

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (fetched from its repository, as px00/px01) | 0BSD | read: Memory Layout at Entry (what the HHDM maps at base revision 3 and later; the image physically contiguous at one offset), Memory Map Feature (the types, sorted entries, usable and bootloader-reclaimable entries 4 KiB aligned and never overlapping, executable/module entries illustrative only), Executable Address Feature (id words, `physical_base`, `virtual_base`), HHDM Feature | `boot/start.S` (the sixth request), `kernel/boot_info` (every layout offset), `kernel/frames` |
| the wolf spec (`spec/02-memory-model.md` `[mem.unsafe.volatile]`, `[mem.prov.expose]`, `[mem.prov.device]`, `[mem.unsafe.sig]`) and wolf-lang's kw06/kw07 fixtures (`crates/wolf_driver/tests/fixtures/freestanding_device/kmain_device.lu`, `fixtures/volatile/vol.lu`) | wolf-lang `eb955c3b` | the project's own | read | `kernel/boot_info`, `kernel/frames`, `kernel/kmain_frames.lu` (the spellings `N as *T`, `*p`, `with_addr`, `read_volatile`/`write_volatile`; `*T` only in private signatures) |
| wolf-lang `crates/wolf_driver/src/main.rs` (`version_identity`, `WOLF_COMMIT`) | wolf-lang `eb955c3b` | the project's own | read | `tools/fetch-wolf` (stamping a source build so `--version` names its commit) |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge, as kw05 | `boot/limine.S` |
| GNU `ld` / LLVM `ld.lld` linker-script symbol assignment | distro builds | programs we run | the author's own knowledge | `boot/kernel.ld` (`__pax_image_start`, `__pax_image_end`) |

## px03 — paging (2026-10-04)

**Linux: nothing.** No Linux file of any kind was read, and no glibc
source. Permissively licensed kernels: none consulted (the paging
structure is the architecture manuals'; the code is the author's own).

| source | version | licence | how | used for |
|---|---|---|---|---|
| Intel 64 and IA-32 Architectures SDM, vol. 3A, ch. 4 "Paging": §4.1.3 (paging-mode modifiers: CR0.WP, IA32_EFER.NXE), §4.5 (4-level paging and its entry-format tables: PML4E, PDPTE referencing a PD, PDE mapping a 2 MiB page, PDE referencing a PT, PTE), §4.6 (access rights: the combination over levels, supervisor writes under CR0.WP, execute-disable), §4.10.4 (invalidation: MOV to CR3, INVLPG, CR4.PGE) | — | — | the author's own knowledge of the named sections; no text copied | `kernel/paging` (entry bits, indices, the walk, W^X, the switch), `boot/cpu.S` |
| Intel SDM vol. 2 (MOV to/from control registers, RDMSR, WRMSR, INVLPG, CPUID leaf 0x80000001 EDX bit 20); vol. 3A §2.2.1 (IA32_EFER bits), §2.5 (CR0, CR3, CR4), §6.15 (#DF; a fault while delivering #DF is a triple fault) | — | — | the author's own knowledge | `boot/cpu.S`, `tools/qemu-fault`, `kmain_text_write.lu`'s argument |
| AMD64 Architecture Programmer's Manual, vol. 2: §3.1.7 (EFER), §5.3 (long-mode page translation), §5.4 (page-translation-table entry fields), §5.5 (TLB invalidation), §5.6 (page protection: NX, WP) | — | — | the author's own knowledge, as a cross-check of the Intel sections | `kernel/paging`, `boot/cpu.S` |
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (as px00–px02) | 0BSD | read: Base Revision Changes Summary (what the HHDM maps at revisions 3 and 4; no identity map since revision 1), Memory Layout at Entry (PT_LOAD permissions, one uniform virtual-to-physical offset, bootloader page tables in bootloader-reclaimable memory), Caching (x86-64: WB through PAT0), x86-64 Machine State at Entry (CR0.WP, EFER.NXE when available, every other CR0/CR4/EFER bit clear and IDTR limit 0 at revision 5 and later; GDT and stack in bootloader-reclaimable memory) | `kernel/paging` (what the HHDM keeps, what it leaves out), `kmain_text_write.lu` |
| QEMU human monitor (`info registers`, `info tlb`, `info mem`, `xp /Ngx`, `print`, `info status`) and options `-no-shutdown`, `-d int,cpu_reset`, `-D` | 11.1.1 (kasumi, hasu), Ubuntu's 8.2 (CI) | GPL-2.0 (a program we run) | the author's own knowledge of the documented commands, then black-box: `info tlb`'s nine flag columns (X G P D A C T U W) measured on a kernel with known mappings; `$cr3` in an expression works on 11.1.1 and is "unknown register" on 8.2 (CI run 37180318852); a triple fault under `-no-reboot -no-shutdown` pauses the machine ("paused (shutdown)") with CR2 intact, on TCG and KVM | `tools/qemu-halt --cmd`, `tools/qemu-fault`, `lib.sh`'s `mon_cmd`, `tests/mpx2-paging` |
| GNU binutils `readelf -lW`, `nm` | distro builds | programs we run | run | `tests/mpx2-paging` G1 |


## kw10 — interrupts (2026-10-04)

**Linux: nothing.** No Linux file of any kind was read, and no glibc
source. Permissively licensed kernels: none consulted (the trampoline,
the tables and the handlers are the architecture manuals' structures;
the code is the author's own).

| source | version | licence | how | used for |
|---|---|---|---|---|
| Intel 64 and IA-32 Architectures SDM, vol. 3A, ch. 6 "Interrupt and Exception Handling": §6.10 (IDTR), §6.12.1 (interrupt vs trap gates and IF), §6.13 (error code), §6.14.1 (64-bit mode IDT: the 16-byte gate, Figure 6-8), §6.14.2 (the 64-bit stack frame: SS, RSP, RFLAGS, CS, RIP pushed unconditionally, the stack aligned to 16 first), §6.14.3 (IRET in IA-32e mode), §6.14.5 (the interrupt stack table), §6.15 (exception and interrupt reference: interrupts 0-31, #PF's error code and CR2, #DF and Table 6-5's contributory/page-fault classes), Table 6-1 (vectors, names, which push an error code) | — | — | the author's own knowledge of the named sections; no text copied | `boot/isr.S`, `kernel/idt`, `kernel/interrupts` (the names), `kmain_double_fault.lu`'s argument |
| Intel SDM vol. 3A §3.4.5 (segment descriptors, Figure 3-8), §3.5.1 (descriptor tables), §7.2.3 (the TSS descriptor in 64-bit mode), §7.7 (task management in 64-bit mode: the 64-bit TSS, Figure 7-11, IST1-7, the I/O map base); §4.7 (#PF error code bits); §11.4.1, §11.4.4, §11.5.1, §11.5.4, §11.12.3 and Table 11-1 (the local APIC: its MMIO page and IA32_APIC_BASE, the LVT and ExtINT, the APIC timer, the register offsets); §4.9.2 (PCD/PWT and the PAT's power-on entries) | — | — | the author's own knowledge | `kernel/gdt`, `kernel/apic`, `kmain_text_write.lu` |
| Intel SDM vol. 2 (LGDT, LIDT, LTR, IRETQ, RET far, STI's one-instruction interrupt shadow, HLT, MOV from CR2, RDMSR) | — | — | the author's own knowledge | `boot/isr.S`, `boot/cpu.S` |
| AMD64 Architecture Programmer's Manual, vol. 2: §4.8 (long-mode segment descriptors, the system-segment and gate formats), §8.2 and Table 8-1 (vectors; #VC 29 and #SX 30 push an error code; 28 the hypervisor injection exception), §8.4 (error codes), §8.9 (long-mode interrupt control transfers: gates, the stack frame, IST), §12.2.5 (the 64-bit TSS) | — | — | the author's own knowledge, as a cross-check of the Intel sections and for vectors 28-30 | `boot/isr.S` (the error-code set), `kernel/interrupts` (the names), `kernel/gdt` |
| Intel 8259A programmable interrupt controller data sheet (ICW1-ICW4, OCW1-OCW3, the in-service register, the spurious IR7 request) and Intel 8254 programmable interval timer data sheet (the control word, mode 2, the counter's 1.193182 MHz input as the PC wires it); the PC's port assignments (0x20/0x21, 0xa0/0xa1, 0x40-0x43) | — | — | the author's own knowledge | `kernel/timer` |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge: %rdi, the callee-saved registers, %rsp 16-aligned at a call, DF clear at entry | `boot/isr.S`'s common path |
| the wolf spec (`spec/04-abi.md` `[abi.interrupt]`, `[abi.layout.packed]`, `[abi.layout.query]`, `[abi.link.extern]`; `spec/02-memory-model.md` `[mem.static]`) and the kw10 witness (`crates/wolf_driver/tests/fixtures/freestanding_interrupt/`) | wolf-lang `kw10` branch over `6a4e6151` (PR wolf-lang#578) | the project's own | written by this lane | the frame, the tables in assembly-reserved .bss, the handler's shape |
| QEMU human monitor (`info registers` — CR2, RSP, CS/SS/TR, GDT=, IDT=; `info pic`; `info lapic`) | 11.1.1 (kasumi), Ubuntu's 8.2 (CI) | GPL-2.0 (a program we run) | black-box: Limine leaves the local APIC enabled with LINT0 masked (LVT0 `0x00018700` under SeaBIOS, `0x00010700` under OVMF) and the 8259's IRR holding line 0 — measured, not read | `kernel/apic`, `tests/mpx2-interrupts` I1, I4, I6 |

## px05 — the archive pin, the workarounds retired (2026-10-04)

**Linux: nothing.** No Linux file of any kind was read, and no glibc
source. Permissively licensed kernels: none consulted. No new hardware
fact: every register, bit and layout `serial`, `frames` and `paging`
name was already cited by px01-px03; px05 only gave them names.

| source | version | licence | how | used for |
|---|---|---|---|---|
| the wolf spec (`spec/04-abi.md` `[abi.layout.c]`, `[abi.layout.query]`; `spec/02-memory-model.md` `[mem.static]` .1-.3) and wolf-lang's witnesses `corpus/comptime/offset_of_layout.lu`, `corpus/memory/packed_fields_at_offset_of.lu` | wolf-lang `v0.2.23` (`8edac3ee`) | the project's own | read | `frames`' `FrameState` (a field read or written as a scalar at its `offset_of` is an ordinary raw access on every machine), the module `var` and its accessor, `const` initializers naming other `const`s |
| wolf-lang release v0.2.23 (403069562) and wolf-interp release v0.1.46 (403040421): asset digests from the release API | — | — | read | `kernel/wolf.pin` (the x86_64-unknown-linux-gnu archive, `6f505eb5…`) |
| wolf-lang `git log`/`git diff 6a4e6151..v0.2.23` | — | the project's own | read | that no compiler source moved between the source pin and the tag |

## px07 — the scheduler (2026-10-06)

**Linux: nothing.** No Linux file of any kind was read, and no glibc or
other libc source. Permissively licensed kernels: none consulted. The
design — a frame saved on the interrupted thread's own stack and
resumed by `iretq`, a hand-built frame for a voluntary switch, a FIFO
run queue, an idle thread that halts, reaping a dead thread's stack from
another thread, a test-and-test-and-set lock with interrupts off — is
textbook operating-systems material, written from the manuals' mechanics
below; no kernel's code was looked at.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Intel SDM vol. 3A ch. 6: §6.8.1 (masking maskable interrupts: IF, CLI, STI), §6.12.1 (a call through an interrupt gate: no stack switch without a privilege change, IF cleared), §6.14.2 (the 64-bit mode frame: RSP aligned to 16, SS, RSP, RFLAGS, CS, RIP pushed unconditionally), §6.14.3 (IRET in IA-32e mode pops all five at the same privilege), §6.15 interrupt 8 and Table 6-5 (a page fault while delivering a page fault is a double fault; #DF's saved CS:RIP undefined), interrupt 14 and §4.7 (CR2 holds the faulting linear address) | — | — | the author's own knowledge of the named sections; no text copied | `boot/isr.S` (the resumed frame), `boot/sched.S` (`pax_switch`'s frame, `pax_irq_save`/`restore`), `kernel/sched` (the guard), `kernel/interrupts` (the stack-overflow panic from #DF's CR2) |
| Intel SDM vol. 3A §9.1.2 (bus locking: a LOCK-prefixed read-modify-write is atomic against every processor) and vol. 2 (CMPXCHG, PAUSE, PUSHF/POPF, HLT, IRET) | — | — | the author's own knowledge | `kernel/sync`, `boot/sched.S` |
| AMD64 APM vol. 2 §8.9.3 (the long-mode interrupt stack frame), §8.9.5 (IRET in long mode) | — | — | the author's own knowledge, as a cross-check of the Intel sections | `boot/sched.S` |
| Intel 8259A data sheet (a request stays in the IRR while masked by IF, so a tick deferred by a held lock is taken at the STI) | — | — | the author's own knowledge | `kernel/sync`'s argument |
| System V AMD64 psABI | 1.0 | — | the author's own knowledge: callee-saved registers survive `pax_switch`, %rsp 8 mod 16 at a function's entry, %rdi the first argument | `boot/sched.S` |
| the wolf spec at v0.2.24: `spec/03-concurrency.md` §1 `[conc.mm.atomic]` (`.order`, `.raw` .1-.5, `[conc.mm.fence]`), `spec/04-abi.md` `[abi.interrupt]`, `[abi.c.export]`, `[abi.link.extern]`, `spec/02-memory-model.md` (`read_volatile`/`write_volatile`), `spec/01-grammar.md` `[gram.inv.kw]` (`spawn` is reserved) | wolf-lang `v0.2.24` (`294d626d`) | the project's own | read | the lock's orders, a thread body named by `extern "c" let`, the record's words read volatile |
| wolf-lang release v0.2.24 (404332628) and wolf-interp release v0.1.47 (404283632): asset digests from the release API | — | — | read | `kernel/wolf.pin` (the x86_64-unknown-linux-gnu archive, `501d6d3f…`) |

## px06 — the kernel heap (2026-10-06)

**Linux: nothing.** No Linux file of any kind was read, and no glibc or
other libc source. Permissively licensed kernels: none consulted. The
allocator (address-ordered first-fit page runs with boundary tags,
power-of-two size classes with an allocated map per page) is the
author's own design from general knowledge of allocators; no allocator's
source was read.

| source | version | licence | how | used for |
|---|---|---|---|---|
| the wolf spec, `spec/04-abi.md` `[abi.target.none]`, `[abi.target.none.hooks]`, `[abi.target.none.alloc]`; `spec/02-memory-model.md` `[mem.static]`, `[mem.region.account.2]` | wolf-lang `v0.2.24` (`294d626d`) | the project's own | read | the hook pair's contract (align 16, sizes multiples of 16, a null traps `alloc-contract`, free once with its own size, root grants never freed, no lock), `live_region_bytes`, module state only in `unsafe` |
| wolf-lang `crates/wolf_rt_none/src/{lib,native,str}.rs`, `crates/wolf_rt/src/{list,map}.rs` (doc comments and the sizes they ask) | `v0.2.24` | the project's own | read | the region chunk ladder (1 KiB doubling to 1 MiB, +16-byte link), the 64-byte region header, the strbuf (32-byte header, 64-byte first buffer), List and Map doubling from 8, Map's linear scan: the size classes and §3's numbers |
| wolf-lang's kw12 witness `crates/wolf_driver/tests/fixtures/freestanding_alloc/` and `tests/freestanding_alloc.rs` | `v0.2.24` | the project's own | read | the hook's shape in wolf, the archive's name beside the object (`K.rt-none.a`) and its place in the link |
| wolf-lang `crates/wolf_wir/src/midend/rangeopt.rs` (the `Lshr` arm) | `v0.2.24` | the project's own | read, to point wolf-lang#600 at its likely cause | the issue only |
| wolf-lang release v0.2.24 (404332628) and wolf-interp release v0.1.47 (404283632): asset digests from the release API, the x86-64 archive re-hashed on kasumi | — | — | read | `kernel/wolf.pin` (`501d6d3f…`) |
| Intel SDM vol. 3A ch. 4 (§4.5 the paging structures, §4.10.4 TLB invalidation) and AMD64 APM vol. 2 ch. 5 (§5.3, §5.4) | — | — | the author's own knowledge, as px03 cited them | the heap's slot, its pages mapped RW+NX, never unmapped (no INVLPG to get wrong) |

## px09 — user mode (2026-10-07)

**Linux: the syscall table and the uapi errno headers, nothing else.**
`arch/x86/entry/syscalls/syscall_64.tbl` (lines for `write` 1, `getpid`
39, `exit` 60, `exit_group` 231) and `include/uapi/asm-generic/errno-base.h`
/ `errno.h` (EBADF 9, EFAULT 14, ENOSYS 38), read in the sparse refs
clone; no other Linux file, and no glibc or other libc source.
Permissively licensed kernels: none consulted. The design (a frame
built by the SYSCALL entry in the shape an interrupt from ring 3 would
push, a return by SYSRETQ guarded against a non-canonical RIP, a
per-process PML4 sharing the kernel half's tables, a thread body that
enters ring 3 by IRETQ, faults in ring 3 ending the thread) is written
from the manuals' mechanics below.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Intel SDM vol. 3A §5.8.8 (SYSCALL and SYSRET in 64-bit mode: STAR's selector fields, LSTAR, FMASK, no stack switch), §6.12.1 (a change to CPL 0 loads RSP from the TSS's RSP0), §6.14.2-§6.14.3 (the frame, IRET to an outer level pops SS:RSP), §4.6.1 (U/S at every level, SMEP, SMAP, EFLAGS.AC), §4.7 (page-fault error codes: P, W/R, U/S, I/D), §2.5 (CR4.SMEP bit 20, CR4.SMAP bit 21), §6.15 (interrupts 13, 14) | — | — | the author's own knowledge of the named sections; no text copied | `boot/user.S`, `boot/isr.S`'s `pax_sysret`, `kernel/user`, `kernel/paging`'s user half, `kernel/gdt`'s RSP0, `tests/mpx3-user`'s expected error codes |
| Intel SDM vol. 2 (SYSCALL, SYSRET and its #GP on a non-canonical RCX, IRET, STAC, CLAC, HLT at CPL > 0, MOV from a segment register, CPUID leaf 07H EBX bits 7 and 20, RDMSR, WRMSR) and vol. 4 (IA32_STAR C0000081H, IA32_LSTAR C0000082H, IA32_FMASK C0000084H, IA32_EFER.SCE) | — | — | the author's own knowledge | `boot/cpu.S`, `boot/user.S`, `boot/isr.S`, `user/programs.S`, `kernel/user` |
| AMD64 APM vol. 2 §6.1.1 (SYSCALL and SYSRET), §3.1.7 (EFER.SCE), §8.9.3 (the long-mode frame) | — | — | the author's own knowledge, as a cross-check of the Intel sections | the same |
| System V AMD64 psABI, A.2.1 (the Linux kernel calling convention: number in %rax; %rdi, %rsi, %rdx, %r10, %r8, %r9; %rcx and %r11 destroyed; result in %rax, -4095..-1 an error) | 1.0 | — | the author's own knowledge | `kernel/user`'s dispatch, `user/programs.S` |
| Linux `arch/x86/entry/syscalls/syscall_64.tbl`; `include/uapi/asm-generic/errno-base.h`, `errno.h` | the refs clone's sparse checkout (allowed paths only) | GPL-2.0 WITH Linux-syscall-note (uapi); the table's numbers are facts of the ABI | read: the four lines and three defines named above | `kernel/user`'s numbers and -errno values, `user/programs.S` |
| man-pages: `write(2)` (EFAULT: "buf is outside your accessible address space"), `_exit(2)`, `syscall(2)` (x86-64: `syscall`, %rax, the argument registers, %rcx and %r11 clobbered) | man-pages 6.x | the man-pages project's licences | the author's own knowledge | `write`'s -EFAULT instead of a kill (notes/px09-user-mode.md §2), the register convention |
| the wolf spec at v0.2.24: `[gram.inv.kw]` (`shared` and `spawn` are reserved: `paging.kernel_half`, `sched.start_thread`), `[abi.asm.roster]`, `[abi.link.extern]`; and the target's limit that `str` comparison needs the hosted runtime (a refusal met while building, so programs go by number) | wolf-lang `v0.2.24` (`294d626d`) | the project's own | read (and the compiler's refusals) | the names, the roster, the numbering |
| QEMU (`-cpu max`: TCG 8.2 in CI and 11.1.1 on kasumi, KVM on hasu passing the host's i7-12700KF features) | — | GPL-2.0 (a program we run) | black-box: SMEP and SMAP present on all three, as `kernel/user`'s CPUID read and the two witnesses show | `tests/mpx3-user` U1, U7, U8 |

## px08 — the tour of the kernel (2026-10-06)

**Linux: nothing.** No Linux file of any kind was read, and no glibc,
musl or other libc or kernel source. Permissively licensed kernels:
none consulted. The tour adds no capability: its stages call the
subsystems px01-px07 wrote, whose sources are cited above.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Limine's `CONFIG.md` (`timeout`, `quiet`, `serial`, `default_entry`, `interface_branding`, entry syntax) | v12.9.1 (the pinned release) | BSD-2-Clause | read, the bootloader's user documentation | `boot/limine-tour.conf`: a menu with two entries, mirrored to the serial console |
| Intel 8254 programmable interval timer data sheet: the counter-latch command (control word with RW bits 00), mode 2's count from N down to 1 and reload | — | — | the author's own knowledge | `kernel/pax_tour`'s early pause (`pit_count`, `pause_early`) |
| Intel SDM vol. 3A §4.5 (the four-level entry formats: P, R/W, PS, XD, the address bits) | — | — | the author's own knowledge, as kernel/paging cites | `kernel/pax_tour`'s read-only walk (`leaf`), the permissions stage 3 prints |

## px10 — the loader (2026-10-07)

**Linux: only allowed paths, from the refs clone's sparse checkout, never
widened.** No Linux source (`.c`, `.S`, non-uapi headers), no glibc,
musl or other libc or kernel source was read. glibc's behaviour was
observed black-box only: `strace` of a static program on kasumi and the
CI runner, and `objdump -d` of one instruction where PAX killed it (the
static start-up's `_dl_aux_init`, an AVX-512 store). Permissively
licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Linux `include/uapi/linux/auxvec.h`, `arch/x86/include/uapi/asm/auxvec.h` | the refs clone's sparse checkout | GPL-2.0 WITH Linux-syscall-note | read: the AT_* numbers | `kernel/user`'s auxiliary vector; `user/elf/hello.S` |
| Linux `arch/x86/entry/syscalls/syscall_64.tbl` | the same | facts of the ABI | read: `exit_group` 231, `arch_prctl` 158 | `kernel/user`'s dispatch; the census |
| Linux `Documentation/driver-api/early-userspace/buffer-format.rst` (the initramfs buffer format: `newc`, ALGN(4), NUL padding between archives, `TRAILER!!!`, compression) | the same | GPL-2.0 (prose) | read, allowed by ruling #22 | `kernel/initramfs`, `tools/mkinitramfs` |
| System V gABI, "Object Files" and "Program Loading" (the ELF header, program headers, `PT_LOAD`, `PT_INTERP`, `PT_PHDR`, congruence modulo the page) and `elf(5)` | gABI 4.1 / man-pages 6.x | — | the author's own knowledge, checked against `readelf -lhW` of the built programs | `kernel/elf` |
| System V AMD64 psABI §3.4.1 (the initial process stack: argc, argv, envp, auxv, 16-byte alignment, %rdx), §5 (program loading) | 1.0 | — | the author's own knowledge | `kernel/user.exec`, `user/elf/hello.S` |
| man-pages `execve(2)`, `exit_group(2)`, `getauxval(3)` (AT_RANDOM, AT_EXECFN, AT_PHDR …), `cpio(5)` | 6.x | the man-pages project's licences | the author's own knowledge | the same |
| Intel SDM vol. 1 §10.5 and ch. 13 (FXSAVE's area: FCW at 0, MXCSR at 24; XSAVE's enumeration by CPUID leaf 0DH, enabling with CR4.OSXSAVE and XCR0, the area's header at 512, XSTATE_BV, the standard form, the init state), §8.1.5/§10.2.3 (FNINIT's and the reset values: FCW 0x037f, MXCSR 0x1f80); vol. 2 (CPUID, XGETBV, XSETBV, XSAVE64, XRSTOR64, FXSAVE64, FXRSTOR64, RDRAND, RDTSC); vol. 3A §2.5–§2.6 (CR0.MP/EM/TS, CR4.OSFXSR/OSXMMEXCPT/OSXSAVE, XCR0) | — | — | the author's own knowledge | `kernel/fpu`, `boot/fpu.S` |
| AMD64 APM vol. 2 §11.5 (saving media and x87 state) | — | — | the author's own knowledge, as a cross-check | the same |
| Limine `PROTOCOL.md` (the Module Feature, `struct limine_file`, the x86-64 machine state at entry: every CR0/CR4 bit not named cleared) and `CONFIG.md` (`module_path`) | limine-protocol `3a0526b7`; Limine v12.9.1 | BSD-2-Clause | read | `boot/start.S`'s module request, `kernel/boot_info`, `boot/limine-initramfs.conf`, `kernel/fpu` |
| black-box Linux: `user/elf/hello.S` run natively on kasumi (CachyOS, kernel 7.2.8) and on the CI runner (Ubuntu); `strace` 7.2 of the static wolf program | — | — | measured | `fcw 0x037f mxcsr 0x1f80` at execve; the census's Linux half |

## px12 — Linux programs, M-PX3 (2026-10-07)

**Linux: only allowed paths, from the refs clone's sparse checkout, never
widened.** No Linux source (`.c`, `.S`, non-uapi headers), no glibc,
musl, busybox or other libc, kernel or program source was read. glibc's,
boreutils' and busybox's behaviour was observed black-box only: `strace`
of the binaries under test in an Ubuntu 24.04 container on kasumi and on
the CI runner (`notes/px12/`). No disassembly was needed. Permissively
licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Linux `arch/x86/entry/syscalls/syscall_64.tbl` | the refs clone's sparse checkout | facts of the ABI | read: the numbers of every call `kernel/user` dispatches | `kernel/user` |
| Linux `arch/x86/include/uapi/asm/stat.h` (`struct stat`, x86-64), `include/uapi/linux/stat.h` (`struct statx`, STATX_*), `include/uapi/asm-generic/fcntl.h` and `include/uapi/linux/fcntl.h` (O_*, AT_FDCWD, AT_SYMLINK_NOFOLLOW, AT_EMPTY_PATH), `include/uapi/asm-generic/mman-common.h` and `include/uapi/linux/mman.h` (PROT_*, MAP_*), `arch/x86/include/uapi/asm/prctl.h` (ARCH_SET_FS …), `include/uapi/linux/prctl.h` (PR_GET_NAME), `include/uapi/asm-generic/ioctls.h` (TCGETS, TIOCGWINSZ), `include/uapi/linux/time.h` (CLOCK_*), `include/uapi/linux/utsname.h` (`struct new_utsname`), `include/uapi/linux/random.h` (GRND_*), `include/uapi/asm-generic/errno-base.h`/`errno.h` | the same | GPL-2.0 WITH Linux-syscall-note | read: layouts and numbers | `kernel/files`, `kernel/vm`, `kernel/user` |
| man-pages `brk(2)`, `mmap(2)`, `munmap(2)`, `mprotect(2)`, `arch_prctl(2)`, `open(2)`, `read(2)`, `pread(2)`, `lseek(2)`, `close(2)`, `stat(2)`, `statx(2)`, `getdents64(2)` (`struct linux_dirent64`), `getcwd(2)`, `readlink(2)`, `ioctl(2)`, `getrandom(2)`, `clock_gettime(2)`, `clock_nanosleep(2)`, `uname(2)`, `prctl(2)`, `getrlimit(2)`, `set_tid_address(2)`, `path_resolution(7)`, `makedev(3)` | 6.x | the man-pages project's licences | the author's own knowledge | the same |
| Intel SDM vol. 4 (IA32_FS_BASE, MSR 0xC0000100), vol. 3A §2.5 (CR4.FSGSBASE left clear) | — | — | the author's own knowledge | `kernel/sched`'s FS base per thread |
| black-box Linux: the boreutils binaries and busybox-static's `ls` under `strace` (Ubuntu 24.04, glibc 2.39, strace 6.8, kasumi's kernel 7.2.8 in a podman container; the CI runner's kernel), chrooted in the initramfs's tree (`tools/linux-run`) | — | — | measured | the call set (`notes/px12/linux-strace-*.txt`), every answer `tests/mpx3-boreutils` compares, and one fact the psABI leaves open: glibc passes `AT_FDCWD` with the register's upper half zero (`0x00000000ffffff9c`), so `int` arguments are read as 32 bits |

## px13 — the console (2026-10-08)

**Linux: nothing from the refs clone this time.** The uapi termios header
(`include/uapi/asm-generic/termbits.h`) was the planned source for
`struct termios` and its bits; its read was refused by this lane's tool
permissions, so every number came black-box instead (below). No Linux
source (`.c`, `.S`, non-uapi headers), no glibc, musl or other libc, no
kernel's source and **no shell's source** (ruling #43) was read: pelt is
built from its own tree at its pin and observed only from outside
(`strace`, a pseudo-terminal). No disassembly. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| PC16550D data sheet: IER bit 0 (received data available), FCR's receive trigger, LSR bit 0, RBR | — | — | the author's own knowledge | `kernel/serial`'s receiver |
| the IBM PC AT keyboard controller (8042): ports 0x60/0x64, status bits 0, 1 and 5, commands 0x20, 0x60 and 0xae, the configuration byte's bits 0, 1, 4 and 6; scancode set 1 for the US layout (make codes, bit 7 on release, the 0xe0 prefix) | — | — | the author's own knowledge | `kernel/console`'s keyboard |
| Intel 8259A data sheet (OCW1, OCW2's non-specific EOI) | — | — | the author's own knowledge | `kernel/timer`'s `unmask` and `eoi` |
| POSIX.1-2024 XBD chapter 11 (General Terminal Interface: canonical and non-canonical input, the special characters, ECHO, ECHOE, ECHOK, ICRNL, VMIN) | 2024 | The Open Group | the author's own knowledge | `kernel/console`'s line discipline |
| man-pages `termios(3)` (ECHOCTL, ECHOKE, IEXTEN, VWERASE), `ioctl_tty(2)` (TCGETS, TCSETS, TCSETSW, TCSETSF, TIOCGWINSZ, TIOCSWINSZ) | 6.x | the man-pages project's licences | the author's own knowledge | the same, and `kernel/console`'s ioctls |
| black-box Linux: `TCGETS` and `TIOCGWINSZ` on a fresh pseudo-terminal (`notes/px13/termios.c`: the 36 bytes TCGETS writes, the 8 TIOCGWINSZ writes), `strace -X verbose` and `strace -v` of that program and of `notes/px13/bits.c` (one flag bit set a call, so strace names each), in the `px13-ubuntu` container on kasumi (Ubuntu 24.04, strace 6.8) | — | — | measured | `struct termios`'s layout (four 32-bit flags, `c_line`, 19 control characters, 36 bytes), every flag bit's value, every `c_cc` index, the pseudo-terminal's defaults, the request numbers (`notes/px13/termios.txt`, `bits.strace`, `termios-v.strace`) |
| black-box Linux: pelt `dd22a86` (static, `tools/mkpelt`) under `strace -f` on a pseudo-terminal, a session typed (`notes/px13/ptysess.py`) | — | — | measured | what pelt asks of the terminal (nothing: no ioctl), how it reads (`/dev/stdin`, one byte a call) and writes its prompt (`write(2, "$ ", 2)`) (`notes/px13/pelt-session.strace`, `pelt-eof.strace`) |
| black-box Linux: every session `tests/mpx3-console` types, typed into the same binaries on a Linux pseudo-terminal with ISIG and IXON cleared (`tools/linux-tty`) | — | — | measured | the reference every PAX transcript is compared with, byte for byte: the echo of erase (`\b \b`, twice for a `^X`), kill and word-erase, `^C` as a byte, VEOF on a non-empty line |
| QEMU's monitor `sendkey` and the `file` character device's `input-path` | QEMU 8.2 (CI), 11.1 (kasumi, hasu) | — | the QEMU documentation | `tools/qemu-halt --type`, `tools/qemu-run --serial-input` |

## px14 — processes (2026-10-08)

**Linux: the uapi headers and the syscall table only**, from the refs
clone's sparse checkout (never widened): `include/uapi/linux/sched.h`
(CLONE_*, `struct clone_args` and its three published sizes),
`include/uapi/linux/wait.h` (WNOHANG, WEXITED, WNOWAIT, the `__W*` bits,
P_ALL/P_PID/P_PGID), `include/uapi/asm-generic/siginfo.h` (the SIGCHLD
member of `__sifields`: `_pid`, `_uid`, `_status`; SI_MAX_SIZE 128;
CLD_*), `arch/x86/include/uapi/asm/signal.h` (signal numbers,
SA_RESTORER), `include/uapi/asm-generic/signal-defs.h` (SA_*), and
`arch/x86/entry/syscalls/syscall_64.tbl` (rt_sigaction 13,
rt_sigprocmask 14, dup 32, dup2 33, getpid 39, clone 56, fork 57, vfork
58, execve 59, wait4 61, kill 62, getppid 110, _sysctl 156 =
sys_ni_syscall, tkill 200, tgkill 234, waitid 247, dup3 292, clone3
435). No Linux source (`.c`, `.S`, non-uapi headers), no glibc, musl or
other libc, no kernel's source and **no shell's source** (ruling #43):
pelt is built from its own tree at its pin and observed only from
outside. No disassembly. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| the uapi headers and `syscall_64.tbl` above | the refs clone | GPL-2.0 WITH Linux-syscall-note | read | `kernel/process`'s numbers, flags and layouts |
| man-pages `clone(2)` (CLONE_VM, CLONE_VFORK, CLONE_CLEAR_SIGHAND, the raw x86-64 argument order, clone3), `vfork(2)`, `execve(2)` (what is kept and reset: descriptors without close-on-exec, the signal mask, handled signals to SIG_DFL, ignored ones kept; EACCES, ENOEXEC, E2BIG, a NULL argv), `wait4(2)`, `wait(2)`/`waitid(2)` (the status word, WNOHANG, ECHILD, the siginfo it fills), `getpid(2)` (init's parent 0), `gettid(2)`, `sigprocmask(2)`/`rt_sigprocmask`, `sigaction(2)` (the kernel's `struct sigaction` on x86-64), `kill(2)`, `dup(2)` (dup3's EINVAL), `signal(7)`, `credentials(7)`, `pid_namespaces(7)` | 6.x | the man-pages project's licences | the author's own knowledge | `kernel/process`, `kernel/sched`'s process table, `kernel/files`' dup and close-on-exec, `user/elf/procs.c` |
| black-box Linux: pelt `dd22a86` (static) under `strace -f -tt` on a pseudo-terminal, chrooted in the shell's tree, with and without PATH (`notes/px14/strace-spawn.sh`, in a privileged rootless `px13-ubuntu` container on kasumi: Ubuntu 24.04, glibc 2.39, strace 6.8, kernel 7.2.8) | — | — | measured | the spawn PAX answers (`notes/px14/pelt-spawn-path.strace`): `rt_sigprocmask(SIG_BLOCK, ~[])`, `clone3({CLONE_VM\|CLONE_VFORK\|CLONE_CLEAR_SIGHAND, SIGCHLD, stack, 0x9000})`, the child's mask query, `rt_sigaction(SIGPIPE, SIG_DFL)`, `dup2(5, 0)` (/dev/null as standard input), `execve`; the parent's `munmap`, `close(5)`, `wait4(pid, …, 0, NULL)`; and that with no PATH pelt searches the working directory (`statx("./cat")`) |
| black-box Linux: `user/elf/procs.c` as pid 1 of a fresh pid namespace (`unshare --pid`), chrooted in procs' tree | — | — | measured | every line `tests/mpx3-shell` compares procs' with: pids from 1, the status words, orphans to pid 1, waitid's siginfo, execve's errnos, the mask and actions across execve; and that the core-dump bit (0x80) depends on the host's core_pattern, not RLIMIT_CORE (set under a piped pattern), so procs masks it |

## px15 — boreutils' `ls`, and `quiet` on the kernel command line (2026-10-08)

No Linux source, no glibc, musl or other libc, no kernel's source and
no shell's source (rulings #22, #43); pelt and boreutils are built from
their own trees at their pins and observed only from outside. No
disassembly. Permissively licensed kernels: none consulted. Linux: no
header or table read (nothing here needed a number or a layout of
Linux's).

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (fetched from its repository, as px00–px10) | 0BSD | read: Executable Command Line Feature (id words `0x4b161536e598651e, 0xb390ad4a2f1f303a`, the response `{revision, cmdline}`, a NUL-terminated ASCII string, the same memory as the executable file's `string`) | `boot/start.S`'s eighth request, `kernel/boot_info`'s `cmdline_has` |
| Limine `CONFIG.md` | Limine `v12.9.1` | BSD-2-Clause | read: the entry key `cmdline` (alias `kernel_cmdline`) | `boot/limine-initramfs-quiet.conf` |
| boreutils' `notes/bu18-ls.md` and `notes/bu18/pax-mpx3-with-ls.patch` | boreutils `50d8907` | GPL-3.0 | read | `ls`'s options as built (one name a line without a terminal; `-l` refused by name), the twelve `ls` lines on `user/mpx3-boreutils.run` |
| pelt's `README.md` | pelt `dd22a86` | GPL-3.0 | read for what it claims (functions, every expansion) | `user/console/shell-howl.keys` |
| black-box Linux: `user/console/shell-howl.keys` typed into the same binaries on a Linux pseudo-terminal (`tools/linux-tty --root --pid1`, a privileged rootless `px13-ubuntu` container on kasumi: Ubuntu 24.04, kernel 7.2.8; the CI runner) | — | — | measured | `user/console/shell-howl.expect`, the reference the howl session is held to; and, under `strace -f` of the harness, that boreutils opens `/dev/stdout`, which Linux resolves through `/proc/self/fd`, so the chroot keeps its `/proc` (px15's `4c39733`, reverted) |

## px17 — pipes, redirection and `cd` (2026-10-09)

**Linux: the uapi headers and the syscall table only**, from the refs
clone's sparse checkout (never widened): `include/uapi/asm-generic/errno.h`
(ENOTSOCK 88, EPROTONOSUPPORT 93, ESOCKTNOSUPPORT 94, EAFNOSUPPORT 97,
EISCONN 106), `include/uapi/asm-generic/fcntl.h` (F_DUPFD 0 to F_SETFL 4,
F_LINUX_SPECIFIC_BASE 1024, O_APPEND, O_NONBLOCK, O_DIRECT),
`include/uapi/linux/fcntl.h` (F_DUPFD_CLOEXEC = base + 6, F_GETPIPE_SZ =
base + 8), and `arch/x86/entry/syscalls/syscall_64.tbl` (pipe 22, sendto
44, recvfrom 45, socketpair 53, fcntl 72, getcwd 79, chdir 80, fchdir 81,
pipe2 293). No Linux source, no glibc, musl or other libc, no kernel's
source and no shell's source (rulings #22, #43): pelt and boreutils are
built from their own trees at their pins and observed only from outside.
No disassembly. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| the uapi headers and `syscall_64.tbl` above | the refs clone | GPL-2.0 WITH Linux-syscall-note | read | `kernel/files`' and `kernel/user`'s numbers, flags and errnos |
| man-pages `pipe(2)`, `pipe(7)` (capacity 65536, PIPE_BUF 4096 and atomic writes, a read of an empty pipe with and without writers, EPIPE and SIGPIPE, O_NONBLOCK's EAGAIN), `dup(2)` and `open(2)` (open file descriptions: duplicates and a fork's child share the offset and status flags; close-on-exec is the descriptor's), `fcntl(2)`, `chdir(2)`, `getcwd(3)` (ERANGE), `socketpair(2)`, `unix(7)`, `recv(2)`, `send(2)` (MSG_DONTWAIT, MSG_NOSIGNAL, EISCONN), `clone(2)` (a clone without CLONE_VM copies the address space; CLONE_CHILD_SETTID, CLONE_PARENT_SETTID, CLONE_CHILD_CLEARTID), `fork(2)`, `kill(2)` (init receives only the signals it has a handler for), `signal(7)` (SIGPIPE's default action) | 6.x | the man-pages project's licences | the author's own knowledge | `kernel/files`, `kernel/process`'s fork and `sigpipe_kills`, `kernel/user`, `user/elf/procs.c`; MSG_DONTWAIT (0x40) and MSG_NOSIGNAL (0x4000) are not in the uapi headers and are the author's own knowledge, unexercised by any test here |
| black-box Linux: pelt `3e7516c` (static, built in `px13-ubuntu` by `tools/mkpelt`, `692007c3…`) under `strace -f -tt` on a pseudo-terminal, chrooted in the shell's tree with `/etc/words` (`notes/px17/strace-plumb.sh`; Ubuntu 24.04, glibc 2.39, strace 6.8, kernel 7.2.8 on kasumi) | — | — | measured | the plumbing PAX answers (`notes/px17/pelt-plumb.strace`): wolf 0.2.26's spawn forks (`clone(CLONE_CHILD_CLEARTID\|CLONE_CHILD_SETTID\|SIGCHLD)`), `socketpair(AF_UNIX, SOCK_SEQPACKET\|SOCK_CLOEXEC)` and the parent's `recvfrom` until `execve` closes the child's end, `fcntl(F_DUPFD_CLOEXEC, 3)` ×3 and `dup2` onto 0-2 in the child; `pipe2(O_CLOEXEC)`; `openat("/dev/null", O_WRONLY\|O_CREAT\|O_TRUNC\|O_CLOEXEC)`; `chdir` then `getcwd`; boreutils reopening `/dev/stdin` and `/dev/stdout` and moving fd 0's shared offset with `lseek`; a pipe end's `statx` S_IFIFO\|0600 |
| black-box Linux: `user/elf/procs.c` as pid 1 of a fresh pid namespace (`tools/linux-tty --root --pid1`) | — | — | measured | every new line procs' transcript holds PAX to: the fork, the pipe modes (0x1180), a waiting read and writer EOF, SIGPIPE's status 0xd, -32 for a child ignoring SIGPIPE and for pid 1 with SIGPIPE at SIG_DFL, the shared offset, getcwd/chdir/fchdir and their errnos, the socket mode (0xc1ff), F_GETFL of a pipe's ends (0 and 1) |

## px19 — the screen (2026-10-09)

No Linux source, no glibc, musl or other libc, no kernel's source
(ruling #22). No disassembly. Linux: no header or table read (`struct
winsize`'s four 16-bit words are px13's, measured). Permissively
licensed kernels and terminal emulators: none consulted; the terminal
is written from ECMA-48's description, not from any implementation.

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Limine Boot Protocol, `PROTOCOL.md` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (fetched from its repository, as px00–px15) | 0BSD | read: the Framebuffer Feature (id words `0x9d5827dcd881dd75, 0xa3148604f6fab11b`; the response and `struct limine_framebuffer`'s fields and offsets); "Caching", x86-64 (the framebuffer mapped WC through PAT[5]; Limine's PAT layout WB WT UC- UC WP WC); the HHDM's regions per base revision; the memory map's framebuffer type | `boot/start.S`'s ninth request, `kernel/boot_info`'s `fb_*`, `kernel/fb` |
| Intel 64 and IA-32 SDM vol. 3A §4.5 (the 4 KiB PTE's PWT, PCD and PAT bits), §11.12 (the PAT: IA32_PAT 0x277, its eight entries, the memory-type encodings, the entry a PTE selects, the power-on default); vol. 2 (CPUID leaf 01H EDX bit 16; RDMSR; MOVS, STOS and the REP prefix) | the current edition | Intel's terms | read | `kernel/fb`'s caching choice; `boot/screen.S` |
| ECMA-48, *Control Functions for Coded Character Sets*, 5th edition: the C0 set (BS, HT, LF, CR, ESC), CSI's syntax (parameter bytes 0x30–0x3f, intermediate bytes 0x20–0x2f, final bytes 0x40–0x7e) and SGR's parameters (0, 1, 7, 22, 30–37, 39, 40–47, 49; 90–97 as the common aixterm extension) | 1991 | freely available standard | read | `kernel/screen`'s parser and `tools/screen-ref`'s |
| the VT100 user guide's description of the last-column (deferred) wrap | DEC EK-VT100-UG | — | the author's own knowledge | `kernel/screen`'s pending wrap |
| the PC's 16-colour text-mode palette (00/aa/55/ff levels, brown for colour 3) as the VGA documentation gives it | — | facts | the author's own knowledge | `kernel/screen`'s and `tools/screen-ref`'s palette |
| **Spleen 8x16**, `spleen-8x16.bdf`, by Frederic Cambus | 2.2.0 (release tarball `ec42925c…`) | **BSD-2-Clause** (`font/LICENSE.spleen`), GPL-3.0 compatible | vendored unmodified (`font/`) | `boot/font.S` (generated by `tools/mkfont`), `tools/screen-ref`'s glyphs |
| **PAX's own rows**, `font/pax-extra.bdf` (gm01): U+2024 ONE DOT LEADER and U+25AA BLACK SMALL SQUARE, the two code points the wolf games draw that Spleen 2.2.0 lacks | 2026-10-25 | GPL-3.0 with the wolf Training Data Permission (PAX's own; not part of Spleen) | drawn by hand, cell for cell, in Spleen's metrics and stroke weight (a two-pixel dot on the baseline; a filled four-by-four square on the bullet's footprint); no other font consulted | `boot/font.S`'s rows above U+00FF (`tools/mkfont`, `font/extent.txt`), `tools/screen-ref` |
| the BDF format (Adobe's Glyph Bitmap Distribution Format 2.1: `ENCODING`, `BBX`, `BITMAP` rows in hex, most significant bit leftmost) | 2.1 | Adobe's specification | the author's own knowledge | `tools/mkfont`, `tools/screen-ref` |
| QEMU's documented behaviour: `-display` backends (`none`, `cocoa`, `curses`, `dbus` on nomad-1's 11.1.1), `-vga none`, the monitor's `screendump` (a PPM of the display surface), `sendkey` | 8.2.2 (CI), 11.1.1 (kasumi, nomad-1) | — | read (`-display help`, the monitor's `help`) and black-box runs | `tools/qemu-run --no-screen`, `tests/mpx3-screen` |

## px18 — the speaker, `/bin/play`, the tunes (2026-10-09)

No Linux source, no glibc, musl or other libc, no kernel's source
(ruling #22); the refs clone's sparse checkout was not widened. No
disassembly. Permissively licensed kernels: none consulted. QEMU's
source was not read either: its speaker was observed only from outside
(its options, `info qtree`, and what its `wav` backend wrote).

| source | version | licence | how | used for |
|---|---|---|---|---|
| uapi `include/uapi/linux/kd.h` | the refs clone | GPL-2.0 WITH Linux-syscall-note | read: two lines, `KIOCSOUND 0x4B2F`, `KDMKTONE 0x4B30` | `kernel/speaker`'s request numbers, `user/play`, `user/elf/hold.S` |
| man-pages `ioctl_kd(2)` (KIOCSOUND: the low 16 bits the period in clock cycles, 1193180 / frequency, 0 off; KDMKTONE: the low 16 bits the period, the high 16 the duration in ms, 0 off, returns at once) | man7.org, 2026-10-09 | the man-pages project's licences | read | `kernel/speaker`'s two requests |
| Intel 8254 programmable interval timer data sheet (the control word: channel, access low-then-high, mode 3 square wave, binary; the count's load) and the PC's wiring of channel 2 to the speaker through port 0x61 (bit 0 the gate, bit 1 the speaker data enable, bits 2-3 the parity and channel-check enables, bits 4-7 status), as the IBM PC/AT technical reference describes it | — | — | the author's own knowledge | `kernel/speaker`'s `on`/`off`, `boot/io.S`'s `pax_halt` |
| the x86-64 psABI (the argument registers, the `syscall` convention) and `syscall_64.tbl` (ioctl 16, write 1, exit_group 231) | the refs clone | — | read (the numbers), the author's own knowledge (the convention) | `user/play/kd.S`, `user/elf/hold.S` |
| black-box Linux: Ubuntu 24.04's `beep` 1.4.9 under `strace` (`notes/px18/beep-strace.sh`, a disposable `ubuntu:24.04` container on kasumi, kernel 7.2.8) | — | — | measured | `notes/px18/beep.strace`: the console driver opens its device `O_WRONLY` (`/dev/tty0`, then `/dev/vc/0`) and asks `ioctl(fd, KIOCSOUND, 0)`; the evdev driver asks `EVIOCGSND` — the interface PAX answers |
| QEMU's documented options (`-audiodev wav,id=…,path=…`, `-audiodev coreaudio,id=…`, the pc machines' `pcspk-audiodev`, `-audio`) and black-box runs of 11.1.1 on nomad-1 and kasumi | 11.1.1; Ubuntu's apt build (CI) | GPL-2.0 (a program we run) | the author's own knowledge, then measured: `info qtree` shows `isa-pcspk` at 0x61 bound by `pcspk-audiodev` and not by `-audio` (`notes/px18/qemu-pcspk-qtree.txt`); the `wav` backend writes samples only while the speaker sounds, and left the RIFF and `data` sizes 0 in every capture here, QEMU ended by the monitor's `quit` or by SIGTERM (measured on the captures `tests/mpx3-speaker` and the preflight write) | `tests/mpx3-speaker`, `tools/wav-notes`, `tools/qemu-halt --qemu` |
| Scott Joplin, "The Entertainer: A Rag Time Two Step" (St. Louis: John Stark & Son, 1902; plate 10-4); public domain (published 1902, before 1929; Joplin died in 1917); IMSLP's page "The Entertainer (Joplin, Scott)" for the first edition's facts | 1902 | public domain | the melody of the opening strain, written one voice by this lane from Joplin's 1902 melody as the author knows it; no later arrangement used (not Marvin Hamlisch's 1973 adaptation) | `user/tunes/entertainer` |
| none: "Paxito", an original tune by this lane (2026-10-09), written from style alone (a piano montuno's syncopated figure over i-iv-V7-i, a 2-3 clave feel, a brass-like hook of off-beat stabs); not a transcription, arrangement or paraphrase of any existing work, and nothing from the "Mambo" of *West Side Story* | 2026 | GPL-3.0 with the repository | written | `user/tunes/mambo` |
| none: the C major scale, C4 to C5, with the equal-tempered table (A4 = 440 Hz; each note 440 x 2^(n/12)) | — | — | the author's own knowledge | `user/tunes/scale`, `user/play`'s table, `tests/mpx3-speaker` K2 |

## px20 — virtio-net: PCI, the virtio transport, the frame interface, ARP (2026-10-10)

No Linux source, no BSD's, no network stack's (lwIP, picoTCP, smoltcp),
no firmware's (SeaBIOS, OVMF, iPXE) and no virtual machine monitor's
(QEMU) source; **no virtio or PCI driver from anywhere** (ruling #22);
the refs clone's sparse checkout was not widened; no web search for
code. No disassembly. Permissively licensed kernels: none consulted.
The device was learned from its specification and from outside: QEMU's
monitor, the kernel's own log, and the frames QEMU's `filter-dump`
wrote.

| source | version | licence | how | used for |
|---|---|---|---|---|
| OASIS *Virtual I/O Device (VIRTIO)* specification: §2.1 device status, §2.2 feature bits, §2.6 (1.1; §2.7 in 1.2) split virtqueues and the alignment table, §3.1.1 device initialization, §4.1.2 PCI device discovery (vendor 0x1af4; 0x1000 transitional network, 0x1040 + device type for 1.x), §4.1.4 the PCI capabilities (`virtio_pci_cap`, the common configuration, the notification capability and its multiplier, the ISR status), §4.1.5 PCI-specific initialization and notification, §5.1 the network device (queues, feature bits, `virtio_net_config`, `virtio_net_hdr`, the receive buffer's least size) | 1.1 (csprd01, fetched 2026-10-10 from docs.oasis-open.org to confirm the status bits, the ring structures, the descriptor flags, the alignment table and the initialization order) and 1.2 | OASIS's (a specification) | the author's own knowledge of the specification, confirmed in part by the fetch and in whole black-box (a wrong offset or order does not bring the device up) | `kernel/virtio`, `kernel/net` |
| PCI Local Bus specification: configuration mechanism #1 (ports 0xCF8 and 0xCFC), the type 0 and type 1 headers, the command register, base address registers, the capability list (status bit 4, the pointer at 0x34), Interrupt Line and Pin; the PCI-to-PCI bridge architecture specification (the secondary bus number) | 3.0; 1.2 | PCI-SIG's (specifications) | the author's own knowledge, each fact confirmed against QEMU's monitor (`info pci`, `notes/px20/infopci.*.txt`) and the census the kernel prints | `kernel/pci`, `boot/io.S` (`pax_outl`, `pax_inl`) |
| Intel I/O Controller Hub 9 (ICH9) family data sheet: the edge/level control registers ELCR1/ELCR2 (I/O ports 0x4d0, 0x4d1), PIRQ routing to the 8259's lines; Intel 8259A data sheet (OCW1 masks, the cascade on line 2) | — | Intel's (data sheets) | the author's own knowledge; ELCR read back on both firmwares (`0c00` under SeaBIOS, `0000` under OVMF: the driver sets its line's bit itself) | `kernel/timer` (`unmask_line`, `elcr`, `level`), `kernel/net`'s interrupt |
| RFC 826, *An Ethernet Address Resolution Protocol* (the packet, the reception algorithm) | 1982 | — | read as the author knows it; held by the capture, byte by byte | `kernel/arp`, `tools/pcap-net` |
| RFC 894, *A Standard for the Transmission of IP Datagrams over Ethernet Networks* (the frame: addresses, the type field, 0x0800 and 0x0806; the 46-byte minimum data field) | 1984 | — | the author's own knowledge | `kernel/net`, `kernel/netd` |
| IEEE 802 (the Local Experimental EtherTypes 0x88b5 and 0x88b6) | — | facts | the author's own knowledge | `kernel/kmain_net.lu`'s burst frames |
| RFC 791 and RFC 768 (the IPv4 and UDP headers' fixed fields: version/IHL, protocol 17, the addresses, the destination port) | — | — | the author's own knowledge | `tools/pcap-net` recognising the test's own datagrams; nothing in the kernel |
| the pcap capture file format (`pcap-savefile(5)`: the 24-byte header, magic 0xa1b2c3d4, link type 1, 16-byte record headers) | libpcap's documentation | BSD-3-Clause (documentation) | the author's own knowledge | `tools/pcap-net` |
| QEMU's documented options and behaviour: `-device virtio-net-pci` (`netdev`, `mac`, `disable-legacy`, `disable-modern`), `-netdev user` (`ipv6=off`, `hostfwd=udp:…`; the guest's address 10.0.2.15, the gateway 10.0.2.2), `-object filter-dump` (`netdev`, `file`), the monitor's `info pci` | 8.2.2 (CI), 11.1.0 (hasu), 11.1.1 (kasumi, nomad-1) | GPL-2.0 (a program we run) | the author's own knowledge of the documentation; run | `tests/mpx4-net`, `notes/px20/` |
| black-box, QEMU's user-mode network: the gateway's hardware address is 52:55:0a:00:02:02; a datagram for a guest whose address it has not learned makes it broadcast an ARP request (60 bytes on 11.1, 42 unpadded on 8.2.2) and deliver the datagram after the reply (unpadded too on 8.2.2: 45 bytes); its ARP replies are 64 bytes, zero-padded; with `ipv6=off` it sends nothing unasked | 8.2.2, 11.1.x | — | measured (the captures) | `tests/mpx4-net`, `tools/pcap-net` |
| black-box, the firmware: OVMF's own driver sends one or two IPv6 frames (an MLD report, a neighbour solicitation) from the device's address on some boots, before the kernel starts; SeaBIOS's option ROM sends nothing when the CD boots | kasumi's and CI's OVMF | — | measured (the captures) | `tools/pcap-net`'s "before the kernel" frames |

## px21 — IP and ICMP: IPv4, the ARP cache, echo (2026-10-10)

No Linux source, no BSD's, no network stack's (lwIP, picoTCP, smoltcp,
iPXE), no firmware's and no virtual machine monitor's (QEMU, or the
user-mode network library it links); none found by a search, and no
search for code was made; the refs clone's sparse checkout was not
widened. No disassembly. Permissively licensed kernels: none
consulted. What QEMU's user-mode network does was learned from outside:
frames written to a netdev and the frames that came back.

| source | version | licence | how | used for |
|---|---|---|---|---|
| RFC 791, *Internet Protocol*: the header's fields and their order, the flags and fragment offset, §3.1's option encoding (end of list, no operation, type-length-data; loose and strict source route are types 131 and 137) | 1981 | — | the author's own knowledge; held from outside by `tools/net-peer`'s 31 malformed datagrams and the capture | `kernel/ip`, `tools/paxnet.py` |
| RFC 792, *Internet Control Message Protocol*: echo and echo reply (types 8 and 0: identifier, sequence number, data), destination unreachable (type 3; code 2 protocol unreachable; the offending header and 64 bits of its data) | 1981 | — | the author's own knowledge | `kernel/icmp`, `tools/paxnet.py` |
| RFC 1071, *Computing the Internet Checksum*: the one's-complement sum of 16-bit words, the end-around carry, an odd byte padded on the right | 1988 | — | the author's own knowledge; `tools/pcap-net` recomputes every one in every capture | `kernel/ip`'s `sum`, `tools/paxnet.py`'s `csum` |
| RFC 1122, *Requirements for Internet Hosts — Communication Layers*: §2.3.2.1 (the ARP cache: a timeout on the order of a minute; no more than one request a second per destination), §2.3.2.2 (save at least the latest packet for an unresolved address), §3.2.1.2 (verify the header checksum), §3.2.1.3 (addresses that are never a valid source), §3.2.1.7 (never send a time to live of 0; never drop a datagram for a time to live under 2), §3.2.1.8 (options a host does not implement are ignored; a source route), §3.2.2 (when no ICMP error may be sent: a broadcast destination, a link-layer broadcast, a fragment, a source that is no single host), §3.2.2.1 (protocol unreachable), §3.2.2.6 (echo: the data returned entire; a request to a broadcast address MAY be discarded) | 1989 | — | the author's own knowledge | `kernel/arp`, `kernel/ip`, `kernel/icmp`: each choice is stated where it is made |
| RFC 1812, *Requirements for IP Version 4 Routers*: §4.3.2.8 (why ICMP errors are rate-limited), §5.3.7 (sources never valid): read for the reasons, PAX is a host | 1995 | — | the author's own knowledge | `kernel/icmp`'s limit, `kernel/ip`'s `source` rule |
| RFC 826 and RFC 894 (as px20) | — | — | as px20 | `kernel/arp`'s reception algorithm, kept; the frame |
| RFC 5227, *IPv4 Address Conflict Detection* (an address probe is an ARP request whose sender protocol address is 0.0.0.0): only the probe's shape, so that one is answered and teaches nothing | 2008 | — | the author's own knowledge | `kernel/arp`, `tools/net-peer` B1 |
| RFC 5737 (192.0.2.0/24 is TEST-NET-1, for documentation and never routed) | 2010 | facts | the author's own knowledge | the off-link host `tools/net-peer` plays |
| QEMU's documented options: `-netdev socket,udp=…,localaddr=…` (each frame one UDP datagram), `-netdev hubport`, `-machine none`, `-netdev user`'s `hostfwd` (TCP and UDP only) | 8.2.2 (CI), 11.1.0 (hasu), 11.1.1 (kasumi, nomad-1) | GPL-2.0 (a program we run) | the author's own knowledge of the documentation; `-netdev help` on each pool host; run | `tests/mpx4-net`'s `peer` way, `tools/net-peer`, `tools/gateway-probe` |
| black-box, QEMU's user-mode network and ICMP (`tools/gateway-probe`: frames written to a socket netdev on one hub with the user netdev, no guest): the gateway answers an echo request for 10.0.2.2 and for 10.0.2.3 itself (time to live 255, DF, an identification counted from 0, the data intact, 0 to 1472 data bytes); an echo request for an address outside is answered with that address as the source where the host admits unprivileged ICMP; one for an unused address on 10.0.2.0/24 is not answered | 11.1.1 (kasumi, nomad-1), 11.1.0 (hasu); CI's 8.2.2 by the same tool in the `mpx4-net` job | — | measured (`notes/px21-ip-and-icmp.md` §2, §4) | `kmain_net`'s echo soak; the choice of the `peer` mechanism |
| black-box, QEMU's virtio network device on a socket netdev: a frame of 26 bytes reaches the guest as 26 bytes (the kernel counts it `short`), and frames for a group address and for the device's own are delivered | 11.1.1 (kasumi) | — | measured (the `peer` way's counters against its capture) | `tools/net-peer` B6, `tools/pcap-net` |


## px22 — UDP and the socket system calls (2026-10-10)

No Linux source, no BSD's, no libc's (glibc's included: the witnesses
link it, nobody read it), no network stack's (lwIP, picoTCP, smoltcp,
iPXE), no firmware's and no virtual machine monitor's (QEMU, or the
user-mode network library it links); none found by a search, and no
search for code was made; the refs clone's sparse checkout was not
widened. No disassembly. Permissively licensed kernels: none
consulted. What Linux answers a socket call was learned from outside:
the witnesses run on it under strace.

| source | version | licence | how consulted | for what |
|---|---|---|---|---|
| RFC 768 (User Datagram Protocol: the header, the pseudo-header, a checksum of zero meaning none and a computed zero sent as all ones) | 1980 | IETF | the author's own knowledge of the RFC | `kernel/udp`; `tools/paxnet.py`'s `udp`, `udp_sum`, `judge_udp` |
| RFC 1122 §4.1 (what a host does with UDP: the checksum verified and a failure silent, port unreachable for no listener; §3.2.2 for when no error is sent) | 1989 | IETF | the author's own knowledge of the RFC | `udp.input`'s order and causes; the port unreachable through px21's limiter |
| RFC 792 (destination unreachable, code 3) | 1981 | IETF | as px21 | `icmp.unreachable`'s code |
| RFC 862 (the echo service on port 7) | 1983 | IETF | the author's own knowledge of the RFC | `user/net/udpecho`; `tools/pcap-net`'s rule for a datagram from port 7 |
| RFC 1035 §4.1 (the DNS message: the header, a question, a resource record, name compression) | 1987 | IETF | the author's own knowledge of the RFC | `user/net/resolve` (the witness only: the kernel knows no DNS); `tools/paxnet.py`'s `dns_question`, `dns_answer`; `tools/gateway-probe --dns` |
| RFC 6761 (`.test` is reserved and never delegated) and RFC 5737 (192.0.2.0/24) | 2013, 2010 | facts | the author's own knowledge | the name and the address `tools/net-peer`'s DNS server answers with |
| Linux man-pages: `socket(2)`, `bind(2)`, `connect(2)`, `sendto(2)`/`send(2)`, `recvfrom(2)`/`recv(2)`, `getsockname(2)`, `getpeername(2)`, `getsockopt(2)`, `listen(2)`, `accept(2)`, `udp(7)`, `ip(7)` (the default local port range, 32768-60999; `EADDRINUSE`, `EADDRNOTAVAIL`), `socket(7)` (`SO_RCVTIMEO`: a `timeval`, `EAGAIN` at its end; `SO_TYPE`, `SO_ERROR`; `SO_BROADCAST`), `netdevice(7)` (the SIOC* ioctls `tools/linux-net` makes) | 6.x | GPL-2.0+ / BSD / man-pages' own (prose and constants) | the author's own knowledge of the pages | `kernel/socket`, `kernel/udp`'s port rules; `tools/linux-net` |
| uapi headers in the refs clone: `linux/in.h` (`struct sockaddr_in`, `IPPROTO_UDP`), `linux/socket.h`, `linux/net.h` (the SOCK_* types), `asm-generic/socket.h` (`SOL_SOCKET`, `SO_TYPE` 3, `SO_ERROR` 4, `SO_RCVTIMEO_OLD` 20), `asm-generic/errno.h`, `asm-generic/fcntl.h` (SOCK_CLOEXEC and SOCK_NONBLOCK are O_CLOEXEC and O_NONBLOCK); and, for the reference side only, `linux/if_tun.h` (`TUNSETIFF`, `IFF_TAP`, `IFF_NO_PI`), `linux/sockios.h`, `linux/if.h`, `linux/route.h` (`struct rtentry`) | the refs clone's | GPL-2.0 WITH Linux-syscall-note | read (the constants) | `kernel/socket`'s numbers; `tools/linux-net`'s ioctls |
| `arch/x86/entry/syscalls/syscall_64.tbl` (41 socket … 55 getsockopt, 288 accept4) | the refs clone's | GPL-2.0 (facts of the ABI) | read | `kernel/user`'s dispatch |
| `Documentation/networking/tuntap.rst` (a tap device from `/dev/net/tun`) and `Documentation/networking/ip-sysctl.rst` (`ip_local_port_range`) | the refs clone's | GPL-2.0 (prose) | read | `tools/linux-net`; the ephemeral range |
| black-box, Linux 7.2.8 (kasumi, in the `px13-ubuntu` container: Ubuntu 24.04, glibc 2.39-0ubuntu8.9) and the CI runner's: the eight witnesses under `strace -f` — which system calls glibc's `send`, `recv`, `sendto`, `recvfrom`, `fork` make; every errno `user/net/sockerr` prints; what `getsockname` answers before and after a first send and after `connect`; the source address of a datagram over loopback; 92 of 200 datagrams of 1000 bytes kept by an unread socket; a datagram with bytes after its end, with no checksum, with no data, to the subnet's broadcast: each delivered | 2026-10-10 | — | measured (`notes/px22/`) | every refusal in `kernel/socket`; `kernel/udp`'s source-address and length rules; the witnesses' expected output is Linux's own |
| black-box, QEMU's user-mode network and UDP: a datagram the host sends to a `hostfwd=udp` port reaches the guest's port from 10.0.2.2; one the guest sends to 10.0.2.2 reaches the host's 127.0.0.1 at the same port; 10.0.2.3 answers ARP as 52:55:0a:00:02:03 and hands a DNS query to the host's resolver (`tools/gateway-probe --dns`) | 11.1.1 (kasumi, nomad-1), 11.1.0 (hasu), 8.2.2 (CI) | GPL-2.0 (a program we run) | QEMU's documentation of `hostfwd` and the user network's addresses; measured | `tests/mpx4-udp`'s `user` way, `tools/udp-host` |

## px21a — the pin at 0.2.27, the ambient slot, `/dev/tty0` and `/dev/console` (2026-10-11)

No kernel's source, no libc's and no network stack's was read (ruling
#22); the refs clone's sparse checkout was not widened. No disassembly
of anything but pax's own kernels. Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf's CHANGELOG at `v0.2.27` ("Read this before you bump the pin", the `ffi` capability, the ambient pair) and wolf-lang PR #646's text | wolf-lang `0ddda6b7` | wolf's own | read | the pin, the three `capabilities: [ffi]` lines, `kernel/heap`'s `ambient`/`set_ambient`, `kernel/sched`'s save and restore |
| black-box Linux 7.2.8 (kasumi): `stat` of `/dev/tty0` (character, 4:0), `/dev/console` (5:1), `/dev/ttyS0`, `/dev/null` | — | — | measured | `kernel/files`' device numbers for the two nodes (their mode there is udev's policy, 0660 and 0600; PAX gives both the console's 0620) |
| black-box Linux: Ubuntu 24.04's packaged `beep` 1.4.9-1.1ubuntu2 (`/usr/bin/beep`, `81b9a8d1…`) in the `px13-ubuntu` container: `readelf -h -l` (type DYN, a `PT_INTERP` naming `/lib64/ld-linux-x86-64.so.2`), and `strace` of `beep -f 440 -l 100` and `beep -e /dev/console …` (`notes/px21a/beep-default.strace`, `beep-console.strace`): it looks for `/dev/tty0`, then `/dev/vc/0`, then the evdev speaker's path | — | — | measured | why the packaged file cannot run on PAX; which device nodes a beep program opens |
| Ubuntu's `beep` source package, 1.4.9-1.1ubuntu2 (`beep_1.4.9.orig.tar.gz` `3b6b03c2…`, `beep_1.4.9-1.1ubuntu2.debian.tar.xz` `6fe840cb…`, from Launchpad's archive of the package) | 1.4.9-1.1ubuntu2 | GPL-2+ (its `COPYING` and `debian/copyright`); a user program, not a kernel, a libc or a network stack | built, not committed: `tools/mkbeep` runs its own GNUmakefile with `-static` added to the link. Read: `debian/rules` and the GNUmakefile's compiler variables, to build it as the package does. Its C was not read | `/bin/beep` in `tests/mpx3-speaker`'s image |
| black-box Linux 7.2.8 (kasumi), python3 on a pty: `ioctl(fd, 0x8000451a)` (the request beep's evdev driver asks, as `notes/px18/beep.strace` prints it raw) answers `ENOTTY` on a terminal | — | — | measured | `kernel/console`: a request of type 'E' is plain `-ENOTTY`, not a refusal PAX reports |
| QEMU's documentation of `-icount shift=N` (one instruction every 2^N ns of virtual time) and a black-box check (two RDTSC reads in a row are 9 ticks apart on the native tier, 7 on release; two runs give one number) | 11.1.1 | GPL-2.0 (a program we run) | read, then measured | the cost of the save and restore per switch (`notes/px21a-the-pin-0227.md`) |

## px23 — TCP (2026-10-11)

No Linux source, no BSD's, no libc's (glibc's included: the witnesses
link it, nobody read it), no network stack's (lwIP, picoTCP, smoltcp,
iPXE), no firmware's and no virtual machine monitor's (QEMU, or the
user-mode network library it links, whose TCP is the other end of one
of the test's three ways and was only ever spoken to); none found by a
search, and no search for code was made; the refs clone's sparse
checkout was not widened. No disassembly. Permissively licensed
kernels: none consulted. What Linux answers a stream socket's calls,
and what it puts on a wire under the faults the tests inject, was
learned from outside: the witnesses run on it under strace, a script's
own TCP at the other end of a tap device.

| source | version | licence | how consulted | for what |
|---|---|---|---|---|
| RFC 9293 (TCP: the header, the states and their transitions, §3.10.7's processing of a segment by state, the acceptability test, resets and RFC 5961's challenge ACKs as §3.10.7.4 takes them in, the MSS option and its default of 536, zero-window probing, the silly-window rules it restates) and RFC 793 where 9293 defers to it | 2022, 1981 | IETF | the author's own knowledge of the RFCs | `kernel/tcp`; `tools/paxtcp.py`; `tools/paxnet.py`'s `tcp`, `judge_tcp`; `tools/pcap-net`'s TCP rules |
| RFC 1122 §4.2 (a host's TCP: §4.2.2.13 a close with data unread resets and a SYN may reopen from TIME-WAIT, §4.2.2.20 out-of-order segments queued, §4.2.3.2 the delayed ACK is a SHOULD, §4.2.3.3–4 the two silly-window rules and Nagle's algorithm, §4.2.3.5 R1 and R2, §4.2.3.9 ICMP errors, §4.2.3.10 no SYN for a broadcast address) | 1989 | IETF | the author's own knowledge of the RFC | `kernel/tcp`'s choices, each named in its header |
| RFC 6298 (the retransmission timer: the first RTO, SRTT and RTTVAR, Karn's algorithm, the backoff, the 60 s ceiling; §2.4's 1 s floor, from which `RTO_MIN` departs) | 2011 | IETF | the author's own knowledge of the RFC | `tcp.rtt_sample`, `tcp.timeout` |
| RFC 5681 (slow start, congestion avoidance, the initial window, fast retransmit and fast recovery, the window after a timeout, what a duplicate ACK is) | 2009 | IETF | the author's own knowledge of the RFC | `tcp.ack_in`, `tcp.fast_retransmit`, `tcp.establish` |
| RFC 6528 (initial sequence numbers: a clock plus a keyed function of the four addresses and ports) | 2012 | IETF | the author's own knowledge of the RFC | `tcp.isn` |
| RFC 1337 (a reset in TIME-WAIT is better ignored), RFC 5461 §4 (stacks that end a connection not yet synchronized on a soft ICMP error), RFC 7323 and RFC 2018 (only the kinds of the options skipped: 3, 8; 4, 5), RFC 7413 (kind 34) | 1992–2014 | IETF | the author's own knowledge | `tcp.time_wait_in`, `tcp.unreached`, `tcp.options`' counters |
| J.-P. Aumasson and D. J. Bernstein, "SipHash: a fast short-input PRF" (2012), and its 32-bit sibling HalfSipHash as its authors describe it | the paper | public domain (the algorithm) | the author's own knowledge; **not checked against a test vector** | the shape of `tcp.keyed`'s rounds; nothing depends on its being that function exactly (RFC 6528 asks that F be hard to predict without the key) |
| ISO 3309's CRC-32 (the reflected polynomial 0xedb88320) | a fact | — | the author's own knowledge | `user/net/say.h`'s `crc32_of`; the tools use Python's `zlib.crc32`, which agrees with it on every transfer |
| Linux man-pages: `tcp(7)` (`TCP_NODELAY`, `TCP_SYNCNT`, `TCP_USER_TIMEOUT`; the defaults `tcp_syn_retries` 6, `tcp_synack_retries` 5, `tcp_retries2` 15, `tcp_fin_timeout` 60), `ip(7)`, `socket(7)` (`SO_REUSEADDR`, `SO_ERROR`), `listen(2)` (the backlog), `accept(2)` (`accept4`'s flags), `connect(2)`, `shutdown(2)`, `send(2)`, `recv(2)`, `bind(2)`, `getsockopt(2)`, `ioctl(2)` | man-pages 6.x | various free licences | the author's own knowledge of the pages | `kernel/socket`'s stream calls; `kernel/tcp`'s give-up bounds |
| uapi headers in the refs clone: `linux/tcp.h` (`TCP_NODELAY` 1, `TCP_SYNCNT` 7, `TCP_USER_TIMEOUT` 18), `asm-generic/socket.h` (`SO_REUSEADDR` 2), `asm-generic/ioctls.h` (`FIONBIO` 0x5421), `asm-generic/errno.h` (`ECONNRESET` 104, `ETIMEDOUT` 110, `ECONNREFUSED` 111, `EHOSTUNREACH` 113, `EINPROGRESS` 115), `linux/in.h` | the refs clone's | GPL-2.0 WITH Linux-syscall-note | read | the numbers in `kernel/socket`, `kernel/tcp`, `kernel/files` |
| `arch/x86/entry/syscalls/syscall_64.tbl` (43 accept, 48 shutdown, 50 listen, 288 accept4) | the refs clone's | GPL-2.0 (facts of the ABI) | read | `kernel/user`'s dispatch |
| `Documentation/networking/ip-sysctl.rst` (`tcp_max_tw_buckets`: past its bound Linux destroys a time-wait socket at once) | the refs clone's | GPL-2.0 (prose) | read | the argument for a bounded time-wait table that gives up an entry when full |
| wolf's `spec/11-os.md` at v0.2.26 (the `net_*` builtins) and `corpus/net/echo_roundtrip.lu` (their use) | wolf-lang `89dc1394` | wolf's | read | `user/net/tcpwolf.lu`, `tcpwolfd.lu` |
| black-box, Linux 7.2.8 (kasumi, in the `px13-ubuntu` container) and the CI runner's: the ten witnesses under `strace -f` — which system calls they and wolf's runtime make (`ioctl(FIONBIO)`, `accept4` with `SOCK_CLOEXEC\|SOCK_NONBLOCK`; `epoll`, `eventfd2`, `clone3` and `futex` once a call finds nothing ready); every errno `user/net/tcperr` prints; that a reset after the peer's FIN leaves `EPIPE` and one before it `ECONNRESET`; that a `shutdown` refused with `ENOTCONN` still marks the socket; that a backlog of 2 lets 3 connections in and drops the next SYN; that `bind` to a port in time-wait is `EADDRINUSE` unless `SO_REUSEADDR`; that an ICMP host unreachable for a SYN ends the connect at once with `EHOSTUNREACH` and a port unreachable with `ECONNREFUSED`; that `TCP_USER_TIMEOUT` ends a read with `ETIMEDOUT`; and, on a tap device with `tools/net-peer --tcp` at its other end, that every transfer stays exact under the same faults | 2026-10-11 | — | run and observed (`notes/px23/`) | `kernel/socket`, `kernel/tcp`; `tests/mpx4-tcp`'s reference side |
| black-box, QEMU's user-mode network and TCP (QEMU 11.1.1, 11.1.0, 8.2.2): a connection the host makes to a `hostfwd=tcp` port reaches the guest's port from 10.0.2.2 once the guest's listener answers; one the guest makes to 10.0.2.2 reaches the host's 127.0.0.1 at the same port, and is reset when nothing listens there; a half-closed connection stays open the other way | documented (`hostfwd`), then run | — | observed with `tools/tcp-host` | `tests/mpx4-tcp`'s `user` way |

## px26: threads, futexes and signals

No kernel's, libc's or threading library's source was read or searched
for. pelt and boreutils are used as built from their own repositories
at their pins; their source was not read for how they work.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `clone(2)` (clone3's `struct clone_args`, the flag rules), `set_tid_address(2)`, `set_robust_list(2)`, `futex(2)`, `futex(7)`, `signal(7)`, `sigaction(2)`, `sigprocmask(2)`, `sigpending(2)`, `sigreturn(2)`, `sigaltstack(2)`, `kill(2)`, `tgkill(2)`, `execve(2)`, `madvise(2)`, `prctl(2)`, `termios(3)`, `sendfile(2)`, `splice(2)`, `copy_file_range(2)`, `readlink(2)`, `proc(5)` | man-pages 6.x | their own (mostly the Linux man-pages copyleft, some BSD) | read | `kernel/sched`, `kernel/process`, `kernel/futex`, `kernel/signal`, `kernel/vm`, `kernel/files`, `kernel/console` |
| uapi headers in the sparse checkout: `linux/sched.h` (CLONE_*), `linux/futex.h` (the operations, FUTEX_PRIVATE_FLAG, FUTEX_CLOCK_REALTIME), `arch/x86/include/uapi/asm/signal.h` (numbers, SA_*), `asm/sigcontext.h` (`struct sigcontext_64`, the extended state's software bytes, the two magics), `asm/ucontext.h` and `asm-generic/ucontext.h`, `asm-generic/siginfo.h` (the layout, SI_*, CLD_*, SEGV_*, ILL_*, FPE_*), `asm-generic/mman-common.h` (MADV_*) | the checkout's | GPL-2.0 WITH Linux-syscall-note | read | the numbers and layouts above |
| the x86-64 psABI (the red zone, the stack's alignment at a function's entry) and the Intel SDM vol. 1 §13 (XSAVE's area and header), vol. 2 (IRET, SYSRET) | — | their own | read | the signal frame and `rt_sigreturn` |
| Motorola's MC146818 data sheet (the registers, UIP, the data-mode and 24/12 bits) and the IBM PC/AT technical reference (ports 0x70 and 0x71); QEMU's documentation of `-rtc` | — | their own | read | `kernel/rtc` |
| RFC 8536 (the TZif format) | — | IETF | read | `tools/mkzone` (the UTC zone file, written from the RFC; the same bytes as tzdata's, measured) |
| black-box Linux 7.2.8 (kasumi, the `px13-ubuntu` container, glibc 2.39, strace 6.8): `strace -f` of pax's own builds of pelt `b32bebc` and boreutils `870815c` on a pseudo-terminal (`notes/px26/*.strace`, the keys and the script beside them) | — | — | measured | which calls the two make and with what arguments; which thread takes the terminal's SIGINT; what `ls -l` reads |
| black-box Linux: `user/elf/threads.c`, a static glibc program written for this lane, run on Linux 7.2.8 and on the CI runner's kernel | — | pax's own | measured | every answer `kernel/futex` and `kernel/signal` give that the man pages leave open: a private wait is not reached by a wake without the flag; pending signals run highest-numbered first; the handler starts with a fresh x87/SSE state; `uc_flags` 7 and a zero stack triple; the ucontext 8 bytes and the siginfo 312 above the handler's RSP; which calls run again under SA_RESTART; the exit status of a process whose leader exits first; a fault with its signal blocked or ignored still ends the process |

## px27: the writable tree

No kernel's, libc's or file system's source was read or searched for
(not Linux's, a BSD's, any tmpfs or ramfs). boreutils, pelt and lobo
are used as built from their own repositories at their pins; their
source was not read for how they work (bu21's `tools/roottest` was
read as a tool, for how a root guard is tested in a container). No GNU,
busybox, uutils or toybox source. Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `open(2)`/`openat(2)` (the flags, O_CREAT's mode and umask, the errors), `write(2)`, `pwrite(2)` (and its BUGS: O_APPEND), `lseek(2)`, `truncate(2)`, `mkdir(2)`, `rmdir(2)`, `unlink(2)`, `rename(2)`, `link(2)`, `symlink(2)`, `mknod(2)` (EPERM for a file system that makes none), `chmod(2)`, `chown(2)`, `utimensat(2)`, `stat(2)`, `statx(2)`, `getdents(2)`, `fsync(2)`, `umask(2)`, `access(2)`, `copy_file_range(2)`, `sendfile(2)`, `splice(2)`, `getcwd(3)`, `path_resolution(7)`, `inode(7)`, `tmpfs(5)` | man-pages 6.x | their own | read | every call's arguments and errors; what is refused and with which errno |
| POSIX.1-2024 (`rename`, `unlink`, `rmdir`, `readdir`: what a reading of a directory may return while it changes) | 2024 | IEEE/The Open Group | read | `kernel/tree`'s `rename` and `entry_at` |
| uapi headers in the sparse checkout: `asm-generic/fcntl.h` and `linux/fcntl.h` (O_*, AT_REMOVEDIR, AT_EACCESS, RENAME_*), `linux/stat.h` (`struct statx`, STATX_BTIME), `arch/x86/include/uapi/asm/stat.h`, `asm-generic/errno-base.h`, `asm-generic/errno.h`, `arch/x86/entry/syscalls/syscall_64.tbl` (the numbers) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | read | the constants and the layouts |
| the Intel SDM vol. 2 (MOVS, STOS, REP) and the x86-64 psABI | — | their own | read | `boot/tree.S` |
| black-box Linux 7.2.8 (kasumi, a throwaway `px13-ubuntu` container, strace 6.8, every program on a tmpfs): `strace -f` of pax's own builds of boreutils `abc59f5` (`mkdir`, `rmdir`, `rm`, `mv`, `cp`, `ls`, `stat`, `cat`) and pelt `b32bebc` (`>`, `>>`, `<>`, a here-document), and of lobo `b256d2e` serving, reloading, reopening its logs and stopping (`notes/px27/straces/`) | — | — | measured | which calls and flags a program in an image, and lobo, make on files: the list this lane implements, and what it leaves refused |
| black-box Linux: `user/elf/tree.c`, a static glibc program written for this lane, pid 1 with its root a tmpfs in a throwaway container (`tools/linux-tree`), on Linux 7.2.8 and on the CI runner's kernel | — | pax's own | measured | every answer the man pages leave open or this lane had predicted: a directory's size (40 and 20 an entry) and link count; `O_RDONLY\|O_TRUNC` truncates; `pwrite` on an O_APPEND descriptor appends; a hole's blocks; what `rmdir` and `rename` answer for `.`, `..`, `/` and a mount point; a removed working directory (`getcwd` -ENOENT, 0 links, a reading of it -ENOENT, nothing made in it); `copy_file_range`, `sendfile` and `splice` between files and onto O_APPEND; which times a write, a read, a rename, a truncation and an unlink move |
| black-box Linux: `user/console/shell-tree.keys` typed into the same binaries (`tools/linux-tree`: `tools/linux-tty` inside the container) | — | — | measured | the session's reference transcript, taken afresh at every run |

## px24: readiness (poll, epoll, eventfd and the rest lobo's runtime asks for)

No kernel's, libc's, event library's or network stack's source was read
or searched for, and wolf's runtime was not read for behaviour PAX
must match: lobo and the wolf witness are used as built and observed
under `strace`. Permissively licensed kernels: none consulted. No
`ptrace` launcher and no vDSO trick: which clocks a program reads was
not taken from Linux at all.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `poll(2)`, `epoll(7)`, `epoll_create1(2)`, `epoll_ctl(2)`, `epoll_wait(2)`, `eventfd(2)`, `fcntl(2)`, `readv(2)`, `send(2)`, `recv(2)`, `connect(2)`, `socket(7)`, `tcp(7)`, `pipe(7)`, `getrandom(2)`, `prctl(2)`, `sigaltstack(2)`, `sched_setaffinity(2)`, `signal(7)` | man-pages 6.x | their own (verbatim-copying and GPL, prose) | read | `kernel/ready`, `kernel/event`, `writev`, `sigaltstack`, `sched_getaffinity`, `getrandom`'s flags |
| uapi headers in the sparse checkout: `asm-generic/poll.h` (POLL*), `linux/eventpoll.h` (EPOLL*, `struct epoll_event` packed on x86-64), `linux/eventfd.h`, `linux/uio.h` (UIO_MAXIOV), `linux/random.h` (GRND_*), `asm-generic/signal-defs.h` and `asm/signal.h` (SS_*, MINSIGSTKSZ, SA_ONSTACK), `asm-generic/socket.h` (SO_ACCEPTCONN) | the refs clone's | GPL-2.0 WITH Linux-syscall-note | read | the numbers |
| wolf's `spec/11-os.md` at v0.2.27 (`net_listen`, `net_accept`, `net_connect`, `net_read`, `net_write`, `net_close`, `net_port`; `scope`, `spawn`, channels) | wolf-lang `0ddda6b7` | wolf's | read | `user/net/waitwolf.lu` (what the builtins promise a program, not how the runtime keeps the promise) |
| black-box Linux 7.2.8 (kasumi, the `px13-ubuntu` container, glibc 2.39, strace 6.8): lobo `b256d2e` built static by wolf 0.2.27 and `user/net/waitwolf.lu`, each under `strace -f` with a request set (`notes/px24/linux/`) | — | — | measured | which calls wolf's runtime and lobo make once a call must wait, with every flag: `epoll` level-triggered with EPOLLONESHOT and EPOLLRDHUP, an `eventfd`, `poll(POLLIN)`, `writev`, `sigaltstack`, `sched_getaffinity`; and what they never ask (`EPOLLET`, `epoll_pwait`, `sendmsg`, `sendfile`) |
| black-box Linux 7.2.8 and the CI runner's: the five probes (`user/net/nbprobe.c`, `pollprobe.c`, `epollprobe.c`, `evprobe.c`, `restprobe.c`), written for this lane | — | pax's own | measured | every answer the man pages leave open: what `poll` says of each kind of descriptor in each state (a stream socket never connected is POLLOUT\|POLLHUP; SHUT_WR leaves POLLOUT set; a reset is all five bits and POLLERR goes when the error is taken; a full pipe is writable again after 4096 bytes are read, not 4095); that a reset keeps the bytes already received; epoll's errnos; that EPOLL_CTL_MOD arms a registration again; that `lseek` on an epoll descriptor and on an eventfd answers 0; an anonymous inode's mode 0600; that `writev` to a pipe is one write for PIPE_BUF's rule and reads every part before it writes; `sigaltstack`'s answers and the context's stack triple |
| black-box, QEMU's user-mode network (11.1.1): of 64 connections begun at once to a `hostfwd=tcp` port, some never reach the guest (one capture: 52 SYNs of 65, each answered) | — | — | measured | `tools/ready-host` makes its connections one after another |

## px30: the sound card

No kernel's, libc's, sound server's, sound library's or driver's source
was read or searched for (not Linux's sound core, its OSS emulation or
virtio-snd driver, ALSA's library, OSS, SDL, PulseAudio, PipeWire), and
no QEMU device or audio source. Linux and QEMU were run, never read.

| source | version | licence | how | used for |
|---|---|---|---|---|
| OASIS Virtual I/O Device (VIRTIO) specification §5.14 (the sound device: configuration, queues, request codes and structures, the PCM format and rate enumerations, the stream's states) and §4.1 (the PCI transport) | 1.2, 1.3 | OASIS (a specification) | the author's own knowledge of it, then measured against QEMU's answers (the PCM_INFO response, the device's features, each request's status) | `kernel/sound`, `kernel/virtio` |
| uapi `linux/soundcard.h` (request numbers, AFMT_*, DSP_CAP_*, `audio_buf_info`, `count_info`, SOUND_VERSION) and `sound/asound.h` (only to size ALSA's PCM interface for the prediction) | the sparse checkout | GPL-2.0 WITH Linux-syscall-note | read | `kernel/sound`, `user/sound`, `user/play/kd.S` |
| the OSS programmer's guide (the order SETFMT, CHANNELS, SPEED; that a request answers what was set) and man-pages `open(2)`, `ioctl(2)`, `close(2)`, `poll(2)` | — | their own | read | `kernel/sound`'s answers |
| black-box Linux 7.2.8 (kasumi's own kernel image and modules, run under QEMU 11.1.1 by `tools/linux-sound` with each candidate device; busybox-static and strace 6.8 from `px13-ubuntu`) | 7.2.8-1-cachyos | GPL-2.0 (programs we run) | measured | the device survey, the witnesses' straces, what Linux answers at the edges (`notes/px30/linux-*.serial.log`), its close's drain, its version answer 0x030810 |
| QEMU's documentation (`-audiodev` and its `out.frequency`, `wav`, `coreaudio`, `none`; `-device virtio-sound-pci`) and black-box runs of 11.1.1 (kasumi, nomad-1), 11.1.0 (hasu) and the CI runner's | — | GPL-2.0 (a program we run) | measured: `info pci`/`info qtree` of the device; the `wav` backend writes only while the stream has data (an underrun's gap is not in the file, Linux's alike) | `tests/mpx3-sound`, `tools/wav-notes` |

## px32: the orchestra (the part format, synthesised timbres)

No synthesiser's, tracker's, sound library's or music engine's source
was read or searched for (no SoundFont player, MIDI synthesiser,
tracker or audio DSP library). No recorded sample, sound font or sample
set is used: every timbre is computed in wolf from arithmetic at
start-up.

| source | version | licence | how | used for |
|---|---|---|---|---|
| the textbook methods: additive synthesis (a periodic wave as a sum of sine partials), wavetable lookup by a phase accumulator, ADSR envelopes, the linear-congruential generator, one-pole low-pass filters, vowel formants as a fixed spectral envelope, constant-power panning, a look-ahead peak limiter, the Goertzel algorithm (one DFT bin) | — | general knowledge | the author's own knowledge, no text copied | `user/play/orch.lu`, `tools/orch-check` |
| the published partial series of church and tubular bells (hum 0.5, prime 1, tierce 1.2, quint 1.5, nominal 2) and of a kettledrum's membrane modes (about 1 : 1.50 : 1.74 : 2.00 : 2.24 : 2.49); the vowel "ah"'s first formants (about 750, 1150, 2800 Hz) | — | general knowledge (acoustics) | the author's own knowledge | `orch.lu`'s bells, timpani and choir |
| QEMU 11.1.1's `wav` backend (kasumi, nomad-1) and the CI runner's | — | GPL-2.0 (a program we run) | measured: its data size is left 0 when QEMU ends (as px30's `wav-notes` found) | `tools/orch-check` |

## px36: the file changes (modes, times and links; the pin to 0.2.28)

No kernel's, libc's or file system's source was read or searched for
(not Linux's, a BSD's, any tmpfs). boreutils and pelt are used as built
from their own repositories at their pins; their source was not read.
No GNU, busybox, uutils or toybox source. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `chmod(2)`/`fchmodat(2)`, `chown(2)` (root since Linux 2.2.13 "treated like other users": the set-ID bits), `utimensat(2)` (UTIME_NOW, UTIME_OMIT, ctime "even if the other timestamps don't change", AT_SYMLINK_NOFOLLOW, "the greatest value supported … not greater than the specified time"), `link(2)`/`linkat(2)` (Linux does not dereference `oldpath`; AT_SYMLINK_FOLLOW, AT_EMPTY_PATH), `symlink(2)`, `readlink(2)`, `open(2)` (O_NOFOLLOW), `path_resolution(7)` (a link before the last component, the final link, trailing slashes, 40 links), `symlink(7)` (a link's permissions are always 0777), `capabilities(7)` (CAP_FSETID) | man-pages 6.x on kasumi | their own | read | every new call's arguments and errors; which calls follow a last link |
| POSIX.1-2024 `chown` (EINVAL for an owner or group ID the implementation does not support) | 2024 | IEEE/The Open Group | read | the refusal of an owner that is not root |
| uapi headers in the sparse checkout: `linux/fcntl.h` (AT_SYMLINK_FOLLOW, AT_SYMLINK_NOFOLLOW, AT_EMPTY_PATH), `linux/stat.h` (UTIME_NOW, UTIME_OMIT, S_IFLNK), `arch/x86/entry/syscalls/syscall_64.tbl` (the numbers) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | read | the constants |
| wolf's CHANGELOG at `v0.2.28` ("Read this before you bump the pin") | wolf-lang `f71ece8e` | wolf's own | read | the pin |
| black-box Linux 7.2.8 (kasumi, a throwaway `px13-ubuntu` container as root, strace 6.8, every program on a tmpfs): `strace -f` of pax's own builds of boreutils `2ab3651` (`chmod`, `touch`, `ln`, `mkdir -m`, `cp -p`, and `ls -l`, `stat`, `readlink`, `cat`, `rm`, `mv` meeting links; `notes/px36/straces/`) | — | — | measured | the calls and flags bu22's binaries make: `chmod`, `utimensat` (UTIME_NOW, UTIME_OMIT, AT_SYMLINK_NOFOLLOW), `linkat`, `symlink`, `readlink`, `rename` over a temporary name |
| black-box Linux: `user/elf/tree.c`'s px36 sections, pid 1 with its root a tmpfs in a throwaway container (`tools/linux-tree`) | — | pax's own | measured | what the man pages leave open: a link's `st_blocks` (none below a 128-byte target, eight from it), a link's atime moved by a walk through it and by `readlink`, root's `chown` clearing set-ID bits whatever ids were asked, -1 included, a new name with a trailing slash -ENOENT, O_NOFOLLOW with O_DIRECTORY -ENOTDIR, `fchmodat2`'s AT_SYMLINK_NOFOLLOW on a link -EOPNOTSUPP, both UTIME_OMIT leaving ctime, times before 1970 and past 2262 |
| black-box Linux: `user/console/shell-changes.keys` typed into the same binaries (`tools/linux-tree`) | — | — | measured | the session's reference transcript, taken afresh at every run |

## px39: the credentials (a process's ids and groups)

No kernel's, libc's or file system's source was read or searched for,
nor that of `su`, `login`, shadow-utils or util-linux. The rules are
px38's model (`notes/px38/check-cred.py`, written from the man pages
and held to px38's recorded rows) and black-box runs this lane took.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `credentials(7)`, `setuid(2)`, `setreuid(2)`, `setresuid(2)`, `setfsuid(2)`, `getresuid(2)`, `getgroups(2)` (NGROUPS_MAX "32 before Linux 2.6.4"), `execve(2)` (the saved set-user-ID copied from the effective), `capabilities(7)` ("Effect of user ID changes on capabilities"), `prctl(2)` and `PR_SET_DUMPABLE(2const)` (when the attribute is reset), `PR_GET_NO_NEW_PRIVS(2const)`, `getauxval(3)` (AT_SECURE), `proc_pid_status(5)` (`Uid`, `Gid`, `Groups`, the `Cap*` lines), `user_namespaces(7)` (`/proc/<pid>/setgroups`), `nptl(7)` (ids are per thread in the kernel) | man-pages 6.x | various free licences | read | the rules of `kernel/cred`; what to measure |
| uapi headers in the sparse checkout: `arch/x86/entry/syscalls/syscall_64.tbl` (105, 106, 113 to 120, 122, 123), `linux/prctl.h` (PR_GET_DUMPABLE 3, PR_GET_KEEPCAPS 7, PR_GET_SECUREBITS 27, PR_GET_NO_NEW_PRIVS 39), `linux/auxvec.h` (AT_UID to AT_SECURE) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | read | the numbers |
| px38's recorded answers: `notes/px38/linux/vm.txt` (the `cred` section, 2,684 lines, real root of Linux 7.2.8 under QEMU) and `notes/px38/check-cred.py` | pax `fe7c05b` | pax's own | read; the recording is `tests/mpx5-users.d/linux/cred.txt` to the byte | the reference `kernel/cred` is held to |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image booted under QEMU 11.1.1 with `notes/px39/vminit.c` as pid 1: root of the initial user namespace, every capability; `notes/px39/linux-vm.sh`): `user/elf/cred.c` again (byte-identical to px38's recording), the same after `as 1000 1000`, `user/elf/ident.c` as root and as 1000:1000, `user/elf/ids.c`, the soak | — | pax's own programs | measured (`tests/mpx5-users.d/linux/`, `vm.meta`) | what the man pages leave open: which call clears dumpable, dumpable and AT_SECURE at `execve` (the file-system ids and the group list enter into both), `CapPrm`, the `Groups:` line with no group, the order `getresuid` writes in, the order `setgroups` and `getgroups` check in, 32-bit ids, `prctl`'s other arguments, the mode of `/proc/self/setgroups` |
| black-box Linux 7.2.8: the same programs as uid 1000 of a rootless podman container (`px13-ubuntu`; `notes/px39/linux-ct.sh`) | — | pax's own programs | measured (`notes/px39/linux/ct/`) | a second witness for a user's rows only; never a reference for root |


## px41: the runner flakes (play's sleep, lobo-session's ports)

| source | where | licence | how | used for |
|---|---|---|---|---|
| man-pages `clock_nanosleep(2)` (TIMER_ABSTIME; the raw call answers a negative errno; EINTR on an absolute sleep is answered by calling again), `clock_gettime(2)`, `nanosleep(2)` (a sleep is never shorter than asked) | the man-pages project | as the man pages | read | `user/play/kd.S`'s `play_now_ms` and `play_sleep_until_ms`; why PAX's sleep ends the tick after its target |
| `syscall_64.tbl` (clock_gettime 228, clock_nanosleep 230) and the uapi `linux/time.h` (CLOCK_MONOTONIC 1, TIMER_ABSTIME 1) | the sparse checkout | GPL-2.0 WITH Linux-syscall-note | read | the numbers |
| pax's own `kernel/user` (`sleep_until`), `kernel/timer`, `kernel/speaker` | this repository | pax's own | read | the arithmetic of a late tick (`notes/px41-the-runner-flakes.md`) |
| man-pages `ip(7)` (`ip_local_port_range`, a port of 0 at `bind`), `bind(2)`; QEMU's documentation of `-serial tcp:` (a connection made by QEMU when `server` is not given) and of `-nic user,hostfwd=` | the man-pages project; QEMU's manual | as each | read | `tools/lobo-session`'s ports and its console |
| black-box Linux 7.2.8 (kasumi) and QEMU 11.1.1: a million rounds of bind to port 0, read, close; a QEMU given one host port for two forwards | — | — | measured | how often one port is answered twice; what QEMU does then (`notes/px41/kasumi/`) |

## px42: the owners (a file's owner and group)

No kernel's, libc's or file system's source was read or searched for,
nor that of `su`, `login`, shadow-utils, util-linux or coreutils. The
rules are px38's recorded rows and black-box runs this lane took; where
the man pages and the measurement part, the measurement is what PAX
does and the note says so. Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `chown(2)` (the owner may change the group to one he is in; the set-ID bits on a change by an unprivileged user, and by root "Linux-specific"), `fchownat(2)` (AT_EMPTY_PATH, AT_SYMLINK_NOFOLLOW), `stat(2)` and `statx(2)` (`st_uid`, `st_gid`; `stx_uid`, `stx_gid`, STATX_UID, STATX_GID), `inode(7)`, `mkdir(2)` and `open(2)` (the group of a new file; the set-group-ID directory), `symlink(2)`, `unix(7)` (a socket's name), `credentials(7)` (the file-system ids), `proc(5)` (who owns `/proc/<pid>`), `cpio(5)` | the pages px36 and px38 cite | their own (GPL-2.0-or-later, BSD, verbatim) | recalled, not opened again in this lane (`px13-ubuntu` holds no man pages); no row rests on them: each is measured | what to ask |
| uapi headers in the sparse checkout: `arch/x86/include/uapi/asm/stat.h` (`struct stat`: `st_uid` at 28, `st_gid` at 32), `include/uapi/linux/stat.h` (`struct statx`: `stx_uid` at 20, `stx_gid` at 24; STATX_UID 8, STATX_GID 16), `linux/fcntl.h`, `arch/x86/entry/syscalls/syscall_64.tbl` (92, 93, 94, 260: all answered since px36) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | read | offsets and numbers; no number added |
| `Documentation/driver-api/early-userspace/buffer-format.rst` | the sparse checkout's | GPL-2.0 | read | the header's uid and gid fields |
| px38's recorded answers: `notes/px38/linux/vm.txt` (the `perm` section, 382 lines, real root of Linux 7.2.8 under QEMU) | pax `fe7c05b` | pax's own | read; `tests/mpx5-users.d/linux/perm.txt` to the byte | sections E (`chown`, 71 rows) and H (who owns what is made, 13 rows): the rule and the stamps |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image booted under QEMU 11.1.1 with `notes/px42/vminit.c` as pid 1: root of the initial user namespace, every capability; `notes/px42/linux-vm.sh`): `user/elf/own.c` as root and after `as 1000 1000`, `user/elf/perm.c` again (byte-identical to px38's recording), the soak | — | pax's own programs | measured (`tests/mpx5-users.d/linux/`, `vm-own.meta`) | what px38 did not ask: a link's and a socket's stamp, S_ISGID and the sticky bit at creation, `fchown`, `lchown`, `fchownat`, a `chown` that asks for nothing, which group decides the set-group-ID bit, the file-system ids against the effective ones, 32-bit ids, `/proc/<pid>`'s owner and when its files are root's |
| black-box Linux 7.2.8, the same boot with PAX's image archive as its initramfs (a second archive after it holds `/init`): boreutils' `ls -ln` and `ls -l` | boreutils `2ab3651` | pax's build of boreutils' own | measured (`ls.txt`, `ls-names.txt`, `vm-image.meta`) | an image's owners as Linux reads the same bytes |
| black-box Linux in a container (`tools/linux-tree`): `user/elf/tree.c`'s `owner:` line | — | pax's own | measured afresh at every run of `tests/mpx3-tree` | `chown` to 1000:1000 by root |


## px43: the file checks (open, truncate, access, execve, the walk)

No kernel's, libc's or file system's source was read or searched for,
nor that of `su`, `login`, shadow-utils, util-linux or coreutils. Every
rule the kernel follows is a row Linux answered (px38's recording, or
this lane's probe on the same kind of boot); where a man page and a
measurement could part, the measurement decides and the note says so.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `path_resolution(7)` (search permission on each directory of the lookup, EACCES), `inode(7)` and `credentials(7)` (the class; the file-system ids), `open(2)` (O_TRUNC, O_CREAT, EISDIR), `truncate(2)`, `access(2)` and `faccessat2` (the real ids; AT_EACCESS), `execve(2)` (EACCES for no execute permission), `chdir(2)` and `fchdir`, `getcwd(3)`, `unix(7)`; POSIX.1-2024 XBD 4.5 (file access permissions) and 4.16 (pathname resolution) | the pages px38 cites | their own | recalled, not opened in this lane; no row rests on them: each is measured | what to ask |
| uapi constants already in pax's source (`kernel/files`: AT_EACCESS 0x200, AT_EMPTY_PATH, O_TRUNC, O_CREAT, O_DIRECTORY; `kernel/user`: 21, 76, 80, 81, 269, 439, all answered before this lane), taken from the sparse checkout by earlier lanes | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | not opened again | flags; no number added |
| px38's recorded answers: `notes/px38/linux/vm.txt`'s `perm` section (sections A, B, G: 221 rows, real root of Linux 7.2.8 under QEMU) | pax `fe7c05b` | pax's own | read; `tests/mpx5-users.d/linux/perm.txt` to the byte | the class, root's three rules, real against file-system ids |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image under QEMU 11.1.1, `notes/px43/vminit.c` as pid 1: root of the initial user namespace, every capability; the initramfs PAX's own `chk` archive with `/init` after it; `notes/px43/linux-vm.sh`): `user/elf/chk.c` as root dropping to px38's five actors, and after `as 1000 1000`; the soaks | — | pax's own programs | measured (`tests/mpx5-users.d/linux/chk*.txt`, `vm-chk.meta`) | what px38 did not ask: `.`, `..`, a trailing `/`, a missing or too-long name under a directory one may not search, a working directory and a directory descriptor that lost search, links through such a directory, O_TRUNC with O_RDONLY, O_CREAT and O_EXCL where the directory refuses, `truncate` and O_WRONLY of a directory, a socket's name, `access` with real, effective and file-system ids apart (AT_EACCESS is the file-system ids), `execve` by class of an archive file, a descriptor held across a `chmod` |

## px44: names and metadata (directory write, sticky, the protected settings, chmod, utimensat, set-ID bits, connect)

No kernel's, libc's or file system's source was read or searched for,
nor that of `su`, `login`, shadow-utils, util-linux or coreutils. Every
rule the kernel follows is a row Linux answered (px38's recordings, or
this lane's rows of `chk` on the same kind of boot with the protected
settings at 1); where the prediction and the measurement parted, the
measurement decided and the note says so. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `proc_sys_fs(5)` (the four protected settings), `inode(7)` (the sticky bit), `unlink(2)`, `rmdir(2)`, `rename(2)` (both directories; a directory's `..`; two names of one file), `link(2)`, `symlink(7)`, `chmod(2)`, `utimensat(2)`, `write(2)`, `truncate(2)`, `fallocate(2)` (its errors), `unix(7)` (write permission on the socket's name); POSIX.1-2024 XBD 4.5, XSH `rename()`, `unlink()`, `chmod()`, `futimens()` | the pages px38 cites | their own | recalled, not opened in this lane; no row rests on them alone: each is measured | what to ask |
| uapi constants already in pax's source (`kernel/files`: S_ISVTX, S_ISUID, S_ISGID, S_IXGRP, UTIME_NOW, AT_REMOVEDIR; `kernel/user`: the call numbers), and `fallocate`'s number 285 from `tools/census/syscall_64.csv` (the syscall table px04 took from the sparse checkout) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | not opened again | one number added (285) |
| px38's recorded answers: `notes/px38/linux/vm-protected.txt`'s `perm` and `setid` sections (real root of Linux 7.2.8 under QEMU, the four settings at 1) | pax `fe7c05b` | pax's own | read; `tests/mpx5-users.d/linux/perm.txt` and `setid.txt` to the byte | directory write, the sticky bit, `chmod`, `utimensat`, `connect`, the protected rows, what takes the set-ID bits |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image under QEMU 11.1.1, `notes/px44/vminit.c` as pid 1: root of the initial user namespace, every capability, the four settings written to 1 before the probe; the initramfs PAX's own `chk` archive with `/init` after it; `notes/px44/linux-vm.sh`): `user/elf/chk.c` as root dropping to px38's five actors and to two id states, and after `as 1000 1000`; the soaks | — | pax's own programs | measured (`tests/mpx5-users.d/linux/chk*.txt`, `vm-chk.meta`) | what px38 did not ask: what is answered first (an existing name, a missing one, the kind of name, two names of one file, `link`'s EPERM before EACCES, a bound socket's `bind`), a directory moved between parents, sticky directories of root and not world-writable, links of four owners followed at the end and in the middle of a path, O_CREAT of four owners' files, hard links to eleven kinds of file, the settings' files, `chmod` by every actor, `futimens` against the descriptor's mode, ten writes to set-ID files and the writer's ids against the opener's, `connect` to closed names and regular files, root after `setfsuid(1002)` and as (0 1000 0) |

## px45: processes and root's things (who may signal whom, root's calls, /dev's modes, /proc/<pid> by owner, SO_PEERCRED)

No kernel's, libc's, file system's or ALSA's source was read or searched
for, nor that of `su`, `login`, shadow-utils, util-linux or coreutils.
Every rule the kernel follows is a row Linux answered (px38's
recordings, or this lane's `rights` and `devs` on the same kind of
boot); where the prediction and the measurement parted, the
measurement decided and the note says so. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `kill(2)` (the permission rule, SIGCONT within a session, a zombie is a process), `tgkill(2)`, `signal(7)`, `sigaction(2)`'s siginfo, `setpriority(2)`, `sched_setscheduler(2)`, `chroot(2)`, `reboot(2)`, `ioctl_console(2)` and `KIOCSOUND(2const)`, `proc_pid_environ(5)`, `ptrace(2)`'s access mode, `unix(7)` and `socket(7)`'s SO_PEERCRED; POSIX.1-2024 XSH `kill()` | kasumi's man-pages (the pages of `kill(2)` and `ioctl_console(2)` opened; the rest recalled) | their own | read, where opened; no row rests on them alone: each is measured | what to ask |
| uapi `linux/reboot.h` (LINUX_REBOOT_MAGIC1, 2, 2A, 2B, 2C), `linux/resource.h` (PRIO_PROCESS, PRIO_PGRP, PRIO_USER), `linux/sched.h` (SCHED_*, SCHED_RESET_ON_FORK), `asm-generic/socket.h` (SO_PEERCRED 17), `linux/kd.h` and `linux/soundcard.h` (already pax's), and the call numbers 140, 141, 144, 145, 161, 164 to 166, 169 to 171, 227 from `tools/census/syscall_64.csv` (px04's, from the sparse checkout) | the sparse checkout's | GPL-2.0 WITH Linux-syscall-note | opened for these constants | the numbers and constants |
| px38's recorded answers: `notes/px38/linux/vm-protected.txt`'s `sig` and `priv` sections (real root of Linux 7.2.8 under QEMU) | pax `fe7c05b` | pax's own | read; `tests/mpx5-users.d/linux/sig.txt` and `priv.txt` to the byte (this lane's own boot of the same binaries reproduced both) | who may signal whom (102 rows), `/proc/<pid>` by reader, what only root may do |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image under QEMU 11.1.1, `notes/px45/vminit.c` as pid 1: root of the initial user namespace, every capability, the four protected settings written to 1; the initramfs PAX's own `rights` archive with `/init` after it; `notes/px45/linux-vm.sh`): `user/elf/rights.c` as root dropping to its sender and reader states, after `as 1000 1000`, and its soaks | — | pax's own programs | measured (`tests/mpx5-users.d/linux/rights*.txt`, `vm-rights.meta`) | `tkill`; a zombie signalled (by the rule, never -ESRCH); `kill(-1)` and `kill(0)` answers; `si_uid` the real id; SIGCHLD whatever the ids; a held port's -EACCES first; setpriority's and sched_setscheduler's rules for oneself and others, a zombie's; chroot's, umount2's and clock_settime's argument errors before -EPERM, reboot's and sethostname's after it; devtmpfs's modes; `/proc/<pid>`'s owners, `cmdline` and `environ` texts, ptrace's read mode with the file-system ids, a zombie's files; SO_PEERCRED (socketpair, listener, connected ends, unconnected, AF_INET, a short length, the effective ids) |
| black-box Linux 7.2.8-1-cachyos with its own modules (`virtio_snd`, `snd-pcm-oss`, decompressed and loaded as `tools/linux-sound` does, px30's) and QEMU's `virtio-sound-pci`: `notes/px45/devs.c` as root and as 1000:1000 | — | pax's own program | measured (`notes/px45/linux-devs.serial.log`) | `/dev/dsp` and `/dev/snd/*` 0600 root's on devtmpfs (a user's own open -EACCES), OSS ioctls on a descriptor root opened not gated; KIOCSOUND and KDMKTONE refused (-EPERM) to a user on a virtual terminal that is not its controlling terminal, owned or not, and allowed on its controlling terminal |

## px48: job control (groups, sessions, the controlling terminal, stops, the foreground group's keys, hangup)

No kernel's, libc's, shell's or terminal driver's source was read or
searched for, nor that of `su`, `login`, util-linux or procps (ruling
#22). BusyBox (the witness shell) was run, never read. Every rule the
kernel follows is a row Linux answered on real root's guest (this lane's
`jobs` probe and the shell session), or s240's recorded rows; where the
prediction and the measurement parted, the measurement decided and the
note says so. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `setpgid(2)`, `setsid(2)`, `getsid(2)`, `credentials(7)`, `wait4(2)`, `waitid(2)`, `wait(2)`, `kill(2)`, `signal(7)`, `sigaction(2)` (SA_NOCLDSTOP, CLD_STOPPED, CLD_CONTINUED), `sigsuspend(2)`, `ioctl_tty(2)` and `TIOCSCTTY(2const)`, `TIOCSPGRP(2const)`, `termios(3)` (ISIG, TOSTOP, VMIN, VTIME), `tty(4)`, `proc_pid_stat(5)` | man-pages 6.x, the author's own knowledge | GPL-compatible documentation | the rules, as documentation | `kernel/sched`, `kernel/signal`, `kernel/process`, `kernel/console`, `kernel/files`, `kernel/procfs` |
| POSIX.1-2024: XBD 3 (process group, session, orphaned process group, controlling terminal), XBD 11.1.2 to 11.1.4 and 11.1.9 (the controlling terminal, terminal access control, the special characters), XSH `setpgid`, `setsid`, `tcsetpgrp`, `tcgetpgrp`, `tcgetsid`, `waitpid`, `waitid`, `kill`, `_exit` (the hangup and the orphaned group), the job-control rationale | 2024 | The Open Group | read (the author's own knowledge of it) | the same |
| uapi values: the TIOC* requests (TIOCSCTTY 0x540e, TIOCGPGRP 0x540f, TIOCSPGRP 0x5410, TIOCNOTTY 0x5422, TIOCGSID 0x5429), WUNTRACED 2, WCONTINUED 8, CLD_STOPPED 5, CLD_CONTINUED 6, TOSTOP 0x100, `rt_sigsuspend` 130 | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box: the probe, built against glibc 2.39's headers in `px13-ubuntu`, asked the same numbers of Linux and PAX and got the same answers | the constants |
| wolf-lang `211d28cb`'s s240 note, `grp.c`, `sess.c`, `run-linux.log` and its strace of dash and GNU timeout | wolf-lang `211d28cb` | the org's own | read | §2's inputs, §3's predictions, the probe's shapes (`user/elf/jobs.c` is this lane's own) |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px48/vmjob.c` as pid 1, the program on a fresh pseudo-terminal as its session leader; the initramfs the suite's own archives) | — | GPL-2.0 (a program we run) | run, never read: `jobs` as root and as 1000:1000, the shell as root and as `pax` | `tests/mpx5-jobs.d/linux/` |
| Ubuntu 24.04 `busybox-static` `1:1.36.1-6ubuntu3.1`, the .deb `944b2728…`, `usr/bin/busybox` `dbac288c…` | Ubuntu archive | GPL-2.0 (a program we run) | fetched by digest and run, never read (`tools/fetch-busybox`, `user/busybox.pin`) | the witness shell (`sh -i`), and `sleep` |
| rootless podman 6.1.3 on kasumi, `px13-ubuntu`; CI's Docker with `python:3.12-slim` by digest | — | — | run: the user's sessions in a throwaway container (`tools/linux-tree --rdev --nsproc`) | J0, J3 |

## px49: the small gaps (pause, rt_sigsuspend, TIOCSTI/TCFLSH/TCSBRK, sendfile and splice under TOSTOP, socket owners, faccessat2's flags, fallocate's modes, unlink of /dev)

No kernel's, libc's, shell's or terminal driver's source was read or
searched for (ruling #22). Every rule the kernel follows is a row Linux
answered on real root's guest (this lane's `gaps` probe, as root and as
1000:1000) or in a container (a user's `unlink` of `/dev` and `/proc`,
`tests/mpx3-tree`); where the prediction and the measurement parted, the
measurement decided and the note says so. Permissively licensed kernels:
none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `pause(2)`, `sigsuspend(2)`, `signal(7)`, `ioctl_tty(2)` (TIOCSTI, TCFLSH, TCSBRK), `termios(3)` (`tcflush`, `tcdrain`, `tcsendbreak`, TOSTOP), `sendfile(2)`, `splice(2)`, `fallocate(2)`, `access(2)` (`faccessat2`), `unlink(2)`, `stat(2)`, `socket(7)`, `eventfd(2)`, `epoll_create(2)`, `accept(2)`, `setfsuid(2)`, `credentials(7)` | man-pages 6.x, the author's own knowledge | GPL-compatible documentation | the rules, as documentation | `kernel/user`, `kernel/sched`, `kernel/signal`, `kernel/console`, `kernel/files`, `kernel/tree` |
| POSIX.1-2024: XSH `pause`, `sigsuspend`, `tcflush`, `tcdrain`, `tcsendbreak`, `faccessat`, `unlink`; XBD 11.1.4 (terminal access control) | 2024 | The Open Group | read (the author's own knowledge of it) | the same |
| uapi values: TCSBRK 0x5409, TCFLSH 0x540b, TIOCSTI 0x5412, TCIFLUSH 0, TCOFLUSH 1, TCIOFLUSH 2; FALLOC_FL_KEEP_SIZE 1, PUNCH_HOLE 2, COLLAPSE_RANGE 8, ZERO_RANGE 0x10, INSERT_RANGE 0x20, UNSHARE_RANGE 0x40; AT_SYMLINK_NOFOLLOW 0x100, AT_EMPTY_PATH 0x1000; `pause` 34 | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box: the probe, built against glibc 2.39's headers in `px13-ubuntu`, asked the same numbers of Linux and PAX | the constants |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px49/vmjob.c` as pid 1 — px48's with the loopback up and `/sys` mounted — the program on a fresh pseudo-terminal as its session leader; the initramfs the suite's own archive; `dev.tty.legacy_tiocsti` 0) | — | GPL-2.0 (a program we run) | run, never read: `gaps` as root and as 1000:1000, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/gaps*.tty` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker (`python:3.12-slim` by digest) | — | — | run: `gaps` as 1000:1000 (`tools/linux-tree --owners --rdev --nsproc`); `tree` as root and as 1000:1000 (`tests/mpx3-tree`); boreutils' `cat f >> f` (`notes/px49/cat-dark-linux.txt`) | J0, J3; mpx3-tree's T1; the record of `cat`'s refusal |
| boreutils `8f0bbb1` (bu25) and pelt `1102498` (sh17), built from their own trees by `tools/mkboreutils` and `tools/mkpelt` | the org's own | the org's own | built and run, as before | the pins |

## px50: the descriptor table in /proc (`/proc/<pid>/fd`, `fdinfo`), rmdir and rename of /proc and /sys, nbprobe's race

No kernel's source was read or searched for, its procfs above all, nor
any libc's, shell's or terminal driver's (ruling #22). Every rule the
kernel follows is a row Linux answered on real root's guest (this lane's
`fdtab` probe, as root and as 1000:1000) or in a container (the same
probe as 1000:1000; boreutils' `cat` with its input its output, as root
and as `pax`); where the prediction and the measurement parted, the
measurement decided and the note says so. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `proc(5)`, `proc_pid_fd(5)`, `proc_pid_fdinfo(5)`, `readlink(2)`, `open(2)`, `stat(2)`, `statx(2)`, `getdents64(2)`, `ptrace(2)` (PTRACE_MODE_READ_FSCREDS), `prctl(2)` and `PR_SET_DUMPABLE(2const)`, `pipe(7)`, `socket(7)`, `unix(7)`, `eventfd(2)`, `epoll_create(2)`, `rmdir(2)`, `rename(2)`, `tcp(7)` (SIOCOUTQ, SIOCINQ), `poll(2)`, `send(2)` | man-pages 6.19 (kasumi) | GPL-compatible documentation | read | `kernel/files`, `kernel/procfs`, `kernel/cred`, `kernel/user`; `notes/px50/nbrace.c` |
| uapi values: O_LARGEFILE 0100000, O_DIRECTORY 0200000, O_NOFOLLOW 0400000, O_CLOEXEC 02000000; PR_SET_DUMPABLE 4; SIOCINQ, SIOCOUTQ (`linux/sockios.h`) | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box: fdinfo's `flags` line read on Linux | the constants |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px50/vmjob.c` as pid 1 — px49's with `/` made 0755 — the program on a fresh pseudo-terminal as its session leader; the initramfs the suite's own archive) | — | GPL-2.0 (a program we run) | run, never read: `fdtab` as root and as 1000:1000, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/fds*.tty` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: `fdtab` as 1000:1000 (`tools/linux-tree --owners --rdev --nsproc --sys`); boreutils' `cat` in the shell-inout sessions (`tests/mpx3-tree`); `notes/px50/nbrace` over the container's loopback under `taskset -c 0-3` | J0, J3; mpx3-tree's T1; pax#79's evidence |
| boreutils `8f0bbb1` (bu25): `src/bore/inout.lu` (the org's own source: which `/proc` lines `cat` reads) and `tests/inout/cases.toml` (its shapes) | the org's own | the org's own | read, as the org's own code | the witness |

## px51: the pins at 0.2.32 (wolf, lupin, pelt's job control, boreutils' kill and timeout)

No kernel's source was read or searched for, nor any libc's, shell's,
terminal driver's, `kill`'s or `timeout`'s (ruling #22). No kernel code
changed: the lane moves pins and measures. Every session is the org's
own binaries typed at PAX's console and at real Linux under QEMU (and,
for `pax`'s rows, in a container); where a session raced on the Linux
side it was reshaped, never loosened (notes/px51-the-pins-0232.md).
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf 0.2.32 (`v0.2.32` at `72de141f`, release 416327027) and lupin 0.1.54 (`v0.1.54` at `0e536e8`, release 415937354), the linux x86-64 archives `4c37f9c5…` and `175df238…`; wolf-std `d37c911` | the org's own | the org's own | fetched by digest, read twice (the release API, then `sha256sum` of the download on kasumi) | `kernel/wolf.pin`, `user/su/wolf-toolchain.toml` |
| pelt `2676879` (sh18): `notes/sh18-job-control.md`, `tests/session/c_jc_*.keys` | the org's own | the org's own | read, as the org's own code and tests; the keys rewritten in `tools/qemu-halt`'s notation (`user/console/pjobs/`), five as named variants | the pjobs sessions |
| boreutils `43ee185` (bu27): `notes/bu27-the-groups.md`, `notes/bu27/ev/straces.log` and its strace transcripts (kasumi) | the org's own | the org's own | read, as recorded runs of the org's own binaries | which calls `kill` and `timeout` make; the groups session |
| man-pages `kill(1)`, `kill(2)`, `timeout(1)`, `setpgid(2)`, `socketpair(2)`, `unix(7)`, `vfork(2)`, `clone(2)`, `proc_pid_stat(5)`, `proc_pid_status(5)`; POSIX.1-2024 XCU 2.11, `kill`, `jobs`, `fg`, `bg`, `wait` | man-pages 6.19 (kasumi); POSIX.1-2024 | GPL-compatible documentation; IEEE/The Open Group | read | what each row should answer |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px50/vmjob.c` as pid 1, the shell on a fresh pseudo-terminal as its session leader; the suite's own pjobs archive) | — | GPL-2.0 (a program we run) | run, never read: each of the 26 pjobs sessions and the groups session as root and as 1000:1000, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/pjobs-*`, `groups*` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: the user sessions (`tools/linux-tree --owners --rdev --nsproc`) | J0, J3 |

## px52: the small fixes (EFD_SEMAPHORE, /dev/std* as links, a later image's red in CI, the silent UEFI boot)

No kernel's source was read or searched for, Linux's above all, nor any
libc's, shell's, container runtime's, init system's, device manager's or
QEMU's (ruling #22). Every rule the kernel follows is a row Linux
answered: `evprobe` in a rootless container on kasumi's 7.2.8 and on CI's
runner (`tests/mpx4-ready`'s live Linux side); `fdtab` on real root's
guest and in a container (`tests/mpx5-jobs` J8); the shell-inout
sessions in a container (`tests/mpx3-tree`). Where the prediction and
the measurement parted, the measurement decided and the note says so.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `eventfd(2)`, `read(2)`, `poll(2)`, `epoll(7)`, `proc_pid_fdinfo(5)`, `proc_pid_fd(5)`, `symlink(7)`, `path_resolution(7)`, `readlink(2)`, `lstat(2)`, `statx(2)`, `open(2)`, `readdir(3)`, `ip(7)` (`ip_local_port_range`), `udp(7)`, `unshare(1)` | man-pages 6.x | GPL-compatible documentation | the author's own knowledge (no page opened in this lane); no row rests on them alone: each is measured | `kernel/event`, `kernel/ready`, `kernel/files`, `kernel/procfs`; the port pickers; the loop's namespace |
| uapi `linux/eventfd.h`: EFD_SEMAPHORE 1 (EFD_CLOEXEC and EFD_NONBLOCK are O_CLOEXEC and O_NONBLOCK) | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box (F_GETFL and fdinfo's `flags` show no bit for it) | the flag |
| black-box Linux 7.2.8-1-cachyos: `user/net/evprobe.c` (static, built in `px13-ubuntu`) in a rootless podman container on kasumi, as root and as 1000:1000, twice each, one digest | — | (a program we run) | run | §B (pax#82) |
| black-box Linux 7.2.8-1-cachyos under QEMU 11.1.1 (kasumi's own kernel image `f4c00d5d…`, `notes/px52/vmjob.c` as pid 1: px50's, with what devtmpfs has at `/dev/fd`, `stdin`, `stdout`, `stderr` printed and then the four links made; the suite's own fds archive) | — | GPL-2.0 (a program we run) | run, never read: `fdtab` as root and as 1000:1000, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/fds*.tty` |
| kasumi's own `/dev` (CachyOS, systemd's boot) and a rootless podman container's (`px13-ubuntu`): `ls -l`, `stat -c`, `readlink` of `/dev/stdin`, `stdout`, `stderr`, `fd` | — | (programs we run) | read, black-box | which links a Linux system has (§C) |
| QEMU's documentation of `-netdev user` (`hostfwd`); QEMU 8.2.2's own line in CI's artifact 12120719249 (push run 39086412018) | — | GPL-2.0 (a program we run) | read; black-box | §D (pax#86) |
| GitHub Actions' `workflow_dispatch` inputs (documentation) | — | — | the author's own knowledge | ci.yml's `jobs_boots` (pax#85) |

## px53: the pins at 0.2.33 (wolf, boreutils' retired refusals, pelt's leak and `cd`; the new calls)

No kernel's source was read or searched for, Linux's above all, nor any
libc's, shell's, `kill`'s or `timeout`'s, nor `systemd-coredump`'s
(ruling #22). No kernel code changed: the lane moves pins and measures.
Every row is the org's own binaries at PAX's console and at real Linux
under QEMU (and, for `pax`'s rows, in a container); what a host's
`core_pattern` decides is named as the host's, never loosened into the
comparison (notes/px53-the-pins-0233.md). Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf 0.2.33 (`v0.2.33` at `85dab5d7`, release 417610226) and lupin 0.1.54 (`v0.1.54` at `0e536e8`, release 415937354), the linux x86-64 archives `4f955e8d…` and `175df238…`; wolf-std `cceda63` | the org's own | the org's own | fetched by digest, read twice (the release API, then `sha256sum` of the download on kasumi) | `kernel/wolf.pin`, `user/su/wolf-toolchain.toml`, `user/sigwolf/wolf-toolchain.toml` |
| wolf-lang `v0.2.33`: `CHANGELOG.md`, spec `11-os.md` (`[os.signal.disp.one]`, `[os.signal.exit]`, `[os.proc.status]`, `[os.proc.poll]`, `[os.signal.text]`, `[os.signal.gaps.note]`), `crates/wolf_rt/src/task/stack.rs` (the stack guard: a SENT SEGV by `si_code` ≤ 0), s246's fixtures `crates/wolf_driver/tests/fixtures/signal_gaps/` | the org's own | the org's own | read, as the org's own code and specification | what the five calls ask of a kernel; `user/sigwolf/sigwolf.lu`'s modes (s246's `exit_by.lu`, `group_fault.lu`, `core.lu` in the probe's own shape) |
| boreutils `cc64f68` (bu28): `notes/bu28-the-retired-refusals.md`, `notes/bu28/ev/static-digests.txt`, `notes/bu28/ev/straces.log` | the org's own | the org's own | read, as recorded runs of the org's own binaries | which calls `timeout` and `kill` now make; the groups session's rows; the digests held |
| pelt `be1a75d` (sh19, tl28): `notes/sh19-the-leak-and-the-ci.md` | the org's own | the org's own | read | the static digest held; which sessions `cd`'s join could move (none) |
| man-pages `signal(7)`, `sigaction(2)`, `kill(2)`, `tgkill(2)`, `sigprocmask(2)`, `wait4(2)`, `core(5)`, `getrlimit(2)`, `proc_pid_stat(5)`, `proc_pid_status(5)`, `timeout(1)`, `kill(1)` | man-pages 6.19 (kasumi) | GPL-compatible documentation | read | what each row should answer; `core(5)`: a pattern that pipes is given a core whatever `RLIMIT_CORE` says |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px50/vmjob.c` as pid 1, the shell or the probe on a fresh pseudo-terminal as its session leader; the suite's own pjobs and sigs archives) | — | GPL-2.0 (a program we run) | run, never read: the 26 pjobs sessions (the same bytes as px51's), groups with bu28's rows, sigs, each as root and as 1000:1000, recorded twice, the same bytes; and `cat /proc/self/limits` and `core_pattern` typed there (`RLIMIT_CORE` soft 0, hard unlimited; `core`) | `tests/mpx5-jobs.d/linux/groups*`, `sigs*`, `notes/px53/linux-limits.txt` |
| rootless podman on kasumi (`px13-ubuntu`, `--ulimit core=0:0`), CI's Docker | — | — | run: the user sessions (`tools/linux-tree`); the host's `systemd-coredump` lists their ends with no core file stored | J0, J3; `notes/px53/kasumi-corestore.txt` |
## px55: the small fixes, two (/dev/fd, the port pickers, mpx4-ready's ways, the core limit, /proc/self/limits and core_pattern)

No kernel's source was read or searched for, Linux's above all, nor any
libc's, shell's, container runtime's, init system's or QEMU's (ruling
#22). Every rule the kernel follows is a row Linux answered: `fdtab`'s
`/dev/fd` rows on real root's guest and in a container (`tests/mpx5-jobs`
J8, J3); the tree probe's `proc:` section in a container
(`tests/mpx3-tree` T1) and on real root's guest (Linux's boot values:
`notes/px55/`). Where the prediction and the measurement parted, the
measurement decided and the note says so. Permissively licensed kernels:
none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `proc(5)` (`/proc/pid/limits`, `/proc/sys/kernel/core_pattern`), `proc_pid_fd(5)`, `core(5)`, `getrlimit(2)`/`prlimit(2)`, `symlink(7)`, `path_resolution(7)`, `readlink(2)`, `lstat(2)`, `open(2)`, `getdents64(2)`, `ip(7)` (`ip_local_port_range`), `bind(2)` | man-pages 6.x | GPL-compatible documentation | the author's own knowledge (no page opened in this lane); no row rests on them alone: each is measured | `kernel/files`, `kernel/procfs`, `kernel/user`; the port pickers |
| uapi `asm-generic/resource.h`: the sixteen `RLIMIT_*` numbers (`RLIMIT_STACK` 3, `RLIMIT_CORE` 4, `RLIMIT_NOFILE` 7, `RLIM_NLIMITS` 16) and `RLIM_INFINITY` | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box (the limits file's rows in that order, each `getrlimit`'s) | `procfs.rlimit` |
| black-box Linux 7.2.8-1-cachyos under QEMU 11.1.1 (kasumi's own kernel image `f4c00d5d…`, `notes/px52/vmjob.c` as pid 1: devtmpfs, then `/dev/fd` and the three `/dev/std*` made; the suite's own archives) | — | GPL-2.0 (a program we run) | run, never read: `fdtab` as root and as 1000:1000, recorded twice, the same bytes; the tree probe as root and as 1000:1000 for its `proc:` section | `tests/mpx5-jobs.d/linux/fds*.tty`; `notes/px55/` (the boot's limits and core pattern) |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: `fdtab` as a user (`tools/linux-tree --rdev --nsproc --sys`), the tree probe as root and a user, the port pickers' loop (`--network none`) | J0, J3; mpx3-tree T1; #89's loop |
| GitHub Actions' `workflow_dispatch` inputs (documentation) | — | — | the author's own knowledge | ci.yml's `ways` (pax#91) |

## px56: exec from the tree, and `#!` (pax#95, #96)

No kernel's source was read or searched for, Linux's above all, nor any
libc's, shell's, container runtime's, init system's or QEMU's (ruling
#22). Every rule `execve` and `execveat` follow is a row Linux answered:
`user/elf/execs.c` on real root's guest and in a container, as root and
as 1000:1000 (`tests/mpx5-jobs`' execs image, J12, J3), and the typed
pelt session (`user/console/execs.keys`, xsh, xsh-user). Where the
prediction and the measurement parted (the name `execveat(fd, "",
AT_EMPTY_PATH)` gives a program; an empty interpreter in a short file
with no newline; a NUL where a `#!` argument starts), the measurement
decided and the note says so. Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `execve(2)` (its "Interpreter scripts" paragraph and NOTES: the interpreter, one optional argument with its inner blanks, the script's path appended, argv[0] not passed on, four recursions; ELOOP, ETXTBSY, ENOEXEC, EACCES), `execveat(2)` (AT_EMPTY_PATH, AT_SYMLINK_NOFOLLOW, `/dev/fd/N/P`, the close-on-exec descriptor's ENOENT), `fexecve(3)`, `proc(5)` (`/proc/pid/exe`, `comm`), `prctl(2)` (PR_GET_NAME), `getauxval(3)` (AT_EXECFN), `path_resolution(7)`, `open(2)` and `truncate(2)` (ETXTBSY) | man-pages 6.x | GPL-compatible documentation | read | what each row should answer, the prediction |
| POSIX.1-2024 XCU 2.9.1.4 (a script with no `#!` is the shell's), XSH `exec` | 2024 | the standard | read | ENOEXEC's place: the shell runs such a file itself |
| uapi `linux/fcntl.h` (AT_FDCWD, AT_SYMLINK_NOFOLLOW 0x100, AT_EMPTY_PATH 0x1000), `asm-generic/errno-base.h` (ETXTBSY 26), the syscall table (execveat 322) | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box | the numbers |
| pelt `be1a75d`: `src/sh/exec.lu` (`is_script`, the `-125` fallback to `os_exe()`) | the org's own | the org's own | read | why the maintainer's `./Script/greet.sh` needs ENOEXEC; the session's rows |
| black-box Linux 7.2.8-1-cachyos under QEMU 11.1.1 (kasumi's own kernel image `f4c00d5d…`, `notes/px52/vmjob.c` as pid 1, unchanged; the suite's own execs archive) | — | GPL-2.0 (a program we run) | run, never read: the probe as root and as 1000:1000 and the typed session as both, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/execs*.tty`, `xsh*.tty`; `notes/px56/kasumi-recordings-twice.out` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: the user's probe and session (`tools/linux-tree --rdev --nsproc --owners`) | J0, J3 |
| PAX trunk `241b322`'s loader (the archive's contiguous read) | the project's own | — | run: the speed of 780 fork–exec–wait rounds against the tree's | `notes/px56/kasumi-speed.txt`: the fast case not kept |

## px54: lope on PAX (ruling #91 R4; the pelt hook)

No kernel's source was read or searched for, Linux's above all, nor any
libc's or shell's, nor any jumper's or matcher's (nucleo, fzf, skim,
zoxide, autojump, z, fasd; ruling #91 R3). No kernel code changed: the
lane adds a program, a start-up file and a suite, and measures. Every
row is the org's own binaries at PAX's console and in a Linux container
(notes/px54-lope-on-pax.md). Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| lope `5ac37df` (lp00; the maintainer's, private): `src/cmd/init.lu`, `src/db/paths.lu`, `src/db/store.lu`, `shell/pelt/*.sh`, `shell/posix/menu.sh`, `tools/build`, `tools/mkstatic`, `wolf-toolchain.toml`, `notes/lp00-the-port.md` | the org's own | GPL-3.0 + the wolf Training Data Permission | read and cited, as the maintainer's code; built, never copied into pax | `tools/mklope`, `user/lope.pin`, the hook's shape, where the store is, the session's rows |
| pelt `90d7c64` (sh21): `src/sh/interact.lu`'s `run_env_file` (`$ENV`), `notes/sh21-the-hook.md` | the org's own | the org's own | read | how the console shell runs `/etc/shrc`; what the handler does |
| wolf 0.2.33 (`4f955e8d…`, lope's) and 0.2.32 (`4c37f9c5…`, pelt's), the linux x86-64 release archives; wolf-std `cceda63` and `d37c911` | the org's own | the org's own | fetched by digest, the release API read twice | lope's and pelt's static builds |
| POSIX.1-2024 XCU 2.5.3 (`ENV`), 2.9.1 (command search), `cd` (`cd -` writes the new directory), `read`, `env` | 2024 | (a standard) | the author's own knowledge | the hook line and what each row should show |
| `strace(1)` 6.8 (as documentation and as a black box) in `localhost/px13-ubuntu` on kasumi | — | (a program we run) | run on lope's own runs, never read | lope's 23 calls (notes/px54/census/) |
| black-box Linux 7.2.8-1-cachyos: rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | (programs we run) | run: the typed session on a pseudo-terminal, root and 1000:1000 (`tools/linux-tree`) | L1's reference |
| lobo's `.github/actions/acquire-toolchain/action.yml` (the org's) | the org's own | the org's own | read | the org's way of reading a private sibling in CI (`WOLF_CI_TOKEN`, absence is failure) |

## px57: the pins at 0.2.34, aspen on PAX, and a lupin that runs there

No kernel's source was read or searched for, Linux's above all, nor any
libc's (glibc's, musl's), shell's or init system's, nor tree's (aspen's
rule 1, ruling #103), nor any interpreter's but lupin's own. No kernel
code changed: the lane moves pins, adds two programs, two probes and two
suites, and measures. Every row is the org's own binaries at PAX's
console against real Linux under QEMU or a Linux container
(notes/px57-the-pins-0234.md). Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf 0.2.34 (`v0.2.34` at `9da7bdcf`, release 419552903) and lupin 0.1.55 (`v0.1.55` at `e642f26`, release 418932753), the linux x86-64 archives `88a9dd3d…` and `1152abc0…`; wolf-std `3bacc5f` (sc69's merge) | the org's own | the org's own | fetched by digest, read twice (the release API, then `sha256sum` of the download on kasumi) | `kernel/wolf.pin`, `user/su`, `user/sigwolf`, `user/edwolf` |
| wolf-lang `v0.2.34`: `CHANGELOG.md`, spec `11-os.md` (`[os.proc.fork]`, `[os.signal.wait.fds]`, `[os.term.mode]`, `[os.term.restore]`, `[os.fs.open]`, `[os.fs.sync]`, `[os.fs.realpath]`, `[os.clock.ns]`, `[os.proc.spawn]`, `[os.proc.fds]`, `[os.host.sigs]`); wolf-lang#847's branch `s253`, its spec's `[os.uname]`, `[os.proc.core]`, `[os.proc.adopt]` | the org's own | the org's own | read, as the org's own specification | `user/edwolf/edwolf.lu`'s rows; `user/elf/hostq.c`'s (pax#107) |
| aspen `103ba46` (ap00): `tools/mkaspen`, `tools/build`, `wolf-toolchain.toml`, `docs/MAP.md`, `notes/ap00-the-first-light.md`; built from its tree, never copied into pax | the org's own | GPL-3.0-or-later | read as the maintainer's code and records (its `src/` not read) | `tools/mkaspen`, `user/aspen.pin`; the digest held (ap00's) |
| wolf-interp `v0.1.55` / `fcf2fd0`: `Cargo.toml`, `Cargo.lock`, `build.rs` (D57's stamp), `rust-toolchain.toml`, `.github/workflows/release.yml`, `src/main.rs`'s commands, `src/eval/builtin.rs`'s `env_get` (the machine's own overlay), `docs/manual/01-running-programs.md`, its corpus (`vendor/upstream/corpus`) | the org's own | GPL-3.0-or-later | read, as lupin's own code (the one interpreter whose source the lane reads); built at the tag | `tools/mklupin`, `user/lupin.pin`, `user/lupin/*.lu`, the census's programs |
| Rust 1.97.1 and its `x86_64-unknown-linux-musl` target (rustup's prebuilt std with its self-contained musl CRT and libc), rustup-init `5be191e8…` | rust-lang's releases | MIT / Apache-2.0 (and musl's MIT, linked) | run: installed inside a throwaway image (notes/px57/rust/Containerfile) and on CI's runner; nothing of musl read | the static lupin |
| man-pages `fork(2)`, `fsync(2)`, `realpath(3)`, `open(2)` (O_EXCL), `termios(3)`, `poll(2)`, `prctl(2)` (PR_SET_DUMPABLE), `getrlimit(2)` (prlimit64), `fcntl(2)` (F_GETFD, F_SETFD), `uname(2)`, `proc(5)` (`/proc/self/fd`), `strace(1)` | man-pages 6.19 (kasumi) | GPL-compatible documentation | read | what each row should answer |
| `strace(1)` 6.8 in `localhost/px13-ubuntu` on kasumi | — | (a program we run) | run on aspen's and lupin's own runs, never read | the census (notes/px57/census/) |
| black-box Linux 7.2.8-1-cachyos (kasumi's own kernel image `f4c00d5d…` under QEMU 11.1.1, `notes/px52/vmjob.c` as pid 1, unchanged; the suite's own eds archive) | — | GPL-2.0 (a program we run) | run, never read: edwolf and hostq as root and as 1000:1000, recorded twice, the same bytes | `tests/mpx5-jobs.d/linux/eds*.tty`, `hostq*.tty` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: the user's probe rows and the aspen and lupin sessions (`tools/linux-tree`) | J0, J3; A1; U1 |

## px58: yew on PAX, the census

No kernel's source was read or searched for, Linux's above all, nor any
libc's, terminal driver's or terminal emulator's, nor any editor's but
yew's and sagitta's (the maintainer's; Track 12's rule 1). One kernel
change, `kernel/console`'s cursor and editing keys, written from the
measurement below and the set-1 scancode table px13 used. Every row is
the org's own binaries at PAX's console and on a Linux pseudo-terminal
(notes/px58-yew-on-pax.md). Permissively licensed kernels: none
consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| yew `77c1083` (the maintainer's, public): `src/term/tty.lu`, `src/term/input.lu`, `src/term/render.lu`, `src/edit/driver.lu`, `src/edit/cmdline.lu`, `src/edit/message.lu`, `src/yew.lu`, `runtime/init.fl`, `tools/build`, `tools/goldens`, `tools/oracle`, `docs/MAP.md`, `wolf-toolchain.toml` | the org's own | GPL-3.0 + the wolf Training Data Permission | read and cited; built, never copied into pax; no line changed | `tools/mkyew`, `user/yew.pin`, the census's roles, the session's keys, the 4 s message |
| sagitta `9ace98c2` (the maintainer's C yew, the oracle): `tests/pty/registry.c`'s notepad cases; its PTY runner built by yew's `tools/oracle` | the maintainer's | GPL-3.0 | read; built and run | the census's first workload (64 of 64 green under strace) |
| wolf 0.2.33 `spec/11-os.md` (`[os.term.*]`, `[os.signal.wait.fd]`), 0.2.34's (`[os.editor.calls.note]`, `[os.term.restore]`, `[os.signal.wait.fds]`, `[os.fs.sync]`, `[os.fs.realpath]`), 0.2.33's `spec/08-package.md` (`[pkg.caps]`) | the org's own | the org's own | read | termwolf's calls; the 0.2.34 calls listed as coming |
| man-pages `termios(3)`, `ioctl_tty(2)`, `console_codes(4)`, `strace(1)`, `poll(2)`, `reboot(2)`; ECMA-48 (the control functions' names); POSIX.1-2024 XBD 11 | man-pages 6.x; 5th ed. | documentation | read | the rows' names, what each should answer |
| uapi `asm-generic/termbits.h`, `termbits-common.h` (the flag bits' values), `asm-generic/ioctls.h` (TCGETS 0x5401 … TIOCSWINSZ 0x5414), the syscall table (ioctl 16) | — | GPL-2.0 WITH Linux-syscall-note | the author's own knowledge, confirmed black-box (strace's decoding) | termwolf's bit names and requests |
| ncurses' terminfo database, `infocmp linux` on kasumi | — | (data) | read | the `linux` terminal's key strings, beside the measurement |
| `strace(1)` 6.8 in `localhost/px13-ubuntu` on kasumi | — | (a program we run) | run on yew's goldens and the typed session, never read | §B, §C |
| black-box Linux 7.2.8-1-cachyos under QEMU 11.1.1 (kasumi's own kernel image `f4c00d5d…`, a VGA display, the PS/2 keyboard; `notes/px58/vtkeys.c` as pid 1) | — | GPL-2.0 (a program we run) | run, never read: the VT's keys, window and answers, twice, the same rows | §E, `kernel/console`'s keys |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: the probe and the session on a pty (`tools/linux-tree`) | Y1, Y4's reference |

## px59: the console for an editor

No kernel's source was read or searched for, Linux's above all, nor any
libc's, terminal driver's or terminal emulator's, nor any editor's but
yew's and pelt's (the maintainer's, read for what they write and ask).
`kernel/screen`, `kernel/console` and `tools/screen-ref` were written
from console_codes(4), ECMA-48 and the measurements below; the VT was a
black box: bytes sent, `/dev/vcsa1` and the input read back.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `console_codes(4)`, `vcs(4)`, `console_ioctl(4)` (VT_GETSTATE, VT_ACTIVATE), `termios(3)`, `poll(2)`; ECMA-48 (the control functions' names and syntax) | man-pages 6.x; 5th ed. | documentation | read | the classes' names, what to measure, the probes' calls |
| black-box Linux 7.2.8-1-cachyos under QEMU 11.1.1 (kasumi's own kernel image `f4c00d5d…`, its VGA display and PS/2 keyboard; `notes/px59/vtprobe.c` and `vtprobe2.c` as pid 1, built static in `px13-ubuntu`) | — | GPL-2.0 (a program we run) | run, never read: each case's cells and cursor, the answers, the keys with their modifiers, each probe twice, the same rows | `notes/px59/vt.rows`, `vt2.rows`; every class of `kernel/screen`, the keys of `kernel/console`, `tests/mpx5-screen.d/vtcheck.py` |
| yew `77c1083` (the maintainer's): `src/term/tty.lu` (the probe string, DA1 as its fence, the alternate screen's ESC 7 / ESC 8), `runtime/init.fl` (C-z) | the org's own | GPL-3.0 + the wolf Training Data Permission | read and cited, never changed | what yew asks and how it suspends |
| pelt `90d7c64` (the maintainer's): `src/sh/edit.lu` (`ed_query`: one cursor report before each prompt, 300 ms, never asked again unanswered; the editor's moves) | the org's own | GPL-3.0 + the wolf Training Data Permission | read and cited | R-px59-4, S3 |
| Limine 12.9.1's configuration (`resolution:`) | by digest (`boot/limine.pin`) | BSD-2-Clause | run | `boot/limine-vt.conf` |
| rootless podman on kasumi (`px13-ubuntu`), CI's Docker | — | — | run: the keyboard session on a 50 by 160 pseudo-terminal (`tools/linux-tty --winsize`) | Y6, Y7's reference |


## px60: the dev compiler

No kernel or libc source was read. Wolf's own v0.2.34 source was read
and patched in a separate worktree; the attached patch is the only
compiler source change used by the dev recipe. No upstream trunk was
changed. The kernel is unchanged in this lane.

| source | how used |
|---|---|
| wolf-lang v0.2.34, `9da7bdcf`; driver, runtime, checked machine and backend manifests | owned source: derive the command/link boundaries, prototype the musl portability fixes |
| wolf-std `e036bec318ad81ecd5a025612bc2c2adb17527f3` | owned source: stage the compiler's STD-PIN and run a real `std.str` witness |
| man7 `newlocale(3)`, `pthread_join(3)`, `mremap(2)` | API documentation: a null-base, zero-mask locale uses POSIX/C defaults; joinable thread ownership; the measured allocator resize and its scope boundary |
| Rust 1.97.1 musl target and Rust 1.99.1 musl-host rust-lld | shipped binaries only: compiler/runtime build inputs and alternative-linker ELF inspection |
| Alpine 3.20 musl-dev, lld-dev, LLVM 17 packages | shipped binaries and package inventories only: static libc/CRT link feasibility and the packaged linker's dynamic dependencies |
| LLVM 17.0.6 release source archive | authorized throwaway lld-only build using clang, libc++ and LLVM libunwind; never a source for PAX kernel code |
| strace 6.8, Linux in a container, PAX under QEMU TCG | black-box runs: commands, syscall union, Linux/PAX transcripts and named linker walls |

## px62: mappings, FIFOs and locks (pax#127, #128, #108)

No Linux kernel source, no other kernel's, no musl's or glibc's source
was read. Every rule is a man page's or POSIX's, a number is a uapi
header's or the syscall table's, and every answer the kernel gives was
measured black-box on Linux with the two probes before the kernel was
written (kasumi's 7.2.8 in a `px13-ubuntu` container, then CI's
runner kernel through `tools/linux-tree`). Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `mmap(2)` (munmap and its ENOMEM split), `mremap(2)`, `msync(2)`, `mprotect(2)`, `madvise(2)`, `fork(2)`, `execve(2)`, `truncate(2)`, `flock(2)`, `fifo(7)`, `pipe(7)`, `mknod(2)`, `mkfifo(3)`, `open(2)`, `sigaction(2)` (si_code), `tmpfs(5)` | man-pages 6.x | documentation | read | what each call does and answers; what the probes ask |
| POSIX.1-2024: `mmap()`, `msync()`, `munmap()`, `mkfifo()`, `open()` (FIFOs) | 2024 edition | documentation | read | what is specified and what is left to the system (a private page's view of a later write; O_RDWR of a FIFO) |
| uapi `linux/mman.h` (MREMAP_MAYMOVE, MREMAP_FIXED, MREMAP_DONTUNMAP, MAP_SHARED_VALIDATE), `asm-generic/mman-common.h` (MS_ASYNC, MS_INVALIDATE, MS_SYNC, MAP_SYNC), `asm-generic/fcntl.h` (LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN), `linux/stat.h` (S_IFIFO, S_IFSOCK, S_IFBLK), `asm-generic/siginfo.h` (BUS_ADRERR, SEGV_ACCERR), `asm-generic/errno.h` (ENOLCK, EOVERFLOW, EOPNOTSUPP); `syscall_64.tbl` (25 mremap, 26 msync, 73 flock, 133 mknod, 259 mknodat) | the refs clone (`wolf/refs/repos/linux`, sparse to the allowed paths) | GPL-2.0 WITH Linux-syscall-note | read, numbers only | the constants in kernel/vm, kernel/files, kernel/signal, kernel/user |
| Intel SDM vol. 3A §4.5 (table 4-20: a 4 KiB PTE's bits 11:9 ignored), AMD64 APM vol. 2 §5.4.1 (AVL) | current editions | documentation | read | kernel/paging's BORROWED and COW bits |
| black-box Linux: `user/elf/maps.c` and `user/elf/fifos.c` as pid 1, root and 1000:1000, in a container whose root is a tmpfs (kasumi 7.2.8-1-cachyos, podman; CI's runner kernel, Docker) | — | GPL-2.0 (a program we run) | run, never read | every expected line of `tests/mpx3-maps`; the decisions measured, not guessed: a failed LOCK_NB conversion leaves no lock, a truncation unmaps copied private pages too (SIGBUS), a waiting FIFO open counts as its end, mmap of a pipe, a directory and /dev/null -ENODEV |
| pelt `57ffef9` (the maintainer's): `user/console/fork/diff/builtin/c_s_dot_special_file.sh` (pax's copy of pelt's fixture) | the org's own | GPL-3.0 + the wolf Training Data Permission | read and run | the corpus row px61 left at 21/22 |
| wolf-lang `3c7ac0e6` (the maintainer's): `crates/wolf_driver/tests/fixtures/fs_gaps/lock_rows.lu`, `fifo_rows.lu` (s254) | the org's own | GPL-3.0 + the wolf Training Data Permission | read and cited, never changed | the system calls `fifos.c`'s s254 rows make |

## px63: the disk (virtio-blk, the block layer, ext2, the mount table, reboot)

No Linux kernel source, no other kernel's, no musl's, glibc's, QEMU's or
e2fsprogs' source, and no file-system driver from anywhere was read.
The on-disk layout is the kernel's own documentation of it (its
`Documentation/` tree, which the refs clone keeps); every number is a
specification's, a uapi header's or the syscall table's; e2fsprogs and
Linux were run as black boxes (the image made by one, checked by
another, read and written by Linux on QEMU), never read. Permissively
licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| Linux `Documentation/filesystems/ext2.rst` (the layout, the superblock's fields, block groups, the bitmaps, inodes and the 12 direct, single, double and triple indirect blocks, directories, fast and slow symbolic links, the revisions and the feature sets) and `Documentation/filesystems/ext4/` (`super.rst`, `group_descr.rst`, `blockgroup.rst`, `bitmaps.rst`, `inode_table.rst`, `inodes.rst` (`i_extra_isize`, the extra time words' epoch bits and nanoseconds, the high 16 bits of the owner), `blockmap.rst`, `directory.rst` (linear directories, `ext4_dir_entry_2`, the file-type byte, htree's INDEX_FL), `special_inodes.rst`, `dynamic.rst`, `globals.rst`) | the refs clone (`wolf/refs/repos/linux`, sparse to the allowed paths) | GPL-2.0 (documentation) | read | `kernel/ext2`: every structure, field offset and rule it keeps |
| OASIS *Virtual I/O Device (VIRTIO)* §5.2 (the block device: its device ids, feature bits VIRTIO_BLK_F_RO, F_BLK_SIZE, F_SEG_MAX, F_FLUSH, `virtio_blk_config`, the request header, types IN, OUT, FLUSH and GET_ID, the status byte), with §2 and §4.1 as px20 read them | 1.2 | OASIS's (a specification) | the author's own knowledge of it, held black-box (QEMU's device answers every request: a wrong layout returns an error status or nothing) | `kernel/vblk`, `kernel/virtio`'s 32- and 64-bit configuration reads (§4.1.4.3's config_generation) |
| man-pages `fstab(5)`, `mount(8)` (the option names: defaults, ro, rw, sync, async, nofail, relatime, nosuid, nodev, noexec), `statfs(2)`, `fsync(2)`, `sync(2)` and `syncfs(2)`, `reboot(2)`, `msync(2)`, `statvfs(3)`, `mke2fs(8)`, `e2fsck(8)`, `debugfs(8)` (`write`, `mkdir`, `symlink`, `ln`, `sif`, `ls -p`, `stat`, `dump`, `cat`) | man-pages 6.x, e2fsprogs 1.47.0's pages | documentation | read | `kernel/fstab`'s table and options; the calls' answers; how the images are made and checked (`tools/mkdisk`, `tools/e2tree`) |
| uapi `linux/magic.h` (EXT2_SUPER_MAGIC, TMPFS_MAGIC, PROC_SUPER_MAGIC, SYSFS_MAGIC), `asm-generic/statfs.h` (`struct statfs`'s fields), `linux/reboot.h` (the magic numbers, LINUX_REBOOT_CMD_*), `syscall_64.tbl` (74, 75, 137, 138, 162, 169, 306) | the refs clone | GPL-2.0 WITH Linux-syscall-note | read, numbers only | `kernel/files`' statfs, `kernel/user`'s reboot; f_flags' ST_RDONLY, ST_VALID and ST_RELATIME are statvfs(3)'s names for the bits Linux's statfs answered on the fixture (black-box, below) |
| Intel I/O Controller Hub 9 (ICH9) data sheet: the reset control register (I/O port 0xcf9: SYS_RST, RST_CPU, FULL_RST); the 8042 keyboard controller's pulse-reset command (0xfe to port 0x64) | — | Intel's (a data sheet); the 8042's command a de facto standard | the author's own knowledge; measured: QEMU's q35 resets on 0x02 then 0x06 at 0xcf9 under SeaBIOS and OVMF | `kernel/user`'s `reboot` |
| e2fsprogs: `mkfs.ext2`, `e2fsck -fn`, `debugfs` | 1.47.0-2.4~exp1ubuntu4.1 in `docker.io/library/ubuntu@sha256:534baea6…` (mke2fs `07cd24ce…`, e2fsck `c69c6315…`, debugfs `1e83118c…`: `tools/e2fs --version`) | GPL-2.0 (programs we run) | run, never read | the images (`tools/mkdisk`), the oracle that each written image is clean, the trees PAX and Linux leave (`tools/e2tree`); measured: debugfs keeps the low 32 bits of a time (the extra word set by hand), and writes the superblock's write time at its close (E2FSPROGS_FAKE_TIME for one disk's bytes) |
| black-box Linux: kasumi's 7.2.8-1-cachyos on QEMU (q35, TCG), the image as its virtio disk (`tools/linux-blk`), the same programs and sessions as PAX's | — | GPL-2.0 (a program we run) | run, never read: modules.builtin and modules.dep listed to load virtio_blk and ext4 (which mounts ext2) | every expected line of `tests/mpx6-ext2` (recorded in `tests/mpx6-ext2.d/linux/`); the decisions measured, not guessed: the disk's device numbers (254:0), a directory's atime moved by a read (relatime), statfs's f_blocks less the metadata (bsddf), the fsid's two words, new inodes' `i_extra_isize` of 32, the 512-byte block counts, a write session's tree |
| QEMU's documented options: `-drive file=…,if=none,id=…,format=raw[,readonly=on]`, `-device virtio-blk-pci,drive=…` | 8.2.2 (CI), 11.1.1 (kasumi) | GPL-2.0 (a program we run) | the author's own knowledge of the documentation; run | `tests/mpx6-blk`, `tests/mpx6-ext2`, the playground |

## px64: scent on PAX (/bin/grep, the wrappers, the archive's links)

No Linux kernel source, no other kernel's, no glibc's, musl's, shell's
or grep implementation's source was read: not GNU grep's, gnulib's,
busybox's, and not scent's own `src/` (scent's rule: nobody reads GNU
grep's source, and pax has no reason to read scent's). GNU grep 3.12
was built by scent's own tool from its signature-verified tarball and
run as a black box; nothing of its tree was opened, its build logs were
not printed. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| `cpio(5)`'s "new ASCII" format (a symbolic link's entry: mode 0120000 with its permission bits, the target as the entry's data, no NUL), with Linux's `Documentation/driver-api/early-userspace/buffer-format.rst` as px10 read it | man-pages / the kernel's documentation | documentation | the author's own knowledge of the documentation; checked by the suite's own archive reader (`tests/mpx5-scent` A0) and by the archive booting | `tools/mkinitramfs`' `/PATH->TARGET`, kernel/tree's adoption |
| man-pages `symlink(2)` (the target's length, at most PATH_MAX - 1 bytes), `symlink(7)` (a link's mode 0777, its bits unused), `execve(2)` (the `#!` line's one optional argument, its bytes as written) | man-pages 6.x | documentation | the author's own knowledge; measured (the session's link rows, the `#!` abort row, held to Linux) | the adoption's 1-4095 bytes; the abort row passed by a `#!` line |
| scent `b6f63a4` (the org's own, public): `README.md`, `wolf-toolchain.toml`, `scent-oracle.toml`, `tools/mkscent`, `tools/build`, `tools/lib-toolchain.sh`, `tools/lib-toml.sh`, `tools/fetch-toolchain`, `tools/fetch-oracle`, `tools/fetch-oracle.py`, `tools/oracle.py` (its harness, the head), `tools/pax-posture`, `tools/in-container`, `ci/oracle.Containerfile`, `wrappers/egrep`, `wrappers/fgrep`, `notes/ct02-the-default-syntax.txt`, `notes/ct02-evidence/px-scent-contract.txt`, `static-sums.txt`, `toolchain.txt` | the org's own | GPL-3.0-or-later + the wolf Training Data Permission | read (the build and test tooling, never `src/`), run (its pax-posture suite against pax's build) | `tools/mkscent`'s flags and checks; the wrappers installed byte for byte; the published differences and upstream rows the session witnesses; the Linux-side prerequisite |
| GNU grep 3.12 configured `--disable-perl-regexp`, built by scent's `tools/fetch-oracle` (tarball `2649b27c…` hashed twice, signature `155D3FC5…` verified) to the pinned binary `92b211f7…` in scent's oracle image (Ubuntu 24.04, glibc 2.39-0ubuntu8.9) | 3.12 | GPL-3.0-or-later (a program we run) | built and run, never read (no source file opened, no log printed) | the oracle of scent's full byte suite (`tools/pax-posture`), and of the session's 25 GNU rows (`notes/px64/gnu-rows.py`) |
| wolf 0.2.35, the release archive for x86_64-unknown-linux-gnu (`4cc4045b…`, read twice; its `wolf --version`, its bundled std `2386522e`, its `libwolf_rt.a`) | 0.2.35 | GPL-3.0 + the wolf Training Data Permission (the org's own) | run | building scent, as scent pins |
| Ubuntu 24.04 in the lane's own image (`docker.io/library/ubuntu@sha256:534baea6…`; libc6-dev 2.39-0ubuntu8.9, gcc 13.3.0, clang 18.1.3, binutils 2.42, QEMU 8.2.2, OVMF 2024.02, xorriso 1.5.6; `notes/px64/Containerfile`) | 24.04 | the packages' own (programs we run) | run, never read | every build and boot of the lane; scent's static link (the libc.a) |
| `strace(1)` 6.8 in the lane's image | — | (a program we run) | run on scent's own runs, never read | the census of scent's calls (`notes/px64/census.out`) |
| black-box Linux: the same binaries typed the same keys in a throwaway container (`tools/linux-tree`: kasumi's 7.2.8-1-cachyos under podman; CI's runner kernel under Docker) | — | GPL-2.0 (a program we run) | run, never read | `tests/mpx5-scent` A1 |

## px66: the partition table (GPT and MBR read, partitions as windows, a disk that boots)

No Linux kernel source (none of `block/partitions/`, `efi.c`, `msdos.c`,
nor any kernel's partition, boot or FAT code), and no source of
util-linux (sfdisk, libfdisk, blkid, lsblk), gptfdisk, dosfstools,
mtools, e2fsprogs or Limine was read. The layouts are the UEFI
specification's; Limine's installer and loader, the partitioners, the
FAT tools and Linux were run as black boxes. Limine's binary release
carries the installer's source (`limine.c`), which `tools/fetch-limine`
builds with the host's cc as before; it was not opened. Permissively
licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| UEFI Specification, chapter 5 "GUID Partition Table (GPT) Disk Layout" (§5.1; §5.2.1 the legacy MBR and its partition record, §5.2.2 OS types 0xEE and 0xEF, §5.2.3 the protective MBR, §5.3.1 the overview: LBA 1, the last LBA, the 16 KiB minimum array, the usable range, §5.3.2 the header and its validity tests and the backup's use, §5.3.3 the entry, table 5.7's type GUIDs, table 5.8's attributes) and Appendix A (a GUID's text: three little-endian fields, then eight bytes in order) | 2.10 (uefi.org/specs/UEFI/2.10, the HTML chapter, fetched 2026-10-23) | the UEFI Forum's (a specification) | read | `kernel/block` (every offset, check and order), `tools/mkgpt` (the writer), `kernel/boot_info`'s `struct limine_uuid` reading |
| Limine `USAGE.md` ("UEFI", "BIOS/MBR", "BIOS/GPT": a BIOS boot partition of at least 32 KiB, its number to `limine bios-install`; where `limine-bios.sys` and `limine.conf` may lie), `CONFIG.md` ("Location of the config file", the `boot()` resource), `FAQ.md` (the ESP as `/boot`) | v12.9.1 (the pinned release's tag, fetched from its repository) | BSD-2-Clause | read | `tools/mkdisk --gpt`'s layout, R-px66-2, R-px66-3 |
| Limine `PROTOCOL.md`: `struct limine_file` (`media_type`, `partition_index`, `mbr_disk_id`, `gpt_disk_uuid`, `gpt_part_uuid`, `part_uuid`; LIMINE_MEDIA_TYPE_*) and `struct limine_uuid` | limine-protocol `3a0526b700e356f0eac1b71a77697b3fd1c707a3` (as px00) | 0BSD | read | `kernel/boot_info`'s `module_media`, `module_partition`, `module_guid`; kmain_console's `boot:` line |
| Limine's installer, `limine bios-install IMAGE [N]` and `--help` | v12.9.1 (built by `tools/fetch-limine` from the release) | BSD-2-Clause (a program we run) | run, never read: measured, on a GPT image it refuses with no BIOS boot partition ("no BIOS boot partition specified or detected"), detects one by type when no number is given, and writes the MBR's boot code (bytes 1-422) and stage 2 from the partition's first sector, nothing else | `tools/mkdisk --gpt` (partition 3), R-px66-2 |
| man-pages `sfdisk(8)`, `sgdisk(8)` (`--dump`, `-v`), `mkfs.fat(8)` (`-F`, `-i`, `-n`, `-h`, `--offset`, `--invariant`, `--mbr`, `-S`), `fsck.fat(8)` (`-n`), `mcopy(1)` (`-m`, `-i IMAGE@@OFFSET`), `mmd(1)`, `mtools(1)`, `mtools(5)` (the drive's `offset`), `fstab(5)` (the spec field's `LABEL=`, `UUID=`, `PARTLABEL=`, `PARTUUID=`), `mount(8)`, `blkid(8)` (`-p -o export`, the tag names), `lsblk(8)` (`-b -o NAME,START,SIZE,PARTUUID`), `proc(5)` (`/proc/partitions`), `dumpe2fs(8)` (`-h`) | util-linux 2.39.3, gdisk 1.0.10, dosfstools 4.2, mtools 4.0.43 (the pages in user/disktools.pin's packages); man-pages 6.x | documentation | read | `tools/disktools`, `tools/mkdisk --gpt`, `tools/linux-part`, `kernel/fstab`'s spellings, `tests/mpx6-part`'s oracles |
| sfdisk, sgdisk, mkfs.fat, fsck.fat, mcopy, mmd, mdir (user/disktools.pin's Ubuntu 24.04 packages, by digest, in `docker.io/library/ubuntu@sha256:534baea6…`), blkid and lsblk (that image's util-linux) | as the row above | GPL-2.0 / GPL-3.0 (programs we run) | run, never read: measured, sgdisk reads only 128-byte entries, sfdisk reads 256-byte ones, sfdisk reads a protective MBR with no valid GPT as a DOS table of one type-ee entry, mtools honours SOURCE_DATE_EPOCH for its directory times (two runs give the same bytes) | the fixtures' and the boot disk's oracles, the ESP, the guest's blkid |
| black-box Linux: kasumi's 7.2.8-1-cachyos on QEMU (q35, TCG) with each image as its virtio disk (`tools/linux-part`), and mounting a not-clean ext2 (`tools/linux-blk`) | — | GPL-2.0 (a program we run) | run, never read: modules.builtin listed (virtio_blk) | every expected answer of `tests/mpx6-part` (recorded in `tests/mpx6-part.d/linux/`); measured, not guessed: `/proc/partitions`' layout and its size column (sectors / 2, rounded down), names by slot (vda64), 254:1-15 then 259:0 on in order, PARTUUIDs as blkid prints them (GPT lower case; MBR `ssssssss-nn`), a bad primary header reads as no table unless booted with `gpt` ("Primary GPT is invalid, using alternate GPT"), a bad backup is said ("Alternate GPT is invalid, using primary GPT"), entries of 256 bytes are never read, a 4096-byte-block device finds no table at LBA 1 of 512, lsblk's PARTUUID column is empty without udev, and a not-clean ext2 mounted read-write and unmounted stays not clean |
| QEMU's documented options: `-device virtio-blk-pci,drive=…,bootindex=0`, `logical_block_size=`, `physical_block_size=`, `-bios` | 8.2.2 (CI), 11.1.1 (kasumi), 11.1.2 (the maintainer's Mac) | GPL-2.0 (a program we run) | the author's own knowledge of the documentation; run | `tools/qemu-run --boot-disk`, the fourk row, the maintainer's lines |
| edk2's `edk2-x86_64-code.fd` as Homebrew's QEMU 11.1.2 ships it (sha256 `33090cc0…`), copied to kasumi for the playground's UEFI session | — | BSD-2-Clause-Patent (firmware we run) | run | `notes/px66/play/boot.sh` |
## px65: the pins at 0.2.35, and boreutils' new utilities

No Linux kernel source, no other kernel's, no glibc's, musl's, shell's or
coreutils' or gnulib's source was read; nothing of GNU coreutils was run
(the sessions run boreutils' binaries on both sides). The org's own
repositories were read as the maintainer's code and records; what each
gave is below. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf-lang `cf0c13d3` (`v0.2.35`, the org's own): `CHANGELOG.md`'s 0.2.35; `crates/wolf_driver/src/main.rs`' version identity (D57: `WOLF_RELEASE` and `WOLF_COMMIT`); `xtask/src/main.rs`' `version_stamp` and `release_stamp`; `rust-toolchain.toml`; `crates/wolf_rt/src/task/stack.rs` (the main thread's guard through `pthread_getattr_np`, `install_overflow_handler`, `overflow_handler`) | 0.2.35 | GPL-3.0 + the wolf Training Data Permission | read | the pin's facts; R-px65-2's stamp (`tools/mkwolf`); why sigwolf's fault-ignore row and every new utility's start read `/proc/self/maps` (R-px65-5) |
| wolf 0.2.35's linux x86-64 release archive (`4cc4045b…`, release 421613621; the API read twice, two downloads hashed twice each on kasumi) and its `libwolf_rt_none.a` (`nm -S`: the new `__wolf_rt_list_reserve`, 76 bytes) | 0.2.35 | the org's own | run | every kernel and wolf program built here; the kernels' 80 bytes |
| wolf-interp `v0.1.56` (`28547b4`, the org's own): `CHANGELOG.md`, `Cargo.toml`, `rust-toolchain.toml`, `.github/workflows/release.yml`'s musl row, `ci/musl-build.sh`, `ci/musl-check.sh`; the release's glibc and musl archives (`ad703550…`, `6303b47a…`, each downloaded and hashed twice; the musl binary `c0ac0888…` read twice) | 0.1.56 | GPL-3.0-or-later + the wolf Training Data Permission | read; run | `user/lupin.pin`, `tools/mklupin`'s release mode (R-px65-1); `tests/mkw`'s lupin |
| wolf-std `78b9d3c` (sc72, the org's own): `CHANGELOG.md`, the log since `2386522e` | sc72 | the org's own | read | `user/std.pin`, the three probes' std |
| boreutils `575dc7b` (the org's own): `README.md` (the readiness table, the building section), `notes/bu30-the-small-file-tools.md`, the log since `12de639`, the names of `src/*.lu` (not their text), `wolf-toolchain.toml` | bu30, bu31 | GPL-3.0-or-later + the wolf Training Data Permission | read | the fourteen new utilities, their refusals by name (bare `sync`, `sync -f`, `truncate -o`, FIFOs, `mkfifo -Z`, `shuf --random-source`) |
| lobo `49ed870` and `v0.1.5` (the org's own): `wolf-toolchain.toml` at both, the log since `v0.1.5`, `src/main.lu`'s master or one process (`master_main`, `serve_main`), `src/config/userconf.lu`'s `hands_drop`, `default_drops`, `drop_host`, `default_ids_host`, `src/config/table.lu`'s `user` directive text | trunk, 0.1.5 | the org's own | read | why lobo serves as a master and a hand in the container and as one process on PAX: the account files (R-px65-4) |
| pelt `70eec14`, lope `e6f623c`, aspen `3692cf5` (the org's own): their `wolf-toolchain.toml`s and logs since the old pins; pelt's `tests/diff/` fixtures compared byte for byte with `user/console/fork/`'s copies (the same at `70eec14`) | trunks | the org's own | read | the pins and what moved |
| the author's own knowledge of the man-pages project and POSIX.1-2024: `mkfifo(1)`, `link(1)`, `unlink(1)` and `(2)`, `truncate(1)`, `sync(1)`, `mktemp(1)`, `realpath(1)`, `tty(1)`, `base64(1)`, `base32(1)`, `comm(1)`, `join(1)`, `tsort(1)`, `shuf(1)` (their GNU diagnostics' shape), `proc(5)`'s `status` and `maps`, `pthread_getattr_np(3)`, `sigaction(2)`, `sigaltstack(2)`; RFC 4648 (base64 and base32) | — | documentation | the author's own knowledge; every row measured (the sessions on both sides, `tests/mpx5-bore.d/rows.py`, the encodings computed by Python's `base64`) | the sessions' keys and their witness rows |
| black-box Linux: the same binaries typed the same keys in a throwaway container (`tools/linux-tree`; kasumi's 7.2.8-1-cachyos under podman, CI's runner under Docker); `strace(1)` 6.8 over the fourteen utilities (`notes/px65/census.sh`) and over sigwolf's start; two static probes (`notes/px65/probes/`) on Linux and PAX; real root's guest (kasumi's own kernel image under QEMU, `notes/px48/linux-vm.sh`, px50's and px52's vmjob) for the recordings | — | GPL-2.0 (programs we run) | run, never read | `tests/mpx5-bore`; the census; the `~X:` finding; the recordings at the new pins |
| Ubuntu 24.04 in the lane's own image (`docker.io/library/ubuntu@sha256:534baea6…`, px64's packages and zstd for `tools/fetch-busybox`; `notes/px65/Containerfile`) and px57-rust (Rust 1.97.1 and the musl target, as px57 made it) | 24.04 | the packages' own (programs we run) | run, never read | every build and boot of the lane; the dev compiler's two builds |
| px66's playground recipe (`notes/px66/play/`: `assemble.sh`, `boot.sh`, `session.py`, the org's own) and edk2's `edk2-x86_64-code.fd` as Homebrew's QEMU 11.1.2 ships it on nomad-1 (sha256 `33090cc0…`, copied to kasumi and read twice) | px66 | the org's own; BSD-2-Clause-Patent (firmware we run) | read; run | `notes/px65/disk/`: the playground disk at the new pins, booted under SeaBIOS and with the code file as a read-only pflash |

## px67: root on the disk (`root=`, the system installed onto ext2, mount(2) and umount2(2), the end)

No Linux kernel source (none of `init/do_mounts*.c`, `fs/namespace.c`,
`fs/ext2`, `fs/ext4`, `block/partitions/`), no other kernel's mount,
boot or file-system code, and no source of any init system or mount
tool (systemd, sysvinit, util-linux's mount and umount, busybox), of
e2fsprogs, dosfstools or Limine was read. Linux, its ext4 driver
mounting ext2, the guest's own mounts, e2fsprogs and Limine were run as
black boxes. Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| man-pages `mount(2)` (the flags: MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_REMOUNT, MS_BIND, MS_MOVE, the propagation flags; the magic number in the top half; the errors), `umount2(2)` (MNT_FORCE, MNT_DETACH, MNT_EXPIRE, UMOUNT_NOFOLLOW; the errors), `mount(8)` (remount, `-o ro`), `fstab(5)` (a line for `/`, the options, `tmpfs`), `proc_pid_mounts(5)` and `proc_pid_mountinfo(5)` (the two tables' fields, the escapes of a space, a tab, a newline and a backslash), `bootparam(7)` (`root=` by name and by number, `rootfstype=`, `ro` and `rw`, `rw` the default), `statfs(2)`, `statvfs(3)` (ST_RDONLY, ST_RELATIME), `reboot(2)`, `pause(2)`, `kill(2)`, `signal(7)` | man-pages 6.x, kasumi's (CachyOS) | documentation | read | `kernel/files`' mount_call, umount_call and mounts_of, `kernel/fstab`'s `root=` and its `/` and `tmpfs` lines, `kernel/user`'s end, `user/elf/mounts.c` |
| `systemd-system.conf(5)` (DefaultTimeoutStopSec= 90 s) and `systemd-shutdown(8)` (what a distribution's last step does: the remaining processes killed, the file systems unmounted or remounted read-only) | systemd 258, kasumi's man pages | documentation (LGPL-2.1 program, read only its pages) | read | R-px67-4, the end's order |
| the uapi headers in the refs clone for numbers only: `linux/mount.h` (MS_*, MNT_*), `asm-generic/signal.h` (SIGTERM 15, SIGKILL 9, SIGCONT 18) | the refs clone's | GPL-2.0 WITH Linux-syscall-note | read, numbers | `kernel/files`, `kernel/user` |
| Limine `CONFIG.md`: `timeout` (0 boots the entry at once and shows no menu; any key during a non-zero timeout reveals it), `quiet`, `serial`, `default_entry`, an entry's `cmdline` and `module_path` | v12.9.1 (the pinned release's tag, fetched from its repository) | BSD-2-Clause | read | R-px67-2 (a rescue entry is reachable only with a timeout), `tools/mkdisk --root`'s configuration |
| the ext2 layout documentation (`Documentation/filesystems/ext2.rst`, `ext4/super.rst`: `s_state`, `s_mnt_count`, `s_mtime`, `s_wtime`) | as px63 | GPL-2.0 (documentation) | read | `kernel/ext2`'s `remount` |
| black-box Linux: kasumi's 7.2.8-1-cachyos on QEMU (q35, TCG, no initramfs) with its root on an ext2 partition of a GPT disk and `user/elf/mounts.c` as its init (`tools/linux-root`), and once with an initramfs as its root (`--initrd`) | — | GPL-2.0 (a program we run) | run, never read | every expected answer of `tests/mpx6-root` (recorded in `tests/mpx6-root.d/linux/`); measured, not guessed: the root's source reads `/dev/root`; the kernel mounts devtmpfs at /dev itself (`rw,nosuid,noexec,relatime`); /proc/mounts is a link to `self/mounts` (11 bytes) and Arch's /etc/mtab `../proc/self/mounts`; a remount read-only refused EBUSY while a file is open for writing, EINVAL on a directory that is no mount's root; a volume's unmount EBUSY with a working directory or an open file in it, then 0, then EINVAL; a target that is a file ENOTDIR, a missing one ENOENT, a source that is no block device ENOTBLK, an unknown type ENODEV; a flag outside umount2's four EINVAL; root's `umount2("/")` answers 0 and remounts `/` read-only; a user's mount, remount and umount2 EPERM, umount2's missing path ENOENT first; a remount read-write counts as a mount; `root=PARTUUID=` in either case, `root=UUID=` refused by the kernel alone (a panic), a root mounted not clean read-write with `warning: mounting unchecked fs, running e2fsck is recommended` and left not clean by its clean unmount; with an initramfs the root reads `rootfs / rootfs rw,size=…,nr_inodes=…`; with neither `ro` nor `rw` on the command line the root is mounted read-only (`VFS: Mounted root (ext2 filesystem) readonly`, `ro,relatime`), where bootparam(7) says `rw` is the default (the kernel's answer is the one served); `root=0xfe02`, `root=fe02` and `root=254:2` each mount vda2 (254:2) |
| kasumi's own `/proc/self/mountinfo` and `/proc/self/mounts` (CachyOS, systemd) | — | — | read (a running system's tables) | the flags a distribution's init gives /proc, /sys, /dev and /tmp |
| e2fsprogs 1.47.0 (`e2fsck -fn`, `dumpe2fs -h`, `debugfs`), from the image tools/e2fs pins | as px63 | GPL-2.0 (programs we run) | run, never read | R4, R5, R7, R8, the crash row's classes |

## px70: framebuffer renditions, editing, palette and keypad

No kernel or terminal-emulator source was read. The references are public
interfaces, this repository's existing probes, and repeated black-box runs.

| source | version | how | used for |
|---|---|---|---|
| `console_codes(4)` on kasumi, read 2026-10-24 | installed man-pages | documentation | CSI capacity, editing controls, SGR/reset names, OSC P/R syntax |
| Linux VT under QEMU, `/dev/tty1` and `/dev/vcsa1`, public `linux/vt.h` and `linux/kd.h` ioctl interfaces | 7.3.0-4-cachyos, image SHA256 `bd5b90c3ba79ce78839b77a0f5b4f798738d62dbc06f8b1be3e0eaf83e1a92fe`; QEMU 11.1.2 | run, never implementation source | two repeats of px59's probes; fresh rendition, editing and 19,683 RGB samples; timed pixels for blink, cursor and all sixteen palette entries; 87 keyboard cases including Alt decimal and AltGr Unicode entry; evidence in `notes/px70/` |
| PAX's own px58/px59 probes, renderer, keyboard and comparison harness | trunk `54570380` | read and extended | unchanged baseline and new differential rows |

VCSA comparisons normalize the font and palette indices; exact pixel
comparisons use the independent `tools/screen-ref` renderer. The measured VGA
VT's 9x16 ROM font and DAC conversion are not PAX's 8x16 framebuffer font and
24-bit pixels. `GIO_CMAP` returned the default global palette even after OSC P;
the per-console change was verified by timed screenshots, not that ioctl.

## px68: the journal for `/` (ext3: has_journal, the log, its commits, revocations, the replay)

No kernel's source: none of Linux's `fs/jbd2`, `fs/ext3`, `fs/ext4` or
`fs/ext2`, no other kernel's journal or file-system code, and no
e2fsprogs source (`lib/ext2fs`, `e2fsck/`, `debugfs/`, `misc/mke2fs`).
`Documentation/filesystems/journalling.rst` (jbd2's in-kernel API) and
`ext3.rst` were not opened: only the on-disk layout's pages below.
e2fsprogs, QEMU and Linux 7.3.0 were run as black boxes. Permissively
licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| `Documentation/filesystems/ext4/journal.rst` (the journal's layout: every field big-endian; the block header and its types; the v1 and v2 superblocks: s_blocksize, s_maxlen, s_first, s_sequence, s_start, the feature words and their bits, s_uuid; descriptor blocks, the 8-byte tag without CSUM_V3 or 64BIT, its flags ESCAPE, SAME_UUID, DELETED and LAST_TAG, the 16-byte UUID after a tag without SAME_UUID; data blocks and the escape rule; revocation blocks, r_count and their 32-bit block numbers, "used to prevent replay of a block in an earlier transaction", and "any block being added to a transaction will cause the removal of all existing revocation records for that block"; the commit block, h_commit_sec and h_commit_nsec; data=ordered, data=journal and data=writeback as prose; the checkpoint) | the refs clone's (`wolf/refs/repos/linux`, a sparse checkout of the allowed paths) | GPL-2.0 (documentation) | read | `kernel/journal`, `tools/mkjournal`, `tools/jorder` |
| `Documentation/filesystems/ext4/super.rst` (COMPAT_HAS_JOURNAL 0x4, INCOMPAT_RECOVER 0x4 and INCOMPAT_JOURNAL_DEV 0x8, s_journal_uuid, s_journal_inum, s_journal_dev, s_last_orphan, s_jnl_blocks; the names of every INCOMPAT and RO_COMPAT bit; the default mount options' journal modes), `special_inodes.rst` (inode 8, the journal), `inodes.rst` and `blockmap.rst` as px63 (inode 8's blocks) | as above | GPL-2.0 (documentation) | read | `kernel/ext2`'s has_journal, needs_recovery and the features' names; `tools/mkjournal`'s reader of inode 8 |
| man pages `mke2fs(8)` (`-t ext3`, `-J size=`, the journal's default size by the volume's), `debugfs(8)` (`logdump`, `ssv`, `ffb`), `e2fsck(8)` (`-fy`, `-fn`, recovering a journal), `dumpe2fs(8)` (`Journal sequence`, `Journal start`, `Total journal blocks`) | e2fsprogs 1.47.0's | documentation | read | `tools/mkdisk --journal`, `notes/px68/oracle.sh`, the suite's rows |
| e2fsprogs 1.47.0 (`mke2fs -t ext3`: has_journal ext_attr resize_inode dir_index filetype sparse_super large_file, a journal of 1024 blocks under 32768 blocks of 4 KiB and 4096 for 448 MiB, a v2 superblock with no journal feature, sequence 1, start 0, the fs UUID as s_uuid, the journal in a few runs with its indirect blocks between; `e2fsck -fy`'s replay of journals tools/mkjournal wrote: a revocation of the tag's own transaction or a later one suppresses it, the revoke feature flag not needed, an escaped block's magic restored, a torn commit and an open transaction dropped, a log that wraps followed, the log left at s_start 0 and s_sequence one past the end's; `debugfs logdump`; `dumpe2fs -h`), from the image tools/e2fs pins | as px63 | GPL-2.0 (programs we run) | run, never read | the replay's rules (`notes/px68/oracle.sh`, `tests/mpx6-journal` J4), J1, J3, the crash row's host repair |
| black-box Linux: kasumi's installed 7.3.0-4-cachyos image (the running 7.2.8's was gone after the 2026-10-24 upgrade) on QEMU (q35, TCG), its root on an ext3 partition (`tools/linux-root --fstype ext3`, `user/elf/mounts.c` its init) | — | GPL-2.0 (a program we run) | run, never read | measured, not guessed (notes/px68/guest.sh, `tests/mpx6-journal.d/linux/`, `tests/mpx6-root.d/linux/`): `mounting ext3 file system using the ext4 subsystem`, `mounted filesystem … r/w with ordered data mode`, `VFS: Mounted root (ext3 filesystem)`; /proc/mounts names it `ext3`, and `ext2` when `rootfstype=ext2` asks (the journal still used); a power cut leaves `clean` with needs_recovery (the state's VALID bit kept while mounted) and the log at a start; the next boot's one line `recovery complete`; a clean unmount clears needs_recovery and empties the log; an incompatible bit it does not know: `Couldn't mount because of unsupported optional features (80000000)`, then `couldn't mount as ext3 due to feature incompatibilities`, mount(2) -EINVAL; e2fsck -fy after its replay fixes the free counts the kernel keeps lazily |
| QEMU's trace events `virtio_blk_handle_write`, `virtio_blk_handle_read`, `virtio_blk_req_complete` (`-trace`, the log backend, `-D`), their names read from `-trace help` | QEMU 11.1.2 (kasumi), 8.2.2 (Ubuntu 24.04's package, the CI runner's; the names found in its binary) | GPL-2.0 (a program we run) | run, never read | `tools/jorder`: the order the journal's writes and FLUSHes reached the disk (J2, J4) |
| the OASIS VIRTIO specification 1.2 §5.2.6 (VIRTIO_BLK_T_FLUSH) | as px63 | OASIS | read | the commit's two FLUSHes and the checkpoint's |

## px79: block device nodes, the block ioctls and a second disk (pax#144)

No kernel's source: none of Linux's `block/` (`ioctl.c`, `partitions/`,
`bdev.c`, `genhd.c`), `drivers/block/virtio_blk.c`, `fs/block_dev.c`,
devtmpfs or sysfs, and no other kernel's block layer; no source of
util-linux (`lsblk`, `blkid`, `sfdisk`, `partx`), of a libc or of any
partitioner. The ioctls' numbers and structures are the uapi headers'
(the refs clone's allowed paths); every answer and width is the Linux
guest's, run as a black box with the lane's probe. Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| `include/uapi/linux/fs.h` (BLKROSET to BLKGETDISKSEQ, their `_IO`, `_IOR` numbers), `include/uapi/linux/blkpg.h` (BLKPG, `struct blkpg_ioctl_arg`, `struct blkpg_partition`, BLKPG_ADD_PARTITION, BLKPG_DEL_PARTITION, BLKPG_RESIZE_PARTITION), `include/uapi/linux/hdreg.h` (HDIO_GETGEO, `struct hd_geometry`) | the refs clone's (`wolf/refs/repos/linux`, a sparse checkout of the allowed paths) | GPL-2.0 WITH Linux-syscall-note | read, numbers and layouts only | `kernel/files`' `blk_ioctl`; `user/elf/nodes.c` includes the same headers from the build container's linux-libc-dev |
| man pages `ioctl(2)`, `ioctl_list(2)` (the block requests and who may ask them: CAP_SYS_ADMIN for BLKRRPART, BLKPG, BLKFLSBUF), `sd(4)` (HDIO_GETGEO, BLKGETSIZE, BLKRRPART), `open(2)` (O_EXCL on a block device without O_CREAT: an exclusive open, EBUSY when in use; O_DIRECT), `lseek(2)`, `read(2)`, `write(2)`, `pread(2)`, `fsync(2)`, `sendfile(2)`, `splice(2)`, `copy_file_range(2)`, `mount(2)`, `proc(5)` (/proc/partitions), `sysfs(5)` (/sys/block, /sys/class, /sys/dev), `mknod(2)` | man-pages 6.x on kasumi | documentation | read | the calls' shapes; what the guest was asked |
| the OASIS VIRTIO specification 1.2 §5.2.3 and §5.2.4 (VIRTIO_BLK_F_GEOMETRY, bit 4; `struct virtio_blk_geometry` at 16: le16 cylinders, u8 heads, u8 sectors) and §4.1.2 (PCI discovery: every function with device id 0x1001 or 0x1042, in the bus's order) | as px63 | OASIS | read | kernel/vblk's several disks and the geometry HDIO_GETGEO answers |
| black-box Linux: kasumi's installed 7.3.0-4-cachyos image on QEMU 11.1.2 (q35, TCG), one to three virtio-blk disks (`tools/linux-nodes`, the probe `user/elf/nodes.c` and boreutils' `ls` run unmodified, pelt as the shell) | — | GPL-2.0 (a program we run) | run, never read | every expected answer of `tests/mpx6-nodes` (recorded in `tests/mpx6-nodes.d/linux/`; the lane's measurements in `notes/px79/guest.sh`): the nodes `brw-------` 0:0 with no udev, st_blksize 512, size 0; 254:0, 254:16, 254:32 for three disks in PCI slot order, 254:N to vdX15 and the extended major 259 from 0 for the rest across disks (vdb16 259:113 after vda's 113), the lowest free minor again after a rescan; /proc/partitions' and /sys's values (a disk's `dev`, `size`, `ro`, `removable`; a partition's `dev`, `start`, `size`, `partition`, `ro`; `/sys/block/vda` and `/sys/class/block/<name>` links into /sys/devices); each ioctl's value and the bytes it writes (BLKGETSIZE64 and BLKGETSIZE 8, BLKSSZGET, BLKPBSZGET, BLKIOMIN 512 in 4, BLKIOOPT, BLKALIGNOFF, BLKDISCARDZEROES 0 in 4, BLKROGET 1 on a read-only disk, BLKBSZGET 4096 or 512 (the largest block the size is a whole number of), BLKROTATIONAL 1 in 2, BLKGETDISKSEQ 1, 2, 3, HDIO_GETGEO the device's geometry, QEMU's 16/63 by default and its `cyls=`, `heads=`, `secs=` when set, the start as the unsigned long); TCGETS, FIONREAD, FS_IOC_GETFLAGS ENOTTY; lseek bounded to the size (EINVAL past it and before 0, SEEK_DATA EINVAL); reads short across the end and 0 at it; writes short across the end and ENOSPC at and past it; a read-only disk's writes EPERM even of no bytes, its O_RDWR open allowed; O_DIRECT, O_TRUNC accepted, O_DIRECTORY ENOTDIR; BLKRRPART EBUSY with a partition open or mounted, 0 with the disk open, EINVAL on a partition; O_EXCL against O_EXCL and against a mount, both ways and across the disk and its partitions; BLKPG: an overlapping range and a number in use EBUSY, a range past the end EINVAL, an open or mounted partition's deletion EBUSY; mount(2) from a node, ENOTBLK for /dev/null, ENOENT for a bare name |
| QEMU 11.1.2's virtio-blk-pci device properties `cyls`, `heads`, `secs` | kasumi's | GPL-2.0 (a program we run) | run | the geometry row (the guest answers the device's) |
| e2fsprogs 1.47.0 (`e2fsck -fn`), from the image tools/e2fs pins | as px63 | GPL-2.0 (programs we run) | run, never read | N6, N10, N14 |

## px69 — disk tools

- **UEFI Specification 2.10**, chapter 5, §§5.2–5.3 (protective MBR,
  GPT headers, entry arrays, CRCs and backup-first updates); Appendix A,
  Tables A.1–A.2 (GUID layout and text). `user/disktools/paxgpt` and its
  independent sfdisk/sgdisk differential.
  <https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html>
  <https://uefi.org/specs/UEFI/2.10/Apx_A_GUID_and_Time_Formats.html>
- **Microsoft FAT Specification, 30 August 2005**, §§3.3–3.6 (FAT32
  BPB, geometry and backup), §4 (allocation table), §5 (FSInfo), §6
  (directories and timestamps), §7.1–7.3 (VFAT order, checksum, UTF-16
  names and padding), pages 11–16 and 17–33. The published specification,
  not filesystem-tool source; retrieved from
  <https://academy.cba.mit.edu/classes/networking_communications/SD/FAT.pdf>.
  `user/disktools/paxfat` preserves UTF-16 surrogate pairs; the test names
  mtools 4.0.49's observed supplementary-character truncation separately.
- **Black-box programs:** e2fsprogs 1.47.4, dosfstools 4.2, mtools 4.0.49,
  util-linux 2.42.4 and GPT fdisk 1.0.10, copied with their binary libraries
  into the lane's Ubuntu build container; their implementation source was
  not opened. Geometry, alias choice and diagnostic behaviour were measured.
  The maintained `tools/mkgpt` is the seed-compatibility reference;
  sfdisk and sgdisk supply the independent partition-table checks.
- **Linux ext4 on-disk documentation**, sparse allowed-documentation checkout
  at `3b7cab693ba2bab63774bf5b988e8a61b2ef0f32`:
  `Documentation/filesystems/ext4/{overview,blocks,super,group_descr,bitmaps,
  inodes,blockmap,directory,special_inodes}.rst`. The ext2-compatible
  superblock and 32-byte group descriptors, 256-byte inode records and
  timestamp epochs, classic directory records, sparse-super placement,
  bitmaps, reserved inodes and direct/single/double-indirect block maps.
  Only documentation was read, never filesystem or kernel implementation.
  `paxext2` leaves `has_journal` clear and does not claim resize-inode,
  indexed-directory, extent or metadata-checksum features.

- **Limine 12.9.1 release**, archive SHA256
  `5cdebc518daa3af30b22c2322ba0dba2e0e2046fa8b087b9e13071b8dbcdcff4`.
  The existing fetch/build recipe consumes the archive unopened. The
  `tools/mklimine-static` cc wrapper adds only `-static -no-pie`; no source
  is opened or patched. On the Ubuntu baseline, the original dynamic
  executable is SHA256 `0b90e40a23889a44b354608259bdbfd1ff14eef7e22643dc331ad931e036a324`,
  the static executable `dad435d4797b51ad41f223e64c1b9d4f7f58800bf06f5576789774909603a700`.
  Both write identical disk bytes on Linux; the latter runs unchanged on
  PAX and writes the same bytes through `/dev/vda`.
- **Linux 7.3.0-4-cachyos and GNU findutils 4.9.0**, binaries only:
  the guest mounts both full installed-tree images read-only and `find
  -printf` returns 238 identical rows. No GNU or kernel implementation
  source was read. Linux strace records the formatters and the static
  Limine installer's calls; evidence is under `notes/px69/`.


## px71 — guided installer

- PAX's own px69 formatter interfaces, fixtures and `notes/px69/report.txt`;
  px79's block-node/ioctl/mount-table evidence; px68's root-journal report;
  `docs/BOOT.md`, `docs/CENSUS.md`, and the maintained `tools/e2tree` oracle.
  The new code orchestrates those formatters and does not rewrite them.
- Wolf 0.2.35 (`cf0c13d3`) `spec/04-abi.md`, `spec/11-os.md` and
  `spec/prelude.json`, plus the Wolf guide. The raw membrane follows the
  x86-64 syscall/structure ABI used by PAX's own probes and play membrane:
  open, close, ioctl, fstat, fsync and getrusage. Third-party kernel, libc,
  shell, formatter, bootloader and installer implementation sources were
  not read.
- Black-box binaries: Ubuntu-baseline static Limine 12.9.1, sgdisk/sfdisk,
  dosfstools/mtools and e2fsprogs; QEMU TCG with SeaBIOS and OVMF. In
  particular, the log-reservation proof is a byte diff before/after
  `bios-install DEVICE 3`, a Linux/PAX equality check, and boots after
  writing the log last, not an inference from Limine source.
- The project's own pack repository, pinned at
  `91d93ac38b1e99933ed15818bedc79d37eb98738`, source archive SHA256
  `7cf8a1ed814ba26889840b16d9004951562a2304c416181f98b3e7bce217b73e`.
  Its build flags (including the existing WOLF_MIDEND=0 setting) were
  followed. The source archive includes pack's original GPL licence and
  training-data policy and is installed beside the optional binary.
  Pack is static glibc on Ubuntu 24.04, not a musl build.

## px80: the linker respin (pax#172)

No kernel source and no libc source was read; the kernel is unchanged in
this lane. LLVM's release tarball was compiled, never read: the lane's
only contact with its tree was `tar` extracting five top-level
directories, `cmake` and `ninja`, and copying out the licence files the
bundle carries. lld's behaviour was observed only as a black box, its
argv and its answers (the control on the kernel, the links of hello,
loop and signal, the compressed-section rows). Permissively licensed
kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| `llvm-project-18.1.8.src.tar.xz` (LLVM's GitHub release `llvmorg-18.1.8`; sha256 `0b58557a…db2f2a`, 132,067,260 bytes, signed by LLVM's release key `474E2231 6ABF4785 A88C6E8E A2C794A9 86419D8A`, the key list at releases.llvm.org) | 18.1.8 | Apache-2.0 WITH LLVM-exception | compiled, never read (`notes/px80/build-lld.sh`); its `LICENSE.TXT` files and the Support library's third-party notices copied into the bundle | the dev ISO's static `ld.lld` |
| Homebrew's `llvm@18` formula (formulae.brew.sh's JSON) | 18.1.8 | BSD-2-Clause (the formula) | read: its published sha256 of the same tarball | a second, independent record of the tarball's digest |
| Alpine 3.20 (`alpine@sha256:d9e853e8…`) packages: clang17 17.0.6-r1, lld 17.0.6-r0, libc++ and compiler-rt 17.0.6-r1, llvm-libunwind 17.0.6-r1, llvm17 17.0.6-r2 (its `llvm-objcopy`), musl-dev 1.2.5-r4, zlib-static 1.3.2-r0, zstd-static 1.5.6-r0, cmake 3.29.3-r0 | as listed | as each package's | run: the build environment (`notes/px80/Containerfile.lld`); musl-dev's CRT and `libc.a` as shipped (zlib-compressed debug sections), decompressed by `llvm-objcopy` | the build; the compressed-sysroot rows; the bundle sysroot's provenance |
| Ubuntu 24.04 `lld-18` 1:18.1.3-1ubuntu1, `clang-18`, binutils 2.42 (px65's container, `notes/px65/Containerfile`) | as listed | Apache-2.0 WITH LLVM-exception; GPL-3.0 | run | row (c) of the control, every link's reference in `notes/px80/lld-wrap`; the zlib and zstd test objects (`ld.lld -r --compress-debug-sections=`) |
| the static lld 17.0.6 and the bundle's `cc` and sysroot, from the playground's `pax-dev.iso` (px65's, `02f979be…`) | 17.0.6 | as px60 | run, each file held to `user/wolf-link.sums` twice | row (a) of the control; the bundle's unchanged members |
| Rust 1.97.1 (px57-rust) | 1.97.1 | MIT OR Apache-2.0 | run: cc rebuilt to its recorded bytes; its musl target's `libunwind.a` as shipped; its `share/doc/rust` licences copied into the bundle | W0 link; the provenance row; the bundle's licences |
| musl 1.2.5's release tarball (musl.libc.org, its `.asc` against `musl.pub`) | 1.2.5 | MIT | its `COPYRIGHT` member alone extracted; no source member opened | the bundle's licence for the sysroot and for the musl inside `ld.lld` and `cc` |
| zlib 1.3.2's and zstd 1.5.6's release tarballs (zlib.net, held to Alpine 3.20's APKBUILD sha512; GitHub's `facebook/zstd` release, its `.sha256`) | 1.3.2, 1.5.6 | Zlib; BSD-3-Clause | the `LICENSE` member alone extracted | the bundle's licences for the compression code inside `ld.lld` |
| GnuPG 2.4.9 (kasumi), in a scratch keyring | 2.4.9 | GPL-3.0 | run | the two signature checks |

## px81: friendly pelt at the consoles

Pelt launch trunk `0b5eaa5394667c485de3a134f771c87024b68a3c` was read
twice with `git ls-remote`. Only its `wolf-toolchain.toml`,
`docs/FRIENDLY.md`, `docs/KEYS.md` and typed session inputs/expectations
were consulted. No shell implementation, kernel, libc, grep, filesystem,
bootloader or installer implementation from another project was read.
Pelt is built unmodified by `tools/mkpelt` with its own wolf 0.2.35 pin.

The typed fixture follows sh28's Alt-dot, sh29's history suffix, sh30's
command/quote/shadow and sh31's Space abbreviation and history events.
Default suggestions use SGR90 and resolving commands the default foreground.
The separate custom palette `command=green:shadow=brblack+dim` exercises
SGR2 explicitly, without changing the shipped defaults. PAX's own px70
console rows are the framebuffer attribute reference. `stty` is the
already-pinned BusyBox binary, used black-box for the explicit resize.
A small original C probe reads TIOCGWINSZ through its public ioctl ABI, since
BusyBox stty prints a diagnostic instead of dimensions at0x0.

`tools/census/inside/pins.sh` now records this pelt launch tree; C4 in
`tests/census` compares it with `user/pelt.pin`. Neither a later upstream
commit nor a network failure changes this deterministic identity check.
## Offline ext2/ext3 checker

- Dave Poirier, *The Second Extended File System: Internal Layout*,
  https://www.nongnu.org/ext2-doc/ext2.html — superblock, group descriptor,
  inode, bitmap and directory-entry layouts (chapters 3–4).
- e2fsck(8), https://man7.org/linux/man-pages/man8/e2fsck.8.html — offline
  operation, report-only/preen/yes modes and exit statuses. e2fsprogs
  1.47.0 binaries are the black-box repair oracle; the corpus retains
  each prompt and finding rather than editing a golden answer.
- The published JBD2 on-disk journal layout, already recorded for the
  kernel journal above; PAX's own `kernel/journal/journal.lu` and the
  unchanged thirteen-case replay corpus are the replay reference.
- open(2)'s Linux `O_EXCL`-without-`O_CREAT` block-device rule, and the
  Linux x86-64 syscall ABI, for exclusive offline access. No libc source.

No Linux kernel, e2fsprogs, util-linux, busybox or other filesystem-tool
implementation source was consulted. Malformed-directory salvage remains
an explicit unsupported row, not an inferred or copied algorithm.

The rescue monitor follow-up uses QEMU's published QMP specification,
https://www.qemu.org/docs/master/interop/qmp-spec.html: greeting,
`qmp_capabilities`, command IDs, responses and asynchronous events. The
fixture acknowledges `quit` and retains its connection until closure;
it does not infer command consumption from a successful socket write.
No QEMU implementation source was read.

## as02b: the kernel's assembler seam and the clef package

No kernel source, no libc source, no shell, grep, filesystem-tool or
bootloader source was read. No assembler's, disassembler's or opcode
database's source was read: GNU as was run as a black box, its objects
compared by clef's own structural rule. The org's own repositories were
read and cited: wolf-lang (the seam: `crates/wolf_driver/src/asm.rs`, the
freestanding runtime's lookup in `crates/wolf_driver/src/main.rs`, `cargo
xtask rt-none` in `xtask/src/main.rs`) and clef (`notes/as01*`, its
`tools/` gates, the `notes/as01/seam/` controls, `tools/elf.py`).
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| clef (`wolffe-lang/clef`, `user/clef.pin`) | `996a3ccd` (as01's merge); `b71b43f4` (as02c's merge, the word ports, px76) | GPL-3.0-only with the wolf Training Data Permission | built (`tools/mkclef`; clef's own line, native tier, static); its census sources copied as the corpus; its `tools/elf.py` run; its as01 driver shims run as controls | the package, the qualification's corpus and oracle comparison, item 3's 0.2.35 control |
| wolf-lang | `9f2cff44` (as02a's merge, wolf-lang#957) | GPL-3.0 with the wolf Training Data Permission | built from source (`tests/kernel-as.d/wolf.pin`, `tools/fetch-wolf`'s source shape), `--version` `wolf 0.2.35+dev.9f2cff44` | the seam wolf: `--assembler` / `WOLF_AS` |
| wolf 0.2.35 release archive (`4cc4045b…`, kernel/wolf.pin) | 0.2.35 | as wolf-lang | run; its `libwolf_rt.a` (`9efc68e1…`) linked into the package, its `libwolf_rt_none.a` (`6b9c4852…`) staged beside the seam wolf | the image's compiler and runtime |
| GNU binutils 2.42 (`as`), Ubuntu 24.04 `2.42-4ubuntu2.10` (clef's `ci/oracle-lock.json`, by sha256); CI: the runner's 2.42 | 2.42 | GPL-3.0 | run (`as --64 -o OUT SRC`) | the GNU-as kernels, the qualification's oracle objects |
| clef's pinned images (`localhost/clef-oracle:bce39162bc0b1e5e`, `localhost/clef-integration:52846d3b65aeafca`: Ubuntu 24.04 by digest, gcc 13.3, libc6-dev 2.39-0ubuntu8.9, clang and lld 18.1.3, QEMU, OVMF; every package by sha256) | as locked | as each package's | run (built by clef's `tools/in-container` and `tools/integration-image` on kasumi) | every local build and boot; glibc's `libc.a` linked into the package, never read |
| rustup-init (static.rust-lang.org, sha256 `5be191e8…` read twice) and Rust 1.97.1 with rustfmt and clippy | 1.97.1 | MIT OR Apache-2.0 | run (`notes/as02b/Containerfile.rust`) | building the seam wolf |

## gm01: the games on PAX — the font row, the games in the payload, the equal-experience proof

No kernel, libc, shell, grep, file-system tool, bootloader or font-engine
source was read; the kernel's change is kernel/screen's own (a glyph
number of up to sixteen bits in a cell, the code point found in
boot/font.S's ranges). Spleen 2.2.0 stays vendored unmodified: its BDF
was read as data (the glyphs, as px19 read them), and it turned out to
carry 159 of the 161 code points the games draw (every braille pattern,
all 32 block elements, the box drawing, U+2248 and U+25C6). The braille
and block-element generators in `tools/mkfont` are written from the
code points' Unicode definitions and are held equal to Spleen's glyphs
bit for bit (285 of 285); the two glyphs Spleen lacks are PAX's own
drawing (`font/pax-extra.bdf`, the row above). The games are the
maintainer's own repositories (RULES §1), read and run, never changed.

| source | version | licence | how | used for |
|---|---|---|---|---|
| The Unicode Standard, the Braille Patterns chart (U+2800–U+28FF: dot k+1 is bit k; dots 1–3 down the left column, 4–6 down the right, 7 and 8 the bottom row) and the Block Elements chart (U+2580–U+259F: halves, eighths, quadrants, the three shades) | 16.0 | Unicode's terms (charts) | read | `tools/mkfont`'s `braille` and `block`, its `--test` rows |
| `wolffe-lang/pack` `e10835f2818ada427bc2d74f1171653af3ffdce1`, `wolffe-lang/cub` `6153d97555b3e1ae7406b9405df0e2cd10033af9`, `wolffe-lang/trail` `6dbe253fad3c73225c547a036aa8ec786abd91dc` (the maintainer's; source archives `b997002b…`, `ba390445…`, `bac96fe5…`) | the pins | GPL-3.0 with the wolf Training Data Permission | read: `docs/GLYPHS.md`, `docs/KEYS.md`, `docs/REPLAY.md`, `lair.pin`, `tests/cases/*.pk`, `tests/goldens/`; built by their own engine's tools (`tools/fetch-lair`, `.lair/tools/fetch-toolchain`, `.lair/tools/build --release`); run headless, live on a pseudo-terminal and on PAX | `user/install/games.txt`, `tools/mkgames`, `font/games-glyphs.txt`, `tests/mpx6-games`; `tests/mpx6-games.d/cases/trail-natural-paused.pk` is trail's `natural-80.pk` with its last line a pause |
| `wolffe-lang/lair` `aa6c4dc0bc5071d3c07121451d913a8837cd2a6a` (pack's and cub's engine) and `57870143ebbb4806b8bee40379e8c6e781f50842` (trail's) (the maintainer's; archives `7507a4cb…`, `191dc626…`) | the pins | GPL-3.0 with the wolf Training Data Permission | read: `docs/REPLAY.md`, `src/tier/tier.lu` (`detect`: plain for `TERM=linux`), `src/grid/grid.lu` (`push_sgr`, the colour words), `src/headless/headless.lu`, `src/probe/probe.lu`, `wolf-toolchain.toml`, `tools/build`, `tools/fetch-toolchain`, `tools/pty`'s description | `tools/mkgames` (the engine's archive by digest, held to the tree `fetch-lair` stages); `tests/mpx6-games.d/compare.py` (a golden frame to bytes); R-gm01-4 |
| wolf 0.2.35 (`cf0c13d`, x86_64 Linux archive `4cc4045b…`), lupin 0.1.56 and wolf-std `2386522e`, as the engine's `wolf-toolchain.toml` pins them | as listed | as each project's | run by the engine's `fetch-toolchain` and `build` | the three games' static binaries |
| Ubuntu 24.04's gcc and glibc (`libc.a`), the lane's `px80-ubuntu` container on kasumi and CI's `ubuntu-24.04` runner | as installed | GPL-3.0; LGPL-2.1 | run (`cc -static` as the link) | the games' static link, as px71's pack |
| QEMU's monitor `sendkey` names (`shift-down`, `shift-right`, `spc`, `ret`, `ctrl-d`) and `screendump` | 8.2.2 (CI), 11.1.1 (kasumi) | — | read (the monitor's `help`) and run | `user/console/games.keys`, `games-withheld.keys` through `tools/ps2-session` |

## px83: deterministic observations and measured CI budgets

No shell, libc or kernel source was read. Pelt and the existing static
probe binaries were run as black boxes in dedicated Linux containers or
QEMU; only PAX's own test/harness source was changed. F0 process-state
snapshots came from the test container's `/proc`, never the host process
table. Host process metadata was read only to identify the shared CPU-block
lock holder. No third-party implementation was used as source for a fix.

| source | version | how | used for |
|---|---|---|---|
| [POSIX exec, DESCRIPTION](https://pubs.opengroup.org/onlinepubs/9799919799/functions/exec.html) | POSIX.1-2024 | prose read | ignored dispositions at exec, distinguished from later runtime initialization in `user/sigwolf/sigwolf.lu` |
| [POSIX sigaction, DESCRIPTION](https://pubs.opengroup.org/onlinepubs/9799919799/functions/sigaction.html) | POSIX.1-2024 | prose read | subsequent handler installation may replace an inherited ignore |
| PAX tests, workflow and CI logs | base `187aafdf`; run IDs in `tests/ci-budgets.d/` and `notes/px83-evidence/` | own source and recorded output read | ordered J4 witness, K2 clock distinction, bounds and retry policy |
| Pelt binary at `user/pelt.pin` | unchanged pin | built by the existing digest-checked builder; black-box replay only | Linux F0 futex/zombie symptom, pelt#98 |
| ELF symbol table of the lane-built sigwolf | wolf 0.2.35, pinned archive | `readelf -sW`, no disassembly or library source | assert the overflow PC belongs to the current `_Wdeep$…` function |
| QEMU speaker capture and guest event ring | same native-BIOS image before/after | black-box output | separate host capture duration from guest ticks |


## px73: the live USB image

No third-party bootloader, firmware, kernel, driver or disk-tool implementation
source was read. PAX's own sources were read. Limine, firmware, Linux and its modules are binary inputs. The
new host-image path reuses PAX's own `tools/mkdisk` and `tools/mkgpt`;
module staging follows PAX's own `tools/linux-nodes`. The kernel's existing
Limine media report is unchanged. Consulted on 2026-10-27:

| source | version / clauses read | use |
|---|---|---|
| [UEFI GPT disk layout](https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html) | 2.10, §§5.2.3–5.3: protective partition at LBA 1 with size disk-minus-one, both GPT headers and entry arrays | raw-image layout and independent coverage/CRC checks |
| [UEFI media access](https://uefi.org/specs/UEFI/2.10/13_Protocols_Media_Access.html) | 2.10, §§13.3.1.3, 13.3.2, 13.3.4.1: removable-media directory, GPT discovery and FAT | ESP and removable boot path |
| [Limine usage documentation](https://github.com/Limine-Bootloader/Limine/blob/v12.9.1/USAGE.md) | v12.9.1, UEFI, BIOS/GPT and hybrid ISO sections | BOOTX64.EFI and the explicit BIOS boot partition; existing ISO kept unchanged |
| [Limine boot protocol](https://github.com/Limine-Bootloader/limine-protocol/blob/3a0526b700e356f0eac1b71a77697b3fd1c707a3/PROTOCOL.md) | File Structure: media_type, partition_index, mbr_disk_id, GPT UUIDs | existing `boot:` line; generic media is not evidence of a USB transport |
| [El Torito bootable CD-ROM specification](https://pdos.csail.mit.edu/6.828/2018/readings/boot-cdrom.pdf) | 1.0, §5.3 no-emulation booting | distinguish the unchanged optical ISO path from the raw-disk USB path |
| [Intel xHCI requirements specification](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/extensible-host-controler-interface-usb-xhci.pdf) | 1.2, May 2019, §§1.1–1.2 and §3 architectural overview | host-controller versus class-driver boundary; QEMU xHCI topology, no driver implemented |
| [USB mass-storage bulk-only transport](https://www.usb.org/sites/default/files/usbmassbulk_10.pdf) | 1.0, §1.1 scope, §2 terms | command/data/status transport over bulk endpoints; firmware-owned storage during boot |
| QEMU, SeaBIOS, OVMF; Linux with xHCI, usb-storage and vfat | installed binary versions recorded with the gate | black-box USB boots and Linux ESP file differential |
| `lsblk --json`, `findmnt`, `diskutil` plist inventory shapes | Linux/macOS tool interfaces; synthetic inventories in tests | fail-closed removable-disk plan and dry-run writer policy, no real-device writes |

## px82: yew launch pin

The org-owned yew tree moves from `77c108391242dac8ff3be0087e52bc153a2d75a2` to `0ccb2c67661a2dd789b5ce86180d592370a79c31` (1066 commits).
Launch `git ls-remote` read twice with identical results; the codeload
archive SHA256 `d2ef6674865306bf5bc910b0541814210069c981a70bdbefdbf7a11e6f54ef15` read twice on hasu.
Built unmodified with its own wolf-toolchain.toml; no third-party source
consulted. The image snapshot is separate from px04 historical traces.

## px82: boreutils launch pin

The org-owned boreutils tree moves from `575dc7b94b3aea8cb2c5d92d5263465b4a72c4c2` to `0f7a57b68829765f60c39ced01edb7ea75265eb8` (347 commits).
Launch `git ls-remote` read twice with identical results; the codeload
archive SHA256 `ee30f43a304b7b5029daf1bc4dcb9b24f6183644c95e2436ca4c5fb311a81bd8` read twice on hasu.
Built unmodified with its own wolf-toolchain.toml; no third-party source
consulted. The image snapshot is separate from px04 historical traces.

## px82: scent launch pin

The org-owned scent tree moves from `b6f63a4892cca631475cd0b87a0b648ce9b532a9` to `81d761d6d3b3c32f83a7b54801728088afea245a` (102 commits).
Launch `git ls-remote` read twice with identical results; the codeload
archive SHA256 `15f4b5261a623fe3c7470965483c63c9a30b6f908a6f274da0d0040c450da9fa` read twice on hasu.
Built unmodified with its own wolf-toolchain.toml; no third-party source
consulted. The image snapshot is separate from px04 historical traces.

## px82: pelt launch pin

The org-owned pelt tree moves from `0b5eaa5394667c485de3a134f771c87024b68a3c` to `4683b3f5faf46cd393ec2632f345f8cd483a4f1f` (25 commits).
Launch `git ls-remote` read twice with identical results; the codeload
archive SHA256 `19645879b4401ee8f1d93fdac3b5169ca057afeea179268f6811352cdc96aee8` read twice on hasu.
Built unmodified with its own wolf-toolchain.toml; no third-party source
consulted. The image snapshot is separate from px04 historical traces.

## px82: pack launch pin

The org-owned pack tree moves from `e10835f2818ada427bc2d74f1171653af3ffdce1` to `278480955f7c088b40b9f2cdd57565ece8f4a865` (1 commits).
Launch head read twice; codeload archive SHA256 `0be030da1a9c5fcfef0b34a762a3cff7e8bba924f6fe8e0300d393621fdf67e6`
read twice on hasu. Its unmodified lair.pin selects `aa6c4dc0bc5071d3c07121451d913a8837cd2a6a`;
the engine column follows that pin, not an unrelated lair trunk.

## px82: cub launch pin

The org-owned cub tree moves from `6153d97555b3e1ae7406b9405df0e2cd10033af9` to `58969722dd0a6dd85abe995226f75a4e558f3e1a` (225 commits).
Launch head read twice; codeload archive SHA256 `e1f71ea009b0c4710309edf68c0d57f025c04fe384eabfc4ab71e0a14a55cfd3`
read twice on hasu. Its unmodified lair.pin selects `57870143ebbb4806b8bee40379e8c6e781f50842`;
the engine column follows that pin, not an unrelated lair trunk.

## px82: trail launch pin

The org-owned trail tree moves from `6dbe253fad3c73225c547a036aa8ec786abd91dc` to `59050227e82d7d97401f4747207c0acef9e99afd` (16 commits).
Launch head read twice; codeload archive SHA256 `352cc3bd10ba7b1ec3840c7e058b9a675b5a3477d5d355629c2f556658676202`
read twice on hasu. Its unmodified lair.pin selects `57870143ebbb4806b8bee40379e8c6e781f50842`;
the engine column follows that pin, not an unrelated lair trunk.

## px82: lupin v0.1.58

The published musl archive at tag `6240efe5570dba1a33ba6269e3ba44bae33dd972`
has SHA256 `6ad6e008f97bce36b875e102906e2a949df5fd5d6f5cc693ae70fa19e376b533`;
its lupin binary is `b4f0f23c4028a4e37fb650dff1d417e90522a408de4b3a8ca3b8e80387676195`.
Tag and archive API digest read twice; downloaded archive and binary read
twice on hasu. The binary reports lupin 0.1.58 at mirror pin a5378e3.
Neither this archive nor v0.1.57 carries a std tree or STD-PIN. PAX keeps
user/std.pin at 78b9d3c, never downgrading to the mirror's older 2386522e.
Release metadata and the org's own STD-PIN were read; no external source.

### px82 cub checkpoint refresh

Cub trunk moved to f6a50a58781d4209cee93b9822276f6efedf2b39 (128 commits
after the launch pin; cb04b's source merge plus the note). Its own lair.pin
now selects 74b89744e8f8a4ed01539b2fe814daf819b9abfc. Both source archives
were fetched and hashed twice on hasu, matching the new games.txt row.
Neither project was modified.

## px82: image identity, stack policy and refreshed games

The identity and image builders read this repository's pin records, kernel
ELF and deterministic build epoch. The unchanged native compiler/linker
bundle is copied from the previous verified dev initramfs (SHA256
098b918ecfe7fae1b1c05c1a92b0bbde33cbc88fab0b63b3737941590f8a35c4), with
its members independently checked against user/wolf.sums and wolf-link.sums.
The installer is built from this checkout; no source of another installer,
filesystem tool, kernel or libc was read. The marked live demo Games tree
is omitted from its source snapshot so the payload decision remains explicit.

Yew's own d53daaea diff adds JobTable and ShSession value fields to Ed.
Built-function prologues of this owned code measure ed_new +160 bytes and
ed_run +9136 bytes across that first bad commit. At trunk the two reserve
137232 bytes before saved registers and deeper calls, beyond the former
128 KiB initial stack. The single policy in procfs now grants 256 pages
(1 MiB), with allocation and RLIMIT_STACK derived from it. No yew source
was changed. The alternate pin/policy is an unapplied patch in notes/px82.

Cub c8e5cf15 follows f6a50a58 by 39 commits and keeps lair74b89744. Its HUD
adds U+259A, already covered by the generated block range. The earlier
refresh added U+2735 and U+2736; their Unicode names were read with Python's
unicodedata, and the two 8x16 glyphs were drawn originally for PAX. Spleen
remains unmodified. The pinned union now has252 code points.

Trail's 59050227 probe omits U+259B despite its18-row GLYPHS.md; trail#8
records the mismatch. 24099a81 is the pre-scatter campaign boundary selected
for qualification (eight commits after the original pin). The modified
paused replay no longer asserts the original run's stale score metadata.
Cub's animated scene is compared to an explicitly generated trajectory,
while its authored120-frame golden remains a separate check. Source and
engine trees are built unmodified.

### px82 final rebase and cb08

Rebased once onto dd87163e (px83 and px73, including the materialised notes).
Both appended source logs and CI maps were retained; README keeps the
merged USB and signal-timing corrections beside the current image table.
Cub moves from c8e5cf15 to trunk 6a1db765 (cb08 source 1d0680a1 plus its note),
54 commits. Archive 257eeaec7f2d702ccd2b4d9eda25ae0f8d6aa25c7e321a1f78722cb58ebad372
was read twice; the engine remains74b89744. Ten additional braille patterns
were already generated by the font, so the union is262 without another font
bitmap change. The raw stick uses px73's own builder and verifier, unmodified.

### px82 full-payload USB corrections

The 758 MiB raw image booted both firmwares, but check-usb rejected exact
ESP coverage: mkfs.fat recorded1546209 sectors inside a1546240-sector ESP.
The pinned dosfstools4.2 mkfs.fat(8) man page documents sectors-per-track
rounding and the -g interface. USB images now select synthetic1/1 geometry
so the volume covers the exact partition; the legacy disk path and strict
validator are unchanged. No filesystem-tool implementation source was read.

The Linux oracle was invoked inside a container without a nested engine.
An explicit pre-staged userland root now supplies the same lsblk/blkid and
libraries copied from the existing Ubuntu container; default host staging
is unchanged. No package, privileged container or host engine socket is added.

## px75: NVMe, the desktops' disks (kernel/nvme)

No kernel's source: none of Linux's `drivers/nvme/`, `block/` or
`include/linux/nvme.h` (outside the uapi trees; the uapi
`linux/nvme_ioctl.h` was not needed: PAX serves no NVMe passthrough
ioctl), no BSD's `nvme(4)`, no SeaBIOS or EDK2 NVMe driver, no QEMU source
(`hw/nvme/`), no SPDK, no other driver of any kind. The specifications
were downloaded from NVM Express, Inc. on 2026-10-27 (sha256 below) and
read; QEMU's `nvme` device and the Linux guest were run as black boxes.
Permissively licensed kernels: none consulted.

| source | version | licence | how | used for |
|---|---|---|---|---|
| NVM Express Base Specification | 2.0c, 2022-10-04 (`NVM-Express-Base-Specification-2.0c-2022.10.04-Ratified.pdf`, sha256 `91cfd52a…`) | NVM Express, Inc. (public specification) | read: §3.1.3 (the controller properties: CAP's MQES, TO, DSTRD, CSS, MPSMIN; VS; INTMS; CC's EN, CSS, MPS, AMS, SHN, IOSQES, IOCQES; CSTS's RDY, CFS, SHST; AQA, ASQ, ACQ), §3.3.3.1 and Figure 87 (the submission entry: CDW0's opcode and identifier, NSID, PRP1, PRP2 and when PRP2 is a page or a PRP list), §3.3.3.2 and Figures 89-99 (the completion entry, SQHD, the status field's SC, SCT, DNR; the generic, command specific, media and path status names), §3.3.3.2.2 (the phase tag), §3.5.1 (the memory-based controller initialisation, step by step), §3.6.1 (a normal shutdown: CC.SHN 01b, CSTS.SHST 10b), §5.4 and §5.5 (Create I/O Completion and Submission Queue: QID, QSIZE, PC, IEN, CQID, Invalid Queue Size), §5.17 and Figure 275 (Identify: CNS 00h, 01h, 02h; SN, MN, FR, MDTS, VER, SQES, CQES, NN, VWC), §5.27.1.5 (Number of Queues), §7.1 (Flush) | kernel/nvme's whole bring-up, queues, commands, PRPs, statuses and shutdown; the boot line's fields |
| NVMe over PCIe Transport Specification | 1.0c, 2022-10-03 (sha256 `7b6d34e6…`) | NVM Express, Inc. | read: §3.1.2 (BAR0/BAR1 the properties; native-width or aligned 32-bit accesses; the doorbells at `1000h + (2y [+ 1]) × (4 << CAP.DSTRD)`), §3.2 (Create I/O CQ's interrupt vector), §3.4 (command processing), §3.5 (interrupts; pin-based behaviour, INTM), §3.8 (the class code 01h/08h/02h) | finding the controllers, the doorbells, the register widths, why INTMS bit 0 is set |
| NVM Express NVM Command Set Specification | 1.0c, 2022-10-03 (sha256 `8ec4272e…`) | NVM Express, Inc. | read: §3.2.4 and §3.2.6 (Read, Write: SLBA in CDW10-11, NLB 0's based in CDW12), §4.1.5.1 and Figure 97 (Identify Namespace: NSZE, NLBAF, FLBAS, NSATTR, the LBA formats' MS and LBADS) | a request's LBAs, the capacity in 512-byte sectors, the refusals of metadata and of blocks past 4 KiB |
| PCI Local Bus specification (the command register's memory, bus master and INTx-disable bits; the MSI and MSI-X capabilities' enable bits) | as px20 | PCI-SIG | the author's own knowledge, as px20 | kernel/nvme's `interrupts_off`, kernel/pci's `class_code` |
| QEMU's `nvme` and `nvme-ns` devices (`serial=`, `logical_block_size=`, `physical_block_size=`, `max_ioqpairs=`, `id=`, `bus=`, `nsid=`; `-device nvme,help`), blkdebug's `inject-error` (`event`, `errno`, `sector`, `once`) | 8.2.2 (Ubuntu 24.04, CI's and the rig's), 11.1.0 (hasu's own, `mqes=`) | GPL-2.0 (a program we run) | run, never read | the test controllers; what the controller answers: 1b36:0010, NVMe 1.4.0, "QEMU NVMe Ctrl", the firmware revision QEMU's version, MDTS 7, 256 namespaces, MQES 2047, a volatile write cache, 64 queue pairs; SeaBIOS and OVMF leaving it enabled; blkdebug's EIO answered as Unrecovered Read Error (2h/81h) |
| black-box Linux: hasu's installed 7.2.4 (NixOS) on the rig's QEMU 8.2.2 (q35, KVM), one or two NVMe controllers beside a virtio disk (`tools/linux-nodes --nvme`, the probes `user/elf/nodes.c` and `user/elf/nvme.c`, boreutils' `ls`, pelt as the shell; the nvme module and its chain loaded from the kernel's own modules) | — | GPL-2.0 (a program we run) | run, never read | every expected answer of `tests/mpx6-nvme` (recorded in `tests/mpx6-nvme.d/linux/`; the lane's measurements in `notes/px75/guest.sh`): nvme0n1 259:0 and its partitions nvme0n1p1 259:1, nvme0n1p2 259:2 beside vda's 254:N; every NVMe disk numbered before any partition; namespaces 1 and 3 named nvme0n1 and nvme0n2; two controllers numbered in PCI order, their minors in their probes' order (a race: three runs, three orders); /proc/partitions in registration order; the ioctls' answers for a namespace (BLKROTATIONAL 0, BLKGETDISKSEQ in disk order, HDIO_GETGEO 64 heads, 32 sectors, the capacity's cylinders, BLKSSZGET and BLKPBSZGET the namespace's block); a 4096-byte namespace's size in 512-byte units and no table for a 512-byte GPT; EIO for a read of a failing sector and 4096 of 8192 bytes across it; the bytes every write leaves |

## px75b — AHCI and disk identity

No kernel, firmware, emulator or driver's source was consulted. The FIS layouts
come from the publicly released Serial ATA 1.0a, **not SATA 3.x** (the current
SATA-IO specifications were not publicly retrievable). AHCI and ACS define the
controller and command behavior used here. Only the documents below and PAX's
own `kernel/{nvme,vblk,block,pci,procfs,files}` were read.

| source | revision / digest | sections read and use |
|---|---|---|
| [Serial ATA AHCI](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/serial-ata-ahci-spec-rev1-3-1.pdf) | 1.3.1; SHA256 `3bbd4b7fc7dbef60948f3e56575d860ffc02a4d3571a20cd757aa2b22fa8e56a` | §§3.1, 3.3 (registers), 4.2.1–4.2.3 (received FIS, command list/table, zero-based DBC), 10.1.2 (per-port initialization; global reset optional), 10.3 (ST/CR then FRE/FR), 10.4 (reset), 10.6.3 (BIOS ownership: 25 ms, at least 2 s when busy), 10.7 (interrupt masks) |
| [ATA Command Set 4, official T13 draft archived](https://web.archive.org/web/20181123105648if_/http://t13.org:80/Documents/UploadedDocuments/docs2017/di529r18-ATAATAPI_Command_Set_-_4.pdf) | ACS-4 revision 18, 2017-08-04; SHA256 `26aaf3ef3d34d890c4b471c3af653c999c5d96a9a4e705e345f442f911cc3da9` | §§7.11 (FLUSH CACHE EXT, may exceed 30 s), 7.13 (IDENTIFY DEVICE; words 10–19, 23–26, 27–46, 83, 100–103, 106, 117–118, 217), 7.21 (READ DMA EXT), 7.57 (WRITE DMA EXT); LBA48 and sector counts |
| [Serial ATA: High Speed Serialized AT Attachment](https://storusint.com/pdf/storage_protocols/sata/serialata10a.pdf) | 1.0a, 2003-01-07; SHA256 `be534520e6b28e4b122280c5943b24a6cec58b5796788b9f1f9437af90872940` | §§8.5.2, 8.5.3, 8.5.6, 8.5.8; H2D Register FIS 27h (five DWORDs, command bit, six LBA bytes and two count bytes), D2H Register FIS 34h, DMA Setup 41h, PIO Setup 5Fh |
| [PCI Local Bus Specification](https://lekensteyn.nl/files/docs/PCI_SPEV_V3_0.pdf) | 3.0, 2004-02-03; SHA256 `74d05cd79ae9cb1c38e89669c5f5735e521d7e209f03eef11168a5c2f6771019` | §6.2.2 (memory decode, bus master, INTx disable), §6.8.1.3 (MSI enable), §6.8.2.3 (MSI-X enable). The kernel performs initial system configuration, not per-command interrupt masking through PCI enable bits. AHCI GHC.IE and PxIE stay clear. |
| Intel 8254 programmable interval timer data sheet | as `kernel/timer` (the author's own knowledge) | the control word (channel 0, low then high byte, mode 2), the counter-latch command, mode 2's count from N down to 1 and its reload: px75b's `kernel/ahci_clock` (`count`, `now_ns`, `counting`: a counter that never changes over 100000 latched reads is a PIT that does not count), deleted at px76's merge, whose `kernel/clock` reads the PIT the same way as its last source |

Black-box references: QEMU 8.2.2 from Ubuntu 24.04 (`ahci`, `ide-hd`,
`blkdebug`, and q35's `pit=off` machine property for a machine whose PIT
does not count) and hasu's installed Linux kernel and modules in a QEMU guest,
never their source. `tests/mpx6-ahci.d/linux` holds that guest's recorded
answers; `meta` names its kernel and emulator. PAX's existing static probes
`user/elf/{nodes,nvme}.c`, the new bounded `user/elf/ahci.c`, pelt, boreutils'
`cat`, and the installer are run unmodified. `tools/linux-nodes` loads
`ahci` and `sd_mod` only from that kernel's own module tree. The same guest (hasu's 7.2.4,
through `tools/linux-blk`, which now loads `virtio_pci` and `ext2` where
that kernel has them as modules) wrote the file px84's high-offset row
reads past 2 TiB and read back what PAX wrote there through AHCI, and
through virtio and NVMe again (R-px75b-8).

## px76: firmware clocks, PCI MSI and the early framebuffer

No kernel, firmware, bootloader or emulator implementation source was read.
PAX's existing code and its specification citations were read; QEMU and OVMF
were executed as black boxes. The consulted specification sections were:

- [Limine protocol, revision 3a0526b7](https://github.com/limine-bootloader/limine-protocol/blob/3a0526b7/PROTOCOL.md):
  RSDP and EFI system-table request IDs and layouts, base-revision-6 virtual
  HHDM pointers, framebuffer pitch/masks, and boot-services memory reported
  as bootloader-reclaimable. Those pages are retained, not allocated as usable.
- [ACPI 6.5, chapter 5](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html):
  GAS, RSDP/XSDT checksums, FADT fields and MADT types 0, 1, 2, 4, 5, 9 and 10.
  [Chapter 4](https://uefi.org/specs/ACPI/6.5/04_ACPI_Hardware_Specification.html)
  supplies the 3.579545 MHz PM timer and PM1 sleep-control fields;
  [chapter 20](https://uefi.org/specs/ACPI/6.5/20_AML_Specification.html)
  supplies NameOp, RootChar, PackageOp, PkgLength and literal integers.
  S5 recognizes a unique literal package; it is not an AML interpreter.
- [UEFI 2.10, chapter 4](https://uefi.org/specs/UEFI/2.10/04_EFI_System_Table.html):
  the x64 system table's firmware vendor at byte 24 and revision at byte 32,
  still valid after ExitBootServices. No firmware service is called.
- [IA-PC HPET 1.0a](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/software-developers-hpet-spec-1-0a.pdf),
  §§2.3.4, 2.3.6, 2.3.8: capabilities, femtoseconds per tick, counter width,
  main-counter enable and the main counter. The period field's indexed
  specification excerpt was consulted; no HPET driver was read.
- [Intel SDM volume 3A](https://www.intel.com/content/dam/www/public/us/en/documents/manuals/64-ia-32-architectures-software-developer-vol-3a-part-1-manual.pdf),
  APIC timer and MSI formats (chapter 11 in the edition cited by kernel/apic):
  divide configuration, periodic LVT, initial/current counts, EOI, physical
  destination bits 19:12, vector bits 7:0, fixed delivery, edge trigger.
  Indexed specification excerpts and PAX's prior specification-derived APIC
  code were consulted. The planted level/deassert message sets data bit 15.
- PCI Local Bus 3.0 §6.8, MSI capability: control bit 7 selects the 64-bit
  address layout, bit 8 per-vector masks, bits 6:4 the allocated message
  count; data at capability+8 or +12. Consulted indexed excerpts of the
  [specification mirror](https://dokumen.pub/pci-local-bus-specification-revision-30-4950262536.html)
  (the full-page fetch returned HTTP 403), alongside PAX's existing PCI
  configuration mechanism. No PCIe implementation source was consulted.

QEMU 8.2.2's `qemu-xhci` exposes neither `msi` nor `msix` properties;
`nec-usb-xhci` exposes both. QEMU 11.1's `qemu-xhci` exposes both. Both
versions expose q35 `hpet` and `pit`. The explicit CI interrupt legs use
NEC's PCI identity; the default remains `qemu-xhci`. OVMF with 8 GiB RAM
and `opt/ovmf/X-PciMmio64Mb=65536` placed the xHCI BAR at `0x1000000000`.
VGA's `xres`, `yres`, `vgamem_mb` and Limine's matching `resolution` gave
3840×2160. A synthetic mapped framebuffer supplies the padded-pitch test;
that is not described as a padded GOP mode observed in OVMF.

The second half of px76 (the takeover from the Codex lane at `8cad05e4`)
consulted, beyond the sections above:

- Intel SDM volume 3A §11.11.1 (the message address: 0xFEE in bits 31:20,
  the destination ID in 19:12, RH and DM) and §11.11.2 (the message data:
  the vector in 7:0, the delivery mode in 10:8, level in 14, trigger mode
  in 15): `kernel/msi`, written from the sections alone. The MSI plant sets
  bit 15.
- Intel SDM volume 3A §11.12.1 (IA32_APIC_BASE's EN and EXTD: x2APIC
  mode, where the MMIO page is not decoded), Table 11-6 (the x2APIC
  registers' MSR addresses, 0x800 + the xAPIC offset / 16) and §11.12.5.1
  (the 32-bit x2APIC ID in MSR 0x802): `kernel/apic`'s MSR path (R-px76-7),
  and §11.5.4 with CPUID.06H:EAX bit 2 (ARAT: the timer runs in every
  C-state; without it it may stop in deep C-states, which PAX's HLT does
  not enter). kasumi's CPU lists `x2apic` and `arat` (its /proc/cpuinfo).
- ACPI 6.5 §4.8.3.3 (the PM timer's 3.579545 MHz, TMR_VAL_EXT): the clock's
  check that the HPET reads 5-20 ms across 35795 PM ticks before it is
  trusted; the HPET plant (COUNTER_CLK_PERIOD, HPET 1.0a §2.3.4, taken as
  nanoseconds) is refused by it on its own line. §4.8.3.6 (the reset
  register) for `kernel/user`'s description of `end_reset`.
- The Limine protocol's RSDP and EFI system-table responses: an address
  below the HHDM is now taken as physical and offset, so either reading of
  the pointer finds the table (Limine 12.9.1 at base revision 6 hands HHDM
  pointers, measured on both firmwares).
- px77a's note (`notes/px77a-the-smoke-stick.md`, PAX's own): trunk at
  `6ccfe3fe` stalls under OVMF with `-serial none` at `user: syscall star`,
  and `f1f8137b` alone reaches `login:`; 358 rendered boot lines on the
  live stick.

QEMU 8.2.2 and OVMF (Ubuntu's `ovmf` package), run as black boxes in the
`localhost/px80-ubuntu` container on kasumi (cores 12-15, TCG): `-device
ioh3420` (8086:3420) offers MSI's 32-bit layout with 2 messages, the layout
kasumi's AHCI has; `e1000e`, `intel-hda`, `edu`, `pci-serial`,
`pcie-root-port` and q35's own functions offer none of it (q35's ICH9 AHCI,
8086:2922, is 64-bit with 1 message); `nec-usb-xhci,msi=on,msix=off`
(1033:0194) is 64-bit with 16; QEMU's `nvme` (1b36:0010) has a 64-bit BAR0.

Measured on the same machines (`/mnt/steamlib/lanes/px76/measure.sh`, its `MEASURE` lines in
`runs/fw1b.log`, both firmwares unless named):

- OVMF already places QEMU's 64-bit BARs above 4 GiB by default: the NEC xHCI's BAR0 at
  `0xc020000000` and the NVMe's at `0xc020004000` with 256 MiB or 8 GiB of memory. With
  `opt/ovmf/X-PciMmio64Mb=65536` they move to `0x1010000000` and `0x1010004000`, whatever the
  memory (256 MiB, 1 GiB, 8 GiB). SeaBIOS places them below 4 GiB. So `--high-bar` names the
  window (64 GiB, the size class of kasumi's `0x485a200000`) rather than enabling anything.
- `-m 34G` boots on both firmwares in the container's 12 GiB (QEMU's memory is allocated as it is
  touched): 36,495,921,152 usable bytes on SeaBIOS, 36,453,502,976 on OVMF.
- OVMF's GOP gives no padded pitch: 1366x768 has a 5464-byte pitch, 1400x1050 5600, 1920x1080 7680,
  1024x600 4096 (width x 4 each time). SeaBIOS's VBE has no 1366x768 or 1024x600 mode (Limine falls
  back to 1024x768). F4's synthetic mapping stays the padded-pitch witness.
- `-machine acpi=off`: SeaBIOS supplies its own tables (an RSDT with FACP, APIC, HPET, MCFG, an
  SSDT and the DSDT), so its clock is still the HPET; OVMF leaves only its own XSDT and BGRT, no
  HPET table and no FADT, so the clock is the PIT (`clock: PIT 1193182 Hz`, the tick calibrated at
  62,195,356-62,208,113 Hz): the PIT-only machine is OVMF's.
- SeaBIOS on a PIT-less q35 leaves its `Booting from DVD/CD..` line unfinished (no newline), so a
  kernel's first line is glued to it; OVMF's boot is unaffected.
- `-cpu max,+x2apic` and `-cpu max,x2apic=on`: QEMU 8.2.2's TCG (CI's) refuses the bit (`TCG
  doesn't support requested feature: CPUID.01H:ECX.x2apic [bit 21]`) on both firmwares, so
  kmain_metal's x2apic leg stops by name (`FAIL METAL x2APIC offered by CPUID`) and kernel/apic's
  MSR path has no QEMU witness on these machines (`runs/x2probe.log`).

## px77d — the metal triage

- **Intel SDM vol. 3A §2.5** (CR4.MCE: with it clear a machine check shuts the processor down), **§3.4.5 and §7.2**
  (code, data and 64-bit TSS descriptors; the 64-bit TSS, its IST1 at byte 36 and the I/O map base at 102),
  **§6.10-§6.14** (the IDT, 64-bit interrupt gates, the IST, the frame an exception pushes, which vectors push an
  error code; a vector past the IDT's limit raises #GP naming it), **ch. 15** (IA32_MCG_CAP 0x179, IA32_MCG_STATUS
  0x17A, IA32_MCi_STATUS 0x401 + 4i, IA32_MCi_ADDR 0x402 + 4i, VAL bit 63, ADDRV bit 58), **§11.11-§11.12**
  (IA32_MTRR_DEF_TYPE 0x2FF, IA32_PAT 0x277), **§11.11.9** (a large page over two MTRR types is undefined: the hazard
  table's H5); **vol. 2** (CPUID leaves 0, 1 and 16H, RDMSR, RDTSC, LGDT, LIDT, LTR, MOV CR). `boot/triage.S`,
  `kernel/triage`.
- **Limine's protocol** as `docs/BOOT.md` records it (the executable command line, framebuffer, HHDM and memory map
  responses' layouts; the machine state at entry: an empty IDT, CR4 beyond PAE clear). Limine's answer to an entry
  with no `cmdline:` was measured, not read: a pointer to a NUL in its own bootloader-reclaimable image
  (`notes/px77d/logs/cmdprobe.txt`).
- **clef's mnemonic table** (`wolffe-lang/clef` at `b71b43f4`, the org's own assembler, `src/x86table/rows.lu` and
  `aliases.lu`): `boot/triage.S` uses only mnemonics and operand forms it lists, for `tests/kernel-as` K5.
- **QEMU 8.2.2 and OVMF as black boxes** (`info pci`, `-device …,help`, `info registers`, `x`, `screendump`): no
  display device OVMF drives gives a 64-bit framebuffer BAR, so the target machine's framebuffer at 256 GiB is not
  reproducible here (`notes/px77d-the-metal-triage.md`).
- **The fix** (`kernel/interrupts`' `early`, `kernel/{idt,gdt}`, `boot/isr.S`): Intel SDM vol. 3A §6.7 (NMI
  handling and blocking until IRET), §6.14.5 (the IST), §11.5.1 (the LVT, LINT1 as an NMI line), §11.11.2 (an MSI's
  data, delivery mode 100b: NMI), ch. 15 (the banks a machine check prints: IA32_MCi_MISC at 0x403 + 4i, MISCV bit
  59); the PC's NMI status port 61h (bit 7 SERR#, bit 6 IOCHK), as the PCH datasheets name it (NMI_SC).
- **QEMU's NMI paths, measured as a black box**: `inject-nmi` arrives through LINT1, which Limine hands over masked
  (`info lapic`); the gdb stub's physical-memory mode (`Qqemu.PhyMemMode:1`) writing 0x400 at 0xFEE00000 is an MSI
  with delivery mode NMI under KVM, lost under TCG; the monitor's `mce` injects a machine check under either
  (`tests/mpx6-nmi.d/inject.py`).
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source.

## px85 — the flakes

- **IA-PC HPET 1.0a** (the same Intel document px76 cites; read again, sha256 `93d98386…` of the PDF as fetched
  2026-11-01): §2.2 (the minimum recommended implementation: the drift `+- .05 % (500 ppm)` over any interval of
  1 ms or more, `+- .2 %` within 100 us), §2.3.4 (COUNTER_CLK_PERIOD at most 10^8 fs), §2.4.1 rule 1 (accurate to
  within 0.05% over any 1 ms period) and rule 2 (up to 2 ticks early or late within 100 us). `kernel/clock`'s bound,
  R-px85-1: 1% of the measured PM interval.
- **ACPI 6.5** [chapter 4](https://uefi.org/specs/ACPI/6.5/04_ACPI_Hardware_Specification.html) §4.8.2.1 (the PM
  timer "provides an accurate time value", a 24- or 32-bit count of a 3.579545 MHz clock; no tolerance is given) and
  §4.8.3.3 (TMR_VAL, TMR_VAL_EXT): the window's 35795 ticks, the 24-bit wrap at 4.69 s behind the 2 s bound.
- **QEMU 8.2.2 as a black box**: the HPET and the PM timer keep counting through a host stall of the vCPU, while
  the guest's LAPIC ticks coalesce (F8's transcripts from CI run 41153232393 and from `tests/mpx6-firmware.d/stall`:
  the guest's repeat stamps and its clock line).
- **QMP** (QEMU's documented machine protocol): `memsave` of boot/isr.S's `pax_tick_count` to hold the repeat row
  for 100 guest ticks; `input-send-event` for the press and the release.
- **git's documented options** (`git-config(1)`: `http.lowSpeedLimit`, `http.lowSpeedTime`) and the error words
  git and curl print, as observed (pax#259's `curl 56 Recv failure`; pax#517's first attempt's `curl: (22) The
  requested URL returned error: 403` on a release download) and as the selftest's local `file://` fetch prints them;
  curl's documented options (`--speed-limit`, `--speed-time`) and exit codes for `--url`; `tools/fetch-retry`.
- **The pipe shape** (pax#256): POSIX's awk `exit` and SIGPIPE on a write to a closed pipe, as px78b measured them
  (`notes/px78b-the-one-word-confirmation.md` §4); no awk's or nm's source.
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source.

## px88 — fork for musl, and getrusage

- **The man pages** (the Linux man-pages project, as published): fork(2) (the child's 0 and the parent's pid, the
  copied memory, the duplicated descriptors and their shared open files, the dispositions and the mask kept, the
  pending set emptied, "the child's resource utilizations … reset to zero"), vfork(2), clone(2) (fork as
  `clone(SIGCHLD, 0)`), execve(2), wait(2) and wait4(2) (the rusage a wait fills, SIGCHLD set to SIG_IGN),
  getrusage(2) (the three `who`s, every field, which Linux leaves unmaintained, RUSAGE_CHILDREN's largest child and
  its waited-for descendants), posix_spawn(3), pthread_create(3), sigaction(2), signal(7), fcntl(2), pipe(2),
  lseek(2), nanosleep(2), sched_getaffinity(2).
- **POSIX.1-2024**: XSH fork, vfork's rationale, _Exit, execve, waitpid, posix_spawn and
  posix_spawn_file_actions_adddup2, getrusage and `<sys/resource.h>`, sigaction, sigprocmask, sigpending,
  pthread_create, sched_yield.
- **The syscall table** (`arch/x86/entry/syscalls/syscall_64.tbl`: 57 fork, 58 vfork, 98 getrusage, as pax#175
  and pax#185 cite them); the `who` values (RUSAGE_SELF 0, RUSAGE_CHILDREN -1, RUSAGE_THREAD 1) as the packaged
  musl passes them, seen in the exploration probe's calls; `struct rusage`'s layout from getrusage(2)'s field list
  and the x86-64 psABI's sizes (two `struct timeval`s of two longs, then fourteen longs: 144 bytes, as
  kernel/process's wait4 already took); `include/uapi/asm-generic/signal-defs.h` for SA_NOCLDWAIT (0x2), the flag
  that, as SIG_IGN for SIGCHLD does, keeps a parent from holding zombies (wait(2), sigaction(2)).
- **The Intel SDM**: vol. 2B RDTSC, vol. 3B §18.17 (the time-stamp counter, its constant rate on the processors
  that have one): the scheduler's cycles, converted against kernel/clock's nanoseconds.
- **Black-box Linux** (hasu's kernel, from a rootless container, `notes/px88/linux/`): the exploration probe's
  numbers (`explore.c`), and `strace -f` of musl's `fork`, `vfork` and `posix_spawn` (which system calls each
  makes), and the two witnesses' transcripts (`tests/mpx5-forks`'s Linux side).
- **musl** only as Ubuntu 24.04's packaged binaries (`musl`, `musl-dev`, `musl-tools`: `musl-gcc`), used to build
  the witnesses; never musl's source, glibc's, a BSD's or any kernel's.
- No Linux source; no other kernel's, libc's or firmware's source.

## px90 — den on PAX (/bin/den, and /bin/git a link to it)

- **den at its pin** (`wolffe-lang/den` `13bc2caa`, the org's own, GPL-3.0-only): its README (the commands, the
  limits, "argv[0] is available since wolf 0.2.36 and den does not read it yet", the editor's handling),
  `docs/MAP.md`, `wolf-toolchain.toml` (wolf 0.2.36, lupin 0.1.58, wolf-std `78b9d3cb`), `tools/mkden` and
  `tools/build` (built through as they are, never edited), `tools/lib-toolchain.sh` and `tools/fetch-toolchain`
  (what a build needs beside wolf: the pinned lupin, the std at its commit), `tools/environment.py` (the pinned
  environment the typed session reproduces), and a census of the calls `src/` makes into the OS (no
  `std.process`: den runs no editor, pager or hook). No other part of den's source was read for this lane.
- **den as a black box**: its answers on Linux (the dry run of `user/console/den.keys`, the session's Linux side,
  `tests/mpx6-install.d/den.py`'s Linux steps) and at a pseudo-terminal (`script(1)`): the zone it reads only
  from `$TZDIR/$TZ` (R-px90-2), the `history decorations` refusal at a terminal and `--no-decorate`.
- **git**, never its source (den's clean room): the runner's or the container's `git` reads the repositories PAX
  wrote (`fsck --full`, `rev-list`), run, never read.
- **RFC 8536** (TZif), as px26's `tools/mkzone` already cites it: the zone file the images now also carry at
  `/usr/share/zoneinfo/UTC`.
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source; no Git source.

## px87 — the console on metal

- **The GDB remote serial protocol** (GDB's manual, "Remote Protocol": the packet framing and checksum, `?`, `g`,
  `m`, `c`, `k`, `QStartNoAckMode`, `Z1`/`z1` hardware breakpoints and `Z3`/`z3` read watchpoints, the `T` stop
  reply and its `rwatch`/`watch` field): `tests/mpx3-screen.d/readwatch.py`, V7's witness. **QEMU 8.2.2 as a black
  box**: its gdb stub under TCG accepts one read watchpoint of the whole 4,096,000-byte framebuffer and stops after
  each guest load from it; the stop reply names the watchpoint's first byte, not the byte read (measured, px87's
  `probe-rw` runs).
- **QMP** (QEMU's documented machine protocol): `memsave` of boot/io.S's `pax_serial_log` and its count, `send-key`
  to the USB keyboard, `screendump`: `notes/px87/stick/qual.py`, the stick's kasumi-shaped leg.
- **FIPS 180-4** (Secure Hash Standard, August 2015): §4.1.2 (the six functions), §4.2.2 (the 64 constants), §5.1.1
  (the padding), §5.3.3 (the initial hash value), §6.2.2 (the computation): `kernel/identity`'s SHA-256 of the file
  Limine loaded, checked against `sha256sum` of the same ELF by `tests/mpx3-console` T6.
- **The Limine Boot Protocol**, `PROTOCOL.md` (limine-protocol `3a0526b7`, the copy px15 and px19 fetched, sha256
  `9e69fdd0…`): the Executable File Feature (id words `0xad97e90e83f1ed67, 0x31eb5d1c5ff23b69`, the response
  `{revision, executable_file}`) and `struct limine_file` (`address`, 4 KiB aligned; `size`): `boot/start.S`'s
  eleventh request, `kernel/boot_info`'s `exe_file_addr` and `exe_file_size`.
- **The ELF-64 object format** (the System V gABI: the file header's `e_phoff`, `e_shoff`, the section headers'
  `SHT_SYMTAB` and `sh_link`, `Elf64_Sym`, `PT_LOAD`'s `p_offset`/`p_vaddr`/`p_filesz`): `tools/build-kernel`'s
  step 4, which writes the commit at `pax_kernel_commit`'s file offset.
- **The Intel SDM** vol. 2 (RDTSC; REP MOVS and its use of RSI, which V7 reads at a stop inside `pax_fb_copy`).
- **reboot(2)** (LINUX_REBOOT_CMD_POWER_OFF and the EPERM refusal), **reboot(8)** (`reboot`, `halt` and `poweroff`
  as one program), **errno(3)** (the texts of EPERM, EINVAL, EFAULT and EACCES), **open(2)** (EACCES): `user/elf/
  reboot.S`, `user/install/inventory.lu`. **Ubuntu 24.04's busybox-static 1.36.1** (user/busybox.pin's, by
  digest) run black-box as uid 1000 in a rootless container (`notes/px87/linux/measure-reboot.sh`, its output
  `reboot-as-user.log`): `reboot -f`, `poweroff -f` and `halt -f` each print `<name>: Operation not permitted` and
  exit 1. The image has no systemd `reboot`, so none was measured.
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's, debugger's or driver's source.

## px96 — the quiet console

- Nothing new consulted. `close` (3), `write` (1) and `exit` (60) are the numbers px09 read in `syscall_64.tbl`
  and PAX already uses (`kernel/user`'s `SYS_CLOSE`, `SYS_WRITE`); EBADF (9) and EFAULT (14) are px09's row from
  the uapi errno headers (`kernel/user`'s `NEG_EBADF`, `NEG_EFAULT`); Limine's entry key `cmdline` is px15's row
  (`tests/mpx3-user.d/limine-quiet.conf`, as `boot/limine-initramfs-quiet.conf`).
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source.

## px89 — the wire on metal: a DHCP client, then the I225-V

No kernel, firmware, driver, hypervisor, DHCP client or server source was
read: no Linux `igc`/`igb`/`e1000e`, no FreeBSD `em`/`igc`, no QEMU device
model, no dnsmasq, ISC, busybox or systemd-networkd source. `kernel/dhcp`,
`kernel/gbe`, the changes to `kernel/net`, `kernel/netd`, `kernel/ip`,
`kernel/arp` and `kernel/udp`, `tools/pcap-dhcp`, `tools/dhcp-wire`,
`tools/mkwire`, `user/wire.sh`, `user/net/netstate.c` and
`user/net/tcpprobe.c` are this project's own, written from the documents
below and the black-box runs in `notes/px89/blackbox.txt`.

| source | version | consulted for |
|---|---|---|
| RFC 2131, Dynamic Host Configuration Protocol | March 1997 | read: the message format (§2), the client states and their transitions (§4.4, figure 5), retransmission and backoff (§4.1: 4 s, doubled to 64 s, ±1 s), the BROADCAST flag (§4.1), SELECTING's REQUEST with 50 and 54, RENEWING's unicast and REBINDING's broadcast REQUEST with ciaddr (§4.3.2, §4.4.5), T1/T2 defaults and the retransmission there (half the time left, 60 s at least), NAK and expiry back to INIT, option overload (§4.1) |
| RFC 2132, DHCP Options and BOOTP Vendor Extensions | March 1997 | read: options 1, 3, 6, 50, 51, 52, 53, 54, 55, 56, 58, 59, 61, the pad and end options, the magic cookie |
| RFC 951, Bootstrap Protocol | September 1985 | read: the BOOTP message layout (op, htype, hlen, hops, xid, secs, the four addresses, chaddr, sname, file) |
| RFC 1542, Clarifications and Extensions for BOOTP | October 1993 | read: the 300-byte least message (§2.1) |
| RFC 950, Internet Standard Subnetting Procedure | August 1985 | knowledge: the classful mask a client assumes when a lease names none |
| resolv.conf(5), the man-pages project | 6.x | read: `nameserver` lines, three at most (MAXNS) |
| Intel 82576EB Gigabit Ethernet Controller Datasheet | rev 2.63, December 2011 (Intel's public URL, through the Internet Archive; sha256 in `notes/px89/datasheets.sha256`) | read: §4.5 initialisation, §7.1.4-7.1.5 the legacy and advanced receive descriptors, §7.2.2.1 the legacy transmit descriptor, §7.3 interrupts (§7.3.1 the cause mapping in legacy, MSI and MSI-X mode, §7.3.2 the registers, §7.3.3 MSI-X), §3.5.2.2.1 and §8.2.4 MDIC, §3.5.4.3 the copper PHY's link, §3.5.7.8.3.16 the PHY's MDIO address, §8.25.1-8.25.2 PCTRL and PSTATUS, §8.1.3-8.1.4 the register and MSI-X BAR summaries, §8.2.1-8.2.2 CTRL and STATUS, §8.8 ICR/IMS/IMC/EICR/EIMS/EIMC/IVAR/GPIE, §8.10 RCTL, SRRCTL, RXDCTL, §8.12 TCTL, TXDCTL |
| Intel Ethernet Controller I210 Datasheet | 333016 rev 3.7, January 2021 (cdrdv2-public.intel.com) | read: the same sections, side by side with the 82576's (they agree on everything `kernel/gbe` uses); CTRL.RST as the port reset, STATUS.PF_RST_DONE, RAH.AV |
| Intel Ethernet Controller I225/I226 Datasheet | 596659 rev 2.6, February 2022 | read: the device id table (§5.1.1.8), RAL0/RAH0 loaded from the NVM, the registers it names in chapter 6 (VLAN: CTRL.VME, RCTL.VFE, VET, legacy and advanced transmit descriptors). It has no register map; Intel's I225 software manual is not public and was not read |
| PCI Local Bus 3.0 | 3.0 | as px20: the command register's memory, bus-master and INTx-disable bits, the status register's Interrupt Status bit (3); §6.8.2 MSI-X: the capability's Message Control (enable, function mask), Table Offset/BIR, the table entry (address, upper address, data, vector control) |
| QEMU 8.2.2 (Ubuntu 24.04's), `-netdev user`'s DHCP server; dnsmasq 2.91 | black box | run: what each answers each client message (`notes/px89/blackbox.txt`); never read |
| QEMU 8.2.2's `-device igb` | black box | run: what its registers read back after kernel/gbe's writes, its link after CTRL.RST, which interrupt it sends (none by INTx or MSI; MSI-X vector 0 yes), `notes/px89/blackbox.txt` §5; its device model never read. Its documentation page (docs/system/devices/igb) was read and says nothing of interrupts |
| kasumi's CachyOS 7.3.0 | black box | run, read only: `lspci -nn`, `lspci -v`, `/sys/class/net`, `ip -br addr`, `ip route`: the I225-V's PCI id, BARs, MAC and link |
| Linux man-pages (man7.org): execve(2), execveat(2), credentials(7), setuid(2), setresuid(2), capabilities(7), prctl(2), PR_SET_NO_NEW_PRIVS(2const), PR_GET_NO_NEW_PRIVS(2const), PR_SET_DUMPABLE(2const), proc(5), proc_pid(5), proc_sys_fs(5), ptrace(2), getauxval(3), mount(8), chmod(2) | man-pages, as served 2026-11-06 | read | the set-ID rules of `execve` (the file's owner and group, S_ISGID with group execute, a script's bits ignored, `nosuid`, `no_new_privs`, a traced exec), AT_SECURE, dumpable and `/proc/<pid>` ownership, `PR_SET_NO_NEW_PRIVS`'s arguments | `kernel/cred`, `kernel/process`, `kernel/files`, `kernel/tree`, `kernel/user`, `kernel/procfs`, `user/elf/sid.c` |
| Ubuntu 24.04 (noble) manual pages sudo(8), sudoers(5), su(1) (manpages.ubuntu.com) | sudo 1.9.15p5 | read | the command's options and the policy file's grammar, for the subset `user/sudo` implements; the default `env_keep` and `env_check` lists | `user/sudo`, `notes/px103/ctnamed.txt` |
| Ubuntu 24.04's `sudo` 1.9.15p5-3ubuntu5.24.04.4 and `su`, in a throwaway container with no network | black box | run: every message, status, environment and log line of `notes/px103/sudo-ct.sh`, recorded in `notes/px103/ubuntu.txt`; never read | `user/sudo`, `tests/mpx5-sudo` |
| Linux 7.2.4 (a distribution kernel image, bzImage sha256 `37a40a926373f3714f12e883fc37fe195704a56a259bee7381e5cdb0d8db3396`) booted under QEMU with `user/elf/sid.c` as init | black box | run: every row of `tests/mpx5-sudo.d/linux/sid.txt` (`notes/px103/record-sid.sh`); fs.suid_dumpable is the kernel's default 0 | `tests/mpx5-sudo` |

## px106 — passwords

No implementation of login, passwd, su, sudo, shadow-utils, util-linux, PAM, any libc or any crypt was read; Ubuntu's
programs were run as black boxes only, and the hash is the org's own wolf-std.

| Source | Version | Use | Where |
|---|---|---|---|
| wolf-std's `std.x.crypto.passwd` and `std.x.crypto.scrypt` (sc80: RFC 7914 scrypt in crypt(5)'s `$7$` form) | sc80's branch `2411d868` (the development pin; the records at its merge) | the org's own: its surface (`cost`, `gen_salt`, `hash`, `verify_capped`, `parse`), named in `user/auth/pwhash.lu` alone | `user/auth` |
| passwd(1), passwd(5), shadow(5), login(1), login.defs(5), su(1), sudo(8), sudoers(5), termios(3), crypt(5) | Ubuntu 24.04's (noble) | knowledge: the documented options, the shadow file's nine fields and its `!` and `*`, LOGIN_RETRIES, LOGIN_TIMEOUT, ENV_PATH, `timestamp_timeout`, listpw and verifypw, the `$7$` prefix; every behaviour was then measured on the black boxes below | `user/auth`, `user/passwd`, `user/login`, `user/su`, `user/sudo` |
| Ubuntu 24.04's `login` and `passwd` 1:4.13+dfsg1-4ubuntu3.2, `su` (util-linux 2.39.3-9ubuntu6.6), `sudo` 1.9.15p5-3ubuntu5.24.04.4, `mkpasswd` (whois 5.5.22), libcrypt1 1:4.4.36-4build1, in a throwaway container with no network (`notes/px106/Containerfile`) | black box | run on a pseudo-terminal: every prompt, message, status and delay of `notes/px106/auth-ct.sh` (the typed sessions of `tests/mpx5-sudo.d/*.keys`), /etc/shadow's mode and lines, `passwd -S`'s format, the sudo timestamp's place and mode, the log's lines; Ubuntu's crypt verifying the `$7$` strings PAX makes; never read | `user/*`, `tests/mpx5-sudo`, `notes/px106/named.txt` |

## px97 — the latest pins

The org's own trees, read only where a pin needs them: each one's `wolf-toolchain.toml` at its pin and at its trunk
head, its log between the two, and the paths of `src/` the log names, to say in the pin what moved. boreutils
`ff5396ad`, lope `d65bb03c`, lobo `64e7339d` (`src/main.lu`'s worker reload) and, read again on 2026-11-06, `39788b86` (its admission counters and per-drive TIME_WAIT settling), scent `eb888dfc` (`src/re`,
`src/reader`), aspen `096245c8` (`src/zone`, `src/clock` retired), den `584b18a3` (its README's wire and config rows),
yew `1218169e` and `2eb9cb9b` (read again on 2026-11-06), wolf-std `3111d39f` and wolf-interp's `v0.1.59` (`CHANGELOG.md`, `vendor/upstream/PIN`,
`rust-toolchain.toml`). The release archives and the source archives were read by digest, each twice. The published
lupin musl binary was checked by its ELF header (ET_EXEC, no PT_INTERP, no PT_DYNAMIC) and never run outside a
container. pelt `301e25e0` (`src/sh/main.lu`'s and `src/sh/edit.lu`'s friendly default, and `src/sh/edit_prompt.lu`'s
prompt) and clef `900bdf0a` were read for the pins this pass leaves where they were. No other implementation's
source; no kernel's, firmware's or driver's.

## px99 — wolf lsp on PAX

- **The program under test**, read as a program: wolf-lang's `crates/wolf_lsp` and the driver's `lsp` entry at the
  `v0.2.36` tag (`5adf3d91`, `user/wolf.pin`'s), and the `lsp-server` 0.10.0 crate's stdio transport and framing
  (its reader, writer and dropper threads; `Content-Length` headers). wolf-lsp's `lspconf` scripts and recorded
  transcripts at the same compiler pin: `transcripts/diagnostics/overlay-unsaved.jsonl`'s `initialize` answer is
  the capabilities `tests/mpx5-lsp.d/rows.py` holds.
- **An editor's client**, read for how it starts and watches a server: sagitta's `src/mod/lsp/client.c` (the
  `wolf` row: argv `wolf lsp`) and `src/edit/job.c` (three pipes and an exec-status pipe, `fork`, `setpgid`, the
  read ends non-blocking, a group kill), the C editor yew ports.
- **The LSP 3.17 specification**: the base protocol's framing, the lifecycle (`initialize`, `initialized`,
  `shutdown`, `exit` and its exit code), `textDocument/didOpen`, `didChange` (full text), `publishDiagnostics`.
- **The man pages**: pipe(2), fork(2), execve(2), dup(2), poll(2), wait4(2), setpgid(2), kill(2), sigaction(2)
  (SA_RESTORER, SA_NOCLDSTOP), signal(7) (SIGPIPE, EPIPE), clock_gettime(2); the uapi headers' numbers and layouts
  (`asm/signal.h`, `asm-generic/poll.h`, `asm-generic/fcntl.h`, `linux/time.h`): `user/elf/lspc.c`.
- **Black-box behaviour of Linux**: the same client and server under `strace -f` (strace 6.8, Ubuntu 24.04) for the
  calls the server makes, and every session's transcript in a throwaway container (`tools/linux-tree`).
- No kernel change. No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source; no
  libc's, editor's or LSP library's source but the program under test's transport.

## px100 — den's remotes on PAX (file:// through two wrappers, git:// through den daemon)

- **den at its pin** (`wolffe-lang/den` `584b18a3`, the org's own, GPL-3.0-only): its README's "Commands implemented
  so far" and "Wire protocols and transport bounds" (the supported command forms, the bare receive-pack, the
  one-connection loopback daemon and its `git-daemon-export-ok`, the 30-second TCP deadlines), and its
  `src/transport/channel.lu` (file:// runs `$DEN_UPLOAD_PACK` or `$DEN_RECEIVE_PACK`, else `git-upload-pack` or
  `git-receive-pack`, with the repository's path as the only argument, `GIT_PROTOCOL=version=2` in its
  environment), `src/wiregit/command.lu` (`upload-pack PATH`, `receive-pack PATH`, `daemon [--enable-receive-pack]
  BASE PORT`), `src/wiregit/daemon.lu` (listen, `port N`, one accept) and `src/wiregit/service.lu`. Its open
  issues den#49 (status with an upstream) and den#52 (a plain local path) as the limits they name.
- **wolf-std and wolf's runtime** (the org's own): `std/process` (a bare program name is found on PATH, a missing
  one is `start`'s `not_found`), `std/net` (`set_deadline`, `set_listener_deadline`), and `wolf_rt`'s `net.rs`
  (non-blocking sockets parked in poll against the deadline, `SO_REUSEADDR` set before `bind`): what den asks of
  the kernel.
- **pelt at its pin** (`4683b3f5`): its README's friendly mode, opt-in at that pin.
- **den as a black box** on Linux: the remote session's Linux side and its dry runs (`tools/linux-tree` in a
  throwaway container with no network but its loopback), as root and as uid 1000.
- **git**, never its source (den's clean room): the container's `git` reads the repositories PAX wrote on the ext2
  disk (`fsck --full`, `rev-parse`), run, never read.
- PAX's own `kernel/kmain_console.lu`, `kernel/kmain_session.lu`, `kernel/socket`, `kernel/tcp`, `kernel/ip` and
  `kernel/netd` (which kernel starts the network stack and what a never-started stack answers), and px56's note on
  `#!` and exec from the tree.
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source; no Git source.

## px102 — tracing

- Linux man-pages 6.7: `ptrace(2)`, `wait(2)` (including waitid),
  `proc_pid_mem(5)`, `proc_pid_status(5)`; binary-only gdb/strace evidence
  and the no-libc Linux transcripts under `notes/px102/` and `tests/mpx5-trace.d/`.
- [Intel SDM, revision 090](https://cdrdv2-public.intel.com/874240/325462-090-sdm-vol-1-2abcd-3abcd-4.pdf):
  volume 2's SYSCALL/SYSRET; volume 3A's gate privilege checks and #BP;
  volume 3B 20.2 (DR0–DR7) and 20.3.1.4 (single stepping). #DB uses a
  dedicated IST, and a user frame is copied before it can be parked.
- System V AMD64 psABI draft 0.99.6, A.2.1, the syscall register convention.
  No other operating system's kernel, firmware or driver source and no
  debugger source was consulted.

## px105 — the networked console

- **RFC 2131, RFC 2132 and resolv.conf(5)**, as px89 read them: nothing new of the protocol; the static line writes
  `/etc/resolv.conf` as a lease does (one `nameserver` line a server, three at most).
- **Intel's public 82576EB and I210 datasheets** (px89's, by digest in `notes/px89/datasheets.sha256`): STATUS.LU
  (bit 1), read at the call for `link()`. No other register is touched.
- **QEMU's documentation** (its manual and the monitor's `help`, never its source): `-S`, `-chardev socket,…,server=on`
  and `-mon` for a second human monitor, `set_link`, `info network`, and the user network's 10.0.2.2 as the host's
  loopback. How QEMU 8.2.2's igb answers `set_link` before and after `cont` was measured, black box
  (`notes/px105/probe1.txt`, `probe2.txt`).
- **den at `ac2332bf`** (the org's own, its smart-HTTP transport): its README's `--tls-roots`/`DEN_TLS_ROOTS` and
  `GIT_DIR`, `src/http/url.lu` (an address literal is a host), `src/http/tls.lu` (roots, `/dev/urandom`, the UTC
  clock), and `tools/http-git-test.py`, whose `Server` (OpenSSL's `s_server` in front of git's `http-backend`) the
  https row loads from den's own tree and runs, never copies.
- **wolf-std at `d4a4d4c`** (the org's own): `std/x/tls/cert`'s `san_matches` and `check_hostname` (dNSName only, so
  the fixture's leaf names the address the guest dials as a dNSName), and `std/net`'s `connect` (an address string to
  the host).
- **git and OpenSSL** as black boxes in the lane's container and on the runner: the fixture's repository, its
  `http-backend`, and its PKI made as den's rows make theirs.
- PAX's own `kernel/kmain_console.lu`, `kmain_session.lu`, `kmain_sockets.lu`, `kernel/net`, `kernel/gbe`,
  `kernel/dhcp`, `kernel/netd`, `kernel/clock` and `kernel/identity` (the bring-up, the waits and the boot line),
  and `tests/mpx4-dhcp`, `tests/mpx4-igb`, `tests/mpx5-den`, `tools/dhcp-wire`, `tools/pcap-dhcp`, `tools/mkden`.
- No Linux source; no other kernel's, firmware's, bootloader's, emulator's or driver's source; no DHCP, HTTP or TLS
  implementation's source; no Git source.

## px127 — names from an on-box build (recvmsg on a datagram socket)

- **recvmsg(2), udp(7), socket(7)** (the Linux man-pages project's text, as published): `struct msghdr`, the
  value-result `msg_namelen`, `msg_controllen` and `msg_flags`' MSG_TRUNC, the iovec cap. What Linux answers in each
  case was measured black box with `user/net/dgramopts.c`'s recvmsg rows, run on Linux; what musl's resolver asks of
  the kernel, by strace of a program the dev image's own compiler built, on Linux (`notes/px127/probes.txt`). No C
  library's source, no kernel's source.
- **hosts(5)**: the workaround's line; measured black box on Linux and on PAX that both C libraries read the file
  before DNS and make no socket for a name it holds.

## px104 — push from the console (burrow as ssh, the root set, the resolver's calls)

- **ip(7), udp(7), sendmmsg(2), socket(7)** (the Linux man-pages project's text, as published): IP_RECVERR's
  int at SOL_IP and the error queue it names (`MSG_ERRQUEUE`), FIONREAD on a datagram socket (the next datagram's
  length, 0 with none), and sendmmsg's vector (`struct mmsghdr`, its `msg_len`, `vlen` capped at UIO_MAXIOV, the
  count sent, an error after the first message not reported). What a C library's resolver asks of them was read
  black box, by strace of den and burrow on Linux and by strace's fault injection giving PAX's old answers
  (`notes/px104/probes.txt`); no C library's source was read.
- **hosts(5)** and **nsswitch.conf(5)**: /etc/hosts' lines, and the order the C library reads it and DNS in with no
  nsswitch.conf (files first), measured black box (`notes/px104/probes.txt`); PAX ships no nsswitch.conf.
- **RFC 1035** (sections 4.1 and 4.2.1: the message, the question, an A record), **RFC 2308** (NODATA: NOERROR with
  no answer) and **RFC 4343** (names compare case-insensitively), for `tools/dns-fixture`.
- **RFC 7468** (section 2: the PEM certificate's textual encoding), for `tools/mkroots`' decoder; OpenSSL's
  `x509 -outform DER` as a black box to cross-check it.
- **The root set**: curl's extract of Mozilla's root store, `https://curl.se/ca/cacert-2026-10-20.pem` (sha256
  `796f1389bfea13c0ed78f663b765baaff54a508e5483786bd6ece73c5e3e3cbe`, read twice, curl's published `.sha256` the
  same; 118 certificates), the certificate data Mozilla publishes as NSS's certdata.txt under the **Mozilla Public
  License 2.0**; curl's page `https://curl.se/docs/caextract.html` for its provenance and dates. PAX ships it,
  converted, as `/etc/ssl/certs/ca-roots.der` (`user/roots.pin`).
- **GitHub's published host key**: the `github.com ssh-ed25519` line and its SHA256 fingerprint, as GitHub's meta API
  and its "GitHub's SSH key fingerprints" page publish them, taken from burrow's `ci/github-known-hosts` at
  `0d98ce9`, whose `docs/SOURCES.md` records both documents by digest.
- **burrow at `0d98ce9`** (the org's own): its README (the CLI, `~/.ssh/config`'s keys, the refusals by name, the
  static build), `tools/build`, `tools/lib-toolchain.sh` (WOLF_BIN, LUPIN_BIN, WOLF_STD), `src/config` (the
  known_hosts files it reads: `UserKnownHostsFile`, `~/.ssh/known_hosts` and `known_hosts2`, no /etc/ssh file),
  and `notes/bw03-den-over-burrow.md` ("For the px lane").
- **den at `ac2332bf`** (the org's own): `src/transport/ssh.lu` and `channel.lu` (the ssh argv; `ssh` from PATH, no
  GIT_SSH or core.sshCommand; the service program from DEN_UPLOAD_PACK or DEN_RECEIVE_PACK, git-upload-pack and
  git-receive-pack from PATH when unset), `src/http/auth.lu` (DEN_HTTP_TOKEN, the `Token:` prompt with no echo),
  `src/http/tls.lu` (DEN_TLS_ROOTS), its README's smart-HTTP section and `tools/http-git-test.py`, whose `Server` the
  https rows load from den's tree and run, never copy.
- **OpenSSH's sshd, ssh and ssh-keygen** (Ubuntu 24.04's openssh-server and openssh-client) and **git**, as black
  boxes: the ssh fixture's server, the fixture's and the carrier's keys, and git's answers for the same steps;
  sshd(8)'s AUTHORIZED_KEYS FILE FORMAT (`command=`, SSH_ORIGINAL_COMMAND) and sshd_config(5) as documentation;
  **mke2fs(8)** (`-d`, `-L`) for the carrier disk.
- PAX's own `kernel/socket`, `kernel/udp`, `kernel/user`, `kernel/files`, `kernel/fstab`, `tools/mkden`,
  `tools/install-den`, `tools/distribution-root`, `tests/mpx4-console-net`, `tests/mpx5-den`, `user/install/upgrade.lu`
  (an edited file kept, the new one beside it as `.pax-new`).
- No Linux source; no C library's, resolver's, ssh implementation's, TLS implementation's or Git's source.

## px107 — the clock reads forward (pax#293)

- **IA-PC HPET 1.0a** (Intel, October 2004; the PDF as fetched 2026-11-07, sha256 `93d98386…dab6`, the same
  document px76 and px85 cite): §2.3.8 the main counter (rule 1, 32- and 64-bit accesses at 0F0h and 0F4h; rule 2,
  writes only while halted; rule 4, a 32-bit counter's upper half reads 0; rule 5), §2.3.6 ENABLE_CNF, and §2.4.7
  "Issues related to 64-bit Timers with 32-bit CPUs": the read of high, low, high again until the highs agree, and
  its note that "some platforms may break the 64 bit read into two 32 bit reads".
- **ACPI 6.5** §4.8.3.3 (the PM timer's 24 or 32 bits), as px85 cites it: the PM timer's rollover in `clock-pmwrap`.
- **QEMU 8.2.2 as a black box**: its HPET's answer to one 8-byte load, two 4-byte reads with the low half first,
  measured by putting the halted counter 20 us before a rollover of its low word 50,000 times and reading across
  each (`notes/px107/measure.txt`, `notes/px107/measure.patch`); its PM timer's 24 bits (`acpi: … mask
  0x0000000000ffffff`).
- PAX's own `kernel/clock` (px76, px85), `kernel/kmain_metal`, `tests/mpx6-metal`, `tests/mpx5-users` (the rights
  soak, booted as it boots it).
- No kernel's, emulator's, firmware's or driver's source.

## px107 — the tick's calibration (pax#308)

- **Intel SDM vol. 3A §11.5.4** ("APIC Timer": the divide configuration, the initial and current counts, one-shot
  and periodic modes), as px76 cites it: the count read at each end of a window.
- **ACPI 6.5** §4.8.3.3 (the PM timer at 3.579545 MHz, its 24 or 32 bits): the second counter each window's clock
  interval is held to.
- **QEMU 8.2.2 and KVM as black boxes**: the guest's tick against the capture's timestamps in `tests/mpx4-dhcp`'s
  expiry way (the LAPIC timer's true rate implied by each boot), the calibration under TCG and KVM, and KVM with
  the vCPU's CPU shared with a busy loop (`notes/px107/measure-308.txt`).
- PAX's own `kernel/timer` (kw10, px76), `kernel/clock`, `kernel/dhcp` (px89, its lease in ticks),
  `tests/mpx4-dhcp`, `tools/pcap-dhcp`.
- No kernel's, emulator's, firmware's or driver's source.

## px108 — the rates den's clone leans on

- **The Intel SDM, vol. 2**: MOVS and STOS with the REP prefix (the string moves `boot/tree.S` already had, which
  `kernel/uaccess` now calls) and RDTSC as px88 read it. Nothing else of the processor's.
- **The man pages** of the calls `user/elf/bench.c` and `ptime.c` make: getppid(2), pipe(2), fork(2), read(2),
  write(2), open(2), fsync(2), link(2), unlink(2), mkdir(2), stat(2), mmap(2), munmap(2), sbrk(2) (brk(2)),
  malloc(3), socket(2), connect(2), getrusage(2), wait4(2), clock_gettime(2), sched_getcpu(3) and
  sched_setaffinity(2), opendir(3) and readdir(3), nanosleep(2).
- **Linux as a black box**: the probes run natively on the lane's Linux host and in a Linux guest of one vCPU under
  the same QEMU and KVM (Ubuntu's generic kernel, its binary package only); `strace -f -c` and `-ttt` of den's
  clones there (`notes/px108/`).
- **den at `474a926`** and **at `ac2332b`** (the org's own): what a clone does, read to explain the rows (the
  pack-stream and closure bounds, the loose install at the old pin, the checkout's reads); den's
  `tools/http-git-test.py` `Server`, loaded and run by the lane's rig, never copied.
- PAX's own `kernel/uaccess`, `kernel/files` (pipes), `kernel/tree` (the inode table), `kernel/vm` (mmap, brk,
  the peak), `kernel/sched` (the switch, px88's accounting), `kernel/tcp` (the window), `kernel/gbe` and
  `kernel/netd` (the polled path), and `tests/mpx5-forks`, `tests/mpx4-console-push`, `tests/mpx4-console-net.d`.
- No Linux source; no other kernel's, firmware's or driver's source; no Git source.

## tb03 — trash on the image (the pin, the builder, the console session)

- **trash at `c027df83`** (the org's own, public): its README, `wolf-toolchain.toml` (the wolf archive, its digest,
  the std it bundles), `tools/build.py` (its static build, the `cc` that adds `-static`, no build-id and the
  system linker, the stripped copies it keeps), `tools/repro.py` (the digests its gate prints) and its PAX rows
  (`tests/pax/`, `tools/pax-rows.py`), read for building it and for what its commands print; its codeload source
  archive (sha256 `2bc57c82…`, read twice). trash's own clean room is the
  FreeDesktop.org Trash specification, POSIX and the manual pages, and its oracle trash-cli run only as a program.
- PAX's own `tools/mkburrow`, `tools/mkscent`, `tools/distribution-root`, `tests/distribution`, `tests/mpx5-scent`
  and `tools/ci-tiers.map`, as the pattern a component on the image follows.
- wolf 0.2.38, the release archive for x86_64-unknown-linux-gnu (`8447a579…`, read twice; its bundled std
  `d4a4d4ca`), run to build trash as trash pins.
- No other trash implementation's source; no C library's.

## px114 — the live system's run-time state stays home

- **The Filesystem Hierarchy Standard 3.0**, 5.8 (`/var/lib`: state that programs modify while they run), for the
  ruling that only `/var/lib/dhcp` is left out and the rest of `/var/lib` is carried.
- **resolv.conf(5)**, as px89 read it: the file the DHCP client writes.
- **PAX booted as a black box**: the last metal stick's dev image under QEMU and KVM, with a lease and with no network
  device, its tree listed by boreutils' `ls` (`notes/px114/census.txt`).
- PAX's own `kernel/dhcp` (what it writes, and that it reads no lease at start), `kernel/kmain_console.lu` (the
  console's `HOME`), `kernel/fstab` (`/mnt/target`), `user/install` (the walk, the manifest, the upgrade's plan),
  `user/sudo` (its log and timestamp) and `user/shrc` (lope's store); pelt's `src/sh/hist.lu` (the org's own: the
  history file is `$HOME/.sh_history`) and boreutils' `ls` options (the org's own).
- No kernel's, firmware's or driver's source; no other installer's source.

## px115 — upgrade PAX over ssh

- **Limine 12.9.1's documentation** (its README and CONFIG.md): the file systems it reads, `timeout`,
  `default_entry`, `quiet`, `module_path`, `cmdline`, the blake2b hash of a URI, and the Boot Loader Interface's
  `LoaderEntryOneShot`; and Limine run as a program under QEMU (`notes/px115/probes/`), never read as source.
- **The newc archive format** as the Linux kernel's `Documentation/driver-api/early-userspace/buffer-format.rst`
  and cpio(5) describe it (the `070701` header, its thirteen eight-digit hex fields, the name with its NUL, each
  padded to four bytes, `TRAILER!!!`): `pax-upgrade arm` reads the archive's `/boot/pax`, `/etc/pax-release` and
  `/usr/share/pax-upgrade/entry` out of it.
- **sudo(8)** (`-k`, `-S`, `-p`, `SUDO_USER`) and **sha256sum(1)**, for the commands as a person types them; OpenSSH's
  `ssh` run as a program only.
- **ext2 as e2fsprogs' `debugfs` and `mke2fs` make and read it**, black boxes, for the rows' disks; mtools' `mtype`
  and `mcopy` to read the EFI partition back.
- PAX's own `kernel/fstab` (`mount_upgrade`, the root's mount), `kernel/initramfs`, `kernel/tree`, `kernel/ext2`
  (`wspan`, `rspan`), `user/install` (the upgrade, its record, the allow-list, the log), `user/disktools` (paxfat's
  `replace`, paxgpt's `--dump`) and `user/sudo`.
- No kernel's, boot loader's, init's, installer's, sudo's or package manager's source from any other project.

## px112 — burrowd on PAX (started at boot, its host key made at the first boot, reached from the LAN)

- **sshd(8)** and **sshd_config(5)** (OpenSSH's manual pages, as published): `ListenAddress`, `PasswordAuthentication`,
  `AcceptEnv`, `PidFile`, `-D` and `-E`, the host key's file and its mode, AUTHORIZED_KEYS FILE FORMAT and the
  modes sshd checks on the home, `~/.ssh` and `authorized_keys`, and the rule that a locked account (`!` at the start of
  its hash) is refused every method; **ssh(1)**'s `SSH_ASKPASS` and `SSH_ASKPASS_REQUIRE`, **ssh_config(5)**'s
  `BatchMode`, `StrictHostKeyChecking`, `UserKnownHostsFile`, `PreferredAuthentications` and `NumberOfPasswordPrompts`;
  **ssh-keygen(1)**'s `-l`. No ssh implementation's source.
- **shadow(5), passwd(5) and group(5)**: the fields `tools/distribution-root` writes for the worker's account and the
  rows' `/etc/shadow` holds.
- **burrow at its pin** (the org's own): its README (burrowd's CLI, its configuration's keywords, the log's lines,
  the refusals by name, password authentication), `tools/build` and `notes/px112-burrowd-passwords.md`. Built
  unmodified; nothing of it is copied here.
- **den at its pin** (the org's own): its README's `init --bare`, `upload-pack` and `receive-pack`, and PAX's
  `tools/install-den`, whose `/bin/git-upload-pack` and `/bin/git-receive-pack` are what an ssh client's git command
  reaches through the account's shell.
- **dnsmasq(8)** (`--dhcp-range`, `--dhcp-host`, `--no-daemon`, `--bind-interfaces`), **ip(8)**'s `tuntap` and `netns`,
  and **QEMU's documentation** (`-netdev tap`, `-device`'s `mac=`, never its source) for the rig's LAN of one machine.
- **OpenSSH's ssh and sshd** (Ubuntu 24.04's openssh-client and openssh-server) and **git** as black boxes: the rows'
  client, the same burrowd's numbers on Linux, and git's answers for the push and the clone.
- PAX's own `user/login` (pid 1 on an installed system), `user/usb-login.sh` (the stick's live entry),
  `user/install` (`prepare.lu`'s `configure_tree`, `manifest.lu`'s generated paths, `upgrade.lu`'s text steps,
  `snapshot.lu`'s walk), `kernel/files` and `kernel/process` (getrandom: RDRAND, else the TSC folded and named as not
  cryptographic), `tools/mkburrow`, `tools/install-burrow`, `tools/distribution-root`, `tools/mkauth`, and
  `tests/mpx4-console-push`, `tests/mpx5-den`, `tests/mpx5-sudo`, `tests/mpx6-install`.
- No Linux source; no other kernel's, firmware's or driver's source; no ssh implementation's, PAM's, shadow-utils',
  C library's, init system's or Git's source.

## px109 — the mouse (HID pointers on xHCI, kernel/mouse's queue, /dev/mouse0)

No kernel's, firmware's, USB stack's or device model's implementation source was read: not Linux's, not any BSD's, not
QEMU's. Every download below was fetched twice and its sha256 read twice; the digests matched.

| source | version | read, for |
|---|---|---|
| [Device Class Definition for HID](https://www.usb.org/sites/default/files/hid1_11.pdf), sha256 `206272dacaf01ff34beda038b8ed59abbb02f028394896345c393bc026795d36` | 1.11 | §6.2.1 the HID descriptor (wDescriptorLength of the report descriptor); §6.2.2 the item format (short items, the long-item prefix FEh), main items (Input's bits: data or constant, array or variable, absolute or relative; Collection, End Collection), global items (Usage Page, Logical Minimum and Maximum and the signed-extent remark, Report Size, Report ID and its prefix byte, Report Count, Push, Pop), local items (Usage, Usage Minimum and Maximum, Delimiter; the usage assignment rule, the last usage repeating); §7.2.4 Set_Idle (mice default to infinite idle: no SET_IDLE sent); §7.2.5–7.2.6 Get/Set_Protocol (devices default to the report protocol, the host sets the one it wants); appendix B.2, the boot mouse's report and its descriptor, and appendix B's sentence that a class driver changes a boot interface to the report protocol after reading its report descriptor. `kernel/usb_mouse`, `kernel/xhci`'s `pointer` |
| [HID Usage Tables](https://www.usb.org/sites/default/files/hut1_7.pdf), sha256 `65e85bd8cb146a7ee5c905bf5ab0a12a6d6925d1c866bad609a772fbdfeb8df5` | 1.7 | §4 Generic Desktop: Pointer (01h), Mouse (02h), X (30h), Y (31h), Wheel (38h); §12 Button: buttons 1 to 5 and the primary, secondary, tertiary order. `kernel/usb_mouse` |
| [Intel xHCI Requirements Specification](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/extensible-host-controler-interface-usb-xhci.pdf), sha256 `9257ca24f34bff08e6020623f707c788ca0f0df657aa713309ff489a68b1731e` | 1.2, May 2019 | as px74, plus §6.2.3.6 the interrupt endpoint's Interval for high, full and low speed, §4.6.6 Configure Endpoint with two endpoints added, §4.10.2.1 a halted default control pipe and §4.6.8, §4.6.10 its reset. `kernel/xhci` |
| QEMU's documentation: [USB emulation](https://www.qemu.org/docs/master/system/devices/usb.html) (sha256 `05eb23455b403b3015a7308659229ed204a6d05a81000f783eda8b91a93ac225`), [the QMP reference](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html) (sha256 `006feab074297a60a4eb82d8f66bb464aa8173064258726039a2e388a105fb69`) and [the monitor](https://www.qemu.org/docs/master/system/monitor.html) (sha256 `13bd5ea1ed7faf15aa1d5c330a3cbad48d49fefb77af1192b53812032fe24845`), fetched 2026-11-09 | master | usb-mouse and usb-tablet; `input-send-event` and its InputEvent kinds (`rel`, `abs`, `btn`), InputButton (left, middle, right, wheel-up, wheel-down, side, extra), InputMoveEvent's absolute range 0 to 7FFFh; the monitor's `mouse_set` and `info mice`. `tools/mouse-session` |
| [Linux's Documentation/admin-guide/devices.txt](https://raw.githubusercontent.com/torvalds/linux/v6.12/Documentation/admin-guide/devices.txt), sha256 `91a4e394145e838906b98d2faa90a8f9013da8997b10b4dc42fd1b386e9584f9` | v6.12 | character majors 60–63 for local and experimental use, 234–254 for dynamic assignment, 13:32 `/dev/input/mouse0`. `/dev/mouse0` is 60:0 (`kernel/files`) |
| QEMU 8.2.2 (Ubuntu's `qemu-system-x86`, 1:8.2.2+ds-0ubuntu1.18) with `qemu-xhci`, `usb-kbd`, `usb-mouse` and `usb-tablet` | binary | black box: the devices' descriptors and every report, read over PAX's own stack with `usbraw` (`notes/px109/measured/`); `info mice`'s names and order |
| PAX's own `kernel/xhci`, `kernel/usb_keys`, `kernel/files` (`/dev/dsp`'s node as the pattern), `tools/usb-session` (the QMP session's shape) | this tree | read and extended |

## px111 — pseudo-terminals

- **The man pages** (man-pages 6.7): pty(7), pts(4), ioctl_tty(2) and the TIOC*(2const) pages it names
  (TIOCGPTN, TIOCSPTLCK, TIOCGPTLCK, TIOCGPTPEER, TIOCPKT, TIOCSCTTY, TIOCNOTTY, TIOCGPGRP, TIOCSPGRP, TIOCGSID,
  TIOCGWINSZ, TIOCSWINSZ, FIONREAD, TIOCOUTQ), termios(3), posix_openpt(3), grantpt(3), unlockpt(3), ptsname(3),
  ttyname(3), credentials(7), proc_pid_stat(5), proc_sys_kernel(5).
- **POSIX.1-2024**: XBD chapter 11 (the General Terminal Interface: the controlling terminal, job control, the
  modem disconnect and the controlling process), XSH posix_openpt, grantpt, unlockpt, ptsname, tcsetpgrp,
  tcgetsid, _exit's consequences.
- **Linux as a black box**: `user/elf/ptyprobe.c` run as the first program's child of Linux 7.2.4 (a test machine's
  installed kernel image, booted under QEMU/KVM with `notes/px111/vminit.c` as its first program: devtmpfs at
  /dev, devpts at /dev/pts with no options), as root and as 1000:1000, and driving the suite's own pelt and
  boreutils on a pty; `strace -f` of the probe in a rootless Ubuntu 24.04 container for the calls glibc's pty
  functions make (`notes/px111/prediction.txt`, `tests/mpx5-pty.d/linux/`).
- **pelt at `4683b3f5`** (the org's own): `src/sh/edit.lu` and `src/sh/signal.lu`, what it does with COLUMNS
  and SIGWINCH and its cursor query, read to shape the session row.
- PAX's own `kernel/console` (px13's line discipline, px48's job control), `kernel/sched`, `kernel/files`,
  `kernel/procfs`, and px48's `user/elf/jobs.c` for the probe's shapes.
- No kernel's source of any OS; no C library's, shell's or terminal emulator's source.

## px116 — a command over ssh has the console's environment (pax#334)

- **sshd_config(5)**, OpenSSH 10.0p2's page (as burrow's px116 read it, by burrow's SOURCES digest): `SetEnv` (the
  variables set in every session, over the default environment) and DESCRIPTION's first-value rule.
- **burrow at the pin** (the org's own): its README's `SetEnv` paragraph and `notes/px116-setenv.md` (the pinned
  `sshd`'s answers measured black box, which burrowd is held to). Built unmodified.
- **OpenSSH's sshd** (Ubuntu 24.04's openssh-server 9.6p1) as a black box: the rig's Linux side, given the same
  `SetEnv` line, for B18's comparison.
- PAX's own `user/shrc`, `tools/distribution-root`, `user/login` (`ENV=/etc/shrc` at the console),
  `user/install/prepare.lu` and `upgrade.lu` (`installed_burrowd_config`: every line but `ListenAddress` kept),
  `tools/mkwolf`, `tools/mkwolf-std` and `tools/mkdev` (the dev compiler's layout), and `tests/mpx5-wolf`.
- No ssh implementation's source; no Linux, other kernel's, firmware's or driver's source.

## px118 — a boot that goes black leaves evidence

- **Limine 12.9.1's documentation** (`CONFIG.md`, `USAGE.md`, `FAQ.md` at the release's tag): the config file's
  location, `timeout`, `quiet`, `verbose`, `serial`, `default_entry`, `resolution`, `interface_resolution`,
  `graphics`, `firmware_logo`; and Limine run as a program under QEMU, never read as source.
- **The Intel 8254 data sheet** (mode 3's square wave, the counter's load) and **the IBM PC/AT technical reference**
  (port 0x61: bit 0 gates timer 2, bit 1 enables the speaker's data, bit 5 reads timer 2's output back, so a rest
  between the refused screen's pips is timed with bit 0 alone; port 0x80, the power-on self-test
  code; ports 0x70 and 0x71 and the CMOS map: 0x0E diagnostic status, 0x0F the reset reason, 0x10-0x2D under the
  checksum at 0x2E-0x2F, 0x30-0x3F extended memory, the century at 0x32), for the beeps and the marks.
- **The Motorola MC146818 data sheet** (registers 0x00-0x0D are the clock's; the rest is battery-backed RAM) and
  **Intel's PCH data sheets** (the real-time clock's two 128-byte banks, the upper at 0x72 and 0x73; the RTC
  configuration register's locks over bytes 0x38-0x3F of either bank).
- **ACPI 6.5 §5.2.9** (the FADT's CENTURY byte, at offset 108), and **UEFI 2.10** (the system table, GOP), for what
  PAX has and what an EFI variable would need.
- **The Intel SDM vol. 2** (CLFLUSH, MFENCE) for the log's flushes.
- **kernel/boot_info's framebuffer and HHDM accessors** (an earlier lane's reading of the Limine protocol: address,
  width, height, pitch, bits a pixel, memory model, colour masks) for the framebuffer each boot names; nothing new
  read for it.
- **The uapi `linux/reboot.h`** (reboot(2)'s two magic words and RESTART) and `arch/x86/entry/syscalls/syscall_64.tbl`
  for the rows' first program.
- **QEMU 8.2 as a black box**: the `wav` audio backend and `pcspk-audiodev`, the monitor's `system_reset`,
  `screendump` and `quit`, `isa-debugcon` at port 0x80, the display devices (VGA with and without EDID, bochs-display,
  ramfb, virtio-gpu, virtio-vga, cirrus); SeaBIOS and OVMF as black boxes; e2fsprogs' `debugfs` and mtools' `mcopy`
  and `mtype` to read and write the rows' disks.
- PAX's own `kernel/kmain_console.lu`, `kernel/speaker`, `kernel/screen`, `kernel/fb`, `kernel/frames`,
  `kernel/paging`, `kernel/procfs`, `kernel/files`, `kernel/rtc`, `kernel/acpi`, `kernel/triage`, `user/login`,
  `user/install` and `user/usb-login.sh`.
- No kernel's, boot loader's or firmware's source.

## px119 — sudo's record made on a terminal names the session leader's start time (pax#339)

- **sudoers_timestamp(5)** (sudo 1.9.17p2's page, of 2023-11-26): a record made on a terminal (`TS_TTY`) keeps the
  terminal's device, the session id and the session leader's start time, the start time "to help prevent reuse of
  a time stamp record after a user has logged out". **sudo(8)** for `-n`, `-k` and the prompt.
- **proc_pid_stat(5)** (man-pages 6.7): `session` (field 6), `tty_nr` (field 7, the major in bits 15-8, the minor
  in 31-20 and 7-0) and `starttime` (field 22, clock ticks since the boot), for the key and the probe's reading of
  it; **pty(7)**, **pts(4)**, **ioctl_tty(2)** (`TIOCSCTTY`, `TIOCGPTN`), **setsid(2)**, **posix_openpt(3)**,
  **unlockpt(3)**, **ptsname(3)** and **credentials(7)** for the probe's two sessions; **script(1)** (util-linux,
  as a program) for the container row's terminal.
- Ubuntu 24.04's sudo as a black box, in the suite's throwaway container (`notes/px106/auth-ct.sh`), for the
  container row's answer.
- PAX's own `user/sudo/sudo.lu` (`ts_key`, `start_of`, `ts_valid`, `ts_write`), `user/auth/secret.lu` (the
  session and terminal read from `/proc/self/stat`, the password's read), `kernel/sched` (`take_pid`: a pid is
  never reused) and px111's `user/elf/ptyprobe.c` (a session driven from a master).
- No sudo source, no kernel's source of any OS, no C library's or shell's source.

## px117 — the pointer (an arrow on the console, the mouse's reports for the program that asks)

No terminal emulator's, kernel's, firmware's, driver's or C library's source was read: not xterm's, not any other
terminal's, not Linux's, not QEMU's. The one new document is xterm's own description of its control sequences, as a
distribution ships it.

| source | version | read, for |
|---|---|---|
| **XTerm Control Sequences** (`ctlseqs.txt`), the documentation file `/usr/share/doc/xterm/ctlseqs.txt.gz` of Ubuntu's package `xterm_412-1ubuntu1_amd64.deb` (from Ubuntu's archive, `pool/universe/x/xterm/`, sha256 `b1c91b7271330921740f863a661cde2e33d51b2b19e2e346fc151548f0b11371`); the decompressed file's sha256 `8855b3e19c0d5fa67315ff75e3d057f36d541c3984f19c135d8a4726fba868ba`, 3,840 lines. Only that file was read from the package: no binary, no source | "updated for XTerm Patch #411 (2026/08/23)" | "Mouse Tracking": the two sets of mutually exclusive modes (the protocol 9, 1000, 1001, 1002, 1003; the encoding 1005, 1006, 1015, 1016); normal tracking's Cb (the low two bits the button, 3 a release; Shift 4, Meta 8, Control 16); wheel mice (buttons 4 and 5 as 64 more than buttons 1 and 2, no release); other buttons (8 to 11 as 128 more); button-event tracking (a motion reported only into another cell, 32 added to Cb); any-event tracking; extended coordinates (1005's UTF-8, 1006's `CSI <` with M and m and no 32 added, 1015, 1016's pixels); the DECSET/DECRST entries for 9, 1000-1006, 1015, 1016; RIS (`ESC c`). `kernel/screen`'s modes, `kernel/console`'s reports, `tools/pointer-session`'s judge |
| ECMA-48, as px19's entry (CSI's syntax: the private parameter byte `?`, SM and RM's finals `h` and `l`) | 5th ed. | not read again: kernel/screen's CSI parser is px19's and px59's, unchanged |
| USB HID 1.11 and the HID Usage Tables 1.7, as px109's entries (by its digests): §12 Button's primary, secondary and tertiary | as px109 | through px109's note (`notes/px109-the-mouse.md` §5.2: bit n-1 is button n, 1 primary, 2 secondary, 3 tertiary): HID's button 3 is xterm's middle |
| QEMU's documentation, as px109's entries: `input-send-event` (`abs`, `rel`, `btn`, `key` and its qcodes), `screendump`, `device_del`; the monitor's `mouse_set` and `info mice` | as px109 | `tools/pointer-session` |
| QEMU 8.2.2 (Ubuntu's `qemu-system-x86`) with `qemu-xhci`, `usb-kbd`, `usb-tablet`, `usb-mouse` and the i8042 | binary | black box: the screen's size on both firmwares, the order key and tablet events reach the guest when sent 2 ms apart (the USB keyboard's later than a tablet report sent after it) and 3 ms apart through the PS/2 keyboard (in order), the relative mouse's counts as pixels (`notes/px117-the-pointer.md` §3) |
| yew at `user/yew.pin`'s commit (the org's own, public): `src/term/input.lu` (`input_enable_blob`: `CSI ? 2004 h`, `CSI ? 1002 h`, `CSI ? 1006 h`, `CSI ? 1004 h`; `input_disable_blob`; `decode_mouse`: SGR's Cb 0-2 press and release, 32-35 motion, 64-67 the wheel, 128-129, the 4/8/16 modifiers, and the X10 form whose release it refuses), `src/edit/mouse.lu` (`press_opens_menu`, `press_menu`, `mouse_release`), `src/edit/ctxrows.lu` (the document menu's rows), and the mouse tests `src/edit_ctxmenu_test.lu`, `src/edit_drag_test.lu` | `2eb9cb9b` | what yew enables and parses; Y9's witness. Built unmodified by `tools/mkyew` |
| PAX's own `kernel/screen`, `kernel/console`, `kernel/mouse`, `kernel/xhci`, `kernel/sched` (`proc_slot`, `proc_word`, `tty_pgrp_of`), `tools/mouse-session` and `user/elf/mouseprobe.c` (the QMP session's shape), `tests/mpx5-yew` | this tree | read and extended |

## px120 — a USB device plugged in after boot gets a record (pax#348)

No kernel's, firmware's, USB stack's, device model's or driver's source was read: not Linux's, not any BSD's, not
QEMU's, not usbredir's library, not any vendor's. The one new document is the USB redirection protocol's own
description, which `tools/hotplug-session` speaks to QEMU's `usb-redir` device to play two composite HID devices.

| source | version | read, for |
|---|---|---|
| **USB Network Redirection protocol description**, `docs/usb-redirection-protocol.md` of the usbredir project (`https://gitlab.freedesktop.org/spice/usbredir/-/raw/main/docs/usb-redirection-protocol.md`, fetched 2026-11-11, sha256 `a93209f0a537fa4141dd5f55c4102ef24df5a4fa0c007ded45de15fcb973b338`, 1,180 lines). Only that document: no header, no library, no QEMU source | version 0.7 (19 May 2014) | the header (type, length, id; 64-bit ids when both sides say so), hello and its capabilities, `ep_info`, `interface_info`, `device_connect` and `device_disconnect` (and its ack), set and get configuration and alternate setting, start and stop interrupt receiving, `control_packet`, `interrupt_packet`, the status codes. The packets' numbers are the document's list order, the control packets from 0 and the data packets from 100, measured: QEMU's first packet arrives as 0 (hello) and its first request as 100 with a GET_DESCRIPTOR setup in it. `tools/hotplug-session`'s `Redir` |
| USB 2.0 (§9.4 standard requests, §9.6 the device, configuration, interface, endpoint and string descriptors, §11.24.2.7 a hub port's status and change bits), as px74's entries | as px74 | the devices `tools/hotplug-session` plays; kernel/xhci's hub ports |
| USB HID 1.11 (§6.2.1 the HID descriptor, §7.2 the class requests, appendix B.1 the boot keyboard's report descriptor, B.2 the boot mouse's) and the HID Usage Tables 1.7, as px109's entries | as px109 | the composite devices' report descriptors: a mouse with buttons 1 to 5, 16-bit X and Y and a wheel, the boot keyboard, a vendor-defined page, consumer keys with an all-keys bitmap |
| xHCI 1.2 (§4.6.3 Enable Slot, §4.6.4 Disable Slot, §5.4.7 CONFIG's MaxSlotsEn, §5.4.8 PORTSC's CCS and CSC), as px74's entries | as px74 | kernel/xhci: a refused port waits for a change; a slot past MaxSlotsEn given back |
| QEMU 8.2.2 (Ubuntu's `qemu-system-x86`) with `qemu-xhci`, `nec-usb-xhci`, `usb-mouse`, `usb-kbd`, `usb-hub`, `usb-ccid` and `usb-redir`, q35's `max-ram-below-4g` | binary | black box: pax#348 reproduced (`notes/px120-hotplug.md` §2); Enable Slot answers success with slots past CONFIG's MaxSlotsEn (33 and 34 with 32 enabled); `nec-usb-xhci`'s `slots` property leaves HCSPARAMS1's MaxSlots at 64 (read through the monitor's `xp`); usb-redir on an xHCI refuses a peer that announces only the device version, disconnect acks and endpoint packet sizes ("lacks capabilities needed for use with XHCI") and takes one that adds 64-bit ids and 32-bit bulk lengths (which of the two it needs was not separated); the composite devices enumerate at full speed |
| PAX's own `kernel/frames`, `kernel/xhci`, `kernel/mouse`, `kernel/usb_mouse`, `kernel/triage`, `tools/mouse-session` and `user/elf/mouseprobe.c` (the QMP session's shape), `tests/mpx2-frames`, `tests/mpx6-usb` | this tree | read and extended |

## px123 — a terminal over ssh, and Ctrl-C reaching what runs on it

- **POSIX.1-2024 XCU 2.11, Signals and Error Handling:** an asynchronous list in a shell without job control
  starts with SIGINT and SIGQUIT ignored, and a program keeps an ignored signal across exec; **XCU 2.9.3.1** for
  the asynchronous list itself. That is why the boot hook's loop, and burrowd started from it, had both ignored.
- **proc_pid_status(5)** and **proc_pid_stat(5)** (man-pages 6.7): `SigIgn`, `SigBlk`, `SigCgt`, and the process
  group, session, `tty_nr` and `tpgid` fields, read on PAX's own `/proc` to find which layer kept Ctrl-C from the
  foreground program (the pty's line discipline and its foreground group were right; the program had SIGINT
  ignored).
- **env(1)** as boreutils documents its `--default-signal` (GNU coreutils' option), the hook's way to start
  burrowd with both at their defaults.
- burrow at `user/burrow.pin`'s commit (the org's own, public): its README and `notes/bw06-the-terminal.md` for
  what burrowd now does with `pty-req`, `window-change` and a command with no terminal; `src/ssession/ssession.lu`
  for which signals its session children reset. pelt at `user/pelt.pin`'s commit: `src/sh/exec.lu`'s asynchronous
  lists and `src/sh/edit_prompt.lu`'s prompt (its host, `?` when none is found).
- OpenSSH 9.6p1 (Ubuntu's) and 10.2p1 as black boxes: `ssh -tt` on a pseudo-terminal of the rows' own, its window
  changes by SIGWINCH.
- No kernel's source of any OS, no shell's, no C library's, no sshd's.

## px122 — trunk's cut runs after #344: the two jobs' limits, and /proc/pax-boot in small functions

No kernel's, firmware's or boot loader's source. The change in kernel/procfs follows PAX's own notes on the release
tier's inlining; the rest is measurement.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/block` (the report's comment, pax#215), `kernel/tcp` ("one function a line"), `kernel/xhci` (`attach`'s comment) | trunk `309036ec` | the release tier inlines each formatter's loop at every call, and its range pass costs the square of one function's branches |
| GitHub's REST API for the ci workflow's runs, jobs (pages of 30) and job logs; the runs' artifacts | as served 2026-11-11 | each step's seconds and conclusion, the runs' tiers, the kernel's boot lines and the build phases |
| wolf 0.2.35's `wolf build --release` (`tools/build-kernel --release`) | the pinned archive | black box: `kmain_console`'s release build timed cold at each of #344's kernel commits |

## px123 — the images' pins at the commits the first --latest image carried; sniff; --latest on trunk

- The org's own trees, read where a pin needs them: each one's `wolf-toolchain.toml` at its new pin, and its log
  since the old one, for the pin's words: pelt `b80d6570`, yew `3a9983ee`, den `291011dd`, sniff `6dd382d4`,
  wolf-std `77cf3210` (its `vendor/tools.toml`: wolf 0.2.39, lupin 0.1.61), wolf-interp's `v0.1.61`
  (`vendor/upstream/PIN`, `rust-toolchain.toml`) and wolf-lang's `v0.2.39` (`rust-toolchain.toml`,
  `crates/wolf_driver/STD-PIN`). The source archives, lupin's musl archive and the dev compiler's build were read by
  digest, each twice.
- `tools/latest-resolve`, `tools/mkdistribution --latest` and `tests/latest` are px97's, carried as they were
  written there (GitHub's REST API for a repository's newest release and its assets' digests).
- No other implementation's source; no kernel's, firmware's or driver's.

## px128 — ligature on the dev image, beside lld

No third-party linker's, C library's or kernel's source was read: not lld's, GNU ld's or any other linker's,
not musl's or glibc's, not Linux's. Of ligature, the org's own linker, the lane read its documentation (README,
`wolf-toolchain.toml`) and searched its cc front end (`src/front/front.lu`, `src/ligature.lu`) for the
arguments it accepts and the directory it reads musl's inputs from; nothing of it was changed here. Of
wolf-lang, the lane read the `--linker` and `WOLF_LD` clause of `wolf build --help` and the driver's link path
(`crates/wolf_driver/src/link.rs`, and in `main.rs` the platform link and the note that names lld).

| source | version | read, for |
|---|---|---|
| ligature's README, `wolf-toolchain.toml` and cc front end (`wolffe-lang/ligature`) | `32ec7f43` | how it is built (its own pinned wolf 0.2.38 archive, `wolf build --deny-warnings src/ligature.lu`), its cc front end (the link line `wolf build` gives a selected linker; `/usr/lib/wolf-musl` unless `LIGATURE_SYSROOT`), its link bundle's contents and digests |
| ligature's `wolf-toolchain.toml` and commit log (`wolffe-lang/ligature`) | `8594073c` | the pin's move: the same wolf 0.2.38, lupin 0.1.60 and std `d4a4d4ca` as `32ec7f43`, so `tools/mkligature` builds it unchanged; the log's subjects for what moved (the link's memory and time, ligature#36) |
| ligature's `wolf-toolchain.toml`, README and commit log (`wolffe-lang/ligature`) | `38f080e7` | the pin's move: the same wolf 0.2.38, lupin 0.1.60 and std `d4a4d4ca` as `8594073c`, and `src/wolf.pkg` still names no dependency, so `tools/mkligature` builds it unchanged; the README for what a link now does by default (no provenance unless asked, the linker named in `.comment`), the two strip options and wolf's placement line; the log's subjects for what moved (ligature#51, #53, #55) |
| wolf-lang's `wolf build --help` text on `--linker` and `WOLF_LD`, and the driver's link path | 0.2.39 (`3fc86f77`) | the selection (the command line over `WOLF_LD` over the platform's cc, which asks for lld when an `ld.lld` is on `PATH`), the link line, a selected linker's failure final, and the note naming lld |
| `getrusage(2)`, `wait4(2)`, `clock_gettime(2)` (the Linux man-pages) | 6.9 | `tests/distribution-ligature.d/ldtime.c`: a child's wall time, CPU time and peak resident set |
| ligature 0.0.2, ld.lld 18.1.8 and the image's link-only cc | binaries | black box: each links the same programs on PAX and on Linux (`notes/px128-ligature-on-the-image.md` §2) |
| PAX's own `tools/mktrash`, `tools/mkclef`, `tools/distribution-root`, `tools/system-env`, `tests/distribution`, `tests/distribution-boot`, and `kernel/process`'s `wait4` and `getrusage` | this tree | read and extended |

## px129 — the console draws only what changes, once a write

No kernel's, terminal emulator's, firmware's, driver's or C library's source was read: not Linux's, not any BSD's,
not xterm's or any other terminal's, not QEMU's. The screen's new drawing is written from what kernel/screen already
was and from the Intel SDM's account of write-combining memory; the measurements are black-box runs.

| source | version | read, for |
|---|---|---|
| Intel SDM vol. 3A §11.3 (the memory types; WC: writes combined in buffers and written out in bursts, a partial line written as smaller transactions), §11.3.1 (WC buffering), §11.12 (the PAT), as px19's and kernel/fb's entries | as kernel/fb | why `blit` writes a run of cells a pixel row at a time, left to right: whole 64-byte lines, in order, rather than 32 bytes of sixteen lines a cell |
| Intel SDM vol. 2 (RDTSC) | as px87 | conspeed's, keylat's and cpugaps' clocks |
| console_codes(4), ECMA-48 (CUP, ED, SGR, DECTCEM), as px59's entries | as px59 | the sequences conspeed writes; the answers keylat gives as the console gives them |
| the man pages of `posix_openpt(3)`, `ptsname(3)`, `setsid(2)`, `ioctl_tty(2)` (TIOCSCTTY, TIOCSWINSZ, TIOCGWINSZ), `clock_gettime(2)`, `tcflush(3)`, `poll(2)`, `readlink(2)` on `/proc/self/fd` | the man-pages project | user/elf/conspeed.c, keylat.c, cpugaps.c |
| yew's public source (the org's own) at `user/yew.pin`'s commit: `src/edit/loop.lu` (one wait over the terminal and the jobs with the earliest deadline, one render a turn), `src/term/input.lu` (`ESC_TIMEOUT_MS`, 25 ms, armed only for an ESC at a read's end), `src/edit/keys.lu` (F mode's keys) | `user/yew.pin` | what yew waits on between a key and its frame (notes/px129-console-speed.md §6) |
| yew (`/bin/yew`, sha256 `edcca94a…cdb14bb4`) and cub (sha256 `8056dfd4…cdb1045f`), the binaries an installed image ships, run unmodified on a Linux pseudo-terminal of 256×90 with TERM=linux | as installed | black box: their output a keypress or a step, recorded as tests/mpx3-conspeed.d/streams; strace(1) of each for its writes, yew's child processes and the files it writes |
| QEMU 8.2.2 (Ubuntu's `qemu-system-x86`) with its VGA device at 2560×1440, KVM and TCG, no COM1 and with one | binary | black box: the console's costs before and after; a byte's cost with a UART under KVM (two port accesses, about 6 µs); the screendump the table is read from |
| PC16550D data sheet facts: IER bit 1 (the transmitter holding register empty interrupt, raised when the transmit FIFO empties with it enabled, cleared by a write to THR), LSR bit 5 in FIFO mode (the transmit FIFO empty), the 16-byte transmit FIFO | the author's own knowledge, as px01's and px13's entries | kernel/serial's transmit ring and its interrupt |
| the man pages `pipe(7)` (a pipe's capacity) and `fcntl(2)` (`F_SETPIPE_SZ`) | the man-pages project | tests/mpx3-conspeed.d/uart.py: a pipe of one page read at a line's rate |
| QEMU's documentation of its character devices (`-chardev pipe,path=…`: `path.in` and `path.out`) and of `-serial chardev:` | QEMU 8.2 | tools/qemu-run's `--serial-chardev`, the slow UART's far end |
| QEMU 8.2.2's 16550 with COM1 on a pipe drained at 11,520 bytes a second | binary | black box: a kernel that waits on THRE per byte waits 78-86 µs a byte, as the installed machine's did |
| PAX's own `kernel/screen`, `kernel/console`, `kernel/user`, `kernel/serial`, `kernel/panic`, `kernel/power`, `kernel/procfs`, `kernel/sched` (`wake_input`, `kick`), `kernel/interrupts`, `kernel/xhci`, `boot/screen.S`, `boot/io.S`, `tools/screen-ref`, `tools/qemu-run`, `tests/mpx3-screen`, px125's `user/elf/muxprobe.c` and `tests/mpx7-mux` (B7) | this tree, and px125's branch | read and extended |

## px131 — what the kernel holds too long

No kernel's, driver's or C library's source was read. The rule and the inventory are read from this tree's own
code; Linux was run as a black box in a virtual machine (its own kernel and modules, booted, never read).

| source | version | read, for |
|---|---|---|
| Intel SDM vol. 3A §6.8.1, §6.10-§6.14; vol. 3B §18.17; vol. 2 (CLI, STI, RDTSC, RDRAND, CPUID, SYSCALL, SYSRET, IRETQ) | the current edition | the instrument's interval (IF set to clear and back), what a gate and SYSCALL do to IF, the time-stamp counter, RDRAND and CPUID's cost under a hypervisor |
| getrandom(2), proc_pid_mem(5), munmap(2), clock_nanosleep(2), netdevice(7), init's duties in boot(7) | the Linux man-pages 6.9 | getrandom's short count above 256 bytes, /proc/<pid>/mem's reads, munmap of a range with nothing in it, the probe's sleeps, the Linux guest's interfaces (`user/elf/latinit.c`) |
| QEMU's documentation of `-netdev user` (`hostfwd`, the gateway's address) and RFC 862 | QEMU 8.2 | the host's pings to the guest's echo, the guest's report to the host |
| Linux 7.2.4 (the build host's kernel, `CONFIG_PREEMPT_LAZY`, `CONFIG_HZ=1000`) and its virtio modules | binaries | black box: the comparison column (`notes/px131-long-kernel-paths.md` §7) |
| PAX's own `boot/isr.S`, `boot/sched.S`, `boot/user.S`, `kernel/interrupts`, `kernel/sched`, `kernel/user`, `kernel/vm`, `kernel/paging`, `kernel/process`, `kernel/trace_mem`, `kernel/procfs`, `kernel/netd`, the drivers | this tree | read for the rule and the inventory; extended |

### px131, the second part — the clocks from the clock, device-driven wake-ups at once

| source | version | read, for |
|---|---|---|
| Intel SDM vol. 3A §11.5.4 (the APIC timer), §11.8.3-§11.8.4 (a pending interrupt held in the IRR, a second at the same vector lost) | the current edition | why a stretch with interrupts off delivers one tick |
| IA-PC HPET 1.0a §2.3 and §2.4, ACPI 6.5 §4.8.3.3 (the PM timer) | as named | the counters `kernel/clock` reads and their wraps |
| clock_gettime(2), nanosleep(2), poll(2) (the Linux man-pages) and POSIX.1-2024's `clock_gettime`, `nanosleep`, `poll` | 6.9; 2024 | a timeout is a minimum and lateness is allowed; what CLOCK_MONOTONIC and CLOCK_REALTIME promise |
| QEMU's documentation of `-mem-prealloc` | QEMU 8.2 | the guest's memory backed before boot in the guard |
| PAX's own `kernel/timer`, `kernel/clock`, `kernel/sched`, `kernel/interrupts`, `kernel/netd`, `kernel/user`, `kernel/ready`, `kernel/socket`, `kernel/futex`, `kernel/tcp`, `kernel/arp`, `kernel/dhcp`, `kernel/xhci` | this tree | every tick-counted deadline and every wake-up, read; extended |

### px131e — urgency gives way after a quantum's wait

No kernel's or C library's source was read.

| source | version | read, for |
|---|---|---|
| socketpair(2) and unix(7) (the Linux man-pages) | 6.9 | the guard's `ctl` load: a byte each way over an AF_UNIX stream pair |
| lobo's `docs/CONTROL.md` and `src/main.lu` | the release rev in `user/lobo.pin` (`91b76133`) | how long the control client waits for the master's reply (2 s) |
| PAX's own `kernel/sched`, `kernel/socket`, `kernel/unix`, `kernel/netd` | this tree | the run queue, the urgent mark and who wakes a socket's reader; extended (`kernel/sched`) |

## px141 — sendfile and splice onto a pty

No kernel's source of any OS and no C library's source was read. The calls' rules are the man pages'; every
answer the pages leave open is Linux's, run as a black box.

| source | version | read, for |
|---|---|---|
| sendfile(2), splice(2), copy_file_range(2), eventfd(2), epoll_create(2), pty(7), termios(3) (OPOST, ONLCR, TOSTOP) | man-pages 6.x | the calls' arguments and errors; what a slave's output processing does to the bytes |
| Linux 7.2.4 (a test machine's installed kernel image), run as a user on the host and booted under QEMU/KVM with `notes/px111/vminit.c` as its first program, `user/elf/ptyprobe.c`'s K rows as root and as 1000:1000 (`tests/mpx5-pty.d/linux/copy-*.txt`) | binary | black box: what `sendfile` and `splice` answer onto a pty's master and slave (the bytes the other end reads, a full end with O_NONBLOCK, SPLICE_F_NONBLOCK onto a full blocking slave, an output offset, a slave hung up, the background rule), onto /dev/null, /dev/full, an eventfd, an epoll descriptor and /proc/self/cgroup, with a count of 0, at the end of the file and from an empty pipe with no writer; boreutils' `cat` onto a slave |
| the same kernel and its sound modules (snd-intel8x0, snd-pcm-oss) under QEMU with an AC97 device (`tools/linux-sound`) | binary | black box: `sendfile` and `splice` onto /dev/dsp (`user/sound/dspprobe.c`'s two lines) |
| boreutils' `src/cat.lu` and wolf's runtime's `fs_copy_chunk` (`[os.fs.copy]`; the org's own) | `user/boreutils.pin`; wolf-lang's trunk | the order `cat` tries the calls in, and which answers make it fall back to the next |
| PAX's own `kernel/files`, `kernel/pty`, `kernel/console`, `kernel/user` (`write`'s targets) | this tree | read and extended |

## dw02 — the entropy contract

No kernel's, firmware's or C library's source was read. The image's programs were read at their pins for their
draws (the org's own repositories); C libraries were seen only as black boxes (recorded straces, and the probe's
ptrace of its own child).

| source | version | read, for |
|---|---|---|
| Intel Digital Random Number Generator (DRNG) Software Implementation Guide | rev. 2.1, 2018-10-17 | RDRAND and RDSEED's CPUID bits; the carry flag as the only sign of a value (5.2); ten retries (5.2.1); RDSEED's failures (5.3.1); the self tests and health tests (3.2.6, 3.2.7) |
| Intel SDM vol. 2 (CPUID, RDRAND, RDSEED) | the current edition | the instructions, the carry flag, the register zeroed on failure |
| AMD-SB-7055, "RDSEED Failure on AMD Zen 5 Processors" (CVE-2025-62626) | as published | a zero returned with the carry set; "treat RDSEED returning 0 equivalent to when CF=0" |
| INTEL-SA-00320 (CVE-2020-0543, SRBDS) | as published | RDRAND and RDSEED values sampled across cores; the microcode's mitigation |
| getrandom(2), random(4), random(7) | the Linux man-pages (man7.org, read 2026-11-12) | blocking until initialized, `EAGAIN` for `GRND_NONBLOCK`, `/dev/urandom` before initialization |
| uapi `include/uapi/linux/random.h` | Linux's uapi tree | `GRND_NONBLOCK`, `GRND_RANDOM` ("No effect"), `GRND_INSECURE` ("Return non-cryptographic random bytes") |
| wolf's specification `spec/11-os.md` §2 (`[os.random]`) and wolf's runtime `crates/wolf_rt/src/random.rs` | wolf-lang v0.2.39 (`3fc86f77`) | `os_random`'s one call (flags 0, `EINTR` retried) and its trap (exit 134) |
| boreutils, pelt, yew, burrow, den, lobo, wolf-std at `user/*.pin`'s revisions; PAX's own `user/` | the pins | which programs draw, how, and what each does on a failed draw (`notes/dw02-the-entropy-contract.md` §5) |
| ptrace(2) (`PTRACE_TRACEME`, `PTRACE_SYSCALL`, `PTRACE_O_TRACESYSGOOD`, `PTRACE_GETREGS`) | the Linux man-pages 6.9 | the probe's watch of the C library's start-up draw |
| QEMU's `-cpu` models (`max`, `max,-rdrand`, the default) | QEMU 8.2.2 | black box: CPUID read in the guest |
| the Intel Core i9-11900K's family (Rocket Lake): its published instruction-set extensions | Wikipedia's "Rocket Lake" and "RDRAND", read 2026-11-12 | RDRAND (Ivy Bridge and later) and RDSEED (Broadwell and later) |

## px130 — the kernel's log, a quiet console, dmesg

No kernel's, log daemon's, journald's, util-linux's, busybox's or C library's source was read. The record's form,
its seeks, -EPIPE and -EAGAIN are the kernel's documentation's; every answer the probe asks was then held to a
real Linux's own under QEMU (the lane host's installed kernel image, booted and never read).

| source | version | read, for |
|---|---|---|
| `Documentation/ABI/testing/dev-kmsg` (kernel.org, the uapi-adjacent ABI document) | trunk of 2026-11 | /dev/kmsg: one record a read, `PRI,SEQ,USEC,FLAGS;TEXT\n`, the escapes, -EAGAIN, -EPIPE and the reader moved on, SEEK_SET/SEEK_END/SEEK_DATA and -ESPIPE/-EINVAL, the `<N>` prefix's level and facility, LOG_USER for none or for the kernel's |
| `Documentation/admin-guide/sysctl/kernel.rst` | trunk of 2026-11 | `printk`'s four values, `dmesg_restrict` |
| `Documentation/core-api/printk-basics.rst` | trunk of 2026-11 | the levels' names and the default level of a line with none |
| syslog(2) | man-pages 6.19 | the actions 0-10, who may ask which, READ_ALL's "last len bytes since the last clear", CONSOLE_OFF/ON's save and restore, CONSOLE_LEVEL's 1-8, the errors |
| dmesg(1) | util-linux 2.39.3's manual (man7.org) | the options PAX's dmesg takes and their meanings |
| util-linux 2.39.3's dmesg | Ubuntu 24.04's, black box in a container (strace of each option) | its words and statuses when refused (`read kernel buffer failed`, `klogctl failed`, `clear kernel buffer failed`: Operation not permitted, exit 1), /dev/kmsg opened O_RDONLY\|O_NONBLOCK (O_RDONLY for -w), syslog(10) and syslog(3) when it cannot be, `-n err` sending 4 (a name's number + 1) |
| Linux 7.2.4 (the lane host's installed image) | black box under QEMU/KVM, `printk.devkmsg=on` | `tests/mpx5-kmsg.d/linux/`: every row of the probe as root and as 1000:1000 |
| pelt's README and docs/FRIENDLY.md (`wolffe-lang/pelt`) | `b80d6570` | the measurement: pelt friendly unless invoked as `sh`, and its friendly prompt's `den status --porcelain` with a 50 ms deadline |
| bootparam(7), kernel-parameters (kernel.org) | trunk of 2026-11 | `loglevel=`, `quiet`, `printk.devkmsg=` |

## USB refusal routing at login (pax#402)

This change reuses PAX’s own USB-redirection fixture and its documented USB 2.0/HID 1.11
descriptor layout. No external implementation source was read, and no descriptor bytes from the
physical KVM were available. The fixture is synthetic, not a claim about that device.

| source | version | read, for |
|---|---|---|
| PAX’s `tools/hotplug-session` | this tree | the existing USB-redirection protocol fixture, device and HID descriptor helpers; reused without changing that tool |
| PAX’s `kernel/xhci`, `kernel/log`, `kernel/kmsg` | this tree | live pointer records, existing line levels and the quiet framebuffer threshold; no change to descriptor selection or enumeration |
| PAX’s `user/login`, `user/sudo`, `user/dmesg` | this tree | the real login and privileged log read used by the end-to-end regression |

## px126 — process slots: 64 to 1024

No kernel's, C library's or shell's source was read: not Linux's, not any BSD's, not glibc's or musl's, not pelt's
beyond its pin.

| source | version | read, for |
|---|---|---|
| The man-pages project: clone(2), fork(2), wait(2), futex(2), pipe(2), sched_yield(2), getrusage(2), clock_gettime(2), getrlimit(2) (RLIMIT_NPROC: a limit on the real user's threads, the privileged exempt), proc_pid_status(5), proc_pid_stat(5), proc_sys_kernel(5) (`threads-max`, `pid_max`), pty(7), posix_openpt(3), unlockpt(3), ptsname(3), ioctl_tty(2) | 6.7 | `user/elf/slotprobe.c`'s calls and what it reads back; `notes/px126-process-slots.md`'s recommendation on RLIMIT_NPROC |
| POSIX.1-2024: XSH fork, waitpid, setsid, _exit's consequences (orphaned process groups); XBD 3 (orphaned process group), chapter 11 | 2024 | `process_ends`' children set, unchanged in meaning |
| Intel SDM vol. 3A §4.5 (4-level paging: one page table maps 2 MiB), §4.10.4 (INVLPG) | as px03's entry | the areas' region and its page tables taken at `start` |
| PAX's own `kernel/sched`, `kernel/fpu`, `kernel/process`, `kernel/procfs`, `kernel/vm`, `kernel/trace_state`, `boot/sched.S`, `boot/fpu.S`, `user/elf/ptyprobe.c` (the pty idioms), `tests/mpx5-pty` and `tests/mpx5-forks` (the suite's shape) | this tree | read and extended |
| pelt at `user/pelt.pin`'s commit and boreutils' `cat` at `user/boreutils.pin`'s, built unmodified by `tools/mkpelt` and `tools/mkboreutils` | the pins | black box: their thread counts on PAX (`/proc/<pid>/status`), pelt's `-c` |

## px159 — a wake-up for the readers of what changed; 64 KiB socket buffers

No kernel's source of any OS and no C library's source was read.

| source | version | read, for |
|---|---|---|
| pipe(7), unix(7), socketpair(2), socket(7) (SO_SNDBUF's meaning), eventfd(2), pty(7), poll(2), epoll(7), termios(3) (`cfmakeraw`) (the Linux man-pages) | 6.9 | what a reader and a writer of each wait for; the probe's hop over a pty in raw mode; a socket's buffer sized as a pipe's |
| Intel SDM vol. 2 (RDTSC) | as px88's entry | an urgent thread's first millisecond, by the time-stamp counter since its switch |
| PAX's own `kernel/sched`, `kernel/files`, `kernel/pty`, `kernel/console`, `kernel/ready`, `kernel/event`, `kernel/unix`, `kernel/user`, `tests/mpx6-latency` and `user/elf/latprobe.c` | this tree | every wait on a pipe, a socket, a pty, the console and an eventfd, and every wake of them, read; extended |

## The end's grace and a slow disk (pax#472)

No kernel's, init's or log daemon's source was read. The race was found in PAX's own code (kernel/user's
`end_processes`, kernel/timer's `ticks` and `delivered`, kernel/vblk's polled `wait`, user/logd's `finish`) and made
deterministic by holding the guest's disk to a few writes a second from QEMU, which the rows then use.

| source | version | read, for |
|---|---|---|
| QEMU's `-drive` throttling options (`throttling.iops-write`) and HMP's `block_set_io_throttle` and `info blockstats` (qemu.org documentation) | QEMU 8.2.2 and 11.1.2, run | a disk that takes each write at most N times a second, set from boot by `-set drive.d0.throttling.iops-write=N` (checked: `info block` says `iops_wr=N`) or at a moment from the monitor |
| fsync(2), sigaction(2), nanosleep(2) | man-pages 6.19 | the probe's late daemon: its writes synced, its SIGTERM handler, its 100 ms step |
## termios2 terminal attributes

No kernel's or C library's implementation source was read. The layout and requests are Linux's x86-64 ABI;
speed conversion, PTY flag normalization, master/slave sharing and fault behavior were measured as a black box.

| source | version | read, for |
|---|---|---|
| TCGETS(2const), TCSETS(2const), termios(3) | Linux man-pages 6.19 | the 44-byte termios2 layout, BOTHER and numeric speeds, the three set actions, and libc's terminal functions |
| Linux 7.2.4, run with static probes in containers | binary | `user/elf/termios2probe.c`: every input/output baud encoding, BOTHER, legacy interoperation, the master's setters, short and read-only buffers, flushing, `tcgetattr`, `tcsetattr`, `cfgetispeed`, `isatty` and window-size-based column layout; observed references in `tests/mpx5-pty.d/linux/termios2*.txt` |
| glibc 2.44 and GCC 16.2.1; pelt at `00c12d72abf0d2783afbb43c91c901abd4eb4083` | binaries and the project's own shell | the same C probe linked statically against glibc 2.44, and an unmodified static pelt reaching its interactive prompt |
| PAX's own `kernel/console`, `kernel/pty`, `user/elf/ptyprobe.c`, `tests/mpx5-pty` | this tree | the shared terminal state, job-control and flush rules, and the existing terminal regression rows |
## Console application input

No other operating system's implementation source was read. The Linux VT's saved keyboard rows remain unchanged;
bare Alt+Left/Right intentionally use xterm's application encoding instead of reserving an unimplemented VT switch.
Alt+Fn is unchanged.

| source | version | read, for |
|---|---|---|
| XTerm Control Sequences, Mouse Tracking and SGR mouse encoding | the documented 1000, 1002, 1003 and 1006 modes | clicks, held-button motion, buttonless motion as Cb 35, modifier bits, 1-based coordinates and releases |
| QEMU QMP `query-qmp-schema` and `input-send-event` | QEMU 8.2.2, queried without a guest | resolve the QKeyCode enum through command argument references; save its schema for the off-boot regression; send uppercase text as Shift plus lowercase QKeyCode events |
| PAX's own `kernel/console`, `kernel/screen`, `kernel/files` and yew's input decoder, mouse routing and context-menu geometry | the projects' own code | the tracking-mode handoff, foreground ownership, event bytes, menu hit tests and the absence of a VT-switch action |
| Console pointer and keyboard probes under QEMU | captured before and after the change | exact SGR bytes for the three tracking modes, ownership and foreground guards, Alt-arrow bytes, unchanged Alt+Fn and F1–F5; a real yew menu's hover and click frames |

## px164 — an inode's change lost under write-back

No kernel's, file system's or C library's source was read, and no e2fsprogs source. The probe's calls are the man
pages'; e2fsprogs is run as a black box.

| source | version | read, for |
|---|---|---|
| chmod(2), getdents64(2), lstat(2), open(2), read(2), write(2) with O_APPEND, fork(2), kill(2), sync(2), proc(5) (`/proc/meminfo`), mmap(2) | man-pages 6.x | `user/elf/churn.c`'s calls and what each one changes |
| e2fsprogs' `mke2fs -d`, `debugfs` (`stat`, `dump`), `e2fsck -fn`, `dumpe2fs -h` | 1.47.0 (the pinned image's, or the toolchain image's own) | black box: the rows' disk made from a tree, and every inode's mode and access time, the appended log's bytes and the volume's consistency read back from it |
| the ext2 layout documents kernel/ext2's header names | as there | which block of a group is its inode table (a line's block number read as a table block) |
| PAX's own `kernel/ext2`, `kernel/block`, `kernel/tree`, `kernel/fstab`, `kernel/signal`, `kernel/sched`, `user/init`, `user/disktools/paxext2` | this tree | where a change and its mark are apart; who raises SIGKILL; the installed root's layout; extended (`kernel/ext2`, `kernel/block`) |

## px162 — the installer's ext3 root: paxext2's journal, the two profiles

No kernel's, e2fsprogs' or installer's source was read: not Linux's `fs/ext4` or `fs/jbd2`, not e2fsprogs'
`lib/ext2fs` or `misc/mke2fs.c`, not any distribution's installer. The journal paxext2 writes is empty, so no
replay or commit rule is new here; those stay px68's.

| source | version | read, for |
|---|---|---|
| `Documentation/filesystems/ext4/journal.rst` | as px68's entry | the v2 journal superblock `paxext2 --journal` writes in the journal's first block, big-endian: the magic, block type 4, `s_blocksize`, `s_maxlen`, `s_first` 1, `s_sequence` 1, `s_start` 0 (an empty log), `s_uuid` (the volume's) and `s_nr_users` 1 |
| `Documentation/filesystems/ext4/super.rst` | as px68's entry | `COMPAT_HAS_JOURNAL` 0x4, `s_journal_inum` (8), `s_jnl_blocks` (the journal inode's 15 block words, then `i_size_high` and `i_size`) and `s_jnl_backup_type` 1 |
| mke2fs(8) | e2fsprogs 1.47.0's | a journal of at least 1024 blocks (`-J size=`); the 16 MiB size, the 64 MiB floor and the quarter-of-the-volume ceiling are PAX's own |
| e2fsprogs 1.47.0 (`mke2fs -t ext3 -b 4096 -J size=16`, `dumpe2fs -h`, `e2fsck -fn`), the pinned image's | 1.47.0 | black box: `tests/mpx6-disktools.d/ext3.py` holds paxext2's journal superblock and dumpe2fs's journal lines to mke2fs's at 64, 448 and 1024 MiB, and every image to `e2fsck -fn`; `tests/mpx6-install` checks each installed root with them, and the power-cut row's root before and after PAX's replay |
| PAX's own `kernel/ext2`, `kernel/journal`, `user/install`, `user/disktools/paxext2`, `tests/mpx6-install` | this tree | read and extended: the plan, its token, the written root's check, the installed `limine.conf` and `/etc/fstab`, the upgrade's texts |

## px162, the second part — a journal a program can prove: /proc/fs/jbd2 and /sys/dev/block

No kernel's source was read: not Linux's `fs/jbd2`, `fs/proc` or `drivers/base`. paxage's own check
(`src/qualify/qualify.lu` in paxage's tree) says what a program asks: statfs's type, stat's `st_dev`, the name
`/sys/dev/block/<major>:<minor>` links to, and an entry of `/proc/fs/jbd2` named `<that name>-…`.

| source | version | read, for |
|---|---|---|
| `Documentation/ABI/testing/sysfs-dev` | Linux's master, read 2026-11-18 | `/sys/dev/block` holds links named `<major>:<minor>`, from stat(2)'s numbers, to the device's sysfs directory |
| black-box Linux 7.2.14-arch1-1 on QEMU 8.2.2 (q35, TCG), an ext3 disk and an ext2 disk, `notes/px162/jbd2look.c` as init (`notes/px162/jbd2.sh`; the record `notes/px162/linux-jbd2.txt`) | 7.2.14 | run, never read: `/proc/fs/jbd2` (0555) is there with no journal; a read-write ext3 mount of `vda` adds the directory `vda-8` (the device's name, the journal's inode) holding `info` (0444, jbd2's statistics, not PAX's lines); plain ext2 adds nothing; the unmount takes it away; `/sys/dev` is 0755 and each `/sys/dev/block/<major>:<minor>` a 0777 link into `/sys/devices/…/block/<name>`. Two answers PAX does not copy: Linux lists a read-only ext3 mount's journal, and keeps an aborted journal listed (the `abort` remount option of `Documentation/admin-guide/ext4.rst`) until the unmount. PAX lists a journal only while a sync on its volume is journalled (read-write, not failed), which is what the entry is taken as proof of |
| PAX's own `kernel/procfs`, `kernel/files`, `kernel/ext2`, `kernel/journal`, `tests/mpx6-journal.d` | this tree | read and extended: the fixed entries, a device's dynamic references (px79's), the link `/proc/mounts` already is (px67's), the J11 probe and its QEMU fault injection |

## px133 — logd, the kernel's log on disk; the login records; last and lastb

No log daemon's, logrotate's, init's, login's, sshd's, util-linux's or C library's source was read. The records'
layout is utmp(5)'s; how Linux's own programs fill it and how util-linux's last and lastb print it were measured
black box in a container of Ubuntu 24.04.5, on records those programs wrote and on records written by hand.

| source | version | read, for |
|---|---|---|
| utmp(5), wtmp | man-pages 6.19 | the record (x86-64: 384 bytes, 32-bit time and session), its kinds, `~` with `reboot` and `shutdown`, a logout as DEAD_PROCESS with no user, utmp's slots |
| last(1), lastb | util-linux 2.39.3's manual (man7.org) | the options, the readers' columns, `crash`, `down`, `still logged in`, `gone - no logout` |
| who(1), lastlog(8) | man-pages 6.19, shadow 4.13's manual | who reads utmp; what lastlog is (not built) |
| login.defs(5) | shadow 4.13's manual | FTMP_FILE, LOG_UNKFAIL_ENAB (a name no account has kept as `UNKNOWN`) |
| syslog(3), syslog.conf(5) | man-pages 6.19, rsyslog's manual | the facilities' and levels' names a kern.log line uses |
| logrotate(8) | logrotate 3.21's manual | rotation by size, `.1` to `.N`, a new file with the old one's mode |
| dev-kmsg (`Documentation/ABI/testing/dev-kmsg`) | trunk of 2026-11 | the record logd reads, -EPIPE when the ring overtook a reader, -EAGAIN at the end |
| fsync(2), poll(2), sigaction(2), clock_gettime(2), uname(2) | man-pages 6.19 | logd's flush, its wait, the SIGTERM's sender (si_code SI_KERNEL, si_pid), the boot's start on the wall clock, the kernel's release |
| the Filesystem Hierarchy Standard | 3.0 | /var/log, /var/run (/run) |
| Ubuntu 24.04's login (`login` 1:4.13+dfsg1-4ubuntu3.2) | black box on a pseudo-terminal in a container, px106's bare PAM | its utmp record, its btmp records for a refused try (USER_PROCESS, `UNKNOWN` for a name no account has), no wtmp record |
| OpenSSH 9.6p1's sshd (Ubuntu's `openssh-server` 1:9.6p1-3ubuntu13.20) | black box on loopback in a container | a pty session's USER_PROCESS and DEAD_PROCESS in wtmp and utmp, nothing for a command with no pty, a refused password's LOGIN_PROCESS on `ssh:notty` in btmp |
| util-linux 2.39.3's last and lastb (Ubuntu's `util-linux` 2.39.3-9ubuntu6.6) | black box in a container, 87 runs on hand-written files and a calibration | every column, the end column's forms, the lengths, `FILE begins`, a session whose process started after its record `gone - no logout`, the refusals' words and statuses |

## px125 — PAX for a terminal multiplexer (the readiness probe, Ctrl-Space, the box-drawing glyphs)

No kernel's, terminal emulator's, multiplexer's or C library's source was read: not Linux's, not xterm's, not any
other terminal's or multiplexer's. Ubuntu was measured as a black box with the probe's own static binaries.

| source | version | read, for |
|---|---|---|
| man-pages `pty(7)`, `unix(7)` (`SO_PEERCRED`, `SCM_RIGHTS`, abstract names), `epoll(7)`, `signal(7)`, `termios(3)` (`cfmakeraw`), `credentials(7)`, `setsid(2)`, `prctl(2)` (`PR_SET_CHILD_SUBREAPER`), `eventfd(2)`, `timerfd_create(2)`, `signalfd(2)`, `ppoll(2)`, `sendmsg(2)`, `cmsg(3)`, `ioctl_tty(2)` (`TIOCSWINSZ`, `TIOCGPTN`, `TIOCGSID`) | man-pages 6.x | the A rows' questions and the calls `user/elf/muxprobe.c` makes |
| man-pages `console_codes(4)`, man7.org's HTML copy, sha256 `3cabfae601fcb7e50f1b09e6e3feae742f225a59e114af8e63ee08a07981da77` | Linux man-pages 6.19, 2026-07-29 | which sequences the Linux console documents (RI, SCOSC/SCORC, DECIM, DECOM, DECAWM) and which it lists as not implemented (DCS, SOS, PM); the B1 and B6 verdicts and the console issue |
| POSIX.1-2024, XBD 11 (General Terminal Interface) | 2024 | the controlling terminal, the foreground process group, the special characters |
| **XTerm Control Sequences**, as px117's entry (by its digests) | as px117 | what each B case expects xterm to draw, answer or send: the alternate screens, DECSC/SCOSC, DECSTBM, RI, IL/DL/ICH/DCH/ECH, EL/ED, SU/SD, REP, IRM, DECOM, DECAWM, CHT, SGR (the 16, 256 and direct colours, the underline styles), DA1/DA2/DA3, DSR, CPR and DECXCPR, DECRQM, XTVERSION, OSC 10, DECRQSS, XTGETTCAP, DECSCUSR, bracketed paste and focus, the PC-style function keys and their modifiers, OSC 0/2/8/52, DCS, APC, PM and SOS (`tests/mpx7-mux.d/cases.py`) |
| the kitty keyboard protocol's query `CSI ? u` | the sequence alone | B4's question whether the console answers it (it does not); no document or source read beyond the sequence |
| ECMA-48, as px19's entry | 5th ed. | the control functions' names |
| **Spleen 8x16**, as the font's entry (vendored, BSD-2-Clause) | 2.2.0 | its own glyphs for U+2500-U+257F, U+2190-U+2193, U+E0A0-U+E0A2 and U+E0B0-U+E0B3, taken by `tools/mkfont` through `font/extent.txt`; no other font consulted |
| wolf-std at `77cf3210a82c93dc05ded987c249bb69e79b0a89` (the org's own, public): `std/term`, `std/process`, `std/signal`, `std/net` and `std/net/unix`, `std/fs` | `77cf3210` | the calls `user/muxwolf` makes and the two it lacks (the wolf-std issues) |
| wolf 0.2.39, the release archive for x86_64-unknown-linux-gnu, sha256 `53f75d2b2dd79c0532b21920bc9f073098154aa0133caa2405209a1ef2af0457` | 0.2.39 | builds `user/muxwolf` (`tools/mkmuxwolf`) |
| Ubuntu 24.04.5 in the suite's container (`localhost/px75-ubuntu:2`), on a Linux 7.2 host | binary | black box: the same static `muxprobe` and `muxwolf` as pid 1 on a pseudo-terminal (`tools/linux-tree`), the references in `tests/mpx7-mux.d/linux/` with their digests in `record.meta` |
| QEMU 8.2.2 (Ubuntu's `qemu-system-x86`): `-device VGA` with `vgamem_mb=64`, `xres=2560`, `yres=1440`; the i8042; the monitor's `screendump` and `sendkey` | binary | black box: B7 at the target machine's display size; B5's keys typed at the PS/2 keyboard |
| px123's rows in `tests/mpx5-burrowd` (B19-B27: a terminal over `ssh -t`, its size, a resize, Ctrl-C, Ctrl-\, Ctrl-Z) | px123's branch | cited for A.3, A.4 and B8, not run here |
| PAX's own `kernel/sched` (`SLOTS`), `kernel/ready`, `kernel/pty`, `kernel/unix`, `kernel/console`, `kernel/screen`, `kernel/user`, `tools/linux-tree`, `tools/ps2-session`, `tools/screen-ref`, `user/elf/vtcases.c`, `tools/mksigwolf` (the probe's builder's shape) | this tree | read and extended |
## px124 — pid 1 stays: a logout at the console, and a runtime directory for each account (pax#352)

No init's, getty's, login's, systemd's or any kernel's source was read, and no C library's or shell's. What was:

- **init(8)**, **getty(8)** and **login(1)** (Ubuntu 24.04's manual pages): what pid 1 and the console's login are
  to each other, a login started again when it ends.
- **setsid(2)**, **ioctl_tty(2)** (`TIOCSCTTY`, `TIOCNOTTY`: a session leader that gives its terminal up sends its
  foreground group SIGHUP and SIGCONT; `TCGETS`, `TCSETSW`), **termios(3)**, **wait4(2)**, **kill(2)**,
  **mount(2)** and **proc_pid_stat(5)** (`session`, field 6; `tty_nr`, field 7) (man-pages 6.7), and the x86-64
  psABI and the syscall table's numbers for `user/init/init.S`.
- **POSIX.1-2024** XBD 11.1 (sessions, controlling terminals, the controlling process and its terminal's hangup)
  and XSH `_exit` (an ending controlling process's foreground group sent SIGHUP; orphaned groups).
- **The XDG Base Directory Specification** (0.8): `$XDG_RUNTIME_DIR`, owned by the user alone, mode 0700, its
  lifetime bound to the user's logins; **pam_systemd(8)**, **logind.conf(5)** and **loginctl(1)** (`/run/user/$UID`,
  its owner and mode, `KillUserProcesses`: a session's processes ended when it ends; `enable-linger`: a user's
  directory and services kept past the last logout) as published text, for the directory's place, its lifetime
  (PAX keeps it from boot to shutdown, as lingering does: notes/px124-pid-1.md) and the hangup's shape.
- **bash(1)**'s `logout` builtin ("Exit a login shell"), as a page.
- PAX's own `user/login/login.lu` (its boot duties, moved), `user/auth/secret.lu`, `user/sudo/sudo.lu` (`ts_key`:
  the terminal's record names the session leader's start time), `kernel/sched` (`setsid`, `take_tty_of`,
  `drop_tty_of`, `tty_leaves`, `reparent`, `process_ends`), `kernel/signal` (pid 1 spared a default action),
  `kernel/user` (`end_processes`, `the_end`), `kernel/files` (mount(2)'s tmpfs, the console terminals' owner and
  mode), `kernel/procfs` (`/proc/PID/stat`), `kernel/kmain_console.lu` (the run list, init's end),
  `user/termwolf/tio.S` and `user/install/raw.S` (the membrane's shape), and the wolf runtime's `os_fork` (the
  org's own, wolf-lang's `crates/wolf_rt/src/fork.rs`: the child's table, why a raw fork would be unsound).

## px156 — pid 1 reaps what it is handed, runs the boot's duties once, and records a logout (pax#352)

No init's, login's, util-linux's or any kernel's source was read, and no C library's or shell's. What was:

- **utmp(5)** (man-pages 6.7): `DEAD_PROCESS`, and init's part in it (when init finds that a process has ended, it
  finds its utmp entry by `ut_pid` and marks it `DEAD_PROCESS`), for init's record of a console session's end;
  `BOOT_TIME` for the boot's record, which moved from login to init unchanged.
- **uname(2)** (`struct utsname`: the release the third of six 65-byte fields), for `user/init/init.S`, read as
  `user/logd/raw.S` reads it.
- **fork(2)**, **setsid(2)**, **pipe(2)**, **open(2)**, **read(2)**, **clock_gettime(2)** (`CLOCK_MONOTONIC`),
  **wait4(2)** and **proc_pid_stat(5)** (`state`, field 3; `ppid`, field 4; `session`, field 6; `starttime`, field
  22), for `user/elf/orphan.c` and rows I14 and I15: a zombie is `Z`, an ended and reaped process has no
  `/proc/PID`.
- **login(1)** and **init(8)** (Ubuntu 24.04's manual pages): a login started again in its session is not a new
  boot.
- PAX's own `user/init`, `user/login/login.lu`, `user/auth/utmp.lu` (`ut_boot`, `ut_logout`, `ut_read`),
  `user/last/last.lu` (`-e`, `--time-format iso`), `user/logd/raw.S` (uname's shape), `tests/mpx6-logs` and
  `tests/mpx5-burrowd.d/rows.py` (the trees' installed shape).
- Black-box: the shell as pid 1 on a trunk image, which leaves an orphan that ended as a zombie whose parent is 1,
  and runs the hooks, `pax-boot-status record` and sudo's emptying again at `exec /bin/login` (the rows' red take).

## px161 — SMP stage 1: every application processor started, its own state, parked idle

No kernel's, firmware's or bootloader's source was read: the bootloader is a black box run by its protocol, and its
processors' parked state was read from QEMU's register dump, not from its code.

| source | version | read, for |
|---|---|---|
| The Limine protocol, PROTOCOL.md: the MP (Multiprocessor) feature (the request, its x2APIC flag, the response, `struct limine_mp_info`, `goto_address` with release and acquire, `extra_argument`), the Stack Size feature, the x86-64 machine state at entry (base revisions 5 and 6: the local APIC on every processor, the LVT entries masked) | limine-protocol `3a0526b7` (Limine 12.9.1, `boot/limine.pin`) | the request in `boot/start.S`, `kernel/boot_info`'s MP response, `kernel/smp`'s hold and release, `boot/isr.S`'s `pax_ap_hold` and `pax_ap_entry` |
| Limine's CONFIG.md | v12.9.1 | that no configuration option turns the MP feature off: `nosmp` is the kernel's word |
| Intel SDM vol. 2: SWAPGS, SYSCALL, SYSRET, IRET, RDMSR, WRMSR, LGDT, LTR, LIDT, MOV to CR3, XSETBV, HLT (and what ends it with interrupts off), STI's shadow | as px09's and kw10's entries | the GS step at every change of ring, the application processor's hold, entry and idle |
| Intel SDM vol. 3A §2.5 (CR0, CR4), §2.6 (XCR0), §3.4.4 (FS and GS bases in 64-bit mode), §5.8.8 (SYSCALL and SYSRET, the window before the stack switch), §6.7.1 (the NMI's blocking until IRET), §6.14.1 (the 64-bit interrupt gate), §6.14.5 (the interrupt stack table), §7.7 (the 64-bit TSS), §9.4 (INIT, wait-for-SIPI), §11.4-§11.6 (the local APIC, the ICR, NMI and INIT delivery), §11.5.4 (its timer), §11.9 (the spurious vector), §11.12 (x2APIC: the ICR as one MSR, xAPIC to x2APIC directly) | as px76's and kw10's entries | per-processor GDT, TSS and IST stacks, the control state an application processor takes from the boot processor, its tick, the hold's gate and its one NMI, INIT for a processor not run, the NMI the test sends |
| Intel SDM vol. 4: IA32_GS_BASE (0xC0000101), IA32_KERNEL_GS_BASE (0xC0000102), IA32_EFER, STAR, LSTAR, FMASK, IA32_APIC_BASE | as px09's entry | the GS bases each ring sees, and the MSRs mirrored |
| QEMU's monitor (`stop`, `cont`, `info registers -a`) | QEMU 8.2.2, run | every processor's RIP, RSP, GS, GDT, TR, IDT, CR0, CR3, CR4 and EFER from outside the guest, for tests/mpx6-cpus |
| The processor census (`tests/mpx6-cpus.d/inventory.json`, `protections.json`), and PAX's own `kernel/gdt`, `kernel/idt`, `kernel/apic`, `kernel/timer`, `kernel/interrupts`, `kernel/sched`, `kernel/procfs`, `kernel/cpus`, `boot/isr.S`, `boot/user.S`, `boot/sched.S`, `tests/mpx6-cpus` | this tree | read and extended |

## The games at lair a3d39ae2: pack d6fd1ffb, cub 16c42302, trail b51d854d

No game's or engine's source was changed, and no terminal's, kernel's or C library's source was read. Each game and
its engine are the organisation's own repositories, read and built unmodified by their own tools, as the games' first entry in this file says.

| source | version | read, for |
|---|---|---|
| `wolffe-lang/pack` `d6fd1ffb84e93cf14e97e6d34a5bb51fcb358658`, `wolffe-lang/cub` `16c4230202236c55b85c81cbf053fc5a371c0d47`, `wolffe-lang/trail` `b51d854d84a4972f85c69698ab5c8c597a7c78c3` (codeload archives `903cf2da…`, `6d8e7de0…`, `ebe45030…`, each read twice) | the pins | `lair.pin` (a3d39ae2 in all three), `docs/GLYPHS.md` (the union, 273), `src/` for what the games write to a terminal, ask of it and keep on disk (cub's keyboard session, its score's WAVs, its saves list), the cases and goldens `tests/mpx6-games` reads (unchanged since the previous pins), each flag the suite and `user/console/games.keys` pass |
| `wolffe-lang/lair` `a3d39ae29854f8ae970fe28bb7b9a9ab3c20a3f8` (archive `dcca1600…`, read twice), and its diffs from `aa6c4dc0`, `74b89744` and `57870143` | the pin | `docs/KEYS.md`, `docs/SOUND.md`, `src/term/term.lu` (the enter and leave bytes, unchanged; the keyboard query, push and pop), `src/input/input.lu` (the legacy projection), `src/tier/tier.lu`, `tools/fetch-toolchain` and `tools/lib-fetch.sh` (`fetch_url_argv`: the row in `tools/mkgames`), `wolf-toolchain.toml` (wolf 0.2.42, lupin 0.1.63, std `d58f9e1c`) |
| wolf-lang's `CHANGELOG.md` at `v0.2.42`, the entries 0.2.36 to 0.2.42 | 0.2.42 | what the new compiler's programs ask of Linux at start and of a terminal (`RAW_LF`) |
| PAX's own `tests/mpx6-games`, its `compare.py`, `tools/mkgames`, `tools/ps2-session`, `tools/ci-plan`, `kernel/tree` (the writable tree's cap), `kernel/user`'s call table, the console's entries in `README.md`, `kernel/README.md` and `notes/px58-yew-on-pax.md`, `notes/px125-multiplexer-readiness.md` (B4: no answer to `CSI ? u`) | this tree | the rows the move must keep, the console's answer to cub's query, and the room cub's WAVs take |
| the games suite's serial logs from the hosted run at the previous pins (pax#615's tier-all run) | binary | cub's query written three times there and no push after it: the console's answer measured before the move |

## The games built from PAX's cache: lair and the engine's toolchain archives fetched once

No game's or engine's source was changed. The games' and the engine's own tools were read for the inputs they
document, and are run unmodified with them.

| source | version | read, for |
|---|---|---|
| the games' `tools/fetch-lair` (one file in all three: pack `d6fd1ffb`, cub `16c42302`, trail `b51d854d`) | the pins | `LAIR_GIT`, the source it takes in place of GitHub, and its check that the commit staged is the pin's |
| `wolffe-lang/lair` `a3d39ae29854f8ae970fe28bb7b9a9ab3c20a3f8`: `tools/fetch-toolchain`, `tools/lib-toml.sh`, `wolf-toolchain.toml` | the pin | `LAIR_ARCHIVE_DIR` and the archive names it looks for there (`<name>-<version>-<target>.tar.gz`), its digest check either way, `host_target` and `toml_value` (which tools/mkgames calls to name and hold the archives as the engine does), and its std fetch, which has no local source (lair#44) |
| PAX's own `tools/fetch-retry`, `tests/fetch-retry-selftest` (R9, R11, U9) and the games build's log in the head record of the games' move | this tree | where a source fetch and a download must go, and what a games build fetched before this change (lair 3 times, each archive 3 times, wolf-std 3 times) |
| git's own documentation of `uploadpack.allowAnySHA1InWant` (`git help config`) | git 2.50 | a fetch by commit from the cache's bare repository, which a ref there also allows |

## pax#718 — how much a new program may be given: execve's argument limits

No Linux source, no C library's source and no other kernel's source was read: Linux's rule was measured by running
one freestanding probe against it, and the zero-byte test is a textbook's.

| source | version | read, for |
|---|---|---|
| man-pages `execve(2)` ("Limits on size of arguments and environment": a quarter of the stack limit, the 32-page floor, MAX_ARG_STRLEN; E2BIG; "Interpreter scripts"), `sysconf(3)` (_SC_ARG_MAX), `getrlimit(2)` (RLIMIT_STACK), `xargs(1)` (`--show-limits`) | man7.org, fetched 2026-12-09 | the rule's shape and the names; every figure was then measured |
| POSIX.1-2024: exec (E2BIG, ARG_MAX), `<limits.h>`, xargs | pubs.opengroup.org, 2026-12-09 | what a portable program may assume |
| black-box Linux 7.2.4 (an x86-64 host, in Ubuntu 24.04's toolchain container): `user/elf/argprobe.c` run natively under `prlimit --stack` at 64 KiB, 128 KiB, 256 KiB, 512 KiB, 1 MiB, 8 MiB, 64 MiB and unlimited; `user/elf/argmax-libc.c` (glibc's `sysconf(_SC_ARG_MAX)`) and `getconf ARG_MAX` at each | measured | the rule `kernel/procfs`' `arg_max` and `kernel/process`' `arg_limit` state: the strings with their NULs, eight bytes for each pointer the caller passed and the filename with its NUL, at most a quarter of the stack limit clamped to [131,072, 6,291,456]; 131,072 bytes a string with its NUL; through `#!` the rewritten strings at the caller's pointer count and the script's path once more; below a 256 KiB stack a vector the stack cannot hold taken, its program killed by SIGSEGV after exec (the difference kernel/README.md names) |
| the same probe through `tests/mpx3-args` on the host's Linux beside PAX, at the suite's own path | measured at every run | every row's answer, and the most taken, held equal |
| H. S. Warren, Jr., *Hacker's Delight*, 2nd ed., section 6-1 (find the first 0-byte) | the book | `boot/tree.S`'s `pax_scan_nul`, eight bytes a step |
| Intel SDM vol. 2: BSF; MOV; the addressing forms | as px108's entry | the same routine |
| PAX's own `kernel/execctx`, `kernel/process` (`prepare_exec`, `interp_args`, `build_stack_exec`), `kernel/uaccess`, `boot/sched.S`, and `tests/mpx6-smp.d`'s exec census | this tree | read and changed |

## pax#852 — where a woken thread joins the queue, and how long a sleep is

No Linux source and no other kernel's source was read; nothing was copied. The urgency credit is bounded by the run
before a wait and by the urgent wake's starvation bound. A RESCHED goes to the processor whose thread has run
longest. Both are written from this kernel's own rules and its own measurements.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/sched` (the run queue, `wake_urgent`, `starved`, `shielded`, `share`, `kick`, `preempt`, `run_next`, `account`, `wake_sleepers`, `futex_wake`), `kernel/timer` (`tick`, `follow_clock`), `kernel/clock`, `kernel/smp` (`resched`), `kernel/percpu`, `kernel/user` (`sleep_until`), `kernel/ready`, `kernel/futex`, `kernel/socket`, `kernel/console` and `boot/sched.S` | this tree, `9f849bb6` | read and changed: where a timed or futex wake joins, which busy processor an urgent wake interrupts, the first tick at or after a deadline |
| PAX's own `tests/mpx6-smp` and `tests/mpx6-smp.d` (probe, rows, test words, the censuses, knob-selftest), `tests/mpx5-slots.d/scheduler-layout.py`, `tests/mpx6-cpus.d` | this tree | the wake kind's rows added, every census kept whole |
| this project's measurements of interactive lag on the bare-metal machine (a 1 ms sleep crossing two tick boundaries; timed wakes behind computing threads; urgent wakes waiting for a tick beside busy processors) | measured, 2026-12-14 | the paths changed and the rows' red values |
| burrow's own `src/ssession/ssession.lu` (the session loop's waits) | this project's ssh | which waits the ssh daemon makes: poll with 5 ms timeouts |

## pax#907 — a commit counted only after its blocks are on the disk

No Linux source and no other kernel's or file system's source was read; nothing was copied. The ring's reservation,
the tickets and the journal's checks are written from this kernel's own chain and journal; the rows hold them to
QEMU's own request trace and to pinned e2fsprogs run as black boxes.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/block` (`aio`, `ch_put`, `ch_flush`, `ch_mark`, `reached`, `status`, `ch_wait`, `run`, `write_now`, `take_clean`, `hand_pick`, `snap`, `raw_start`, `p2_end`, `start`, `usb_disk`), `kernel/journal` (`commit`, `commit_start`, `finish`, `commit_now`, `checkpoint`), `kernel/ext2`'s and `kernel/tree`'s sync paths and `kernel/files`' raw I/O | this tree, `d3c700e1` | read and changed: every caller of the chain checked for a disk with no chain and for an append refused |
| PAX's own `tests/mpx6-journal` and `tests/mpx6-journal.d` (`fail-closed.py`, `wx.py`, the guard and WX test kernels), `tests/mpx6-smp.d` (`chain-ring.py`, `mm-census.py`, `mm-contexts.py`), `tests/mpx6-cpus.d`, `tools/build-kernel`, `tools/qemu-halt`, `tools/jorder` | this tree | the JQ rows, their test words and test kernel, CHAIN-RING, every census kept whole |
| e2fsprogs 1.47.0 (`mke2fs -t ext3 -d`, `e2fsck -fn`, `e2fsck -E journal_only`, `debugfs`: `bmap`, `dump`), QEMU's virtio-blk trace events and blkdebug's injected write errors, as px68's entries | run, never read | the JQ rows' fixture, the replay of a cut disk's copy, the bytes a sync promised, the FLUSH requests each disk saw |

## pax#901 — a failed command fails the journals of the volumes it touched

No Linux source and no other kernel's or file system's source was read; nothing was copied. The fault count, its
charges and the read purposes are written from this kernel's own block layer, file system and journal; the rows hold
them to QEMU's own request trace and to pinned e2fsprogs run as black boxes.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/block` (`request`, `flush`, `reap`, `launch`, `launch_chain`, `prefetch`, `take_clean`, `hand_pick`, `write_slot`, `cached`, `read_data_run`, `rw`, `rw_pages`, `raw_start`, `claim`, `claimed`, `books`, `journal_errors`), the four drivers' completion paths (`kernel/vblk`, `kernel/nvme`, `kernel/ahci`, `kernel/usb_storage`: they write a request's words 4 and 5 alone), `kernel/ext2` (`get`, `dget`, `rspan`, `wspan`, `xw_tail`, `target`, `corrupt`, the unmount's clean state), `kernel/journal` (`load`, `failed`, `abort`), `kernel/tree`, `kernel/volume`, `kernel/files`' raw I/O and `sendfile`, `kernel/fstab`'s file reads (unchanged) | this tree, `d3c700e1` and pax#907 | read and changed: every place a command finishes, every reader of a file's blocks, the journal's baseline |
| PAX's own `tests/mpx6-journal` and `tests/mpx6-journal.d` (`fail-closed.py`, `fail-closed.c`, `layout.py`, `jq.py`), `tests/mpx6-smp.d` (`chain-ring.py`, `fs-census.py`, `mm-census.py`, `mm-contexts.py`), `tests/mpx6-cpus.d`, `tools/mkgpt`, `tools/mkinitramfs`, `tools/mkimage`, `tools/qemu-run` | this tree | the J901 rows, their probe, witness build and fixtures, FAULT-PURPOSE, every census kept whole |
| e2fsprogs 1.47.0 (`mke2fs -t ext3`/`ext2`/`ext4 -d`, `e2fsck -fn`, `debugfs`: `dump`), QEMU's virtio-blk trace events and blkdebug's injected read, write and FLUSH errors (`sector`, `once`, state counted on reads or writes), as px68's entries | run, never read | the rows' fixtures, the bytes each kept volume holds, the failed requests each row made |

## pax#923 — a disk that refuses writes takes no other disk's buffers

No Linux source and no other kernel's or file system's source was read; nothing was copied. The give-up, its turns,
counts and lines, and the volume's sticky error are written from this kernel's own block layer, file system and
flusher. Linux's behaviour is taken from its documentation alone (write-back errors reported to fsync once a file;
per-device dirty limits), to say where PAX differs. The rows hold it to QEMU's blkdebug and pinned e2fsprogs run as
black boxes.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/block` (`reap`, `ch_finish`, `ch_settle`, `launch_chain`, `write_slot`, `victim`, `hand_pick`, `prefetch`, `make_room`, `jforget`, `unhash`, `fault`, `summary`), `kernel/ext2` (`sync`, `sync_start`, `sync_finish`, `unmount`, `remount`, the mount), `kernel/fstab` (`pax_flushd`), `kernel/tree` (`writeback`, `shared_pending`), `kernel/journal` (`checkpoint`, `failed`) | this tree | where a write completes, what the cache may give up, how a volume answers |
| Linux's documentation of write-back errors and fsync, and of `/sys/class/bdi/<device>/max_ratio` and `vm.dirty_ratio` | current | the behaviour PAX chose to differ from, and why |
| Linux's ext2 and ext4 documentation of the `errors=` mount option, and tune2fs's manual page (`-e`) | current | the nearest Linux behaviour to the read-only volume after a metadata give-up, and how PAX differs |
| e2fsprogs 1.47.0 (`mke2fs -t ext2`/`ext3 -d`, `debugfs`: `bmap`, `blocks`, `dump`, `e2fsck -fn`), QEMU's blkdebug injected write errors (`sector`, `once`) | run | the rows' images, faults and checks |

## pax#926 — a metadata block that cannot be read answers EIO, never absence

No Linux source and no other kernel's or file system's source was read; nothing was copied. The answers are this
kernel's own: extent volumes' `LOOKUP_BAD` and EIO, carried to plain volumes, and the reads before a cut written from
kernel/ext2's own truncate. Linux's behaviour is taken from its manual pages alone (which calls may answer EIO). The
rows hold the kernel to QEMU's blkdebug and its request trace, and to pinned e2fsprogs run as black boxes.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/ext2` (`iloc`, `inode`, `inode_w`, `find`, `lookup`, `entry_at`, `name_of`, `empty`, `add`, `remove`, `relink`, `set_dotdot`, `make_dir`, `set_target`, `target`, `truncate`, `free_tree`, `cut_tree`, `zero_range`, `ifree`, `size`, `bmap`, `get`, `corrupt`, `full`), `kernel/volume`, `kernel/tree` (`read`, `lookup`, `dirent`, `name_of`, `target`, `vmake`, `vmkdir`, `vsymlink`, `vunlink`, `vrmdir`, `vrename`), `kernel/files` (`getcwd`, `readlinkat`, `link_target`, `follow_link`, `file_read`, `sendfile`, `copy_file_range`), `kernel/process` (`exec_span`, the `#!` check, `run_file`), `kernel/fstab` (`staged_walk`) | this tree | read and changed: every reader of a directory, an inode's size, a link's target and a file's map |
| PAX's own `tests/mpx6-ext2` and `tests/mpx6-ext2.d` (`spin.py`, `giveup.py`, `seam.py`, `span-zero.py`), `tests/mpx6-smp.d` (`mm-census.py`, `mm-contexts.py`, `fs-census.py`, `fault-purpose.py`), `tests/mpx6-cpus.d`, `tools/e2fs`, `tools/qemu-run` | this tree | E16, its probe and runner, every census kept whole |
| man-pages `open(2)`, `stat(2)`, `getdents64(2)`, `getcwd(3)`, `rmdir(2)`, `rename(2)`, `link(2)`, `readlink(2)`, `read(2)`, `pread(2)`, `execve(2)`, `truncate(2)`, `fallocate(2)` | 6.x, knowledge | which calls answer EIO for an I/O error |
| e2fsprogs 1.47.0 (`mke2fs -t ext2`/`ext3 -b 4096 -I 256 -N 1024 -O ^dir_index`; `debugfs`: `write`, `mkdir`, `symlink`, `rm`, `imap`, `bmap`, `stat`, `dirsearch`, `ls -p`; `dumpe2fs`; `e2fsck -fn`, `-fy`), QEMU's blkdebug injected read errors (`sector`, `once`, `state`, `set-state` on a write), its HMP `qemu-io` and virtio-blk trace events | run, never read | the rows' fixture and its layout, the failing blocks, the image checks after each boot |

## The kernel's compiler at wolf 0.2.48

No compiler's source other than the org's own was read, and of that only the release's change notes and the list of
files changed between the commit the move was tested on and the release; nothing was copied. The compilers, lupin
and GNU binutils were run as black boxes. The two runtime archives were compared as data: each object's ELF sections,
paired by index, byte for byte.

| source | version | licence | how | used for |
|---|---|---|---|---|
| wolf-lang `0962f61a` (`v0.2.48`, the org's own): `CHANGELOG.md` 0.2.36 to 0.2.48, `docs/releases/0.2.48.md`, `crates/wolf_driver/PAIRING`; the names of the files changed since `45a566a6` (`crates/wolf_mem/src/lower.rs`, its tests and snapshots, the versions, the docs) | 0.2.48 | GPL-3.0 with the wolf Training Data Permission | read | what the move changes; why the measurements at `45a566a6` stand for the release |
| wolf 0.2.48's x86_64 Linux release archive (`1014260c…`, release 494772349; the API read twice, two downloads hashed) | 0.2.48 | the org's own | run | `kernel/wolf.pin`: every kernel and every program the kernel's compiler builds |
| the same archive's `libwolf_rt_none.a` and `libwolf_rt.a`, against `45a566a6`'s | 0.2.48 | the org's own | read as data | the freestanding runtime's code and data sections are the same bytes; only its crate's symbol-name hash moved |
| wolf 0.2.48's aarch64 macOS release archive (`8e181baf…`, two downloads hashed) | 0.2.48 | the org's own | run | the typecheck, memory and WIR phases of every `kernel/kmain*.lu` (no machine) |
| wolf-lang `45a566a6`'s x86_64 Linux archive from the release workflow's dry run (`e1d938b1…`) | 0.2.47+dev | the org's own | run | build times, sizes, build-kernel's assertions and the boot suites before the release existed |
| wolf 0.2.35's x86_64 Linux release archive (`4cc4045b…`) | 0.2.35 | the org's own | run | the baseline of each measurement; `tests/kernel-as` K3's compiler without the seam |
| lupin 0.1.64's x86_64 Linux release archive (`4a88f2af…`, release 482260134) | 0.1.64 | GPL-3.0-or-later with the wolf Training Data Permission | run | `tests/mkw` step 6's second machine |
| GNU binutils (`readelf -SW`, `objdump -d`, `nm -S`) | the host's | GPL-3.0-or-later | run | section sizes, the largest stack frame of each kernel, symbol lookups |

## px261 — the block layer's and the cache's counters

No Linux source and no other kernel's or file system's source was read; nothing was copied. The counters, their
buckets and the map of each disk's units are written from this kernel's own block layer and cache. The rows hold them
to raw reads of known sizes and offsets and to files of known bytes, made and checked with pinned e2fsprogs run as
black boxes.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/block` (`request`, `reap`, `launch`, `launch_chain`, `prefetch`, `cached`, `fresh_as`, `take_clean`, `hand_pick`, `victim`, `settle`, `unhash`, `rehash`, `give_up`, `forget`, `raw_wrote`, `stray`), `kernel/ext2` (`rprefetch`), `kernel/tree` (`prefetch`, `read`, `span`, `fill_run`, `vwrite`), `kernel/vm` (`fault_read`), `kernel/files` (`blk_in`), `kernel/procfs` (`paxcpus`) | this tree | where each request is made and finished, and where each key enters and leaves the cache |
| PAX's own `tests/mpx6-ext2-cache.d` (`rows.py`, `rows-selftest.py`, `flush-hold.py`), `tests/mpx6-smp.d` (`block-words.py`, `state-words.py`, `fs-census.py`, `fault-purpose.py`, `clock-hand.py`, `mm-contexts.py`), `user/elf/churn.c` | this tree | the rows' boots and the static rows the change keeps |
| man-pages `pread(2)`, `read(2)`, `write(2)`, `fsync(2)`, `sync(2)`, `proc(5)` | 6.x, knowledge | the probe's calls |
| e2fsprogs 1.47.0 (`mke2fs -t ext2 -b 4096 -I 256 -d`, `debugfs`: `dump`; `e2fsck -fn`) | run | the rows' disk and its check |
| PAX's own `kernel/procfs` (`ENTRIES`, `fixed`, `name`, `parent`, `gen`, `paxcpus`, `io_line`, `put_*`), `tests/mpx6-smp.d` (`ledger.patch`, `ledger-patch.py`, `detail.patch`, `detail-patch.py`), `tests/mpx6-cpus.d/rows.py` | this tree | /proc/pax-io: the counters' own file, and the test builds' entries after it |

## The thread count of an ended process

No Linux source and no other kernel's source was read; nothing was copied.

| source | version | read, for |
|---|---|---|
| man-pages `proc_pid_stat(5)` (`num_threads`, field 20), `proc_pid_status(5)` (`Threads`), `pthread_exit(3)`, `waitid(2)` | 6.x, knowledge | what the two files count, and how a leader ends before its threads |
| PAX's own `kernel/sched` (`process_ends`, `end_thread`, `reap`, `proc_word`, `task_state`) and `kernel/procfs` (`stat`, `status`) | this tree | where the count reaches 0 |
| the static probe `user/elf/usage.c` on Linux | run | the reference counts: 1 for an unreaped process, 2 for an ended leader with one thread left |

## /proc/meminfo's cache and swap lines

No Linux source and no other kernel's source was read; nothing was copied.

| source | version | read, for |
|---|---|---|
| man-pages `proc_meminfo(5)` (`Buffers`, `Cached`, `SReclaimable`, `SwapTotal`, `SwapFree`) | 6.x, knowledge | what each line counts |
| PAX's own `kernel/tree` (`grab`, `give`, `held`), `kernel/block` (`buffers`) and `kernel/procfs` (`meminfo`) | this tree | the counts already kept |

## A process's address space and shared pages

No Linux source and no other kernel's source was read; nothing was copied.

| source | version | read, for |
|---|---|---|
| man-pages `proc_pid_status(5)` (`VmSize`, `RssAnon`, `RssFile`, `RssShmem`), `proc_pid_stat(5)` (`vsize`, field 23), `mmap(2)`, `vfork(2)` | 6.x, knowledge | what each counts; that a file in tmpfs counts as shared memory |
| PAX's own `kernel/vm` (reservations, records, `fault`, `madvise`, `mprotect`), `kernel/paging` (BORROWED, `user_pages`, `next_leaf`) and `kernel/sched` (`mm_owner`) | this tree | where every range and every page that is not the process's own is already kept |
| the static probe `user/elf/usage.c` on Linux | run | that Linux moves the same counts by the same steps |

## pax#1208: a read asks only for what the cache can hold

Written from this kernel's own read path and cache, whose functions were also run outside the kernel over a made-up cache
to count requests. The rows' disks are made and checked with pinned e2fsprogs run as black boxes; QEMU's blkdebug fails
the block that cannot be read.

| source | version | read, for |
|---|---|---|
| PAX's own `kernel/tree` (`prime_read`, `prefetch`, `read`, `vwrite`), `kernel/ext2` (`rprefetch`), `kernel/block` (`prefetch`, `take_clean`, `room`, `make_room`, `launch`, `launch_chain`, `gap`), `kernel/files` (`file_read`), `kernel/user` (`serve`, `fault_in`), `kernel/vm` (`fault_read`), `kernel/elf` (`copy_exec`) | this tree | where a read waits, what frees a buffer, and in what order a disk is asked |
| PAX's own `tests/mpx6-ext2.d` (`mapped.py`, `giveup.py`, `metaread.py`) | this tree | the session, the disks and the fault rules the new rows use |
| man-pages `read(2)`, `pwrite(2)`, `fork(2)`, `mmap(2)` | 6.x, knowledge | the probe's calls |

## What a monitor reads: uptime, load, processor time, statm

No Linux source and no other kernel's source was read; nothing was copied.

| source | version | read, for |
|---|---|---|
| man-pages `proc_uptime(5)`, `proc_loadavg(5)`, `proc_stat(5)`, `proc_version(5)`, `proc_pid_statm(5)` | 6.x, knowledge | each file's fields and units; that the load counts states R and D, averaged over 1, 5 and 15 minutes |
| the static probe `tests/mpx5-monitor.d/monitor.c` as process 1 of a Linux 6.8 guest (Ubuntu's kernel, run and not read) | run | the files' modes, sizes and layout; that threads count as `processes`; that a parent in vfork(2) counts to the load; that an ended process's statm is seven zeros |
| pax#459's account of the sampled load, and exp(-5/60), exp(-5/300), exp(-5/900) computed | this project | why the count is summed over time; the weights of a five-second period |
| PAX's own `kernel/sched` (`account`, `checkpoint`, `pause_charge`, `put_field`), `kernel/vm` (`sizes`) and `kernel/block` (`gap`) | this tree | where a time is already taken, and where a state is written |

## A process's directory, program and root

No Linux source and no other kernel's source was read; nothing was copied.

| source | version | read, for |
|---|---|---|
| man-pages `proc_pid_cwd(5)`, `proc_pid_exe(5)`, `proc_pid_root(5)`, `readlink(2)`, `ptrace(2)` | 6.x, knowledge | what each link says and leads to, ` (deleted)`, and who may look |
| the static probe `tests/mpx5-monitor.d/links.c` as process 1 of a Linux 6.8 guest (Ubuntu's kernel, run and not read) | run | every answer in `tests/mpx5-monitor.d/links.py`'s table; a readlink's instructions |
| `tests/mpx5-users.d/linux/sig.txt` | this tree | who may read the three links, for 30 pairs of reader and process |
| PAX's own `kernel/files` (`fd_follow`, `ino_text`, `mark_gone`, `getcwd`), `kernel/tree` and `kernel/procfs` | this tree | how a descriptor's link is followed and read, and what a removal keeps |
