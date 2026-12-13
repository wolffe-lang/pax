# The file system off the kernel lock, step 1: the fs word (written before the first boot)

Base: trunk `f3b32d90`. This is the first of four steps that let the commonest file calls run without the kernel
lock. In step 1 nothing leaves the lock: the kernel gains one lock word, `fs`, and takes it around every change to
the state a later step's lock-free path (the door) will read. Every call still runs under the kernel lock, so nothing a
call does changes. Nothing here is a timing claim.

## What the door serves, and what an installed system gains
The door serves files of the memory tree only. That is the file system the build measurement runs on (its jobs work
in the initramfs), and the file system of a live or test image. An installed PAX keeps its root on an ext2, ext3 or
ext4 volume; every call on a file of that volume falls back to the locked path, as it does today.

What an installed PAX on an ext2 or ext4 root gains from steps 1 to 4:
- **Nothing** for files on the root volume, which is where an installed system keeps its programs, its home
  directories and its source trees. A build in a home directory takes the locked path for every file call, as now.
- **Files under a `tmpfs` line** (kernel/fstab mounts a memory directory over `/tmp` when the fstab asks, mode 1777):
  those are memory-tree inodes, and the door serves them.
- **Second-order only:** every call the door takes off the lock is one fewer holder for the calls that stay. On an
  installed system with nothing in memory directories, that is none.
- **A small cost everywhere from step 1:** a file call that changes the memory tree or an open file takes and gives
  fs inside the kernel lock (two uncontended atomic operations). Predicted within noise; not timed.

Taking the volume read path off the lock is a later step with its own design (the block cache, the journal's newest
copies, the volume inode records' eviction); none of it is begun here.

## The state under fs
notes/fs-census.tsv names 31 items: the descriptor words (F1), the working directory (F2), the open-file records'
words (F3-F6), the inode table's address (T2), and the memory tree's inode words a read, a `stat`, a directory listing
or a close needs (T5-T7). Two guards:
- `fsw` (29 items): every **write** inside an fs hold; a read may be made under the kernel lock alone. A step whose
  door writes one of these moves it to `fs`.
- `fs` (2 items: an open file's position, an inode's access time, which step 2's door writes): every touch held.

The rest of the file system (the volumes, the block cache, the journal, a volume's books) stays under the kernel
lock alone. FS-CENSUS's clause (e) checks the guards statically: an `fs` item touched, or an `fsw` item written, only
between `fsword.lock` and `fsword.unlock`, or in a function that runs only inside such a hold.

**Where the holds are.** At the change, not at the call: kernel/tree's units that change a memory-tree inode take the
word around their bodies (a wrapper: `NAME` takes, calls `NAME_fs`, gives), and kernel/files' accessors of a
descriptor or an open-file record take it around their writes. A unit that may run on a volume's inode takes it only
on the memory tree (`fsword.lock_if(!tree.on_volume(i))`), so no volume I/O ever runs under fs.

## The order
Outermost first: **the kernel lock → the network words 10-15 → a space's mm word 16 → fs 17 → shoot 18 → console 20
→ heap 21 → frames 22.** Shoot was 17 (notes/smp-mm-lock.md); it moves to 18.

fs sits before shoot because a copy to user memory made under fs can break a copy-on-write page that another
processor may cache, and that takes shoot (`uaccess.writable` → `vm.fault` → `vm.unshare` → `paging.unmap` →
`tlb.request`). Nothing holding shoot takes fs: a requester holds it only around its mailbox writes and its wait.

An fs holder takes no mm word it does not already hold, no network word, and never waits for the kernel lock. A copy
from user memory under fs (kernel/tree's `write` on the memory tree reads the caller's buffer) nests in the mm word
the system call took at its entry.

**A processor spinning for fs answers shootdowns**, so a holder of fs that waits for acknowledgements is answered by
every spinner:
- `fsword.lock` takes the word through `tlb.lock` (kernel/tlb lines 255-273), whose wait calls `tlb.answer()` every
  turn (line 270), as the mm words' wait does;
- the kernel lock's spin answers (kernel/klock line 188);
- a requester's own wait for acknowledgements answers its mailbox too (kernel/tlb line 445).

The test build's rank checker (notes/smp-lock-ranks.md, `pax.smpdebug`) has a row for fs at 17 and checks the order
at every take. Every boot of the test build in tests/mpx6-smp checks it; so do the six file-system suites' test-build
boots (below), so the order is exercised on the volume paths and not only on the memory tree.

## Where one call makes several changes: the split holds
A call that changes several things makes each change in its own hold, so a later door may read between them. Each
split keeps an invariant a reader can rely on. Each is owed a race row in the step whose door first reads across it.
- **close** (kernel/files `close`, then `of_drop`): the descriptor is cleared (`install`'s hold), then the record's
  count dropped and, on the last drop, every word of the record read and the record freed (`of_drop`'s one hold),
  then the inode released (`tree.release`'s hold). Invariant: counts only over-count. A record's count is at least
  the descriptors naming it, an inode's count at least the records, maps and working directories naming it; no
  descriptor names a free record and no record a free inode. **Race row owed by step 3** (the door's close).
- **open** (kernel/files `open_new`): `of_new` finds a free record and makes it whole in one hold; after its give the
  kind's own opening (a pipe's ends) and the inode's hold (`tree.hold`); then `install` publishes the descriptor in
  its own hold. Invariant: a record is whole, and its inode held, before any descriptor names it; until then only the
  kernel lock's holder knows it. Read in the code as cut. **Race row owed by step 4** (the door's open).
- **rename and unlink, then the open records** (kernel/files `renameat`: `tree.rename` in one hold, then
  `mark_gone` for a replaced file and `moved` for the moved one, each its own hold; `unlinkat` and `rmdir`: the tree
  change, then `mark_gone`). Invariant: the tree changes in one hold, so a lookup sees the old names or the new; for
  the instant between, an open record may still name its old directory (held, so still alive) and a replaced file's
  records do not yet read as gone. A close in that instant releases the old directory and frees the record, and the
  later update finds no record to change. Read in the code as cut. **Race row owed by step 3**, whose close reads a
  record's directory and gone-name words.

## The volume list
`fsword.lock_if` holds only on the memory tree, and some functions run only on a volume's records (they make, mount
or drop a volume inode's record). Their touches of the tree's inode words are a volume inode's, which no hold
covers. FS-CENSUS keeps them on a list, its `volume` kind: a function on it has its touches kept out of clause (e),
and the calls it makes count as made inside a hold. Each entry carries its own one-line reason in
tests/mpx6-smp.d/fs-census.py.

**Why it is sound:** no door serves a volume's inode (the door falls back on `tree.on_volume` before it reads an
inode's record), so a volume inode's state stays under the kernel lock alone, as the volume's other state does.

**Checked at run time:** the census cannot read a reason. So each listed function, at the point where it starts on
its inode, calls `fsword.volume_entry(NAME, mem)`, with `mem` whether that inode is the memory tree's. In the test
build, a listed function entered on a memory-tree inode without fs held prints
`testwords: VOLUME-LIST NAME entered on a memory-tree inode outside the fs hold` and the kernel panics; the shipped
kernel does nothing there. Red first by a plant that calls one that way (`fsvolume` below).

## Owed by step 2: the position updates
A read, readv, write, writev, lseek, getdents, sendfile or copy_file_range on a regular file or a directory reads an
open file's position, copies, and writes the position back. In step 1 the position is read in one hold and written
in another, and the copy between runs under the kernel lock alone. Under the kernel lock nothing can come between, so
step 1 changes nothing here. **Step 1 alone does not make those updates atomic against a reader off the lock; no such
reader exists until step 2.** Step 2, with the door, holds fs across position, copy and position for those calls on
a memory-tree file or directory (each such caller holding its own mm word at entry, so the copy nests), and brings the
row that must be red first there: two processes after a fork read one open file through one description, one by the
door and one by the locked path, a few bytes a call to the end; every byte of the file is read exactly once between
them. Red at step 2's door before these holds, green after.

## Checks
- **FS-CENSUS (e)** (tests/mpx6-smp): the guards above, the volume and `K_SYN` lists with their reasons; its
  selftest's fixtures each seen red first.
- **LOCK-RANK-CLEAN** in every test-build boot of tests/mpx6-smp (`lock-ranks checked`, no `LOCK-RANK` line).
- **The file-system suites' test tier:** tests/mpx6-ext2, mpx6-ext2-cache, mpx6-journal, mpx6-root, mpx6-nodes and
  mpx6-staged take `--tier test`, which builds kmain_console with `tools/build-kernel --test-words --ranks` (the test
  build, its rank checker armed with no command-line word) and runs the suite's rows on it. With
  `PAX_SERIAL_KEEP=DIR`, tools/qemu-run (and the staged suite's own boots) keep a copy of each boot's serial log in
  DIR, and `tools/rank-logs DIR` reads every one: each test-build boot must print `testwords: pax.smpdebug (a test
  kernel): lock-ranks checked` and no `testwords: LOCK-RANK` or `testwords: VOLUME-LIST` line. Red first: a boot of
  a test build without `--ranks` lacks the line and fails.
- **Plants**, one commit each on the step's head: `fsbare` (one take removed: FS-CENSUS (e) red); `fsorder` (a word
  ranked before fs taken inside an fs hold: LOCK-RANK red in a test boot); `fsvolume` (a listed function's
  memory-only hold inverted, so it runs on a memory-tree inode outside the hold: the census stays green and the test
  build's VOLUME-LIST check panics).

## Step 2: a read-side entrance before the kernel lock

The measured build works in the initramfs. Only files in that memory tree and
memory directories such as a tmpfs mount can benefit directly. An installed
ext2, ext3 or ext4 root still takes the kernel lock on every file call.

Four calls may enter. `read` and `pread64` on a readable regular file copy at
most a 64 KiB request; a larger request goes through the locked path, never
an invented short read. `lseek` on such a regular file (including a writable
one) uses the same offset calculation as the locked call. `fstat` on a
regular file **or directory** snapshots its 144 bytes of data. A directory
uses its entry count and links, not its directory stream. Only a tree inode
qualifies, never a synthetic directory. A long block-count scan of a partly
materialized archive file takes the locked path. Listing, closing, opening,
writing, faults and every call on a device or a volume stay locked.

Under the kernel lock the last return to user mode publishes a grant in
permanent slot storage. Only a running, sole, untraced leader owning the
live address space can have one. A switch clears it before dropping the
processor's slot, and slot reuse, trace attach and a remote signal, stop or
exit notification revoke it. A granted process can gain a sibling, exec or
exit only through its own next locked call. A call checks the grant before
reading an area, again after trying its own space word, and on return.
Failure before effects releases both words before ordinary dispatch. A
revocation after effects takes the kernel lock for delivery **without**
repeating the call. A later notification reaches the processor by RESCHED.
Time in a completed call is charged to its thread and to the process sum;
the call need not switch threads or use the runtime's ambient region.

A successful call holds the caller's mm word (16), then fs (17), never the
kernel lock. The store of an open inode cannot change while the open file
pins it. Its open record therefore caches the memory classification, which
avoids reading the volume side table on this path. A nonfaulting check
requires present, private writable output throughout the exact copy. It
cannot refill a mapping between `cut_maps` and a truncate. It also keeps a
volume fault or a copy-on-write break out of the fs hold. Source and target
page boundaries both bound the copy, with mailbox service between pieces.
Relatime is unchanged. Locked stat and statx also sample access time once,
so seconds and nanoseconds never come from different updates.

### Shared positions and transfers

The door holds fs continuously from the first position read to the last
store. For a locked caller this step refines the one-hold plan above.
A locked read may fault a disk-backed destination, and a single sendfile or
copy_file_range may have both memory and disk endpoints. Holding fs across
those calls would make every reader wait on disk. Instead, with the kernel
lock continuously held, a transfer publishes the IDs of its zero, one or two
memory inodes under fs **before** it reads an offset. It returns fs before
any user fault or I/O. It clears the claim under fs **after** the last
position update, through one exit for successes, short copies, errors and
wait results, before any scheduling. A vector is one transfer; splice's
inner sendfile does not claim again. A positioned single read or write does
not consume the shared offset. There is no separate readv entry.

A matching door never waits on the claim. It gives fs, gives mm, and only
then takes the kernel lock. A door already copying finishes before the
claim can be published. Matching by inode covers a second open as well as
dup and fork. A door on an unrelated inode can still finish. There is no
wait cycle: a claim is **not** a lock a reader can wait on. An mm holder
waiting for fs can only meet an fs holder which needs neither that mm word
nor the kernel lock. In particular the transfer keeps no fs hold during
its mm acquisition. All word spins continue to answer shootdowns.

### Evidence

The four-job test build records `FSTAT-KINDS` separately and judges each of
read, pread64 and fstat against **all attempts**, including fallback. The
test-only ledger uses linked frames private to an open file so processor
lines do not crowd out the key counts. `LEDGER-COMPLETE` checks every key
is present. The SMP `door` guest tests copies, shared offsets, resize and
rename, claim refusals and cleanup, signal and trace returns, foreign space
readers and sibling exclusion. `FS-CLAIM` reads the refusal counter rather
than guessing from timing. `FS-CLEAR` checks the single exit statically and
compares publications with clears, including errors, in the guest. The
latency suite's L11 requires direct preads at 16 and 64 KiB and a locked
8 MiB read. It measures the full interrupt-disabled interval, not just the
copy. Its 200 microsecond limit is judged only on KVM.
