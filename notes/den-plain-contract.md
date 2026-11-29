# Den's plain contract

This is the frozen acceptance contract for pax#591, before changing the carried
revision or its judge. The target is Den
`bc1e1ff59597b7fe7c862a112f1f9fa83103a463`, which contains the missing-helper fix
at `09990cac558f01885707bdfe2ebdb7a3449a0e6b`, the prefix-search changes through
`9947701e39388939fd7e8d2db6640e0e71066396`, and Git-compatible abbreviation
lengths through `bc1e1ff59597b7fe7c862a112f1f9fa83103a463`.

## No accepted failures

Each complete context must return 80 PASS, 0 FAIL, 0 KNOWN-FAIL, 0 XPASS and four
source/alias identity passes. Linux and the four native/release BIOS/UEFI PAX
contexts together must therefore have 400 PASS, no failed or excepted row, and
20 identity passes. Both root profiles, both UIDs and both filesystems remain
required. The 17 legacy predicates in each PAX context, source receipts, object
and index checks, boot completion and disk checks remain required too.

The raw suite must print PASS and exit 0. CI must run that suite directly and
propagate its exit. There is no separate successful qualification of a failing
suite and no set of helper names whose failures may be accepted.

## Missing helpers

The existing missing-upload and missing-ssh fixtures must refuse with status128,
empty stdout and their complete unchanged-state snapshots. Status2 with the old
wire diagnostic is a failure, not an accepted baseline.

Before changing the matcher, record the pinned Git2.56 answers to these exact
fixtures, with private empty helper lookup paths and an explicitly bound empty
Git exec-path directory so its installed helpers cannot mask the missing-helper condition.
Record the prepared root's own shell launch-error text separately, using the
same helper word, repository argument and shell invocation. Record both the
shell's status and full stdout/stderr, and the Git command's status and full
stdout/stderr. Bind any path in a diagnostic to the configured fixture path.

A correct file-helper refusal can contain the shell's launch-error line before
Git's fatal paragraph. A correct SSH refusal can contain a launch-error line
before its fatal line. Neither `stderr.startswith('fatal:')` nor a generic
`contains fatal` is the contract. The matcher must require the complete,
independently evidenced diagnostic, including line order and newlines; a
missing, added or changed line fails. Differences between the host shell and the
prepared root shell must be identified, not silently normalized away.

## Observed diagnostic bytes

The first independent native Git capture returned status128 and empty stdout for
both cases. The missing-SSH stderr is exactly71 bytes, with one LF after each
line and no blank line:

```text
error: cannot run ssh: No such file or directory
fatal: unable to fork
```

Two independent invocations produced those same bytes. This is Git's own
launch-error diagnostic, not a shell diagnostic. Its appearance in two capture
logs is not two `error:` lines from one command.

For missing upload-pack, let R be the exact absolute source-repository argument
configured by the fixture. Native Git's stderr is the following complete byte
template, with R substituted only at that bound argument position, literal
single quotes retained around it, and one final LF:

```text
git-upload-pack 'R': 1: git-upload-pack: not found
fatal: Could not read from remote repository.

Please make sure you have the correct access rights
and the repository exists.
```

The first capture's host-shell probe omitted the literal quotes around R because
its quoting function optimized a shell-safe path. That two-byte difference
caused an unjustified equality assertion to stop the capture before its standard
and minimal prepared-shell observations. The native Git bytes are observations,
not proof of the prepared shell's output. The first prepared-shell dry probe
used that unquoted argv0 too, so it is not the final matcher reference.

A fresh paired capture completed every observation without a diagnostic-shape
assertion. Each Git case, host-shell probe and prepared-shell probe ran twice
independently; every pair's actual status, stdout, stderr and target state agreed.
The missing-upload targets remained absent before and after both Git commands.
The completed capture has SHA-256
`17f563260d07fa4a5d86bdaa203a07c253f158e5c4dffffe1a387537bf67291f`.

The host shell returned127, empty stdout, and exactly this line (one final LF):

```text
git-upload-pack 'R': 1: git-upload-pack: not found
```

Both standard and minimal prepared shells returned127, empty stdout, and exactly
this line (one final LF):

```text
pelt: git-upload-pack 'R': line 1: git-upload-pack: not found
```

Thus the prepared shell adds the literal `pelt: ` prefix and `line ` before the
line number; it is not byte-identical to the host shell. Their identical ELF
SHA-256 is
`bebcab46df895a66fa32c4f3aaf0f1d74c3336776f2a6d00c501380cf030cc31`.
The shell invocation records retain the literal quotes even for a shell-safe R.
These observations now supply the exact prepared-shell launch-error reference;
for the Den fixture it precedes the independently observed complete Git fatal
paragraph above. R must bind the actual fixture argument, not an arbitrary
substring. No generic fatal-prefix or fatal-substring match is permitted.

The first, incomplete capture remains evidence, with SHA-256
`68baab735cd27d0806e2bd797dfc56270b3e42224425325c6bc1d9c04565936b`;
its assertion failure is not relabelled as a successful complete capture.

## Abbreviated object names

Den#197 makes abbreviated names follow Git's starting length and uniqueness
rules, including packed-object counts and core.abbrev. A PAX row or golden that
requires exactly seven digits must move only when that assumption is explained
by this named change. Each changed row/golden must be named in the PR. The
replacement must still bind the printed prefix to the actual object identity;
it must not accept an arbitrary hexadecimal string.

All other contract predicates remain. Any new failure not explained by a named
change in the selected Den revision stops this unit; it does not enlarge an
exception set or relax an unrelated predicate.

## Red and green evidence

The recorded a131d645 status2/wire answers are the red baseline. Negative
matcher controls must retain those answers, incorrect statuses, changed or
extra diagnostics and changed state as failures. The selected revision must
then satisfy the plain contract above, using fresh source/build receipts and
complete Linux and PAX records.

A permanent one-hunk plant from the green candidate must restore the old
status2/wire answer for one missing-upload input in one Linux context while
retaining the original capture. The direct raw suite and hosted job must fail,
naming that row; there must be no qualifier left to accept it. The planted
capture is explicitly test input, not a claim about an unmodified Den command.

CPU and peak measurements against pinned Git must be retaken for the new Den
binary. Keep guest-clock quantization and nulls, mapped-page versus resident
peak semantics, largest-individual-descendant rather than summed peaks,
first/second-scan and racy-state limits, executable-file state and concurrent
host activity explicit. Den#193 remains an open performance issue; an all-pass
semantic suite does not itself establish near-Git speed or memory use.
