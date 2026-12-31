#!/usr/bin/env python3
"""Every external status stays loud; persisted phases and argv are independent."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile

program,work=map(Path,sys.argv[1:]);work.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=work,prefix='executor-') as tmp:
    w=Path(tmp)
    mock=w/'mock'
    mock.write_text('#!/usr/bin/python3\nimport json,sys\nprint(json.dumps(sys.argv[2:]))\n'
                    'print("error: planted zero-exit diagnostic" if sys.argv[1]=="diagnostic" else "ok")\n'
                    'sys.exit(0 if sys.argv[1]=="diagnostic" else int(sys.argv[1]))\n')
    mock.chmod(0o755)
    for status in ['0','1','2','127','diagnostic']:
        d=w/status;d.mkdir();disk=d/'log.img';disk.write_bytes(bytes(131072))
        p=subprocess.run([program,disk,mock,d,status],capture_output=True,text=True)
        expected=0 if status=='0' else 1
        assert p.returncode==expected,('FAIL I-external-'+status,p.stdout,p.stderr)
        records=[json.loads(x) for x in disk.read_bytes()[65536:].split(b'\0',1)[0].splitlines()]
        assert records[0]['state']=='started'
        assert records[-1]['state']==('durable' if status=='0' else 'failed'),records
        assert json.loads((d/'witness.out').read_text().splitlines()[0])==['literal; $(touch NEVER)','two words']
        assert not (d/'NEVER').exists()
        if status=='2': assert 'exit=2' in records[-1]['detail']
        print('PASS I-external-'+status+': status/diagnostic checked and phase persisted; argv literal')

# px86: the zero phases, each alone and then all four, on a sparse file the
# size of the 512 MiB rig's target and of kasumi's 860: every byte of a
# patterned image outside the phase's ranges and the log reservation keeps
# its pattern, every byte inside reads zero, nothing is written outside the
# patterned regions but the ranges, and the log holds the phase's records
# (started, durable) and nothing else. zero-bios is the 860's fix: exactly
# [1 MiB, 2 MiB), PAX's BIOS boot partition, before Limine.
MIB=1<<20
def expected(n):
    """The ranges planner.lu holds plan.lu's wipes to, recomputed here."""
    end=(n-33*512)//4096*4096
    root=min(end-69206016,17592186040320)
    root_end=69206016+root
    backup=n-33*512
    gap=[(17408,65536),(131072,MIB)]
    if end<backup:gap.append((end,backup))
    if root_end<end:gap.insert(2,(max(root_end,end-MIB),end))
    return {'zero-bios':[(MIB,2*MIB)],
            'zero-esp':[(2*MIB,3*MIB),(2097152+67108864-MIB,2097152+67108864)],
            'zero-root':[(69206016,69206016+MIB),(root_end-MIB,root_end)],
            'zero-gap':gap}
def pattern(at,length):
    return hashlib.shake_256(b'px86 %d' % at).digest(length)
with tempfile.TemporaryDirectory(dir=work,prefix='wipe-') as tmp:
    w=Path(tmp)
    for n in [536870912,1000204886016]:
        ranges=expected(n)
        patterned=[(0,65536),(131072,72*MIB),(max(72*MIB,n-4*MIB),n)]
        for only in ['zero-bios','zero-esp','zero-root','zero-gap','all']:
            disk=w/f'{n}-{only}.img'
            with disk.open('wb') as f:
                f.truncate(n)
                for a,b in patterned:
                    f.seek(a)
                    for at in range(a,b,MIB):f.write(pattern(at,min(MIB,b-at)))
            p=subprocess.run([program,'--wipe',disk,str(n),only],capture_output=True,text=True)
            assert p.returncode==0,(f'FAIL I-{only}',p.stdout,p.stderr)
            zero=[r for k,v in ranges.items() if only in (k,'all') for r in v]
            with disk.open('rb') as f:
                for a,b in patterned:
                    f.seek(a)
                    for at in range(a,b,MIB):
                        got=f.read(min(MIB,b-at));want=bytearray(pattern(at,len(got)))
                        for z0,z1 in zero:
                            lo,hi=max(z0,at),min(z1,at+len(got))
                            if lo<hi:want[lo-at:hi-at]=bytes(hi-lo)
                        assert got==bytes(want),(f'FAIL I-{only}: {n} bytes: a byte outside the phase changed or inside it is not zero, in [{at},{at+len(got)})')
                for z0,z1 in zero:
                    f.seek(z0);assert f.read(z1-z0)==bytes(z1-z0),(f'FAIL I-{only}: [{z0},{z1}) not zero')
                # nothing written anywhere else: every allocated extent lies in a patterned region or a range
                at=0
                while at<n:
                    try:data=os.lseek(f.fileno(),at,os.SEEK_DATA)
                    except OSError:break
                    hole=os.lseek(f.fileno(),data,os.SEEK_HOLE)
                    for x in range(data,hole,4096):
                        assert any(a<=x<b for a,b in patterned+zero+[(65536,131072)]),(f'FAIL I-{only}: {n} bytes: a write at {x}, outside every range')
                    at=hole
                f.seek(65536);log=f.read(65536)
            records=[json.loads(x) for x in log.split(b'\0',1)[0].splitlines()]
            names=[k for k in ranges if only in (k,'all')]
            assert [(r['phase'],r['state']) for r in records]==[(k,s) for k in names for s in ('started','durable')],(f'FAIL I-{only}: the log',records)
            assert log.split(b'\0',1)[1]==bytes(65536-len(log.split(b'\0',1)[0])-1),(f'FAIL I-{only}: bytes after the records')
            for r in records:
                if r['state']=='started':assert r['detail']=='zero '+' '.join(f'[{a},{b})' for a,b in ranges[r['phase']]),r
            disk.unlink()
            print(f'PASS I-{"zero-all" if only == "all" else only}: {n} bytes: '+'; '.join(f'{k} '+' '.join(f'[{a},{b})' for a,b in ranges[k]) for k in names)+' zeroed and nothing else; the log holds its records alone',flush=True)
# px162: the root phase's argv: ext3 adds --journal 4096 to ext2's, which is every earlier
# installer's; and the written superblock held to the plan's profile.
import struct
tree=work/'tree'
for f in ['boot/pax','boot/limine/limine-bios.sys','boot/limine/limine.conf','boot/EFI/BOOT/BOOTX64.EFI']:
    (tree/f).parent.mkdir(parents=True,exist_ok=True);(tree/f).write_bytes(f.encode())
def root_args(profile):
    r=subprocess.run([program,'--root-args',profile,str(tree)],capture_output=True,text=True)
    assert r.returncode==0,(r.stdout,r.stderr)
    return r.stdout.splitlines()
ext2_args=['/bin/paxext2','--from',str(tree),'--attrs','/attrs','--label','pax-root','--seed','test','--offset','69206016','467644416','/dev/vdb']
got2,got3=root_args('ext2'),root_args('ext3')
if got2!=ext2_args or got3!=ext2_args[:11]+['--journal','4096']+ext2_args[11:]:
    print(f'FAIL I-root-args: ext2 {got2}, ext3 {got3}',flush=True);sys.exit(1)
print('PASS I-root-args: ext2 formats as before; ext3 the same with --journal 4096',flush=True)
got4=root_args('ext4')
if got4!=ext2_args[:10]+['538968064','--ext4-root','534753280','/dev/vdb']:
    print(f'FAIL I-ext4-args: {got4}',flush=True);sys.exit(1)
print('PASS I-ext4-args: the root follows the 512 MiB ESP and uses the writable profile')
def check(profile,compat,inode,incompat=2):
    sb=bytearray(1024);struct.pack_into('<H',sb,56,0xEF53);struct.pack_into('<I',sb,92,compat);struct.pack_into('<I',sb,224,inode)
    struct.pack_into('<II',sb,96,incompat,3);struct.pack_into('<I',sb,24,2);struct.pack_into('<I',sb,32,32768)
    f=work/'super.img';f.write_bytes(bytes(1024)+bytes(sb))
    r=subprocess.run([program,'--root-check',profile,str(f)],capture_output=True,text=True)
    assert r.returncode==0,(r.stdout,r.stderr)
    return r.stdout.strip()
cases=[('ext3',4,8,'as planned'),('ext3',0,0,'not the plan'),('ext3',4,9,'not the plan'),('ext2',0,0,'as planned'),('ext2',4,8,'not the plan')]
bad=[(c,check(*c[:3])) for c in cases if c[3] not in check(*c[:3])]
if bad:
    print(f'FAIL I-root-profile-check: {bad}',flush=True);sys.exit(1)
print('PASS I-root-profile-check: an ext3 plan needs has_journal and inode 8; an ext2 plan no journal; anything else refused by name',flush=True)
for profile,compat,inode,incompat,want in [('ext4',4,8,66,True),('ext4',4,8,2,False),('ext4',0,0,66,False),
                                              ('ext4',4,9,66,False),('ext4',4,8,194,False),('ext3',4,8,66,False),('ext2',0,0,66,False)]:
    got=check(profile,compat,inode,incompat)
    assert (got=='as planned')==want,('FAIL I-ext4-profile-check',profile,compat,inode,incompat,got)
print('PASS I-ext4-profile-check: no cross-profile readback or unexpected feature accepted')

# Observe a two-step apply without changing its console or disk receipts.
# The first step actually zeros an allocated range; the second actually
# runs the fixture child. The failure case therefore has a durable prefix.
with tempfile.TemporaryDirectory(dir=work, prefix='progress-') as tmp:
    w = Path(tmp)
    mock = w / 'writer'
    mock.write_text('#!/usr/bin/python3\nimport sys\nprint("writer ran")\nsys.exit(int(sys.argv[1]))\n')
    mock.chmod(0o755)
    observed = []
    for exit_code, rc in [('0', 0), ('2', 1)]:
        before_after = []
        want = [('zero-witness', 'started'), ('zero-witness', 'durable'), ('witness', 'started'),
                ('witness', 'durable' if rc == 0 else 'failed')]
        if rc == 0:
            want.append(('result', 'complete'))
        for mode in ('quiet', 'events', 'refused', 'pipe'):
            d = w / f'{exit_code}-{mode}'
            d.mkdir()
            disk = d / 'log.img'
            disk.write_bytes(b'g' * 65536 + bytes(65536) + b'old!' * 1024 + b'end')
            p = subprocess.run([program, '--apply-progress', disk, mock, d, exit_code, mode],
                               capture_output=True, timeout=10)
            image = disk.read_bytes()
            # An unusable sink is judged whole against the quiet run below.
            if mode in ('quiet', 'events'):
                assert p.returncode == rc, (exit_code, mode, p.stdout, p.stderr)
                assert image[:65536] == b'g' * 65536 and image[131072:] == bytes(4096) + b'end', mode
                raw = image[65536:131072].split(b'\0', 1)[0]
                states = [(row['phase'], row['state']) for row in map(json.loads, raw.splitlines())]
                assert states == want, (exit_code, mode, states)
            before_after.append((image, p.stdout, p.stderr, p.returncode))
        assert before_after[0] == before_after[1], f'observer changed disk, output or status ({exit_code})'
        for mode, got in zip(('refused', 'pipe'), before_after[2:]):
            if got != before_after[0]:
                print(f'FAIL I-apply-progress-lost: {mode} sink changed disk, output or status (exit {exit_code})',
                      flush=True)
                sys.exit(1)
        assert (w / f'{exit_code}-refused/progress.jsonl').read_bytes() == b''
        print(f'PASS I-apply-progress-lost: exit {exit_code}; a failing sink and a pipe leave the apply unchanged',
              flush=True)
        assert not (w / f'{exit_code}-quiet/progress.jsonl').exists()
        actual = (w / f'{exit_code}-events/progress.jsonl').read_bytes()
        observed.append((rc, actual))

    print('PASS I-apply-progress-control: verified both real outcomes, ordered durable disk phases and unchanged CLI bytes',
          flush=True)
    if all(not raw for _, raw in observed):
        print('FAIL I-apply-progress: caller received no events after verified success and command failure', flush=True)
        sys.exit(1)

    def event(sequence, phase, state, step, last_durable, code='ok'):
        return {'v': 1, 'sequence': sequence, 'phase': phase, 'state': state, 'step': step, 'steps': 2,
                'last_durable': last_durable, 'code': code}

    for rc, raw in observed:
        expected = [event(1, 'zero-witness', 'started', 1, None),
                    event(2, 'zero-witness', 'durable', 1, 'zero-witness'),
                    event(3, 'witness', 'started', 2, 'zero-witness')]
        if rc == 0:
            expected += [event(4, 'witness', 'durable', 2, 'witness'),
                         event(5, 'result', 'complete', 2, 'witness')]
        else:
            expected += [event(4, 'witness', 'failed', 2, 'zero-witness', 'command_failed')]
        actual = [json.loads(line) for line in raw.splitlines()]
        # A failed event's reason has its own row below.
        for row in actual:
            if row['state'] == 'failed':
                row.pop('reason', None)
        if actual != expected:
            print(f'FAIL I-apply-progress: rc={rc}; got {actual!r}, expected {expected!r}', flush=True)
            sys.exit(1)
        print(f'PASS I-apply-progress: exit {rc}; {len(actual)} exact events with a durable prefix', flush=True)

# A failed event says why, in the words the phase log on the target records:
# a command that cannot be started, one that exits non-zero, and one that
# exits 0 while writing an error.
with tempfile.TemporaryDirectory(dir=work, prefix='reason-') as tmp:
    w = Path(tmp)
    mock = w / 'writer'
    mock.write_text('#!/usr/bin/python3\nimport sys\nprint("error: the writer says no", file=sys.stderr)\n'
                    'sys.exit(int(sys.argv[1]))\n')
    mock.chmod(0o755)
    wrong = []
    for name, exe, status, begins in (('missing', w / 'absent', '0', 'spawn '),
                                      ('exit', mock, '2', 'exit=2 error: the writer says no'),
                                      ('diagnostic', mock, '0', 'zero-exit stderr error')):
        d = w / name
        d.mkdir()
        disk = d / 'log.img'
        disk.write_bytes(b'g' * 65536 + bytes(65536) + b'old!' * 1024 + b'end')
        p = subprocess.run([program, '--apply-progress', disk, exe, d, status, 'events'],
                           capture_output=True, timeout=10)
        assert p.returncode == 1, (name, p.returncode, p.stdout, p.stderr)
        ledger = disk.read_bytes()[65536:131072].split(b'\0', 1)[0]
        recorded = json.loads(ledger.splitlines()[-1])
        assert recorded['state'] == 'failed' and recorded['detail'].startswith(begins), (name, recorded)
        last = json.loads((d / 'progress.jsonl').read_bytes().splitlines()[-1])
        assert last['state'] == 'failed' and last['code'] == 'command_failed', (name, last)
        if last.get('reason') != recorded['detail']:
            wrong.append(f'{name} has {last.get("reason")!r} for {recorded["detail"]!r}')
    print('PASS I-apply-reason-control: three real failures, each recorded in the phase log', flush=True)
    if wrong:
        print(f'FAIL I-apply-reason: {"; ".join(wrong)}', flush=True)
        sys.exit(1)
    print('PASS I-apply-reason: each failed event carries the phase log\'s own words', flush=True)

# The two texts a reason cannot repeat whole. A long diagnostic stays in its
# file and the reason says so in the log's words; bytes that are not UTF-8
# cannot be read, and the reason says that and where they are. Neither is cut.
with tempfile.TemporaryDirectory(dir=work, prefix='reason-edge-') as tmp:
    w = Path(tmp)
    wrong = []
    for name, said in (('long', b'x' * 3000), ('binary', b'bad \xff\xfe bytes\n')):
        d = w / name
        d.mkdir()
        mock = d / 'writer'
        mock.write_text(f'#!/usr/bin/python3\nimport sys\nsys.stderr.buffer.write({said!r})\nsys.exit(2)\n')
        mock.chmod(0o755)
        disk = d / 'log.img'
        disk.write_bytes(b'g' * 65536 + bytes(65536) + b'old!' * 1024 + b'end')
        p = subprocess.run([program, '--apply-progress', disk, mock, d, '0', 'events'],
                           capture_output=True, timeout=10)
        assert p.returncode == 1, (name, p.returncode, p.stdout, p.stderr)
        assert (d / 'witness.err').read_bytes() == said, name
        rows = disk.read_bytes()[65536:131072].split(b'\0', 1)[0].splitlines()
        recorded = json.loads(rows[-1])
        last = json.loads((d / 'progress.jsonl').read_bytes().splitlines()[-1])
        assert last['state'] == 'failed', (name, last)
        if name == 'long':
            want = 'exit=2 diagnostic retained in phase .err file (over 2048 bytes)'
            assert recorded['detail'] == want and last['code'] == 'command_failed', (recorded, last)
        else:
            # As before this row: the step ends as io and the log records no failure.
            assert recorded['state'] == 'started' and last['code'] == 'io', (recorded, last)
            want = f"exit=2; the command's error output could not be read as text; it is in {d}/witness.err"
        if last.get('reason') != want:
            wrong.append(f'{name} has {last.get("reason")!r} for {want!r}')
    if wrong:
        print(f'FAIL I-apply-reason-edges: {"; ".join(wrong)}', flush=True)
        sys.exit(1)
    print('PASS I-apply-reason-edges: a long and an unreadable diagnostic are named, not cut', flush=True)

# The room check's answer as data (#932): every refusal with what is needed
# and what there is, all that apply, and the size that surely fits when fit
# has flipped back above the smallest one.
disk, start, backup = 268435456, 69206016, 33 * 512
root = (disk - backup) // 4096 * 4096 - start


def answer(fits, needed, sure, inodes, inodes_available, esp, esp_available):
    p = subprocess.run([program, '--fit', fits, *map(str, (needed, sure, inodes, inodes_available, esp,
                                                           esp_available))], capture_output=True, timeout=10)
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    head, *lines = p.stdout.decode().splitlines()
    return json.loads(head), lines


def refused(code, needed, available, unit='bytes'):
    return {'code': code, 'needed': str(needed), 'available': str(available), 'unit': unit}


short, above = root + 4096, root + 8192
for name, args, codes in (
    ('fits', ('fits', 70000000, 70000000, 11, 16384, 100, 200), []),
    ('short', ('no', short, above, 11, 16384, 100, 200),
     [refused('disk_too_small', start + short + backup, disk), refused('root_too_small', short, root)]),
    ('flipped', ('no', root - 4096, short, 11, 16384, 100, 200),
     [refused('disk_too_small', start + short + backup, disk), refused('root_too_small', short, root)]),
    ('all', ('no', short, above, 100, 50, 200, 100),
     [refused('disk_too_small', start + short + backup, disk), refused('root_too_small', short, root),
      refused('root_inodes', 100, 50, 'inodes'), refused('esp_too_small', 200, 100)]),
):
    got, lines = answer(*args)
    if (got['refusals'] != codes or got['fits'] != (not codes) or got['v'] != 1 or got['profile'] != 'ext3'
            or got['root']['bytes_available'] != str(root) or len(lines) != len(codes)
            or any(f"{r['needed']} {r['unit']} and has {r['available']}" not in line
                   for r, line in zip(codes, lines))):
        print(f'FAIL I-fit-answer: {name}: {got} {lines}', flush=True)
        sys.exit(1)
print('PASS I-fit-answer: fits, short, flipped and all four refusals, each with its two numbers', flush=True)

# Whether the room check can be made is asked before any confirmation, and
# the answer names what is missing (#932).
with tempfile.TemporaryDirectory(dir=work, prefix='preflight-') as tmp:
    w = Path(tmp)
    stub = '#!/usr/bin/python3\nimport sys\n'
    good = {'paxext2': stub + 'print("forecast {}")\n', 'paxfat': stub + 'print("space 1 2")\n'}
    for name, tools, want in (
            ('missing', {'paxfat': good['paxfat']}, '{d}/paxext2 is missing'),
            ('old', dict(good, paxext2=stub + 'sys.exit(2)\n'), '{d}/paxext2 does not answer --forecast'),
            ('no-fat', {'paxext2': good['paxext2']}, '{d}/paxfat is missing'),
            ('bad-fat', dict(good, paxfat=stub + 'sys.exit(2)\n'), '{d}/paxfat does not count a scratch volume'),
            ('whole', good, '')):
        d = w / name
        d.mkdir()
        for tool, text in tools.items():
            (d / tool).write_text(text)
            (d / tool).chmod(0o755)
        p = subprocess.run([program, '--preflight', d, d], capture_output=True, timeout=10)
        said = p.stdout.decode()
        if p.returncode != 0 or said != f'preflight [{want.format(d=d)}]\n':
            print(f'FAIL I-fit-preflight: {name}: exit {p.returncode}, {said!r}', flush=True)
            sys.exit(1)
print('PASS I-fit-preflight: a missing or unable tool is named, a whole set says nothing', flush=True)
