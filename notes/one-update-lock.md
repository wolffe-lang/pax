# One lock for every program that changes an installed system

The system updater and the package tool each take a private lock, so both can change one disk at once. This change adds
the shared parts of one lock for the target. No program uses them yet, and nothing here allows package installs on a
running system.

## Prediction, before the code

- `tests/target-lock.d/cases.py` first runs against functions that answer nothing: every row fails by name.
- The marker, mount-table, sector and partition-table rows need no disk and turn green with their readers.
- A FIFO in place of the lock is refused at once, never waited on. The non-blocking open is what makes that so.
- Between publishing a new lock file and taking it, only the root directory's own lock keeps a second program out.
- A directory inside the installed volume has the same device number as the volume's root. Comparing devices alone
  accepts it; comparing the mount point's inode refuses it. That row needs a real mount, so it runs in a PAX guest.
