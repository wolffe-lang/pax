#!/usr/bin/env python3
"""Red-first legacy verifier on independently damaged disposable install images."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import struct
import subprocess
import sys
import uuid
import zlib

HERE = Path(__file__).parent
# The confirmed suite's accelerator and bound multiplier (tests/mpx6-confirm); alone: KVM, its bounds.
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))
D = runpy.run_path(str(HERE/'disk-screen.py'))
C = runpy.run_path(str(HERE/'claim.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
MIB, SECTOR = 1048576, 512
ESP, ROOT, CAP, BIOS = 2*MIB, 66*MIB, 256*MIB, MIB
END = (CAP-33*SECTOR)//4096*4096
SEED, EPOCH = 'readback-fixture', '1700000000'
MARK = b'PAX READBACK BASELINE ONLY'
FILES = ('/boot/pax','/boot/limine/limine-bios.sys','/boot/limine/limine.conf','/boot/EFI/BOOT/BOOTX64.EFI')
DEST = (*FILES[:3],'/EFI/BOOT/BOOTX64.EFI')
TYPES = tuple(uuid.UUID(x).bytes_le for x in ('C12A7328-F81F-11D2-BA4B-00A0C93EC93B','0FC63DAF-8483-4772-8E79-3D69D8477DE4','21686148-6449-6E6F-744E-656564454649'))
ROWS = ('CLEAN','GPT','FAT','EXT3','CONFIG','BIOS','EFI-CONTROL')
ROOT_WITNESS = 'READBACK TARGET-ONLY ROOT WITNESS'


def check(predicate, why):
    if not predicate:
        raise RuntimeError(why)


def dig(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def raw_at(image, offset, count):
    with image.open('rb') as f:
        f.seek(offset)
        data=f.read(count)
    check(len(data)==count,'short fixture read')
    return data


def overwrite(image, offset, data):
    with image.open('r+b') as f:
        f.seek(offset)
        check(f.write(data)==len(data),'short fixture mutation')


def word(b, at, fmt='I'):
    return struct.unpack_from('<'+fmt,b,at)[0]


def seeded(tag):
    return uuid.UUID(bytes=hashlib.sha256(tag.encode()).digest()[:16])


def partguid(i):
    return seeded(f'pax-gpt-part:{SEED}:{EPOCH}:{i}')


def config(root):
    return ('timeout: 0\nverbose: yes\nserial: yes\n\n/PAX ext3\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={root} rootfstype=ext3 rw\n')


def exec_read(args, record=None, codes=(0,)):
    p=subprocess.run(list(map(str,args)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180*FACTOR)
    if record:
        record.write_bytes(p.stdout+p.stderr)
    check(p.returncode in codes,f'{args[0]} exit {p.returncode}: {p.stderr[-1024:]!r} {p.stdout[-1024:]!r}')
    return p


def fat(a, verb, path, *args):
    return exec_read((a.dt/'paxfat','--offset',ESP,verb,path,*args)).stdout


def header_table(image, lba):
    h=bytearray(raw_at(image,lba*SECTOR,SECTOR))
    check(h[:8]==b'EFI PART' and word(h,12)==92,'GPT header signature or size')
    claimed=word(h,16); struct.pack_into('<I',h,16,0)
    check(zlib.crc32(h[:92])==claimed,'GPT header CRC')
    check(word(h,24,'Q')==lba and word(h,32,'Q')==((CAP//SECTOR-1) if lba==1 else 1),'GPT reciprocal LBAs')
    check(word(h,40,'Q')==34 and word(h,48,'Q')==CAP//SECTOR-34 and h[56:72]==seeded(f'pax-gpt-disk:{SEED}:{EPOCH}').bytes_le,'GPT bounds or disk GUID')
    entries=word(h,72,'Q')
    check(entries==(2 if lba==1 else CAP//SECTOR-33) and word(h,80)==128 and word(h,84)==128,'GPT table geometry')
    table=bytearray(raw_at(image,entries*SECTOR,16384))
    check(zlib.crc32(table)==word(h,88),'GPT array CRC')
    return h,entries,table


def gpt_facts(image, wrong=False):
    mbr=raw_at(image,0,512)
    check(mbr[450]==238 and mbr[510:]==b'\x55\xaa','protective MBR')
    a,b=(header_table(image,lba)[2] for lba in (1,CAP//SECTOR-1))
    check(a==b,'GPT mirrors differ')
    wanted=((ESP//SECTOR,ROOT//SECTOR-1,'esp'),(ROOT//SECTOR,END//SECTOR-1,'root'),(2048,4095,'bios'))
    for i,(first,last,name) in enumerate(wanted):
        row=a[128*i:128*(i+1)]
        typ=TYPES[1] if wrong and i==0 else TYPES[i]
        check(row[:16]==typ and row[16:32]==partguid(i+1).bytes_le and (word(row,32,'Q'),word(row,40,'Q'))==(first,last)
              and word(row,48,'Q')==0 and row[56:].decode('utf-16le').rstrip('\0')==name,'GPT role, identity, extent or name')
    check(not any(a[384:]),'unexpected GPT data beyond three entries')


def wrong_gpt(image):
    for lba in (1,CAP//SECTOR-1):
        h,entries,table=header_table(image,lba)
        table[:16]=TYPES[1]
        struct.pack_into('<I',h,88,zlib.crc32(table))
        struct.pack_into('<I',h,16,zlib.crc32(h[:92]))
        overwrite(image,entries*SECTOR,table)
        overwrite(image,lba*SECTOR,h)


def orphan_fat(image):
    bp=raw_at(image,ESP,SECTOR)
    check(word(bp,11,'H')==SECTOR and bp[13]==1 and bp[16]==2,'unexpected FAT fixture geometry')
    reserved,fats,total=word(bp,14,'H'),word(bp,36),word(bp,32)
    cluster=total-reserved-2*fats+1
    for n in (0,1):
        at=ESP+(reserved+n*fats)*SECTOR+4*cluster
        check(raw_at(image,at,4)==bytes(4),'chosen FAT orphan cluster already used')
        overwrite(image,at,struct.pack('<I',0x0fffffff))
    for i in (1,7):
        at=ESP+i*SECTOR+488
        free, hint=struct.unpack('<II',raw_at(image,at,8))
        check(0<free<0xffffffff and hint!=cluster,'bad FAT free-space fixture')
        overwrite(image,at,struct.pack('<I',free-1))
    return cluster


def orphan_ext3(image):
    sb=raw_at(image,ROOT+1024,1024)
    check(word(sb,56,'H')==0xef53 and word(sb,24)==2 and word(sb,20)==0,'unexpected ext3 fixture geometry')
    gd=raw_at(image,ROOT+4096,32)
    at=ROOT+word(gd,0)*4096
    bitmap=raw_at(image,at,4096)
    limit=min(word(sb,32),word(sb,4))
    block=next((i for i in range(limit-1,31,-1) if bitmap[i//8]&(1<<(i%8))==0),None)
    check(block is not None,'no unused group-zero block')
    overwrite(image,at+block//8,bytes([bitmap[block//8]|(1<<(block%8))]))
    return block


def slice_sparse(image,dest,start,count):
    with image.open('rb') as f,dest.open('wb') as out:
        f.seek(start); off=0
        while off<count:
            buf=f.read(min(MIB,count-off))
            check(bool(buf),'short partition oracle slice')
            if buf.count(0)!=len(buf):
                out.seek(off); out.write(buf)
            off+=len(buf)
        out.truncate(count)


def fscheck(image,part,start,count,program,args,record,codes=(0,)):
    slice_sparse(image,part,start,count)
    before=dig(part)
    try:
        p=exec_read((program,*args,part),record,codes)
        check(dig(part)==before,'read-only filesystem oracle altered its private slice')
        return p
    finally:
        part.unlink()


def live_sizes(a, selector_dir):
    """One line: the bytes the live ESP holds (kernel, initramfs) and the stick it got, as far as they exist."""
    size=lambda p: p.stat().st_size if p.is_file() else 'absent'
    return (f'live fixture: kernel {size(a.kernel)} bytes, initramfs {size(selector_dir/"initramfs.cpio")} bytes, '
            f'stick {size(selector_dir/"live.img")} bytes')


def live_fixture(a, stage, wrong, selector_dir, checker):
    paths = ()
    if a.strict:
        files = sorted(p for p in stage.rglob('*') if p.is_file())
        paths = tuple(f'/fixture-source/{p.relative_to(stage)}={p}:{p.stat().st_mode & 0o777:o}' for p in files)
        paths += (f'/wrong-limine.conf={wrong}:444', f'/bios-reference={a.work/"bios-reference"}:444',
                  f'/bin/claim-witness={a.contender}:755')
        mode, tool = 'readback-check', 'paxext2'
    else:
        paths = tuple(f'/fixture-source{path}={stage/path.lstrip("/")}:444' for path in FILES)
        paths += tuple(f'/wrong-source{p}->/fixture-source{p}:0:0' for p in FILES if p != FILES[2])
        paths += (f'/wrong-source{FILES[2]}={wrong}:444',)
        mode, tool = 'readback-baseline-check', 'paxgpt'
    # The initramfs holds a second copy of the staged kernel and boot files beside the checker and tools, so the
    # live ESP is sized to the files it holds; live-sizes.txt (and a setup error) records the sizes.
    try:
        live, *_ = D['fixture'](a.repo,selector_dir,checker,a.dt,a.mount,a.kernel,a.limine,visits=0,include_installer=False,
        esp_mib='fit', run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n/bin/readback-select\n',
        extra_paths=(f'/bin/pax-{mode}={checker/("pax-"+mode)}:755',
            f'/bin/readback-select={a.select}:755',f'/bin/{tool}={a.dt/tool}:755',f'/bin/paxfat={a.dt/"paxfat"}:755',
            '/tmp/:1777',*paths))
    except RuntimeError as error:
        (a.records/'live-sizes.txt').write_text(live_sizes(a,selector_dir)+'\n')
        raise RuntimeError(f'{live_sizes(a,selector_dir)}: {error}') from error
    (a.records/'live-sizes.txt').write_text(live_sizes(a,selector_dir)+'\n')
    cpio = selector_dir/'initramfs.cpio'
    data = fat(a,'cat',live,'/boot/initramfs.cpio')
    check(0<len(data)<live.stat().st_size and hashlib.sha256(data).hexdigest()==dig(cpio),'real live-ESP fixture readback')
    print(f'READBACK real setup copied and reread {len(data)} initramfs bytes',flush=True)
    return live


def build(a):
    a.work.mkdir()
    stage=a.work/'tree'
    conf=stage/'boot/limine/limine.conf'
    conf.parent.mkdir(parents=True)
    conf.write_text(config(str(partguid(2))))
    for src, dst in ((a.kernel,FILES[0]),(a.limine/'limine-bios.sys',FILES[1]),(a.limine/'BOOTX64.EFI',FILES[3])):
        p=stage/dst.lstrip('/'); p.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,p)
    (stage/'bin').mkdir(); (stage/'etc').mkdir()
    shutil.copyfile(a.root_witness,stage/'bin/readback-root')
    (stage/'bin/readback-root').chmod(0o755)
    (stage/'etc/pax-run').write_text('/bin/readback-root\n')
    (stage/'etc/readback-root-id').write_text('confirmed-readback ext3 target-only fixture\n')
    wrong=a.work/'wrong-limine.conf'; wrong.write_text(config('10000000-0000-0000-0000-000000000002'))
    sources={path:stage/path.lstrip('/') for path in FILES}
    good=a.work/'clean.img'
    with good.open('wb') as f:f.truncate(CAP)
    exec_read((a.dt/'paxgpt','--seed',SEED,good,f'1:esp:4096:{ROOT//512-1}:esp',
               f'2:linux:{ROOT//512}:{END//512-1}:root','3:bios:2048:4095:bios'))
    fat(a,'mkfs',good,ROOT-ESP)
    for d in ('/EFI','/EFI/BOOT','/boot','/boot/limine'):
        fat(a,'mkdir',good,d)
    for src,dst in zip(FILES,DEST):
        fat(a,'copy',good,sources[src],dst)
    exec_read((a.dt/'paxext2','--from',stage,'--label','pax-root','--seed',SEED,'--offset',ROOT,'--journal',4096,END-ROOT,good))
    exec_read((a.limine/'limine','bios-install',good,'3'),a.records/'baseline-limine.log')
    gpt_facts(good)
    bios_ref = (hashlib.sha256(raw_at(good,0,440)).hexdigest(),hashlib.sha256(raw_at(good,BIOS,MIB)).hexdigest())
    (a.work/'bios-reference').write_text(' '.join(bios_ref)+'\n')
    (a.records/'bios-reference.txt').write_text(' '.join(bios_ref)+'\n')
    overwrite(good,196608,MARK)
    fscheck(good,a.work/'esp-check.img',ESP,ROOT-ESP,'fsck.fat',('-n',),a.records/'clean-fat.fsck')
    fscheck(good,a.work/'root-check.img',ROOT,END-ROOT,'e2fsck',('-fn',),a.records/'clean-ext3.fsck')
    layout={}
    for row in ROWS:
        if row=='CLEAN':
            continue
        image=a.work/(row.lower()+'.img'); shutil.copyfile(good,image)
        if row=='GPT':
            wrong_gpt(image); gpt_facts(image,wrong=True)
            layout[row]='valid CRCs and matching tables; slot 1 keeps exact GUID, name and bounds but no longer has the ESP type'
        elif row=='FAT':
            cluster=orphan_fat(image)
            p=fscheck(image,a.work/'esp-check.img',ESP,ROOT-ESP,'fsck.fat',('-n',),a.records/'damaged-fat.fsck',(0,1))
            check(re.search(rb'(unused cluster|unconnected cluster|orphan)',(p.stdout+p.stderr).lower()) is not None,
                  'the real FAT oracle did not name the orphan')
            layout[row]=f'allocated unreferenced cluster {cluster} in both copies and reconciled FSInfo counts'
        elif row=='EXT3':
            block=orphan_ext3(image)
            p=fscheck(image,a.work/'root-check.img',ROOT,END-ROOT,'e2fsck',('-fn',),a.records/'damaged-ext3.fsck',(4,))
            check(f'-{block}'.encode() in p.stdout and b'Block bitmap differences:' in p.stdout,'the real ext3 oracle did not name the allocated unused block')
            layout[row]=f'unused block {block} marked allocated in group-zero bitmap, verified by read-only e2fsck'
        elif row=='CONFIG':
            fat(a,'replace',image,wrong,DEST[2])
            check(fat(a,'cat',image,DEST[2])==wrong.read_bytes() and str(partguid(2)).encode() not in wrong.read_bytes(),'wrong configured root not witnessed')
            layout[row]='on-disk and staged hashes agree on a wrong root PARTUUID, different from slot 2'
        elif row=='BIOS':
            check(raw_at(good,BIOS,512)!=bytes(512),'stock Limine left stage 2 sector blank')
            overwrite(image,BIOS,bytes(512))
            check(raw_at(image,BIOS,512)==bytes(512),'zeroed BIOS stage 2 sector not witnessed')
            layout[row]='first BIOS boot partition sector zeroed; no other bytes written'
        else:
            wrong_efi=a.work/'wrong-efi'; b=bytearray(sources[FILES[3]].read_bytes()); b[0]^=1; wrong_efi.write_bytes(b)
            fat(a,'replace',image,wrong_efi,DEST[3]); check(fat(a,'cat',image,DEST[3])==b,'EFI byte control not witnessed')
            layout[row]='one different EFI payload byte; expected staged digest unchanged'
        check(dig(image)!=dig(good),'fixture mutation changed nothing')
    live = live_fixture(a, stage, wrong, a.work/'harness', a.checker)
    (a.records/'readback-fixtures.json').write_text(json.dumps({'root_guid':str(partguid(2)),'live':dig(live),
        'images':{row:dig(a.work/(row.lower()+'.img')) for row in ROWS},'mutations':layout},sort_keys=True,indent=2)+'\n')
    print('VERIFIED real legacy tools, clean FAT/ext3 controls and all six independently prepared changes before any guest',flush=True)


class UnexpectedStrictVerdict(RuntimeError):
    pass


def strict_receipt(row, plant, lines):
    statuses = [s for s in lines if s.startswith('READBACK STRICT ')]
    bad = [s for s in lines if s.startswith('FAIL ')]
    peer = 'CLAIM competing exclusive open and mount blocked'
    scratch = 'READBACK SCRATCH create-new rejects reused filename'
    contenders = [i for i,s in enumerate(lines) if s == peer]
    check(not bad and len(statuses)==1 and len(contenders)==2 and contenders[-1]<lines.index(statuses[0]),
          'strict verifier did not finish under the real claim')
    check(lines.count(scratch)==1 and lines.index(scratch)<contenders[0],'no exclusive-create collision witness')
    if row=='CLEAN' or plant:
        expected=f'READBACK STRICT ACCEPT {row}'
    else:
        tag={'EFI-CONTROL':'boot','GPT':'gpt','FAT':'fat','EXT3':'ext3','CONFIG':'config','BIOS':'bios'}[row]
        expected=f'READBACK STRICT REJECT {row}: {tag}_mismatch'
    if statuses!=[expected]:
        raise UnexpectedStrictVerdict(f'{statuses[0]}; wanted {expected}')
    # Do not let a boot capture/setup failure masquerade as the positive
    # EFI control. Successful matches must come from the actual readers.
    ahead = 3 if row=='EFI-CONTROL' else (4 if plant or row in ('CLEAN','CONFIG','BIOS') else 0)
    capture = [s for s in lines if s.startswith('READBACK BOOT ')]
    needed = [f'READBACK BOOT MATCH {path}' for path in DEST[:ahead]]
    if row=='EFI-CONTROL': needed.append(f'READBACK BOOT DIFFERENCE {DEST[-1]}')
    if capture!=needed or any(s not in lines[contenders[0]+1:contenders[-1]] for s in capture):
        raise UnexpectedStrictVerdict(f'{row} boot capture evidence {capture!r}; wanted {needed!r}')
    if not plant:
        if row=='FAT':
            check(sum(s.startswith('fresh FAT readback found unreachable allocated cluster ') for s in lines)==1,'missing actual FAT reachability witness')
        if row=='EXT3':
            check(sum(s.startswith('fresh ext3 readback differs at filesystem byte ') for s in lines)==1,'missing actual ext3 replay difference')
    print(f'VERIFIED strict {"plant" if plant else "fixed"} {row}: {expected}',flush=True)


def prepare_plant(a):
    here=a.work/('harness-plant-'+a.setup_plant.lower())
    live=live_fixture(a,a.work/'tree',a.work/'wrong-limine.conf',here,a.checker)
    (a.records/f'live-plant-{a.setup_plant.lower()}.sha256').write_text(dig(live)+'\n')
    print(f'VERIFIED real live setup for {a.setup_plant} plant',flush=True)


def proof(a,row):
    manifest=json.loads((a.records/'readback-fixtures.json').read_text())
    tag = ('plant-' if a.plant else '') + row.lower()
    d=a.work/('guest-'+tag); d.mkdir()
    live=a.work/('harness-'+tag if a.plant else 'harness')/'live.img'
    image=a.work/(row.lower()+'.img')
    # Only selector bytes in the reserved gap of a freshly copied fixture
    # differ from the oracle image. Neither the live nor the pristine image
    # receives an in-guest write; every logical byte is independently hashed.
    live_hash=(a.records/f'live-{tag}.sha256').read_text().strip() if a.plant else manifest['live']
    check(dig(live)==live_hash and dig(image)==manifest['images'][row],'oracle fixture hash drift')
    target=d/'target.img'; shutil.copyfile(image,target)
    selector=(row+'\n').encode().ljust(32,b'\0')
    where=196608+512
    check(raw_at(target,where,len(selector))==bytes(len(selector)),'selector reservation nonzero')
    overwrite(target,where,selector)
    before=E['digests'](d,'before.sha256',(live,target))
    try:
        text=C['boot'](a.repo,d,live,target,a.kernel)
        after=E['digests'](d,'after.sha256',(live,target))
    finally:
        D['publish_guest'](tag,d)
    check(before==after,'whole image changed during readback')
    lines=text.splitlines()
    if a.strict:
        strict_receipt(row,a.plant,lines)
        print(f'VERIFIED whole images {tag}: unchanged at genuine guest halt',flush=True)
        return
    phases=['verify-gpt',*(f'verify-boot-{i}' for i in range(4))]
    seen=[line.removeprefix('READBACK legacy ').removesuffix(' passed') for line in lines
          if line.startswith('READBACK legacy verify-')]
    check(seen==(phases[:-1] if row=='EFI-CONTROL' else phases),'missing exact legacy phase sequence')
    failures=[s for s in lines if s.startswith('FAIL ')]
    if row in ('CLEAN','EFI-CONTROL'):
        marker={'CLEAN':'PASS I-confirm-READBACK-CLEAN: known-good image passed the legacy verifier',
                'EFI-CONTROL':'PASS I-confirm-READBACK-EFI-CONTROL: legacy hash rejected altered EFI bytes'}[row]
        check(not failures and lines.count(marker)==1,'control did not do what the legacy verifier already promises')
        print(marker,flush=True)
    else:
        fail=f'FAIL I-confirm-READBACK-{row}: legacy verifier accepted the independently damaged fixture'
        check(failures==[fail] and lines.count('READBACK legacy UUID, root profile and checksum report passed')==1,
              'missing unique real legacy acceptance red')
        print('OBSERVED EXPECTED RED '+fail,flush=True)
    print(f'VERIFIED READBACK {row}: genuine guest halt and both complete images unchanged',flush=True)


def boot_only(a,firmware):
    d=a.work/f'boot-{firmware}'; d.mkdir()
    source=a.work/'clean.img'; original=dig(source)
    target=d/'target.img'; shutil.copyfile(source,target)
    check(dig(target)==original,'boot fixture copy was not exact')
    log=d/'session.log'; receipt=d/'halt.log'
    p=exec_read((a.repo/'tools/qemu-halt','--boot-disk','--firmware',firmware,'--elf',a.kernel,
                 '--timeout',100*FACTOR,'--serial',log,'--marker','halt','--no-screen','--accel',ACCEL,target),receipt)
    meta=log.with_suffix('.log.meta').read_text().splitlines()
    cmd=shlex.split(next(x[5:] for x in meta if x.startswith('cmd: ')))
    drives=[cmd[i+1] for i,x in enumerate(cmd) if x=='-drive']
    payload=[s for s in drives if 'if=pflash,' not in s]
    fws=[s for s in drives if 'if=pflash,' in s]
    check(len(payload)==1 and payload[0].startswith(f'file={target},') and '-cdrom' not in cmd and '-kernel' not in cmd,
          f'not a single target-only payload: {cmd}')
    check(f'accel: {ACCEL}' in meta and f'firmware: {firmware}' in meta and cmd[cmd.index('-accel')+1]==ACCEL and
          len(fws)==(2 if firmware=='uefi' else 0) and b'qemu-halt: HALTED in pax_halt' in p.stdout+p.stderr
          and not log.with_suffix('.log.typed').exists(),f'missing actual firmware, {ACCEL} or no-input halt evidence')
    text=log.read_text(errors='replace').splitlines()
    root=re.compile(fr'root: PARTUUID={re.escape(str(partguid(2)))} \(vda2\) on /: ext3, read-write(?:, data=ordered)?')
    check(sum(bool(root.fullmatch(s)) for s in text)==1 and text.count(ROOT_WITNESS)==1 and dig(source)==original,
          'target-only boot did not reach its expected installed ext3 root')
    check(word(raw_at(target,ROOT+1024,1024),58,'H')==1,'booted ext3 root not clean after halt')
    D['publish_guest'](f'target-only-{firmware}',d)
    # Keep top-level copies as well, so a records-only courier cannot drop
    # the only root-witness and exact QEMU-command evidence.
    for src, ext in ((log,'serial'),(receipt,'halt'),(log.with_suffix('.log.meta'),'meta')):
        shutil.copyfile(src,a.records/f'target-only-{firmware}.{ext}')
    print(f'VERIFIED target-only {firmware}: one target, correct ext3 root PARTUUID, root witness, clean guest halt',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('repo','work','records','checker','dt','mount','kernel','limine','select','root_witness'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--plant',action='store_true')
    parser.add_argument('--contender',type=Path)
    m=parser.add_mutually_exclusive_group(required=True)
    m.add_argument('--setup',action='store_true'); m.add_argument('--case',choices=ROWS); m.add_argument('--boot-only',choices=('bios','uefi'))
    m.add_argument('--setup-plant',choices=('GPT','FAT','EXT3','CONFIG','BIOS'))
    a=parser.parse_args()
    if a.strict and a.contender is None: parser.error('strict mode needs the contender witness')
    if a.plant and (not a.strict or a.case not in ('GPT','FAT','EXT3','CONFIG','BIOS')): parser.error('invalid plant row')
    if a.setup_plant and not a.strict: parser.error('plant setup is strict-only')
    # readback-select.c execs the strict checker only when built with -DPAX_READBACK_STRICT; a selector of the
    # other kind would boot every guest into a checker its initramfs does not hold.
    names=(b'/bin/pax-readback-check\0',b'/bin/pax-readback-baseline-check\0')
    want,other=names if a.strict else names[::-1]
    selector=a.select.read_bytes()
    check(want in selector and other not in selector,
          f'selector {a.select.name} does not exec {want[:-1].decode()}, the {"strict" if a.strict else "legacy"} checker')
    if a.setup: build(a)
    elif a.setup_plant: prepare_plant(a)
    elif a.case: proof(a,a.case)
    else: boot_only(a,a.boot_only)


if __name__=='__main__':
    try: main()
    except UnexpectedStrictVerdict as error:
        print(f'FAIL I-confirm-READBACK-VERDICT: {error}',file=sys.stderr,flush=True)
        sys.exit(1)
    except (AssertionError,OSError,RuntimeError,ValueError,StopIteration,subprocess.SubprocessError) as error:
        print(f'FAIL I-confirm-READBACK-SETUP: {error}',file=sys.stderr,flush=True)
        sys.exit(2)
