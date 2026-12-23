#!/usr/bin/env python3
"""Prove the last-write lifetime baseline on a disposable, marked fixture."""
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


def proof(text):
    lines=text.splitlines()
    if [s for s in lines if s.startswith('FAIL ')]!=[RED]:
        raise RuntimeError('no unique baseline red')
    expected=(
        'LAST-WRITE claimed before reading the review facts',
        'LAST-WRITE fixture first sector durable and read back',
        'LAST-WRITE the completed first phase still owned the sole claim',
        'CLAIM contender opened and mounted read-only',
        'LAST-WRITE the contender won before the final fixture operation',
        RED,
    )
    if not all(lines.count(s)==1 for s in expected) or list(map(lines.index,expected))!=sorted(map(lines.index,expected)):
        raise RuntimeError('missing or out-of-order mutation/claim checkpoints')
    blocked=[i for i,s in enumerate(lines) if s=='CLAIM competing exclusive open and mount blocked']
    if len(blocked)!=2 or not (blocked[0]<lines.index(expected[0])<lines.index(expected[1])<blocked[1]<lines.index(expected[2])):
        raise RuntimeError('claim was not observed at the two protected checkpoints')
    if 'LAST-WRITE fixture last sector durable and read back' in lines:
        raise RuntimeError('baseline dispatched the final operation')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','work','checker','dt','mount','kernel','limine','contender','payload'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    here=a.work/'early'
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
        D['publish_guest']('early',here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out=Path(os.environ['PAX_SCREEN_RECORDS'])/'early'
            shutil.copyfile(here/'predicted.sha256',out/'predicted.sha256')
            shutil.copyfile(here/'run',out/'guest-command.txt')
    if after!={'live.img':before['live.img'],'data.img':first}:
        raise RuntimeError(f'wrong complete disk deltas: actual {after}; predicted first-only target {first}')
    with target.open('rb') as image:
        image.seek(TAG_AT)
        if image.read(3*SECTOR)!=TAG+FIRST+bytes(SECTOR):
            raise RuntimeError('fixture tag, first sector or untouched final sector differed')
    proof(text)
    print('PASS I-confirm-CUSTODY-LAST-WRITE-before-witness: first sector durable, final pristine, contender acquired, full deltas exact',flush=True)
    print(RED,flush=True)
    return 1


if __name__=='__main__':
    try:
        sys.exit(main())
    except (AssertionError,OSError,RuntimeError,ValueError,subprocess.TimeoutExpired) as error:
        print(f'FAIL I-confirm-CUSTODY-LAST-WRITE-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
