#!/usr/bin/env python3
"""Read-only product custody gates on disposable PAX guests."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import uuid

HERE = Path(__file__).parent
D = runpy.run_path(str(HERE/'disk-screen.py'))
C = runpy.run_path(str(HERE/'claim.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))

CASES = {
    'order': ('I-confirm-CLAIM-ORDER', 'exclusive custody preceded the first review read',
              'review facts were read without retained exclusive custody',
              'CUSTODY claimant refused before the validated review facts',
              'CUSTODY claimant gained access before the first review read'),
    'claim': ('I-confirm-CLAIM', 'custody held through observation and released on close',
              'exclusivity did not cover the next operation',
              'CUSTODY retained the claim across review and the protected observation',
              'CUSTODY claimant gained access during the protected observation'),
    'layout': ('I-confirm-LAYOUT', 'changed layout was refused by name before dispatch',
               'a changed validated layout passed the held commit check',
               'Refused before writing: the layout changed. No disks were written.',
               'CUSTODY state adapter supplied different validated GPT identity with the same geometry'),
    'bound': ('I-confirm-BOUND', 'child shared the held description and did not get a target pathname',
              'child did not get the held description',
              'CLAIM inherited block descriptor advanced the open offset',
              'CUSTODY wrong child description left the actual held offset unchanged'),
}


def fixture_command(case):
    return f'/bin/pax-custody-check {case}\n'


def draft(tool, path):
    text = D['run'](tool, 'plan', path, '--dry-run', '--whole')
    rows = [line.split() for line in text.splitlines() if line.startswith('delete ')]
    if len(rows) != 1 or rows[0][:4] != ['delete','1','2048','34815']:
        raise RuntimeError('unexpected fixture GPT geometry')
    with path.open('rb') as f:
        f.seek(512+56)
        guid = uuid.UUID(bytes_le=f.read(16))
    return guid, rows[0][:5]


def proof(case, mode, text, unchanged):
    row, passed, failed, yes, no = CASES[case]
    lines = text.splitlines()
    outcome = f'PASS {row}: {passed}' if mode == 'fixed' else f'FAIL {row}: {failed}'
    reds = [] if mode == 'fixed' else [outcome]
    if not unchanged or [s for s in lines if s.startswith('FAIL ')] != reds or lines.count(outcome) != 1:
        raise RuntimeError('wrong custody result or changed whole image')
    if lines.count(yes if mode == 'fixed' else no) != 1:
        raise RuntimeError('no separate witness of the tested gate')
    exclusion = lines.count('CLAIM competing exclusive open and mount blocked')
    peer = lines.count('CLAIM contender opened and mounted read-only')
    if case in ('order','claim') and (exclusion,peer) != ((1,int(case=='claim')) if mode=='fixed' else (0,1)):
        raise RuntimeError('wrong competing-claim/mount receipt')
    if case == 'bound':
        if mode == 'fixed' and exclusion != 1:
            raise RuntimeError('child did not retain the exclusive claim')
        if mode == 'plant' and lines.count('CLAIM mapped block descriptor has offset 0 instead of 4096') != 1:
            raise RuntimeError('plant did not supply a different open description of the same device')
    if case == 'layout' and lines.count(no) != 1:
        raise RuntimeError('missing validated snapshot change')
    if any(line.startswith(('PAX installer / Installing','phase ')) for line in lines):
        raise RuntimeError('a writer or phase log was reachable')
    print(outcome, flush=True)
    print(f'VERIFIED {mode} {row} real witness and both images unchanged', flush=True)
    return int(mode=='plant')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','work','checker','dt','mount','kernel','limine','witness'):
        p.add_argument(name,type=Path)
    p.add_argument('--case',choices=tuple(CASES),required=True)
    p.add_argument('--mode',choices=('fixed','plant'),required=True)
    a=p.parse_args()
    a.work.mkdir(parents=True,exist_ok=False)
    here=a.work/a.case
    paths=(f'/bin/pax-custody-check={a.checker / "pax-custody-check"}:755',f'/bin/claim-witness={a.witness}:755')
    if a.case == 'layout':
        old = a.work/'earlier.img'
        D['size_image'](old,256)
        D['run'](a.dt/'paxgpt','--seed','review-earlier',old,'1:linux:2048:34815:data')
        old_guid, old_shape = draft(a.dt/'paxpart',old)
        with old.open('rb') as f:
            front=f.read(34*512)
            f.seek(-33*512,2)
            back=f.read(33*512)
        for name,blob in (('front',front),('back',back)):
            source=a.work/f'earlier.{name}'
            source.write_bytes(blob)
            paths+=(f'/fixture/earlier.{name}={source}:444',)
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo,here,a.checker,a.dt,a.mount,a.kernel,a.limine,visits=0,include_installer=False,
        run_prefix=fixture_command(a.case),extra_paths=paths)
    if a.case == 'layout':
        new_guid, new_shape = draft(a.dt/'paxpart',disk)
        if old_guid==new_guid or old_shape!=new_shape:
            raise RuntimeError('earlier GPT did not change identity alone at fixed geometry')
        (here/'snapshot-guid.txt').write_text(f'{old_guid} {new_guid}\n')
    before=E['digests'](here,'before.sha256',(stick,disk))
    try:
        text=C['boot'](a.repo,here,stick,disk,a.kernel)
        after=E['digests'](here,'after.sha256',(stick,disk))
    finally:
        D['publish_guest'](a.case,here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out=Path(os.environ['PAX_SCREEN_RECORDS'])/a.case
            shutil.copyfile(here/'run',out/'guest-command.txt')
            if a.case=='layout': shutil.copyfile(here/'snapshot-guid.txt',out/'snapshot-guid.txt')
    return proof(a.case,a.mode,text,before==after)


if __name__=='__main__':
    try:
        sys.exit(main())
    except (AssertionError,OSError,RuntimeError,ValueError,subprocess.TimeoutExpired) as error:
        print(f'FAIL I-confirm-CUSTODY-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
