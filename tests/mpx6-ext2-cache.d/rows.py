#!/usr/bin/env python3
# tests/mpx6-ext2-cache.d/rows.py — tests/mpx6-ext2-cache's rows: every change ext2 makes to an inode reaches the
# disk while the block cache turns over under a write-back mount (px164).
#
#   tests/mpx6-ext2-cache.d/rows.py [--kernel ELF] [--rows LIST] [--firmware bios|uefi|both]
#                                   [--tier native|release|both]
#
# (tests/mpx6-ext2-cache runs it, with the same arguments.)
#
# kernel/block's cache holds at most 512 buffers (2 MiB of 4 KiB blocks)
# and, under write-back, never takes back a dirty metadata buffer before
# its ordered write: on a volume where many inodes change between two of
# the flusher's turns, the buffers the clock hand may take are few, and a
# buffer ext2 has just changed is among them until it is marked dirty. A
# change whose buffer is taken back before it is marked is lost: the disk
# keeps the inode as it was. These rows make such a volume and check every
# inode on the disk afterwards.
#
# The disk: an ext2 volume of 20 GiB (sparse; mke2fs -t ext2 -b 4096 -I
# 256, 256 inodes a group, so the 160 groups' descriptors fill two blocks
# and 12,121 inodes spread over about 50 groups' tables), made by
# e2fsprogs' own mke2fs -d from a tree of 120 directories of 100 small
# files each (/tree/dNNN/fNNN, 64 to 4000 bytes, each file's bytes its
# path's), and /log; every time in it SOURCE_DATE_EPOCH. kmain_console
# mounts it read-write at /mnt (write-back, the default) and runs
# user/elf/churn.c (static, unmodified) as /etc/pax-run, in one boot a row,
# each boot on a fresh copy:
#   scene     `churn scene /mnt/tree /mnt/log/app.log 30`: an appender adds a
#             numbered line to /mnt/log/app.log every 2 ms while the walk
#             reads every file and directory once (each read moves its
#             access time: relatime's rule, the times being equal), then the
#             appender alone until 30 s (the flusher's turns, idle), then
#             sync(2);
#   pressure  the same, after the probe has taken anonymous memory until
#             MemFree is 48 MiB (the cache is not shrunk by it: its buffers
#             are made once and kept);
#   modes     `churn modes /mnt/tree 600`: chmod(2) of every file, one change
#             to one inode each, then sync(2).
# Rows (each boot's, named by its boot: C2-scene, C3-modes, …):
#   C0 build: the probe static, the kernel, the image, the disk clean
#      (e2fsck -fn) before any boot, and every inode on it with its access
#      time at or before its modification time (so the walk's read moves
#      each one; a host that read a directory after its times were set
#      would leave it later, and relatime would keep it).
#   C1 the boot: the probe's `end` line, `PAX: init /bin/churn ended with
#      status 0`, halted, no PANIC.
#   C2 no ext2 fault line (`ext2: vda: <words>`): a change the cache lost
#      is said there.
#   C3 the inodes: scene and pressure: every file's and every directory's
#      access time moved (none left as the disk was made); modes: every
#      file's mode 0600. Each one not is named by path and inode.
#   C4 scene and pressure: /log/app.log is the appender's lines, every one,
#      in order (the probe's count).
#   C5 e2fsck -fn: clean.
#
# Copies (pax#647). sendfile(2) and copy_file_range(2) into a regular file
# copy span by span, and a span of a volume's file is an address in a
# buffer of this cache; the destination's write asks for blocks (its new
# block's buffer among them), and when the clock hand has only that buffer
# to give, the source's bytes were zeroed before they were copied. ext2's
# metadata waiting for its ordered write fills the cache whenever a few
# hundred directories change between two of the flusher's turns, which an
# untar into many directories does. These boots make that: a 2 GiB volume
# (mke2fs -t ext2, or -t ext3 for copy3, -b 4096 -I 256, made by mke2fs -d)
# holding /src.bin, whose bytes name their offsets (a 16-byte record
# `%015x\n` of each 16-byte unit's index: no byte is zero), and /src.tar, a
# USTAR archive of COPY_DIRS directories and then COPY_N files, file n as
# dDDD/fNNNNNN with DDD = n mod COPY_DIRS (round-robin: each file names
# another directory in turn), 256 + (7n mod 16) x 256 bytes long, its bytes
# src.bin's pattern at its own data offset in the archive. File n's bytes in
# src.bin start at X_n, laid out as a tar lays out members (C0-copy holds
# the archive's offsets to the same rule).
#   copy      `churn copy /mnt/src.bin /mnt/out copy,send,write COPY_N
#             COPY_DIRS 0`: COPY_N files written into /mnt/out-copy by
#             copy_file_range, into /mnt/out-send by sendfile, into
#             /mnt/out-write by pread then write (a control: no kernel
#             address is held), each phase read back in the guest, sync(2)
#             between;
#   tar       BusyBox's tar (user/busybox.pin, by tools/fetch-busybox from
#             PAX_CACHE or the network) extracting /mnt/src.tar into
#             /mnt/out-tar, then the same read-back (`churn untar`): only
#             when --rows names it (the default is every row but tar, since
#             this suite's CI job provides no BusyBox);
#   copy3     the copy boot on ext3 (a control: its commits keep the cache
#             from filling).
#   C0-copy   the disks clean (e2fsck -fn) before any boot, every archive
#             member's data at the probe's offset, BusyBox fetched.
#   C6-<phase> (copy, send, write, tar; copy3, send3, write3 on ext3) the
#             guest read back every file as written, before any reboot: the
#             probe's `copy: <call> N files, D damaged, …` with D 0. Each
#             damaged file is named with its shape (zero throughout, or zero
#             from offset 0 for whole 512-byte units) and where the source's
#             4 KiB block boundary fell.
#   C7-<phase> every file on the disk afterwards, read by debugfs rdump,
#             equals what was written. Each damaged one is named; a leading
#             zero run is said to end at the source's block boundary or not.
#   C1, C2 and C5 as above, for each of the three boots; C2 also quotes
#             `block: the cache is full of metadata …` when the cache filled.
# The kernel lock's disk waits (pax#849). Each a boot of its own on a disk behind QEMU's AHCI (`-device ahci`
# and `ide-hd`, /dev/sda: the measured machine's controller), a 1 GiB volume holding /small and /big
# (tests/mpx6-ext2-cache.d/bigelf.py: a static ELF of 17,600,000 bytes whose code is exit_group(0), the rest one
# file-backed PT_LOAD), running `churn klock /mnt/w.bin 32 2 /mnt/small /mnt/big 2`: two rounds of a 32 MiB file written in
# 64 KiB writes, closed, unlinked; then each ELF exec'd twice; /proc/pax-io's `io` line read before, after the
# writes and after each exec (kernel/block's K_UNDER, K_UNDER_DATA, K_OFF; kernel/elf's exec hold counts):
#   klock3    ext3, mounted `defaults` (write-back: every mount's default, the measured machine's root's);
#   klock2    ext2, mounted `defaults` (write-back; plain ext2's ordered metadata).
#   C0-klock  the two disks clean (e2fsck -fn), /big on each as written (debugfs dump).
#   C1, C2, C5 as above, for each boot (C2's fault lines are sda's).
#   IO-UNDER-KLOCK-<boot>  over the writes: no request that carried a file's data awaited by a processor holding the
#             kernel lock (under-klock-data's difference 0), and at least 256 requests completed off it (so the data
#             went to the disk: 2 x 32 MiB is 16,384 blocks; the cache holds 512). The requests still awaited under the
#             lock (metadata, the journal) printed beside it. Red today: every data request (>= 8,192).
#   EXEC-HOLD-BLOCKS-<boot>  each exec of /big copied at most 16 spans of its image (a span: at most a page and a
#             block) within one hold of the kernel lock (exec-hold-last), and at least one. Red today: the whole image
#             in one hold (about 4,300).
#   EXEC-HOLD-<boot>-<n>  the sum across all holds is bounded independently of image length. The same code with
#             the same partial tail in both images: F1 copies 276 vs 4,296 spans; demand paging copies just the tail.
#   EXEC-WARM-READS-<boot>  disk reads over the second exec of /big: none (including the first instruction fetch).
#   PAGECACHE-COHERENT-<boot>  a shared writer survives close and excludes exec. A fork sees mapped stores in pread,
#             pwrite updates the parent's mapping, private COW stays private and truncation discards pages and tails.
# The waits the first change left (pax#849): /proc/pax-io's `io-under` line counts the requests awaited under the
# kernel lock by origin (a file's data, metadata reads, metadata writes, the journal's blocks, FLUSHes, raw device
# I/O, anything else; and those to a USB disk), and the probe prints it after each `io` line. After the execs, each
# klock boot runs phases (churn.c's `klock` says each), and a row gates each phase's window: no request awaited
# holding the kernel lock but a metadata read (the other origins' differences 0), and at least one completed off it.
# Two limits are deferred: metadata writes and flushes in klock2's metadata phase (#883), journal writes and
# flushes in klock3's sync phase (#884). Both phases still require progress off the lock and zero other waits.
# Two more boots: klockwt (ext2 mounted `sync`: write-through) and klockusb (ext2 on a USB disk behind QEMU's xHCI,
# usb-storage, /dev/sda); both write 1 x 8 MiB and exec /small and /big twice each. klock3 and klock2 also have a blank second AHCI
# disk, /dev/sdb.
#   SYNC-UNDER-KLOCK-<boot>     fsync, fdatasync, syncfs and sync(2), each after more of a file's data (every boot).
#             Red today: the data, the ordered metadata or the journal's commit, and the FLUSHes, all under the lock.
#   META-UNDER-KLOCK-<boot>     128 directories of 2 files of 4 KiB made, one file of each unlinked (every boot).
#             Red today: ext3's commits at a call's start; plain ext2's ordered writes inside the calls (a new
#             directory block, an unlink's); write-through's every write.
#   FLUSHER-UNDER-KLOCK-<boot>  12 s of the flusher's turns over dirty data and metadata (klock3, klock2, klockusb).
#             Red today: the flusher's sync or commit under the lock.
#   LARGE-READ-<boot>, LARGE-PREAD-<boot>  the file's data in a single cold read larger than the prefetch window
#             (klock3 and klock2). One unaligned 4 MiB + 37 byte call, correct bytes, count and file position; no
#             data wait under the lock and at least 16 completions off it. The old tail waited about 900 times.
#   RAW-UNDER-KLOCK-<boot>      /dev/sdb written raw (64 KiB pieces and 1000 bytes across sectors) and read back,
#             every piece equal (klock3, klock2). Red today: every raw request under the lock.
#   IO-UNDER-KLOCK-klockwt and -klockusb: as above (at least 32 requests off the lock for 8 MiB). Red today:
#             write-through writes each block under the lock; a USB disk's every request is.
# The host-fault rule (pax#957). The rows above that count waits under the kernel lock (IO-UNDER-KLOCK, SYNC-,
# META-, FLUSHER- and RAW-UNDER-KLOCK, LARGE-READ and LARGE-PREAD) can be decided by the host: a call that may wait
# for a disk off the lock does so for a budget of rounds (the flusher's turn, a fault and an exec copy likewise), and
# when a host slow to finish its requests (above all a FLUSH, a flush of the image file) outlasts that budget, the rest
# is waited for holding the lock (`victim` finishes the disk's chain; a sync waits for its own run). So each klock
# phase's line is followed by `klock-late` (/proc/pax-io's io-late: requests timed from hand-over to the end a
# spinning processor saw, by how long, and `budget-out`, the budgets spent). A covered row is judged only on a take
# whose window spent no budget; otherwise it is HOST-FAULT (neither PASS nor FAIL) and the boot is taken again for it,
# LATE_TAKES takes at most, then HOST-UNSOUND, a failure that names the host. A slow request alone is reported and
# never voids a window. Every other row is judged on each take. rows-selftest.py proves the rule on canned takes, and
# tests/mpx6-ext2-cache runs it first. A window voided this way is exactly one where pax#957 can fire, so until it is
# fixed these rows never see it: FLUSH-HOLD-klockhold below is the only row that does. The write-through data row
# also accepts a take whose exhaustions were all P2 ticket waits that awaited no file data; it checks both snapshots
# against the site totals and still requires zero data waits and the original off-lock count.
# The witness (pax#957): one more boot, klockhold, makes the coincidence certain instead of waiting for a slow host.
# Its kernel is kmain_console built from a copy of kernel/ given tests/mpx6-ext2-cache.d/flush-hold.py's test words:
# each FLUSH's completion held HOLD_MS (1,000 ms, past the off-lock budget) after its hand-over (the disk's one
# request slot busy for it, as a host slow to flush keeps it), plus two counts on the io-late line, `held` (FLUSHes
# released 64 ms or more after hand-over) and `victim` (waits under the lock while `settle_disks` runs), and the
# build's own hold, `hold-ms`, which the row names. The probe, `churn hold /mnt/hold HOLD_SECS`, writes 4 MiB
# files one after another for HOLD_SECS (at least two of the flusher's turns), so the writer needs a buffer whenever a
# turn's ordered run is in the chain. On ext2 `defaults`, AHCI, the klock ext2 disk:
#   FLUSH-HOLD-klockhold  over the writer's window (hold0 to hold): no request awaited holding the kernel lock but
#             metadata reads (want 0), at least one completed off it; the waits by origin, how many in victim's drain,
#             the microseconds under the lock, the FLUSHes held (at least 2, or the hold was not in effect: FAIL).
#             An expected-red row, tied to the open pax#957 (tests/expected-red.py): XRED, not a failure, while it is
#             red exactly as predicted (at least 2 FLUSHes awaited under the lock, 2 of the waits in victim's drain and
#             HOLD_MS of waiting); FAIL when green, short of that, without its 2 held FLUSHes, or when the kernel
#             states another hold than HOLD_MS (or none). C1, C2 and C5 as above. It runs on one tier (TEST_TIER,
#             below). --hold-kernel names one tier's hold kernel, built elsewhere.
# The wait record (pax#957, pax#970, pax#966): two boots of their own, each on a 1 GiB ext2 disk behind QEMU's AHCI
# holding /wr/dNNNN/f (WR_DIRS directories of one small file, every one's metadata cold at the boot), on WR_SMP
# processors. Their kernel is kmain_console from a copy of kernel/ given flush-hold.py --runtime (each hold read from
# the kernel command line) and built with tools/build-kernel --test-words (on one tier, TEST_TIER: below), whose
# /proc/pax-diskwait shows a record of
# every wait for a disk request made holding the kernel lock that lasts 1/64 s or more: when it began and ended
# (TSC), which request it waited for (its opcode, its own origin, its hand-over), what was waiting (S_BEHIND), who
# (the process holding the lock, its entry's key) and where (`own`, `flush` or `reap`). The probe, `churn waitrec`,
# reads the TSC around each call it times; tests/mpx6-ext2-cache.d/waitrec.py's header says the formats and judges:
#   waitrec   `pax.fhold=WR_FHOLD`: every FLUSH held 1,000 ms. `churn waitrec flush /mnt/wr`: six stats of cold paths,
#             each 60 ms after a child began to fsync (WAITREC-FLUSH-BEHIND: each one the held FLUSH met is covered
#             by one record of the prober's own, the reap of that FLUSH behind its metadata read); then a writer
#             fsyncing beside the prober's getppid loop (WAITREC-OTHER-HOLDER: each long gap covered by the writer's
#             records, none of the prober's).
#   waitread  `pax.mrhold=WR_MRHOLD`: every synchronous metadata read held 300 ms. `churn waitrec read /mnt/wr`: six
#             stats of cold paths (WAITREC-SLOW-READ: each covered by the prober's own reads, none behind another).
#   Each also: WAITREC-BOOKS (every record at least the threshold long, all shown, summed no more than the io-late
#   line's under-us), WAITREC-DROPPED (the ring dropped none), WAITREC-UNHELD (none taken without the kernel lock),
#   and C1, C2 and C5 as above. Every WAITREC row FAILs "no record" on a kernel without the record.
#   waitrec.py --selftest proves each judge on canned takes first (tests/mpx6-ext2-cache runs it).
# A read's inode fetches. A read(2) or pread(2) of a regular file on a volume reads the file's size and, after the
# copy, relatime's three times (atime against mtime and ctime) from its inode, whose bytes live in this cache: each
# fetch of them looks the cache up twice (the group descriptor's block, then the inode table's). Two boots on the main
# disk (read-write, write-back), the same in all but N:
#   fetch0    `churn fetch /mnt/tree/d000/f000 0`: the file opened, read once (128 bytes at 0: its page made resident,
#             its access time moved once), nothing more;
#   fetch     the same with N = FETCH_N more reads of those 128 bytes, each answer held to the first.
#   FETCH-PREAD  the books' `hits` of fetch less fetch0's, over N: the lookups one read of a resident page makes,
#             within FETCH_BAND (0: no inode fetched, the size and relatime's answer read from the tree node; the
#             boots' own lookups are the same in both and cancel). Red at 4, the inode fetched once for the size and
#             once for the times; at 2, either fetch left; at 16, eight fetches a read (the size twice in
#             kernel/files' file_read, twice again in kernel/tree's read, the access time twice and the
#             modification and change times once each in the relatime test). A small pread64 of a page in memory may
#             be answered before the kernel lock, so this row holds that answer; the locked one is FETCH-READ's.
#   fetchread0, fetchread  the same two boots with `churn fetchread`, whose N reads are each an lseek and a read(2).
#   FETCH-READ  FETCH-PREAD's count and band, of a read the kernel answers under its lock.
# A read's size and relatime's answer, kept where a read finds them without the inode, must follow every change of them.
# One boot on the main disk (read-write):
#   readcoh   `churn readcoh /mnt/tree`: a new file written, read; a write past its end, a shorter truncate, a longer
#             one, each read after; then reads around changes of its times (user/elf/churn.c says each leg).
#   PREAD-SIZE-COHERENT  every size leg answered as the file is: the bytes written past the end, 0 past a shorter
#             truncate, the bytes before its end, zeros after a longer one (READCOH_SIZE: the counts each wants).
#   PREAD-RELATIME  the access time moved by a read only when relatime's rule says (READCOH_ATIME): after a write,
#             not on a second read, not while set ahead of the change time, after it is set behind the modification
#             time, and when only the change time is after it.
#   C1, C2 and C5 as above, for each of the two boots.
# A volume mounted read-only sets no access time, so a small read there needs the kernel lock no more than one of a file
# whose access time is not due; and a remount read-write must not leave a file saying that nothing is due. One boot on
# the main disk:
#   readro    `churn readro /mnt`: two files made, one with an access time due and one set ahead; /mnt remounted
#             read-only; 1,000 small pread64s of each between two looks at /proc/pax-cpus' `reads answered`; /mnt
#             remounted read-write and each read again.
#   PREAD-RO-LOCKFREE  of the 1,000 reads of either file READRO_MIN or more answered before the kernel lock (a read may
#             be sent the locked way for the scheduler's sake), and no access time moved. The file set ahead shows that
#             the row can count. Red while a read-only volume's file is taken to owe an access time: 0 of the due one's.
#   PREAD-RO-REMOUNT  after the remount the due file's first read moves its access time, its second does not, and the
#             other file's does not. Red when what a file's node kept from the read-only time outlives it.
#   C1, C2 and C5 as above.
# What a read answers when its inode cannot be read again part-way through the call. Its kernel is kmain_console
# from a copy of kernel/ given tests/mpx6-ext2-cache.d/fetch-fault.py's test build: with `pax.ffino=N` on its
# command line, the first read of inode N to reach its copy with the page resident fails the inode's table block just
# after that call's size check (its buffer given back, every read of it from the disk failing from then on). One
# boot on the main disk, on the test tier only:
#   gives       user/elf/gives.c on a disk of files read only: whether the disk's cache gives way to a program that
#               needs memory. A boot a scene (GIVES) and eight of the rescue's race; gives.py says each row and judges.
#               One leg only. CACHE-OPEN waits on its issue in tests/expected-red.py.
#   letgo       user/elf/letgo.c on the same disk, which can be written here: after a refusal, each way in which a page
#               of a file comes free, and the next one that asks gets it. One boot, one leg; letgo.py judges.
#   cover       CACHE-COUNT: letgo.c's ways and then user/elf/cover.c, every place that changes the kernel's count of the
#               pages that give way, on a kernel built with tools/build-kernel --test-words and given `pax.givescheck`:
#               each read of the count is compared with a look at every file. One boot, the test tier only; cover.py judges.
#               CACHE-COUNT-LOST: a second boot of that kernel without the word, its count made wrong: said once, every file
#               looked at from then on, and letgo.c's ways as always.
#   fetchfault  `churn fetchfault /mnt/tree/d000/f000` with N that file's inode: the file read once, sync(2), then
#             read twice more (the first of the two is the one the build fails part-way; the second is a pread64,
#             which may be answered before the kernel lock while the inode's buffers hold it: here they do not).
#   FETCH-EIO  the build said it failed that inode's block (its buffer given back clean); the second read answers
#             the first's bytes (the size was checked in the same hold of the kernel lock; a fetch after it may
#             fail, and the read does not answer that failure); the third answers -1 EIO (the next call that needs
#             the inode finds the failure: it is not lost). Red before the inode was fetched once a call: the second
#             read -1 EIO, kernel/tree's read fetching the size again after the failure.
#   C1 and C5 as above; C2 the one fault line ext2 says for that block (`an I/O error reading block B`), no other.
#   An inode whose block cannot be read before a call's first fetch answers EIO there: tests/mpx6-ext2's E16 rows
#   (tests/mpx6-ext2.d/metaread.py's itable and gd boots).
# A stat's inode fetches. fstat(2) and statx(2) of a volume file answer its owner, size, blocks and times from its
# inode, each fetch of whose bytes looks the cache up twice. Three boots on the main disk, the same in all but the
# counts: each runs `churn fetchstat /mnt/tree/d000/f001 NF NX`, which sets the file's access and modification times
# apart (futimens: 1600000000.111111111 and 1650000000.222222222), makes one fstat and one statx (AT_EMPTY_PATH: no
# path walked) and then NF fstats and NX statx calls, each answer held to the first:
#   fetchstat0  NF = NX = 0;   fetchstatf  NF = FETCHSTAT_N;   fetchstatx  NX = FETCHSTAT_N.
#   FETCH-FSTAT  the books' `hits` of fetchstatf less fetchstat0's, over NF: within FETCHSTAT_BAND (2: the inode fetched
#             once for every field). Red before that change: 20, ten fetches an fstat (the owner twice, the size, the
#             blocks, and each of three times twice, for its seconds and its nanoseconds).
#   FETCH-STATX  the same for fetchstatx: within FETCHSTAT_BAND. Red before: 24 (the birth time's two more).
#   STAT-SAME  fetchstat0's first fstat and statx against debugfs `stat` of the file on that boot's disk after the
#             halt: inode, mode, links, owner, group, size, blocks and the access, modification and change times to
#             the nanosecond, and statx's birth time against the creation time; the two set times as set.
#   C1, C2 and C5 as above, for each of the three boots.
# The block layer's and the cache's counters (px261): /proc/pax-io's io-* lines before io (kernel/block's
# `io_*`; the names and words in kernel/procfs's `paxcpus`). Two boots on a 1 GiB ext2 disk behind QEMU's AHCI,
# /dev/sda, holding /cold (IOCOUNT_COLD bytes, byte i = (i * 131 + (i >> 12) * 7) mod 256), and a blank second AHCI
# disk, /dev/sdb; `churn iocount /mnt /dev/sdb` (churn.c says the points it prints every io line at):
#   iocount     with `pax.iomap` on the command line: the map of each disk's 4 KiB units is kept;
#   iocountoff  without it: the map is not kept, every other counter is.
#   C0-iocount   the disk clean (e2fsck -fn), /cold on it as made (debugfs dump).
#   C1, C2, C5 as above, for each boot (sda's lines).
#   IOCOUNT-HIST-<boot>   over hist0..hist (five raw reads of new ranges of /dev/sdb, 4, 8, 12, 64 and 128 KiB): the
#             read requests by size, exactly one more in each of the 4k, 8k, 16k, 64k and 128k buckets and none in
#             another; `other` (raw I/O) 5 more requests and 432 more sectors, every other path none.
#   IOCOUNT-BOOKS-<boot>  from start to end: the size buckets, the paths and the latency buckets each sum to the same
#             number of read requests, the paths' sectors to the size buckets' share of them (no request in two
#             buckets, none left out), `late` at most them all; with the map, the request kinds sum to them too and
#             the unit kinds (with `untracked`) to the 4 KiB units the read sectors cover.
#   IOCOUNT-REREAD-iocount  rr0..rr1, 32 KiB of /dev/sdb at 16 MiB read the first time: other-cold +8 units and one
#             more all-cold request; rr1..rr2, the same 32 KiB again: other-reread +8, one more re-read request, and
#             the 8 units in the reuse bucket 2m (nothing admitted to the cache between the two reads).
#   IOCOUNT-COLD-<boot>   cold0..cold, /cold read to its end in 4 KiB reads: its bytes right; read-ahead issued and
#             used equal and more than none, none evicted unused; with the map, data-cold +IOCOUNT_COLD / 4096 units
#             and no data unit re-read or read after a write.
#   IOCOUNT-AFTERWRITE-<boot>  aw0..aw, /aw (written, fsynced and closed: 4 MiB, more than the cache's 512 buffers)
#             read back: its bytes right; with the map, data-written at least 512 and at most 1024 units, no data unit
#             cold or re-read, and every one of them in the reuse buckets 2m and 8m (each came back within 2,048
#             buffers admitted).
#   IOCOUNT-EVICT-<boot>  over the writes and the read-back (cold..aw): buffers taken back by the hand equal clean
#             data + clean metadata + written data + written metadata + refused writes landed, and more than none.
#   IOCOUNT-MAP-<boot>    at end: iocount, the map on, at least one frame and at most IOCOUNT_MAP_FRAMES, none
#             untracked; iocountoff, off, no frame, and every kind, request kind and reuse bucket 0.
#   IOCOUNT-MEMORY-<boot>  /proc/meminfo: Cached rises by /cold's 1024 kB, /aw's 4096 and an 8 MiB file's 8192 written
#             to the memory tree, each and at most MEM_SLACK more (index frames), and falls back once that file is
#             removed; MemFree falls as Cached rises; Buffers is the whole block cache once it is full; the swap lines
#             and SReclaimable are there and 0.
#   IOCOUNT-SPLIT-<boot>  at every point: /proc/pax-io's lines are PAXIO_LINES, in order, at most GIVEN_LINES
#             `io-given-up`, `io-given-up-more` when more, then PAXIO_TAIL, and /proc/pax-cpus prints no io line (the
#             probe's `iosrc: POINT FILE NAMES` lines), so the counters take no room from the processors' lines.
# The red these rows show needs each fill of the cache to complete within
# one of the flusher's 5-second turns (a few hundred files created a
# second): under KVM by a wide margin. Under TCG a slower guest may be
# flushed first, which hides a loss and never makes one.
#
# The host's e2fsprogs is the pinned container's (tools/e2fs), or, with
# PAX_E2FS_NATIVE=1 (a runner already inside a pinned toolchain image),
# the image's own. Every row runs on each leg asked (tier and firmware,
# `both` and `both` by default, as the other suites; --kernel names one
# tier's kernel, built elsewhere), its evidence under
# build/mpx6-ext2-cache/<rows>/<tier>-<firmware>-<row>/. The UEFI leg needs
# OVMF (skipped loudly without it unless PAX_REQUIRE_UEFI=1). Exit 0 when
# every row held, 1 otherwise, 2 on a usage or tool error.
import argparse
import importlib.util
import collections
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "mpx6-ext2-cache"
EPOCH = 1700000000
DIRS, FILES = 120, 100
ROWS = ("scene", "pressure", "modes", "copy", "tar", "copy3", "klock3", "klock2", "klockwt", "klockusb", "klockhold",
        "waitrec", "waitread", "fetch", "fetchread", "readcoh", "readro", "fetchfault", "fetchstat", "iocount",
        "iocountoff", "gives", "letgo", "cover")
# tar runs only when asked for: it needs BusyBox (tools/fetch-busybox), which this suite's CI job does not provide
DEFAULT_ROWS = ("scene", "pressure", "modes", "copy", "copy3", "klock3", "klock2", "klockwt", "klockusb", "klockhold",
                "waitrec", "waitread", "fetch", "fetchread", "readcoh", "readro", "fetchfault", "fetchstat",
                "iocount", "iocountoff", "gives", "letgo", "cover")
# The counting boots make 10,000 calls. A count is the books' hits of a pair of boots apart, over N. Both boots make the
# same lookups of their own outside the calls (57 to 78 a boot in the hosted runs, the same in both), so a drift of d
# of them moves a count by d / N: at N = 10,000 even 100 moves it 0.01, while each band sits 0.5 from the count it
# holds. One lookup a call more or fewer still lands outside (rows-selftest.py proves both at this N).
# a read's inode fetches (FETCH-PREAD, FETCH-READ): the reads of the second boot, the file, and the lookups a read may make
FETCH_N = 10000
FETCH_FILE = "/mnt/tree/d000/f000"
FETCH_BAND = (0.0, 0.5)
# a stat's inode fetches (FETCH-FSTAT, FETCH-STATX, STAT-SAME): the calls of the counting boots, the file, the lookups
# a call may make, and the two times the probe sets
FETCHSTAT_N = 10000
FETCHSTAT_FILE = "/mnt/tree/d000/f001"
FETCHSTAT_BAND = (1.5, 2.5)
FETCHSTAT_TIMES = ((1600000000, 111111111), (1650000000, 222222222))
# px261: the counters' two boots (with and without the map), their disk and /cold, the map's frames at most, and the
# read-back file's 4 KiB units
IOCOUNT_ROWS = ("iocount", "iocountoff")
IOCOUNT_DISK = 1 << 30
IOCOUNT_COLD = 1 << 20
IOCOUNT_AW_UNITS = 1024
IOCOUNT_MAP_FRAMES = 64
# /proc/pax-io's io-* lines (px261): each `name key value ...`; the size buckets and their largest request in
# sectors, the read paths, the latency buckets, and the map's kinds by path group
IO_SIZE = (("512", 1), ("1k", 2), ("2k", 4), ("4k", 8), ("8k", 16), ("16k", 32), ("32k", 64), ("64k", 128),
           ("128k", 256), ("more", None))
IO_PATHS = ("meta", "data", "run", "queue", "journal", "other")
IO_LAT = ("64us", "128us", "256us", "512us", "1ms", "2ms", "4ms", "8ms", "16ms", "more")
IO_KINDS = tuple(f"{g}-{k}" for g in ("meta", "data", "other") for k in ("cold", "reread", "written"))
IO_KREQ = ("cold", "reread", "written", "untracked")
IO_REUSE = ("2m", "8m", "32m", "128m", "512m", "2g", "more")
IO_EVICT_HAND = ("clean-data", "clean-meta", "written-data", "written-meta", "refused")
# The counters' own file: /proc/pax-io holds the eleven io-* lines, in this order, then kernel/ext2's `ext2-dir` line
# (px264), then the waits' `io`, `io-under` and `io-late` lines, up to 16 `io-given-up` lines (the devices with the
# most given-up blocks) and `io-given-up-more` when more devices gave some up, `io-given-up-total` and the texts
# refused (`text-refused`); /proc/pax-cpus none of them, so no counter takes a cpu line's room
IOCOUNT_LINES = ("io-reads", "io-rsect", "io-size", "io-lat", "io-cache", "io-evict", "io-ahead", "io-map", "io-kind",
                 "io-kreq", "io-reuse")
PAXIO_LINES = IOCOUNT_LINES + ("ext2-dir", "io", "io-under", "io-late")
PAXIO_TAIL = ("io-given-up-total", "text-refused")
GIVEN_LINES = 16
PAXCPUS_IO = ()
# /proc/meminfo's lines the probe prints (`mem: POINT NAME kB ...`), the block cache's whole size (NB, 512 buffers), the
# size of the file it writes to the memory tree, and the most index and directory frames a file's pages bring with them
MEM_NAMES = ("MemFree", "Buffers", "Cached", "SwapTotal", "SwapFree", "SReclaimable")
MEM_BUFFERS = 2048
MEM_FILE = 8192
MEM_SLACK = 32


def paxio_names_ok(names):
    """Whether /proc/pax-io's lines' first words are PAXIO_LINES, at most GIVEN_LINES `io-given-up`, an optional
    `io-given-up-more`, then PAXIO_TAIL."""
    head, rest = tuple(names[:len(PAXIO_LINES)]), list(names[len(PAXIO_LINES):])
    given = 0
    while rest and rest[0] == "io-given-up":
        rest.pop(0)
        given += 1
    if rest and rest[0] == "io-given-up-more":
        rest.pop(0)
    return head == PAXIO_LINES and given <= GIVEN_LINES and tuple(rest) == PAXIO_TAIL
# a read's size and relatime's answer around their changes (PREAD-SIZE-COHERENT, PREAD-RELATIME)
READCOH_DIR = "/mnt/tree"
READCOH_SIZE = (("first", 128), ("extend", 100), ("shrink", 0), ("before-end", 128), ("grow", 128))
READCOH_ATIME = (("after-write", 1), ("second-read", 0), ("set-ahead", 0), ("set-behind", 1), ("ctime-due", 1))
# reads on a volume mounted read-only, and after its remount read-write (PREAD-RO-LOCKFREE, PREAD-RO-REMOUNT)
READRO_N, READRO_MIN = 1000, 900
READRO_REMOUNT = (("due", 1), ("second", 0), ("ahead", 0))
COPY_ROWS = ("copy", "tar", "copy3")
KLOCK_ROWS = ("klock3", "klock2", "klockwt", "klockusb", "klockhold")  # pax#849: the kernel lock's disk waits
KLOCK_DISK = 1 << 30
KLOCK_MIB, KLOCK_ROUNDS, KLOCK_EXECS = 32, 2, 2
KLOCK_BIG = 17600000
KLOCK_SMALL = KLOCK_BIG - 4020 * 4096
# pax#849: each klock boot's file system, mount options, bus, MiB a round, rounds, execs and phases (churn.c's
# `klock`); the raw phase writes the second AHCI disk, /dev/sdb, of KLOCK_RAW bytes.
KLOCK_BOOTS = {
    "klock3": ("ext3", "defaults", "ahci", KLOCK_MIB, KLOCK_ROUNDS, KLOCK_EXECS, "sync,meta,flusher,raw,large"),
    "klock2": ("ext2", "defaults", "ahci", KLOCK_MIB, KLOCK_ROUNDS, KLOCK_EXECS, "sync,meta,flusher,raw,large"),
    "klockwt": ("ext2", "sync", "ahci", 8, 1, KLOCK_EXECS, "sync,meta"),
    "klockusb": ("ext2", "defaults", "usb", 8, 1, KLOCK_EXECS, "sync,meta,flusher"),
    "klockhold": ("ext2", "defaults", "ahci", 0, 0, 0, "hold"),  # pax#957: the witness, `churn hold` (klockhold)
}
LARGE_SIZE = (4 << 20) + 37
LARGE_AT = {"read": (4 << 20) + 123, "pread": (10 << 20) + 123}
KLOCK_RAW = 64 << 20
# pax#849: a window's phases (churn.c's lines) and the row that gates it: no request awaited under the kernel lock
# but metadata reads (io-under's other origins' differences all 0), and at least one completed off it
KLOCK_WINDOWS = (("sync", "sync0", "sync", "fsync, fdatasync, syncfs and sync(2), each after more data"),
                 ("meta", "meta0", "meta", "128 directories of 2 files made, one of each unlinked"),
                 ("flusher", "flusher0", "flusher", "12 s of the flusher's turns over dirty data and metadata"),
                 ("raw", "raw0", "raw", "4 MiB and 1000 unaligned bytes written to /dev/sdb raw and read back"))
DEFERRED_WAITS = {
    "META-UNDER-KLOCK-klock2": ("#883", "meta-write"),
    "META-UNDER-KLOCK-klockusb": ("#883", "meta-write"),
    "SYNC-UNDER-KLOCK-klock3": ("#884", "journal"),
}
UNDER = ("data", "meta-read", "meta-write", "journal", "flush", "raw", "other", "usb")
KLOCK_HOLD = 16  # EXEC-HOLD-BLOCKS: the most image spans one hold may copy
KLOCK_OFF_MIN = 256  # IO-UNDER-KLOCK: the fewest requests completed off the lock over the writes
# pax#957: the host-fault rule. A klock boot's rows that count waits under the kernel lock (IO-UNDER-KLOCK, the
# phases' SYNC-, META-, FLUSHER- and RAW-UNDER-KLOCK, LARGE-READ and LARGE-PREAD) are judged only on a take whose
# window spent no off-lock wait budget (LATE_OUT on /proc/pax-io's io-late line, churn's `klock-late`: a call, the
# flusher's turn, a fault or an exec copy that waited off the lock as long as it may and went on under it). Where one
# was spent the host decided the window: the row is HOST-FAULT, neither PASS nor FAIL, and the boot is taken again for
# it, LATE_TAKES takes at most; then HOST-UNSOUND, a failure of the host, not a verdict on the kernel. A window with
# no klock-late line, or one without LATE_OUT, FAILs. The requests' latencies (LATE_BUCKETS) are reported on every
# judged row and HOST-FAULT line; they decide nothing. A refused off-lock wait (a nested entry, an mm word held) is
# not a spent budget: that fallback is the kernel's on any host, and its waits are judged.
LATE_OUT = "budget-out"
P2_ROLES = ("bo-p2-data", "bo-p2-nondata")
KLOCKWT_IO = "IO-UNDER-KLOCK-klockwt"
LATE_TAKES = 5
LATE = ("seen", "over-16ms", "over-64ms", "over-256ms", "over-1024ms", "late", "under-us", "longest-us", LATE_OUT)
LATE_BUCKETS = {16: "over-16ms", 64: "over-64ms", 256: "over-256ms", 1024: "over-1024ms"}
# pax#957: where each budget was spent, one count a site (kernel/block's BO_*): a call's start, the journal boundary's
# commit at a call's start, a call's end, the flusher's turn, a fault, an exec copy. Their window differences must add
# up to LATE_OUT's, or the window FAILs: a budget no site counted says nothing about where it went. Beside them, summed
# over the spends, what the disks still owed at each: buffers queued for the cache's requests, chain entries not
# finished, dirty buffers; and the last spend's call (its number + 1; 0 when its site recorded none: a call's start
# and the journal boundary record theirs, a call's end, the flusher, a fault and an exec copy do not). A window
# without these pairs FAILs as one without LATE_OUT does. They decide nothing else: every HOST-FAULT line names them.
LATE_SITES = ("bo-call", "bo-boundary", "bo-end", "bo-flusher", "bo-fault", "bo-exec")
LATE_OWED = ("bo-aioq", "bo-chain", "bo-dirty")
LATE_LAST = "bo-nr"
# pax#957: the chain requests whose entries were of more than one origin (a metadata block's write and the file data
# block's after it, sent as one request): sent to a disk, and awaited holding the kernel lock; and the requests that
# carried a file's data awaited holding the lock behind a synchronous request of another origin, filed under that
# origin (#966) and so in no data count. The write-through row reports their window differences on a KLOCKWT MIXED
# line each take; they decide nothing.
LATE_MIXED = ("mixed-sent", "mixed-under", "behind-data")
# pax#957's witness: each FLUSH held this long by the hold build (flush-hold.py --hold-ms; tests/expected-red.py's
# entry predicts at least this long under the lock), and the writer's seconds. 1,000 ms is over the off-lock budget
# (256 spins of 4,000,000 TSC cycles, 1.024 s over the clock rate in GHz: 284 ms at 3.61 GHz) on any host whose TSC
# runs above 1.024 GHz; 300 ms is over it only above 3.41 GHz, too close to call. The hold kernel states its own
# hold (`hold-ms`): the row names that, and FAILs when it is not HOLD_MS.
HOLD_MS = 1000
HOLD_SECS = 12
# pax#957's wait record: its two boots, their command-line holds, the probe's mode and the rows each judges
WAIT_ROWS = ("waitrec", "waitread")
# gives: whether the disk's cache gives way to a program (user/elf/gives.c; gives.py judges). Each scene is a boot of its
# own: the guest's memory in MiB and its processors. One tier and one firmware: what is asked is the same on all.
GIVES = (("fits", 256, 1), ("large", 256, 1), ("user", 256, 1), ("user", 512, 1), ("mapped", 256, 1), ("root", 256, 1),
         ("reserve", 256, 1), ("inside", 256, 1), ("exec", 256, 1), ("exec96", 512, 1), ("kept", 256, 6), ("turn", 256, 4),
         ("books", 256, 4), ("open", 256, 1), ("both", 256, 1), ("rootbig", 512, 1), ("lines", 256, 1))
GIVES_RESCUES = 8  # boots of `rescue`, a race
GIVES_FILES, GIVES_FILE = 48, 4 << 20  # more than half of 512 MiB: what is read until the cache takes no more
GIVES_DISK = 256 << 20
WR_FHOLD, WR_MRHOLD = 1000, 300
WAIT_BOOTS = {
    "waitrec": (f"pax.fhold={WR_FHOLD}", "flush", ("FLUSH-BEHIND", "OTHER-HOLDER", "BOOKS", "DROPPED", "UNHELD")),
    "waitread": (f"pax.mrhold={WR_MRHOLD}", "read", ("SLOW-READ", "BOOKS", "DROPPED", "UNHELD")),
}
WR_DIRS = 1024
WR_DISK = 1 << 30
WR_SMP = 4
# The rows of a test build run on one tier: the wait rows (their kernel built with the test words) and the witness,
# FLUSH-HOLD-klockhold (its kernel given flush-hold.py's hold). Neither kernel ships. The shipped kernel's share of
# the record (kernel/block's length test and kernel/testwords' empty stub) and every wait under the lock the klock
# rows judge are booted on both tiers by the other rows, and the witness turns green, which its expected-red entry
# catches, on any tier where #957 is fixed. Each release build of a kernel costs a hosted runner about 18 to 24
# minutes (kmain_console 1095 s, the hold kernel 1457 s; a test-words one about 1.7 times a plain one), a native
# one about 8 s, and the job's limit is 90 minutes.
TEST_TIER = "native"


def test_tier(tiers):
    """The one tier a test build's rows run on: TEST_TIER when the legs include it, else the first tier given."""
    return TEST_TIER if TEST_TIER in tiers else tiers[0]


def load_expected_red():
    """tests/expected-red.py: expected-red rows, each tied to an open issue, and the judge every listed row goes
    through (its name has a hyphen: loaded by path)."""
    sys.dont_write_bytecode = True  # no tests/__pycache__ (tests/tool-bytecode-selftest)
    spec = importlib.util.spec_from_file_location("expected_red", ROOT / "tests/expected-red.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EXPECTED_RED = load_expected_red()


def load_gives():
    """gives.py, the judge of the rows of user/elf/gives.c."""
    spec = importlib.util.spec_from_file_location("gives", ROOT / "tests/mpx6-ext2-cache.d/gives.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GIVES_JUDGE = load_gives()


def load_letgo():
    """letgo.py, the judge of the rows of user/elf/letgo.c."""
    spec = importlib.util.spec_from_file_location("letgo", ROOT / "tests/mpx6-ext2-cache.d/letgo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LETGO_JUDGE = load_letgo()


def load_cover():
    """cover.py, the judge of CACHE-COUNT."""
    spec = importlib.util.spec_from_file_location("cover", ROOT / "tests/mpx6-ext2-cache.d/cover.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


COVER_JUDGE = load_cover()


def load_waitrec():
    """tests/mpx6-ext2-cache.d/waitrec.py: the wait record's formats and judges (loaded by path, no bytecode)."""
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("waitrec", ROOT / "tests/mpx6-ext2-cache.d/waitrec.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WAITREC = load_waitrec()
COPY_N, COPY_DIRS = 6000, 600
CALLS = ("copy", "send", "write")
TAR_BASE = COPY_DIRS * 512  # the archive's first file header: after one header a directory
COPY_DISK = 2 << 30


def src_bytes(lo, hi):
    """src.bin's pattern from offset lo to hi: a `%015x\\n` record of each 16-byte unit's index."""
    u0, u1 = lo // 16, (hi + 15) // 16
    blob = b"".join(b"%015x\n" % u for u in range(u0, u1))
    return blob[lo - u0 * 16:hi - u0 * 16]


def layout(base):
    """[(n, size, X_n)] for every file, the first header at `base`, as churn.c lays them out; and the end."""
    x, out = base + 512, []
    for n in range(COPY_N):
        size = 256 + (7 * n) % 16 * 256
        out.append((n, size, x))
        x += (size + 511) // 512 * 512 + 512
    return out, x


def copy_name(n):
    return f"d{n % COPY_DIRS:03d}/f{n:06d}"


def make_tar(path):
    """src.tar: COPY_DIRS directories, then COPY_N files round-robin, each file's bytes src.bin's pattern at its own
    data offset. The names of the members whose data is not at the probe's offset (none, by the USTAR layout)."""
    tlay, _end = layout(TAR_BASE)
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tf:
        for d in range(COPY_DIRS):
            ti = tarfile.TarInfo(f"d{d:03d}")
            ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, EPOCH
            tf.addfile(ti)
        for n, size, x in tlay:
            ti = tarfile.TarInfo(copy_name(n))
            ti.size, ti.mode, ti.mtime = size, 0o644, EPOCH
            tf.addfile(ti, io.BytesIO(src_bytes(x, x + size)))
    with tarfile.open(path) as tf:
        at = {m.name: m.offset_data for m in tf.getmembers() if m.isfile()}
    return [copy_name(n) for n, _size, x in tlay if at.get(copy_name(n)) != x]


def shape(have, want, x):
    """A damaged file's shape: whole (every byte zero), lead-boundary (zero from offset 0 for whole 512-byte units
    up to the source's 4 KiB block boundary, 4096 - x mod 4096, the rest right), lead-elsewhere, or other."""
    if have is None:
        return "missing"
    if len(have) != len(want):
        return f"size {len(have)}"
    z = len(have) - len(have.lstrip(b"\0"))
    if z == len(have):
        return "whole"
    if z % 512 == 0 and z > 0 and have[z:] == want[z:]:
        return "lead-boundary" if z == 4096 - x % 4096 else f"lead-elsewhere {z}"
    return "other"


def say(text):
    print(f"{NAME}: {text}", flush=True)


def die(text):
    say(text)
    sys.exit(2)


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "e2fsck", "dumpe2fs") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, errors="replace", **kw)
    if r.returncode:
        die(f"failed ({r.returncode}): {' '.join(map(str, argv))}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def ovmf():
    """Whether tools/lib.sh's find_ovmf finds the UEFI firmware."""
    r = subprocess.run(["bash", "-c", f". {ROOT}/tools/lib.sh && find_ovmf"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() != ""


def file_bytes(rel):
    n = 64 + (int(hashlib.sha256(rel.encode()).hexdigest()[:8], 16) % 3937)
    seed = (rel + "\n").encode()
    return (seed * (n // len(seed) + 1))[:n]


class Suite:
    def __init__(self, a, rows):
        self.a = a
        self.rows = rows
        self.copy_disks = {}
        self.busybox = None
        build = Path(os.environ.get("PAX_BUILD", ROOT / "build"))
        # one directory a run's rows, so a run of other rows keeps this one's evidence
        self.out = build / NAME / "-".join(rows)
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir(parents=True)
        self.failed = 0
        self.tier = self.fw = ""
        self.paths = [f"/tree/d{d:03d}/f{f:03d}" for d in range(DIRS) for f in range(FILES)]
        self.dirs = ["/tree"] + [f"/tree/d{d:03d}" for d in range(DIRS)]

    def row(self, name, ok, why):
        leg = f"({self.tier} {self.fw}) " if self.tier else ""
        if getattr(self, "take", 1) > 1:
            leg += f"take {self.take}: "  # pax#957: a boot taken again for its HOST-FAULT rows
        say(("PASS " if ok else "FAIL ") + name + " " + leg + why)
        if not ok:
            self.failed += 1

    def kernel_build(self, args, what):
        """tools/build-kernel with ARGS, its length said, so that a slow suite shows which build was slow."""
        t0 = time.monotonic()
        r = subprocess.run([ROOT / "tools/build-kernel", *args], capture_output=True, text=True)
        say(f"built {what} in {time.monotonic() - t0:.0f} s")
        return r

    def build(self):
        why = []
        probe = self.out / "churn"
        r = subprocess.run(["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror",
                            "-Wl,--build-id=none", "-Wl,-z,noexecstack",
                            "-o", probe, ROOT / "user/elf/churn.c"], capture_output=True, text=True)
        if r.returncode:
            die("cc churn.c:\n" + r.stderr)
        hdr = subprocess.run(["readelf", "-hlW", probe], capture_output=True, text=True).stdout
        if not re.search(r"Type: +EXEC", hdr) or "INTERP" in hdr:
            why.append("churn is not a static ET_EXEC")
        self.probe = probe
        self.kernels = {}
        for tier in self.a.tiers:
            if self.a.kernel:
                self.kernels[tier] = Path(self.a.kernel)
                continue
            kdir = self.out / f"kernel-{tier}"
            flag = ["--release"] if tier == "release" else []
            r = self.kernel_build([*flag, "--src", ROOT / "kernel/kmain_console.lu", kdir], f"kmain_console ({tier})")
            if r.returncode:
                die(f"tools/build-kernel ({tier}):\n" + r.stderr[-3000:])
            self.kernels[tier] = Path(r.stdout.strip().splitlines()[-1])
        # pax#957: the witness's hold kernel, kmain_console from a copy of kernel/ given flush-hold.py's test words
        # (boot/ and user/ linked, as tests/mpx6-journal builds its JQ kernel); the checkout's kernel/ is never changed
        self.hold_kernels = {}
        for tier in ([test_tier(self.a.tiers)] if "klockhold" in self.rows else ()):
            if self.a.hold_kernel:
                self.hold_kernels[tier] = Path(self.a.hold_kernel)
                continue
            ov = self.out / f"hold-overlay-{tier}"
            shutil.copytree(ROOT / "kernel", ov / "kernel")
            (ov / "boot").symlink_to(ROOT / "boot")
            (ov / "user").symlink_to(ROOT / "user")
            r = subprocess.run([sys.executable, "-I", "-B", ROOT / "tests/mpx6-ext2-cache.d/flush-hold.py", "--hold-ms",
                                str(HOLD_MS), ov / "kernel"], capture_output=True, text=True)
            if r.returncode:
                die("flush-hold.py:\n" + r.stdout + r.stderr)
            kdir = self.out / f"hold-kernel-{tier}"
            flag = ["--release"] if tier == "release" else []
            r = self.kernel_build([*flag, "--src", ov / "kernel/kmain_console.lu", kdir], f"the hold kernel ({tier})")
            if r.returncode:
                die(f"tools/build-kernel (the hold kernel, {tier}):\n" + r.stderr[-3000:])
            self.hold_kernels[tier] = Path(r.stdout.strip().splitlines()[-1])
        # pax#957's wait record: kmain_console from a copy of kernel/ given flush-hold.py --runtime, built with
        # --test-words (/proc/pax-diskwait is the test build's)
        self.wait_kernels = {}
        for tier in ([test_tier(self.a.tiers)] if any(r in WAIT_ROWS for r in self.rows) else ()):
            ov = self.out / f"wait-overlay-{tier}"
            shutil.copytree(ROOT / "kernel", ov / "kernel")
            (ov / "boot").symlink_to(ROOT / "boot")
            (ov / "user").symlink_to(ROOT / "user")
            r = subprocess.run([sys.executable, "-I", "-B", ROOT / "tests/mpx6-ext2-cache.d/flush-hold.py", "--runtime",
                                ov / "kernel"], capture_output=True, text=True)
            if r.returncode:
                die("flush-hold.py --runtime:\n" + r.stdout + r.stderr)
            kdir = self.out / f"wait-kernel-{tier}"
            flag = ["--release"] if tier == "release" else []
            r = self.kernel_build([*flag, "--test-words", "--src", ov / "kernel/kmain_console.lu", kdir],
                                  f"the wait record's kernel ({tier}, test words)")
            if r.returncode:
                die(f"tools/build-kernel (the wait record's kernel, {tier}):\n" + r.stderr[-3000:])
            self.wait_kernels[tier] = Path(r.stdout.strip().splitlines()[-1])
        # CACHE-COUNT: kmain_console as it is, with the test words
        self.count_kernels = {}
        for tier in ([test_tier(self.a.tiers)] if "cover" in self.rows else ()):
            kdir = self.out / f"count-kernel-{tier}"
            r = self.kernel_build([*(["--release"] if tier == "release" else []), "--test-words", "--src",
                                   ROOT / "kernel/kmain_console.lu", kdir], f"the count's kernel ({tier}, test words)")
            if r.returncode:
                die(f"tools/build-kernel (the count's kernel, {tier}):\n" + r.stderr[-3000:])
            self.count_kernels[tier] = Path(r.stdout.strip().splitlines()[-1])
        # FETCH-EIO: kmain_console from a copy of kernel/ given fetch-fault.py's test build
        self.ff_kernels = {}
        for tier in ([test_tier(self.a.tiers)] if "fetchfault" in self.rows else ()):
            ov = self.out / f"fetchfault-overlay-{tier}"
            shutil.copytree(ROOT / "kernel", ov / "kernel")
            (ov / "boot").symlink_to(ROOT / "boot")
            (ov / "user").symlink_to(ROOT / "user")
            r = subprocess.run([sys.executable, "-I", "-B", ROOT / "tests/mpx6-ext2-cache.d/fetch-fault.py",
                                ov / "kernel"], capture_output=True, text=True)
            if r.returncode:
                die("fetch-fault.py:\n" + r.stdout + r.stderr)
            kdir = self.out / f"fetchfault-kernel-{tier}"
            flag = ["--release"] if tier == "release" else []
            r = self.kernel_build([*flag, "--src", ov / "kernel/kmain_console.lu", kdir],
                                  f"the fetch-fault kernel ({tier})")
            if r.returncode:
                die(f"tools/build-kernel (the fetch-fault kernel, {tier}):\n" + r.stderr[-3000:])
            self.ff_kernels[tier] = Path(r.stdout.strip().splitlines()[-1])
        seed = self.out / "seed"
        for rel in self.paths:
            p = seed / rel.lstrip("/")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(file_bytes(rel))
        (seed / "log").mkdir()
        # Every name's times, set after the last read of the tree: os.walk
        # reads each directory once, and a directory read after its times
        # were set takes a new access time on the host, which mke2fs -d
        # copies and relatime then keeps.
        names = [Path(dirpath) / n for dirpath, dirnames, filenames in os.walk(seed) for n in filenames + dirnames]
        for name in names + [seed]:
            os.utime(name, (EPOCH, EPOCH))
        self.disk = self.out / "disk.img"
        with self.disk.open("wb") as f:
            f.truncate(20 << 30)
        env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH), SOURCE_DATE_EPOCH=str(EPOCH))
        r = process(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-N", str(160 * 256),
                     "-O", "^resize_inode", "-E", "root_owner=0:0", "-L", "pax-churn", "-U",
                     "5ca1ab1e-0000-4000-8000-000000000164", "-d", seed, self.disk],
                    capture_output=True, text=True, env=env)
        if r.returncode:
            die("mke2fs:\n" + r.stdout + r.stderr)
        shutil.rmtree(seed)
        r = process(["e2fsck", "-fn", self.disk], capture_output=True, text=True)
        if r.returncode:
            why.append("the new disk is not clean: " + r.stdout[-400:])
        # The access times as made: a lost change leaves one as it was.
        self.before = self.stats(self.disk, self.paths + self.dirs)
        late = [(p, s[0]) for p, s in zip(self.paths + self.dirs, self.before) if s[2] > s[3]]
        if late:
            why.append(f"{len(late)} of {len(self.before)} inodes on the made disk have an access time after their "
                       f"modification time, which relatime keeps: " + ", ".join(f"{p} (inode {i})" for p, i in late[:6]))
        dump = run(["dumpe2fs", "-h", self.disk])
        groups = re.search(r"^Block count:\s+(\d+)", dump, re.M)
        (self.out / "disk.dumpe2fs").write_text(dump)
        self.row("C0", not why, "; ".join(why) if why else
                 f"churn static, kmain_console ({', '.join(self.kernels)})"
                 + (f" and its hold build ({', '.join(self.hold_kernels)})" if self.hold_kernels else "")
                 + (f" and its fetch-fault build ({', '.join(self.ff_kernels)})" if self.ff_kernels else "")
                 + f", disk of {len(self.paths)} files in {DIRS} directories, "
                 f"{groups.group(1) if groups else '?'} blocks, clean")
        if why:
            sys.exit(1)

    def build_copy(self):
        """C0-copy: src.bin, src.tar (held to the probe's offsets), the ext2 and ext3 disks holding both, clean;
        BusyBox for the tar boot."""
        why = []
        seed = self.out / "copy-seed"
        seed.mkdir()
        _lay, end = layout(0)
        (seed / "src.bin").write_bytes(src_bytes(0, end))
        off = make_tar(seed / "src.tar")
        if off:
            why.append(f"{len(off)} archive members' data not at the probe's offset: {', '.join(off[:4])}")
        env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH), SOURCE_DATE_EPOCH=str(EPOCH))
        fss = sorted({"ext3" if r == "copy3" else "ext2" for r in self.rows if r in COPY_ROWS})
        for fs in fss:
            disk = self.out / f"copy-{fs}.img"
            with disk.open("wb") as f:
                f.truncate(COPY_DISK)
            ext = "root_owner=0:0" if fs == "ext2" else "root_owner=0:0,lazy_journal_init=1"
            r = process(["mke2fs", "-q", "-F", "-t", fs, "-b", "4096", "-I", "256", "-E", ext, "-L", f"pax-copy-{fs}",
                         "-U", "5ca1ab1e-0000-4000-8000-000000000647", "-d", seed, disk], capture_output=True, text=True, env=env)
            if r.returncode:
                die(f"mke2fs ({fs}):\n" + r.stdout + r.stderr)
            r = process(["e2fsck", "-fn", disk], capture_output=True, text=True)
            if r.returncode:
                why.append(f"the new {fs} disk is not clean: " + r.stdout[-400:])
            self.copy_disks[fs] = disk
        shutil.rmtree(seed)
        if "tar" in self.rows:
            run([ROOT / "tools/fetch-busybox", self.out / "bb"])
            self.busybox = self.out / "bb/busybox"
        self.row("C0-copy", not why, "; ".join(why) if why else
                 f"src.bin of {end} bytes and src.tar's {COPY_N} files at the probe's offsets on {' and '.join(fss)} "
                 f"disks of {COPY_DISK >> 30} GiB, clean" + ("; BusyBox fetched" if self.busybox else ""))
        if why:
            sys.exit(1)

    def build_klock(self):
        """C0-klock (pax#849): /big made by bigelf.py, the ext3 and ext2 disks holding it, clean, /big on each as made."""
        why = []
        seed = self.out / "klock-seed"
        seed.mkdir()
        digests = {}
        for name, size in (("small", KLOCK_SMALL), ("big", KLOCK_BIG)):
            path = seed / name
            r = subprocess.run([sys.executable, "-I", ROOT / "tests/mpx6-ext2-cache.d/bigelf.py", path, str(size)],
                               capture_output=True, text=True)
            if r.returncode or path.stat().st_size != size:
                die("bigelf.py:\n" + r.stdout + r.stderr)
            blob = path.read_bytes()
            digests[name] = hashlib.sha256(blob).hexdigest()
            if name == "big":
                self.large_checks = {op: f"{zlib.adler32(blob[at:at + LARGE_SIZE]):08x}" for op, at in LARGE_AT.items()}
        env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH), SOURCE_DATE_EPOCH=str(EPOCH))
        self.klock_disks = {}
        for fs in sorted({KLOCK_BOOTS[r][0] for r in self.rows if r in KLOCK_ROWS}):
            disk = self.out / f"klock-{fs}.img"
            with disk.open("wb") as f:
                f.truncate(KLOCK_DISK)
            ext = "root_owner=0:0" if fs == "ext2" else "root_owner=0:0,lazy_journal_init=1"
            r = process(["mke2fs", "-q", "-F", "-t", fs, "-b", "4096", "-I", "256", "-E", ext, "-L", f"pax-klock-{fs}",
                         "-U", "5ca1ab1e-0000-4000-8000-000000000849", "-d", seed, disk], capture_output=True, text=True, env=env)
            if r.returncode:
                die(f"mke2fs ({fs}):\n" + r.stdout + r.stderr)
            r = process(["e2fsck", "-fn", disk], capture_output=True, text=True)
            if r.returncode:
                why.append(f"the new {fs} disk is not clean: " + r.stdout[-400:])
            for name, want in digests.items():
                got = disk.parent / f"klock-{fs}-{name}"
                process(["debugfs", "-R", f"dump /{name} {got}", disk], capture_output=True)
                have = hashlib.sha256(got.read_bytes()).hexdigest() if got.exists() else "missing"
                if have != want:
                    why.append(f"/{name} on the {fs} disk is {have}, not {want}")
                got.unlink(missing_ok=True)
            self.klock_disks[fs] = disk
        shutil.rmtree(seed)
        self.row("C0-klock", not why, "; ".join(why) if why else
                 f"/small ({KLOCK_SMALL}) and /big ({KLOCK_BIG}) verified on {' and '.join(sorted(self.klock_disks))} disks of "
                 f"{KLOCK_DISK >> 30} GiB, clean")
        if why:
            sys.exit(1)

    def build_iocount(self):
        """C0-iocount (px261): /cold, the ext2 disk holding it, clean, /cold on it as made."""
        why = []
        seed = self.out / "iocount-seed"
        seed.mkdir()
        cold = bytes((i * 131 + (i >> 12) * 7) & 0xff for i in range(IOCOUNT_COLD))
        (seed / "cold").write_bytes(cold)
        env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH), SOURCE_DATE_EPOCH=str(EPOCH))
        disk = self.out / "iocount.img"
        with disk.open("wb") as f:
            f.truncate(IOCOUNT_DISK)
        r = process(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-E", "root_owner=0:0",
                     "-L", "pax-iocount", "-U", "5ca1ab1e-0000-4000-8000-000000000261", "-d", seed, disk],
                    capture_output=True, text=True, env=env)
        if r.returncode:
            die("mke2fs (iocount):\n" + r.stdout + r.stderr)
        r = process(["e2fsck", "-fn", disk], capture_output=True, text=True)
        if r.returncode:
            why.append("the new disk is not clean: " + r.stdout[-400:])
        got = self.out / "iocount-cold"
        process(["debugfs", "-R", f"dump /cold {got}", disk], capture_output=True)
        if not got.exists() or got.read_bytes() != cold:
            why.append("/cold on the disk is not as made")
        got.unlink(missing_ok=True)
        shutil.rmtree(seed)
        self.iocount_disk = disk
        self.row("C0-iocount", not why, "; ".join(why) if why else
                 f"/cold ({IOCOUNT_COLD} bytes) verified on an ext2 disk of {IOCOUNT_DISK >> 30} GiB, clean")
        if why:
            sys.exit(1)

    def build_gives(self):
        """gives.c, the programs it starts (big.c), and a disk of files whose every 16 bytes say where they are."""
        self.gives_files = []
        for name, src, args in (("gives", "gives.c", ()), ("letgo", "letgo.c", ()), ("cover", "cover.c", ()), *((f"big{n}", "big.c", (f"-DMIB={n}",)) for n in (24, 40, 96))):
            exe = self.out / name
            r = subprocess.run(["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", *args, "-o", exe,
                                ROOT / "user/elf" / src], capture_output=True, text=True)
            if r.returncode:
                die(f"cc {src}:\n" + r.stderr)
            self.gives_files.append(f"/bin/{name}={exe}:755")
        seed = self.out / "gives-seed"
        seed.mkdir()
        for k in range(GIVES_FILES):
            with (seed / f"f{k:03d}").open("wb") as f:
                for at in range(0, GIVES_FILE, 1 << 20):
                    f.write(b"".join(b"%04d %010x\n" % (k, at + i) for i in range(0, 1 << 20, 16)))
        self.gives_disk = self.out / "gives.img"
        with self.gives_disk.open("wb") as f:
            f.truncate(GIVES_DISK)
        r = process(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-d", seed, self.gives_disk],
                    capture_output=True, text=True)
        if r.returncode:
            die("mke2fs (gives):\n" + r.stdout + r.stderr)
        shutil.rmtree(seed)

    def gives(self, row):
        """The rows of a cache that gives way: a boot a scene, RESCUE-KEPT over several. A row that says nothing is red."""
        def boot(scene, mib, smp, tag=""):
            t0 = time.monotonic()
            disk, text, rc = self.boot(f"{row}-{scene}-{mib}{tag}", f"/bin/gives {scene}", disk=self.gives_disk,
                                       extra=self.gives_files, opts="ro", smp=smp, mem=f"{mib}M")
            disk.unlink()
            (self.out / f"{self.tier}-{self.fw}-{row}-{scene}-{mib}{tag}" / "boot.iso").unlink()
            why = [w for w, bad in ((f"not halted (qemu-halt {rc})", rc != 0), ("PANIC", re.search(r"^PANIC ", text, re.M)),
                                    ("an ext2 fault line", re.search(r"^ext2: vda: [a-z]", text, re.M))) if bad]
            return text, why, time.monotonic() - t0

        for scene, mib, smp in GIVES:
            text, why, took = boot(scene, mib, smp)
            for one in ((scene, "cover") if scene == "open" else (scene,)):  # one boot, two rows
                rc, said = GIVES_JUDGE.line(text, one)
                said = said.split(": ", 1)[1] + "".join(f"; {w}" for w in why) + f"; {mib} MiB, {took:.0f} s"
                slow = re.search(r"^gives: (?:turn|books) (the (?:longest round took \d+ ms of \d+|halves took \d+ and \d+ ms))$", text, re.M)
                said += f"; {slow[1]}" if slow else ""
                f, _missing = GIVES_JUDGE.facts(text, one)
                name = GIVES_JUDGE.ROWS[one] + (f"-{mib}" if scene == "user" else "")
                facts = {} if f is None else {
                    "refused": int(f["answer"] == "ENOMEM" and f["got"] == 0), "ended": f["ended"], "grew": f["grew"],
                    "after": f["after"], "asked-for": f["want"], "free": f["free"], "right": int(f["right"] == f["files"] > 0)}
                self.judged_row(name, rc == 0 and not why, said, facts)
        texts, bad, t0 = [], [], time.monotonic()
        for k in range(GIVES_RESCUES):
            text, why, _took = boot("rescue", 256, 6, f"-{k}")
            texts.append(text)
            bad += [f"boot {k}: {w}" for w in why]
        rc, said = GIVES_JUDGE.boots(texts, "rescue")
        self.row("RESCUE-KEPT", rc == 0 and not bad, "; ".join([said.split(": ", 1)[1], *bad]) + f"; {time.monotonic() - t0:.0f} s")

    def letgo(self, row):
        """A page comes free after a refusal: every way in one boot, the disk to be written."""
        t0 = time.monotonic()
        disk, text, rc = self.boot(row, "\n".join(f"/bin/letgo {w}" for w in LETGO_JUDGE.WAYS), disk=self.gives_disk,
                                   extra=[f for f in self.gives_files if f.startswith("/bin/letgo=")], mem="256M")
        disk.unlink()
        (self.out / f"{self.tier}-{self.fw}-{row}" / "boot.iso").unlink()
        why = [w for w, bad in ((f"not halted (qemu-halt {rc})", rc != 0), ("an ext2 fault line", re.search(r"^ext2: vda: [a-z]", text, re.M))) if bad]
        took = time.monotonic() - t0
        for name, wrong, seen in LETGO_JUDGE.judge(text):
            self.row(name, not wrong and not why, "; ".join([wrong or seen, *why]) + f"; one boot of 256 MiB, {took:.0f} s")

    def cover(self, row):
        """CACHE-COUNT: the count of the pages that give way against a look at every file, at every read of it; and
        CACHE-COUNT-LOST: a count made wrong, which must not stop the machine nor refuse anybody."""
        ways = [f"/bin/letgo {w}" for w in LETGO_JUDGE.WAYS]
        for name, tag, runs, words, judge in (("CACHE-COUNT", "", [*ways, "/bin/cover"], "pax.givescheck", COVER_JUDGE.judge),
                                              ("CACHE-COUNT-LOST", "-lost", ["/bin/cover lost", *ways], None, COVER_JUDGE.lost)):
            t0 = time.monotonic()
            disk, text, rc = self.boot(row + tag, "\n".join(runs), disk=self.gives_disk,
                                       extra=[f for f in self.gives_files if f.startswith(("/bin/letgo=", "/bin/cover="))], mem="256M",
                                       kernel=self.count_kernels[self.tier], cmdline=words)
            disk.unlink()
            (self.out / f"{self.tier}-{self.fw}-{row}{tag}" / "boot.iso").unlink()
            wrong, seen = judge(text)
            why = [w for w, bad in ((f"not halted (qemu-halt {rc})", rc != 0), ("an ext2 fault line", re.search(r"^ext2: vda: [a-z]", text, re.M))) if bad]
            self.row(name, not wrong and not why, "; ".join([wrong or seen, *why]) + f"; 256 MiB, {time.monotonic() - t0:.0f} s")

    @staticmethod
    def io_points(text):
        """px261: the probe's io lines, {point: {line name: {key: value}}} (`iocount: POINT NAME k v ...`)."""
        pts = {}
        for m in re.finditer(r"^iocount: (\S+) (io(?:-[a-z]+)?) ((?:\S+ \d+)(?: \S+ \d+)*)$", text, re.M):
            pairs = m.group(3).split()
            pts.setdefault(m.group(1), {})[m.group(2)] = {pairs[i]: int(pairs[i + 1]) for i in range(0, len(pairs), 2)}
        return pts

    @staticmethod
    def io_diff(pts, a, b, line):
        """px261: line `line`'s differences from point a to b ({key: n}), or None when either is missing."""
        la, lb = pts.get(a, {}).get(line), pts.get(b, {}).get(line)
        if la is None or lb is None:
            return None
        return {k: lb.get(k, 0) - la.get(k, 0) for k in set(la) | set(lb)}

    @staticmethod
    def io_sources(text):
        """px261: the probe's `iosrc: POINT FILE NAMES|absent` lines, {point: {file: [names] or None when absent}}."""
        src = {}
        for m in re.finditer(r"^iosrc: (\S+) (pax-cpus|pax-io) (\S+)$", text, re.M):
            names = None if m.group(3) == "absent" else [] if m.group(3) == "-" else m.group(3).split(",")
            src.setdefault(m.group(1), {})[m.group(2)] = names
        return src

    def io_split(self, name, text, points):
        """px261: row `name`: at each of `points`, /proc/pax-io's lines are as `paxio_names_ok` says and /proc/pax-cpus
        prints no io line."""
        src, bad = self.io_sources(text), []
        for p in points:
            s = src.get(p, {})
            if "pax-cpus" not in s or "pax-io" not in s:
                bad.append(f"`{p}`: no iosrc line for " + " or ".join(f for f in ("pax-cpus", "pax-io") if f not in s))
                continue
            if s["pax-io"] is None:
                bad.append(f"`{p}`: /proc/pax-io absent")
            elif not paxio_names_ok(s["pax-io"]):
                bad.append(f"`{p}`: /proc/pax-io's lines {','.join(s['pax-io']) or '-'}, want {','.join(PAXIO_LINES)}, "
                           f"up to {GIVEN_LINES} io-given-up, io-given-up-more if more, {','.join(PAXIO_TAIL)}")
            extra = [n for n in s["pax-cpus"] if n not in PAXCPUS_IO]
            if extra:
                bad.append(f"`{p}`: /proc/pax-cpus still prints {','.join(extra)}")
        self.row(name, not bad, "; ".join(bad[:3]) + (f" (and {len(bad) - 3} more)" if len(bad) > 3 else "") if bad else
                 f"at {len(points)} points /proc/pax-io holds the {len(PAXIO_LINES)} counter and wait lines, the "
                 f"given-up lines and their total, and /proc/pax-cpus none of them")

    def memory(self, row, text):
        """IOCOUNT-MEMORY: /proc/meminfo's cache and swap lines against files of known size."""
        pts, bad = {}, []
        for m in re.finditer(r"^mem: (\S+)((?: \S+ (?:\d+|absent))+)$", text, re.M):
            w = m.group(2).split()
            pts[m.group(1)] = {w[i]: None if w[i + 1] == "absent" else int(w[i + 1]) for i in range(0, len(w), 2)}
        points = ("cold0", "cold", "aw0", "aw", "mem0", "mem1", "mem2")
        lost = [f"{n} at `{p}`" for p in points for n in MEM_NAMES if pts.get(p, {}).get(n) is None]
        if lost:
            self.row(f"IOCOUNT-MEMORY-{row}", False, f"no {lost[0]} ({len(lost)} readings missing)")
            return
        d = lambda a, b, n: pts[b][n] - pts[a][n]
        for a, b, kb in (("cold0", "cold", IOCOUNT_COLD >> 10), ("aw0", "aw", IOCOUNT_AW_UNITS * 4), ("mem0", "mem1", MEM_FILE)):
            if not kb <= d(a, b, "Cached") <= kb + MEM_SLACK:
                bad.append(f"Cached {d(a, b, 'Cached'):+d} kB from {a} to {b}, want +{kb} to +{kb + MEM_SLACK}")
        if abs(d("mem0", "mem2", "Cached")) > 4:
            bad.append(f"Cached {d('mem0', 'mem2', 'Cached'):+d} kB once the file is removed, want 0")
        if abs(d("mem0", "mem1", "Cached") + d("mem0", "mem1", "MemFree")) > MEM_SLACK:
            bad.append(f"MemFree {d('mem0', 'mem1', 'MemFree'):+d} kB while Cached {d('mem0', 'mem1', 'Cached'):+d} kB")
        if pts["aw"]["Buffers"] != MEM_BUFFERS:
            bad.append(f"Buffers {pts['aw']['Buffers']} kB once the cache is full, want {MEM_BUFFERS}")
        bad += [f"{n} {pts[p][n]} at `{p}`, want 0" for p in points for n in MEM_NAMES[3:] if pts[p][n] != 0]
        self.row(f"IOCOUNT-MEMORY-{row}", not bad, "; ".join(bad[:4]) if bad else
                 f"Cached {d('cold0', 'cold', 'Cached'):+d} kB over /cold, {d('aw0', 'aw', 'Cached'):+d} over /aw, "
                 f"{d('mem0', 'mem1', 'Cached'):+d} over 8 MiB in memory and {d('mem0', 'mem2', 'Cached'):+d} once removed; "
                 f"Buffers {pts['aw']['Buffers']} kB, the whole cache; no swap")

    def iocount(self, row):
        """px261: the counters' boot (`iocount` with the map, `iocountoff` without) and its rows."""
        on = row == "iocount"
        line = "/bin/churn iocount /mnt /dev/sdb"
        disk, text, rc = self.boot(row, line, self.iocount_disk, "ext2", ahci=True, raw=True,
                                   cmdline="pax.iomap" if on else None)
        self.common(row, text, rc, "iocount: end", "sda")
        pts = self.io_points(text)
        need = IOCOUNT_LINES
        points = ("start", "hist0", "hist", "rr0", "rr1", "rr2", "cold0", "cold", "aw0", "aw", "end")
        self.io_split(f"IOCOUNT-SPLIT-{row}", text, points)
        self.memory(row, text)
        missing = [f"{p} {n}" for p in points for n in need if n not in pts.get(p, {})]
        if missing:
            for name in ("HIST", "BOOKS", "COLD", "AFTERWRITE", "EVICT", "MAP") + (("REREAD",) if on else ()):
                self.row(f"IOCOUNT-{name}-{row}", False, f"no {missing[0].split()[1]} line at `{missing[0].split()[0]}` "
                         f"({len(missing)} lines missing): the kernel prints none")
            self.fsck(row, disk)
            return
        d = lambda a, b, n: self.io_diff(pts, a, b, n)
        # IOCOUNT-HIST: one more request in each of five buckets, none elsewhere; raw I/O's 5 requests, 432 sectors
        size, reads, rsect = d("hist0", "hist", "io-size"), d("hist0", "hist", "io-reads"), d("hist0", "hist", "io-rsect")
        want = {"4k": 1, "8k": 1, "16k": 1, "64k": 1, "128k": 1}
        bad = [f"{b} +{size.get(b, 0)}, want +{want.get(b, 0)}" for b, _m in IO_SIZE if size.get(b, 0) != want.get(b, 0)]
        bad += [f"{p} +{reads.get(p, 0)} requests, want +{5 if p == 'other' else 0}" for p in IO_PATHS
                if reads.get(p, 0) != (5 if p == "other" else 0)]
        if rsect.get("other", 0) != 432:
            bad.append(f"other +{rsect.get('other', 0)} sectors, want +432")
        self.row(f"IOCOUNT-HIST-{row}", not bad, "; ".join(bad) if bad else
                 "five raw reads: one more request in each of 4k, 8k, 16k, 64k and 128k, none elsewhere; other +5 "
                 "requests, +432 sectors")
        # IOCOUNT-BOOKS: every read request in one size bucket, one path and one latency bucket (start to end)
        size, reads, rsect = d("start", "end", "io-size"), d("start", "end", "io-reads"), d("start", "end", "io-rsect")
        lat, kreq, kind = d("start", "end", "io-lat"), d("start", "end", "io-kreq"), d("start", "end", "io-kind")
        mp = d("start", "end", "io-map")
        n = sum(reads.get(p, 0) for p in IO_PATHS)
        bad = []
        if sum(size.get(b, 0) for b, _m in IO_SIZE) != n:
            bad.append(f"size buckets {sum(size.get(b, 0) for b, _m in IO_SIZE)}, paths {n}")
        if sum(lat.get(b, 0) for b in IO_LAT) != n:
            bad.append(f"latency buckets {sum(lat.get(b, 0) for b in IO_LAT)}, paths {n}")
        if lat.get("late", 0) > n:
            bad.append(f"late {lat.get('late', 0)} of {n}")
        sectors = sum(rsect.get(p, 0) for p in IO_PATHS)
        lo = hi = prev = 0
        for b, most in IO_SIZE:
            lo += size.get(b, 0) * (prev + 1)
            hi = None if hi is None or (most is None and size.get(b, 0)) else hi + size.get(b, 0) * (most or 0)
            prev = most or prev
        if sectors < lo or (hi is not None and sectors > hi):
            bad.append(f"{sectors} sectors in {n} requests do not fit their buckets ({lo} to {hi})")
        if on:
            if sum(kreq.get(k, 0) for k in IO_KREQ) != n:
                bad.append(f"request kinds {sum(kreq.get(k, 0) for k in IO_KREQ)}, paths {n}")
            units = sum(kind.get(k, 0) for k in IO_KINDS) + mp.get("untracked", 0)
            if not (sectors // 8 <= units <= sectors // 8 + 2 * n):
                bad.append(f"unit kinds {units} for {sectors} sectors in {n} requests")
        self.row(f"IOCOUNT-BOOKS-{row}", not bad and n > 0, "; ".join(bad) if bad else
                 f"{n} read requests ({sectors} sectors) each in one size bucket, one path and one latency bucket"
                 + (", one request kind; every unit one kind" if on else ""))
        # IOCOUNT-REREAD: the same 32 KiB read twice, cold then re-read
        if on:
            k1, k2 = d("rr0", "rr1", "io-kind"), d("rr1", "rr2", "io-kind")
            q1, q2 = d("rr0", "rr1", "io-kreq"), d("rr1", "rr2", "io-kreq")
            u2 = d("rr1", "rr2", "io-reuse")
            bad = []
            if k1.get("other-cold", 0) != 8 or q1.get("cold", 0) != 1:
                bad.append(f"first read: other-cold +{k1.get('other-cold', 0)}, want +8; cold requests "
                           f"+{q1.get('cold', 0)}, want +1")
            if k2.get("other-reread", 0) != 8 or q2.get("reread", 0) != 1:
                bad.append(f"second read: other-reread +{k2.get('other-reread', 0)}, want +8; re-read requests "
                           f"+{q2.get('reread', 0)}, want +1")
            if u2.get("2m", 0) != 8:
                bad.append(f"second read: reuse 2m +{u2.get('2m', 0)}, want +8")
            self.row(f"IOCOUNT-REREAD-{row}", not bad, "; ".join(bad) if bad else
                     "first read: 8 units cold, one cold request; second: 8 units re-read, one re-read request, all in "
                     "reuse 2m")
        # IOCOUNT-COLD: /cold read once: its bytes; read-ahead issued = used; with the map, its units cold
        got = re.search(r"^iocount: cold (\d+) bytes, (\d+) differ$", text, re.M)
        ah, kind = d("cold0", "cold", "io-ahead"), d("cold0", "cold", "io-kind")
        bad = []
        if not got or int(got.group(1)) != IOCOUNT_COLD or int(got.group(2)) != 0:
            bad.append("/cold: " + (f"{got.group(1)} bytes, {got.group(2)} differ" if got else "no `iocount: cold` line"))
        if not (ah.get("issued", 0) > 0 and ah.get("used", 0) == ah.get("issued", 0) and ah.get("unused", 0) == 0):
            bad.append(f"read-ahead issued +{ah.get('issued', 0)}, used +{ah.get('used', 0)}, evicted unused "
                       f"+{ah.get('unused', 0)}")
        if on and (kind.get("data-cold", 0) != IOCOUNT_COLD // 4096 or kind.get("data-reread", 0) or
                   kind.get("data-written", 0)):
            bad.append(f"data-cold +{kind.get('data-cold', 0)}, want +{IOCOUNT_COLD // 4096}; data-reread "
                       f"+{kind.get('data-reread', 0)}, data-written +{kind.get('data-written', 0)}, want +0")
        self.row(f"IOCOUNT-COLD-{row}", not bad, "; ".join(bad) if bad else
                 f"/cold's {IOCOUNT_COLD} bytes right; read-ahead {ah['issued']} issued, all used"
                 + (f"; {IOCOUNT_COLD // 4096} data units cold" if on else ""))
        # IOCOUNT-AFTERWRITE: /aw read back after it left the cache
        got = re.search(r"^iocount: aw (\d+) bytes, (\d+) differ$", text, re.M)
        kind, ru = d("aw0", "aw", "io-kind"), d("aw0", "aw", "io-reuse")
        bad = []
        if not got or int(got.group(1)) != IOCOUNT_AW_UNITS * 4096 or int(got.group(2)) != 0:
            bad.append("/aw: " + (f"{got.group(1)} bytes, {got.group(2)} differ" if got else "no `iocount: aw` line"))
        if on:
            w = kind.get("data-written", 0)
            if not (512 <= w <= IOCOUNT_AW_UNITS) or kind.get("data-cold", 0) or kind.get("data-reread", 0):
                bad.append(f"data-written +{w}, want 512 to {IOCOUNT_AW_UNITS}; data-cold +{kind.get('data-cold', 0)}, "
                           f"data-reread +{kind.get('data-reread', 0)}, want +0")
            near = ru.get("2m", 0) + ru.get("8m", 0)
            if near != sum(ru.get(b, 0) for b in IO_REUSE) or near < w:
                bad.append(f"reuse: 2m and 8m +{near} of +{sum(ru.get(b, 0) for b in IO_REUSE)}, data-written +{w}")
        self.row(f"IOCOUNT-AFTERWRITE-{row}", not bad, "; ".join(bad) if bad else
                 f"/aw's {IOCOUNT_AW_UNITS * 4096} bytes right" +
                 (f"; {kind.get('data-written', 0)} data units read after their write, none cold or re-read, all "
                  "within 2,048 buffers admitted" if on else ""))
        # IOCOUNT-EVICT: the hand's take-backs, each by its reason
        ev, ca = d("cold", "aw", "io-evict"), d("cold", "aw", "io-cache")
        hand = sum(ev.get(k, 0) for k in IO_EVICT_HAND)
        self.row(f"IOCOUNT-EVICT-{row}", hand == ca.get("taken", -1) and hand > 0,
                 f"taken +{ca.get('taken', 0)}; " + ", ".join(f"{k} +{ev.get(k, 0)}" for k in IO_EVICT_HAND))
        # IOCOUNT-MAP: the map's frames and kinds at end
        m, k, q, u = pts["end"]["io-map"], pts["end"]["io-kind"], pts["end"]["io-kreq"], pts["end"]["io-reuse"]
        if on:
            ok = m.get("on") == 1 and 1 <= m.get("frames", 0) <= IOCOUNT_MAP_FRAMES and m.get("untracked", 1) == 0
        else:
            ok = m == {"on": 0, "frames": 0, "untracked": 0} and not any(k.values()) and not any(q.values()) and \
                not any(u.values())
        self.row(f"IOCOUNT-MAP-{row}", ok, f"on {m.get('on')} frames {m.get('frames')} untracked {m.get('untracked')}"
                 + ("" if on else f"; kinds {sum(k.values())}, request kinds {sum(q.values())}, reuse {sum(u.values())}"))
        self.fsck(row, disk)

    def boot(self, row, run_line, disk=None, fstype="ext2", extra=(), ahci=False, opts="defaults", usb=False,
             raw=False, kernel=None, cmdline=None, smp=None, mem="1G"):
        kernel = kernel or self.kernels[self.tier]  # pax#957: the witness boots its hold kernel
        work = self.out / f"{self.tier}-{self.fw}-{row}"
        work.mkdir()
        dev = "sda" if ahci or usb else "vda"  # pax#849: an AHCI or USB disk is sd<letter>, as SATA's are
        (work / "fstab").write_text(f"/dev/{dev} /mnt {fstype} {opts} 0 0\n")
        (work / "pax-run").write_text(run_line + "\n")
        archive = work / "initramfs.cpio"
        run([ROOT / "tools/mkinitramfs", archive, f"/bin/churn={self.probe}:755", *extra, "/mnt/:755", "/tmp/:1777",
             f"/etc/fstab={work / 'fstab'}:644", f"/etc/pax-run={work / 'pax-run'}:644"])
        iso = work / "boot.iso"
        conf = ROOT / "boot/limine-initramfs.conf"
        if cmdline:
            # pax#957's wait record: boot/limine-initramfs.conf with the boot's test words on the command line
            conf = work / "limine.conf"
            conf.write_text("timeout: 0\nquiet: yes\n\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n"
                            f"    module_path: boot():/boot/initramfs.cpio\n    cmdline: {cmdline}\n")
        run([ROOT / "tools/mkimage", "--conf", conf, "--add", archive, "initramfs.cpio", kernel, iso])
        made = disk or self.disk
        disk = work / "disk.img"
        r = subprocess.run(["cp", "--sparse=always", made, disk])
        if r.returncode:
            die("cp the disk")
        log = work / "serial.log"
        bus = (["--qemu", "-device", "--qemu", "ahci,id=ca", "--qemu", "-device", "--qemu", "ide-hd,bus=ca.0,drive=d0"]
               if ahci else ["--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0"])
        if usb:
            # pax#849: the disk behind QEMU's xHCI as a USB mass-storage device (Bulk-Only), sda
            bus = ["--qemu", "-device", "--qemu", "qemu-xhci,id=xh", "--qemu", "-device", "--qemu",
                   "usb-storage,bus=xh.0,drive=d0"]
        if raw:
            # pax#849: a blank second disk on the AHCI's second port, /dev/sdb, for the raw phase
            blank = work / "raw.img"
            with blank.open("wb") as f:
                f.truncate(KLOCK_RAW)
            bus += ["--qemu", "-drive", "--qemu", f"file={blank},if=none,id=d1,format=raw",
                    "--qemu", "-device", "--qemu", "ide-hd,bus=ca.1,drive=d1"]
        cpus = ["--qemu", "-smp", "--qemu", str(smp)] if smp else []
        r = subprocess.run([ROOT / "tools/qemu-halt", "--firmware", self.fw, "--serial", log,
                            "--timeout", "900", "--qemu", "-m", "--qemu", mem, *cpus, "--elf", kernel,
                            "--marker", "halt|PANIC .*",
                            "--qemu", "-drive", "--qemu", f"file={disk},if=none,id=d0,format=raw", *bus, iso],
                           capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        if row == "klockwt" or row.startswith("klockwt-take"):
            meta = log.with_name(log.name + ".meta")
            accel = re.search(r"^accel: (kvm|tcg)$", meta.read_text(), re.M) if meta.is_file() else None
            cpuinfo = Path("/proc/cpuinfo")
            cpu = re.search(r"^model name\s*:\s*(.+)$", cpuinfo.read_text(), re.M) if cpuinfo.is_file() else None
            say(f"RUNNER KLOCKWT ({self.tier} {self.fw}) {row}: kernel={os.uname().release}; "
                f"cpu={cpu[1] if cpu else 'unknown'}; accel={accel[1] if accel else 'unknown'}")
        text = log.read_text(errors="replace") if log.exists() else ""
        # tools/lib.sh's serial_norm: the terminal's escapes and CRs out
        text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]|\x1b[()][A-Za-z0-9]|\x1b[c78DEHM=>]|\r", "", text)
        return disk, text, r.returncode

    def stats(self, disk, paths):
        """debugfs `stat` of every path, in order: [(ino, mode, atime seconds, mtime seconds)]."""
        cmds = disk.parent / "stat.cmds"
        cmds.write_text("".join(f"stat {p}\n" for p in paths))
        out = run(["debugfs", "-f", cmds, disk])
        got, cur = [], None
        for line in out.splitlines():
            m = re.match(r"^Inode: (\d+)\s+Type: \S+\s+Mode:\s+(\d+)", line)
            if m:
                cur = [int(m.group(1)), int(m.group(2), 8), None, None]
                got.append(cur)
                continue
            m = re.match(r"^\s*(atime|mtime): 0x([0-9a-f]+)", line)
            if m and cur is not None:
                k = 2 if m.group(1) == "atime" else 3
                if cur[k] is None:
                    cur[k] = int(m.group(2), 16)
        if len(got) != len(paths) or any(g[2] is None or g[3] is None for g in got):
            die(f"debugfs stat: {len(got)} answers for {len(paths)} paths")
        return got

    def scene(self, row, hold):
        line = "/bin/churn scene /mnt/tree /mnt/log/app.log 30" + (f" {hold}" if hold else "")
        disk, text, rc = self.boot(row, line)
        self.common(row, text, rc, "scene: end")
        lost = [(p, s[0]) for p, s, b in zip(self.paths + self.dirs, self.stats(disk, self.paths + self.dirs), self.before)
                if s[2] == b[2]]
        self.row(f"C3-{row}", not lost, (f"{len(lost)} of {len(self.paths) + len(self.dirs)} inodes kept the "
                 f"old access time: " + ", ".join(f"{p} (inode {i})" for p, i in lost[:6]) if lost else
                 f"every one of {len(self.paths)} files' and {len(self.dirs)} directories' access times moved"))
        m = re.search(r"^scene: appended (\d+) lines$", text, re.M)
        n = int(m.group(1)) if m else -1
        got = disk.parent / "app.log"
        process(["debugfs", "-R", f"dump /log/app.log {got}", disk], capture_output=True)
        want = "".join(f"line {k:08d}\n" for k in range(n)).encode() if n >= 0 else None
        have = got.read_bytes() if got.exists() else b""
        if want is not None and have == want:
            self.row(f"C4-{row}", True, f"/log/app.log holds the {n} lines appended, in order")
        else:
            lines = have.decode(errors="replace").splitlines()
            gaps = [k for k, l in enumerate(lines) if l != f"line {k:08d}"][:3]
            self.row(f"C4-{row}", False, f"/log/app.log has {len(have)} bytes, {len(lines)} lines, the probe "
                     f"appended {n}; first out of place at {gaps}")
        self.fsck(row, disk)

    def modes(self, row):
        disk, text, rc = self.boot(row, "/bin/churn modes /mnt/tree 600")
        self.common(row, text, rc, "modes: end")
        lost = [(p, s[0], s[1]) for p, s in zip(self.paths, self.stats(disk, self.paths)) if s[1] & 0o7777 != 0o600]
        self.row(f"C3-{row}", not lost, (f"{len(lost)} of {len(self.paths)} files kept another mode: " +
                 ", ".join(f"{p} (inode {i}, {m & 0o7777:04o})" for p, i, m in lost[:6]) if lost else
                 f"every one of {len(self.paths)} files is 0600"))
        self.fsck(row, disk)

    def copies(self, row):
        """The copy boot (ext2) or copy3 (ext3): COPY_N files by each of CALLS, each phase read back in the guest."""
        fs = "ext3" if row == "copy3" else "ext2"
        sfx = "3" if fs == "ext3" else ""
        line = f"/bin/churn copy /mnt/src.bin /mnt/out {','.join(CALLS)} {COPY_N} {COPY_DIRS} 0"
        disk, text, rc = self.boot(row, line, self.copy_disks[fs], fs)
        self.common(row, text, rc, "copy: end")
        for call in CALLS:
            self.guest(call + sfx, call, text)
            self.ondisk(call + sfx, disk, f"/out-{call}", 0)
        self.fsck(row, disk)

    def tar(self, row):
        """The tar boot: BusyBox's tar extracts src.tar, then the same read-back."""
        line = f"/bin/churn untar /bin/busybox /mnt/src.tar /mnt/out-tar {COPY_N} {COPY_DIRS} {TAR_BASE}"
        disk, text, rc = self.boot(row, line, self.copy_disks["ext2"], "ext2", [f"/bin/busybox={self.busybox}:755"])
        self.common(row, text, rc, "copy: end")
        self.guest("tar", "tar", text)
        self.ondisk("tar", disk, "/out-tar", TAR_BASE)
        self.fsck(row, disk)

    def build_wait(self):
        """C0-wait (pax#957's wait record): the 1 GiB ext2 disk holding /wr/dNNNN/f, WR_DIRS directories of one small
        file each, made by mke2fs -d, clean."""
        seed = self.out / "wait-seed"
        for d in range(WR_DIRS):
            q = seed / "wr" / f"d{d:04d}"
            q.mkdir(parents=True)
            (q / "f").write_bytes(f"wr d{d:04d}\n".encode())
        names = [Path(dp) / n for dp, dn, fn in os.walk(seed) for n in fn + dn]
        for name in names + [seed]:
            os.utime(name, (EPOCH, EPOCH))
        self.wait_disk = self.out / "wait-ext2.img"
        with self.wait_disk.open("wb") as f:
            f.truncate(WR_DISK)
        env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH), SOURCE_DATE_EPOCH=str(EPOCH))
        r = process(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-E", "root_owner=0:0", "-L",
                     "pax-wait", "-U", "5ca1ab1e-0000-4000-8000-000000000957", "-d", seed, self.wait_disk],
                    capture_output=True, text=True, env=env)
        if r.returncode:
            die("mke2fs (the wait disk):\n" + r.stdout + r.stderr)
        shutil.rmtree(seed)
        r = process(["e2fsck", "-fn", self.wait_disk], capture_output=True, text=True)
        ok = r.returncode == 0
        self.row("C0-wait", ok, f"/wr of {WR_DIRS} directories on an ext2 disk of {WR_DISK >> 30} GiB, " +
                 ("clean" if ok else "not clean: " + r.stdout[-400:]))
        if not ok:
            sys.exit(1)

    def waitrec(self, row):
        """pax#957's wait record: the wait kernel with the boot's hold, `churn waitrec`, the WAITREC rows."""
        words, mode, judged = WAIT_BOOTS[row]
        disk, text, rc = self.boot(row, f"/bin/churn waitrec {mode} /mnt/wr", self.wait_disk, "ext2", ahci=True,
                                   kernel=self.wait_kernels[self.tier], cmdline=words, smp=WR_SMP)
        self.common(row, text, rc, "waitrec: end", "sda")
        t = WAITREC.parse(text)
        t["text"] = text
        for name in judged:
            ok, why = WAITREC.judge(name, t)
            self.row(f"WAITREC-{name}-{row}", ok, why)
        self.fsck(row, disk)

    def klock(self, row):
        """pax#849: the klock boots: IO-UNDER-KLOCK over the writes, EXEC-HOLD-BLOCKS for each exec, and each phase's
        window (SYNC-, META-, FLUSHER-, RAW-UNDER-KLOCK). pax#957: taken again while a row that counts waits under the
        lock has had no sound window (none spent an off-lock budget, LATE_OUT), LATE_TAKES takes at most; every other
        row is judged each take."""
        fs, opts, bus, mib, rounds, execs, phases = KLOCK_BOOTS[row]
        raw = "raw" in phases
        line = f"/bin/churn klock /mnt/w.bin {mib} {rounds} /mnt/small /mnt/big {execs} {phases}" + (" /dev/sdb" if raw else "")
        self.judged, self.faulted = set(), set()
        self.klockwt_valid = False
        for take in range(1, LATE_TAKES + 1):
            self.take = take
            self.faulted = set()
            name = row if take == 1 else f"{row}-take{take}"
            disk, text, rc = self.boot(name, line, self.klock_disks[fs], fs, ahci=bus == "ahci", opts=opts,
                                       usb=bus == "usb", raw=raw)
            self.klock_take(row, text, rc, disk, phases, fs, opts, bus, mib, rounds, execs)
            if not self.faulted:
                break
        self.take = 1
        for name in sorted(self.faulted):
            say(f"HOST-UNSOUND {name} ({self.tier} {self.fw}) {LATE_TAKES} takes, each with an off-lock wait budget "
                f"spent in its window ({LATE_OUT}): the host decided every one, so the kernel is not judged")
            self.failed += 1
            self.unsound = getattr(self, "unsound", 0) + 1
        if row == "klockwt":
            self.klockwt_leg(self.tier, self.fw, self.klockwt_valid)

    def klockwt_leg(self, tier, fw, judged):
        if not hasattr(self, "klockwt_legs"):
            self.klockwt_legs = {}
        self.klockwt_legs[tier, fw] = judged
        say(f"{'JUDGED' if judged else 'NOT-JUDGED'} KLOCKWT ({tier} {fw}) {KLOCKWT_IO}")

    def klockwt_summary(self, tiers, firmwares, skipped=()):
        """Every selected write-through leg JUDGED or NOT-JUDGED; the legs of a firmware skipped on purpose (`skipped`:
        UEFI without OVMF, not required) are said as skipped and counted apart, neither judged nor not. A run that
        judged no leg at all (every selected leg skipped) FAILs KLOCKWT-LEGS: none judged is never green."""
        skipped_legs = {(tier, fw) for tier in tiers for fw in skipped}
        for tier, fw in sorted(skipped_legs):
            say(f"SKIP KLOCKWT ({tier} {fw}) {KLOCKWT_IO}: no OVMF firmware on this host, UEFI not required")
        planned = {(tier, fw) for tier in tiers for fw in firmwares} - skipped_legs
        got = getattr(self, "klockwt_legs", {})
        for tier, fw in sorted(planned - got.keys()):
            self.klockwt_leg(tier, fw, False)
        judged = sum(got.get(leg, False) for leg in planned)
        # Do not double-count failed/host-unsound rows that already made the suite red.
        if judged != len(planned) and not self.failed:
            self.failed += 1
        if not planned:
            self.row("KLOCKWT-LEGS", False, f"no selected write-through leg ran ({len(skipped_legs)} skipped): a run "
                     "that judged none is not green")
        note = f", {len(skipped_legs)} skipped" if skipped_legs else ""
        return f"; KLOCKWT judged {judged}/{len(planned)} legs{note}"

    def late_window(self, a, b):
        """pax#957: the klock-late differences from phase a to b ({name: n}), or None when either line is missing."""
        la, lb = self.late.get(a), self.late.get(b)
        if la is None or lb is None:
            return None
        return {k: lb.get(k, 0) - la.get(k, 0) for k in set(la) | set(lb)}

    def p2_attribution(self, a, b, delta, data_waits):
        """Validate both P2 site/role snapshots and their relation to measured waits."""
        keys = (LATE_OUT,) + LATE_SITES + P2_ROLES
        for phase in (a, b):
            if phase in self.late_ambiguous:
                return f"duplicate P2 attribution in {phase}"
            sample = self.late[phase]
            if any(k not in sample for k in keys):
                return f"missing P2 attribution in {phase}"
            if sum(sample[k] for k in LATE_SITES) != sample[LATE_OUT]:
                return f"budget sites do not add up to budget-out in {phase}"
            if sum(sample[k] for k in P2_ROLES) != sample["bo-end"]:
                return f"P2 roles do not add up to bo-end in {phase}"
        if any(delta[k] < 0 for k in keys):
            return "P2 attribution went backwards"
        if data_waits is None:
            return "no write-window data waits to compare with P2 attribution"
        if delta["bo-p2-data"] > data_waits:
            return "P2 data attribution exceeds observed data waits"
        return None

    def covered(self, name, ok, why, a, b, data_waits=None):
        """pax#957: a row that counts waits under the kernel lock, over the window from phase a to b. Judged when the
        window spent no off-lock wait budget (LATE_OUT); FAIL when its klock-late lines, or their LATE_OUT, are
        missing; else HOST-FAULT, said and left for the next take. A row judged on an earlier take is not judged
        again. The window's request latencies are reported either way."""
        if name in self.judged:
            return
        d = self.late_window(a, b)
        if d is None:
            self.judged.add(name)
            self.row(name, False, why + f"; no `klock-late: {a}` or `klock-late: {b}` line: no budget count to judge "
                     "it by")
            return
        if any(LATE_OUT not in self.late[p] for p in (a, b)):
            self.judged.add(name)
            self.row(name, False, why + f"; `klock-late: {a}` or `klock-late: {b}` has no {LATE_OUT} count: nothing to "
                     "judge it by")
            return
        missing = [k for k in LATE_SITES + LATE_OWED + (LATE_LAST,) if any(k not in self.late[p] for p in (a, b))]
        if missing:
            self.judged.add(name)
            self.row(name, False, why + f"; `klock-late: {a}` or `klock-late: {b}` has no {', '.join(missing)}: "
                     "nothing says where its budgets were spent")
            return
        top = max((ms for ms, k in LATE_BUCKETS.items() if d.get(k, 0) > 0), default=0)
        out = d[LATE_OUT]
        sites = {k: d[k] for k in LATE_SITES}
        if sum(sites.values()) != out:
            self.judged.add(name)
            self.row(name, False, why + f"; {out} off-lock budgets spent, but the sites count {sum(sites.values())} "
                     f"({', '.join(f'{k} {v}' for k, v in sites.items())}): a budget no site counted")
            return
        note = (f"; latency: {d.get('seen', 0)} requests timed, {d.get('late', 0)} seen late, the longest "
                + (f">= {top} ms" if top else "< 16 ms") + f", {d.get('under-us', 0)} us waited under the lock, "
                f"{out} off-lock budgets spent")
        if out:
            last = self.late[b][LATE_LAST]
            note += (" (" + ", ".join(f"{k[3:]} {v}" for k, v in sites.items() if v) + "; owed at the spends, in all: "
                     + ", ".join(f"{k[3:]} {d[k]}" for k in LATE_OWED)
                     + (f"; the last by call {last - 1}" if last else "; no call number recorded") + ")")
        wt = name == KLOCKWT_IO
        if wt:
            say(self.mixed_line(a, b, d))
            bad = self.p2_attribution(a, b, d, data_waits)
            if bad:
                self.judged.add(name)
                self.row(name, False, why + "; " + bad + note)
                return
            note += f"; P2 exhausted waits: {d['bo-p2-data']} with file data, {d['bo-p2-nondata']} without"
        if out == 0 or (wt and out == d["bo-p2-nondata"]):
            if wt:
                self.klockwt_valid = True
            self.judged.add(name)
            self.row(name, ok, why + note)
            return
        self.faulted.add(name)
        say(f"HOST-FAULT {name} ({self.tier} {self.fw}) take {self.take}: {out} off-lock wait budgets spent in its "
            f"window, waits under the lock the host's to decide; taken again" + note)

    def mixed_line(self, a, b, d):
        """pax#957: the write-through window's chain requests of mixed origins (LATE_MIXED), for the take's log."""
        head = f"KLOCKWT MIXED ({self.tier} {self.fw}) take {self.take}: "
        if any(k not in self.late[p] for k in LATE_MIXED for p in (a, b)):
            return head + f"no {', '.join(LATE_MIXED[:-1])} or {LATE_MIXED[-1]} count in the write window"
        return head + (f"{d['mixed-sent']} chain requests of mixed origins sent to the disk and {d['mixed-under']} "
                       f"awaited holding the kernel lock; {d['behind-data']} requests carrying a file's data awaited "
                       "behind a synchronous request of another origin and counted for it; in the write window")

    def klock_lines(self, text):
        """The probe's lines after each phase: io ({phase: the io line's 7 numbers}), under ({phase: the 8 origins});
        pax#957: self.late ({phase: the klock-late pairs, LATE_OUT among them}; the hold build adds two)."""
        io, under = {}, {}
        for m in re.finditer(r"^klock: (\S+) under-klock (\d+) under-klock-data (\d+) off-klock (\d+) "
                             r"exec-hold-max (\d+) exec-hold-last (\d+) exec-copy-last (\d+) disk0-reads (\d+)$", text, re.M):
            io[m.group(1)] = tuple(int(x) for x in m.groups()[1:])
        # pax#913: name-value pairs may follow the eight origins (the lends' counters); the origins are read alone
        for m in re.finditer(r"^klock-under: (\S+) " + " ".join(f"{u} (\\d+)" for u in UNDER) + r"(?: [a-z-]+ \d+)*$",
                             text, re.M):
            under[m.group(1)] = tuple(int(x) for x in m.groups()[1:])
        self.late, self.late_ambiguous = {}, set()
        for m in re.finditer(r"^klock-late: (\S+) ((?:[a-z0-9-]+ \d+)(?: [a-z0-9-]+ \d+)*)$", text, re.M):
            phase = m.group(1)
            pairs = m.group(2).split()
            keys = pairs[::2]
            if phase in self.late or len(set(keys)) != len(keys):
                self.late_ambiguous.add(phase)
            self.late[phase] = {k: int(v) for k, v in zip(keys, pairs[1::2])}
        return io, under

    def klock_take(self, row, text, rc, disk, phases, fs, opts, bus, mib, rounds, execs):
        """One take of a klock boot: its rows, the covered ones through `covered`."""
        self.common(row, text, rc, "klock: end", "sda")
        io, under = self.klock_lines(text)
        wrote = re.search(r"^klock: wrote (\d+) x (\d+) MiB in (\d+) ms$", text, re.M)
        # the fewest requests completed off the lock over the writes: KLOCK_OFF_MIN for 2 x 32 MiB, in proportion
        off_min = KLOCK_OFF_MIN * mib * rounds // (KLOCK_MIB * KLOCK_ROUNDS)
        if "start" not in io or "write" not in io or not wrote:
            self.covered(f"IO-UNDER-KLOCK-{row}", False, "no `klock: start`, `klock: write` or `klock: wrote` line from "
                         "the probe", "start", "write")
        else:
            du, dd, do = (io["write"][k] - io["start"][k] for k in range(3))
            ok = dd == 0 and do >= off_min
            self.covered(f"IO-UNDER-KLOCK-{row}", ok,
                         f"over {wrote.group(1)} x {wrote.group(2)} MiB in 64 KiB writes ({fs}, {opts}, {bus}, "
                         f"{wrote.group(3)} ms): {dd} requests carrying a file's data awaited holding the kernel lock "
                         f"(want 0), {do} completed off it (want >= {off_min}); {du} awaited under it in all"
                         + self.origins(under, "start", "write"), "start", "write", data_waits=dd)
        for name, a, b, what in KLOCK_WINDOWS:
            if name not in phases:
                continue
            rn = f"{name.upper()}-UNDER-KLOCK-{row}"
            if a not in io or b not in io or a not in under or b not in under:
                self.covered(rn, False, f"no `klock: {a}`, `klock: {b}` or their `klock-under:` lines from the probe",
                             a, b)
                continue
            du, do = io[b][0] - io[a][0], io[b][2] - io[a][2]
            dk = [under[b][k] - under[a][k] for k in range(len(UNDER))]
            mread = dk[UNDER.index("meta-read")]
            bad = du - mread
            extra = ""
            limit = "want 0"
            if rn in DEFERRED_WAITS:
                issue, origin = DEFERRED_WAITS[rn]
                deferred = dk[UNDER.index(origin)] + dk[UNDER.index("flush")]
                limit = f"{origin} and flush limit deferred to {issue}; {bad - deferred} other waits, want 0"
                ok = min(dk) >= 0 and bad == deferred and do >= 1
            else:
                ok = bad == 0 and do >= 1
            if name == "raw":
                rw = re.search(r"^klock: raw wrote (\d+) bytes, read them back, (\d+) pieces differ$", text, re.M)
                ok = ok and rw is not None and rw.group(2) == "0"
                extra = f"; {rw.group(2)} pieces read back differ (want 0)" if rw else "; no `klock: raw wrote` line"
            self.covered(rn, ok,
                         f"{what} ({fs}, {opts}, {bus}): {bad} requests awaited holding the kernel lock other than "
                         f"metadata reads ({limit}), {mread} metadata reads, {do} completed off it (want >= 1)" + extra
                         + self.origins(under, a, b), a, b)
        if "large" in phases:
            for op, at in LARGE_AT.items():
                name = f"LARGE-{op.upper()}-{row}"
                end = 19 if op == "pread" else at + LARGE_SIZE
                want = f"klock: large {op} count {LARGE_SIZE} offset {end} adler {self.large_checks[op]}"
                a, b = io.get(op + "0"), io.get(op)
                if not a or not b or text.splitlines().count(want) != 1:
                    self.covered(name, False, f"missing counters or {want!r}", op + "0", op)
                    continue
                data, off = b[1] - a[1], b[2] - a[2]
                self.covered(name, data == 0 and off >= 16,
                             f"{LARGE_SIZE} bytes and offset exact; data waits under lock {data} (want 0), "
                             f"requests off lock {off} (want >= 16)", op + "0", op)
        for e in range(1, execs + 1):
            st = re.search(rf"^klock: exec {e} status 0 in (\d+) ms$", text, re.M)
            sm = re.search(rf"^klock: small {e} status 0 in (\d+) ms$", text, re.M)
            got, small = io.get(f"exec{e}"), io.get(f"small{e}")
            ok = bool(st and sm and got and small)
            self.row(f"EXEC-HOLD-BLOCKS-{row}-{e}", ok and 1 <= got[4] <= KLOCK_HOLD,
                     f"exec {e} of /mnt/big: peak {got[4]} spans, want 1 to {KLOCK_HOLD}; boot peak {got[3]}"
                     if ok else "missing successful exec or counts")
            self.row(f"EXEC-HOLD-{row}-{e}", ok and 1 <= small[4] <= small[5] <= 2 and
                     1 <= got[4] <= got[5] <= 2 and small[5] == got[5],
                     f"exec {e}, spans across holds: {KLOCK_SMALL} bytes {small[5]}, {KLOCK_BIG} bytes {got[5]} "
                     "(want equal, 1 or 2)" if ok else "missing successful exec or counts")
        cold, warm = io.get("exec1"), io.get("exec2")
        self.row(f"EXEC-WARM-READS-{row}", bool(cold and warm and cold[6] == warm[6] and io.get("small2") and
                 cold[6] > io["small2"][6]), f"disk reads over second exec: {warm[6] - cold[6]} (want 0 after cold reads)"
                 if cold and warm else "missing exec counts")
        self.row(f"PAGECACHE-COHERENT-{row}", "klock: coherent fork cow truncate busy=1" in text,
                 "shared stores, private COW, truncate and exec refused with ETXTBSY while mapped for write")
        self.fsck(row, disk)

    def klockhold(self, row):
        """pax#957's witness: the hold kernel and `churn hold`; FLUSH-HOLD-klockhold over the writer's window."""
        fs, opts, bus, *_ = KLOCK_BOOTS[row]
        disk, text, rc = self.boot(row, f"/bin/churn hold /mnt/hold {HOLD_SECS}", self.klock_disks[fs], fs, ahci=True,
                                   opts=opts, kernel=self.hold_kernels[self.tier])
        self.common(row, text, rc, "hold: end", "sda")
        io, under = self.klock_lines(text)
        name = f"FLUSH-HOLD-{row}"
        d = self.late_window("hold0", "hold")
        wrote = re.search(r"^hold: wrote (\d+) MiB in (\d+) files in (\d+) ms$", text, re.M)
        if any(p not in io or p not in under for p in ("hold0", "hold")) or d is None or not wrote:
            self.row(name, False, "no `hold: wrote` line, or no `klock`, `klock-under` or `klock-late` line at hold0 "
                     "and hold from the probe")
        elif self.late["hold"].get("hold-ms") != HOLD_MS:
            said = self.late["hold"].get("hold-ms")
            states = "no hold" if said is None else f"each FLUSH held {said} ms"
            self.row(name, False, f"the hold kernel states {states}; the row is frozen at {HOLD_MS} ms: a kernel built "
                     "with another hold, or without flush-hold.py")
        else:
            du, do = io["hold"][0] - io["hold0"][0], io["hold"][2] - io["hold0"][2]
            dk = {u: under["hold"][k] - under["hold0"][k] for k, u in enumerate(UNDER)}
            bad = du - dk["meta-read"]
            m = {"flush": dk["flush"], "victim": d.get("victim", 0), "under-us": d.get("under-us", 0),
                 "held": d.get("held", 0)}
            why = (f"{wrote.group(1)} MiB in {wrote.group(2)} files over {wrote.group(3)} ms, each FLUSH held "
                   f"{self.late['hold']['hold-ms']} ms (the kernel's own; {fs}, {opts}, {bus}): {bad} requests awaited "
                   "holding the kernel lock other than metadata reads "
                   f"(want 0), {do} completed off it (want >= 1); {m['victim']} of the waits in victim's drain, "
                   f"{m['under-us']} us under the lock in all, {d.get(LATE_OUT, 0)} off-lock wait budgets spent; "
                   f"{m['held']} FLUSHes held (want >= 2)"
                   + self.origins(under, "hold0", "hold"))
            self.judged_row(name, bad == 0 and do >= 1, why, m)
        self.fsck(row, disk)

    def judged_row(self, name, ok, why, facts):
        """A row through tests/expected-red.py's judge: as written when not listed; a listed row XRED (not a failure)
        only when red exactly as predicted, else FAIL."""
        word, more = EXPECTED_RED.judge(NAME, name, ok, facts)
        if word == "XRED":
            leg = f"({self.tier} {self.fw}) " if self.tier else ""
            say(f"XRED {name} {leg}{why}; {more}")
            self.xred = getattr(self, "xred", 0) + 1
        else:
            self.row(name, word == "PASS", why + (f"; {more}" if more else ""))

    @staticmethod
    def origins(under, a, b):
        """pax#849: the io-under line's differences between phases a and b, each origin named."""
        if a not in under or b not in under:
            return "; no io-under lines"
        return "; by origin: " + ", ".join(f"{u} {under[b][k] - under[a][k]}" for k, u in enumerate(UNDER))

    def guest(self, name, call, text):
        """C6: the probe's own read-back of the phase, before any reboot."""
        m = re.search(rf"^copy: {call} (\d+) files, (\d+) damaged, (\d+) whole-zero, (\d+) leading-run, (\d+) other, "
                      rf"(\d+) ms$", text, re.M)
        if not m:
            self.row(f"C6-{name}", False, f"no `copy: {call} … files` line from the probe")
            return
        files, bad, whole, lead, other, ms = map(int, m.groups())
        named = re.findall(rf"^copy: {call} damaged (\S+) (\S+) zero=(\d+) x_mod4096=(\d+)$", text, re.M)
        if files == COPY_N and bad == 0:
            self.row(f"C6-{name}", True, f"the guest read back every one of {files} files as written ({ms} ms to write them)")
            return
        self.row(f"C6-{name}", False,
                 f"the guest read back {bad} of {files} files damaged ({whole} zero throughout, {lead} zero from offset 0 "
                 f"for whole 512-byte units, {other} otherwise; {ms} ms to write them): " +
                 ", ".join(f"{p} ({s}, {z} zero bytes, the source's block boundary {4096 - int(xm)} bytes in)"
                           for p, s, z, xm in named[:6]))

    def ondisk(self, name, disk, path, base):
        """C7: every file of the phase on the disk afterwards (debugfs rdump), as written."""
        dump = disk.parent / f"dump-{name}"
        dump.mkdir()
        run(["debugfs", "-R", f"rdump {path} {dump}", disk])
        root = dump / path.lstrip("/")
        lay, _end = layout(base)
        bad = []
        for n, size, x in lay:
            p = root / copy_name(n)
            have = p.read_bytes() if p.is_file() else None
            want = src_bytes(x, x + size)
            if have != want:
                bad.append((copy_name(n), shape(have, want, x)))
        shutil.rmtree(dump, ignore_errors=True)
        if not bad:
            self.row(f"C7-{name}", True, f"every one of {COPY_N} files on the disk is as written (debugfs rdump {path})")
            return
        kinds = collections.Counter(s.split()[0] for _p, s in bad)
        self.row(f"C7-{name}", False,
                 f"{len(bad)} of {COPY_N} files on the disk differ from what was written: {kinds['whole']} zero throughout, "
                 f"{kinds['lead-boundary']} zero from offset 0 to the source's 4 KiB block boundary, "
                 f"{kinds['lead-elsewhere']} zero from offset 0 elsewhere, "
                 f"{len(bad) - kinds['whole'] - kinds['lead-boundary'] - kinds['lead-elsewhere']} otherwise: " +
                 ", ".join(f"{p} ({s})" for p, s in bad[:6]))

    def fetch(self, row):
        """FETCH-PREAD, or FETCH-READ for `fetchread`: two boots on the main disk, N reads and none; the books' hits
        apart over N."""
        texts = {}
        for name, n in ((f"{row}0", 0), (row, FETCH_N)):
            disk, text, rc = self.boot(name, f"/bin/churn {row} {FETCH_FILE} {n}")
            self.common(name, text, rc, "fetch: end")
            self.fsck(name, disk)
            texts[n] = text
        ok, why = fetch_judge(texts[0], texts[FETCH_N])
        self.row({"fetch": "FETCH-PREAD", "fetchread": "FETCH-READ"}[row], ok, why)

    def readcoh(self, row):
        """PREAD-SIZE-COHERENT and PREAD-RELATIME: one boot on the main disk, `churn readcoh`."""
        disk, text, rc = self.boot(row, f"/bin/churn readcoh {READCOH_DIR}")
        self.common(row, text, rc, "readcoh: end")
        self.fsck(row, disk)
        (sok, swhy), (aok, awhy) = readcoh_judge(text)
        self.row("PREAD-SIZE-COHERENT", sok, swhy)
        self.row("PREAD-RELATIME", aok, awhy)

    def readro(self, row):
        """PREAD-RO-LOCKFREE and PREAD-RO-REMOUNT: one boot on the main disk, `churn readro`."""
        disk, text, rc = self.boot(row, "/bin/churn readro /mnt")
        self.common(row, text, rc, "readro: end")
        self.fsck(row, disk)
        (fok, fwhy), (rok, rwhy) = readro_judge(text)
        self.row("PREAD-RO-LOCKFREE", fok, fwhy)
        self.row("PREAD-RO-REMOUNT", rok, rwhy)

    def fetchfault(self, row):
        """FETCH-EIO: one boot of the fetch-fault build, FETCH_FILE's inode failed part-way through its second read."""
        ino = self.before[self.paths.index(FETCH_FILE[len("/mnt"):])][0]
        disk, text, rc = self.boot(row, f"/bin/churn fetchfault {FETCH_FILE}", kernel=self.ff_kernels[self.tier],
                                   cmdline=f"pax.ffino={ino}")
        ok, why, blk = fetchfault_judge(text, ino)
        self.common(row, text, rc, "fetchfault: end", fault=blk)
        self.fsck(row, disk)
        self.row("FETCH-EIO", ok, why)

    def fetchstat(self, row):
        """FETCH-FSTAT, FETCH-STATX and STAT-SAME: three boots on the main disk; the books' hits apart over the calls,
        and the first answers against debugfs's reading of the disk after the halt."""
        texts, seen = {}, ""
        for name, nf, nx in ((f"{row}0", 0, 0), (f"{row}f", FETCHSTAT_N, 0), (f"{row}x", 0, FETCHSTAT_N)):
            disk, text, rc = self.boot(name, f"/bin/churn fetchstat {FETCHSTAT_FILE} {nf} {nx}")
            self.common(name, text, rc, "fetchstat: end")
            if nf == 0 and nx == 0:
                seen = self.debugfs_stat(disk, FETCHSTAT_FILE[len("/mnt"):])
            self.fsck(name, disk)
            texts[(nf, nx)] = text
        base = texts[(0, 0)]
        for name, key, which in (("FETCH-FSTAT", (FETCHSTAT_N, 0), "fstat"), ("FETCH-STATX", (0, FETCHSTAT_N), "statx")):
            ok, why = fetchstat_judge(base, texts[key], which)
            self.row(name, ok, why)
        ok, why = stat_same_judge(base, seen)
        self.row("STAT-SAME", ok, why)

    def debugfs_stat(self, disk, path):
        """debugfs `stat` of `path` on `disk`: its text."""
        r = process(["debugfs", "-R", f"stat {path}", disk], capture_output=True, text=True)
        (disk.parent / "debugfs-stat.txt").write_text(r.stdout + r.stderr)
        return r.stdout

    def common(self, row, text, rc, end, dev="vda", fault=None):
        """C1 and C2; with `fault` (a block number, or -1 when none was said) C2 holds only for the one line ext2 says
        for that block's failed read (FETCH-EIO's boot)."""
        why = []
        if not re.search(rf"^{re.escape(end)}$", text, re.M):
            why.append(f"no '{end}'")
        if not re.search(r"^PAX: init /bin/churn ended with status 0; nothing left to run$", text, re.M):
            why.append("init did not end with status 0")
        if rc != 0:
            why.append(f"not halted (qemu-halt {rc})")
        if re.search(r"^PANIC ", text, re.M):
            why.append("PANIC")
        books = re.search(rf"^block: {dev}: .*$", text, re.M)
        self.row(f"C1-{row}", not why, ("; ".join(why) if why else "the probe ended, init 0, halted") +
                 (f"; {books.group(0)}" if books else ""))
        faults = re.findall(rf"^ext2: {dev}: [a-z].*$", text, re.M)
        early = re.findall(r"^block: the cache is full of metadata.*$", text, re.M)
        if fault is not None:
            want = (f"ext2: {dev}: an I/O error reading block {fault} (said once; the books count every one)"
                    if fault >= 0 else "no block said failed")
            self.row(f"C2-{row}", fault >= 0 and faults == [want],
                     f"ext2's fault lines {faults[:4]} (want only: {want})" + (f" (and: {early[0]})" if early else ""))
            return
        self.row(f"C2-{row}", not faults, (" | ".join(faults[:4]) if faults else "no ext2 fault line") +
                 (f" (and: {early[0]})" if early else ""))

    def fsck(self, row, disk):
        r = process(["e2fsck", "-fn", disk], capture_output=True, text=True)
        (disk.parent / "e2fsck.txt").write_text(r.stdout + r.stderr)
        body = [l for l in r.stdout.splitlines() if not l.startswith(("e2fsck ", "Pass "))]
        self.row(f"C5-{row}", r.returncode == 0, f"e2fsck -fn " + ("clean" if r.returncode == 0 else
                 f"exit {r.returncode}: " + " | ".join(body[:8])))
        disk.unlink()


def fetch_judge(text0, text1):
    """FETCH-PREAD or FETCH-READ from the two boots' serial texts: (held, why)."""
    hits, why = [], []
    for n, text in ((0, text0), (FETCH_N, text1)):
        m = re.search(r"^block: vda: .*; cache \d+ buffers, (\d+) hits, ", text, re.M)
        r = re.search(r"^fetch: (\d+) reads of (\d+) bytes, (\d+) different in \d+ ms$", text, re.M)
        if not m:
            why.append(f"no books line with hits in the {n}-read boot")
        if not r or int(r.group(1)) != n or int(r.group(3)) != 0:
            why.append(f"the {n}-read boot's probe: {r.group(0) if r else 'no fetch line'} (want {n} reads, 0 different)")
        hits.append(int(m.group(1)) if m else None)
    if why:
        return False, "; ".join(why)
    per = (hits[1] - hits[0]) / FETCH_N
    ok = FETCH_BAND[0] <= per <= FETCH_BAND[1]
    return ok, (f"{per:.2f} buffer-cache lookups a read of a resident page ({hits[1] - hits[0]} hits over {FETCH_N} "
                f"reads; {hits[0]} and {hits[1]} in the two boots), want {FETCH_BAND[0]} to {FETCH_BAND[1]}: no inode "
                f"fetched, the size and relatime's answer from the tree node")


FS_COUNT = re.compile(r"^fetchstat: fstat (\d+) calls, (\d+) different in \d+ ms; statx (\d+) calls, (\d+) different in "
                      r"\d+ ms$", re.M)
FS_FIELDS = re.compile(r"^fetchstat: (fstat|statx) ino (\d+) mode ([0-7]+) nlink (\d+) uid (\d+) gid (\d+) size (-?\d+) "
                       r"blocks (-?\d+) atime (-?\d+)\.(\d{9}) mtime (-?\d+)\.(\d{9}) ctime (-?\d+)\.(\d{9})"
                       r"(?: btime (-?\d+)\.(\d{9}))?$", re.M)


def fetchstat_judge(text0, text1, which):
    """FETCH-FSTAT (`which` fstat) or FETCH-STATX (statx) from the 0-call boot's and the counting boot's serial texts:
    (held, why)."""
    hits, why = [], []
    for want, text in ((0, text0), (FETCHSTAT_N, text1)):
        m = re.search(r"^block: vda: .*; cache \d+ buffers, (\d+) hits, ", text, re.M)
        c = FS_COUNT.search(text)
        n, d = ((int(c.group(1)), int(c.group(2))) if which == "fstat" else (int(c.group(3)), int(c.group(4)))) if c \
            else (None, None)
        if not m:
            why.append(f"no books line with hits in the {want}-call boot")
        if n != want or d != 0:
            why.append(f"the {want}-call boot's probe: {c.group(0) if c else 'no fetchstat line'} (want {want} {which} "
                       f"calls, 0 different)")
        hits.append(int(m.group(1)) if m else None)
    if why:
        return False, "; ".join(why)
    per = (hits[1] - hits[0]) / FETCHSTAT_N
    ok = FETCHSTAT_BAND[0] <= per <= FETCHSTAT_BAND[1]
    return ok, (f"{per:.2f} buffer-cache lookups an {which} ({hits[1] - hits[0]} hits over {FETCHSTAT_N} calls; "
                f"{hits[0]} and {hits[1]} in the two boots), want {FETCHSTAT_BAND[0]} to {FETCHSTAT_BAND[1]}: the inode "
                f"fetched once for every field")


def debugfs_fields(text):
    """debugfs `stat`'s fields: {ino, mode, nlink, uid, gid, size, blocks, atime, mtime, ctime, crtime} (times as
    (seconds, nanoseconds)), or None when a field is missing."""
    f = {}
    m = re.search(r"^Inode: (\d+)\s+Type: (\S+)\s+Mode:\s+([0-7]+)", text, re.M)
    types = {"regular": 0o100000, "directory": 0o040000, "symlink": 0o120000}
    if m and m.group(2) in types:
        f["ino"], f["mode"] = int(m.group(1)), types[m.group(2)] | int(m.group(3), 8)
    m = re.search(r"^User:\s+(\d+)\s+Group:\s+(\d+).*?\bSize: (\d+)\s*$", text, re.M)
    if m:
        f["uid"], f["gid"], f["size"] = int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.search(r"^Links: (\d+)\s+Blockcount: (\d+)", text, re.M)
    if m:
        f["nlink"], f["blocks"] = int(m.group(1)), int(m.group(2))
    for name, lo, ex in re.findall(r"^\s*(ctime|atime|mtime|crtime): 0x([0-9a-f]+)(?::([0-9a-f]+))?", text, re.M):
        lo, ex = int(lo, 16), int(ex, 16) if ex else 0
        f[name] = ((lo - (1 << 32) if lo >= 1 << 31 else lo) + ((ex & 3) << 32), ex >> 2)
    need = ("ino", "mode", "uid", "gid", "size", "nlink", "blocks", "atime", "mtime", "ctime", "crtime")
    return f if all(k in f for k in need) else None


def stat_same_judge(text, debugfs_text):
    """STAT-SAME from the 0-call boot's serial text and debugfs's `stat` of the file after its halt: (held, why)."""
    disk = debugfs_fields(debugfs_text)
    seen = {g.group(1): g for g in FS_FIELDS.finditer(text)}
    if disk is None:
        return False, "debugfs's stat of the file lacks a field: " + " | ".join(debugfs_text.splitlines()[:4])
    if set(seen) != {"fstat", "statx"} or seen["statx"].group(15) is None:
        return False, f"the probe's field lines: {sorted(seen)} (want fstat and statx, statx with btime)"
    bad = []
    for call, g in sorted(seen.items()):
        got = {"ino": int(g.group(2)), "mode": int(g.group(3), 8), "nlink": int(g.group(4)), "uid": int(g.group(5)),
               "gid": int(g.group(6)), "size": int(g.group(7)), "blocks": int(g.group(8)),
               "atime": (int(g.group(9)), int(g.group(10))), "mtime": (int(g.group(11)), int(g.group(12))),
               "ctime": (int(g.group(13)), int(g.group(14)))}
        if call == "statx":
            got["crtime"] = (int(g.group(15)), int(g.group(16)))
        for k, v in got.items():
            if v != disk[k]:
                bad.append(f"{call} {k} {v}, the disk's {disk[k]}")
    if (disk["atime"], disk["mtime"]) != FETCHSTAT_TIMES:
        bad.append(f"the disk's access and modification times {disk['atime']} {disk['mtime']}, not the two set "
                   f"{FETCHSTAT_TIMES}")
    if bad:
        return False, "; ".join(bad[:6])
    return True, (f"fstat's and statx's fields equal the disk's (inode {disk['ino']}, size {disk['size']}, blocks "
                  f"{disk['blocks']}, the four times to the nanosecond, the two set times as set)")
def readcoh_judge(text):
    """PREAD-SIZE-COHERENT and PREAD-RELATIME from the readcoh boot's serial text: ((held, why), (held, why))."""
    ended = re.search(r"^readcoh: end$", text, re.M) is not None
    size_why, atime_why = [], []
    for leg, want in READCOH_SIZE:
        m = re.findall(rf"^readcoh: size {re.escape(leg)} got (-?\d+) ok (\d)$", text, re.M)
        if len(m) != 1:
            size_why.append(f"{leg}: {len(m)} lines, want 1")
        elif int(m[0][0]) != want or m[0][1] != "1":
            size_why.append(f"{leg}: got {m[0][0]} ok {m[0][1]}, want {want} ok 1")
    for leg, want in READCOH_ATIME:
        m = re.findall(rf"^readcoh: atime {re.escape(leg)} moved (-?\d+)$", text, re.M)
        if len(m) != 1:
            atime_why.append(f"{leg}: {len(m)} lines, want 1")
        elif int(m[0]) != want:
            atime_why.append(f"{leg}: moved {m[0]}, want {want}")
    if not ended:
        size_why.append("no 'readcoh: end'")
        atime_why.append("no 'readcoh: end'")
    size = (not size_why, "; ".join(size_why) if size_why else
            "every size leg as the file is (" + ", ".join(f"{leg} {want}" for leg, want in READCOH_SIZE) + ")")
    atime = (not atime_why, "; ".join(atime_why) if atime_why else
             "the access time moved only by relatime's rule (" +
             ", ".join(f"{leg} {want}" for leg, want in READCOH_ATIME) + ")")
    return size, atime


def readro_judge(text):
    """PREAD-RO-LOCKFREE and PREAD-RO-REMOUNT from the readro boot's serial text: ((held, why), (held, why))."""
    fast, back, said = [], [], []
    for name in ("due", "ahead"):
        m = re.findall(rf"^readro: {name} answered (-?\d+) of (\d+) moved (-?\d+)$", text, re.M)
        if len(m) != 1:
            fast.append(f"{name}: {len(m)} lines, want 1")
            continue
        got, n, moved = map(int, m[0])
        said.append(f"{name} {got}")
        if n != READRO_N or not READRO_MIN <= got <= n:
            fast.append(f"{name}: {got} of {n} answered before the lock, want {READRO_MIN} to {READRO_N}")
        if moved != 0:
            fast.append(f"{name}: the access time moved {moved} on a read-only volume")
    for leg, want in READRO_REMOUNT:
        m = re.findall(rf"^readro: remount {leg} moved (-?\d+)$", text, re.M)
        if len(m) != 1:
            back.append(f"{leg}: {len(m)} lines, want 1")
        elif int(m[0]) != want:
            back.append(f"{leg}: moved {m[0]}, want {want}")
    if re.search(r"^readro: end$", text, re.M) is None:
        fast.append("no 'readro: end'")
        back.append("no 'readro: end'")
    return ((not fast, "; ".join(fast) or f"of {READRO_N} small reads of each file on a read-only volume, answered "
             f"before the kernel lock: {', '.join(said)}; no access time moved"),
            (not back, "; ".join(back) or "after a remount read-write the access time moved only when due (" +
             ", ".join(f"{leg} {want}" for leg, want in READRO_REMOUNT) + ")"))


def fetchfault_judge(text, ino):
    """FETCH-EIO from the fetch-fault boot's serial text and the file's inode: (held, why, the block the build said it
    failed, or -1 when it said none)."""
    said = re.findall(r"^fetchfault: inode (\d+) block (\d+) (.*)$", text, re.M)
    probe = re.search(r"^fetchfault: first (-?\d+), second (-?\d+) errno (\d+) same (\d+), third (-?\d+) errno (\d+)$",
                      text, re.M)
    blk = int(said[0][1]) if len(said) == 1 else -1
    why = []
    if len(said) != 1:
        why.append(f"the build said {len(said)} failed blocks, want 1" + (f": {said[:2]}" if said else
                   " (no `fetchfault: inode` line: a kernel without the build, or no read reached its copy resident)"))
    elif int(said[0][0]) != ino or said[0][2] != "fails from now (its buffer given back clean)":
        why.append(f"the build said inode {said[0][0]} block {said[0][1]} {said[0][2]!r}, want inode {ino}'s block "
                   f"'fails from now (its buffer given back clean)'")
    if not probe:
        why.append("no `fetchfault: first` line")
        return False, "; ".join(why), blk
    first, second, e2, same, third, e3 = (int(g) for g in probe.groups())
    if first <= 0:
        why.append(f"the first read answered {first}")
    if second != first or e2 != 0 or same != 1:
        why.append(f"the second read answered {second} errno {e2} same {same}, want the first's {first} bytes: its "
                   f"size was checked in the same hold of the kernel lock, and a fetch of the inode failing after that "
                   f"check is not the read's answer")
    if third != -1 or e3 != 5:
        why.append(f"the third read answered {third} errno {e3}, want -1 errno 5 (EIO): the next call that needs the "
                   f"inode finds its block failing, not a lost error")
    if why:
        return False, "; ".join(why), blk
    return True, (f"inode {ino}'s block {blk} failed after the second read's size check: that read answered the "
                  f"first's {first} bytes, the third -1 EIO"), blk


def main():
    p = argparse.ArgumentParser(prog=NAME)
    p.add_argument("--kernel")
    p.add_argument("--hold-kernel")  # pax#957: the witness's hold kernel, built elsewhere (one tier)
    p.add_argument("--rows", default=",".join(DEFAULT_ROWS))
    p.add_argument("--firmware", default="both", choices=("bios", "uefi", "both"))
    p.add_argument("--tier", default="both", choices=("native", "release", "both"))
    a = p.parse_args()
    rows = a.rows.split(",")
    if any(r not in ROWS for r in rows):
        die(f"--rows takes {','.join(ROWS)}")
    a.tiers = ["native", "release"] if a.tier == "both" else [a.tier]
    legs = ["bios", "uefi"] if a.firmware == "both" else [a.firmware]
    if a.kernel and len(a.tiers) != 1:
        die("--kernel names one tier's kernel: give --tier too")
    if a.hold_kernel and len(a.tiers) != 1:
        die("--hold-kernel names one tier's hold kernel: give --tier too")
    s = Suite(a, rows)
    s.build()
    if any(r in COPY_ROWS for r in rows):
        s.build_copy()
    if any(r in KLOCK_ROWS for r in rows):
        s.build_klock()
    if any(r in WAIT_ROWS for r in rows):
        s.build_wait()
    if any(r in IOCOUNT_ROWS for r in rows):
        s.build_iocount()
    if any(r in rows for r in ("gives", "letgo", "cover")):
        s.build_gives()
    skipped = []  # firmwares skipped on purpose: their write-through legs are counted as skipped, not unjudged
    for fw in legs:
        if fw == "uefi" and not ovmf():
            if os.environ.get("PAX_REQUIRE_UEFI") == "1":
                s.row("C0-uefi", False, "no OVMF firmware and PAX_REQUIRE_UEFI=1")
            else:
                say("SKIP uefi: no OVMF firmware found on this host (set PAX_OVMF_CODE)")
                skipped.append(fw)
            continue
        for tier in a.tiers:
            s.tier, s.fw = tier, fw
            for r in rows:
                if r == "modes":
                    s.modes(r)
                elif r in ("copy", "copy3"):
                    s.copies(r)
                elif r == "tar":
                    s.tar(r)
                elif r == "klockhold":
                    if tier == test_tier(a.tiers):
                        s.klockhold(r)
                    else:
                        say(f"SKIP {r} ({tier} {fw}): the witness runs on the {test_tier(a.tiers)} tier only (its "
                            "kernel is a test build)")
                elif r in WAIT_ROWS:
                    if tier == test_tier(a.tiers):
                        s.waitrec(r)
                    else:
                        say(f"SKIP {r} ({tier} {fw}): the wait rows run on the {test_tier(a.tiers)} tier only (their "
                            "kernel is a test build)")
                elif r in KLOCK_ROWS:
                    s.klock(r)
                elif r in ("fetch", "fetchread"):
                    s.fetch(r)
                elif r == "fetchstat":
                    s.fetchstat(r)
                elif r == "readcoh":
                    s.readcoh(r)
                elif r == "readro":
                    s.readro(r)
                elif r == "fetchfault":
                    if tier == test_tier(a.tiers):
                        s.fetchfault(r)
                    else:
                        say(f"SKIP {r} ({tier} {fw}): FETCH-EIO runs on the {test_tier(a.tiers)} tier only (its "
                            "kernel is a test build)")
                elif r in IOCOUNT_ROWS:
                    s.iocount(r)
                elif r in ("gives", "letgo", "cover"):
                    if tier == test_tier(a.tiers) and fw == legs[0]:
                        getattr(s, r)(r)
                    else:
                        say(f"SKIP {r} ({tier} {fw}): what the cache gives back is asked on one leg only "
                            f"({test_tier(a.tiers)} {legs[0]})")
                else:
                    s.scene(r, 48 if r == "pressure" else 0)
    coverage = s.klockwt_summary(a.tiers, legs, skipped) if "klockwt" in rows else ""
    unsound, xred = getattr(s, "unsound", 0), getattr(s, "xred", 0)
    say(("PASS" if s.failed == 0 else f"FAIL ({s.failed} rows" + (f"; {unsound} HOST-UNSOUND" if unsound else "") + ")")
        + f": {', '.join(rows)} on {', '.join(a.tiers)} x {', '.join(legs)}"
        + coverage + (f"; {xred} expected-red rows red as predicted (tests/expected-red.py)" if xred else ""))
    return 1 if s.failed else 0


if __name__ == "__main__":
    sys.exit(main())
