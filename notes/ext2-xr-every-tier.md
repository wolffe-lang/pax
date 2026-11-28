# The extent and flag rows on every tier and every leg (written before the change)

Base: trunk `aecfb52a`. pax#582: tests/mpx6-ext2 runs its extent rows (XR, with the flag rows XF inside them) on
the first tier's kernel only and their four-processor pass on the first leg only. The hosted `all` job passes both
tiers and both firmwares, so it runs three of the eight passes (native BIOS at one and at four processors, native
UEFI at one); native UEFI at four and all four release passes run in no hosted job.

## What changes
tests/mpx6-ext2 alone. For each tier in `--tier`, its own work directory and that tier's kernel; for each leg with
firmware, the pass at one processor and at four. The release passes' rows are tagged `<leg>-release` and
`<leg>-release-smp4`; the native passes keep their tags, so the merge gate's lines (native BIOS) are unchanged. A
leg without OVMF skips both its passes, loudly.

## Rows, red first
- `XR-PASSES`: the passes the tiers and legs ask for (`<tier> <leg>` and `<tier> <leg>-smp4`), against the passes
  that ran, a pass counting only when its own first boot ended.
- `--only xr`: the build, then the XR rows alone, so the loop can be taken without the E rows.

Committed before the loop changes. There, with trunk's loop: `--only xr` on both tiers and both firmwares is red,
3 of 8 (missing native uefi-smp4 and the four release passes), every XR and XF row of the three passes green; on one
tier and one firmware it is green, 2 of 2.

## The plant
The tier loop reduced to its first tier: `XR-PASSES` red (4 of 8) on both tiers and both firmwares, every other row
green.

## Prediction and what would falsify it
- At the head: 8 of 8 on both tiers and both firmwares, every XR and XF row green in all eight passes; on native
  BIOS alone 2 of 2 with the same lines as trunk.
- The hosted `all` job takes about 15 minutes more (five more passes and one more work directory), well inside its
  limit; the `full` and `pr` jobs take what they took.
- Falsified by: the count red at the red point on one tier and one firmware, or green on both by both; a pass
  counted that did not boot; a release pass's rows differing from the native pass's in anything but their tag; any
  E, XR or XF row changing; the plant reddening another row or missing `XR-PASSES`.

E10 and E11 also run on the first tier only; they are not changed here.
