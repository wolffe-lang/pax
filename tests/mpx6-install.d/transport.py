#!/usr/bin/env python3
"""Observe unchanged legacy producer argv on disposable KVM fixtures."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

HERE=Path(__file__).parent
D=runpy.run_path(str(HERE/'disk-screen.py'))
C=runpy.run_path(str(HERE/'claim.py'))
E=runpy.run_path(str(HERE/'confirm-screen.py'))


def receipt(writer, operation, detail='none'):
    return f'TRANSPORT writer={writer} op={operation} target=/dev/vda fd9=absent detail={detail}'


WITNESSES={
    'GPT': [receipt('paxgpt','gpt')],
    'FAT': [receipt('paxfat','mkfs')]
        + [receipt('paxfat','mkdir',d) for d in ('/EFI','/EFI/BOOT','/boot','/boot/limine')]
        + [receipt('paxfat','copy',f) for f in ('/boot/pax','/boot/limine/limine-bios.sys',
                                               '/boot/limine/limine.conf','/EFI/BOOT/BOOTX64.EFI')],
    'EXT3': [receipt('paxext2','ext3','journal-4096')],
    'BIOS': [receipt('limine','bios-install','partition-3')],
}


def red(family):
    return f'FAIL I-confirm-TRANSPORT-{family}: the legacy producer received a target pathname and no mapped description'


def proof(family, text):
    lines=text.splitlines()
    expected=WITNESSES[family]
    if [line for line in lines if line.startswith('FAIL ')]!=[red(family)]:
        raise RuntimeError('missing unique transport red or a guest setup error')
    if [line for line in lines if line.startswith('TRANSPORT writer=')]!=expected:
        raise RuntimeError('missing exact producer argv/descriptor receipts')
    blocked=[i for i,line in enumerate(lines) if line=='CLAIM competing exclusive open and mount blocked']
    keep=f'TRANSPORT retained the real held description and offset across {len(expected)} argv observations'
    if (len(blocked)!=2 or not (blocked[0]<lines.index(expected[0])<lines.index(expected[-1])+1<=blocked[1])
            or lines.count(keep)!=1 or lines.index(keep)<blocked[1]):
        raise RuntimeError('producer receipts were not bracketed by real custody checks')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('repo','work','checker','dt','mount','kernel','limine','contender','observer'):
        p.add_argument(arg,type=Path)
    p.add_argument('--family',choices=tuple(WITNESSES),required=True)
    a=p.parse_args()
    family=a.family
    here=a.work/family.lower()
    a.work.mkdir(parents=True,exist_ok=False)
    source=a.work/'ram-source'
    source.write_bytes(b'Transport witness input; not a boot program.\n')
    blobs=tuple(f'{path}={source}:444' for path in ('/boot/pax','/boot/limine/limine-bios.sys',
                                                    '/boot/limine/limine.conf','/boot/EFI/BOOT/BOOTX64.EFI'))
    producers=tuple(f'/bin/{name}={a.observer}:755' for name in ('paxgpt','paxfat','paxext2','limine'))
    stick, _, disk, _, _, _=D['fixture'](
        a.repo,here,a.checker,a.dt,a.mount,a.kernel,a.limine,visits=0,include_installer=False,
        run_prefix=f'/bin/mount -t tmpfs tmpfs /tmp\n/bin/pax-transport-check {family}\n',
        extra_paths=(f'/bin/pax-transport-check={a.checker / "pax-transport-check"}:755',
                     f'/bin/claim-witness={a.contender}:755','/tmp/:1777',*blobs,*producers))
    before=E['digests'](here,'before.sha256',(stick,disk))
    try:
        text=C['boot'](a.repo,here,stick,disk,a.kernel)
        after=E['digests'](here,'after.sha256',(stick,disk))
    finally:
        D['publish_guest'](family.lower(),here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            destination=Path(os.environ['PAX_SCREEN_RECORDS'])/family.lower()
            shutil.copyfile(here/'run',destination/'guest-command.txt')
    if after!=before:
        raise RuntimeError('attached whole images changed')
    proof(family,text)
    print(f'PASS I-confirm-TRANSPORT-{family}-before-witness: exact argv receipts, real claim and halt, complete images unchanged',flush=True)
    print(red(family),flush=True)
    return 1


if __name__=='__main__':
    try:
        sys.exit(main())
    except (AssertionError,OSError,RuntimeError,ValueError,subprocess.TimeoutExpired) as error:
        print(f'FAIL I-confirm-TRANSPORT-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
