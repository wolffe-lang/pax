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
