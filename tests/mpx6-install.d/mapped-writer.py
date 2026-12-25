#!/usr/bin/env python3
"""Native mapped-writer fixture; the opaque BIOS producer must remain unreachable."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).parent
D = runpy.run_path(str(HERE/'disk-screen.py'))
C = runpy.run_path(str(HERE/'claim.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
MIB = 1048576
EPOCH = '1700000000'
SEED = 'transport-fixture'
TAG = b'PAX MAPPED-WRITER TEST DISK ONLY'
DIRS = ('/EFI', '/EFI/BOOT', '/boot', '/boot/limine')
FROM = ('/boot/pax', '/boot/limine/limine-bios.sys', '/boot/limine/limine.conf', '/boot/EFI/BOOT/BOOTX64.EFI')
TO = (*FROM[:3], '/EFI/BOOT/BOOTX64.EFI')
PHASES = {'GPT': ['gpt'], 'FAT': ['fat', *(f'mkdir-{i}' for i in range(4)), *(f'copy-boot-{i}' for i in range(4))],
          'EXT3': ['root'], 'BIOS': []}
BLOCK = 'PASS I-confirm-MAPPED-BIOS-BLOCK: opaque producer refused before spawn'
BIOS_REFUSAL = 'BIOS boot-loader installation is not supported in confirmed mode. Use the guided installer (run pax-install with no arguments). No changes made.'
BIOS_WORDLESS = 'FAIL I-confirm-BIOS-PREFLIGHT: a BIOS request was refused without its exact words'
BIOS_PREFLIGHT = 'PASS I-confirm-BIOS-PREFLIGHT: no BIOS writer plan; UEFI plan has eleven solely mapped native stages'
CONTENDED = 'CLAIM competing exclusive open and mount blocked'


def dig(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def prepare_sources(home):
    tree = home/'payload'
    attrs = home/'fixture-attrs'
    for i, path in enumerate(FROM):
        p = tree/path.lstrip('/')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((f'Mapped transport fixture source {i} at {path}\n' * (i+1)).encode())
    dirs = sorted('/'+str(d.relative_to(tree)) for d in tree.rglob('*') if d.is_dir())
    attrs.write_text(''.join(f'{p} 0755 0 0\n' for p in ('/', *dirs)) + ''.join(f'{p} 0444 0 0\n' for p in FROM))
    paths = [f'/fixture-tree{(d if d != "/" else "")}/:755' for d in ('/', *dirs)]
    paths += [f'/fixture-tree{p}={tree/p.lstrip("/")}:444' for p in FROM]
    paths.append(f'/fixture-attrs={attrs}:444')
    return tree, attrs, paths


def reference(dt, candidate, family, tree, attrs):
    env = dict(os.environ, SOURCE_DATE_EPOCH=EPOCH)
    def call(tool, *args):
        subprocess.run([str(dt/tool), *map(str,args)], env=env, check=True, timeout=90)
    start = 66*MIB
    root = ((candidate.stat().st_size-33*512)//4096)*4096-start
    if family == 'GPT':
        first, last = start//512, (start+root)//512 - 1
        call('paxgpt','--seed', SEED, candidate, f'1:esp:4096:{first-1}:esp', f'2:linux:{first}:{last}:root', '3:bios:2048:4095:bios')
    elif family == 'FAT':
        off = ('--offset', 2*MIB)
        call('paxfat', *off, '--seed', SEED, 'mkfs', candidate, 64*MIB)
        for d in DIRS:
            call('paxfat', *off, 'mkdir', candidate, d)
        for src,dst in zip(FROM,TO):
            call('paxfat', *off, 'copy', candidate, tree/src.lstrip('/'), dst)
    elif family == 'EXT3':
        call('paxext2','--from',tree,'--attrs',attrs,'--label','pax-root','--seed',SEED,'--offset',start,'--journal',4096,root,candidate)
    else:
        raise ValueError(f'unexpected actual writer family {family}')


def proof(family, plant, text):
    """'' when the receipts prove the row, or the row's own FAIL line; anything else raises."""
    lines = text.splitlines()
    fails = [s for s in lines if s.startswith('FAIL ')]
    mapped = [(i,m[1],m[2],int(m[3])) for i,s in enumerate(lines)
              if (m := re.fullmatch(r'MAPPED writer=(\w+) phase=([\w-]+) held_offset=(\d+)',s))]
    if len(mapped) != sum(s.startswith('MAPPED writer=') for s in lines):
        raise RuntimeError('malformed writer line')
    blocked = [i for i,s in enumerate(lines) if s==CONTENDED]
    if family == 'BIOS':
        if (not (plant or fails or mapped) and len(blocked)==2 and lines.count(BLOCK)==1
                and lines.count(BIOS_PREFLIGHT)==1 and BIOS_REFUSAL not in lines
                and blocked[0]<lines.index(BIOS_PREFLIGHT)<blocked[1]<lines.index(BLOCK)):
            return BIOS_WORDLESS
        if (plant or fails or mapped or len(blocked)!=2 or lines.count(BLOCK)!=1 or
                lines.count(BIOS_REFUSAL)!=1 or lines.count(BIOS_PREFLIGHT)!=1 or
                not (blocked[0]<lines.index(BIOS_REFUSAL)<lines.index(BIOS_PREFLIGHT)<blocked[1]<lines.index(BLOCK))):
            raise RuntimeError('BIOS did not refuse before spawn with the guided-installer message and a real active claim')
    elif plant:
        red = f'FAIL I-confirm-MAPPED-{family}: {PHASES[family][0]} rejected missing mapped target with held offset unchanged'
        hit = [i for i,s in enumerate(lines) if s=='mapped target: could not adopt fd 9']
        if (fails!=[red] or mapped or len(blocked)!=2 or len(hit)!=1 or
                not (blocked[0] < hit[0] < blocked[1] < lines.index(red))):
            raise RuntimeError('missing unique targeted missing-descriptor failure')
    else:
        if fails or [(writer,phase) for _,writer,phase,_ in mapped] != [(family,p) for p in PHASES[family]]:
            raise RuntimeError('wrong native producer census or a guest failure')
        passed = f'PASS I-confirm-MAPPED-{family}: {len(mapped)} actual writers advanced the held offset under claim'
        if (len(blocked)!=len(mapped)+1 or lines.count(passed)!=1 or lines.index(passed)<=blocked[-1]
                or any(offset==1 or not (blocked[i+1] < at) or (i+2<len(blocked) and at>=blocked[i+2])
                       for i,(at,_,_,offset) in enumerate(mapped))):
            raise RuntimeError('missing shared-offset change or contention witnesses')
    return ''


def prepare(a, here):
    a.work.mkdir(parents=True)
    tree, attrs, paths = prepare_sources(a.work)
    producer = {'GPT': 'paxgpt', 'FAT': 'paxfat', 'EXT3': 'paxext2'}.get(a.family)
    # The live ESP is only 64 MiB. The three statically linked writers are
    # about 15 MiB apiece; a row needs exactly one of them, not all three.
    tools = [f'/bin/{producer}={a.dt/producer}:755'] if producer else []
    if a.family == 'BIOS':
        # A harmless executable detects an erroneous BIOS spawn without ever
        # giving the checker a genuine pathname-based BIOS writer.
        tools.append(f'/bin/limine={a.contender}:755')
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo,here,a.checker,a.dt,a.mount,a.kernel,a.limine,visits=0,include_installer=False,
        run_prefix=f'/bin/pax-mapped-writer-check {a.family}\n',
        extra_paths=(f'/bin/pax-mapped-writer-check={a.checker/"pax-mapped-writer-check"}:755',
                     f'/bin/claim-witness={a.contender}:755',*paths,*tools))
    cpio = here/'initramfs.cpio'
    reread = here/'reread-initramfs.cpio'
    # This is the same real live stick just constructed by D['fixture'], not
    # an image made by a stand-in tool or a smaller synthetic archive.
    with reread.open('xb') as f:
        subprocess.run([str(a.dt/'paxfat'), '--offset', str(2*MIB), 'cat', str(stick), '/boot/initramfs.cpio'],
                       stdout=f, check=True, timeout=90)
    if cpio.stat().st_size <= 0 or reread.stat().st_size != cpio.stat().st_size or dig(reread) != dig(cpio):
        raise RuntimeError('live ESP did not return the exact real initramfs')
    reread.unlink()
    print(f'REHEARSED live ESP via paxfat: {cpio.stat().st_size} bytes, sha256 {dig(cpio)}, producer {producer or "none"}',flush=True)
    with disk.open('r+b') as f:
        f.seek(196608)
        f.write(TAG)
    before = E['digests'](here,'before.sha256',(stick,disk))
    expected = {'live':before[stick.name], 'target_before':before[disk.name]}
    if not a.plant and a.family!='BIOS':
        oracle = here/'expected-on-regular-file.img'
        shutil.copyfile(disk,oracle)
        reference(a.dt,oracle,a.family,tree,attrs)
        expected['target_after'] = dig(oracle)
        if expected['target_after']==expected['target_before']:
            raise RuntimeError('reference writer did not change target')
    else:
        expected['target_after'] = expected['target_before']
    (here/'prediction.json').write_text(json.dumps(expected,sort_keys=True)+'\n')


def run_prepared(a, here):
    stick, disk = here/'live.img', here/'data.img'
    expected = json.loads((here/'prediction.json').read_text())
    if (dig(stick),dig(disk))!=(expected['live'],expected['target_before']):
        raise RuntimeError('prepared images changed before boot')
    try:
        text = C['boot'](a.repo,here,stick,disk,a.kernel)
        after = E['digests'](here,'after.sha256',(stick,disk))
        if (after[stick.name],after[disk.name])!=(expected['live'],expected['target_after']):
            raise RuntimeError('whole-disk contents differed from the preboot prediction')
        red = proof(a.family,a.plant,text)
    finally:
        D['publish_guest'](a.family.lower(),here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out = Path(os.environ['PAX_SCREEN_RECORDS'])/a.family.lower()
            for name in ('run','prediction.json'):
                shutil.copyfile(here/name,out/name)
    if red:
        print(red,flush=True)
        return 1
    print(f'PROVED {a.family}: {"plant" if a.plant else "candidate"}; real guest halt, exact receipts and whole-image prediction',flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('repo','work','checker','dt','mount','kernel','limine','contender'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--family',choices=tuple(PHASES),required=True)
    parser.add_argument('--plant',action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--setup-only',action='store_true')
    mode.add_argument('--boot-prepared',action='store_true')
    a = parser.parse_args()
    if a.family=='BIOS' and a.plant:
        parser.error('only native writers have missing-descriptor plants')
    here = a.work/a.family.lower()
    if not a.boot_prepared:
        prepare(a,here)
    if not a.setup_only:
        return run_prepared(a,here)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (AssertionError,OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
        print(f'FAIL I-confirm-MAPPED-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
