# Observational package map

The image builder will emit an observational package map beside each archive.
It describes proposed ownership, not installed packages or a signed manifest.
It must not change the archive, its inputs, modes or byte order.

The initial prediction is 11 nonempty core owners, 30–33 release owners and
36–40 development owners, with one additional owner when a resolved recipe adds
warren. These are estimates, not measured counts. Future boot, trust-root and
meta-packages are not counted as present. With no map, every archive path must
be reported unmapped. Carried files without a builder must remain visibly
carried; in particular `bin/as` must not be attributed to the linker builder.

The intended census covers every directory, file, link and node exactly once.
It records the archive's path, type, permission bits, numeric owner and group,
length, content digest and link target. Placements supply package and input tags;
an independent archive reader verifies them. An absent tag and a second owner
are errors, including on directories. No unowned-runtime exception applies to
paths actually shipped in the archive.

Per-package observational literals use paxage's F2 data grammar and F5-shaped
file records. They are not installable manifests: today's image includes
reserved paths, set-ID files and potentially node types that package format v1
refuses. Recording those facts does not relax any package-manager refusal.

Both release and development archives need coverage, both for pinned inputs and
for resolved image recipes. BIOS and UEFI share the root archive; firmware files
inside that archive are ordinary mapped paths. Archive coverage is not a boot
claim. Comparing the unchanged builder and the instrumented builder at identical
inputs must yield identical archive digests, also with side outputs disabled.

## Outputs

For `release.cpio` (and likewise `dev.cpio`), assembly writes:

- `release.package-map.tsv`: `# observational-package-map-v1`, then a TSV header
  and one row per archive path, in path order. Columns are `path`, `package`,
  `input`, `type`, `mode`, `owner`, `group`, `length`, `sha256`, `target`, `ino`,
  `nlink`, `devmajor`, `devminor`, `rdevmajor`, `rdevminor`. Numbers are decimal;
  `mode` includes permission and set-ID bits, with type recorded separately.
  The length and digest cover the exact newc content bytes, including a symbolic
  link's target bytes and empty directory content. TSV quoting follows the CSV
  double-quote rule, so a link target can contain a tab or newline.
- `release.packages/NAME.pxg`: one bounded F2 `package_map` literal per nonempty
  proposed owner, with `kind: "observational"`, schema, package, variant and
  F5-shaped `file` records. Non-regular entries have zero length and empty
  digest, as F5 requires; exact archive content metadata stays in the TSV.
  Node type words, reserved paths and set-ID modes remain observations that
  manifest validation would refuse. These files are not accepted by
  `pxg check-manifest`; a consumer must use the literal parser, then interpret
  this observational schema. No trust or installation is implied.
- `release.carried.tsv`: every carried non-directory path, its proposed owner
  and the base digest. A modified account file records both the base and the
  appended account source. `pax-carried-as` identifies the carried `bin/as`
  without claiming a source builder. Other carried families retain their
  proposed functional owners (`lld`, `wolf-musl`, `pax-play`, `lupin`,
  `scent-fixtures` and base/live support files). The eight top-level wolf
  examples have their own explicitly carried owner, `pax-carried-wolf-samples`;
  the base's `bin/grep` link is attributed to `scent` with carried provenance.
  The link-only `usr/bin/cc` is not carried: it is a built input (`tools/mkcc`)
  that replaces the base payload's, placed with owner `lld` and input `cc`.
- `release.package-counts.tsv`: path counts for each nonempty proposed owner.
  These are not installed package counts, solver closures or meta-packages.

The `input` field names the placement's builder/input, a source-tree path, or
`carried-base:sha256:DIGEST`. It does not replace the image's resolution, input
sums or release identity. A resolved recipe must tag its own extra placements;
new untagged files are not assigned by pathname after assembly. Carried unknown
non-directories fail as `unassigned PATH`, rather than receiving a catch-all.
Directory skeleton entries belong to `pax-base-files` unless directly installed
by a more specific tree (for example compiler std). Their exact existing
numeric ownership is retained, even under the games' home directory.

## Checks

```sh
python3 -I tools/check-package-map release.cpio release.package-map.tsv
python3 -I tests/distribution-package-map
```

The checker reads the archive independently and checks every metadata field;
an absent map lists every path as unmapped. `unmapped PATH`,
`duplicate-owner PATH`, `extra-map PATH` and `metadata PATH FIELD` are failures.
The assembler checks its placement tags before serialization and calls this
checker before reporting success. `--no-package-map` suppresses side outputs
for byte-identity comparisons only; it still requires valid placement tags.
No runtime-state allow-list exempts a path actually present in the archive.

The serial fixtures replay both variants, including each placement, with
synthetic dependency bytes and deterministic stripping/staging substitutes.
An optional `--reference ORIGINAL-DISTRIBUTION-ROOT` compares those bytes with
the unchanged assembler. This is not evidence about a real image: real input
reassembly and archive digests are required separately. The census suite runs
these fixtures; the existing image and boot suites remain responsible for
release/development image behavior on BIOS and UEFI.
