# A copy onto ext2 that wrote zeros (pax#647)

## What was seen

Files that BusyBox `tar` extracted onto an ext2 volume lost whole 512-byte units to zeros on the disk:
- about 0.3% of 226,586 small files in every run, on 6.6 and 6.9 alike;
- every damaged file is at most 4 KiB;
- most are zero throughout, and the rest are zero from offset 0 for a whole number of 512-byte units, with everything after that correct;
- `sync` and a clean poweroff made no difference.

The same extraction onto ext3 lost nothing.

The damage is periodic in the extraction order. Where the archive's files go round-robin into 512 directories, one to three files are lost about every 385 files. Where they go round-robin into 256 directories, about 16 consecutive files are lost about every 2,940. Where they go into a few dozen directories, almost nothing is lost. A partial file is nearly always the first of its run.

## The cause

`sendfile(2)` and `copy_file_range(2)` into a regular file copy span by span (kernel/files' `file_put`):
- The source's span comes from `tree.span`. For a file on a volume, that is an address in kernel/block's cache: ext2's `rspan`, good only until the next block is asked for.
- The destination's write then asks for blocks. ext2's `wspan` allocates the new block and calls `block.fresh` for it, and `fresh` may take back any buffer the clock hand picks.
- When the hand picks the source's buffer, `fresh` zeroes it for the destination, and the copy that follows copies those zeros.

BusyBox's copy loop writes a file's data with `sendfile`. boreutils' `cat` and `cp` ask `copy_file_range` first.

The hand rarely has so few buffers. Under write-back, a plain ext2 volume's changed metadata (bitmaps, inode tables, directory blocks) waits in the cache for its ordered write. It is written at a settle, at the flusher's sync every 5 seconds, or all at once (`early`) when it fills the cache. The hand passes every waiting buffer by. An extraction that adds names to hundreds of directories, one each in turn, fills the 512-buffer cache with directory blocks every few hundred files. Just before each `early`, the hand has one or two buffers to choose from, and the source's buffer is one of them. That is the period in the damage:
- with 512 directories, every file dirties one more directory block, so the window is passed in one to three files;
- with 256, once their blocks are all dirty only the inode tables grow, one block per 16 inodes, so the window lasts 16 files.

A tar member's data starts on a 512-byte boundary of the archive, and the copy is split at the source's 4 KiB block boundaries. So the zeros come in whole 512-byte units from offset 0.

ext3 escapes by its commit, not by its data path. It commits its running transaction at a call's start once it holds 128 blocks, so its pinned buffers never crowd the cache.

## The rows

`tests/mpx6-ext2-cache` gains three boots, on a 2 GiB volume holding a source file and a tar archive of the same layout.

The `copy` boot (ext2) has three phases, each writing 6,000 files of 256 to 4,096 bytes round-robin into 600 directories, then reading every one back in the guest:
- by `copy_file_range`;
- by `sendfile`;
- by `read` then `write` (a control).

The `tar` boot (ext2) runs BusyBox `tar -xf` of the same 6,000 files.

The `copy3` boot is the `copy` boot on ext3, as a control.

For each phase:
- **C6** is the guest's own read-back: no file damaged.
- **C7** is every file on the disk afterwards, read by e2fsprogs: no file damaged. Each damaged file is named, with its shape: zero throughout, or a leading run and where it ends.

C1, C2 and C5 hold for each boot as for the suite's other boots. C2 also reports `early`, which shows the cache filled with waiting metadata.

## Prediction (before the change)

1. Before the fix, the `copy_file_range`, `sendfile` and tar phases on ext2 each lose files, about one to three per fill cycle, zeros only. The `read`/`write` phase loses none.
2. Each partially zeroed file's zero run ends at the source's 4 KiB block boundary.
3. The guest reads the same zeros back before any reboot (C6 red), and the disk holds the same damage file for file (C7).
4. The tar phase loses files as the `sendfile` phase does. The fix changes only `file_put`, so its green after the fix shows the extraction writes through it.
5. ext3 loses nothing in any phase.
6. C2 shows `early` on the ext2 boots and not on ext3. No ext2 fault line appears.
7. With the fix, every phase is green on both tiers and both firmwares. The suite's other rows do not move.

The red needs each fill cycle to complete within one of the flusher's 5-second turns, which takes a few hundred file creations a second. Under KVM that holds with a wide margin; under TCG it may not. The rows stay meaningful as a guard either way, since a loss can only be hidden by an early sync, never made by one.

## What the rows showed before the fix

One take of the copy, tar and copy3 boots at the rows' commit, native tier, BIOS, under KVM:

| Phase (ext2) | Damaged of 6,000 | Shape | C6 (guest) | C7 (disk) |
|---|---|---|---|---|
| `copy_file_range` | 12 | zero throughout | red | red, the same 12 |
| `sendfile` | 11 | zero throughout | red | red, the same 11 |
| BusyBox `tar -xf` | 16 | 14 zero throughout; 2 zero from offset 0 to the source's 4 KiB block boundary | red | red, the same 16 |
| `read`/`write` | 0 | — | green | green |

Further results:
- **ext3:** all three phases green.
- **C2:** quoted `block: the cache is full of metadata awaiting its ordered write` on both ext2 boots, not on ext3, and no ext2 fault line appeared.
- **The damage's period:** about every 450 files (f000448, f000897, f001345, f001795, f002244, …), one fill cycle of the cache. The `copy_file_range` and `sendfile` phases damaged many of the same files.

Every prediction held, the second included: both partial files' zeros end exactly at the source's block boundary.

## The fix

- `file_put` copies each span of a volume's file to a page of its own before it calls the destination's write. The page is the processor's own, a word of kernel/scratch (`COPY`) whose frame is taken at its first use and kept, as kernel/block keeps its raw I/O bounce frame.
- A span of the tree's own frames, of the initramfs archive or of zeros is stable and is written from where it is.
- If no frame can be had for the page, the call answers -ENOMEM with nothing written. That can happen only before a processor's first such copy.
- The cache's policy is unchanged. A cap on ext2's waiting metadata, as ext3's commit caps its transaction, is a separate question (pax#651).
- The census of the file system's shared state (notes/fs-census.tsv) gains the page's line, guarded by the processor.

A copy from a volume onto ext3 goes through the same page: one more 4 KiB copy per span, and no change on the disk.

Copies into a pipe, a pty, the console or `/dev/null` consume each span before anything else is asked for, and were never exposed. Neither were reads and writes from a program's memory.
