#!/usr/bin/env python3
"""e2fs-streams.py: the e2fsprogs read-backs of E12's helpers keep a program's stdout apart from its stderr.

    e2fs-streams.py

A container engine forwards a program's stdout and stderr with no order between them, so debugfs's banner (stderr)
can arrive before or after the file it was asked to `cat` (stdout). A helper that merges the two streams and then
reads the answer by position (its last line, its end) passes when the banner comes first and fails when it comes
last. These rows make the order fixed: tools/e2fs runs a stand-in engine that writes the banner on stderr and the
answer on stdout, wrapped by tests/mpx6-fsck.d/engine-late-stderr, which always delivers all of stdout first. No
container, no e2fsprogs and no KVM are used.

  S1 home-fail.py's run(): `debugfs -R 'cat /probe-written'` answers stdout b'x' alone (its endswith(b'x') test
     holds); the banner is kept, in its stderr and in its log after the stdout.
  S2 mount-rows.py's e2fs() (mpx6-usb's storage-commands inspect and mpx6-root's M09-clean read through it):
     `debugfs -R 'cat /origin'` answers b'origin-a' alone; the banner is kept in its log.
One PASS or FAIL line a row; exit 1 if any fails.
"""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BANNER = b'debugfs 1.47.0 (5-Feb-2023)\n'
STAND_IN = r'''#!/usr/bin/env bash
# A stand-in engine: `run ... IMAGE debugfs -R 'cat /NAME' IMG` writes debugfs's banner on stderr, then the
# answer (FAKE_ANSWER) on stdout; nothing else runs.
[ "$1" = run ] || exit 2
printf 'debugfs 1.47.0 (5-Feb-2023)\n' >&2
printf '%s' "$FAKE_ANSWER"
'''
fails = []


def row(name, ok, detail):
    print('%s %s: %s' % ('PASS' if ok else 'FAIL', name, detail), flush=True)
    if not ok:
        fails.append(name)


def main():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        real = t / 'real' / 'docker'
        real.parent.mkdir()
        real.write_text(STAND_IN)
        real.chmod(0o755)
        late = t / 'late'
        late.mkdir()
        (late / 'docker').symlink_to(HERE.parent / 'mpx6-fsck.d/engine-late-stderr')
        os.environ.pop('PAX_E2FS_NATIVE', None)
        os.environ.update(PATH='%s:%s' % (late, os.environ['PATH']), PAX_ENGINE='docker', PAX_ENGINE_REAL=str(real))

        # S1: home-fail.py's run(), its log under its own WORK.
        home = runpy.run_path(str(HERE / 'home-fail.py'), run_name='e2fs-streams')
        work = t / 'home'
        work.mkdir()
        home['run'].__globals__.update(REPO=REPO, WORK=work)
        os.environ['FAKE_ANSWER'] = 'x'
        img = work / 'probe.img'
        img.write_bytes(b'')
        try:
            p = home['run'](['debugfs', '-R', 'cat /probe-written', img], 'probe.debugfs.log')
            log = (work / 'probe.debugfs.log').read_bytes()
            ok = (p.returncode == 0 and p.stdout == b'x' and p.stdout.endswith(b'x') and BANNER in (p.stderr or b'')
                  and log.startswith(b'x') and BANNER in log)
            row('S1 home-fail run', ok, 'stdout %r stderr %r log %r' % (p.stdout[-60:], (p.stderr or b'')[-60:],
                                                                        log[-80:]))
        except Exception as e:  # a helper that raises is as red as one that answers wrong
            row('S1 home-fail run', False, repr(e))

        # S2: mount-rows.py's e2fs(), its log beside the image.
        mount = runpy.run_path(str(REPO / 'tests/mpx6-root.d/mount-rows.py'), run_name='e2fs-streams')
        os.environ['FAKE_ANSWER'] = 'origin-a'
        img = t / 'rows' / 'after.img'
        img.parent.mkdir()
        img.write_bytes(b'')
        try:
            data = mount['e2fs'](img, 'origin', 'debugfs', '-R', 'cat /origin')
            log = img.with_suffix('.origin.log').read_bytes()
            ok = bytes(data) == b'origin-a' and BANNER in log
            row('S2 mount-rows e2fs', ok, 'answer %r log %r' % (bytes(data)[-60:], log[-80:]))
        except Exception as e:
            row('S2 mount-rows e2fs', False, repr(e))
    print('e2fs-streams: %d bad' % len(fails), flush=True)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
