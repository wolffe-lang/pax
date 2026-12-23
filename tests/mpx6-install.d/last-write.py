#!/usr/bin/env python3
"""Prove last-write custody on a disposable, marked fixture."""
import argparse
import hashlib
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys

HERE=Path(__file__).parent
D=runpy.run_path(str(HERE/'disk-screen.py'))
C=runpy.run_path(str(HERE/'claim.py'))
E=runpy.run_path(str(HERE/'confirm-screen.py'))
SECTOR=512
TAG_AT=196608
FIRST_AT=TAG_AT+SECTOR
LAST_AT=FIRST_AT+SECTOR
TAG=b'PAX-TEST-LAST-WRITE-CUSTODY-20261223'.ljust(SECTOR,b'm')
FIRST=bytes([0xa1])*SECTOR
LAST=bytes([0xb2])*SECTOR
RED='FAIL I-confirm-CUSTODY-LAST-WRITE: the claim was released before the final durable operation'
GREEN='PASS I-confirm-CUSTODY-LAST-WRITE: claim held through the final durable write, readback and release'
BLOCKED='CLAIM competing exclusive open and mount blocked'
CONTENDER='CLAIM contender opened and mounted read-only'
DURABLE_FIRST='LAST-WRITE fixture first sector durable and read back'
DURABLE_LAST='LAST-WRITE fixture last sector durable and read back'
BEFORE_LOSS='LAST-WRITE the contender won before the final fixture operation'
FINAL_CHECK='LAST-WRITE the guarded sequence reached its final checkpoint'


def seed_fixture(disk):
    st = disk.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size!=268435456:
        raise RuntimeError('cannot seed anything but the regular disposable fixture image')
    with disk.open('r+b') as image:
        image.seek(TAG_AT)
        if image.read(3*SECTOR)!=bytes(3*SECTOR):
            raise RuntimeError('test windows not pristine')
        image.seek(TAG_AT)
        if image.write(TAG)!=SECTOR:
            raise RuntimeError('could not seed the fixture marker')


def overlay_digest(disk, patches):
    # Independent host-side prediction of the complete logical disk stream.
    state=hashlib.sha256()
    with disk.open('rb') as image:
        for start,patch in sorted(patches):
            pending=start-image.tell()
            assert pending>=0
            while pending:
                block=image.read(min(pending,1<<20))
                assert block
                pending-=len(block)
                state.update(block)
            assert len(image.read(len(patch)))==len(patch)
            state.update(patch)
        for block in iter(lambda:image.read(1<<20),b''):
            state.update(block)
    return state.hexdigest()


def proof(text, mode):
    lines=text.splitlines()
    fixed=mode=='fixed'
    expected=(DURABLE_FIRST,DURABLE_LAST,FINAL_CHECK,CONTENDER,GREEN) if fixed else (DURABLE_FIRST,CONTENDER,BEFORE_LOSS,RED)
    reds=[] if fixed else [RED]
    if [s for s in lines if s.startswith('FAIL ')]!=reds:
        raise RuntimeError('wrong fixed or planted lifetime verdict')
    if not all(lines.count(s)==1 for s in expected) or list(map(lines.index,expected))!=sorted(map(lines.index,expected)):
        raise RuntimeError('missing or out-of-order mutation/claim checkpoints')
    blocked=[i for i,s in enumerate(lines) if s==BLOCKED]
    if fixed:
        if len(blocked)!=3 or not (blocked[0]<lines.index(DURABLE_FIRST)<blocked[1]<lines.index(DURABLE_LAST)
                                  <blocked[2]<lines.index(FINAL_CHECK)):
            raise RuntimeError('claim not observed before review, before final write and after durable readback')
    elif len(blocked)!=1 or blocked[0]>=lines.index(DURABLE_FIRST) or DURABLE_LAST in lines or FINAL_CHECK in lines:
        raise RuntimeError('plant did not drop the last claim between the two writes')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','work','checker','dt','mount','kernel','limine','contender','payload'):
        p.add_argument(name,type=Path)
    p.add_argument('--mode',choices=('fixed','plant'),required=True)
    a=p.parse_args()
    fixed=a.mode=='fixed'
    here=a.work/a.mode
    stick, _, target, _, _, _=D['fixture'](
        a.repo,here,a.checker,a.dt,a.mount,a.kernel,a.limine,visits=0,include_installer=False,
        run_prefix='/bin/pax-last-write-check\n',
        extra_paths=(f'/bin/pax-last-write-check={a.checker / "pax-last-write-check"}:755',
                     f'/bin/claim-witness={a.contender}:755',f'/bin/last-write-witness={a.payload}:755'))
    seed_fixture(target)
    disks=(stick,target)
    before=E['digests'](here,'before.sha256',disks)
    first=overlay_digest(target,[(FIRST_AT,FIRST)])
    both=overlay_digest(target,[(FIRST_AT,FIRST),(LAST_AT,LAST)])
    if len({before['data.img'],first,both})!=3:
        raise RuntimeError('fixture prediction did not distinguish the two writes')
    (here/'predicted.sha256').write_text(f'{first}  first-only.data.img\n{both}  both.data.img\n')
    try:
        text=C['boot'](a.repo,here,stick,target,a.kernel)
        after=E['digests'](here,'after.sha256',disks)
    finally:
        D['publish_guest'](a.mode,here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out=Path(os.environ['PAX_SCREEN_RECORDS'])/a.mode
            shutil.copyfile(here/'predicted.sha256',out/'predicted.sha256')
            shutil.copyfile(here/'run',out/'guest-command.txt')
    want=both if fixed else first
    if after!={'live.img':before['live.img'],'data.img':want}:
        raise RuntimeError(f'wrong complete disk deltas: actual {after}; predicted {a.mode} target {want}')
    with target.open('rb') as image:
        image.seek(TAG_AT)
        if image.read(3*SECTOR)!=TAG+FIRST+(LAST if fixed else bytes(SECTOR)):
            raise RuntimeError('fixture tag, first sector or final sector differed')
    proof(text,a.mode)
    if fixed:
        print('PASS I-confirm-CUSTODY-LAST-WRITE-fixed-witness: both sectors durable, blocked before and through final readback, full deltas exact',flush=True)
        print(GREEN,flush=True)
        return 0
    print('PASS I-confirm-CUSTODY-LAST-WRITE-plant-witness: first sector durable, final pristine, contender acquired, full deltas exact',flush=True)
    print(RED,flush=True)
    return 1


if __name__=='__main__':
    try:
        sys.exit(main())
    except (AssertionError,OSError,RuntimeError,ValueError,subprocess.TimeoutExpired) as error:
        print(f'FAIL I-confirm-CUSTODY-LAST-WRITE-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
