# Bounded admission for extent-volume transactions (written before the first change)

Base: trunk `6906a44d`. The kernel reads ext4 extent trees read-only. Writing them needs, first, a way to admit one
whole metadata operation into the journal with every credit and every buffer it will use secured before its first
change, so that an operation either happens whole or never starts. This change adds that primitive to kernel/block
and kernel/journal, with a test-only entry in kernel/ext2 and white-box rows. Nothing public changes: an `ext4` mount
stays read-only, a read-write remount stays EROFS, and no production path reaches the new calls. Replay of an extent
volume's journal is the next change; the writer and the orphan list come after.

## What it adds
- **A clean reservation pin** in the buffer cache. The clock hand passes a pinned buffer as it passes one held by a
  running transaction; nothing that exists today sets the pin, so every old path behaves as before.
- **Operation admission** in the journal of an extent volume. A caller states its plan (the distinct metadata
  blocks it will change, each with its class; the runs it will free; the groups those frees are in), asks for
  admission, and gets a kernel-owned token or a named refusal before anything changes:
  - at most 128 distinct metadata blocks, 256 revocations and 64 guarded groups an operation (EFBIG past any);
  - the same three bounds for the running transaction with the operation added; past one, the journal commits its
    previous complete transaction once, between operations, never another volume's, and asks again;
  - log space for the running transaction plus one spare block: C + ceil(C/508) + ceil(R/1020) + 1 for C blocks and
    R revocations at 4 KiB, 131 at the bounds;
  - cache room counted at its peak, frees not subtracted: the buffers other volumes hold or have pinned, plus this
    volume's held and newly planned ones, plus 16 spare, at most 512 (ENOMEM past it);
  - then every planned buffer actually pinned, 16 spare buffers actually made, and each new guarded group's bitmap
    snapshot actually taken; any failure gives back everything taken so far (ENOMEM, or EIO for a read error).
- **Changes only through the token.** A buffer's address is handed out only for a planned block, and the block joins
  the running transaction before its first store. A stale, cancelled or foreign token, or an unplanned block, gets no
  address. A commit or checkpoint asked while an operation is open writes nothing. After an operation's first change,
  any misuse or unexpected failure aborts the journal with every changed buffer still held, never written home.
- **Frees guarded bit by bit.** A block freed by an admitted operation is added to its group's guard before it can
  look free, including a block that was allocated after the group's snapshot and freed in the same transaction.
- **A test kernel**, `kmain_journal_wx`, the only caller, allowed by name in the seam row as the journal guard kernel
  is.

## What it does not do
- Open writes to ext4 in any form; replay an extent volume's journal; write extent trees; handle orphans.
- Serve any block size but 4 KiB. This first profile is the formatter's (4 KiB blocks, 256-byte inodes); the test
  entry refuses a 1 or 2 KiB extent volume by name, and those stay read-only as they are today.
- Change an ext2 or ext3 line, default, commit policy or transcript. HIGH, the cache's 512 buffers, the revocation
  table and the snapshot table keep their sizes.
- Fix the ignored results the writer will have to bind later (a truncate's inside inode freeing, rename's relinks,
  writeback); a token does not change those calls.

## The arithmetic and why nothing can run out mid-operation
Admission computes, for the plan's distinct blocks K, logged frees R and groups Q: |K| <= 128, R <= 256, |Q| <= 64;
then the same with the running transaction's blocks, queued revocations and guarded groups added; then the log
space; then P_other + H_own + N_new + 16 <= 512 over the cache. Only then does it pin each block of K, make the 16
spare buffers and take the new groups' snapshots.

After admission, the operation's calls allocate nothing: a planned block's buffer is pinned, so finding it is a hit;
joining the running transaction marks flags and uses the running list, which is larger than the cache; a free ORs a
bit into a snapshot taken at admission and queues a revocation inside the admitted count, far under the table's
4096; reads of other blocks use the 16 spare buffers, which nothing the operation does can pin. The only failures left
are device errors and misuse, and both abort the journal. Before admission succeeds, a refusal leaves no pin, no
guard, no running-transaction change and no token generation spent; the one effect allowed is the durable commit of an
earlier complete transaction.

Memory: one plan frame per extent journal, taken when the test entry opens it and kept with the journal's other
frames (at most four); none for ext2 or ext3. Snapshot frames keep their existing lifetime bound (512 a volume).

## Rows, red first
`tests/mpx6-journal --only wx` (and every full run, after J11) runs `tests/mpx6-journal.d/wx.py`: pinned mke2fs makes
four disks (A: the 4 KiB extent profile in 66 groups with a 64 MiB journal; B: ext3; C and D: small extent volumes),
the test kernel runs each operation and prints its facts, and wx.py judges them and checks A and B with pinned e2fsck
-fn after the guest closed them. The rows head carries the test kernel's adapter written against the base, which has
no admission, no pins and no tokens: its admission admits everything, a change is a cache read joined to the running
transaction, a free is the existing snapshot-and-revoke, and pins and token questions answer `na`. The change itself
replaces the adapter's bodies only; no row, expectation or fixture changes.

| Row | Witness | At the rows head |
|---|---|---|
| WX-closed | ext4 read-only whatever was asked, read-only with the test journal open, read-write remount EROFS; no kernel file but the test kernel names the new calls | PASS |
| WX-frames | frames exhausted before the cache made its buffers: one key more than it has, refused ENOMEM with nothing pinned or running | FAIL: admitted, a partial change |
| WX-M-127, WX-M-128 | admitted, each block changed, committed | PASS |
| WX-M-129 | EFBIG before any change | FAIL: admitted |
| WX-dedup | 131 key calls, 128 distinct, admitted at 128; one block in two classes refused EINVAL | FAIL: no count, no alias refusal |
| WX-pin-churn | a planned block keeps its buffer through 600 other reads, checked before any store | FAIL: evicted |
| WX-cancel | a cancel gives back its 50 pins and only them; a second cancel and a change through it refused | FAIL: nothing to give back or refuse |
| WX-union-boundary | 60 beside 100 running: the 100 committed alone first; 129 refused after with nothing lost | FAIL: no commit between |
| WX-R-255, WX-R-256 | 255 admitted then cancelled; 256 freed and committed, one commit, no checkpoint | PASS |
| WX-R-257 | EFBIG, nothing queued | FAIL: admitted |
| WX-G-63, WX-G-64 | admitted; 64 groups guarded and committed | PASS |
| WX-G-65 | EFBIG | FAIL: admitted |
| WX-guard-newfree | a block clear in its group's snapshot, freed later in the transaction, guarded | FAIL: not guarded |
| WX-global-cache | 384 buffers running on another volume: 113 refused ENOMEM, the other volume untouched | FAIL: admitted |
| WX-peak | 112 beside the 384 and 16 spare: admitted, pinned, 16 still takeable | FAIL: no pins |
| WX-legacy | the other volume's own commit of 384 while the reservation is held; both volumes e2fsck -fn clean | PASS |
| WX-token | a finished operation's token, another volume's, and one from before a remount refused | FAIL: no tokens |
| WX-incomplete-commit | a commit while an operation is open writes nothing; after its first change the journal aborts | FAIL: committed |
| WX-unplanned | an unplanned block gets no address; after a change the journal aborts | FAIL: handed out |
| WX-free-running (added later) | a tree block in the running transaction, which the freeing operation's own admission commits, is freed and revoked | not among them: red on the reservation itself, which counted only what was logged when the free was planned |

Four precondition rows hold at both heads: WX-fixture (the four disks as made, each e2fsck -fn clean), WX-boot (the
kernel ran every row and halted), WX-disks (A mounted as ext4 in 66 groups) and WX-R-setup (257 logged blocks for the
revocation rows). No row's red is a build or link failure: the adapter compiles at the base, and every FAIL above is the base's own
answer. Plants on the change, one hunk each: the key bound admits 129 (WX-M-129 fails); the clock hand ignores the pin
(WX-pin-churn fails); a free leaves its bit out of the guard (WX-guard-newfree fails).
